"""Phase 179 Plan 04: record a scan's scope signature for Phase 180's closure refusal.

This module RECORDS a scan's scope — port scope, profile, optional extras
present, credential presence, sensor set — plus per-probe-family health, as
discrete columns AND a SHA256 digest. It performs no comparison and no
refusal itself: Phase 180 owns the two-sided closure condition and reads
what this module writes. It never imports the quantum-readiness weighting
module (ADVISORY-01, guarded by ``tests/test_remediation_advisory_guard.py``).

The concrete failure this prevents: a re-engagement run with
``--profile quick`` auto-generating an attestation that claims dozens of
false closures against a client's estate. The signature exists so closure
across incomparable scans is *refused*, not silently permitted.

Probe health is POSITIVELY ASSERTED from family-specific evidence columns.
Exit status, the absence of an exception, and ``scan_error IS NULL`` are
explicitly NOT evidence that a probe ran — see TRIAGE-176-03:
``quirk/scanner/ssh_scanner.py::_run_ssh_audit`` passed host and port as two
positionals when ``ssh-audit`` accepts a single ``host:port`` target, so the
invocation exited 2 with empty stdout while the scan itself exited 0 and
``scan_error`` stayed NULL — every SSH scan silently degraded to a banner
grab for the entire life of the integration. A phase timing key may only
DOWNGRADE a family's status to ``not_run``; it may never UPGRADE one to
``healthy`` — Phase 173 found a stale ``broker_scanning`` timing key
surviving in ``run_stats["timings_sec"]`` when no broker phase ran at all,
so timing-key presence alone is never treated as positive evidence here.

Sensor set (272 D-15): ``sensor_set`` is the sensors whose rows are in the scan
itself (participants), not the enrolled fleet, so a fleet change between two
identical CLI scans does not make them non-comparable.

Sensor-origin limitation (179-CONTEXT.md § Sensor-Origin Coverage): this
module's signature is keyed on ``scan_run_id``.
``quirk/cli/console_cmd.py::_ingest_envelope`` (~line 565) constructs
``CryptoEndpoint`` rows with ``sensor_id``/``segment`` set but NEVER sets
``scan_run_id`` — so sensor-origin findings have NO signature coverage and
are excluded from closure by explicit user decision. This module does not
synthesize a ``scan_run_id`` for envelopes: a signature that is structurally
present but semantically empty would pass a mismatch check it never actually
evaluated, which is worse than an absent one. See
``persist_scope_signature``'s docstring for the full rationale.

A MISSING signature row for a ``scan_run_id`` means NOT-COMPARABLE, never
comparable-by-default. This is why the signature is written at scan
COMPLETION rather than scan start: a scan that crashes before producing
endpoints leaves no signature row at all, which is the honest outcome —
Phase 180 must treat a missing signature as not-comparable.

Phase 180 (D-13) — the estate-blind defect and its fix: the original six
fields above capture scan CONFIGURATION only — nothing identifying WHICH
ESTATE was scanned. Two different clients scanned with the same profile
therefore produced an IDENTICAL digest, so an absent finding in client B's
re-scan would read as client A's closure — the exact false-closure failure
this module exists to prevent, arriving through an axis nobody guarded.
``target_set_digest`` closes this: a SHA256 digest computed over the
canonicalised, sorted ``cfg.targets`` spec (fqdns/cidrs/include_ips/
exclude_ips), added as a seventh ``_DIGEST_FIELDS`` member.

D-13a — the digest is over the CONFIGURED target spec, not the observed
host set. Hashing the scanned ``CryptoEndpoint.host`` set was rejected: the
very remediation this phase detects (a host decommissioned, a service moved
off a port) CHANGES the observed host set, which would change the digest
and make the two scans incomparable — refusing the exact closure this phase
exists to compute. ``cfg.targets`` is stable across a re-scan of the same
estate with the same config/CLI, and differs across estates, which is
precisely the stability/discrimination property required.

D-13b — store a digest, never the host list. No FQDN, CIDR, or IP literal
is ever assigned into any signature column, mirroring
``credentials_present``'s kind-labels-only discipline (T-179-05).

D-13c — ``SCOPE_SIGNATURE_VERSION`` is bumped to ``"2.0.0"``.
``signature_version`` is already inside ``_DIGEST_FIELDS``, so this alone
guarantees a pre-Phase-180 row can never compare equal to a post-Phase-180
row, even if every other field happens to match.
"""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, FrozenSet, Iterable, Optional

from quirk.db import get_session
from quirk.models import ScanScopeSignature
from quirk.util.optional_extra import REGISTRY, is_extra_available

logger = logging.getLogger(__name__)

# Bump whenever the field set captured by build_scope_signature() changes, so
# Phase 180 can refuse to compare signatures written under different field
# sets rather than silently comparing incomplete records (T-179-15).
# 2.0.0 (Phase 180 D-13c): target_set_digest added — see module docstring.
# Probe-health families live in probe_health_json, which is outside
# _DIGEST_FIELDS, so adding a family (e.g. "http", Phase 229 D-05) does NOT
# bump this version (D-22).
# Phase 272 D-15/D-16: sensor_set now means the sensors whose rows are in THIS
# scan (participants), not the enrolled fleet; no scan run's endpoints carry
# sensor_id today, so it is always [] and stored 2.0.0 digests stay valid. The
# first change that lets a scan run's own endpoints carry `sensor_id` (ledger
# 261208, sensor phase-record push) must bump to 3.0.0, because then a stored
# fleet list and a new participant list could compare equal while meaning
# different things.
SCOPE_SIGNATURE_VERSION = "2.0.0"

# Exactly the fields the digest is computed over. probe_health_json is
# deliberately NOT one of them — see compute_signature_digest()'s docstring.
_DIGEST_FIELDS = (
    "signature_version",
    "port_scope",
    "profile",
    "extras_present",
    "credentials_present",
    "sensor_set",
    "target_set_digest",
)


def _compute_target_set_digest(cfg: Any) -> str:
    """Phase 180 D-13a/b: SHA256 digest over the canonicalised target spec.

    For each of fqdns/cidrs/include_ips/exclude_ips: lowercase + strip every
    entry, drop empties, dedupe, sort. Serialise with
    json.dumps(payload, sort_keys=True, separators=(",", ":")) then sha256
    hexdigest. An absent or None cfg.targets yields the digest of the
    all-empty-lists payload — a stable, honest "no declared targets" value,
    never None (which would reintroduce a field that compares equal by
    absence, T-180-06).

    NEVER return or log the canonicalised lists themselves — only the
    digest crosses out of this function (D-13b, T-180-04).
    """
    targets = getattr(cfg, "targets", None)

    def _clean(values: Any) -> list:
        if not values:
            return []
        cleaned = {str(v).strip().lower() for v in values if str(v).strip()}
        return sorted(cleaned)

    payload = {
        "fqdns": _clean(getattr(targets, "fqdns", None)),
        "cidrs": _clean(getattr(targets, "cidrs", None)),
        "include_ips": _clean(getattr(targets, "include_ips", None)),
        "exclude_ips": _clean(getattr(targets, "exclude_ips", None)),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build_scope_signature(cfg: Any, endpoints: Iterable[Any] = ()) -> Dict[str, Any]:
    """Build the seven discrete scope-signature fields from a scan's config.

    ``endpoints`` are the scan's own rows; ``sensor_set`` is the sorted set of
    sensor ids those rows carry (never the enrolled fleet, 272 D-15).

    Returns a dict with keys: signature_version, port_scope, profile,
    extras_present, credentials_present, sensor_set, target_set_digest. The
    three list-valued fields are SORTED lists of strings so the digest is
    stable regardless of dict/set iteration order. target_set_digest is a
    SHA256 hex digest over the canonicalised target spec (D-13) — never the
    host/CIDR/IP literals themselves.
    """
    port_scope = getattr(cfg.scan, "nmap_port_scope", None)
    # Phase 249 A-06: "custom" is a port-list marker, not a distinct scope; treat
    # it like unset so a custom scan's digest is unchanged by the marker.
    if not port_scope or port_scope == "custom":
        port_scope = ",".join(str(p) for p in sorted(cfg.scan.ports_tls))

    profile = str(getattr(cfg.intelligence, "profile", "") or "")

    # Pip-extra AND semantics keep cloud/db digests unchanged; an operator
    # with [hw] installed gains "hw" once (D-15a).
    extras_present = sorted(
        {entry.extra for entry in REGISTRY if is_extra_available(entry.extra)}
    )

    # T-179-05 (information disclosure, mitigated): credentials_present
    # stores credential KIND LABELS only. Each check below reads a
    # PRESENCE fact off the credential field (a dict being non-empty, or a
    # username/profile/subscription-id/project-id string being set) — never
    # the field's VALUE. No username, password, env-var name, profile name,
    # subscription id, or project id is ever assigned into this list.
    # Adding a value here would be an information-disclosure defect.
    conn = cfg.connectors
    credentials_present = []
    if getattr(cfg, "broker_credentials", None):
        credentials_present.append("broker")
    if getattr(conn, "snmp_v3_credentials", None):
        credentials_present.append("snmp_v3")
    if getattr(conn, "pg_scanner_user", None):
        credentials_present.append("postgres")
    if getattr(conn, "mysql_scanner_user", None):
        credentials_present.append("mysql")
    if getattr(conn, "aws_profile", None):
        credentials_present.append("aws")
    if getattr(conn, "azure_subscription_id", None):
        credentials_present.append("azure")
    if getattr(conn, "gcp_project_id", None):
        credentials_present.append("gcp")
    credentials_present = sorted(credentials_present)

    # Phase 272 D-15: participants, not the enrolled fleet. A CLI scan's own
    # endpoints carry no sensor_id (see module docstring's Sensor-Origin
    # Coverage section), so this is [] today and enrolling or revoking a sensor
    # between two identical scans no longer changes the digest. getattr plus an
    # isinstance guard keeps odd rows (mocks auto-vivify attributes) harmless.
    sensor_set = sorted(
        {
            sid
            for sid in (getattr(e, "sensor_id", None) for e in endpoints)
            if isinstance(sid, str) and sid
        }
    )

    return {
        "signature_version": SCOPE_SIGNATURE_VERSION,
        "port_scope": port_scope,
        "profile": profile,
        "extras_present": extras_present,
        "credentials_present": credentials_present,
        "sensor_set": sensor_set,
        "target_set_digest": _compute_target_set_digest(cfg),
    }


def compute_signature_digest(sig: Dict[str, Any]) -> str:
    """Deterministic SHA256 hex digest over the seven scope-signature fields.

    Mirrors quirk.ticketing.base.TicketingChannel.compute_fingerprint's
    canonicalisation shape: json.dumps(payload, sort_keys=True,
    separators=(",", ":")) so key insertion order can never drift the
    digest, then hashlib.sha256(...).hexdigest().

    probe_health_json is deliberately NOT part of this payload — health
    varies scan-to-scan (a transient probe hiccup should not make an
    otherwise-identical scope incomparable) and is persisted alongside for
    Phase 180 to read and reason about separately.
    """
    payload = {field: sig.get(field) for field in _DIGEST_FIELDS}
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _has_evidence(value: Any) -> bool:
    """True iff `value` is positive evidence a probe actually produced output.

    None, "", whitespace-only, "null", "{}", and "[]" all count as NO
    evidence — an empty JSON container is a probe that produced nothing,
    not a probe that succeeded. Non-string truthy values (e.g. a populated
    dict/list already deserialized) count as evidence.
    """
    if value is None:
        return False
    if isinstance(value, str):
        stripped = value.strip()
        if stripped == "" or stripped.lower() in ("null", "{}", "[]"):
            return False
        return True
    return bool(value)


@dataclass(frozen=True)
class _FamilySpec:
    """One probe family's health-assertion recipe.

    enable_attr: the cfg.connectors.enable_* attribute name gating this
        family, or None for an always-on family (tls, ssh).
    evidence_field: the CryptoEndpoint column whose non-empty value is
        POSITIVE evidence the probe produced output.
    timing_key: the run_stats["timings_sec"] key this family's scan phase
        writes when it does real work (Phase 173 D-02 SCOPE-02 contract).
    protocols: the CryptoEndpoint.protocol values that make an endpoint a
        member of this family — determinable and enumerable for every
        family in this table (verified against the live scanner source),
        so no evidence-column-only membership fallback was needed for any
        family (Claude's Discretion per 179-CONTEXT.md, recorded here).
    disabled_extra: optional additional predicate; when it returns True the
        family is treated as not_run regardless of enable_attr. Used by the
        tls family: cfg.scan.tls_enum_mode must be "deep" for
        tls_capabilities_json to ever be populated at all — non-deep TLS is
        not_run, not a degraded probe.
    no_targets_is_recheck: Phase 229 D-21. Default False. Only a family whose
        fixed endpoint is positively reclassified as ANOTHER protocol (HTTP
        becoming TLS after a redirect/upgrade fix) may treat zero remaining
        targets as a recheck. Safe only together with the closure live-row
        guard (plan 229-03). Read via probe_family_rechecked().
    """

    enable_attr: Optional[str]
    evidence_field: str
    timing_key: str
    protocols: FrozenSet[str]
    disabled_extra: Optional[Callable[[Any], bool]] = None
    no_targets_is_recheck: bool = False


# Populated from the two verified tables in the plan's <interfaces> section
# (CryptoEndpoint evidence columns + run_scan.py timing-key literals), plus
# the live protocol string constants confirmed in each scanner module.
#
# `database` has no dedicated *_scan_json evidence column (unlike every
# other family) — PostgreSQL/MySQL TLS handshake results are written
# directly onto the shared TLS fields (tls_version, cert_*) rather than a
# JSON blob. tls_version is used as this family's positive-evidence field;
# membership is still determined by protocol (POSTGRESQL/MYSQL), which IS
# enumerable, so no evidence-column-only fallback is needed here either.
_FAMILY_SPEC: Dict[str, _FamilySpec] = {
    "tls": _FamilySpec(
        enable_attr=None,
        evidence_field="tls_capabilities_json",
        timing_key="tls_scanning",
        protocols=frozenset({"TLS"}),
        disabled_extra=lambda cfg: getattr(cfg.scan, "tls_enum_mode", "fast") != "deep",
    ),
    "ssh": _FamilySpec(
        enable_attr=None,
        evidence_field="ssh_audit_json",
        timing_key="ssh_scanning",
        protocols=frozenset({"SSH"}),
    ),
    # Phase 229 D-05: plaintext HTTP. Always on; the fingerprint stage sets
    # service_detail to the status line for HTTP endpoints.
    "http": _FamilySpec(
        enable_attr=None,
        evidence_field="service_detail",
        timing_key="fingerprinting",
        protocols=frozenset({"HTTP"}),
        no_targets_is_recheck=True,
    ),
    "jwt": _FamilySpec(
        enable_attr="enable_jwt",
        evidence_field="jwt_scan_json",
        timing_key="jwt_scanning",
        protocols=frozenset({"JWT"}),
    ),
    "container": _FamilySpec(
        enable_attr="enable_container",
        evidence_field="container_scan_json",
        timing_key="container_scanning",
        protocols=frozenset({"CONTAINER"}),
    ),
    "source": _FamilySpec(
        enable_attr="enable_source",
        evidence_field="source_scan_json",
        timing_key="source_scanning",
        protocols=frozenset({"SOURCE"}),
    ),
    "database": _FamilySpec(
        enable_attr="enable_db",
        evidence_field="tls_version",
        timing_key="db_scanning",
        protocols=frozenset({"POSTGRESQL", "MYSQL"}),
    ),
    "dnssec": _FamilySpec(
        enable_attr="enable_dnssec",
        evidence_field="dnssec_scan_json",
        timing_key="dnssec_scanning",
        protocols=frozenset({"DNSSEC"}),
    ),
    "saml": _FamilySpec(
        enable_attr="enable_saml",
        evidence_field="saml_scan_json",
        timing_key="saml_scanning",
        protocols=frozenset({"SAML"}),
    ),
    "kerberos": _FamilySpec(
        enable_attr="enable_kerberos",
        evidence_field="kerberos_scan_json",
        timing_key="kerberos_scanning",
        protocols=frozenset({"KERBEROS"}),
    ),
    "smime": _FamilySpec(
        enable_attr="enable_smime",
        evidence_field="smime_scan_json",
        timing_key="smime_scanning",
        protocols=frozenset({"SMIME"}),
    ),
    "codesign": _FamilySpec(
        enable_attr="enable_codesign",
        evidence_field="codesign_scan_json",
        timing_key="codesign_scanning",
        protocols=frozenset({"CODE_SIGNING"}),
    ),
    "email": _FamilySpec(
        enable_attr="enable_email",
        evidence_field="email_scan_json",
        timing_key="email_scanning",
        protocols=frozenset(
            {
                "SMTP-STARTTLS",
                "SMTPS",
                "IMAP-STARTTLS",
                "IMAPS",
                "POP3-STARTTLS",
                "POP3S",
            }
        ),
    ),
    "broker": _FamilySpec(
        enable_attr="enable_broker",
        evidence_field="broker_scan_json",
        timing_key="broker_scanning",
        # Phase 277 D-30: AMQPS joins the set. Before, a RabbitMQ TLS row had no
        # family, so closure refused every finding at its host:port; the label
        # was never wrong enough to matter while a listed RabbitMQ TLS port was
        # stored as KAFKA-TLS. ``_broker_evidence_row`` still places
        # ``broker_scan_json`` on any other clean broker row first.
        protocols=frozenset(
            {"KAFKA-TLS", "KAFKA-PLAIN", "AMQP-PLAIN", "AMQPS", "REDIS-TLS", "REDIS-PLAIN"}
        ),
    ),
}

# Phase 277 D-30: the broker rows whose label alone says a plaintext listener
# answered, so the row is its own evidence for its host:port.
_BROKER_PLAINTEXT_LABELS = frozenset({"KAFKA-PLAIN", "AMQP-PLAIN", "REDIS-PLAIN"})
# The rest of the family: TLS listeners, whose suites the row alone cannot vouch for.
_BROKER_TLS_FAMILY_LABELS = _FAMILY_SPEC["broker"].protocols - _BROKER_PLAINTEXT_LABELS


# Phase 278 D-19: the email rows that carry a TLS handshake (every label of the family), for the suite verdict.
EMAIL_TLS_FAMILY_LABELS = _FAMILY_SPEC["email"].protocols


# Phase 180 D-14: reverse index built once at import from _FAMILY_SPEC, never
# a second hand-written protocol->family table (that duplication class has
# already been corrected three times this milestone — three normalizer
# copies in 178, two alias tables in 178, _SLUG_PRIORITY in 179).
_PROTOCOL_TO_FAMILY: Dict[str, str] = {
    protocol: family
    for family, spec in _FAMILY_SPEC.items()
    for protocol in spec.protocols
}


def family_for_protocol(protocol: str) -> Optional[str]:
    """Phase 180 D-14: PUBLIC protocol -> probe-family lookup.

    Returns the _FAMILY_SPEC family name whose .protocols contains
    `protocol`, else None. Added so Phase 180's closure module can resolve
    a CryptoEndpoint.protocol to a probe family through a public function
    rather than importing the private _FAMILY_SPEC directly — a rename in
    this module would otherwise silently break a cross-module private-name
    import with no deprecation contract.
    """
    return _PROTOCOL_TO_FAMILY.get(protocol)


def endpoint_has_family_evidence(endpoint: Any, family: Optional[str]) -> bool:
    """Phase 229-12 (FIND-11): PUBLIC per-row evidence predicate.

    True iff `endpoint` carries `family`'s evidence field with real content
    (the same `_has_evidence` test `assess_probe_health` applies estate-wide).
    False for an unknown family. Closure uses it to require that the row
    answering at a finding's host:port is itself evidenced, because family
    health is estate-wide and says nothing about one host's row.
    """
    spec = _FAMILY_SPEC.get(family) if family else None
    if spec is None:
        return False
    value = getattr(endpoint, spec.evidence_field, None)
    if family == "kerberos":
        # 276 D-38(a) (review CR-02): a Kerberos row proves a weak etype is gone
        # only when it lists etypes. A principal-unknown, KRB-ERROR or
        # unreachable row carries a kerberos_scan_json with an empty list, which
        # is not an observation of the KDC's etypes. Per row only; the estate-wide
        # health (``assess_probe_health``) is unchanged.
        return _kerberos_lists_etypes(value)
    if family == "broker":
        # 277 D-30: ``broker_scan_json`` sits on ONE row per scan, so asking it of
        # the row at a finding's host:port stranded every other broker port. The
        # row itself is the evidence: no scan_error, and either a TLS version
        # (the handshake completed) or a plaintext broker label (the family's
        # own greeting was answered). Per row only; estate-wide health
        # (``assess_probe_health``) keeps its rule. A row marked
        # ``sslyze_fallback`` did not enumerate the port's cipher suites, so it
        # cannot answer for one that did.
        if getattr(endpoint, "scan_error", None) or getattr(endpoint, "sslyze_fallback", None):
            return False
        return bool(getattr(endpoint, "tls_version", None)) or (
            getattr(endpoint, "protocol", None) in _BROKER_PLAINTEXT_LABELS
        )
    if family == "email":
        # 278 D-36: ``email_scan_json`` sits on ONE row per host, the lowest port (25, written even when
        # it did not answer), so a finding on 465, 587, 143, 993, 110 or 995 could never close. The row is
        # its own evidence: the carrier row as before, or any row that completed a handshake in this scan
        # (no scan_error, no tls_blocker_reason, no sslyze_fallback, a tls_version). A fallback row did
        # not enumerate the port's suites, so it cannot answer for one that did.
        if _has_evidence(value):
            return True
        return bool(
            getattr(endpoint, "tls_version", None)
            and not getattr(endpoint, "scan_error", None)
            and not getattr(endpoint, "tls_blocker_reason", None)
            and not getattr(endpoint, "sslyze_fallback", None)
        )
    return _has_evidence(value)


def tls_suite_check_allows_closure(
    endpoints: Any, labels: Any = None
) -> bool:
    """Phase 277 review D-36, neutral since Phase 278 D-20: may these rows (one host:port, this
    scan) close a weak-cipher-suite finding?

    The row stores one suite, so a handshake-level row says nothing about the other suites the
    port accepts. Closure needs a complete enumeration (sslyze, TLS 1.0, 1.1, 1.2 and 1.3 all
    finished, a suite accepted, none flagged; D-41) of the port in this scan: ``tls_suite_check``
    is ``clean`` on a TLS row of one of ``labels`` and no such row there says ``weak``. NULL (not
    enumerated, partial, a row from before the column) and ``weak`` refuse. A port that now answers
    only in plaintext has no TLS row, and the finding is gone with the TLS listener (D-30).
    ``labels`` defaults to the broker TLS labels; email passes ``EMAIL_TLS_FAMILY_LABELS``.
    """
    wanted = _BROKER_TLS_FAMILY_LABELS if labels is None else labels
    verdicts = [
        getattr(ep, "tls_suite_check", None)
        for ep in endpoints
        if getattr(ep, "protocol", None) in wanted
    ]
    if "weak" in verdicts:
        return False
    if "clean" in verdicts:
        return True
    return not verdicts


def _kerberos_lists_etypes(value: Any) -> bool:
    """True iff stored ``kerberos_scan_json`` carries a non-empty ``etypes`` list."""
    return _kerberos_etype_doc(value) is not None


def kerberos_etype_realm(value: Any) -> Optional[str]:
    """The realm (upper-cased) whose etypes a stored ``kerberos_scan_json`` lists.

    None when it lists no etypes or names no realm. 276 D-47: closure compares it
    with the realm the finding came from, because a finding's identity is host,
    port and title and one KDC can answer for more than one realm.
    """
    doc = _kerberos_etype_doc(value)
    realm = doc.get("realm") if doc else None
    return (realm.strip().upper() or None) if isinstance(realm, str) else None


def _kerberos_etype_doc(value: Any) -> Optional[Dict[str, Any]]:
    """The parsed ``kerberos_scan_json`` when it lists etypes, else None."""
    if isinstance(value, (str, bytes)):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            return None
    if not isinstance(value, dict):
        return None
    etypes = value.get("etypes")
    return value if isinstance(etypes, list) and etypes else None


def probe_family_rechecked(probe_health: Dict[str, Any], family: Optional[str]) -> bool:
    """Phase 229 D-21: PUBLIC predicate - did `family` genuinely re-probe?

    True when the family's status is "healthy", or "no_targets" for a family
    whose spec opts in via no_targets_is_recheck (only "http"). False for
    not_run, unhealthy, an unknown family, or a missing entry.
    """
    spec = _FAMILY_SPEC.get(family) if family else None
    if spec is None:
        return False
    entry = (probe_health or {}).get(family)
    if not isinstance(entry, dict):
        return False
    status = entry.get("status")
    if status == "healthy":
        return True
    if status == "no_targets":
        return spec.no_targets_is_recheck
    return False


def assess_probe_health(
    cfg: Any, endpoints: Iterable[Any], run_stats: Optional[Dict[str, Any]]
) -> Dict[str, Dict[str, Any]]:
    """Positively assert per-family probe health from family-specific evidence.

    Returns {family: {"status", "evidence_field", "endpoints_seen",
    "endpoints_with_evidence"}} for every family in _FAMILY_SPEC.

    Derivation order (exactly, per plan <behavior>):
      1. family disabled in cfg (or the family's disabled_extra predicate
         fires, e.g. non-deep TLS)                -> not_run
      2. family's timing key absent from
         run_stats["timings_sec"]                  -> not_run
      3. endpoints_with_evidence > 0                -> healthy
      4. endpoints_seen == 0                         -> no_targets
      5. otherwise (seen but none carry evidence)    -> unhealthy

    scan_error and exit status are NEVER consulted — see module docstring.
    A present timing key may only downgrade nothing (it is required to even
    reach step 3); its ABSENCE downgrades to not_run. It never upgrades a
    family to healthy — that requires actual evidence-column content.
    """
    endpoint_list = list(endpoints)
    timings = ((run_stats or {}).get("timings_sec") or {})

    result: Dict[str, Dict[str, Any]] = {}
    for family, spec in _FAMILY_SPEC.items():
        disabled = False
        if spec.enable_attr is not None:
            disabled = not bool(getattr(cfg.connectors, spec.enable_attr, False))
        if not disabled and spec.disabled_extra is not None and spec.disabled_extra(cfg):
            disabled = True

        if disabled or spec.timing_key not in timings:
            result[family] = {
                "status": "not_run",
                "evidence_field": spec.evidence_field,
                "endpoints_seen": 0,
                "endpoints_with_evidence": 0,
            }
            continue

        seen = [e for e in endpoint_list if getattr(e, "protocol", None) in spec.protocols]
        with_evidence = [
            e for e in seen if _has_evidence(getattr(e, spec.evidence_field, None))
        ]

        if len(with_evidence) > 0:
            status = "healthy"
        elif len(seen) == 0:
            status = "no_targets"
        else:
            status = "unhealthy"

        result[family] = {
            "status": status,
            "evidence_field": spec.evidence_field,
            "endpoints_seen": len(seen),
            "endpoints_with_evidence": len(with_evidence),
        }

    return result


def persist_scope_signature(
    db_path: str,
    scan_run_id: Optional[str],
    cfg: Any,
    endpoints: Iterable[Any],
    run_stats: Optional[Dict[str, Any]],
) -> Optional[str]:
    """Write ONE scan_scope_signatures row for `scan_run_id`, at scan COMPLETION.

    Returns the digest that was written, or None if the write was skipped
    (missing scan_run_id/db_path) or failed.

    Written at scan completion rather than scan start: a scan that crashes
    before producing endpoints then leaves NO signature row at all — the
    honest outcome, because Phase 180 must treat a MISSING signature as
    NOT-COMPARABLE, never as comparable-by-default. Do not call this
    function speculatively before a scan has finished.

    Idempotent under --resume-scan-id: scan_run_id is unique-indexed, so a
    second call for the same scan_run_id UPDATEs the existing row in place
    rather than inserting a duplicate (which would raise IntegrityError).

    ``sensor_set`` records the sensors whose rows are in this scan (272 D-15),
    never the enrolled fleet, and is the empty list for a CLI scan.

    Sensor-origin limitation: this signature covers scan_run_id-bearing CLI
    scans only. quirk/cli/console_cmd.py::_ingest_envelope (~line 565)
    constructs CryptoEndpoint rows with sensor_id/segment set but NEVER sets
    scan_run_id, so sensor-origin findings have no signature and are
    excluded from closure by user decision (179-CONTEXT.md § Sensor-Origin
    Coverage). Synthesising a scan_run_id per envelope was rejected: the
    envelope is not a scan, and its port scope / profile / extras were
    decided on the sensor and may not be recoverable — that would produce a
    signature that is structurally present but semantically empty, which is
    worse than an absent one, because it would pass a mismatch check it
    never actually evaluated. Operator-facing documentation of this
    limitation is Plan 05's responsibility; this function only records it.
    """
    if not scan_run_id or not db_path:
        logger.warning(
            "scope_signature: skipped — missing scan_run_id or db_path"
        )
        return None

    try:
        endpoint_list = list(endpoints)
        with get_session(db_path) as session:
            sig = build_scope_signature(cfg, endpoint_list)
            health = assess_probe_health(cfg, endpoint_list, run_stats)
            digest = compute_signature_digest(sig)

            existing = (
                session.query(ScanScopeSignature)
                .filter(ScanScopeSignature.scan_run_id == scan_run_id)
                .one_or_none()
            )
            row = existing if existing is not None else ScanScopeSignature(
                scan_run_id=scan_run_id
            )

            row.signature_version = sig["signature_version"]
            row.port_scope = sig["port_scope"]
            row.profile = sig["profile"]
            row.extras_present = json.dumps(sig["extras_present"], sort_keys=True)
            row.credentials_present = json.dumps(
                sig["credentials_present"], sort_keys=True
            )
            row.sensor_set = json.dumps(sig["sensor_set"], sort_keys=True)
            row.target_set_digest = sig["target_set_digest"]
            row.probe_health_json = json.dumps(health, sort_keys=True)
            row.digest = digest
            row.created_at = datetime.now(timezone.utc)

            if existing is None:
                session.add(row)
            session.commit()

        return digest
    except Exception:
        # Advisory bookkeeping layered on already-valid, already-persisted
        # endpoint data — must never be able to fail the scan it attaches
        # to (mirrors persist_remediation_snapshot's exception-guard style).
        logger.exception(
            "scope_signature: failed to persist for scan_run_id=%s", scan_run_id
        )
        return None
