"""FastAPI-free dashboard finding derivation (Phase 236 D-10).

The derivation block that used to live in ``routes/scan.py``.  It must stay
FastAPI-free: ``quirk.notify.dispatcher`` and the CLI scheduler import it
without the ``[dashboard]`` extra installed.  Never import fastapi, starlette,
``quirk.dashboard.api.deps`` or ``middleware.auth`` here.  ``routes/scan.py``
re-exports every public name for backward compatibility.

Phase 272 D-05: four finding identities exist, and this module owns one of them.

| Identity | Used by | Changes in 272? |
|---|---|---|
| ``finding_key`` | one finding within one derived list; storyline, drawer | added |
| ticket fingerprint (270) | Jira label / ServiceNow correlation_id | no; it is the key's base |
| ``compute_fingerprint`` | ``RemediationItemFingerprint``, closure, storyline theme join | no |
| ``trends.finding_key`` tuple | Compare, Trends, notify diff across scans | no |

``finding_key`` is unique within ONE derived list only (a ``-N`` suffix breaks
base collisions), so a segment-filtered derivation can suffix differently from
the unfiltered one. ``quirk.intelligence.trends.finding_key`` is a different
function that returns a tuple; it is not this key (Pitfall 4).
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

# RVW-002: share the report engine's tri-state chain-verification logic rather
# than reimplementing it here. Two implementations of 'did the chain verify?'
# is how the two surfaces drifted apart in the first place.
from quirk.engine.findings_evaluator import (
    _chain_verified,
    cert_key_quantum_findings,
    evaluate_container_endpoints,
    evaluate_identity_endpoints,
    evaluate_protocol_service_endpoints_with_rows,
    legacy_suite_findings,
    report_dedupe_key,
    report_endpoint_findings,
    rest_fuzz_findings,
    suppressed_http_creds_rows,
    rewrite_http_findings,
    scan_error_findings,
    severity_outranks,
    scan_error_is_terminal,
    ssh_advisory_findings,
    unknown_service_findings,
)
from quirk.dashboard.api._timestamp_utils import SESSION_BRACKET
from quirk.dashboard.api.finding_source import source_for_row
from quirk.dashboard.api.finding_title_bridge import canonical_cli_title
from quirk.util.ports import WELL_KNOWN_TLS_PORTS
# Phase 238 WR-07: the TLS-row predicates shared with the evaluator and closure.
from quirk.util.tls_rows import mtls_required_variant, runs_tls_certificate_checks
from quirk.dashboard.api.schemas import FindingItem, IdentityCheckState, IdentityFinding
from quirk.models import CryptoEndpoint
from quirk.ticketing.base import TicketingChannel
from quirk.util.weak_crypto import (
    has_legacy_tls_versions_signal,
    is_max_legacy_tls,
    is_undersized_ecdsa,
    is_undersized_rsa,
    is_weak_signature_hash,
    max_legacy_version,
)
from quirk.scanner.jwt_scanner import ADVISORY_JWKS_VERIFY_DISABLED

_QS_DISPLAY = {
    "quantum-safe": "Safe",
    "quantum-vulnerable": "Vulnerable",
    "hybrid": "At Risk",
    "unknown": "Unknown",
}


# Phase 272 D-02: one severity rank, shared by the sorts below and the key order.
_SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}

# Phase 272 D-02: the finding_key contract (64 hex, optional -N collision suffix).
# routes validate a path parameter against this; never rely on Path(pattern=).
# 272 IN-04: ends in \Z, not $, so .match cannot accept a trailing newline.
FINDING_KEY_RE = re.compile(r"^[0-9a-f]{64}(-[1-9][0-9]*)?\Z")


def _natural(s: str):
    # 256 review R3-WR-02: digit runs compare as numbers, so the text
    # naming the weakest row wins (512 < 768 < 1024; TLSv1 < TLSv1.1).
    # No int(): digit runs come from untrusted row text, and Python 3.11+ raises
    # ValueError past 4300 digits. A stripped run compares by length then text,
    # which is numeric order with no limit; the raw run keeps the tuple total.
    parts = re.split(r"([0-9]+)", s or "")
    return tuple(
        (0, len(d), d, t) if k % 2 else (1, 0, t, t)
        for k, t in enumerate(parts)
        for d in [(t.lstrip("0") or "0") if k % 2 else ""]
    )


def base_finding_key(host, port, title, instance) -> str:
    """Phase 272 D-01: the base identity of one finding.

    Phase 270's ticket fingerprint over the canonical title; never hashed here.
    Instance-less findings equal ``TicketingChannel.compute_fingerprint``.
    """
    return TicketingChannel.compute_ticket_fingerprint({
        "host": host,
        "port": port,
        "title": canonical_cli_title(title) or title,
        "instance": instance,
    })


def _member_order(f: FindingItem):
    """Total order inside one colliding group (D-02).

    The D-02 fields come first; title and the canonical JSON are the tail that
    makes the order total.  None of it reads the clock or the input order.
    """
    return (
        (f.id is None, f.id or 0),
        f.segment or "",
        f.sensor_id or "",
        _SEVERITY_ORDER.get(f.severity, 99),
        _natural(f.description),
        _natural(f.remediation),
        _natural(f.title),
        # Phase 279 D-18: the class is derived from the same facts as the text, so it is not a
        # tie-break of its own and a finding's key order cannot depend on it.
        json.dumps(f.model_dump(exclude={"finding_key", "quantum_risk_class"}), sort_keys=True,
                   default=str),
    )


def assign_finding_keys(items: list[FindingItem]) -> list[FindingItem]:
    """Phase 272 D-01/D-02: set a unique ``finding_key`` on every item.

    Pure function of the derived items.  The first member of a group sharing a
    base key keeps the bare base; the n-th (n >= 2) gets ``-n``.  Unique within
    ONE derived list only: a segment-filtered derivation can suffix differently.
    """
    groups: dict[str, list[FindingItem]] = {}
    for f in items:
        groups.setdefault(
            base_finding_key(f.host, f.port, f.title, f.instance), []
        ).append(f)
    for base, members in groups.items():
        members.sort(key=_member_order)
        for n, f in enumerate(members, start=1):
            f.finding_key = base if n == 1 else f"{base}-{n}"
    return items


def _evaluator_item(ep: CryptoEndpoint, d: dict) -> FindingItem:
    """Adapt one shared-evaluator finding dict to a FindingItem for ``ep``
    (Phase 256 D-12/D-14). The one place the dashboard takes ``title`` from an
    evaluator dict; the bridge extractor allows it here only.

    Phase 279 D-09/D-19/D-32: a source the builder set wins; otherwise it is the scanner of
    ``ep`` (``source_for_row``), never a blanket ``tls``."""
    return FindingItem(
        id=ep.id,
        host=ep.host,
        port=ep.port,
        severity=d["severity"],
        title=d["title"],
        protocol=ep.protocol,
        description=d.get("description"),
        remediation=d["recommendation"],
        quantum_risk=d.get("quantum_risk"),
        quantum_risk_class=d.get("quantum_risk_class"),  # Phase 279 D-18
        category=d.get("category"),
        # Phase 276 D-24: the builder's source and instance reach the item
        # (a dict without them takes the row's scanner and no instance).
        source=d.get("source") or source_for_row(ep),
        instance=d.get("instance"),
        sensor_id=ep.sensor_id,
        segment=ep.segment,
    )


def findings_for_endpoint(
    ep: CryptoEndpoint, *, suppress_http_creds: bool = False
) -> list[FindingItem]:
    """Every FindingItem one endpoint row yields.

    The single-endpoint slice of `_derive_findings` (Phase 202 / 202-03,
    D-06). Extracted so the storyline route's per-(id, title) lookup and the
    findings-list route share exactly one implementation of "what findings
    does this endpoint yield" — a second copy would drift exactly the way the
    dashboard and CLI finding vocabularies already have (see
    `quirk/dashboard/api/finding_title_bridge.py`, 202-01).

    Deliberately excludes the KERBEROS/SAML/DNSSEC identity-protocol skip and
    the cross-endpoint severity sort: both are loop-level concerns over the
    full endpoint list, not properties of a single endpoint, and both remain
    in `_derive_findings` below. `findings_for_endpoint` must be importable
    without importing the router.
    """
    now = datetime.now(tz=timezone.utc)
    findings: list[FindingItem] = []

    # JWKS fetched with verification disabled (225.1 SECH-05, score-neutral)
    if (ep.protocol or "").upper() == "ADVISORY" and (
        ep.service_detail == ADVISORY_JWKS_VERIFY_DISABLED
    ):
        findings.append(FindingItem(
            id=ep.id,
            host=ep.host,
            port=ep.port,
            severity="HIGH",
            title="JWKS fetched with TLS certificate verification disabled",
            protocol="ADVISORY",
            description=(
                "The JWKS was fetched with TLS certificate verification "
                "disabled (allow_insecure_jwks), so the keys could have been "
                "supplied by a network attacker."
            ),
            remediation=(
                "Install a certificate the scanner trusts on the JWKS "
                "endpoint and remove the allow_insecure_jwks setting."
            ),
            quantum_risk=None,
            category="config_advisory",
            source="jwt",
            sensor_id=ep.sensor_id,
            segment=ep.segment,
        ))

    # Phase 238 D-14: the post-handshake mTLS shape gets one INFO "mTLS
    # required"; the row falls through and keeps its certificate findings.
    # The handshake-blocked shape carries a scan_error, so the shared
    # ``scan_error_findings`` builder emits its INFO (Phase 256 D-15) and
    # no host:port holds two identical INFOs.
    if mtls_required_variant(ep) == "post_handshake":
        findings.append(FindingItem(
            id=ep.id,
            host=ep.host,
            port=ep.port,
            severity="INFO",
            title="mTLS required",
            protocol="TLS",
            description=(
                "The endpoint requires a client certificate (mTLS). QUIRK "
                "presented none, so the trust chain and onboarding flow should "
                "be validated out-of-band."
            ),
            remediation=(
                "Confirm client certificate requirements and document trust "
                "chain and onboarding process."
            ),
            quantum_risk=None,
            source="tls",
            sensor_id=ep.sensor_id,
            segment=ep.segment,
        ))

    # Phase 236 gap closure (XSURF-09, review WR-02) and Phase 256 D-15:
    # mirrors evaluate_endpoints, which sends every row with a scan error to
    # the shared scan-error builder before the HTTP and TLS checks, so an
    # errored row raises no HIGH/CRITICAL there. JWKS stays above this guard
    # because the report evaluates the JWKS advisory before it too.
    for _d in scan_error_findings(ep):
        findings.append(_evaluator_item(ep, _d))
    if scan_error_is_terminal(ep):
        return findings

    # Phase 271 D-06 (Phase 256 D-12 pattern): REST fuzz rows get their
    # findings from the builder the report calls, same order as
    # evaluate_endpoints, and stop here (they run no TLS certificate checks).
    if (ep.protocol or "") == "REST_FUZZ":
        # Phase 278 D-25: the list-level caller says the OPENAPI finding covers it.
        for _d in ([] if suppress_http_creds else rest_fuzz_findings(ep)):
            findings.append(_evaluator_item(ep, _d))
        return findings

    # Unencrypted HTTP
    if ep.protocol and ep.protocol.upper() == "HTTP":
        findings.append(FindingItem(
            id=ep.id,
            host=ep.host,
            port=ep.port,
            severity="HIGH",
            title="Unencrypted HTTP service",
            protocol="HTTP",
            description="Service is accessible over plaintext HTTP without TLS.",
            remediation="Enable TLS and redirect HTTP to HTTPS.",
            quantum_risk=None,
            source="service",  # Phase 279 D-19: found by service detection, not by the TLS scanner
            sensor_id=ep.sensor_id,
            segment=ep.segment,
        ))

    # Phase 256 OQ6: the SSH advisory and Unknown open service come from the
    # helpers the report calls.
    if ep.protocol == "SSH":
        for _d in ssh_advisory_findings(ep):
            findings.append(_evaluator_item(ep, _d))
    if ep.protocol == "UNKNOWN":
        for _d in unknown_service_findings(ep):
            findings.append(_evaluator_item(ep, _d))

    # Phase 228 D-05: the report gates its whole TLS block on the same
    # predicate. JWKS advisory and HTTP stay above the gate on purpose.
    if not runs_tls_certificate_checks(ep):
        return findings

    # Legacy TLS, two tiers (Phase 236 D-01/D-20). Both tiers use the shared
    # predicates in quirk.util.weak_crypto, the same ones the report calls, so
    # the surfaces cannot drift. The tiers are mutually exclusive.
    _tls_ver = ep.tls_version
    _tls_sup = getattr(ep, "tls_supported_versions", None)
    if is_max_legacy_tls(_tls_ver, _tls_sup):
        # D-05: title kept (today's ticket fingerprint); bridged to the report's
        # "Only legacy TLS versions offered (no TLS 1.2+)".
        # Phase 255 D-21: the version is derived (an empty tls_version is
        # inferred from the supported list), so the title never reads "None".
        _legacy_ver = max_legacy_version(_tls_ver, _tls_sup)
        findings.append(FindingItem(
            id=ep.id,
            host=ep.host,
            port=ep.port,
            severity="HIGH",
            title=f"Legacy TLS version: {_legacy_ver}",
            protocol="TLS",
            description=f"Server accepts {_legacy_ver} which is deprecated and insecure.",
            remediation="Disable TLSv1.0 and TLSv1.1. Enforce TLS 1.2 minimum, prefer TLS 1.3.",
            quantum_risk=None,
            source="tls",
            sensor_id=ep.sensor_id,
            segment=ep.segment,
        ))
    elif has_legacy_tls_versions_signal(_tls_ver, _tls_sup):
        # Bridged to the report's "Legacy TLS versions allowed (TLS 1.0/1.1)" (LOW).
        findings.append(FindingItem(
            id=ep.id,
            host=ep.host,
            port=ep.port,
            severity="LOW",
            title="Legacy TLS versions offered alongside TLS 1.2+",
            protocol="TLS",
            description="Server still offers TLS 1.0/1.1 alongside TLS 1.2+, which are deprecated.",
            remediation="Disable TLS 1.0 and TLS 1.1; keep TLS 1.2+ (prefer TLS 1.3).",
            quantum_risk=None,
            source="tls",
            sensor_id=ep.sensor_id,
            segment=ep.segment,
        ))

    # Weak cipher suites
    if ep.tls_weak_ciphers_present:
        findings.append(FindingItem(
            id=ep.id,
            host=ep.host,
            port=ep.port,
            severity="HIGH",
            title="Weak cipher suites enabled",
            protocol="TLS",
            description="Server accepts cipher suites with known weaknesses (RC4, DES, NULL, EXPORT, etc.).",
            remediation="Restrict cipher suites to ECDHE/DHE forward-secret suites with AES-GCM or ChaCha20.",
            quantum_risk=None,
            quantum_risk_class="At Risk",  # Phase 279 D-18: weak today, no sentence
            source="tls",
            sensor_id=ep.sensor_id,
            segment=ep.segment,
        ))

    # Expired certificate
    if ep.cert_not_after:
        cert_expiry = ep.cert_not_after
        if cert_expiry.tzinfo is None:
            cert_expiry = cert_expiry.replace(tzinfo=timezone.utc)
        days_to_expiry = (cert_expiry - now).days
        if days_to_expiry < 0:
            findings.append(FindingItem(
                id=ep.id,
                host=ep.host,
                port=ep.port,
                severity="CRITICAL",
                title="Certificate expired",
                protocol="TLS",
                description=f"Certificate expired {abs(days_to_expiry)} day(s) ago.",
                remediation="Renew the certificate immediately.",
                quantum_risk=None,
                source="tls",
                sensor_id=ep.sensor_id,
                segment=ep.segment,
            ))
        elif days_to_expiry < 30:
            findings.append(FindingItem(
                id=ep.id,
                host=ep.host,
                port=ep.port,
                severity="MEDIUM",  # Phase 228 D-01: matches the report
                title=f"Certificate expiring in {days_to_expiry} day(s)",
                protocol="TLS",
                description="Certificate expires within 30 days.",
                remediation="Renew certificate before expiry to avoid service interruption.",
                quantum_risk=None,
                source="tls",
                sensor_id=ep.sensor_id,
                segment=ep.segment,
            ))

    # RVW-002: title and severity are the report engine's, verbatim.
    # This used to read "Weak RSA key: N bits" at CRITICAL while
    # findings_evaluator called the same condition "TLS certificate uses
    # undersized RSA key" at HIGH — the operator console and the client
    # deliverable disagreeing about the same endpoint. Parity is asserted by
    # tests/test_finding_engine_parity.py. Phase 238 D-20: the condition is
    # the shared quirk.util.weak_crypto.is_undersized_rsa predicate (RSA /
    # RSA-PSS, 0 < size < 2048), so the two surfaces cannot drift again.
    if is_undersized_rsa(ep.cert_pubkey_alg, ep.cert_pubkey_size):
        findings.append(FindingItem(
            id=ep.id,
            host=ep.host,
            port=ep.port,
            severity="HIGH",
            title="TLS certificate uses undersized RSA key",
            protocol="TLS",
            description=(
                f"Certificate uses a {ep.cert_pubkey_size}-bit RSA key, below the "
                f"classical 2048-bit minimum."
            ),
            remediation=(
                f"RSA-{ep.cert_pubkey_size} is below the 2048-bit classical minimum. "
                f"Migrate to RSA-2048+ or ECDSA P-256 immediately."
            ),
            quantum_risk="Vulnerable",
            quantum_risk_class="Vulnerable",  # Phase 279 D-18
            source="tls",
            sensor_id=ep.sensor_id,
            segment=ep.segment,
        ))

    # RVW-002 / TLS-FIND-02 / TLS-FIND-03: self-signed and untrusted-CA.
    # The dashboard had neither detection, so an operator triaging in the
    # console never saw a finding the client's report did carry. Mutually
    # exclusive per D-04 — a self-signed cert is a strict subset of "chain
    # didn't verify", and emitting both is redundant noise. The untrusted-CA
    # branch fires only on an explicit False, never on an indeterminate None.
    _issuer = (ep.cert_issuer or "").strip()
    _subject = (ep.cert_subject or "").strip()
    if _issuer and _subject and _issuer == _subject:
        findings.append(FindingItem(
            id=ep.id,
            host=ep.host,
            port=ep.port,
            severity="HIGH",
            title="TLS certificate is self-signed",
            protocol="TLS",
            description=(
                "This certificate is self-signed and is not issued by a trusted "
                "certificate authority. Clients cannot verify the server's identity "
                "and are exposed to man-in-the-middle interception."
            ),
            remediation=(
                "Replace with a certificate issued by a trusted CA (public or "
                "internal PKI)."
            ),
            quantum_risk=None,
            source="tls",
            sensor_id=ep.sensor_id,
            segment=ep.segment,
        ))
    elif _issuer and _subject and _chain_verified(ep) is False:
        findings.append(FindingItem(
            id=ep.id,
            host=ep.host,
            port=ep.port,
            severity="MEDIUM",
            title="TLS certificate issued by untrusted CA",
            protocol="TLS",
            description=(
                "This certificate chains to a certificate authority not in the "
                "system trust store. Clients cannot verify the server's identity."
            ),
            remediation=(
                "Replace with a certificate from a publicly trusted CA, or add the "
                "issuing CA to the system trust store if it is an internal PKI."
            ),
            quantum_risk=None,
            source="tls",
            sensor_id=ep.sensor_id,
            segment=ep.segment,
        ))

    # DETECT-07 (Phase 238 D-17..D-19, D-28): weak leaf signature hash, as in
    # the report. HIGH for a CA-issued leaf, LOW for a self-signed leaf (its
    # trust problem already carries the HIGH above). Leaf only (D-19).
    _self_signed = bool(_issuer and _subject and _issuer == _subject)
    if is_weak_signature_hash(ep.cert_sig_alg) and not _self_signed:
        findings.append(FindingItem(
            id=ep.id,
            host=ep.host,
            port=ep.port,
            severity="HIGH",
            title="TLS certificate uses a weak signature hash",
            protocol="TLS",
            description=(
                f"Certificate is signed with {ep.cert_sig_alg.strip().upper()}, a hash "
                f"with practical collision attacks."
            ),
            remediation="Reissue the certificate with a SHA-256 or stronger signature.",
            quantum_risk=None,
            quantum_risk_class="At Risk",  # Phase 279 D-18: weak today, no sentence
            source="tls",
            sensor_id=ep.sensor_id,
            segment=ep.segment,
        ))
    elif is_weak_signature_hash(ep.cert_sig_alg):
        findings.append(FindingItem(
            id=ep.id,
            host=ep.host,
            port=ep.port,
            severity="LOW",
            title="TLS certificate uses a weak signature hash",
            protocol="TLS",
            description=(
                f"Self-signed certificate is signed with "
                f"{ep.cert_sig_alg.strip().upper()}; clients do not rely on a "
                f"self-signed signature for trust."
            ),
            remediation="Reissue the certificate with a SHA-256 or stronger signature.",
            quantum_risk=None,
            quantum_risk_class="At Risk",  # Phase 279 D-18
            source="tls",
            sensor_id=ep.sensor_id,
            segment=ep.segment,
        ))

    # Phase 236 D-04 (XSURF-11): an ECDSA key under 256 bits is HIGH, as in the
    # report; that row then skips the quantum-vulnerable MEDIUM so there is one
    # ECDSA finding per row. 256 review WR-06: the shared predicate, so a key
    # of unknown size (0) is not undersized on either surface.
    if is_undersized_ecdsa(ep.cert_pubkey_alg, ep.cert_pubkey_size):
        findings.append(FindingItem(
            id=ep.id,
            host=ep.host,
            port=ep.port,
            severity="HIGH",
            title="TLS certificate uses undersized ECDSA key",
            protocol="TLS",
            description=(
                f"Certificate uses a {ep.cert_pubkey_size}-bit ECDSA key, below the "
                f"P-256 classical minimum."
            ),
            remediation=(
                f"ECDSA-{ep.cert_pubkey_size} is below the P-256 classical minimum. "
                "Migrate to P-256+ immediately and plan migration to ML-DSA "
                "(FIPS 204) or SLH-DSA (FIPS 205)."
            ),
            quantum_risk="Vulnerable",
            quantum_risk_class="Vulnerable",  # Phase 279 D-18
            source="tls",
            sensor_id=ep.sensor_id,
            segment=ep.segment,
        ))

    # Phase 256 D-12/D-14: the quantum-vulnerable certificate-key MEDIUM and the
    # legacy-suite LOW come from the same helpers the report calls.
    for _d in cert_key_quantum_findings(ep) + legacy_suite_findings(ep):
        findings.append(_evaluator_item(ep, _d))

    return findings


def _derive_findings(endpoints: list[CryptoEndpoint]) -> list[FindingItem]:
    """Synthesize findings from CryptoEndpoint rows.

    Findings are not stored in a separate table — they are derived at query time
    from the state of each endpoint. Delegates the per-endpoint branch logic to
    `findings_for_endpoint` (Phase 202 / 202-03, D-06) so there is exactly one
    implementation; this function retains only the two loop-level concerns
    that are properties of the endpoint LIST, not of any single endpoint:
    the KERBEROS/SAML/DNSSEC/JWT identity-protocol skip (a cross-endpoint filter
    decision, handled exclusively by `_derive_identity_findings`) and the
    final severity sort (a property of the assembled list, not any one
    endpoint's findings).
    """
    return [f for f, _ep in _derive_findings_with_rows(endpoints)]


def _derive_findings_with_rows(endpoints) -> list[tuple[FindingItem, CryptoEndpoint]]:
    """``_derive_findings`` with each item's source row (the same order)."""
    pairs: list[tuple[FindingItem, CryptoEndpoint]] = []
    endpoints = list(endpoints)
    suppressed_creds = suppressed_http_creds_rows(endpoints)  # Phase 278 D-25

    for ep in endpoints:
        # D-03: skip identity protocol endpoints — handled exclusively by
        # _derive_identity_findings(); none of the TLS checks apply to them.
        proto = (ep.protocol or "").upper()
        if proto in {"KERBEROS", "SAML", "DNSSEC", "JWT"} and not getattr(
            ep, "scan_error", None
        ):
            continue

        pairs.extend(
            (f, ep) for f in findings_for_endpoint(
                ep, suppress_http_creds=id(ep) in suppressed_creds)
        )

    # Sort: CRITICAL > HIGH > MEDIUM > LOW > INFO
    pairs.sort(key=lambda p: _SEVERITY_ORDER.get(p[0].severity, 99))
    return pairs


_DASHBOARD_HTTP_TITLES = ("Unencrypted HTTP service",)


def _designated_tls_ports() -> set:
    """WELL_KNOWN_TLS_PORTS plus the console's ``scan.tls_designated_ports``
    (Phase 266 D-15), the set the report's ``_postprocess_findings`` uses."""
    from quirk.util.server_config import console_tls_designated_ports

    return set(WELL_KNOWN_TLS_PORTS) | set(console_tls_designated_ports())


def _rewrite_dicts(eps, dicts: list[dict]) -> list[dict]:
    """The shared HTTP rewrite over dashboard item dicts (in place)."""
    return rewrite_http_findings(
        dicts, eps, _designated_tls_ports(),
        http_titles=_DASHBOARD_HTTP_TITLES,
        rec_key="remediation",
    )


def _apply_http_rewrite(eps, findings: list[FindingItem]) -> list[FindingItem]:
    """Phase 256 D-06/D-13: the report's HTTP-finding rewrite, one implementation.

    Dumps the items to dicts, calls ``findings_evaluator.rewrite_http_findings``
    (the function ``_postprocess_findings`` calls) with the dashboard's HTTP
    title, the ``remediation`` key and WELL_KNOWN_TLS_PORTS united with the
    console's designated ports (Phase 266 D-15), and rebuilds the items. Ids and
    every other field are preserved.
    """
    if not any(f.title in _DASHBOARD_HTTP_TITLES for f in findings):
        return findings
    return [FindingItem(**d) for d in _rewrite_dicts(eps, [f.model_dump() for f in findings])]


def _rewrite_and_dedupe(eps, pairs) -> list[FindingItem]:
    """The report's post-processing for the per-endpoint findings, in the
    report's order: the shared HTTP rewrite, then the same-address dedupe on
    the REPORT's key (256 review WR-02; iteration 2 WR-01).

    ``pairs`` are ``(item, source row)``. Each item is keyed with
    ``report_dedupe_key(host, port, report title, report recommendation)``:
    the title through ``canonical_cli_title`` (as the divergence gate reads
    it) and the recommendation the report gives that title on the item's own
    row (``report_endpoint_findings``). So RSA-1024 beside RSA-512 at one
    address is one finding on both surfaces (the report's recommendation is
    constant), and a CA-issued SHA-1 leaf beside a self-signed one stays two
    on both (the report's recommendations differ). An HTTP item the rewrite
    retitled already carries the report's recommendation (the rewrite writes
    the same constant on both surfaces). An item whose title the report does
    not emit on that row (none today; the population gate would show it) keeps
    its own remediation and description in the key, so it never over-collapses.
    The report's survivor rule applies (a higher severity wins); between
    equal severities the smallest (title, description, remediation) wins,
    digit runs compared as numbers (R3-WR-02), so the shown text names the
    weakest row and does not depend on row order. The kept item keeps its own
    row id, so the storyline resolves it. The report recommendation is only computed for
    items that share (host, port, report title) with another item.
    """
    dicts = [f.model_dump() for f, _ep in pairs]
    rows = [ep for _f, ep in pairs]
    retitled = [False] * len(dicts)
    if any(d["title"] in _DASHBOARD_HTTP_TITLES for d in dicts):
        before = [d["title"] for d in dicts]
        index = {id(d): i for i, d in enumerate(dicts)}
        kept = _rewrite_dicts(eps, list(dicts))
        retitled = [b in _DASHBOARD_HTTP_TITLES for b in before]
        order = [index[id(d)] for d in kept]
        dicts = [dicts[i] for i in order]
        rows = [rows[i] for i in order]
        retitled = [retitled[i] for i in order]

    titles = [canonical_cli_title(d["title"]) or d["title"] for d in dicts]
    coarse: dict = {}
    for i, d in enumerate(dicts):
        coarse.setdefault((d["host"], d["port"], titles[i]), []).append(i)

    report_recs: dict = {}

    def _report_rec(i: int):
        if retitled[i]:
            return dicts[i].get("remediation")
        ep = rows[i]
        remaining = report_recs.get(id(ep))
        if remaining is None:
            remaining = report_recs[id(ep)] = [
                (f.get("title"), f.get("recommendation"))
                for f in report_endpoint_findings(ep)]
        for j, (t, rec) in enumerate(remaining):
            if t == titles[i]:
                del remaining[j]
                return rec
        return None

    keys: list = [None] * len(dicts)
    for members in coarse.values():
        for i in members:
            d = dicts[i]
            if len(members) == 1:
                keys[i] = (i,)
                continue
            rec = _report_rec(i)
            if rec is None:
                keys[i] = ("unmatched", d["host"], d["port"], titles[i],
                           d.get("remediation") or "", d.get("description") or "")
            else:
                keys[i] = report_dedupe_key(d["host"], d["port"], titles[i], rec)

    def _text(f: FindingItem):
        return (_natural(f.title), _natural(f.description),
                _natural(f.remediation), f.title or "", f.description or "",
                f.remediation or "")

    out: list[FindingItem] = []
    at: dict = {}
    for i, d in enumerate(dicts):
        f = FindingItem(**d)
        j = at.get(keys[i])
        if j is None:
            at[keys[i]] = len(out)
            out.append(f)
        elif severity_outranks(f.severity, out[j].severity):
            out[j] = f
        elif (f.severity == out[j].severity and _text(f) < _text(out[j])):
            # Equal severity: the report keeps the first, and its text for a
            # colliding title is constant. The dashboard's text can carry the
            # row's own value ("Legacy TLS version: TLSv1" / ": TLSv1.1", "a
            # 512-bit RSA key"), so the smallest text in numeric-aware order
            # wins: it names the weakest row and does not depend on row order
            # (the gate's row-order leg).
            out[j] = f
    return out


def _row_provenance(row) -> dict:
    """id / sensor_id / segment of a source row, None when absent or mistyped.

    Rows may be SimpleNamespace or MagicMock(spec=) test doubles, so every read
    is getattr + isinstance (Phase 272 A-05).
    """
    rid = getattr(row, "id", None)
    sid = getattr(row, "sensor_id", None)
    seg = getattr(row, "segment", None)
    return {
        "id": rid if isinstance(rid, int) and not isinstance(rid, bool) else None,
        "sensor_id": sid if isinstance(sid, str) else None,
        "segment": seg if isinstance(seg, str) else None,
    }


def derive_dashboard_finding_items(endpoints) -> list[FindingItem]:
    """The ONE finding recipe behind every dashboard score (Phase 228 D-08).

    Order: dashboard TLS findings, identity findings (D-23: /compare gets them
    too), then the report's email/broker/code-signing findings (D-20: the report
    evaluators are adopted, not new detection; same adapter shape as the Phase 210
    SAML precedent, with the report's ``recommendation`` key mapped to
    ``remediation``), then container crypto-library findings (Phase 236 D-06,
    the report's own container evaluator). Router-free: no FastAPI or DB use.
    """
    eps = list(endpoints)
    findings = _rewrite_and_dedupe(eps, _derive_findings_with_rows(eps))
    for idf in _derive_identity_findings(eps):
        findings.append(FindingItem(
            host=idf.host,
            port=idf.port,
            severity=idf.severity,
            title=idf.title,
            protocol=idf.protocol,
            description=idf.description,
            remediation=idf.remediation,
            quantum_risk=idf.quantum_risk,
            quantum_risk_class=idf.quantum_risk_class,  # Phase 279 D-18
            source=idf.source,
            instance=idf.instance,  # Phase 245 COUNT-08: Pydantic drops it otherwise
            category=idf.category,  # Phase 256 AGREE-02
        ))
    for d, row in evaluate_protocol_service_endpoints_with_rows(eps):
        # Phase 272 D-12: provenance comes from the row that produced the
        # finding (paired at creation, never a host:port lookup).
        row_protocol = getattr(row, "protocol", None)
        findings.append(FindingItem(
            host=d["host"],
            port=d["port"],
            severity=d["severity"],
            title=d["title"],
            protocol=d.get("protocol") or (
                row_protocol if isinstance(row_protocol, str) else None
            ),
            compliance=list(d.get("compliance") or []),
            **_row_provenance(row),
            description=d.get("description"),
            remediation=d.get("recommendation"),
            quantum_risk=d.get("quantum_risk"),
            quantum_risk_class=d.get("quantum_risk_class"),  # Phase 279 D-18
            source=d.get("source") or source_for_row(row),  # Phase 279 D-19
        ))
    for d in evaluate_container_endpoints(eps):
        findings.append(FindingItem(
            host=d["host"],
            port=d["port"],
            severity=d["severity"],
            title=d["title"],
            protocol="CONTAINER",
            description=d.get("description"),
            remediation=d.get("recommendation"),
            quantum_risk=d.get("quantum_risk"),
            quantum_risk_class=d.get("quantum_risk_class"),  # Phase 279 D-18
            source=d.get("source") or "container",  # Phase 279 D-19
        ))
    return assign_finding_keys(findings)


def derive_dashboard_scoring_findings(endpoints) -> list[dict]:
    """``derive_dashboard_finding_items`` as plain dicts (the ``findings_deriver``
    callable for trends/merge, Phase 228 D-08)."""
    return [f.model_dump() for f in derive_dashboard_finding_items(endpoints)]


def finding_by_id_and_title(
    db: Session, endpoint_id: int, title: str
) -> tuple[Optional[CryptoEndpoint], Optional[FindingItem]]:
    """Resolve the ONE finding identified by (CryptoEndpoint.id, title).

    Phase 202 / 202-03 (D-06): `FindingItem.id` IS `CryptoEndpoint.id` —
    `findings_for_endpoint` yields multiple findings per endpoint, all
    sharing that id, so `title` is the disambiguator. Exact string match
    against the titles `findings_for_endpoint` produces for this endpoint —
    not prefix or fuzzy — because the client sends back the exact title it
    rendered from a prior `GET /api/scan/latest` response.

    Returns:
        (endpoint, finding) — the resolved pair, when both exist.
        (endpoint, None) — the endpoint exists but no finding on it matches
            `title` (lets the caller distinguish this from "no such endpoint").
        (None, None) — no endpoint with this id exists at all.
    """
    ep = db.query(CryptoEndpoint).filter(CryptoEndpoint.id == endpoint_id).one_or_none()
    if ep is None:
        return None, None

    own = findings_for_endpoint(ep)
    for finding in own:
        if finding.title == title:
            return ep, finding

    # Phase 256 D-06/D-13: the list view rewrites an HTTP row's finding using
    # its sibling rows on the same host:port, so the title the client rendered
    # may be a rewritten one. Re-apply the shared rewrite with that row's
    # siblings: the same scan_run_id, or, when it is NULL, the window
    # [anchor - SESSION_BRACKET, anchor] over NULL-run rows, where the anchor
    # is the newest NULL-run row at most SESSION_BRACKET after this one (256
    # review CR-01; the rewrite itself is order-independent). For a NULL-run
    # row this approximates only the list's "latest" view: a legacy scan
    # opened from History uses the same-second or job-lifetime window, and the
    # latest legacy window also admits keyed rows (256 review iteration 2
    # WR-02, open: matching it needs the list's scan_id on this route, an API
    # change recorded in 256-REVIEW-FIX.md). No segment filter: the
    # Findings page filters segments client-side after derivation, so its
    # rewrite saw siblings from every segment.
    # Phase 266 D-15: the same designated-port set as the list view's rewrite.
    if (ep.protocol or "").upper() == "HTTP" and ep.port in _designated_tls_ports():
        q = db.query(CryptoEndpoint).filter(
            CryptoEndpoint.host == ep.host,
            CryptoEndpoint.port == ep.port,
            CryptoEndpoint.id != ep.id,
        )
        siblings: list[CryptoEndpoint] = []
        if ep.scan_run_id is not None:
            siblings = q.filter(CryptoEndpoint.scan_run_id == ep.scan_run_id).all()
        elif ep.scanned_at is not None:
            anchor = (
                db.query(func.max(CryptoEndpoint.scanned_at))
                .filter(
                    CryptoEndpoint.scan_run_id.is_(None),
                    CryptoEndpoint.scanned_at >= ep.scanned_at,
                    CryptoEndpoint.scanned_at <= ep.scanned_at + SESSION_BRACKET,
                )
                .scalar()
            ) or ep.scanned_at
            siblings = q.filter(
                CryptoEndpoint.scan_run_id.is_(None),
                CryptoEndpoint.scanned_at >= anchor - SESSION_BRACKET,
                CryptoEndpoint.scanned_at <= anchor,
            ).all()
        for finding in _apply_http_rewrite([ep, *siblings], own):
            if finding.title == title:
                return ep, finding

    return ep, None


def _derive_identity_findings(endpoints: list[CryptoEndpoint]) -> list[IdentityFinding]:
    """Synthesize identity protocol findings from KERBEROS/SAML/DNSSEC/JWT endpoints.

    SAML, JWT (JWKS key, Phase 238 IDENT-05/IDENT-06 D-01) and KERBEROS
    (Phase 256 D-02) rows are delegated to the shared
    ``evaluate_identity_endpoints``.

    Per D-06: single derivation function returns IdentityFinding list.
    Per D-07: results are exposed as identity_findings AND converted to FindingItem
    for the main findings list.
    """
    results: list[IdentityFinding] = []

    # Phase 210 (XSURF-01/XSURF-02, D-06): SAML synthesis — including the
    # (host, port, cert serial) dedupe — is delegated to the shared evaluator
    # so the CLI and dashboard pipelines share one implementation instead of
    # two. This block is a thin dict -> IdentityFinding adapter; it does not
    # own any SAML finding-synthesis logic itself.
    # Phase 238 D-01: JWT (JWKS key) rows go through the same evaluator. They
    # match no branch in the per-endpoint loop below on purpose (there is no
    # fallthrough else), so they are evaluated exactly once.
    identity_eval_endpoints = [
        ep for ep in endpoints
        if (ep.protocol or "").upper() in (
            "SAML", "JWT", "KERBEROS", "DNSSEC", "SMIME", "ADCS")
    ]
    for d in evaluate_identity_endpoints(identity_eval_endpoints):
        results.append(IdentityFinding(
            host=d["host"],
            port=d["port"],
            severity=d["severity"],
            title=d["title"],
            protocol=d.get("protocol"),
            description=d.get("description"),
            remediation=d.get("recommendation"),  # key name differs at the boundary
            quantum_risk=d.get("quantum_risk"),
            quantum_risk_class=d.get("quantum_risk_class"),  # Phase 279 D-18
            source=d.get("source") or source_for_row(d),  # Phase 279 D-19
            algorithm=d.get("algorithm") or "",  # required field, no default
            instance=d.get("instance"),  # Phase 245 COUNT-08 D-01
            category=d.get("category"),  # Phase 256 AGREE-02
        ))

    # Sort by severity
    results.sort(key=lambda f: _SEVERITY_ORDER.get(f.severity, 99))
    return results


# Phase 279 D-03/D-17: the identity protocols of the Identity page cards, in card order.
IDENTITY_CHECK_PROTOCOLS = ("KERBEROS", "SAML", "JWT", "DNSSEC", "SMIME", "ADCS")

# A Kerberos row with no scan_error whose encryption types were never read. The scanner builds
# these with a ``service_detail`` of ``kerberos-etypes-unavailable-<why>`` or
# ``kerberos-unreachable``. ``kerberos-no-preauth`` and ``etype:...`` rows are results.
_KERBEROS_NOT_READ_PREFIXES = ("kerberos-etypes-unavailable", "kerberos-unreachable")


def _clean_text(value) -> str:
    return value if isinstance(value, str) else ""


def derive_identity_check_states(endpoints) -> list[IdentityCheckState]:
    """Per identity protocol, how many checks did not finish (Phase 279 D-03, D-17).

    Built from row facts only, never from a finding or its title, and FastAPI-free. A row counts
    for its protocol when

    * its protocol is one of the six and it has a ``scan_error``;
    * it is a Kerberos row whose encryption types were not read (``_KERBEROS_NOT_READ_PREFIXES``;
      the scanner stores some of these with no ``scan_error``);
    * it is an ``ERROR`` row that ``source_for_row`` attributes to one of the six (a failed target
      of a phase that ran, ``run_scan._per_target_error_row``; a crashed phase,
      ``run_scan._wrapped_phase``).

    ``ADVISORY`` rows never count (D-33): a coverage skip is already told by the phase record, and
    some advisories (the SAML internal-target and JWKS ones) are not failures. The AD CS
    coverage-gap rows carry no ``scan_error`` and are not failures either.

    A count is a count of checks. One check is one (sensor, protocol, host, area): ``area`` is the
    ``service_detail`` for AD CS (each failed area of one directory is its own check) and empty for
    the others (a target is one check however many of its rows carry the error). An ERROR row of a
    (sensor, protocol, host) that already has a failed protocol row is the same failure and adds
    nothing; no scanner writes that pair today, the rule keeps a future writer from doubling it.
    The ERROR row's host is the configured target label, so for SAML and JWT (URL targets) it does
    not match the protocol row's parsed host and such a pair would count twice: the safe side.

    Only counts and the six fixed protocol names leave this function. Row text can come from a
    pushed payload and can hold credentials (T-279-06). The count follows the endpoint list it is
    given, so ``?segment=`` narrows it with the findings; phase coverage stays scan-wide.
    """
    areas: dict = {}       # (sensor, protocol, host) -> set of areas, from protocol rows
    error_only: set = set()  # (sensor, protocol, host) from ERROR rows
    for ep in endpoints:
        raw = _clean_text(getattr(ep, "protocol", None)).upper()
        sensor = _clean_text(getattr(ep, "sensor_id", None))
        host = _clean_text(getattr(ep, "host", None)).lower()
        scan_error = _clean_text(getattr(ep, "scan_error", None)).strip()
        if raw in IDENTITY_CHECK_PROTOCOLS:
            detail = _clean_text(getattr(ep, "service_detail", None))
            not_read = raw == "KERBEROS" and detail.startswith(_KERBEROS_NOT_READ_PREFIXES)
            if not (scan_error or not_read):
                continue
            area = detail if raw == "ADCS" else ""
            areas.setdefault((sensor, raw, host), set()).add(area)
        elif raw == "ERROR":
            source = source_for_row(ep).upper()
            if source in IDENTITY_CHECK_PROTOCOLS:
                error_only.add((sensor, source, host))
    totals = {p: 0 for p in IDENTITY_CHECK_PROTOCOLS}
    for (_sensor, proto, _host), seen in areas.items():
        totals[proto] += len(seen)
    for key in error_only:
        if key not in areas:
            totals[key[1]] += 1
    return [
        IdentityCheckState(protocol=p, incomplete_count=totals[p])
        for p in IDENTITY_CHECK_PROTOCOLS
        if totals[p] >= 1
    ]
