from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from quirk.engine.findings_evaluator import (
    _saml_cert_serial,
    adcs_row_fact,
    dnssec_weak_fact,
    smime_representatives,
    smime_row_fact,
)
from quirk.scanner.target_outcome import (
    ADVISORY_ONLY_ERROR_CATEGORIES,  # noqa: F401 - read via evidence.ADVISORY_ONLY_ERROR_CATEGORIES
    is_advisory_only_error_row,
)
from quirk.util.weak_crypto import (
    has_any_legacy_tls,
    is_legacy_tls_version,
    is_weak_bearer_alg,
    is_weak_cipher,
    is_weak_saml_key,
    has_weak_tls_suite,
    kerberos_weak_etype,
)
from quirk.util.openapi_rows import read_openapi_rows
from quirk.util.tls_rows import is_pqc_probe_row

# Phase 211-02 (DENOM-04 residual / 17-vs-18 divergence leg 1) — SECOND
# consumer of the Phase 202 title-vocabulary split (the first being
# RemediationItemFingerprint/score-lift via storyline.py). This is a safe
# top-level import ONLY because both quirk/dashboard/__init__.py and
# quirk/dashboard/api/__init__.py are empty (0 lines) and
# finding_title_bridge.py imports only `typing` — no FastAPI, no web stack.
# If either __init__.py becomes non-empty in the future, re-verify this
# import is still free before trusting it (see the subprocess check in
# tests/test_evidence_finding_vocabulary_parity.py). Unifying the two
# vocabularies instead of bridging is explicitly forbidden by
# the "DO NOT UNIFY" comment in quirk/dashboard/api/schemas.py; the coverage gate
# in tests/test_finding_title_bridge.py (plan 211-04 lineage) is what keeps
# this mapping honest, not the mapping table itself.
from quirk.dashboard.api.finding_title_bridge import canonical_cli_title

# 1.3.0 (Phase 234, additive): cert_key_type_counts.PQC and
# kerberos_placeholder_count.
# 1.4.0 (Phase 234 code review, additive): kerberos_scan_error_count (D-30).
# 1.5.0 (Phase 245 SCORE-12, additive): probe_error {count, rate} - scan_error
# rows whose category is not advisory-only, over non-advisory rows.
# 1.6.0 (Phase 246 code review CR-01, additive): motion_broker_scan_error_count.
# 1.7.0 (Phase 257 SCORE-19, additive): pqc_probe_inconclusive_count.
# 1.8.0 (Phase 278 plan 08 D-09, removal): agility_openapi_plaintext_ratio and
# agility_fuzz_crypto_posture_ratio are gone; openapi_plaintext_server_count now counts the
# distinct non-loopback plaintext servers the shared row reader reads (one per host and port).
# 1.9.0 (Phase 278 plan 08 D-14, D-15, D-43, additive): adcs_not_assessed_count, the AD CS rows that
# assessed nothing (error rows, and the coverage-gap rows of a target whose directory was not read at all).
EVIDENCE_SCHEMA_VERSION = "1.9.0"

_ADCS_ENUMERATION_AREAS = frozenset({"ca-enumeration", "template-enumeration"})


def _adcs_scan_info(ep: Any) -> Tuple[Optional[str], Optional[str], int]:
    """(not_assessed area, cause, entries_read) read from an AD CS row's scan JSON, never from its text.

    The JSON may be a pushed payload: anything but a string of at most 64 KiB holding an object gives
    (None, None, 0), and ``entries_read`` is an int that is not a bool and not negative, else 0."""
    raw = getattr(ep, "adcs_scan_json", None)
    if not isinstance(raw, str) or not raw or len(raw) > 65536:
        return None, None, 0
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        return None, None, 0
    if not isinstance(data, dict):
        return None, None, 0
    area, cause, read = data.get("not_assessed"), data.get("cause"), data.get("entries_read")
    if not isinstance(read, int) or isinstance(read, bool) or read < 0:
        read = 0
    return (area if isinstance(area, str) else None, cause if isinstance(cause, str) else None, read)


def adcs_target_states(endpoints: Sequence[Any]) -> Tuple[Set[int], int]:
    """Phase 278 D-14, D-15, D-43: what the AD CS rows of each host:port say about what was assessed.

    Returns (ids of the rows left out of the scan-error count and the assessable endpoints, number of AD CS
    rows that assessed nothing). Only an error row or a coverage-gap row (by ``adcs_row_fact``, never by
    text) can be one of either; a row that states a fact is always evidence.

    * ABSENT target: its only errors are "all" with cause container-not-found, it has no fact row. Those
      error rows and its gap rows are waived (not a failed scan, not an assessed endpoint). A target that
      also has a fact row or any other error is not absent; the charging side is chosen, so its rows stay.
    * UNREAD target: "all" was lost, or both enumerations were, it has no fact row, and no enumeration error
      reports ``entries_read`` above 0 (a search that read some entries and broke off assessed something).
      Its gap rows count as rows that assessed nothing, beside every error row.
    Neither depends on row order or on duplicate rows.
    """
    areas: Dict[Tuple[str, int], Set[str]] = {}
    absent_errors: Dict[Tuple[str, int], int] = {}
    other_errors: Set[Tuple[str, int]] = set()
    evidence_targets: Set[Tuple[str, int]] = set()
    partial: Set[Tuple[str, int]] = set()
    rows: List[Tuple[Tuple[str, int], Any, str]] = []  # kind: error | gap | other
    for ep in endpoints:
        if str(getattr(ep, "protocol", "") or "").upper() != "ADCS":
            continue
        target = (str(getattr(ep, "host", "") or ""), int(getattr(ep, "port", 0) or 0))
        if getattr(ep, "scan_error", None):
            area, cause, read = _adcs_scan_info(ep)
            rows.append((target, ep, "error"))
            if area:
                areas.setdefault(target, set()).add(area)
            if area == "all" and cause == "container-not-found":
                absent_errors[target] = absent_errors.get(target, 0) + 1
            else:
                other_errors.add(target)
            if area in _ADCS_ENUMERATION_AREAS and read > 0:
                partial.add(target)
            continue
        fact = adcs_row_fact(ep)
        if fact is not None and fact.kind == "gap":
            rows.append((target, ep, "gap"))
        else:
            rows.append((target, ep, "other"))
            evidence_targets.add(target)
    unread = {
        t for t, a in areas.items()
        if ("all" in a or _ADCS_ENUMERATION_AREAS <= a) and t not in evidence_targets and t not in partial
    }
    absent = {t for t in absent_errors if t not in other_errors and t not in evidence_targets}
    waived: Set[int] = set()
    not_assessed = 0
    for target, ep, kind in rows:
        if kind == "error" or (kind == "gap" and target in unread):
            not_assessed += 1
        if target in absent and kind in ("error", "gap"):
            waived.add(id(ep))
    return waived, not_assessed


# Phase 234 O-4: substrings that mark a post-quantum (ML-DSA / SLH-DSA, or a
# composite containing one) certificate key, matched after "_" -> "-" on the
# upper-cased name. Phase 234 review D-31 (IN-05) adds the pre-FIPS and other
# PQC signature names: DILITHIUM (oqs names before ML-DSA), FALCON / FN-DSA,
# and SPHINCS (SPHINCS+, the pre-FIPS SLH-DSA).
_PQC_CERT_KEY_TOKENS = (
    "ML-DSA", "MLDSA", "SLH-DSA", "SLHDSA", "DILITHIUM", "FALCON", "FN-DSA",
    "FNDSA", "SPHINCS",
)

# Phase 184.1 SCORE-01 D-06/D-07 — protocols that are not scanned assets and must be
# excluded from both the coverage numerator (assessed_crypto_count) and denominator
# (assessable_endpoint_count). ADVISORY rows are scanner self-reports (liveness-prepass,
# missing-extra notices, broker_scanner.py cleartext/credential advisories), not scanned
# endpoints. CLOSED originates in quirk/scanner/fingerprint.py for TIMEOUT / REFUSED /
# UNREACHABLE probes and is already filtered out of the client-facing inventory by
# quirk.reports.technical (its inv_eps CLOSED filter). This set is guarded at test-run time by
# tests/test_evidence_protocol_disposition.py, not by this comment — a new protocol
# literal must be classified there before it can be trusted here.
_NON_ASSET_PROTOCOLS = frozenset({"ADVISORY", "CLOSED"})
# Phase 229 D-20: public name for the closure live-row guard (the private name stays).
NON_ASSET_PROTOCOLS = _NON_ASSET_PROTOCOLS

# Phase 228 XSURF-08 (D-13/D-14/D-21). Sibling of quirk.engine.findings_evaluator.EMAIL_PROTOCOLS
# (kept local: importing quirk.engine here risks an import cycle). A test pins this set
# against email_scanner.EMAIL_PORTS so a new email label cannot escape the predicate.
_EMAIL_PROBE_PROTOCOLS = frozenset({"SMTP-STARTTLS", "SMTPS", "IMAP-STARTTLS", "IMAPS",
                                    "POP3-STARTTLS", "POP3S"})
# Phase 265 D-06: UNREACHABLE (no route, host/network down, DNS failure) counts like a
# closed port. Rows stored before Phase 265 carry no UNREACHABLE blocker, so they
# re-derive exactly as before.
# Phase 278 D-57: NOT_ASSESSED is a mail port no probe was made on (no scanner worker was free). It is read
# like an unanswered probe, so it ticks no counter, no coverage and no inventory.
# Phase 278-09b D-61: NOT_ANSWERED is a mail port that accepted the connection and gave no usable greeting (an SMTP 4xx, an
# IMAP BYE, a POP3 -ERR, a close before it): a server limiting connections. Read like an unanswered probe too.
_NO_RESPONSE_BLOCKERS = frozenset({"CONNECTION_REFUSED", "TIMEOUT", "UNREACHABLE", "NOT_ASSESSED", "NOT_ANSWERED"})

# Phase 246 code review CR-01: broker TLS protocol literals (upper-cased, as
# `proto` is below). A row here stamped sslyze_fallback == "api_error" with no
# tls_version is the D-20 sslyze API-error row: TLS was never assessed on that
# port. The marker, not scan_error, is the key (review iteration 2 CR-01): a
# REDIS-TLS row with a scan_error (Redis does not use sslyze) is pre-existing
# behaviour and must keep scoring exactly as it did before Phase 246.
# Phase 278 D-64: a broker row with no sslyze result because no worker was free or the run did not finish
# assessed no TLS either, and is read exactly like the api-error row (``quirk.scanner.sslyze_compat``).
_NOT_ASSESSED_FALLBACKS = frozenset({"api_error", "no_sslyze_slot", "sslyze_timeout"})
_BROKER_TLS_PROTOCOLS = frozenset({"KAFKA-TLS", "AMQPS", "AMQPS/AZURE-SERVICEBUS",
                                   "HTTPS/AWS-SQS", "REDIS-TLS"})


def _is_unanswered_email_probe(ep) -> bool:
    """True when a mail-port probe got no response at all (D-13/D-14/D-21).

    The service never spoke, so the row says nothing about plaintext. Every TIMEOUT is
    excluded because no persisted field separates a pre-banner from a post-banner timeout.
    The scanner still persists the row as the probe record; for scoring it is treated like
    CLOSED (excluded from coverage), so excluding it cannot raise the score by dilution.
    A row that negotiated TLS (non-empty tls_version) is never unanswered.
    """
    proto = str(getattr(ep, "protocol", "") or "").upper()
    if proto not in _EMAIL_PROBE_PROTOCOLS:
        return False
    blocker = str(getattr(ep, "tls_blocker_reason", "") or "")
    if blocker not in _NO_RESPONSE_BLOCKERS:
        return False
    return not (getattr(ep, "tls_version", "") or "")


# Phase 255 D-26: public name for the CBOM builder's non-inventory skip (the private name stays).
is_unanswered_email_probe = _is_unanswered_email_probe


_PROTOCOL_KEYS = ("TLS", "HTTP", "SSH", "UNKNOWN", "KERBEROS", "SAML", "DNSSEC",
                  "POSTGRESQL", "MYSQL", "RDS", "S3", "AZURE_BLOB", "KUBERNETES", "VAULT",
                  # closes cbom-intel-reports/IN-04 (Phase 77 D-10) — 6 scanner-emitted
                  # protocol keys per RESEARCH C-10 inventory.
                  "CONTAINER", "SOURCE", "AWS", "AZURE", "GCP", "CLOUD_SQL",
                  # Phase 94 — bearer-token and OpenAPI spec analysis protocols
                  "BEARER_TOKEN", "OPENAPI",
                  # Phase 95 CSIGN-01 — code-signing certificate inventory
                  "CODE_SIGNING",
                  # Phase 96 FUZZ-01 — active REST crypto-posture fuzzing findings
                  "REST_FUZZ",
                  # Phase 188 SCORE-06 RQ-1 — widen to count the email/broker
                  # data-in-motion protocol literals the motion_email_*/motion_broker_*
                  # counter block above (Phase 34) already branches on, so
                  # data_in_motion has an honest assessed-signal for scoring.py's
                  # exclude-and-rescale predicate. Closes the blind spot documented in
                  # tests/test_evidence_coverage_regression.py's own docstring.
                  "SMTP-STARTTLS", "SMTPS", "IMAPS", "IMAP-STARTTLS", "POP3S",
                  "POP3-STARTTLS", "KAFKA-PLAIN", "KAFKA-TLS", "AMQP-PLAIN", "AMQPS",
                  "AMQPS/AZURE-SERVICEBUS", "HTTPS/AWS-SQS", "REDIS-PLAIN", "REDIS-TLS",
                  # Phase 188 review WR-01 — SMIME/ADCS identity evidence rows must
                  # register in protocol_counts so scoring.py's identity_trust
                  # assessed-predicate can see them: ADCS coverage-gap/ESC rows carry
                  # no cert_not_after (certs_observed stays 0), so an ADCS-only scan
                  # was marked "identity unassessed" while its adcs_* penalties were
                  # computed and discarded, rescaling the headline UPWARD.
                  "SMIME", "ADCS")


def _as_utc_naive(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def _to_iso_z(dt: datetime) -> str:
    return _as_utc_naive(dt).isoformat() + "Z"


def _resolve_reference_utc(endpoints: Iterable[Any], reference_utc: Optional[datetime]) -> datetime:
    if reference_utc is not None:
        return _as_utc_naive(reference_utc)

    latest: Optional[datetime] = None
    for ep in endpoints:
        scanned_at = getattr(ep, "scanned_at", None)
        if not isinstance(scanned_at, datetime):
            continue
        v = _as_utc_naive(scanned_at)
        if latest is None or v > latest:
            latest = v

    return latest if latest is not None else datetime(1970, 1, 1)


def _finding_targets(findings: Iterable[Mapping[str, Any]], wanted_title: str) -> Set[Tuple[str, int]]:
    # Phase 211-02: translate each finding's title through the dashboard ->
    # CLI title bridge before comparing. `wanted_title` at every call site
    # stays the CLI-canonical string, so this is a genuine no-op for the CLI
    # pipeline (canonical_cli_title() returns None for CLI titles, or the
    # same string for the three identity-mapped rows) while letting
    # dashboard-vocabulary findings ("Unencrypted HTTP service", etc.) match
    # the same CLI-canonical `wanted_title` a caller passes in.
    out: Set[Tuple[str, int]] = set()
    for f in findings:
        raw_title = f.get("title") or ""
        title = canonical_cli_title(raw_title) or raw_title
        if title != wanted_title:
            continue
        host = str(f.get("host") or "")
        port = int(f.get("port") or 0)
        out.add((host, port))
    return out


# D-25: findings in these categories are real and are counted in
# totals.findings and finding_severity_counts, but they do not feed the
# readiness score, roadmap high-impact item or what-if lifts. Those read
# scored_finding_severity_counts instead.
SCORE_NEUTRAL_FINDING_CATEGORIES = frozenset({"config_advisory"})


def build_evidence_summary(
    endpoints: Iterable[Any],
    findings: Optional[Iterable[Mapping[str, Any]]] = None,
    *,
    expiring_days: int = 30,
    reference_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    endpoint_list = list(endpoints)
    finding_list = list(findings) if findings is not None else []
    # Phase 45 / D-07: coverage_gap findings are pure information and MUST NOT
    # affect totals.findings, finding_severity_counts, or any downstream score
    # weighting (scoring.py reads finding_severity_counts; confidence.py and
    # roadmap.py read this evidence dict). Filter them out at the source.
    finding_list = [
        f for f in finding_list
        if not (isinstance(f, Mapping) and f.get("category") == "coverage_gap")
    ]
    ref_utc = _resolve_reference_utc(endpoint_list, reference_utc)
    expiring_cutoff = ref_utc + timedelta(days=max(0, int(expiring_days)))

    protocol_counts = {k: 0 for k in _PROTOCOL_KEYS}
    cert_key_type_counts = {"RSA": 0, "ECDSA": 0, "PQC": 0}
    tls_enum_success_count = 0
    # Phase 257 SCORE-20 (F5): TLS rows that are not PQC probe rows; the
    # tls_enum_coverage_ratio denominator.
    tls_enum_row_count = 0

    certs_observed = 0
    cert_expired_count = 0
    cert_expiring_count = 0
    cert_self_signed_count = 0

    scan_error_count = 0
    # Phase 245 SCORE-12 (D-06): scan_error rows split into probe failures and
    # advisory-only coverage skips; a NULL category is a probe failure.
    probe_error_count = 0
    advisory_only_error_rows = 0
    mtls_targets: Set[Tuple[str, int]] = set()

    # Phase 184.1 SCORE-01 D-01/D-02 — coverage-ratio inputs. Denominator is real scan
    # targets only (excludes ADVISORY/CLOSED per D-06/D-07); numerator additionally
    # excludes UNKNOWN and scan_error rows (D-05/D-09) but keeps reached-but-no-crypto
    # rows such as a failed SMTP-STARTTLS handshake (D-04) and plaintext HTTP (D-08).
    assessed_crypto_count = 0
    assessable_endpoint_count = 0
    # Phase 234 D-11: Kerberos rows the KDC answered without etype data.
    kerberos_placeholder_count = 0
    # Phase 234 review D-30: Kerberos rows that carry a scan_error.
    kerberos_scan_error_count = 0
    # Phase 246 review CR-01: broker TLS rows with a scan_error and no TLS data.
    motion_broker_scan_error_count = 0
    # Phase 246 review WR-01: the same rows, kept out of scan_error's rate.
    sslyze_api_error_rows = 0

    identity_weak_etype_count = 0
    saml_weak_signing_count = 0
    # Phase 210 / D-03: this counter iterates raw CryptoEndpoint rows directly and
    # shares no state with finding_severity_counts (built from finding_list below) -
    # the finding-emission dedupe in evaluate_identity_endpoints() (plan 210-02) does
    # not reach it, so a SAML IdP publishing one weak certificate under two `use`
    # KeyDescriptors would otherwise double-count here too. Dedupe on the same
    # (host, port, cert serial) key XSURF-01 established, via the shared parser.
    _seen_saml_certs: Set[Tuple[str, int, str]] = set()
    # Phase 278 D-12, D-13, D-33: the dedupe identities of the finding each identity counter stands for.
    _seen_smime: Set[Tuple[str, int, str]] = set()
    _seen_adcs: Set[Tuple[Any, ...]] = set()
    _seen_dnssec: Set[Tuple[str, int, str]] = set()
    dnssec_weak_algo_count = 0
    smime_weak_signing_count = 0
    smime_expired_count = 0
    smime_weak_key_count = 0
    adcs_weak_template_count = 0
    adcs_misconfig_count     = 0
    adcs_weak_signing_count  = 0
    adcs_coverage_gap_count  = 0

    # DAR protocol counters (Phase 27+)
    dar_db_plaintext_count = 0    # PG ssl=off + MySQL SSL disabled
    dar_db_weak_ssl_count = 0     # MySQL weak cipher

    # Object storage DAR counters (Phase 28, per D-09)
    dar_storage_unencrypted_count = 0   # S3/unencrypted (HIGH)
    dar_storage_aws_managed_count = 0   # S3/sse-kms-aws + BLOB/platform-managed (MEDIUM)

    # Kubernetes DAR counters (Phase 29)
    dar_k8s_unencrypted_count = 0       # EKS/GKE/AKS unencrypted clusters (HIGH)
    dar_k8s_inaccessible_count = 0      # AKS/platform-managed, encryption-config-inaccessible, rbac-403 (MEDIUM)

    # Vault DAR counters (Phase 30, per D-11)
    dar_vault_weak_count = 0   # HIGH severity: PKI RSA<4096, PKI SHA-1, token auth, ldap auth

    # PQC-hybrid counters (Phase 90 PQC-02; split by Phase 257 SCORE-19 D-23).
    # pqc_hybrid_endpoint_count: non-ADVISORY rows carrying "pqc-hybrid-detected"
    # (the genuine-component path, a TLS row with X25519MLKEM768).
    # pqc_probe_inconclusive_count: ADVISORY rows carrying it (the old-OpenSSL
    # advisory-fallback path). The scorer does not read the second counter.
    pqc_hybrid_endpoint_count = 0
    pqc_probe_inconclusive_count = 0

    # Phase 94 — Bearer token and OpenAPI spec analysis counters (TOKEN-02, SCORE-01)
    bearer_token_weak_alg_count = 0     # BEARER_TOKEN endpoints with quantum-vulnerable declared algorithm
    # OpenAPI plaintext servers: one per (host, port) the spec declares over http://, loopback and
    # scan_error rows left out, so it equals the HIGH "API spec declares a plaintext HTTP server"
    # findings (Phase 278 D-09). Information only: no weight reads it, the finding's ceiling charges it.
    openapi_plaintext_server_count = 0

    # Phase 95 — Code-signing certificate weak algorithm counter (CSIGN-01, SCORE-01)
    codesign_weak_algo_count = 0        # CODE_SIGNING endpoints with RSA<2048/EC<256/SHA-1 (severity HIGH)

    # Phase 96 FUZZ-01/SCORE-01 — REST fuzz finding counter (CRITICAL/HIGH only; INFO excluded)
    # REST_FUZZ endpoints with STORED severity CRITICAL or HIGH. Information only since Phase 278 D-09/D-10:
    # it also counts stored rows that raise no finding (no observed marker), and no weight reads it.
    fuzz_finding_count = 0

    # Motion / data-in-motion counters (Phase 34)
    motion_email_starttls_missing_count = 0  # *-STARTTLS endpoints with no tls_version (handshake never completed)
    motion_email_plaintext_count = 0          # SMTPS/IMAPS/POP3S endpoints with no tls_version (implicit TLS unresponsive)
    motion_email_weak_cipher_count = 0        # email TLS with TLS_RSA_WITH_*, 3DES, RC4 (HIGH only, mirrors findings_evaluator.evaluate_email_endpoints)
    motion_broker_plaintext_count = 0         # KAFKA-PLAIN / AMQP-PLAIN / REDIS-PLAIN
    motion_broker_weak_tls_count = 0          # broker TLS with tls_version in {TLSv1, TLSv1.0, TLSv1.1, SSLv3}
    _seen_broker_weak_cipher: Set[Tuple[str, int]] = set()  # Phase 256 D-20
    _seen_broker_weak_tls: Set[Tuple[str, int]] = set()  # 256 review WR-04
    motion_broker_weak_cipher_count = 0       # broker TLS with weak cipher (HIGH only; the finding's own row predicate, weak_crypto.has_weak_tls_suite)

    # Phase 211-03 (DENOM-04 residual / 17-vs-18 divergence leg 2) — replaces
    # scoring.py's old `sev.get("LOW", 0)` severity-count proxy, which was
    # structurally 0 on the dashboard pipeline (no LOW severity emitted
    # there) and, on the CLI side, silently counted ANY LOW finding as
    # "legacy TLS present" -- inflated by any future unrelated LOW finding
    # class. This counter must NEVER be re-derived from findings; it reads
    # endpoint fields directly via the shared weak_crypto.has_any_legacy_tls()
    # predicate. Phase 255 D-22: that is the LOW-tier signal OR the HIGH-tier
    # is_max_legacy_tls(), the same two predicates the findings use, so an
    # SSL-only row (which the narrow TLS 1.0/1.1 signal misses) is counted and
    # never outscores a TLS 1.0-only one.
    legacy_tls_count = 0

    _adcs_waived_ids, adcs_not_assessed_count = adcs_target_states(endpoint_list)
    _smime_best = smime_representatives(endpoint_list)  # D-58: one row per certificate, most severe reason

    for ep in endpoint_list:
        host = str(getattr(ep, "host", "") or "")
        port = int(getattr(ep, "port", 0) or 0)

        proto = str(getattr(ep, "protocol", "") or "").upper()
        # Phase 228 XSURF-08 (D-13/D-21): refused / timed-out mail ports are skipped here,
        # before every counter, so they tick neither protocol_counts, coverage, nor motion.
        if _is_unanswered_email_probe(ep):
            continue
        # Phase 257 SCORE-20 (F5, RESEARCH Q4): the PQC probe's extra TLS row at
        # the same host:port as the real TLS row is not a distinct endpoint.
        # Kept in protocol_counts on purpose: that is a row count read by
        # reports, the CBOM and the dashboard. Kept in the legacy-TLS counter
        # (the row is TLSv1.3 only, so it never ticks it) and in
        # pqc_hybrid_endpoint_count (it is the intended signal). Excluded from
        # tls_enum_coverage_ratio and the coverage counters below.
        is_probe_row = is_pqc_probe_row(ep)
        if proto in protocol_counts:
            protocol_counts[proto] += 1

        # Phase 257 SCORE-19 (D-23): the old-OpenSSL ADVISORY row is not a hybrid
        # detection. It says the scanning host could not test the target; nothing
        # post-quantum was observed, so it earns neither the agility credit nor
        # relief from the "no post-quantum key exchange observed" ceiling.
        # PQC-02 D-05 counted it "so PQC-03 scoring works on old-OpenSSL hosts";
        # that predates the 999.115 ceiling, which turned a small bonus into a
        # ceiling lift decided by the scanning host's OpenSSL build.
        _ep_sd = str(getattr(ep, "service_detail", "") or "")
        if "pqc-hybrid-detected" in _ep_sd:
            if proto == "ADVISORY":
                pqc_probe_inconclusive_count += 1
            else:
                pqc_hybrid_endpoint_count += 1
        # Phase 257 SCORE-20 (F5): the probe row carries no enumeration, so
        # counting it halved the ratio for one hybrid server, cost confidence
        # and fired a false "Increase TLS enumeration coverage" roadmap item.
        if proto == "TLS" and not is_probe_row:
            tls_enum_row_count += 1
            if getattr(ep, "tls_supported_versions", "") or "":
                tls_enum_success_count += 1
        if proto == "TLS" and has_any_legacy_tls(
            getattr(ep, "tls_version", "") or "",
            getattr(ep, "tls_supported_versions", "") or "",
        ):
            legacy_tls_count += 1

        # Phase 246 review CR-01: a broker TLS row stamped
        # sslyze_fallback == "api_error" with no tls_version (the D-20 sslyze
        # API-error row) assessed no TLS. Counted here so the scorer's
        # data_in_motion gate subtracts it, the same way the identity gate
        # subtracts Kerberos error rows (D-30). Without it a broken sslyze made
        # data_in_motion assessed at a clean 25/25. Keyed on the marker only:
        # any other broker error row (e.g. a REDIS-TLS timeout) keeps its
        # pre-Phase-246 effect on the score. `==` on a str is MagicMock-safe.
        is_sslyze_api_error_row = (
            proto in _BROKER_TLS_PROTOCOLS
            and getattr(ep, "sslyze_fallback", None) in _NOT_ASSESSED_FALLBACKS
            and not (getattr(ep, "tls_version", "") or "")
        )
        # Phase 246 review WR-01 (D-10): the same row must not move the score
        # through any other term either. Before Phase 246 the broker dropped
        # that endpoint, so it is kept out of scan_error {count, rate} (the
        # hygiene / modern_tls scan-error penalty) and out of
        # assessable_endpoint_count. It still counts in totals.endpoints,
        # protocol_counts and probe_error (confidence, not score): the broken
        # probe stays visible, which is D-12's point.
        scan_error = getattr(ep, "scan_error", None)
        if is_sslyze_api_error_row:
            sslyze_api_error_rows += 1
        if scan_error:
            # Phase 257 SCORE-15 (D-12): scan_error {count, rate} counts only
            # scanned assets, by the same _NON_ASSET_PROTOCOLS rule the
            # coverage counters below use, so the two cannot drift. ADVISORY
            # rows (liveness pre-pass, connector outages, unreached brokers,
            # the old-OpenSSL PQC advisory) and CLOSED ports say nothing about
            # the estate's cryptography. probe_error (confidence) is unchanged:
            # a skipped or broken probe still lowers confidence.
            # Phase 278 D-15: an AD CS target with no AD CS containers is not a failed scan: its error row is
            # out of this count (it stays in probe_error and totals.endpoints).
            if (proto not in _NON_ASSET_PROTOCOLS and not is_sslyze_api_error_row
                    and id(ep) not in _adcs_waived_ids):
                scan_error_count += 1
            if is_advisory_only_error_row(ep):
                advisory_only_error_rows += 1
            else:
                probe_error_count += 1

        # Phase 234 D-11: a KERBEROS row with no scan_error and no `etype:`
        # service_detail is a placeholder (kerberos-no-preauth,
        # kerberos-etypes-unavailable-principal-unknown / -preauth-no-etype-info,
        # or an unreachable row without a recorded error). The KDC answered, so
        # it stays an assessable endpoint, but no crypto was assessed: it is
        # excluded from assessed_crypto_count and, in the scorer, from identity
        # presence. Every real etype row carries "etype:{id}:{name}:{sev}".
        is_kerberos_placeholder = (
            proto == "KERBEROS"
            and not scan_error
            and "etype:" not in _ep_sd
        )
        if is_kerberos_placeholder:
            kerberos_placeholder_count += 1
        # Phase 234 review D-30 (WR-01): a KERBEROS row that carries a
        # scan_error (kerberos-unreachable with a TCP error, a never-probed
        # invalid target, an unrecognised reply, a KRB-ERROR) has no etype
        # data either. It was already outside assessed_crypto_count; this
        # counter lets the scorer's identity gate subtract it as well, the
        # same way it subtracts D-11 placeholders. protocol_counts is never
        # edited, because reports, the CBOM and the dashboard read it.
        if proto == "KERBEROS" and scan_error:
            kerberos_scan_error_count += 1
        if is_sslyze_api_error_row:
            motion_broker_scan_error_count += 1

        # Phase 184.1 SCORE-01 D-01/D-02/D-05/D-06/D-07/D-09 — coverage counters.
        # Phase 246 review WR-01: a D-20 sslyze API-error row is not counted
        # (see is_sslyze_api_error_row above).
        # Phase 257 SCORE-20 (F5, RESEARCH Q4): a PQC probe row is not a
        # distinct endpoint, so it is in neither coverage counter.
        if (
            proto not in _NON_ASSET_PROTOCOLS
            and not is_sslyze_api_error_row
            and not is_probe_row
            and id(ep) not in _adcs_waived_ids
        ):
            assessable_endpoint_count += 1
            if proto != "UNKNOWN" and not scan_error and not is_kerberos_placeholder:
                assessed_crypto_count += 1

        blocker = str(getattr(ep, "tls_blocker_reason", "") or "")
        if blocker == "MTLS_REQUIRED":
            mtls_targets.add((host, port))

        key_alg = str(getattr(ep, "cert_pubkey_alg", "") or "").upper()
        cert_not_after = getattr(ep, "cert_not_after", None)
        # Phase 234 O-4: the PQC bucket is checked FIRST. Composite names
        # carry the classical half too ("rsa3072_mldsa44", an ECDSA-first
        # composite), so the RSA/EC prefix checks would otherwise claim them.
        # It is certificate-gated (the row carries a certificate expiry), so an
        # ML-DSA name on a KMS key, JWT or DNSSEC row never earns certificate
        # credit. RSA/ECDSA keep their meaning for non-score consumers. Since
        # Phase 255 (CLASS-03) a PQC leaf certificate reaches this bucket: the
        # TLS scanner names the key from the certificate's algorithm OID
        # (tls_scanner._record_leaf_cert) instead of failing on it.
        # Phase 234 review D-31 (IN-06): a PQC or composite NAME on a row with
        # no certificate lands in no bucket. It earns no certificate credit
        # (above), and it must not fall through to the RSA/EC prefix checks
        # either: "RSA3072_MLDSA44" on a KMS row used to count as an RSA
        # certificate key (the -8 and the PQC-certificate roadmap item for a
        # key that is not a certificate). Plain classical names keep their
        # bucket on any row, as before (KMS RSA keys still count).
        is_pqc_name = any(
            token in key_alg.replace("_", "-") for token in _PQC_CERT_KEY_TOKENS
        )
        if is_pqc_name:
            if isinstance(cert_not_after, datetime):
                cert_key_type_counts["PQC"] += 1
        elif key_alg.startswith("RSA"):
            cert_key_type_counts["RSA"] += 1
        elif key_alg.startswith(("EC", "ECDSA")):
            cert_key_type_counts["ECDSA"] += 1
        elif key_alg.startswith(("ED25519", "ED448", "EDDSA")):
            cert_key_type_counts["ECDSA"] += 1

        if isinstance(cert_not_after, datetime):
            certs_observed += 1
            na = _as_utc_naive(cert_not_after)
            if na < ref_utc:
                cert_expired_count += 1
            elif na <= expiring_cutoff:
                cert_expiring_count += 1

        subject = str(getattr(ep, "cert_subject", "") or "").strip()
        issuer = str(getattr(ep, "cert_issuer", "") or "").strip()
        if subject and issuer and subject == issuer:
            cert_self_signed_count += 1

        # Identity protocol counters (IDENT-01)
        if proto == "KERBEROS":
            sd = str(getattr(ep, "service_detail", "") or "")
            # service_detail format: "etype:{id}:{name}:{severity}"; the
            # shared predicate decides by etype family (A-01/A-04), not token.
            if kerberos_weak_etype(sd) is not None:
                identity_weak_etype_count += 1

        elif proto == "SAML":
            _saml_alg = str(getattr(ep, "cert_pubkey_alg", "") or "").upper()
            _saml_size = getattr(ep, "cert_pubkey_size", None)
            _saml_serial = _saml_cert_serial(str(getattr(ep, "service_detail", "") or ""))
            _saml_key = (str(getattr(ep, "host", "") or ""),
                         int(getattr(ep, "port", 0) or 0), _saml_serial)
            if _saml_serial is not None and _saml_key in _seen_saml_certs:
                pass
            else:
                if _saml_serial is not None:
                    _seen_saml_certs.add(_saml_key)
                if is_weak_cipher(_saml_alg):
                    saml_weak_signing_count += 1
                # Phase 255 D-08: same predicate as the evaluator's finding.
                elif is_weak_saml_key(_saml_alg, _saml_size):
                    saml_weak_signing_count += 1

        elif proto == "DNSSEC":
            # Phase 278 D-12, D-33: the finding's own classifier and grouping. Every condition of
            # the finding's table counts (weak algorithm, unsigned, SHA-1 DS, DS-MISMATCH, NSEC),
            # once per (host, port, title), so a KSK and a ZSK of one zone are one fact, a row with
            # a scan_error counts nothing, and there is no second list of weak names here.
            _dnssec_fact = dnssec_weak_fact(ep)
            if _dnssec_fact is not None and _dnssec_fact.key not in _seen_dnssec:
                _seen_dnssec.add(_dnssec_fact.key)
                dnssec_weak_algo_count += 1

        elif proto == "SMIME":
            # Phase 278 D-12, D-33: one certificate counts once, under the ONE reason its finding is
            # raised for (weak hash, else undersized RSA, else expired), so the three counters add
            # up to the S/MIME findings. A certificate in userCertificate and userSMIMECertificate
            # is one fact; EC-256 is not a weak key; a row with a scan_error counts nothing.
            _smime_fact = smime_row_fact(ep)
            if (_smime_fact is not None and _smime_fact.key not in _seen_smime
                    and _smime_best.get(_smime_fact.key) is ep):
                _seen_smime.add(_smime_fact.key)
                if _smime_fact.primary == "weak_hash":
                    smime_weak_signing_count += 1
                elif _smime_fact.primary == "weak_rsa":
                    smime_weak_key_count += 1
                else:
                    smime_expired_count += 1

        elif proto == "ADCS" and getattr(ep, "scan_error", None):
            # Phase 276 D-30: a not-assessed row carries a CA or template name
            # chosen by the directory; it must tick no AD CS counter (a CA
            # named "ESC1-CA" would otherwise count as a weak template). Its
            # scan error is counted above, once.
            pass

        elif proto == "ADCS":
            # Phase 278 D-13, D-36: matched on the delimited tokens of the detail by the finding's own
            # classifier, so a CA or template NAME that looks like a reason ticks nothing. A weak
            # signature hash or an undersized RSA key of a CA ticks the one signing counter (no new
            # weight). Each CA and template counts once, as the finding does. The coverage-gap rows
            # count one by one: the finding is one INFO per host and port (a named exception).
            _adcs_fact = adcs_row_fact(ep)
            if _adcs_fact is not None:
                if _adcs_fact.kind == "gap":
                    # D-43: the four gap rows beside a missing container say nothing about the estate.
                    if id(ep) not in _adcs_waived_ids:
                        adcs_coverage_gap_count += 1
                elif _adcs_fact.key not in _seen_adcs:
                    _seen_adcs.add(_adcs_fact.key)
                    if _adcs_fact.kind == "ca":
                        adcs_weak_signing_count += 1
                    elif _adcs_fact.variant == "ESC6":
                        adcs_misconfig_count += 1
                    else:
                        adcs_weak_template_count += 1
            # ADCS-UNREACH (adcs-unreachable|base=...) carries a scan_error and falls through to none
            # of the four counters: it is its own scan_error_category and a LOW finding.

        elif proto == "POSTGRESQL":
            if getattr(ep, "scan_error", None) == "insufficient-privilege":
                pass  # privilege gap — not a confirmed vulnerability
            else:
                sd = str(getattr(ep, "service_detail", "") or "")
                if "ssl-off" in sd:
                    dar_db_plaintext_count += 1

        elif proto == "MYSQL":
            sd = str(getattr(ep, "service_detail", "") or "")
            if "ssl-off" in sd:
                dar_db_plaintext_count += 1
            elif "-weak" in sd:
                dar_db_weak_ssl_count += 1

        elif proto == "RDS":
            sd = str(getattr(ep, "service_detail", "") or "")
            if "RDS/none" in sd:
                dar_db_plaintext_count += 1
            # RDS/sse-rds and RDS/sse-kms-* are positive posture — no penalty

        elif proto == "S3":
            sd = str(getattr(ep, "service_detail", "") or "")
            if "S3/unencrypted" in sd:
                dar_storage_unencrypted_count += 1
            elif "S3/sse-kms-aws" in sd:
                dar_storage_aws_managed_count += 1
            # S3/sse-s3 and S3/sse-kms-cmk are positive posture — no penalty

        elif proto == "AZURE_BLOB":
            sd = str(getattr(ep, "service_detail", "") or "")
            # BLOCK-04 / D-04: BLOB/platform-managed and BLOB/unknown share
            # the MEDIUM severity tier; both count toward aws_managed.
            if "BLOB/platform-managed" in sd or "BLOB/unknown" in sd:
                dar_storage_aws_managed_count += 1
            # BLOB/cmk is positive posture — no penalty

        elif proto == "KUBERNETES":
            sd = str(getattr(ep, "service_detail", "") or "")
            scan_err = str(getattr(ep, "scan_error", "") or "")
            if "/unencrypted" in sd:
                # Matches "EKS/unencrypted" and "GKE/unencrypted" (HIGH severity)
                dar_k8s_unencrypted_count += 1
            elif (scan_err == "insufficient-rbac-privileges"
                  or scan_err == "encryption-config-inaccessible"
                  or "encryption-config-inaccessible" in sd
                  or "/platform-managed" in sd):
                # Phase 29: connector emits scan_error='insufficient-rbac-privileges' for
                # RBAC 403 (K8S-03 path) and scan_error='encryption-config-inaccessible' via
                # _emit_inaccessible_finding (K8S-03 path). Service-detail substring
                # '/platform-managed' matches the AKS platform-managed case.
                dar_k8s_inaccessible_count += 1
            # EKS/encrypted, GKE/encrypted, AKS/kv-kms, secret-types-summary are positive/neutral

        elif proto == "VAULT":
            sev = str(getattr(ep, "severity", "") or "").upper()
            if sev == "HIGH":
                # Per D-11: only HIGH (PKI RSA<4096 / SHA-1, token auth, ldap auth)
                # increments dar_vault_weak_count. MEDIUM (exportable transit, userpass auth)
                # does NOT increment.
                dar_vault_weak_count += 1

        # ---- Phase 94 — Bearer token weak algorithm counter (TOKEN-02, SCORE-01) ----
        elif proto == "BEARER_TOKEN":
            # Phase 257 SCORE-16 (D-16/D-17): count a declared algorithm the CBOM
            # classifier rates quantum-vulnerable or does not recognise
            # (is_weak_bearer_alg). ML-DSA / SLH-DSA tokens are not counted.
            # alg:none is the separate CRITICAL "Bearer token is unsigned (alg:none)"
            # (findings_evaluator.evaluate_bearer_token_endpoints); a missing alg is stored
            # as cert_pubkey_alg=None so it is not counted here either (Phase 230 D-15,
            # no double count). HS256/HS384/HS512 stay counted because the classifier
            # rates HMAC level 0; that policy is owned by ledger row
            # 261206-classifier-symmetric-hash-level-inconsistencies, not this counter.
            _bt_alg = str(getattr(ep, "cert_pubkey_alg", "") or "")
            if is_weak_bearer_alg(_bt_alg):
                bearer_token_weak_alg_count += 1

        # ---- Phase 94 — OpenAPI plaintext server counter (SCORE-01) ----
        elif proto == "OPENAPI":
            # Phase 278 D-09: counted after the loop from the shared row reader, so the counter
            # equals the HIGH findings (one per host and port, loopback and scan_error rows left out).
            pass

        # ---- Phase 95 — Code-signing weak algorithm counter (CSIGN-01, SCORE-01) ----
        elif proto == "CODE_SIGNING":
            # Increment when the scanner embedded a "weak" token in service_detail —
            # set by codesign_scanner._classify_codesign_severity() for HIGH findings
            # (RSA<2048, EC<256, SHA-1).  SAFE endpoints carry no "weak" token.
            # WR-03: match the delimited "|weak" token, not a bare "weak" substring —
            # otherwise a subject DN like "CN=weak-signing-lab" embedded in service_detail
            # would false-positive. The scanner appends "|weak" only for HIGH findings.
            _cs_segments = str(getattr(ep, "service_detail", "") or "").lower().split("|")
            if "weak" in _cs_segments:
                codesign_weak_algo_count += 1

        # ---- Phase 96 FUZZ-01/SCORE-01 — REST fuzz finding counter ----
        elif proto == "REST_FUZZ":
            # Increment only for CRITICAL or HIGH severity findings.
            # INFO probe_skipped rows (e.g. no public key for alg-confusion) are excluded
            # to prevent informational advisory rows from inflating the agility signal.
            _rf_sev = str(getattr(ep, "severity", "") or "").upper()
            if _rf_sev in ("CRITICAL", "HIGH"):
                fuzz_finding_count += 1

        # ---- Motion (Phase 34) — broker plaintext listeners ----
        elif proto in {"KAFKA-PLAIN", "AMQP-PLAIN", "REDIS-PLAIN"}:
            motion_broker_plaintext_count += 1

        # ---- Motion (Phase 34) — broker TLS endpoints ----
        elif proto in {"KAFKA-TLS", "AMQPS", "AMQPS/AZURE-SERVICEBUS",
                       "HTTPS/AWS-SQS", "REDIS-TLS"}:
            tls_v = str(getattr(ep, "tls_version", "") or "").upper()
            # 256 review WR-04: count once per (host, port), as the
            # weak-cipher counter below does, so a stored scan holding
            # duplicate broker rows for one endpoint (written before the D-20
            # scan-time merge) re-derives like a new scan.
            _bt = (str(getattr(ep, "host", "") or ""),
                   int(getattr(ep, "port", 0) or 0))
            if is_legacy_tls_version(tls_v) and _bt not in _seen_broker_weak_tls:
                _seen_broker_weak_tls.add(_bt)
                motion_broker_weak_tls_count += 1
            # Phase 278 D-18/D-35/D-40: the finding's own row predicate (a weak verdict, also
            # with no version, or a flagged stored suite), so no charge lacks a finding.
            if has_weak_tls_suite(ep):
                # Phase 256 D-20: one weak-cipher broker endpoint per
                # (host, port), so a stored scan holding duplicate rows from
                # the shared override port re-derives like a new scan.
                _bk = (str(getattr(ep, "host", "") or ""),
                       int(getattr(ep, "port", 0) or 0))
                if _bk not in _seen_broker_weak_cipher:
                    _seen_broker_weak_cipher.add(_bk)
                    motion_broker_weak_cipher_count += 1

        # ---- Motion (Phase 34) — email STARTTLS protocols ----
        elif proto in {"SMTP-STARTTLS", "IMAP-STARTTLS", "POP3-STARTTLS"}:
            tls_v = str(getattr(ep, "tls_version", "") or "")
            # Phase 278 D-19/D-35/D-40: the finding's own row predicate, so no charge lacks a finding. A
            # weak verdict counts as a weak cipher whether or not the row has a version (a server that
            # speaks only TLS 1.0 or 1.1 stores none): it is never "STARTTLS missing".
            if has_weak_tls_suite(ep):
                motion_email_weak_cipher_count += 1
            elif not tls_v:
                # A1 verified: email_scanner.py always sets ep.protocol = protocol_label
                # even on STARTTLS failure; tls_version stays empty → ticks the counter.
                # Refused/timed-out probes never reach here (skipped above, Phase 228).
                motion_email_starttls_missing_count += 1

        # ---- Motion (Phase 34) — email implicit-TLS protocols ----
        elif proto in {"SMTPS", "IMAPS", "POP3S"}:
            tls_v = str(getattr(ep, "tls_version", "") or "")
            if has_weak_tls_suite(ep):  # Phase 278 D-19/D-35/D-40, as above
                motion_email_weak_cipher_count += 1
            elif not tls_v:
                # A2 verified: rows with an empty tls_version reaching here are answered-but-
                # failed probes; refused/timed-out ports are skipped above (Phase 228).
                motion_email_plaintext_count += 1

    plaintext_http_targets = _finding_targets(finding_list, "Plaintext HTTP service detected")
    http_on_tls_port_targets = _finding_targets(finding_list, "HTTP on TLS-designated port")
    mtls_targets |= _finding_targets(finding_list, "mTLS required")

    finding_severity_counter = Counter(str(f.get("severity") or "INFO").upper() for f in finding_list)
    finding_severity_counts = {
        "CRITICAL": finding_severity_counter.get("CRITICAL", 0),
        "HIGH": finding_severity_counter.get("HIGH", 0),
        "MEDIUM": finding_severity_counter.get("MEDIUM", 0),
        "LOW": finding_severity_counter.get("LOW", 0),
        "INFO": finding_severity_counter.get("INFO", 0),
    }

    scored_counter = Counter(
        str(f.get("severity") or "INFO").upper()
        for f in finding_list
        if not (
            isinstance(f, Mapping)
            and f.get("category") in SCORE_NEUTRAL_FINDING_CATEGORIES
        )
    )
    scored_finding_severity_counts = {
        k: scored_counter.get(k, 0)
        for k in ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO")
    }

    _openapi_rows = [
        ep for ep in endpoint_list if str(getattr(ep, "protocol", "") or "").upper() == "OPENAPI"
    ]
    openapi_plaintext_server_count = len({
        (fact.host, fact.port) for fact in read_openapi_rows(_openapi_rows).plaintext if not fact.loopback
    }) if _openapi_rows else 0

    total_endpoints = len(endpoint_list)
    # Phase 246 review WR-01: D-20 sslyze API-error rows are outside both the
    # scan_error count and its denominator, as if the endpoint were dropped.
    # Phase 257 SCORE-15 (D-12): the denominator is assessable_endpoint_count,
    # which already excludes _NON_ASSET_PROTOCOLS rows and sslyze API-error
    # rows, so the count can never exceed it and the rate stays in [0, 1].
    scan_error_rate = (
        round((scan_error_count / assessable_endpoint_count), 4)
        if assessable_endpoint_count else 0.0
    )
    # D-06 (amended): probe rows = all rows minus advisory-only error rows, so the
    # rate is a share of rows that were probed; one row counts once.
    probe_rows = total_endpoints - advisory_only_error_rows
    probe_error_rate = round((probe_error_count / probe_rows), 4) if probe_rows else 0.0
    # Phase 257 SCORE-20 (F5): TLS rows minus PQC probe rows, not
    # protocol_counts["TLS"] (which keeps the probe row as a row count).
    tls_total = tls_enum_row_count
    tls_enum_coverage_ratio = round((tls_enum_success_count / tls_total), 4) if tls_total else 1.0

    return {
        "evidence_schema_version": EVIDENCE_SCHEMA_VERSION,
        "reference_utc": _to_iso_z(ref_utc),
        "expiring_within_days": max(0, int(expiring_days)),
        "totals": {
            "endpoints": total_endpoints,
            "findings": len(finding_list),
        },
        "protocol_counts": protocol_counts,
        "assessed_crypto_count": assessed_crypto_count,
        "assessable_endpoint_count": assessable_endpoint_count,
        "kerberos_placeholder_count": kerberos_placeholder_count,
        "kerberos_scan_error_count": kerberos_scan_error_count,
        "motion_broker_scan_error_count": motion_broker_scan_error_count,
        "plaintext_http_count": len(plaintext_http_targets),
        "http_on_tls_port_count": len(http_on_tls_port_targets),
        "mtls_present_count": len(mtls_targets),
        "legacy_tls_count": legacy_tls_count,
        "cert_key_type_counts": cert_key_type_counts,
        "certificate_observations": {
            "certs_observed": certs_observed,
            "expired_count": cert_expired_count,
            "expiring_count": cert_expiring_count,
            "self_signed_count": cert_self_signed_count,
        },
        "scan_error": {
            "count": scan_error_count,
            "rate": scan_error_rate,
        },
        "probe_error": {
            "count": probe_error_count,
            "rate": probe_error_rate,
        },
        "tls_enum_coverage_ratio": tls_enum_coverage_ratio,
        "tls_enum_coverage_pct": round(tls_enum_coverage_ratio * 100.0, 2),
        "finding_severity_counts": finding_severity_counts,
        "scored_finding_severity_counts": scored_finding_severity_counts,
        "identity_weak_etype_count": identity_weak_etype_count,
        "saml_weak_signing_count": saml_weak_signing_count,
        "dnssec_weak_algo_count": dnssec_weak_algo_count,
        "smime_weak_signing_count": smime_weak_signing_count,
        "smime_expired_count":      smime_expired_count,
        "smime_weak_key_count":     smime_weak_key_count,
        "adcs_weak_template_count": adcs_weak_template_count,
        "adcs_misconfig_count":     adcs_misconfig_count,
        "adcs_weak_signing_count":  adcs_weak_signing_count,
        "adcs_coverage_gap_count":  adcs_coverage_gap_count,
        "adcs_not_assessed_count":  adcs_not_assessed_count,
        "identity_kerberos_weak_etype_ratio": round(identity_weak_etype_count / total_endpoints, 4) if total_endpoints else 0.0,
        "identity_saml_weak_signing_ratio": round(saml_weak_signing_count / total_endpoints, 4) if total_endpoints else 0.0,
        "identity_dnssec_weak_algo_ratio": round(dnssec_weak_algo_count / total_endpoints, 4) if total_endpoints else 0.0,
        "dar_db_plaintext_count": dar_db_plaintext_count,
        "dar_db_weak_ssl_count": dar_db_weak_ssl_count,
        "dar_db_plaintext_ratio": round(dar_db_plaintext_count / total_endpoints, 4) if total_endpoints else 0.0,
        "dar_db_weak_ssl_ratio": round(dar_db_weak_ssl_count / total_endpoints, 4) if total_endpoints else 0.0,
        "dar_storage_unencrypted_count": dar_storage_unencrypted_count,
        "dar_storage_aws_managed_count": dar_storage_aws_managed_count,
        "dar_storage_unencrypted_ratio": round(dar_storage_unencrypted_count / total_endpoints, 4) if total_endpoints else 0.0,
        "dar_storage_aws_managed_ratio": round(dar_storage_aws_managed_count / total_endpoints, 4) if total_endpoints else 0.0,
        "dar_k8s_unencrypted_count": dar_k8s_unencrypted_count,
        "dar_k8s_inaccessible_count": dar_k8s_inaccessible_count,
        "dar_k8s_unencrypted_ratio": round(dar_k8s_unencrypted_count / total_endpoints, 4) if total_endpoints else 0.0,
        "dar_k8s_inaccessible_ratio": round(dar_k8s_inaccessible_count / total_endpoints, 4) if total_endpoints else 0.0,
        "dar_vault_weak_count": dar_vault_weak_count,
        "dar_vault_weak_ratio": round(dar_vault_weak_count / total_endpoints, 4) if total_endpoints else 0.0,
        "motion_email_starttls_missing_count": motion_email_starttls_missing_count,
        "motion_email_plaintext_count": motion_email_plaintext_count,
        "motion_email_weak_cipher_count": motion_email_weak_cipher_count,
        "motion_broker_plaintext_count": motion_broker_plaintext_count,
        "motion_broker_weak_tls_count": motion_broker_weak_tls_count,
        "motion_broker_weak_cipher_count": motion_broker_weak_cipher_count,
        # D-02: ratio numerator folds plaintext + starttls_missing into a single weight
        "motion_email_plaintext_ratio": round(
            (motion_email_plaintext_count + motion_email_starttls_missing_count)
            / total_endpoints, 4) if total_endpoints else 0.0,
        "motion_email_weak_cipher_ratio": round(
            motion_email_weak_cipher_count / total_endpoints, 4) if total_endpoints else 0.0,
        "motion_broker_plaintext_ratio": round(
            motion_broker_plaintext_count / total_endpoints, 4) if total_endpoints else 0.0,
        "motion_broker_weak_tls_ratio": round(
            motion_broker_weak_tls_count / total_endpoints, 4) if total_endpoints else 0.0,
        "motion_broker_weak_cipher_ratio": round(
            motion_broker_weak_cipher_count / total_endpoints, 4) if total_endpoints else 0.0,
        # PQC-03 agility bonus + 999.115 ceiling input: observed hybrid rows only
        # (Phase 257 SCORE-19 D-23).
        "pqc_hybrid_endpoint_count": pqc_hybrid_endpoint_count,
        # Phase 257 SCORE-19 (1.7.0): old-OpenSSL advisory rows; not read by the scorer.
        "pqc_probe_inconclusive_count": pqc_probe_inconclusive_count,
        # Phase 94 SCORE-01 — bearer token and OpenAPI agility signals
        "bearer_token_weak_alg_count": bearer_token_weak_alg_count,
        "openapi_plaintext_server_count": openapi_plaintext_server_count,
        "agility_weak_jwt_alg_ratio": round(bearer_token_weak_alg_count / total_endpoints, 4) if total_endpoints else 0.0,
        # Phase 95 SCORE-01 — code-signing cert weak algorithm agility signal
        "codesign_weak_algo_count": codesign_weak_algo_count,
        "agility_codesign_weak_algo_ratio": round(codesign_weak_algo_count / total_endpoints, 4) if total_endpoints else 0.0,
        # Phase 96 FUZZ-01 — REST fuzz CRITICAL/HIGH stored-row count (information only, Phase 278 D-09)
        "fuzz_finding_count": fuzz_finding_count,
    }
