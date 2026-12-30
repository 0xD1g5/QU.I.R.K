"""Post-scan findings evaluator — NOT the score engine.

Quantum-readiness scoring lives in `quirk/intelligence/`. This module
handles per-finding evaluation and deduplication only.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Tuple

from cyclonedx.model.crypto import CryptoPrimitive

# Phase 255-06 (I2): this top-level classifier import is acyclic only because
# quirk.cbom.classifier imports nothing from the engine, and the builder's
# evidence import is function-local (255-08). Moving either to module level
# would close the evaluator -> builder -> evidence -> evaluator cycle.
from quirk.cbom.classifier import classify_algorithm
from quirk.compliance import COMPLIANCE_MAP, normalize_finding_title
from quirk.util.broker_detail import (
    UNCONFIRMED_SENTENCE, broker_type_unconfirmed, redis_reply_kind,
)
from quirk.reports.content_model import (
    ALGO_IMPACT_MAP,
    FALLBACK_QUANTUM_RISK,
    quantum_risk_for,
    REMEDIATION_CATALOG,
    _classify_finding,
)
from quirk.scanner.jwt_scanner import ADVISORY_JWKS_VERIFY_DISABLED
from quirk.scanner.rest_fuzz_catalog import (
    REST_FUZZ_OBSERVED_KINDS,
    REST_FUZZ_SEVERITY,
    has_observation_for,
)
from quirk.scanner.saml_scanner import OIDC_ALG_SEVERITY
from quirk.scanner.target_outcome import (
    COVERAGE_SKIP_ADVISORY_CATEGORIES,
    LIVENESS_PREPASS_CATEGORIES,
    SKIP_REASON_TO_ADVISORY_CATEGORY,
)
from quirk.util.jwt_alg import (
    BEARER_ALG_ABSENT_MARKER,
    is_unsigned_jwt_alg,
    jwk_has_secret_material,
)
from quirk.util.openapi_rows import (
    SERVICE_SECURITY_SCHEME_PREFIX,
    read_openapi_rows,
    scan_identity,
)
from quirk.util.ports import WELL_KNOWN_TLS_PORTS
from quirk.util.sanitize import sanitize_scanner_text
from quirk.util.tls_rows import (  # noqa: F401 - re-exported (Phase 238 WR-07)
    is_observed_mtls,
    is_post_handshake_failure,
    mtls_required_variant,
    runs_tls_certificate_checks,
)
from quirk.scanner.tls_suite_check import weak_suite_text  # Phase 278 D-18: one text for broker and email
from quirk.util.weak_crypto import (
    has_legacy_tls_versions_signal,
    has_weak_tls_suite,  # Phase 278 D-18/D-35: the one row predicate of the finding and its counter
    is_max_legacy_tls,
    is_quantum_vulnerable_cert_key,
    is_rsa_key_alg,
    is_undersized_ecdsa,
    is_undersized_rsa,
    is_weak_cipher,
    is_weak_saml_key,
    is_weak_signature_hash,
    is_weak_tls_suite,  # Phase 278 D-35: the MEDIUM looks at the stored suite only
    kerberos_weak_etype,
)


# Phase 72 D-04 / D-04a: module-private severity rank used by _dedupe_findings sort
# key. Lower rank = higher severity; CRITICAL sorts first so high-severity findings
# cluster at the top of dedup output. Also used by the dedup tie-break — when two
# findings collide on the dedup key, the lower-rank (higher-severity) finding wins.
_SEVERITY_RANK = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}

# Phase 49 D-02 + Pitfall 1: canonical-key lookup for COMPLIANCE_MAP.
# COMPLIANCE_MAP keys are the LITERAL emitted titles (parens preserved).
# The 7 f-string titles whose runtime form contains an interpolated value
# are mapped via quirk.compliance.normalize_finding_title (longest-prefix-
# first, default TITLE_PREFIX_ALIASES table). Any title not matching a
# known prefix is returned verbatim — fixed-string titles (incl. those
# with parens like "Legacy TLS versions allowed (TLS 1.0/1.1)" and
# "Plaintext Redis listener (no auth)") look up directly.
#
# Phase 178 IDENT-01: the normalizer itself (formerly a private
# compliance-only normalizer defined in this module) now lives in
# quirk/compliance/__init__.py as the single public normalize_finding_title,
# collapsing what were three separate copies (this module, an inline loop
# in quirk/compliance/__init__.py, and an ad-hoc reimplementation in
# tests/fixtures/chaos_lab_findings.py) into one.

# (version_prefix, severity, eol_label)
_OPENSSL_EOL: List[Tuple[str, str, str]] = [
    ("0.", "CRITICAL", "OpenSSL 0.x"),
    ("1.0.", "CRITICAL", "OpenSSL 1.0.x (EOL Dec 2019)"),
    ("1.1.", "HIGH", "OpenSSL 1.1.x (EOL Sep 2023)"),
    ("3.0.", "HIGH", "OpenSSL 3.0.x (EOL Apr 2026)"),
    ("3.1.", "HIGH", "OpenSSL 3.1.x (EOL Mar 2025)"),
]

_OPENSSL_NAMES = frozenset({"openssl", "libssl", "libssl1.0", "libssl1.0.0", "libssl1.1", "libssl3", "libcrypto", "libcrypto3"})

# Phase 48 D-06: canonical NIST IR 8547 deprecation phrase. The single
# authoritative anchor for the v4.6 quantum-vulnerable recommendation suffix
# and for Phase 49 (Compliance Mapping). Per-finding drift is structurally
# impossible because every quantum-vulnerable finding receives this exact
# constant via _build_finding(quantum_vulnerable=True).
NIST_IR_8547_DEPRECATION = (
    "Per NIST IR 8547, RSA and ECC are deprecated after 2030 and "
    "disallowed after 2035."
)


# Phase 255-06 (CLASS-04): ssh-audit pseudo-algorithms advertise protocol
# extensions (strict KEX, RFC 8308 ext-info), not key exchanges.
_SSH_KEX_PSEUDO_PREFIXES = ("kex-strict-", "ext-info-")


def _ssh_offered_kex(e: Any) -> Optional[List[str]]:
    """Return the key-exchange names an SSH row's ssh-audit JSON offered.

    None means the key exchange was not observed: no ssh_audit_json, invalid
    JSON, no or an empty "kex" list, or only ssh-audit pseudo-entries.
    """
    # A-04 / C4: function-local import, first statement, never inside a
    # branch. A module-level import would close the cycle
    # findings_evaluator -> cbom.builder -> intelligence.evidence ->
    # findings_evaluator (evidence imports this module; 255-08 makes the
    # builder import evidence predicates).
    from quirk.cbom.builder import _extract_ssh_algorithms

    raw = getattr(e, "ssh_audit_json", None)
    if not raw:
        return None
    try:
        items = _extract_ssh_algorithms(raw).get("kex")
    except AttributeError:
        # Valid JSON that is not an object (null, a list, a scalar):
        # the builder calls data.get(), so treat it as not observed.
        return None
    if not items:
        return None
    names: List[str] = []
    for item in items:
        name = item.get("algorithm") if isinstance(item, dict) else None
        if not isinstance(name, str) or not name:
            continue
        if name.startswith(_SSH_KEX_PSEUDO_PREFIXES):
            continue
        names.append(name)
    return names or None


def _ssh_kex_is_pqc(kex: List[str]) -> bool:
    """True when any offered KEX classifies as a KEM at NIST level >= 1."""
    for name in kex:
        primitive, level, _classical = classify_algorithm(name)
        if primitive == CryptoPrimitive.KEM and (level or 0) >= 1:
            return True
    return False


def _ssh_kex_unrecognised(kex: List[str]) -> List[str]:
    """Offered KEX names the classifier cannot rate (no NIST level).

    Code review WR-01: only a name with a known level can be called
    classical. An unrated name may be a hybrid post-quantum KEX the table
    does not list yet.
    """
    unrecognised = []
    for name in kex:
        _primitive, level, _classical = classify_algorithm(name)
        if level is None:
            unrecognised.append(name)
    return unrecognised


def _ssh_name_list(names: List[str], limit: int = 3) -> str:
    """First ``limit`` names, then "and N more" when any were left out
    (code review IN-02)."""
    shown = ", ".join(names[:limit])
    omitted = len(names) - limit
    if omitted > 0:
        shown += f" and {omitted} more"
    return shown


# Phase 277 DETECT-16 (D-04): what a plaintext Redis finding may claim is what
# the server's answer to PING proved, and nothing beyond it. "+PONG" keeps the
# title "Plaintext Redis listener (no auth)"; every other reading is titled
# "Plaintext Redis listener". The two titles share one identity
# (quirk.compliance.TITLE_PREFIX_ALIASES, the dashboard title bridge), so a
# listener whose answer changes is the same finding. The title literals live at
# the two emit sites below so the title-extraction gates still see them.
_REDIS_PLAIN_TEXTS: Dict[Optional[str], Tuple[str, str]] = {
    "PONG": (
        "This Redis instance accepts plaintext connections without "
        "authentication. Cached session data, application secrets, and "
        "queued jobs are readable and writable by any network reachable "
        "client.",
        "Enable TLS on port 6380 and require AUTH; bind plaintext port to "
        "localhost only or disable.",
    ),
    "NOAUTH": (
        "This Redis instance accepts plaintext connections and answered a "
        "PING with NOAUTH, so it asks clients for a password. The password, "
        "and every command and value sent after it, cross the network in "
        "clear text and can be read by anyone on the network path.",
        "Enable TLS on port 6380 and require clients to use it; bind the "
        "plaintext port to localhost only or disable it.",
    ),
    "DENIED": (
        "This Redis instance accepts plaintext connections and answered a "
        "PING with DENIED: it runs in protected mode and refused this remote "
        "client. The listener itself is reachable in plaintext, so any "
        "password or data a permitted client sends crosses the network in "
        "clear text.",
        "Enable TLS on port 6380 and require clients to use it; bind the "
        "plaintext port to localhost only or disable it. Do not switch "
        "protected mode off to allow remote plaintext access.",
    ),
    None: (
        "This Redis instance accepts plaintext connections. What the server "
        "answered was not recorded for this row, so whether it asks for a "
        "password is not known. Anything a client sends crosses the network "
        "in clear text.",
        "Enable TLS on port 6380 and require clients to use it; bind the "
        "plaintext port to localhost only or disable it. Rescan to record "
        "what the server answers.",
    ),
}


def redis_plain_finding_text(kind: Optional[str]) -> Tuple[str, str]:
    """(description, recommendation) for a plaintext Redis row.

    ``kind`` is the value :func:`quirk.util.broker_detail.redis_reply_kind`
    returned; anything outside the three kinds reads as "not recorded".
    """
    return _REDIS_PLAIN_TEXTS.get(kind, _REDIS_PLAIN_TEXTS[None])


def _build_finding(
    *,
    severity: str,
    host: str,
    port: int,
    title: str,
    description: str,
    recommendation: str,
    quantum_vulnerable: bool = False,
    check_id: str = "",
    use_catalog_recommendation: bool = True,
) -> Dict[str, Any]:
    """Single chokepoint for finding construction (Phase 48 D-02).

    Enforces non-empty ``description`` and ``recommendation``. Appends
    :data:`NIST_IR_8547_DEPRECATION` to ``recommendation`` (separated by a
    single space) when ``quantum_vulnerable`` is ``True`` AND no catalog entry
    exists for the detected crypto class (D-05 / Phase 99). Raises
    ``ValueError`` if either description or recommendation is empty or
    whitespace-only.

    Phase 99 (D-02/D-04/D-05):
    - ``check_id``: optional crypto-class key hint for ``_classify_finding``
      (used by codesign expiry findings whose titles contain no RSA/SHA keyword).
    - ``quantum_risk``: populated from ``ALGO_IMPACT_MAP[crypto_class][2]``
      when a crypto class is matched, else from ``FALLBACK_QUANTUM_RISK``.
    - Catalog-matched findings (``REMEDIATION_CATALOG``) have their
      recommendation replaced with the catalog-specific string (D-04).
    - ``NIST_IR_8547_DEPRECATION`` is appended ONLY when ``quantum_vulnerable``
      is ``True`` AND the crypto class has no catalog entry (D-05).

    The recommendation is deterministic so ``_dedupe_findings`` correctness
    is preserved (see NOTE at line ~189).

    Phase 256 C2 / A-03: ``use_catalog_recommendation=False`` keeps the
    caller's recommendation verbatim (no ``REMEDIATION_CATALOG`` override, no
    NIST IR 8547 append) while ``quantum_risk`` still follows the crypto class.
    Needed for identity findings (Kerberos, DNSSEC) whose title or description
    classifies as a TLS class but whose locked remediation is not TLS text.
    ``check_id`` cannot do this (it only adds a class hint), and the
    whole-token matcher is deliberately not touched.
    """
    if not description or not description.strip():
        raise ValueError("_build_finding requires a non-empty description")
    if not recommendation or not recommendation.strip():
        raise ValueError("_build_finding requires a non-empty recommendation")
    rec = recommendation.strip()

    # Phase 99 D-02/D-04/D-05: build intermediate finding dict for _classify_finding
    proto_finding: Dict[str, Any] = {
        "severity": severity,
        "title": title,
        "description": description.strip(),
        "check_id": check_id,
    }
    crypto_class = _classify_finding(proto_finding)

    # D-04: catalog-matched findings use catalog recommendation (overrides caller-supplied)
    if not use_catalog_recommendation:
        pass
    elif crypto_class and crypto_class in REMEDIATION_CATALOG:
        rec = REMEDIATION_CATALOG[crypto_class]
    elif quantum_vulnerable:
        # D-05: no catalog match + quantum_vulnerable → append NIST boilerplate
        rec = f"{rec} {NIST_IR_8547_DEPRECATION}"

    # D-02: attach quantum_risk sentence. Phase 279 D-18: the class is set by the same
    # statement, so the two cannot disagree.
    quantum_risk, quantum_risk_class = quantum_risk_for(crypto_class)

    return {
        "severity": severity,
        "host": host,
        "port": port,
        "title": title,
        "description": description.strip(),
        "recommendation": rec,
        "check_id": check_id,
        "quantum_risk": quantum_risk,
        "quantum_risk_class": quantum_risk_class,
        # Phase 49 D-02: eager compliance attachment via the chokepoint.
        "compliance": COMPLIANCE_MAP.get(normalize_finding_title(title), []),
    }


def _pkg_major(version: str) -> Optional[int]:
    try:
        return int(version.split(".")[0])
    except (ValueError, IndexError, AttributeError):
        return None


def _evaluate_container_package(
    host: str, port: int, pkg_name: str, pkg_version: str
) -> Optional[Dict[str, Any]]:
    name = pkg_name.lower()
    version = pkg_version or ""

    if name in _OPENSSL_NAMES:
        for prefix, sev, label in _OPENSSL_EOL:
            if version.startswith(prefix):
                return _build_finding(
                    severity=sev,
                    host=host,
                    port=port,
                    title=f"End-of-life {label} in container image",
                    description=(
                        "The container image bundles an end-of-life OpenSSL release "
                        "that no longer receives upstream security patches. Newly "
                        "disclosed CVEs will not be fixed in this image."
                    ),
                    recommendation=(
                        f"{label} has reached end-of-life and no longer receives security patches. "
                        "Update the base image to a supported distribution with a current OpenSSL version."
                    ),
                )
        return _build_finding(
            severity="LOW",
            host=host,
            port=port,
            title=f"Container image uses quantum-vulnerable crypto library ({name}@{version})",
            description=(
                "The container image bundles a classical cryptographic library "
                "(RSA/ECDSA-based) vulnerable to a sufficiently large quantum "
                "computer. Long-lived data encrypted by services in this image "
                "faces 'harvest now, decrypt later' risk."
            ),
            recommendation=(
                "Plan migration to ML-KEM (FIPS 203) for key exchange and "
                "ML-DSA (FIPS 204) or SLH-DSA (FIPS 205) for signatures once "
                "upstream library support is available."
            ),
            quantum_vulnerable=True,
        )

    if name == "cryptography":
        major = _pkg_major(version)
        if major is not None and major < 3:
            return _build_finding(
                severity="HIGH",
                host=host,
                port=port,
                title=f"Severely outdated Python cryptography package ({version}) in container image",
                description=(
                    "The container image ships a years-old release of the Python "
                    "'cryptography' package with multiple known CVEs. Vulnerabilities "
                    "in TLS, X.509 parsing, and key handling are not patched."
                ),
                recommendation=(
                    f"cryptography {version} is over 4 years old with multiple known CVEs. "
                    "Update to the latest version and rebuild the container image."
                ),
            )
        if major is not None and major < 41:
            return _build_finding(
                severity="MEDIUM",
                host=host,
                port=port,
                title=f"Outdated Python cryptography package ({version}) in container image",
                description=(
                    "The container image ships an outdated release of the Python "
                    "'cryptography' package that may have unpatched vulnerabilities."
                ),
                recommendation=(
                    f"cryptography {version} may have unpatched vulnerabilities. "
                    "Update to the latest version and rebuild the container image."
                ),
            )

    if name == "pyopenssl":
        major = _pkg_major(version)
        if major is not None and major < 20:
            return _build_finding(
                severity="MEDIUM",
                host=host,
                port=port,
                title=f"Outdated pyOpenSSL package ({version}) in container image",
                description=(
                    "The container image ships an outdated pyOpenSSL release that "
                    "may have known vulnerabilities in TLS or certificate handling."
                ),
                recommendation=(
                    f"pyOpenSSL {version} may have known vulnerabilities. "
                    "Update to the latest version."
                ),
            )

    if name in {"libgcrypt20", "libgcrypt"}:
        if version.startswith("1.8."):
            return _build_finding(
                severity="MEDIUM",
                host=host,
                port=port,
                title=f"Outdated libgcrypt ({version}) in container image",
                description=(
                    "The container image bundles libgcrypt 1.8.x, an outdated "
                    "branch that no longer receives current security fixes."
                ),
                recommendation="libgcrypt 1.8.x is outdated. Update the base image.",
            )

    return _build_finding(
        severity="LOW",
        host=host,
        port=port,
        title=f"Container image contains crypto library ({name}@{version})",
        description=(
            "The container image inventory includes a cryptographic library "
            "that should be tracked for lifecycle and CVE exposure."
        ),
        recommendation="Review cryptographic library inventory and plan lifecycle management.",
    )


def _error_category(desc: str) -> str:
    if not desc:
        return ""
    if ":" in desc:
        return desc.split(":", 1)[0].strip()
    return desc.strip()


# Phase 228 D-05 / Phase 238 D-14 / WR-07: the TLS-row predicates live in
# quirk.util.tls_rows so the evaluator, the dashboard deriver and closure share
# one implementation (imported at the top of this module, re-exported here).


# Phase 238 D-14: the recommendation _postprocess_findings gives the HTTP
# sibling it rewrites to "mTLS required". The post-handshake INFO reuses it so
# _dedupe_findings (keyed on host, port, title, recommendation) collapses the
# pair into one finding.
_MTLS_POSTPROCESS_RECOMMENDATION = (
    "Service appears to require client authentication for TLS handshake. "
    "Validate client certificate requirements, trust chain, and onboarding flow."
)


# 256 review WR-05: the text a retitled HTTP finding takes. The blocked pair
# is shared with scan_error_findings, so the finding reads the same whichever
# row produced it.
_MTLS_REWRITE_DESCRIPTION = (
    "A TLS service on this port requires client certificate authentication "
    "(mTLS), and the HTTP response recorded here came from that same service, "
    "so this is not a plaintext HTTP service. The trust chain and onboarding "
    "flow should be validated out-of-band."
)
_HANDSHAKE_BLOCKED_DESCRIPTION = (
    "The TLS handshake failed or timed out, so QUIRK could not "
    "evaluate the negotiated protocol version, cipher suite, or "
    "certificate. The endpoint's cryptographic posture is unknown "
    "and may hide misconfigurations."
)
_HANDSHAKE_BLOCKED_RECOMMENDATION = (
    "TLS handshake failure is blocking accurate cryptographic assessment. "
    "Validate handshake policy and endpoint expectations."
)


EMAIL_PROTOCOLS = frozenset({
    "SMTP-STARTTLS", "SMTPS", "IMAP-STARTTLS", "IMAPS", "POP3-STARTTLS", "POP3S",
})


def _is_max_legacy_tls(ep: Any) -> bool:
    # Phase 236 D-01/D-20: thin wrapper over the shared HIGH-tier predicate in
    # quirk.util.weak_crypto.is_max_legacy_tls(), the same one the dashboard
    # deriver calls, so the two surfaces cannot drift on the tier boundary.
    return is_max_legacy_tls(
        getattr(ep, "tls_version", "") or "",
        getattr(ep, "tls_supported_versions", "") or "",
    )


def _has_legacy_tls_versions(ep: Any) -> bool:
    # Phase 211-03: thin wrapper -- the predicate itself now lives in
    # quirk.util.weak_crypto.has_legacy_tls_versions_signal(), shared with
    # evidence.py's endpoint-derived legacy_tls_count counter so the two
    # pipelines cannot drift apart on what counts as legacy TLS.
    return has_legacy_tls_versions_signal(
        getattr(ep, "tls_version", "") or "",
        getattr(ep, "tls_supported_versions", "") or "",
    )


_SENTINEL = object()


def _chain_verified(ep: Any) -> Optional[bool]:
    """Return tri-state chain-verification result for ``ep``.

    Phase 46 (TLS-FIND-06): prefer the direct ``chain_verified`` column
    (now declared on CryptoEndpoint as Boolean nullable). Fall back to
    the legacy ``tls_capabilities_json`` blob for backward compatibility
    with rows written before the column existed. Returns ``None`` when
    no signal is available — callers MUST treat ``None`` as indeterminate
    (D-04: untrusted-CA branch fires only on explicit ``False``).
    """
    cv_direct = getattr(ep, "chain_verified", _SENTINEL)
    if cv_direct is not _SENTINEL and cv_direct is not None:
        return bool(cv_direct)
    caps_raw = getattr(ep, "tls_capabilities_json", None)
    if not caps_raw:
        return None
    try:
        caps = json.loads(caps_raw)
        val = caps.get("chain_verified")
        return bool(val) if val is not None else None
    except Exception:
        return None


def _normalize_finding(f: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(f)
    title = (out.get("title") or "").strip()

    if title in {"Plaintext HTTP service detected", "HTTP on TLS-designated port"}:
        out["severity"] = "HIGH"
    elif title in {"Unknown open service", "TLS handshake blocked assessment"}:
        out["severity"] = "MEDIUM"
    elif title == "Legacy TLS versions allowed (TLS 1.0/1.1)":
        out["severity"] = "LOW"
    elif title in {"SSH quantum planning advisory", "mTLS required", "Informational protocol observation",
                   "AD CS checks not completed", "DNSSEC checks not completed"}:
        out["severity"] = "INFO"

    return out


def report_dedupe_key(host: Any, port: Any, title: Any,
                      recommendation: Any) -> Tuple[str, int, str, str]:
    """The report's same-address dedupe key: (host, port, title, recommendation).

    ``_dedupe_findings`` keys on it, and the dashboard's per-endpoint dedupe
    calls it with the report's own title and recommendation for each item
    (256 review iteration 2 WR-01), so both surfaces collapse exactly the same
    findings.
    """
    return (host or "", int(port or 0), title or "", recommendation or "")


def severity_outranks(new: Any, old: Any) -> bool:
    """True when severity ``new`` is strictly higher than ``old``: the
    survivor rule of ``_dedupe_findings`` and of the dashboard's per-endpoint
    dedupe (256 review iteration 2 IN-04: one rank table). An unknown or
    missing severity ranks as INFO.
    """
    return (_SEVERITY_RANK.get(str(new or "INFO").upper(), 4)
            < _SEVERITY_RANK.get(str(old or "INFO").upper(), 4))


def report_endpoint_findings(e: Any) -> List[Dict[str, Any]]:
    """The report's ``evaluate_endpoints`` findings for one row on its own,
    with the console's designated TLS ports (Phase 266 D-15:
    ``console_tls_designated_ports()``, memoized, so cheap per endpoint).

    Used by the dashboard to read the report's recommendation for a finding
    its own builders emit with different text (256 review iteration 2 WR-01).
    """
    from quirk.util.server_config import console_tls_designated_ports

    return evaluate_endpoints(
        SimpleNamespace(scan=SimpleNamespace(
            tls_designated_ports=console_tls_designated_ports())), [e])


def _dedupe_findings(findings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    # NOTE (Phase 48 D-02/D-06): _build_finding appends NIST_IR_8547_DEPRECATION
    # to recommendation deterministically for quantum_vulnerable=True findings.
    # Same input recommendation -> same output recommendation -> two findings
    # that previously deduped on (host, port, title, recommendation) continue
    # to dedup. T-48-03 mitigation.
    deduped: Dict[Tuple[str, int, str, str], Dict[str, Any]] = {}

    for finding in findings:
        f = _normalize_finding(finding)
        key = report_dedupe_key(
            f.get("host", ""), f.get("port"), f.get("title", ""),
            f.get("recommendation", ""),
        )
        prior = deduped.get(key)
        if prior is None:
            deduped[key] = f
            continue
        # Phase 72 D-04: rank inverted (CRITICAL=0..INFO=4); lower rank = higher severity.
        if severity_outranks(f.get("severity", "INFO"), prior.get("severity", "INFO")):
            deduped[key] = f

    # Phase 72 D-04 / WR-24: stable sort key — severity_rank first so high-severity
    # findings cluster. 'recommendation' dropped from key: remediation-text edits no
    # longer reshuffle golden output. C-4 adjudication: "finding_id" in D-04 maps to
    # `title` (no finding_id column exists in the dedup tuple).
    return [
        deduped[k]
        for k in sorted(
            deduped.keys(),
            key=lambda x: (
                _SEVERITY_RANK.get(str(deduped[x].get("severity", "INFO")).upper(), 4),
                x[2],  # title — per Phase 72 C-4 mapping for D-04's "finding_id"
                x[0],  # host
                x[1],  # port
            ),
        )
    ]


_SIBLING_RANK = {"mtls": 0, "blocked": 1, "tls": 2}


_BLOCKED_TLS_CATEGORIES = frozenset({"TLS_HANDSHAKE_FAILED", "TIMEOUT"})


def is_handshake_blocked_row(e: Any) -> bool:
    """True when a row's own finding is "TLS handshake blocked assessment":
    a TLS row whose terminal scan error (``scan_error_is_terminal``) is a
    TLS_HANDSHAKE_FAILED or TIMEOUT. ``scan_error_findings`` and the HTTP
    rewrite's "blocked" verdict both read it (256 review iteration 2 IN-01).
    """
    return (
        getattr(e, "protocol", None) == "TLS"
        and scan_error_is_terminal(e)
        and _error_category(getattr(e, "scan_error", "") or "") in _BLOCKED_TLS_CATEGORIES
    )


def is_starttls_downgrade_row(e: Any) -> bool:
    """True when a row raises EMAIL-08 "STARTTLS downgrade risk on SMTP": an
    SMTP-STARTTLS row on port 25 on which TLS was actually negotiated.

    Phase 265 D-16: read by ``evaluate_email_endpoints`` and by the Motion
    tab (``routes/scan.py::_derive_motion_findings``) so both apply one rule.
    A refused, timed-out, unreachable or not-offered port 25 has no
    tls_version, so it is never a stripping risk.
    """
    try:
        port = int(getattr(e, "port", 0) or 0)
    except (TypeError, ValueError):
        return False
    return (
        port == 25
        and getattr(e, "protocol", None) == "SMTP-STARTTLS"
        and bool(getattr(e, "tls_version", None))
    )


def is_non_pfs_email_row(e: Any) -> bool:
    """True when a mail row raises EMAIL-09 MEDIUM "Non-PFS cipher suite on email
    TLS endpoint": no forward secrecy on a negotiated TLS version below 1.3, with
    a stored suite that is not itself flagged weak (the HIGH weak-suite finding
    covers that one).

    Phase 279 D-23: read by ``_email_pairs`` and by the Motion tab
    (``routes/scan.py::_derive_motion_findings``), so the tab says MEDIUM where
    Findings does. Extracted from ``_email_pairs`` unchanged.
    """
    tls_version = getattr(e, "tls_version", "") or ""
    return bool(
        getattr(e, "tls_pfs_supported", None) is False
        and tls_version
        and tls_version != "TLSv1.3"
        and not is_weak_tls_suite(getattr(e, "cipher_suite", None))
    )


def is_starttls_not_offered_row(e: Any) -> bool:
    """True when a mail server answered on a STARTTLS port without offering
    STARTTLS (the 265-01 ``STARTTLS_NOT_OFFERED`` row): a ``*-STARTTLS`` row
    with that blocker and no negotiated tls_version.

    Phase 265 D-02/D-16: read by ``evaluate_email_endpoints`` (the HIGH
    "Mail service does not offer STARTTLS") and by the Motion tab
    (``routes/scan.py::_derive_motion_findings``).
    """
    protocol = getattr(e, "protocol", None) or ""
    return (
        isinstance(protocol, str)
        and protocol.endswith("-STARTTLS")
        and getattr(e, "tls_blocker_reason", None) == "STARTTLS_NOT_OFFERED"
        and not getattr(e, "tls_version", None)
    )


_STARTTLS_CLIENT_LABELS = {
    "SMTP-STARTTLS": "SMTP submission",
    "IMAP-STARTTLS": "IMAP",
    "POP3-STARTTLS": "POP3",
}


def starttls_not_offered_text(e: Any) -> Tuple[str, str]:
    """(description, recommendation) for a STARTTLS_NOT_OFFERED row.

    Phase 265 D-02: the one text source for the evaluator finding and the
    Motion tab row, so both surfaces say the same thing. Port 25 is relay
    traffic between servers; every other STARTTLS port carries client
    credentials and message content.
    """
    port = int(getattr(e, "port", 0) or 0)
    protocol = getattr(e, "protocol", "") or ""
    if port == 25 and protocol == "SMTP-STARTTLS":
        return (
            "Mail between servers on port 25 travels in cleartext because "
            "this server does not offer STARTTLS.",
            "Enable STARTTLS and publish MTA-STS or DANE so sending servers "
            "require it.",
        )
    label = _STARTTLS_CLIENT_LABELS.get(protocol, protocol.replace("-STARTTLS", ""))
    return (
        "User credentials and message content on port %d (%s) travel in "
        "cleartext because this server does not offer STARTTLS." % (port, label),
        "Enable STARTTLS and require it, or move clients to the implicit-TLS "
        "port (465, 993 or 995).",
    )


def _http_sibling_verdict(e: Any) -> Optional[str]:
    """What one row says about an HTTP finding at its (host, port).

    None for a non-TLS row; otherwise "mtls" (MTLS_REQUIRED blocker or
    either ``mtls_required_variant`` shape),
    "blocked" (TLS_HANDSHAKE_FAILED / TIMEOUT blocker, unless the handshake
    completed: Phase 256 A-05, a post-handshake failure observed the endpoint
    and old stored rows still carry the blocker) or "tls".
    """
    if not runs_tls_certificate_checks(e):
        return None
    blocker = getattr(e, "tls_blocker_reason", None)
    # 256 review WR-03: mtls_required_variant also reads an mTLS rejection
    # recorded as a scan error with no blocker (the D-18 shape); the raw
    # blocker keeps every stored row that was mTLS before.
    if blocker == "MTLS_REQUIRED" or mtls_required_variant(e) is not None:
        return "mtls"
    # 256 review iteration 2 IN-01: also blocked when the row's own finding
    # is "TLS handshake blocked assessment" (is_handshake_blocked_row, the
    # predicate scan_error_findings uses), so a TIMEOUT / TLS_HANDSHAKE_FAILED
    # scan error with no stored blocker reads the same on both rows.
    if (blocker in _BLOCKED_TLS_CATEGORIES or is_handshake_blocked_row(e)) and (
            not is_post_handshake_failure(e)):
        return "blocked"
    return "tls"


def rewrite_http_findings(
    findings: List[Dict[str, Any]],
    endpoints,
    tls_ports,
    *,
    http_titles: Tuple[str, ...] = ("Plaintext HTTP service detected",),
    rec_key: str = "recommendation",
) -> List[Dict[str, Any]]:
    """The ONE HTTP-finding rewrite behind both surfaces (Phase 256 D-06/D-13).

    An HTTP finding on a TLS-designated port is rewritten using ALL the TLS
    rows at the same (host, port), whatever their order (256 review CR-01:
    the dashboard reads rows in SQLite rowid order and the report in merge
    order, so "last row wins" gave a false HIGH when the TLS row came first):
      - any TLS sibling with MTLS_REQUIRED -> INFO "mTLS required"
      - else any TLS sibling with TLS_HANDSHAKE_FAILED / TIMEOUT -> MEDIUM
        "TLS handshake blocked assessment"
      - otherwise -> HIGH "HTTP on TLS-designated port"

    ``_postprocess_findings`` (the report) and ``derive_dashboard_finding_items``
    (the dashboard, with ``http_titles=("Unencrypted HTTP service",)``,
    ``rec_key="remediation"`` and WELL_KNOWN_TLS_PORTS) both call it. Findings
    are rewritten in place (dicts); the list is returned.

    When a rewritten finding becomes "mTLS required" and the list already
    holds one at the same (host, port) (normally the TLS row's own INFO), the
    rewritten one is dropped, on both surfaces: one condition, one finding,
    and the kept INFO is the one whose text describes the handshake (256
    review WR-01). ``_dedupe_findings`` could not do this for the report: its
    key includes the recommendation, and the handshake-variant INFO from
    ``scan_error_findings`` carries a different one.
    """
    # 256 review CR-01: one verdict per (host, port) over every TLS sibling,
    # strongest first (mTLS, then blocked), so row order cannot change it.
    verdict: Dict[Tuple[str, int], str] = {}
    for e in endpoints:
        v = _http_sibling_verdict(e)
        if v is None:
            continue
        key = (getattr(e, "host", ""), int(getattr(e, "port", 0) or 0))
        if _SIBLING_RANK[v] < _SIBLING_RANK[verdict.get(key, "tls")]:
            verdict[key] = v

    # Phase 72 D-24 / WR-23: defensive snapshot iteration. Body currently mutates
    # fields of existing finding dicts in-place; the snapshot protects against
    # future maintainers adding append/remove without re-checking iteration safety.
    dropped: List[Dict[str, Any]] = []

    def _already_listed(f: Dict[str, Any], title: str, host: str, port: int) -> bool:
        return any(
            g is not f
            and not any(g is d for d in dropped)
            and g.get("title") == title
            and g.get("host", "") == host
            and int(g.get("port") or 0) == port
            for g in findings
        )

    for f in tuple(findings):
        host = f.get("host", "")
        port = int(f.get("port") or 0)
        title = (f.get("title") or "").strip()
        sibling = verdict.get((host, port))

        # Upgrade HTTP findings on TLS-designated ports
        if title in http_titles and port in tls_ports:
            # If classifier says TLS but blocked, don't label it as plaintext.
            # 256 review WR-05: a retitled finding also takes the description
            # (and, on the dashboard, the protocol) of what its title says.
            if sibling == "mtls":
                f["severity"] = "INFO"
                f["title"] = "mTLS required"
                f["description"] = _MTLS_REWRITE_DESCRIPTION
                f[rec_key] = _MTLS_POSTPROCESS_RECOMMENDATION
                if "protocol" in f:
                    f["protocol"] = "TLS"
                if _already_listed(f, "mTLS required", host, port):
                    dropped.append(f)
            elif sibling == "blocked":
                f["severity"] = "MEDIUM"
                f["title"] = "TLS handshake blocked assessment"
                f["description"] = _HANDSHAKE_BLOCKED_DESCRIPTION
                f[rec_key] = _HANDSHAKE_BLOCKED_RECOMMENDATION
                if "protocol" in f:
                    f["protocol"] = "TLS"
                # Same title, text and recommendation as the TLS row's own
                # scan-error finding, so both surfaces' dedupe keeps one.
            else:
                f["severity"] = "HIGH"
                f["title"] = "HTTP on TLS-designated port"
                f[rec_key] = (
                    "A plaintext HTTP service responded on a port expected to be TLS/HTTPS. "
                    "Correct service configuration (enable TLS) or update port policy/registry."
                )

    if dropped:
        return [f for f in findings if not any(f is d for d in dropped)]
    return findings


def _postprocess_findings(cfg, endpoints, findings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Post-processing for findings:
      - If protocol classifier labels HTTP on ports we *expect* to be TLS, treat as MISCONFIG.
      - If TLS is blocked due to MTLS_REQUIRED, avoid calling it plaintext.

    The HTTP rewrite itself is ``rewrite_http_findings`` (Phase 256 D-06), shared
    with the dashboard deriver. It runs BEFORE ``_dedupe_findings``.
    """
    # Phase 186 / TRIAGE-176-02 / D-07: cfg.scan.ports_tls is the set of ports
    # the scanner PROBES (nmap_provider.py:37 builds the scan set as
    # ports_tls ∪ _FIXED_NMAP_PORTS; interactive.py:272 populates it from
    # CONSULTING_TLS_PORTS), so reading it here meant "we scanned this port"
    # and fired on every plaintext finding the scanner could produce. The
    # real TLS-designation signal is the well-known-port default unioned
    # with the operator's explicit override (D-08).
    tls_ports = set(WELL_KNOWN_TLS_PORTS) | set(
        getattr(cfg.scan, "tls_designated_ports", []) or []
    )

    findings = rewrite_http_findings(findings, endpoints, tls_ports)

    return _dedupe_findings(findings)


def legacy_tls_versions_finding(host: str, port: int) -> Dict[str, Any]:
    """LOW "Legacy TLS versions allowed (TLS 1.0/1.1)" for ``host:port``.

    Phase 271 D-07: extracted verbatim from the TLS branch of
    ``evaluate_endpoints``. The TLS scanner and the REST fuzz path
    (``rest_fuzz_findings``) both call it, so the same fact at one host:port
    dedupes to a single finding. Any edit to this text changes both surfaces.
    """
    return _build_finding(
        severity="LOW",
        host=host,
        port=port,
        title="Legacy TLS versions allowed (TLS 1.0/1.1)",
        description=(
            "This service accepts TLS 1.0 or TLS 1.1, protocols deprecated "
            "by the IETF (RFC 8996) and prohibited by PCI-DSS, FedRAMP, and "
            "most enterprise security baselines. Attackers can downgrade "
            "connections and exploit known cipher weaknesses."
        ),
        recommendation="Disable TLS 1.0/1.1 and standardize on TLS 1.2+ (prefer TLS 1.3).",
    )


def weak_tls_cipher_finding(host: str, port: int) -> Dict[str, Any]:
    """HIGH "Weak TLS cipher suites accepted" for ``host:port``.

    Phase 271 D-07: extracted verbatim from the TLS branch of
    ``evaluate_endpoints`` (Phase 236 D-02). Shared with the REST fuzz path so
    the same fact at one host:port dedupes to a single finding. Any edit to
    this text changes both surfaces.

    Phase 275: the description must not name MD5. ``_classify_finding`` reads it,
    and the MD5 class is about signing, so the finding used to tell readers to
    replace MD5 signatures instead of removing the suites.
    """
    return _build_finding(
        severity="HIGH",
        host=host,
        port=port,
        title="Weak TLS cipher suites accepted",
        description=(
            "The endpoint accepts weak cipher suites (RC4, 3DES, NULL, "
            "EXPORT, or suites with a broken message-authentication hash) or "
            "the SSLv2/SSLv3 protocols, "
            "which are cryptographically broken and allow traffic to be "
            "decrypted or downgraded."
        ),
        recommendation=(
            "Remove RC4/3DES/NULL/EXPORT/MD5 suites and SSLv2/SSLv3, and keep "
            "only AEAD suites with forward secrecy (AES-GCM, ChaCha20-Poly1305)."
        ),
        use_catalog_recommendation=False,
    )


def rest_fuzz_findings(e: Any) -> List[Dict[str, Any]]:
    """Findings for one REST_FUZZ row (Phase 271 D-01/D-05/D-06).

    The one builder both derivers call: ``evaluate_endpoints`` (report) and
    ``findings_for_endpoint`` (dashboard). The row kind is ``service_detail``.

    * D-01: severity is read from ``REST_FUZZ_SEVERITY``, never from the stored
      row, so a stored row with a stale severity still scores correctly.
    * D-05 / A-11: ``cipher_weak``, ``tls_downgrade_accepted``, ``hsts_missing``
      and ``alg_confusion`` raise a finding only when the row carries the
      ``rest_fuzz_observed:`` marker with that kind's payload (271 review
      IN-01); a stored row written before the probe fix raises no finding.
      ``http_creds`` is read from the spec and needs none.
    * D-07: the two TLS kinds reuse the TLS scanner's titles through
      ``weak_tls_cipher_finding`` / ``legacy_tls_versions_finding``.
    * INFO kinds (probe_skipped, "schemathesis not installed") and unknown
      values raise nothing.

    A-08: closure does not auto-close REST_FUZZ findings (Phase 272).
    """
    kind = (getattr(e, "service_detail", "") or "").strip()
    if kind not in REST_FUZZ_SEVERITY:
        return []
    if kind in REST_FUZZ_OBSERVED_KINDS and not has_observation_for(
        kind, getattr(e, "tls_enum_notes", None)
    ):
        return []
    host = getattr(e, "host", "")
    port = int(getattr(e, "port", 0) or 0)
    if kind == "cipher_weak":
        return [weak_tls_cipher_finding(host, port)]
    if kind == "tls_downgrade_accepted":
        return [legacy_tls_versions_finding(host, port)]
    if kind == "alg_confusion":
        return [_build_finding(
            severity=REST_FUZZ_SEVERITY["alg_confusion"],
            host=host,
            port=port,
            title="JWT algorithm confusion: server accepted a forged HS256 token",
            description=(
                "The API accepted a token that QUIRK re-signed with HS256 using "
                "the server's published verification key as the shared secret. "
                "Anyone who can read that public key can mint tokens the API "
                "accepts, which is an authentication bypass."
            ),
            recommendation=(
                "Pin the accepted algorithm per key on the server and never take "
                "it from the token header. Reject HS256 wherever an asymmetric "
                "key verifies the token."
            ),
            use_catalog_recommendation=False,
            quantum_vulnerable=False,
        )]
    if kind == "hsts_missing":
        return [_build_finding(
            severity=REST_FUZZ_SEVERITY["hsts_missing"],
            host=host,
            port=port,
            title="HSTS header missing on HTTPS API",
            description=(
                "The API answered over HTTPS without a Strict-Transport-Security "
                "header, so a client sent to the http:// address can be "
                "downgraded before TLS starts."
            ),
            recommendation=(
                "Send Strict-Transport-Security with a max-age of at least "
                "31536000 on every HTTPS response."
            ),
            use_catalog_recommendation=False,
            quantum_vulnerable=False,
        )]
    # http_creds
    return [_build_finding(
        severity=REST_FUZZ_SEVERITY["http_creds"],
        host=host,
        port=port,
        title="Spec sends authenticated requests to a plaintext HTTP server (declared in the spec, not tested)",
        description=(
            "The OpenAPI spec declares an http:// server and also declares "
            "authentication, so a client that follows the spec sends its "
            "credentials in plaintext. This is read from the spec; it was not "
            "tested against the server."
        ),
        recommendation=(
            "Change the spec's servers to https:// and serve the API only "
            "over TLS."
        ),
        use_catalog_recommendation=False,
        quantum_vulnerable=False,
    )]


# ---------------------------------------------------------------------------
# Phase 278 SPEC-04: findings of the OpenAPI document itself (D-04, D-05, D-44, D-49, D-50)
# ---------------------------------------------------------------------------

TITLE_OPENAPI_PLAINTEXT = "API spec declares a plaintext HTTP server"
TITLE_OPENAPI_UNAUTH = "API operations without authentication"
_OPENAPI_NOT_TESTED = "This was read from the spec; it was not tested against the server."
_OPENAPI_SOURCE = "openapi"


def _host_text(host: str) -> str:
    return f"[{host}]" if ":" in host else host


def _lowest_id_source(sources: List[Any]) -> Any:
    return sorted(sources, key=_row_id_order)[0]


def _scan_count_sentence(count: int, what: str) -> str:
    return f" {count} scans declare {what}." if count > 1 else ""


def _openapi_auth_identities(endpoints: List[Any]) -> set:
    """Scan identities (``scan_identity``, None for no key) whose spec declares authentication.

    A ``security_scheme:`` row of the OPENAPI scanner, or a REST fuzz ``http_creds`` row, says
    so (D-25).
    """
    found: set = set()
    for e in endpoints:
        if getattr(e, "scan_error", None) or getattr(e, "scan_error_category", None):
            continue
        proto = str(getattr(e, "protocol", "") or "").upper()
        detail = getattr(e, "service_detail", "") or ""
        if not isinstance(detail, str):
            continue
        if (proto == "OPENAPI" and detail.startswith(SERVICE_SECURITY_SCHEME_PREFIX)) or (
            proto == "REST_FUZZ" and detail.strip() == "http_creds"
        ):
            found.add(scan_identity(e))
    return found


def suppressed_http_creds_rows(endpoints) -> set:
    """``id(row)`` of the REST fuzz ``http_creds`` rows that must raise no finding (D-25, D-44).

    The OPENAPI finding says the same thing and wins. A row is suppressed only when it has a
    scan identity (``scan_run_id``, else ``push_payload_id``) and an OPENAPI ``plaintext_server``
    row of the same identity is in the list; loopback rows count. Without an identity on
    either side nothing is suppressed. Both derivers call this once per list.
    """
    eps = list(endpoints)
    wanted = {
        (f.scan_kind, f.scan_key) for f in read_openapi_rows(eps).plaintext if f.scan_key is not None
    }
    if not wanted:
        return set()
    out: set = set()
    for e in eps:
        if str(getattr(e, "protocol", "") or "").upper() != "REST_FUZZ":
            continue
        if (getattr(e, "service_detail", "") or "").strip() != "http_creds":
            continue
        identity = scan_identity(e)
        if identity is not None and identity in wanted:
            out.add(id(e))
    return out


def _openapi_plaintext_pairs(facts, auth: set) -> List[Tuple[Dict[str, Any], Any]]:
    groups: Dict[Tuple[str, int], list] = {}
    for fact in facts.plaintext:
        if fact.loopback:  # D-07: a development entry, no finding
            continue
        groups.setdefault((fact.host, fact.port), []).append(fact)
    pairs: List[Tuple[Dict[str, Any], Any]] = []
    for (host, port) in sorted(groups):
        members = groups[(host, port)]
        scans = {(f.scan_kind, f.scan_key) for f in members}
        credentials = any(
            ((f.scan_kind, f.scan_key) if f.scan_key is not None else None) in auth for f in members
        )
        unresolved = any(f.host_unresolved for f in members)
        bad_port = any(f.port_invalid for f in members)
        if unresolved:
            text = (
                "The API specification lists one or more plain-HTTP servers that do not name a "
                "usable host, so QUIRK cannot say which server they point to. A client that "
                f"follows such an entry sends its requests and the answers without encryption "
                f"(port {port})."
            )
            text += _scan_count_sentence(len(scans), "such a server")
        else:
            text = (
                f"The API specification lists a plain-HTTP server at {_host_text(host)}:{port}, "
                "so a client that follows it sends its requests and the answers without "
                "encryption, where anyone on the network path can read or change them."
            )
            text += _scan_count_sentence(len(scans), "this server")
        if bad_port:
            text += f" The spec gives a port QUIRK cannot use, so the default port {port} is assumed."
        left_out = max(f.omitted_servers for f in members)
        if left_out:
            text += (
                f" The spec lists {left_out} more plain-HTTP servers that are not listed here: "
                "QUIRK reports at most 200 servers per spec."
            )
        if credentials:
            text += (
                " The spec also declares authentication, so credentials sent to this server "
                "would travel unencrypted."
            )
        text += " " + _OPENAPI_NOT_TESTED
        finding = _build_finding(
            severity="HIGH",
            host=host,
            port=port,
            title=TITLE_OPENAPI_PLAINTEXT,
            description=text,
            recommendation=(
                "Serve the API over HTTPS only: change the server entry in the spec to the "
                "HTTPS scheme, and redirect or close the plaintext HTTP port."
            ),
            use_catalog_recommendation=False,
            quantum_vulnerable=False,
        )
        pairs.append((dict(finding, protocol="OPENAPI", source=_OPENAPI_SOURCE, quantum_risk="",
                          quantum_risk_class=None),
                      _lowest_id_source([f.source for f in members])))
    return pairs


def _openapi_operation_pairs(facts) -> List[Tuple[Dict[str, Any], Any]]:
    groups: Dict[Tuple[str, int], list] = {}
    for fact in facts.operations:
        groups.setdefault((fact.host, fact.port), []).append(fact)
    pairs: List[Tuple[Dict[str, Any], Any]] = []
    for (host, port) in sorted(groups):
        members = groups[(host, port)]
        scans = {(f.scan_kind, f.scan_key) for f in members}

        def _rank(f):
            sid = _row_id_order(f.source)
            return (-(f.total if f.total is not None else -1), sid, f.scan_kind or "", f.scan_key or "")

        best = sorted(members, key=_rank)[0]
        where = (
            "The spec names no usable server for this API."
            if any(f.host_unresolved for f in members)
            else f"The API is at {_host_text(host)}:{port}."
        )
        if best.total is None:
            count = "Some operations (the count was not recorded)"
        else:
            count = f"{best.total} operation{'s' if best.total != 1 else ''}"
        text = f"The API specification declares no security requirement for {count}. {where}"
        if best.operations:
            text += " Operations: " + "; ".join(best.operations) + "."
        if best.omitted:
            text += f" {best.omitted} more are not listed."
        text += _scan_count_sentence(
            len(scans), "this API; the largest count and its operations are shown"
        )
        text += " " + _OPENAPI_NOT_TESTED
        finding = _build_finding(
            severity="MEDIUM",
            host=host,
            port=port,
            title=TITLE_OPENAPI_UNAUTH,
            description=text,
            recommendation=(
                "Confirm that each listed operation is meant to be public. For the others, "
                "declare a security requirement in the spec and enforce it on the server."
            ),
            use_catalog_recommendation=False,
            quantum_vulnerable=False,
        )
        pairs.append((dict(finding, protocol="OPENAPI", source=_OPENAPI_SOURCE, quantum_risk="",
                          quantum_risk_class=None),
                      _lowest_id_source([f.source for f in members])))
    return pairs


def _openapi_pairs(endpoints) -> List[Tuple[Dict[str, Any], Any]]:
    """The two OpenAPI findings of a list of rows, each with its source row (D-05).

    The one builder both derivers reach through the list-level compositions. One HIGH per
    (host, port) and one MEDIUM per (host, port) of the whole list, so a merged view of
    several scans reads like one scan (D-44, D-50).
    """
    eps = list(endpoints)
    if not any(str(getattr(e, "protocol", "") or "").upper() == "OPENAPI" for e in eps):
        return []
    facts = read_openapi_rows(eps)
    return _openapi_plaintext_pairs(facts, _openapi_auth_identities(eps)) + _openapi_operation_pairs(facts)



def legacy_suite_findings(e: Any) -> List[Dict[str, Any]]:
    """LOW "Legacy TLS cipher suites accepted" for one TLS row (Phase 256 D-12).

    Shared by ``evaluate_endpoints`` and the dashboard's ``findings_for_endpoint``
    so the title, severity and text cannot drift between the two surfaces.
    """
    if not getattr(e, "tls_legacy_suites_present", False):
        return []
    return [_build_finding(
        severity="LOW",
        host=getattr(e, "host", ""),
        port=int(getattr(e, "port", 0) or 0),
        title="Legacy TLS cipher suites accepted",
        description=(
            "The endpoint negotiates legacy non-AEAD cipher suites (CBC-mode "
            "with HMAC-SHA1) that lack forward secrecy or use weak MACs. "
            "These suites are vulnerable to padding-oracle and downgrade "
            "attacks and do not meet modern enterprise baselines."
        ),
        recommendation=(
            "Disable legacy cipher suites (e.g. AES128-SHA, AES256-SHA) and require "
            "AEAD suites with forward secrecy (AES-GCM, ChaCha20-Poly1305)."
        ),
    )]


def cert_key_quantum_findings(e: Any) -> List[Dict[str, Any]]:
    """MEDIUM quantum-vulnerable certificate-key finding for one TLS row
    (Phase 256 D-14), decided by ``is_quantum_vulnerable_cert_key``.

    The RSA and ECDSA titles are their own literal calls so their
    ``COMPLIANCE_MAP`` rows attach; every other level-0 family (Ed25519,
    Ed448, DSA, EC) uses one f-string title. The f-string fires only for names
    the classifier resolves to a level-0 row, a fixed vocabulary (T-256-18).
    """
    raw_alg = (getattr(e, "cert_pubkey_alg", "") or "").strip()
    size = getattr(e, "cert_pubkey_size", None)
    if not is_quantum_vulnerable_cert_key(raw_alg, size):
        return []
    host = getattr(e, "host", "")
    port = int(getattr(e, "port", 0) or 0)
    family = raw_alg.upper()
    if is_rsa_key_alg(family):
        # Phase 277 D-13/D-15: an RSA-PSS key keeps the RSA title word for word,
        # so its COMPLIANCE_MAP rows, closure and ticket identity are the RSA
        # finding's. Only the description says which RSA key it is.
        lead = (
            "This certificate uses an RSA-PSS key (an RSA key restricted to "
            "RSASSA-PSS signatures). RSA is an algorithm vulnerable to attack "
            "by a sufficiently large quantum computer via Shor's algorithm. "
            if family == "RSA-PSS" else
            "This certificate uses RSA, an algorithm vulnerable to attack "
            "by a sufficiently large quantum computer via Shor's algorithm. "
        )
        return [_build_finding(
            severity="MEDIUM",
            host=host,
            port=port,
            title="TLS certificate uses quantum-vulnerable RSA key",
            description=(
                lead
                + "Captured ciphertext today can be decrypted retroactively "
                "once such a computer exists ('harvest now, decrypt later')."
            ),
            recommendation=(
                "Plan migration to ML-KEM (FIPS 203) for key exchange and "
                "ML-DSA (FIPS 204) or SLH-DSA (FIPS 205) for signatures."
            ),
            quantum_vulnerable=True,
        )]
    if family == "ECDSA":
        return [_build_finding(
            severity="MEDIUM",
            host=host,
            port=port,
            title="TLS certificate uses quantum-vulnerable ECDSA key",
            description=(
                "This certificate uses ECDSA, an algorithm vulnerable to attack "
                "by a sufficiently large quantum computer. Signatures are "
                "forgeable and key-exchange material is recoverable in a "
                "post-quantum threat model."
            ),
            recommendation=(
                "Plan migration to ML-DSA (FIPS 204) or SLH-DSA (FIPS 205) "
                "for signatures and ML-KEM (FIPS 203) for key exchange."
            ),
            quantum_vulnerable=True,
        )]
    finding = _build_finding(
        severity="MEDIUM",
        host=host,
        port=port,
        title=f"TLS certificate uses quantum-vulnerable {raw_alg} key",
        description=(
            f"This certificate uses {raw_alg}, an algorithm vulnerable to attack "
            "by a sufficiently large quantum computer. Signatures are forgeable "
            "in a post-quantum threat model."
        ),
        recommendation=(
            "Plan migration to ML-DSA (FIPS 204) or SLH-DSA (FIPS 205) "
            "for signatures."
        ),
        quantum_vulnerable=True,
    )
    # Phase 279 D-34: is_quantum_vulnerable_cert_key has decided this key is quantum-vulnerable and
    # the title says so, but the Ed25519, Ed448 and bare EC names are not in the keyword map, so the
    # builder gave the fallback sentence and no class. The class is set here, where the finding is
    # built, and nowhere else: the sentence, recommendation and score do not change.
    finding["quantum_risk_class"] = "Vulnerable"
    return [finding]


def scan_error_is_terminal(e) -> bool:
    """True when a row's scan error ends its assessment (Phase 256 D-15).

    Both surfaces route such a row to ``scan_error_findings`` and skip the
    protocol and certificate checks. Phase 256 D-17: a post-handshake TLS
    failure is not terminal; it keeps its observed-field findings.
    """
    return bool(getattr(e, "scan_error", None)) and not is_post_handshake_failure(e)


ADCS_NOT_COMPLETED_TITLE = "AD CS checks not completed"
DNSSEC_NOT_COMPLETED_TITLE = "DNSSEC checks not completed"

# Phase 276 D-04/D-21/D-31: what each lost AD CS area covers. Keyed by the
# ``not_assessed`` value of ``adcs_scan_json`` (the row contract of the AD CS
# scanner), never by parsing error prose.
_ADCS_LOST_AREAS = {
    "all": (
        "all AD CS checks on this target (the CA certificate checks and the "
        "certificate template checks)",
        "all AD CS checks", "all-checks"),
    "ca-enumeration": (
        "the search for certificate authorities, so the CA certificate checks "
        "(weak signature hash, undersized RSA key) were not run",
        "the CA search", "ca-enumeration"),
    "template-enumeration": (
        "the search for certificate templates, so the template checks "
        "(ESC1, ESC2, ESC3 and the ESC6 signal) were not run",
        "the template search", "template-enumeration"),
    "ca-attributes": (
        "the CA attribute checks, because the directory schema lacks "
        "attributes they read",
        "the CA attribute checks", "ca-attributes"),
    "template-attributes": (
        "the template attribute checks, because the directory schema lacks "
        "attributes they read",
        "the template attribute checks", "template-attributes"),
}


# Phase 280.1: the scanner kept the bind password off the wire.
_ADCS_TRANSPORT_CAUSES = {
    "insecure-transport": (
        "a username and password are configured, but the target does not use "
        "TLS, so the password was not sent and the target was not contacted.",
        "Write the target as ldaps://host (port 636) and re-scan. If the "
        "directory cannot offer TLS and sending the password in clear text is "
        "acceptable on this network, set security.allow_insecure_adcs_password to true."),
    "certificate-not-verified": (
        "the directory's TLS certificate could not be verified, so the "
        "password was not sent.",
        "If a private CA signed the certificate, set adcs_ca_file to that CA's "
        "PEM file. Use a host name or address the certificate lists, check that "
        "it has not expired, and re-scan."),
    "ca-file-unusable": (
        "adcs_ca_file could not be read as PEM certificates, so the password "
        "was not sent and the target was not contacted.",
        "Point adcs_ca_file at a readable PEM file holding the CA certificate "
        "(convert a DER .cer file to PEM first) and re-scan."),
}


# What a search that ended in a non-success LDAP result code covers.
_ADCS_SEARCH_PARTS = {
    "ca-enumeration": (
        "certificate authorities",
        "CA certificate checks (weak signature hash, undersized RSA key)"),
    "template-enumeration": (
        "certificate templates",
        "template checks (ESC1, ESC2, ESC3 and the ESC6 signal)"),
}


def _json_dict(raw: Any) -> Dict[str, Any]:
    """``raw`` parsed as a JSON object, or ``{}`` for anything else."""
    if not raw or not isinstance(raw, str):
        return {}
    try:
        val = json.loads(raw)
    except (ValueError, TypeError):
        return {}
    return val if isinstance(val, dict) else {}


def _clean_list(val: Any) -> List[str]:
    if not isinstance(val, (list, tuple)):
        return []
    return [sanitize_scanner_text(str(v)) for v in val if str(v).strip()]


def _join_names(names: List[str]) -> str:
    return ", ".join(names)


def _adcs_not_completed_finding(e: Any, host: str, port: int) -> Dict[str, Any]:
    """The INFO finding for an AD CS row whose checks gave no result.

    Phase 276 ADCS-12 (D-04, D-21, D-24, D-31). Reads the structured
    ``adcs_scan_json`` keys; a row stored before they existed (no JSON) is
    worded from the base DN in ``service_detail``.
    """
    data = _json_dict(getattr(e, "adcs_scan_json", None))
    sd = getattr(e, "service_detail", "") or ""
    area = data.get("not_assessed") if isinstance(
        data.get("not_assessed"), str) else None
    if area is None:
        # D-21: old rows carry no structure; infer the lost check from the
        # base DN. The cause (D-31) is never inferred, only read.
        base = (_sd_token(sd, "base=") or "").strip().lower()
        if base.startswith("cn=enrollment services"):
            area = "ca-enumeration"
        elif base.startswith("cn=certificate templates"):
            area = "template-enumeration"
        else:
            area = "all"
    cause = data.get("cause") if isinstance(data.get("cause"), str) else None
    instance = None

    if cause == "container-not-found" and area in (
            "all", "ca-enumeration", "template-enumeration"):
        bases = _clean_list(data.get("bases"))
        named = " and ".join(bases) if bases else "the AD CS container"
        verb = "do" if len(bases) > 1 else "does"
        lost_long, lost_short, label = _ADCS_LOST_AREAS[area]
        if area == "all":
            # "could not run all checks" would read as "ran some of them".
            lost_long = ("any AD CS check on this target (neither the CA "
                         "certificate checks nor the certificate template "
                         "checks)")
        description = (
            f"The directory reported that {named} {verb} not exist. QUIRK "
            f"therefore could not run {lost_long}. AD CS may not be installed here, "
            "the scan account may not be allowed to see the container (Active "
            "Directory reports a hidden object as missing), or the search base "
            "may be wrong. QUIRK cannot tell which. This "
            "is neither a scan failure nor a clean result: the directory "
            "answered, but the checks asked for produced no result, and no AD "
            "CS finding exists for the part that was not searched."
        )
        recommendation = (
            f"If AD CS is not used here, no certificate authority or template "
            f"action is needed for {lost_short} and the AD CS target can be "
            "removed from the scan. If AD CS is used here, check that the "
            "target is a domain controller of the forest where it is installed "
            "and that the scan account can read CN=Public Key Services in that "
            "forest's configuration, then re-scan. adcs_search_base matters "
            "only when the directory does not publish its own configuration "
            "naming context."
        )
        instance = label
    elif area == "ca-certificate":
        ca = sanitize_scanner_text(
            str(data.get("ca_cn") or _sd_token(sd, "cn=") or "")) or "unnamed CA"
        why = {
            "absent": "the CA publishes no certificate in the directory",
            "partly-unreadable": ("some of the certificates published for the "
                                  "CA could not be read"),
        }.get(cause, "the CA certificate could not be read")
        if cause == "partly-unreadable":
            assessed = (
                "The certificates that could be read were assessed; the "
                "signature hash and RSA key size of the others were not.")
        else:
            assessed = "Its signature hash and RSA key size were not assessed."
        description = (
            f"The certificate checks for the CA {ca} did not complete: {why}. "
            f"{assessed} Other checks on this target still ran. The absence "
            "of an AD CS finding for this CA is not a clean result."
        )
        recommendation = (
            f"Check that the CA {ca} publishes a readable certificate in its "
            "enrollment services entry, grant the scan account read access, "
            "and re-scan."
        )
        instance = ca
    elif area in _ADCS_LOST_AREAS:
        lost_long, lost_short, label = _ADCS_LOST_AREAS[area]
        missing = _clean_list(data.get("missing_attributes"))
        lost = _clean_list(data.get("lost_checks"))
        partial = _clean_list(data.get("partial_checks"))
        description = (
            f"AD CS checks were not completed: QUIRK could not complete "
            f"{lost_long}."
        )
        if missing:
            description += f" Missing attributes: {_join_names(missing)}."
        if lost:
            description += f" Checks lost: {_join_names(lost)}."
        if partial:
            description += f" Checks only partly run: {_join_names(partial)}."
        description += (
            " Other checks on this target still ran. The absence of an AD CS "
            "finding for the lost part is not a clean result."
        )
        code = data.get("result_code")
        if not (isinstance(code, int) and not isinstance(code, bool)):
            code = None
        read = data.get("entries_read")
        if not (isinstance(read, int) and not isinstance(read, bool)):
            read = None     # a row stored before the count existed
        if area in _ADCS_SEARCH_PARTS and (code is not None or read):
            # 276 D-40 (review WR-03): a search that stopped after returning
            # entries assessed them, whether it stopped by result code or by
            # exception, so its checks "may be incomplete", never "were not run".
            what, checks = _ADCS_SEARCH_PARTS[area]
            stopped = (f"ended with LDAP result {code}" if code is not None
                       else "failed with an error")
            if read == 0:
                # 276 D-44: the count proves that nothing was assessed.
                outcome = (f"{stopped} before any entry was assessed, so the "
                           f"{checks} were not run.")
            else:
                outcome = (f"{stopped} before it finished, so the {checks} "
                           "may be incomplete. Entries the directory returned "
                           "before it stopped were assessed.")
            description = (
                f"AD CS checks were not completed: the search for {what} "
                f"{outcome} Other checks on this target "
                "still ran. The absence of an AD CS finding for the lost "
                "part is not a clean result."
            )
        if area == "all":
            description = (
                "AD CS checks were not completed: all AD CS checks on this "
                "target gave no result (the bind failed or no configuration "
                "naming context was found), so neither the CA certificate "
                "checks nor the certificate template checks ran. The absence "
                "of AD CS findings is not a clean result."
            )
        transport = _ADCS_TRANSPORT_CAUSES.get(cause) if area == "all" else None
        if transport:
            description = (
                f"AD CS checks were not completed: {transport[0]} No AD CS "
                "check ran on this target. The absence of AD CS findings is "
                "not a clean result."
            )
            recommendation = transport[1]
        elif area in ("ca-attributes", "template-attributes"):
            recommendation = (
                "Scan a directory server that publishes the full AD CS schema "
                "(or add the missing attributes to the schema it publishes) so "
                f"that {lost_short} can run on the certificate authorities "
                "and certificate templates, then re-scan."
            )
        else:
            recommendation = (
                f"Restore {lost_short} on this AD CS target (check the "
                "directory bind, the account's read access to the certificate "
                "authority and template containers, and the schema) and "
                "re-scan."
            )
        instance = label
    else:
        description = (
            "AD CS checks were not completed: the AD CS checks on this target "
            "gave no result. The absence of an AD CS finding is not a clean "
            "result."
        )
        recommendation = (
            "Check the directory bind and the account's read access to the "
            "certificate authority and template containers, and re-scan."
        )
        instance = "all-checks"
    f = _build_finding(
        severity="INFO", host=host, port=port, title=ADCS_NOT_COMPLETED_TITLE,
        description=description, recommendation=recommendation,
        quantum_vulnerable=False, use_catalog_recommendation=False)
    f["quantum_risk"] = ""
    f["quantum_risk_class"] = None
    f["source"] = "adcs"
    if instance:
        f["instance"] = instance
    return f


def _dnskey_gap_causes(data: Dict[str, Any]) -> Tuple[bool, bool, bool]:
    """Why the DNSKEY check is incomplete (276 D-45): a nameserver was asked and
    gave no usable answer, a nameserver name could not be looked up, a DNSKEY
    record could not be read. What was never asked for want of time is none of
    these. With no lists to read, a nameserver is assumed."""
    def names(key):
        value = data.get(key)
        return {str(v) for v in value} if isinstance(value, list) else set()
    late = names("ns_not_asked")
    silent = bool(names("ns_unanswered") - late)
    unresolved = bool(names("ns_unresolved") - late)
    bad_keys = bool(names("ns_bad_keys"))
    if not (silent or unresolved or bad_keys or late):
        silent = True
    return silent, unresolved, bad_keys


def _dnssec_not_completed_finding(e: Any, host: str, port: int) -> Dict[str, Any]:
    """The INFO finding for a DNSSEC row whose checks gave no result
    (Phase 276 DNSSEC-10, D-10, D-37). Reads ``dnssec_scan_json["not_checked"]``.

    DS and NSEC are checks that gave no result. DNSKEY is different: it ran, but
    some nameservers were not heard, so keys served only by them were not seen.
    The detail names them (cleaned and cut here; it came from DNS).
    """
    data = _json_dict(getattr(e, "dnssec_scan_json", None))
    raw = data.get("not_checked")
    checks: List[str] = []
    dnskey_detail = ""
    out_of_time = False
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict) and re.search(
                    r"no time left|ran out of time", str(item.get("reason") or "")):
                out_of_time = True
            name = str(item.get("check") if isinstance(item, dict) else item
                       or "").strip().upper()
            if name in ("DS", "NSEC", "DNSKEY") and name not in checks:
                checks.append(name)
            if name == "DNSKEY" and isinstance(item, dict):
                dnskey_detail = sanitize_scanner_text(
                    str(item.get("reason") or ""))[:240]
    meaning = {"DS": "the DS chain of trust and digest check",
               "NSEC": "the NSEC zone-walking exposure check"}
    lost_checks = [c for c in checks if c in meaning]
    if checks:
        sentences = []
        if lost_checks:
            lost = " and ".join(meaning[c] for c in lost_checks)
            sentences.append(
                f"{lost} gave no result for this zone. The absence of a "
                "DNSSEC finding for the lost part is not a clean result.")
        silent, unresolved, bad_keys = _dnskey_gap_causes(data)
        if "DNSKEY" in checks and bad_keys and not (
                data.get("ns_unanswered") or data.get("ns_unresolved")):
            sentences.append(
                "Not every DNSKEY record of this zone could be read "
                f"({dnskey_detail}), so a weak key among the unreadable ones "
                "was not examined. The absence of a DNSSEC finding for them is not a "
                "clean result.")
        elif "DNSKEY" in checks:
            detail = f" ({dnskey_detail})" if dnskey_detail else ""
            sentences.append(
                "Some of this zone's nameservers were not heard in the "
                f"DNSKEY check{detail}, so a weak key, a broken DS chain or "
                "DNSSEC signing served only by them was not examined. The "
                "absence of a DNSSEC finding for them is not a clean result.")
        description = "DNSSEC checks were not completed: " + " ".join(sentences)
        parts = []
        if lost_checks:
            parts.append(
                f"Re-scan once the parent zone's or the zone's nameservers "
                f"answer so that the {' and '.join(lost_checks)} "
                f"{'check' if len(lost_checks) == 1 else 'checks'} can be "
                "completed.")
        if "DNSKEY" in checks:
            # 276 D-45: the advice follows the cause.
            if silent:
                parts.append(
                    "Check that every nameserver of the zone answers "
                    "authoritative DNSKEY queries from the scanner, then "
                    "re-scan so the DNSKEY check hears all of them.")
            if unresolved:
                parts.append(
                    "Check that the scanner's DNS resolver can look up the "
                    "address of every nameserver of the zone, then re-scan.")
            if bad_keys:
                parts.append(
                    "Correct the DNSKEY records that cannot be read, then "
                    "re-scan.")
        if out_of_time:
            # 276 review IN-05: the scan's own deadline ended the check, so
            # waiting for a nameserver will not help.
            parts.append(
                "The check ran out of the scan's own time budget: raise "
                "scan.timeouts.dnssec_seconds.")
        recommendation = " ".join(parts)
    else:
        description = (
            "DNSSEC checks were not completed: the DNSSEC checks for this "
            "zone gave no result. The absence of a DNSSEC finding is not a "
            "clean result."
        )
        recommendation = (
            "Re-scan once the parent zone's and the zone's nameservers answer."
        )
    f = _build_finding(
        severity="INFO", host=host, port=port,
        title=DNSSEC_NOT_COMPLETED_TITLE, description=description,
        recommendation=recommendation, quantum_vulnerable=False,
        use_catalog_recommendation=False)
    f["quantum_risk"] = ""
    f["quantum_risk_class"] = None
    f["source"] = "dnssec"
    return f


def scan_error_findings(e) -> List[Dict[str, Any]]:
    """Findings for a row carrying a scan error (Phase 256 D-15).

    The single builder the report (``evaluate_endpoints``) and the dashboard
    (``findings_for_endpoint``) both call, for every protocol. Each finding
    carries the error text in ``detail``. Rows of protocol ``CLOSED`` (no
    service observed) yield nothing: Phase 256 A-05/OQ5, score-neutral.
    Phase 257 SCORE-15 (D-13): ADVISORY rows whose category is in
    ``LIVENESS_PREPASS_CATEGORIES`` (liveness_skip, privilege_fallback) yield
    nothing on either surface; they are disclosed in the report instead.
    """
    scan_err = getattr(e, "scan_error", None)
    if not scan_err:
        return []
    host = getattr(e, "host", "")
    port = int(getattr(e, "port", 0))
    proto = getattr(e, "protocol", "UNKNOWN")
    if proto == "CLOSED":
        return []
    # 256 review CR-02 / D-16: a coverage-skip ADVISORY row gets its INFO
    # coverage_gap finding from evaluate_endpoints, which intercepts it before
    # this builder; the dashboard Findings page shows none (D-16). Without
    # this, the dashboard (which has no interception) fell through to the
    # generic "Informational protocol observation" below.
    if proto == "ADVISORY" and (
        getattr(e, "scan_error_category", "") in COVERAGE_SKIP_ADVISORY_CATEGORIES
    ):
        return []
    # Phase 257 SCORE-15 (D-13): a liveness pre-pass row (a host that did not
    # answer the pre-pass, or the pre-pass degraded to TCP connect) is not a
    # finding on either surface. Disclosure stays in the report's undetermined
    # host breakdown and its privilege-fallback line.
    if proto == "ADVISORY" and (
        getattr(e, "scan_error_category", "") in LIVENESS_PREPASS_CATEGORIES
    ):
        return []
    # Phase 265 D-09 (DETECT-10, RESEARCH Pattern 4): target hosts the email
    # scanner did not probe. Built here, not in an evaluate_endpoints ADVISORY
    # branch, so the report and the dashboard Findings page both show it. The
    # hosts are "not probed": never call them safe, clean or passed.
    if proto == "ADVISORY" and (
        getattr(e, "scan_error_category", "") == "email_hosts_not_probed"
    ):
        adv = _build_finding(
            severity="INFO",
            host=host,
            port=port,
            title="Email scanner did not probe some target hosts",
            description=scan_err,
            recommendation=(
                "Add the mail ports to scan.ports_tls for any host that "
                "should be checked for mail, then re-scan."
            ),
        )
        adv["category"] = "coverage_gap"
        return [adv]
    # Phase 277 D-02 (DETECT-15): the broker stage's twin of the notice above.
    if proto == "ADVISORY" and (
        getattr(e, "scan_error_category", "") == "broker_hosts_not_probed"
    ):
        adv = _build_finding(
            severity="INFO",
            host=host,
            port=port,
            title="Broker scanner did not probe some target hosts",
            description=scan_err,
            recommendation=(
                "Name any host that should be checked for message brokers in "
                "connectors.broker_targets (host, or host:port for a "
                "non-default port), then re-scan."
            ),
        )
        adv["category"] = "coverage_gap"
        return [adv]
    err_cat = _error_category(scan_err)
    if is_post_handshake_failure(e):
        # Phase 256 D-17: checked BEFORE the handshake-failed branch. The
        # handshake completed, so the "blocked assessment" text would be false.
        f = _build_finding(
            severity="MEDIUM",
            host=host,
            port=port,
            title="TLS capability enumeration incomplete",
            # 256 review WR-03: the scanner reaches this from two paths, a
            # failed capability enumeration (certificate recorded) and a
            # failure after the handshake but before the certificate was
            # recorded (a malformed certificate), where enumeration never ran.
            # The text claims only what both paths observed.
            description=(
                "The TLS handshake completed and the negotiated version was "
                "recorded, but a later step of the assessment failed (see the "
                "error detail), so the certificate may not have been recorded "
                "and the supported versions and cipher suites were not fully "
                "enumerated. Findings below reflect only what was observed; "
                "weaker offered protocols or suites may be missing."
            ),
            recommendation=(
                "Re-scan the endpoint and check that it answers repeated "
                "connections and non-default protocol offers."
            ),
        )
    elif is_handshake_blocked_row(e):
        f = _build_finding(
            severity="MEDIUM",
            host=host,
            port=port,
            title="TLS handshake blocked assessment",
            description=_HANDSHAKE_BLOCKED_DESCRIPTION,
            recommendation=_HANDSHAKE_BLOCKED_RECOMMENDATION,
        )
    elif proto == "TLS" and err_cat == "MTLS_REQUIRED":
        f = _build_finding(
            severity="INFO",
            host=host,
            port=port,
            title="mTLS required",
            description=(
                "The endpoint requires client certificate authentication "
                "(mTLS) before completing the TLS handshake. QUIRK was unable "
                "to authenticate; the trust chain and onboarding flow should "
                "be validated out-of-band."
            ),
            recommendation="Confirm client certificate requirements and document trust chain and onboarding process.",
        )
    elif proto == "SOURCE":
        # 235.1 review IN-01: a failed/timed-out source target is
        # incomplete coverage, not a benign observation. Visible
        # (no coverage_gap category), host is the redacted repo label.
        f = _build_finding(
            severity="INFO",
            host=host,
            port=port,
            title=f"Source scan incomplete for {host}",
            description=(
                "The source code scan of this repository failed or only "
                "partly completed, so its cryptographic usage was not fully "
                "assessed. Findings from other repositories are unaffected."
            ),
            recommendation=(
                "Review the error detail, fix the cause (timeout, unreadable "
                "output, ruleset availability) and re-run the scan."
            ),
        )
    elif proto == "ADCS":
        # Phase 276 D-04: lost AD CS checks are not a benign observation.
        f = _adcs_not_completed_finding(e, host, port)
    elif proto == "DNSSEC":
        # Phase 276 D-10: same for DNSSEC.
        f = _dnssec_not_completed_finding(e, host, port)
    else:
        f = _build_finding(
            severity="INFO",
            host=host,
            port=port,
            title="Informational protocol observation",
            description=(
                "QUIRK observed a non-fatal protocol behavior or availability "
                "issue while probing this endpoint. The observation is recorded "
                "for inventory purposes but does not by itself indicate a defect."
            ),
            recommendation="Review protocol behavior and endpoint availability details.",
        )
    f["detail"] = scan_err
    return [f]


def ssh_advisory_findings(e) -> List[Dict[str, Any]]:
    """SSH quantum planning advisory for one SSH row (Phase 256 OQ6).

    Phase 255-06 (CLASS-04, D-18/D-19/A-01): gate on the offered key exchange
    only; host keys never gate the advisory. Shared by the report and the
    dashboard.
    """
    host = getattr(e, "host", "")
    port = int(getattr(e, "port", 0))
    # Phase 255-06 (CLASS-04, D-18/D-19/A-01): gate on the offered key
    # exchange only. Host keys never gate the advisory.
    kex = _ssh_offered_kex(e)
    if kex is None and not getattr(e, "ssh_audit_json", None):
        ssh_description = (
            "The key exchange was not observed because ssh-audit was "
            "unavailable, so QU.I.R.K. cannot tell whether this SSH "
            "service offers a hybrid post-quantum key exchange. "
            "Long-lived SSH sessions face harvest-now, decrypt-later "
            "risk if it does not."
        )
    elif kex is None:
        # Code review IN-02: ssh-audit ran, but its stored output held
        # no usable key exchange list (invalid JSON, not an object, an
        # empty list, or only protocol pseudo-entries).
        ssh_description = (
            "ssh-audit ran, but its output held no usable key "
            "exchange list, so the key exchange was not observed and "
            "QU.I.R.K. cannot tell whether this SSH service offers a "
            "hybrid post-quantum key exchange. Long-lived SSH "
            "sessions face harvest-now, decrypt-later risk if it "
            "does not."
        )
    elif _ssh_kex_unrecognised(kex):
        # WR-01: never call a name the classifier cannot rate
        # classical; it may be a hybrid post-quantum KEX.
        ssh_description = (
            "This SSH service offers key exchange methods that "
            "QU.I.R.K. cannot classify, so they were not recognised "
            "as post-quantum ("
            + _ssh_name_list(_ssh_kex_unrecognised(kex))
            + "), and no method it recognises as post-quantum. "
            "If none of them is a hybrid post-quantum key exchange, "
            "recorded sessions face harvest-now, decrypt-later risk."
        )
    else:
        ssh_description = (
            "This SSH service offers only classical key exchange ("
            + _ssh_name_list(kex)
            + "), which a sufficiently large quantum computer could "
            "break, so recorded sessions face harvest-now, "
            "decrypt-later risk."
        )
    if kex is None or not _ssh_kex_is_pqc(kex):
        return [_build_finding(
            severity="INFO",
            host=host,
            port=port,
            title="SSH quantum planning advisory",
            description=ssh_description,
            # D-20: OpenSSH 9.9 release notes (2024-09-19) and
            # OpenSSH 10.0 release notes (2025-04-09).
            recommendation=(
                "Enable the hybrid post-quantum key exchange "
                "mlkem768x25519-sha256 (ML-KEM, FIPS 203), available "
                "in OpenSSH 9.9 and the default since OpenSSH 10.0; "
                "upgrade servers that do not offer it and keep "
                "classical host keys until post-quantum host keys "
                "are supported."
            ),
            quantum_vulnerable=True,
        )]
    return []


def unknown_service_findings(e) -> List[Dict[str, Any]]:
    """Unknown open service for one UNKNOWN row (Phase 256 OQ6)."""
    host = getattr(e, "host", "")
    port = int(getattr(e, "port", 0))
    return [_build_finding(
        severity="MEDIUM",
        host=host,
        port=port,
        title="Unknown open service",
        description=(
            "An open TCP port responded but QUIRK could not classify the "
            "running service. Unmapped services may carry undiscovered "
            "cryptographic risk and should be inventoried."
        ),
        recommendation="Fingerprint with a deeper probe or validate service ownership and purpose.",
    )]
    return []


def evaluate_endpoints(cfg, endpoints) -> List[Dict[str, Any]]:
    """
    Baseline findings generator + postprocessing.

    If you have a richer ruleset, keep it and call _postprocess_findings() at the end.
    """
    findings: List[Dict[str, Any]] = []
    endpoints = list(endpoints)
    # Phase 278 D-25: one finding for one plaintext spec server, whoever saw it.
    suppressed_creds = suppressed_http_creds_rows(endpoints)

    for e in endpoints:
        host = getattr(e, "host", "")
        port = int(getattr(e, "port", 0))
        proto = getattr(e, "protocol", "UNKNOWN")

        # Phase 45 / D-04, D-05: ADVISORY rows produced by quirk.util.optional_extra
        # become coverage_gap findings. INFO severity. The coverage_gap finding
        # itself is score-neutral (see quirk/intelligence/evidence.py for the
        # score-exclusion path). A missing_binary ADVISORY row is disclosed and
        # lowers confidence (probe_error), but since Phase 257 SCORE-15 (D-12)
        # it no longer counts in evidence scan_error or the readiness score
        # (Phase 235 D-09 / 235.1 D-07 counted it there).
        # The `continue` is critical: it prevents the row from also being
        # processed by the generic scan_err handler below (which would emit a
        # duplicate "Informational protocol observation" finding).
        if proto == "ADVISORY" and getattr(e, "scan_error_category", "") == "missing_extra":
            scan_err_msg = getattr(e, "scan_error", "") or ""
            adv = _build_finding(
                severity="INFO",
                host=host,
                port=port,
                title="Scanner skipped — optional extra not installed",
                description=(
                    "A QUIRK scanner was skipped because its optional Python extra is "
                    "not installed in this environment. Coverage for this protocol is "
                    "incomplete until the extra is installed; the gap is reported "
                    "informationally and does not impact the quantum-readiness score."
                ),
                recommendation=(
                    scan_err_msg or
                    "Install the missing optional extra (pip install 'quirk-scanner[<extra>]') "
                    "and re-run the scan to obtain coverage for this protocol."
                ),
            )
            adv["category"] = "coverage_gap"
            findings.append(adv)
            continue

        # 235.1 D-06: a required external binary (semgrep/syft) is absent. Same
        # INFO coverage_gap shape as missing_extra; scan_error is a fixed
        # template ("<bin> is not installed (QRK-INSTALL-00N)") with no paths.
        if proto == "ADVISORY" and getattr(e, "scan_error_category", "") == "missing_binary":
            scan_err_msg = getattr(e, "scan_error", "") or ""
            adv = _build_finding(
                severity="INFO",
                host=host,
                port=port,
                title="Scanner skipped — required tool not installed",
                description=(
                    "A QUIRK scan phase was skipped because a required external tool "
                    "is not installed in this environment"
                    + (f" ({scan_err_msg})" if scan_err_msg else "")
                    + ". Coverage for this domain is incomplete until the tool is "
                    "installed; the gap is reported informationally."
                ),
                recommendation=(
                    "Install the missing tool (see `quirk doctor` for the exact "
                    "command) and re-run the scan to obtain coverage."
                ),
            )
            adv["category"] = "coverage_gap"
            findings.append(adv)
            continue

        # Phase 247 review WR-02 (D-14): an invalid-config skip refused every
        # entry before any probe. It is not "no target answered": the cause is
        # the config entry and the fix is to correct it. invalid_input is
        # advisory-only, so the text does not claim a scan-error count.
        if (
            proto == "ADVISORY"
            and getattr(e, "scan_error_category", "") == "invalid_input"
        ):
            scan_err_msg = getattr(e, "scan_error", "") or ""
            adv = _build_finding(
                severity="INFO",
                host=host,
                port=port,
                title="Connector skipped — configuration entries refused",
                description=(
                    "A QUIRK connector phase was skipped because every one of its "
                    "configured entries was refused as invalid configuration "
                    "before any probe"
                    + (f" ({scan_err_msg})" if scan_err_msg else "")
                    + ". Nothing was assessed for this connector; the refusal "
                    "does not lower scan confidence or add a Trends outage."
                ),
                recommendation=(
                    "Correct the named entries in config.yaml (or the scan's "
                    "target settings) and re-run the scan."
                ),
            )
            adv["category"] = "coverage_gap"
            findings.append(adv)
            continue

        # 235.3 D-07: a connector phase whose targets all went unanswered
        # (refused / auth failed / no credentials / unreachable). One INFO
        # coverage_gap. The row is disclosed and lowers confidence
        # (probe_error); since Phase 257 SCORE-15 (D-12) it no longer counts in
        # evidence scan_error or the readiness score, because an unanswered
        # target says nothing about the estate's cryptography. `continue`
        # avoids the generic duplicate.
        if proto == "ADVISORY" and getattr(e, "scan_error_category", "") in set(
            SKIP_REASON_TO_ADVISORY_CATEGORY.values()
        ):
            scan_err_msg = getattr(e, "scan_error", "") or ""
            adv = _build_finding(
                severity="INFO",
                host=host,
                port=port,
                title="Connector skipped — no target answered",
                description=(
                    # Phase 238 D-35: reason-neutral, so it stays true for
                    # unexpected_response (a target answered with the wrong
                    # document). The title is test- and UAT-cited; unchanged.
                    "A QUIRK connector phase was skipped because none of its "
                    "targets returned a usable answer"
                    + (f" ({scan_err_msg})" if scan_err_msg else "")
                    + ". This surface was not assessed; the gap counts as a scan "
                    "error in the readiness score."
                ),
                recommendation=(
                    "Check the connector targets: for refused internal targets set "
                    "security.allow_internal_targets in the server config.yaml; for "
                    "credential failures start quirk serve with the right credentials; "
                    "for a target that answered with something other than the "
                    "expected document, check the configured URL; "
                    "for an AD CS target whose certificate did not verify, set "
                    "connectors.adcs_ca_file; "
                    "otherwise confirm the targets are reachable, then re-run the scan."
                ),
            )
            adv["category"] = "coverage_gap"
            findings.append(adv)
            continue

        # Phase 225.1 SECH-05 / D-13: a JWKS fetch made with certificate
        # verification disabled is a HIGH, score-neutral configuration finding
        # (category config_advisory; see quirk/intelligence/evidence.py).
        if proto == "ADVISORY" and getattr(e, "service_detail", "") == ADVISORY_JWKS_VERIFY_DISABLED:
            jwks = _build_finding(
                severity="HIGH",
                host=host,
                port=port,
                title="JWKS fetched with TLS certificate verification disabled",
                description=(
                    f"The JWKS at {host} was fetched with TLS certificate "
                    "verification disabled (allow_insecure_jwks / "
                    "--allow-insecure-jwks). Keys obtained this way could have "
                    "been supplied by a network attacker."
                ),
                recommendation=(
                    "Install a certificate the scanner trusts on the JWKS "
                    "endpoint and remove the allow_insecure_jwks setting."
                ),
            )
            jwks["category"] = "config_advisory"
            findings.append(jwks)
            continue

        # Scan errors are normalized into blocker/advisory findings
        # (Phase 256 D-15: one builder, shared with the dashboard).
        findings.extend(scan_error_findings(e))
        if scan_error_is_terminal(e):
            continue

        # Phase 271 D-06: REST fuzz rows get their findings from the one
        # builder the dashboard also calls, then skip the generic branches.
        if proto == "REST_FUZZ":
            if id(e) not in suppressed_creds:
                findings.extend(rest_fuzz_findings(e))
            continue

        if proto == "HTTP":
            findings.append(_build_finding(
                severity="HIGH",
                host=host,
                port=port,
                title="Plaintext HTTP service detected",
                description=(
                    "This service responds to plaintext HTTP. Credentials, session "
                    "tokens, and application payloads transit unencrypted and are "
                    "trivially intercepted by anyone on the network path."
                ),
                recommendation="Migrate management/application endpoints to HTTPS/TLS where feasible.",
            ))

        # Phase 238 D-14: the post-handshake mTLS variant was observed, so
        # it gets the INFO and then every certificate check below (no
        # `continue`). The handshake variant is handled in the scan-error
        # branch above.
        if mtls_required_variant(e) == "post_handshake":
            findings.append(_build_finding(
                severity="INFO",
                host=host,
                port=port,
                title="mTLS required",
                description=(
                    "The endpoint completed a TLS handshake and then rejected "
                    "the connection because no client certificate was "
                    "presented (mTLS). The certificate and protocol details "
                    "below were observed before the rejection."
                ),
                recommendation=_MTLS_POSTPROCESS_RECOMMENDATION,
            ))

        if runs_tls_certificate_checks(e):
            if _is_max_legacy_tls(e):
                # Phase 236 D-01/D-20: HIGH tier -- nothing newer than TLS 1.1
                # (or SSLv2/SSLv3 only) is offered.
                findings.append(_build_finding(
                    severity="HIGH",
                    host=host,
                    port=port,
                    title="Only legacy TLS versions offered (no TLS 1.2+)",
                    description=(
                        "This service negotiates nothing newer than TLS 1.1, or only "
                        "SSLv2/SSLv3, so every client is forced onto a deprecated "
                        "protocol (RFC 8996)."
                    ),
                    recommendation=(
                        "Enable TLS 1.2+ (prefer TLS 1.3), then disable "
                        "SSLv2/SSLv3/TLS 1.0/1.1."
                    ),
                ))
            elif _has_legacy_tls_versions(e):
                findings.append(legacy_tls_versions_finding(host, port))

            # BUG-01: Legacy cipher suites (non-AEAD, non-PFS). Phase 256 D-12:
            # one helper shared with the dashboard.
            findings.extend(legacy_suite_findings(e))

            # Phase 236 D-02 (XSURF-10): weak cipher suites (RC4/3DES/NULL/EXPORT/MD5,
            # SSLv2/SSLv3) are HIGH. Independent of the LOW legacy-suites site above:
            # distinct column (tls_weak_ciphers_present), never merged (T-236-10).
            if getattr(e, "tls_weak_ciphers_present", False):
                findings.append(weak_tls_cipher_finding(host, port))

            # BUG-02: Certificate expiry
            cert_not_after = getattr(e, "cert_not_after", None)
            if isinstance(cert_not_after, datetime):
                now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
                # cert_not_after is stored as naive UTC (tzinfo stripped at scan time)
                na = cert_not_after if cert_not_after.tzinfo is None else cert_not_after.astimezone(timezone.utc).replace(tzinfo=None)
                if na < now_naive:
                    findings.append(_build_finding(
                        severity="CRITICAL",
                        host=host,
                        port=port,
                        title="TLS certificate expired",
                        description=(
                            "This certificate has passed its notAfter date. Clients "
                            "receive trust warnings and may refuse to connect, breaking "
                            "automated integrations and exposing users to phishing-style "
                            "click-through normalization."
                        ),
                        recommendation=(
                            f"Certificate expired {na.date()}. Renew immediately — expired certs "
                            "cause trust failures and may block legitimate clients."
                        ),
                    ))
                elif na < now_naive + timedelta(days=30):
                    findings.append(_build_finding(
                        severity="MEDIUM",
                        host=host,
                        port=port,
                        title="TLS certificate expiring within 30 days",
                        description=(
                            "This certificate is approaching its notAfter date. Renew "
                            "before expiry to avoid service interruption and trust "
                            "warnings on dependent clients."
                        ),
                        recommendation=(
                            f"Certificate expires {na.date()}. Schedule renewal before expiry "
                            "to avoid service disruption."
                        ),
                    ))

            # TLS-FIND-02 / TLS-FIND-03: Self-signed vs untrusted-CA — mutually
            # exclusive per D-04. A self-signed cert (issuer == subject) is a
            # strict subset of "chain didn't verify"; emitting both would be
            # redundant noise. Both branches are independent of expired/RSA/EC
            # branches per D-02 (one finding per defect class, no rollup).
            cert_issuer = (getattr(e, "cert_issuer", "") or "").strip()
            cert_subject = (getattr(e, "cert_subject", "") or "").strip()
            cv = _chain_verified(e)
            is_self_signed = bool(cert_issuer and cert_subject and cert_issuer == cert_subject)
            if is_self_signed:
                findings.append(_build_finding(
                    severity="HIGH",
                    host=host,
                    port=port,
                    title="TLS certificate is self-signed",
                    description=(
                        "This certificate is self-signed and is not issued by a trusted "
                        "certificate authority. Clients cannot verify the server's "
                        "identity and are exposed to man-in-the-middle interception."
                    ),
                    recommendation=(
                        "The certificate's issuer is identical to its subject — the "
                        "certificate is self-signed and is not anchored to a trusted "
                        "certificate authority. Replace with a certificate issued by a "
                        "trusted CA (public or internal PKI)."
                    ),
                ))
            elif cert_issuer and cert_subject and cert_issuer != cert_subject and cv is False:
                findings.append(_build_finding(
                    severity="MEDIUM",
                    host=host,
                    port=port,
                    title="TLS certificate issued by untrusted CA",
                    description=(
                        "This certificate chains to a certificate authority not in the "
                        "system trust store. Clients cannot verify the server's identity, "
                        "and connection establishment depends on out-of-band trust."
                    ),
                    recommendation=(
                        "Chain verification against the system trust store failed. The "
                        "certificate is issued by a CA that is not present in the trust "
                        "store. Replace with a certificate from a publicly trusted CA, "
                        "or add the issuing CA to the system trust store if it is an "
                        "internal PKI."
                    ),
                ))

            # DETECT-07 (Phase 238 D-17..D-19): weak leaf signature hash. Only the
            # stored leaf is evaluated (D-19). HIGH for a CA-issued leaf; LOW for a
            # self-signed leaf, whose trust problem already carries its own HIGH.
            sig_alg_name = (getattr(e, "cert_sig_alg", "") or "").strip()
            if is_weak_signature_hash(sig_alg_name):
                if not is_self_signed:
                    findings.append(_build_finding(
                        severity="HIGH",
                        host=host,
                        port=port,
                        title="TLS certificate uses a weak signature hash",
                        description=(
                            f"This certificate is signed with {sig_alg_name.upper()}, a "
                            "hash with practical collision attacks. A forged certificate "
                            "with the same signature can impersonate this server."
                        ),
                        recommendation=(
                            "Reissue the certificate with a SHA-256 or stronger signature."
                        ),
                    ))
                else:
                    findings.append(_build_finding(
                        severity="LOW",
                        host=host,
                        port=port,
                        title="TLS certificate uses a weak signature hash",
                        description=(
                            f"This self-signed certificate is signed with "
                            f"{sig_alg_name.upper()}, a hash with practical collision "
                            "attacks. Clients do not rely on a self-signed signature for "
                            "trust, so the self-signed finding carries the main risk."
                        ),
                        recommendation=(
                            "Reissue the certificate with a SHA-256 or stronger signature."
                        ),
                    ))

            # BUG-04: Quantum-vulnerable TLS certificate key algorithm
            cert_pubkey_alg = (getattr(e, "cert_pubkey_alg", "") or "").strip().upper()
            cert_pubkey_size = getattr(e, "cert_pubkey_size", None)
            # Phase 238 D-20: one undersized-RSA predicate shared with the
            # dashboard (RSA / RSA-PSS, 0 < size < 2048; size 0 is undetermined).
            if is_undersized_rsa(cert_pubkey_alg, cert_pubkey_size):
                findings.append(_build_finding(
                    severity="HIGH",
                    host=host,
                    port=port,
                    title="TLS certificate uses undersized RSA key",
                    description=(
                        "This certificate uses an RSA key below the classical 2048-bit "
                        "minimum, which is breakable by today's classical attackers and "
                        "is also vulnerable to a sufficiently large quantum computer. "
                        "Captured ciphertext today can be decrypted retroactively under "
                        "a 'harvest now, decrypt later' threat model."
                    ),
                    recommendation=(
                        f"RSA-{cert_pubkey_size} is below the 2048-bit classical minimum. "
                        "Migrate to RSA-2048+ or ECDSA P-256 immediately, and plan "
                        "migration to ML-KEM (FIPS 203) for key exchange and ML-DSA "
                        "(FIPS 204) or SLH-DSA (FIPS 205) for signatures."
                    ),
                    quantum_vulnerable=True,
                ))
            elif is_undersized_ecdsa(cert_pubkey_alg, cert_pubkey_size):
                # 256 review WR-06: the shared predicate (0 < size < 256).
                findings.append(_build_finding(
                    severity="HIGH",
                    host=host,
                    port=port,
                    title="TLS certificate uses undersized ECDSA key",
                    description=(
                        "This certificate uses an ECDSA key below the P-256 classical "
                        "minimum and is vulnerable both to classical attack at this "
                        "key size and to a sufficiently large quantum computer."
                    ),
                    recommendation=(
                        f"ECDSA-{cert_pubkey_size} is below the P-256 classical minimum. "
                        "Migrate to P-256+ immediately and plan migration to ML-DSA "
                        "(FIPS 204) or SLH-DSA (FIPS 205) for signatures and ML-KEM "
                        "(FIPS 203) for key exchange."
                    ),
                    quantum_vulnerable=True,
                ))
            else:
                # Phase 256 D-14: one predicate-gated helper shared with the
                # dashboard (RSA / ECDSA / Ed25519 / Ed448 / DSA / EC).
                findings.extend(cert_key_quantum_findings(e))

        if proto == "SSH":
            findings.extend(ssh_advisory_findings(e))

        if proto == "CONTAINER":
            pkg_name = (getattr(e, "cipher_suite", "") or "").strip()
            pkg_version = (getattr(e, "tls_version", "") or "").strip()
            finding = _evaluate_container_package(host, port, pkg_name, pkg_version)
            if finding:
                findings.append(finding)

        if proto == "UNKNOWN":
            findings.extend(unknown_service_findings(e))

    return _postprocess_findings(cfg, endpoints, findings)


def evaluate_email_endpoints(endpoints) -> List[Dict[str, Any]]:
    """Emit email-specific findings (EMAIL-08, EMAIL-09) for email scanner endpoints.

    Phase 32. Called from run_scan.py after scan_email_targets() completes.
    These findings are merged into the main findings list before _dedupe_findings()
    runs in evaluate_endpoints(); layered findings (D-11) survive because titles differ.
    """
    return [d for d, _ in _email_pairs(endpoints)]


def _email_pairs(endpoints) -> List[Tuple[Dict[str, Any], Any]]:
    """Row-paired form of evaluate_email_endpoints (272 D-11): each finding with its source row."""
    pairs: List[Tuple[Dict[str, Any], Any]] = []

    def _add(row: Any, finding: Dict[str, Any]) -> None:
        # 272 IN-01: the source row is passed in, never read from the loop.
        pairs.append((finding, row))

    # Phase 278 D-19: the email TLS rows of one host:port, so the text names the weak suites every row recorded.
    tls_rows: Dict[Tuple[Any, int], List[Any]] = {}
    for e in endpoints:
        if (getattr(e, "protocol", "") or "") in EMAIL_PROTOCOLS:
            tls_rows.setdefault((getattr(e, "host", ""), int(getattr(e, "port", 0) or 0)), []).append(e)

    for e in endpoints:
        host = getattr(e, "host", "")
        port = int(getattr(e, "port", 0) or 0)

        # Phase 265 D-02: a mail server that answered on a STARTTLS port
        # without offering STARTTLS. Same rating as plaintext HTTP and
        # plaintext broker listeners; text shared with the Motion tab (D-16).
        if is_starttls_not_offered_row(e):
            desc, rec = starttls_not_offered_text(e)
            _add(e, _build_finding(
                severity="HIGH",
                host=host,
                port=port,
                title="Mail service does not offer STARTTLS",
                description=desc,
                recommendation=rec,
                quantum_vulnerable=False,
            ))

        # EMAIL-08: STARTTLS downgrade risk — port 25 ONLY, only when TLS
        # actually negotiated (predicate shared with the Motion tab, D-16).
        if is_starttls_downgrade_row(e):
            _add(e, _build_finding(
                severity="MEDIUM",
                host=host,
                port=port,
                title="STARTTLS downgrade risk on SMTP",
                description=(
                    "This SMTP service negotiates TLS opportunistically via STARTTLS. "
                    "An in-path attacker can strip the STARTTLS capability "
                    "advertisement, forcing plaintext mail delivery. The downgrade "
                    "is invisible to agentless scanners and to the connecting MTA."
                ),
                recommendation=(
                    "STARTTLS (opportunistic TLS) is susceptible to stripping attacks that "
                    "cannot be detected by an agentless scanner. An attacker in-path can "
                    "suppress the STARTTLS capability advertisement, forcing plaintext delivery. "
                    "Enforce MTA-STS (RFC 8461) or DANE (RFC 7672) to prevent stripping."
                ),
            ))

        # EMAIL-09: weak suite = HIGH. Phase 278 D-19/D-35/D-40: the row predicate and the text of the
        # broker. A weak verdict of the complete check raises it also when the stored suite is better,
        # and with no tls_version (a server that speaks only TLS 1.0 or 1.1); a flagged stored suite
        # raises it when the row has a version. The MEDIUM below never fires for the same suite.
        if has_weak_tls_suite(e):
            text = weak_suite_text(tls_rows.get((host, port), [e]))
            _finding = _build_finding(
                severity="HIGH",
                host=host,
                port=port,
                title="Weak cipher suite on email TLS endpoint",
                description=text.description,
                recommendation=text.recommendation,
                quantum_vulnerable=text.quantum_vulnerable,
                use_catalog_recommendation=False,
            )
            _finding["quantum_risk"] = text.quantum_risk
            _finding["quantum_risk_class"] = text.quantum_risk_class
            _add(e, _finding)
        if is_non_pfs_email_row(e):
            # EMAIL-09 MEDIUM: Non-PFS ECDHE without TLS 1.3 (D-13)
            _add(e, _build_finding(
                severity="MEDIUM",
                host=host,
                port=port,
                title="Non-PFS cipher suite on email TLS endpoint",
                description=(
                    "This email TLS endpoint advertises ECDHE but operates below "
                    "TLS 1.3, leaving the key exchange vulnerable to Shor's algorithm "
                    "on a sufficiently large quantum computer."
                ),
                recommendation=(
                    "ECDHE without TLS 1.3 provides forward secrecy but remains quantum-vulnerable "
                    "via Shor's algorithm. Prefer TLS 1.3 AEAD suites (AES-GCM, ChaCha20-Poly1305) "
                    "and plan migration to ML-KEM (FIPS 203) for key encapsulation."
                ),
                quantum_vulnerable=True,
            ))

    return pairs


# Phase 256 D-22: the eight broker protocol labels. Must equal the BROKER option of
# src/dashboard/src/lib/finding-protocols.json (tests/test_broker_duplicate_256.py; 279 D-05).
BROKER_TLS_PROTOCOLS = frozenset({
    "KAFKA-TLS", "AMQPS", "AMQPS/Azure-ServiceBus", "HTTPS/AWS-SQS", "REDIS-TLS",
})
BROKER_PROTOCOLS = BROKER_TLS_PROTOCOLS | frozenset({
    "KAFKA-PLAIN", "AMQP-PLAIN", "REDIS-PLAIN",
})


def evaluate_broker_endpoints(endpoints) -> List[Dict[str, Any]]:
    """Phase 33: emit broker-specific findings.

    Plaintext findings (HIGH):
      - kafka-plaintext-listener  (ep.protocol == "KAFKA-PLAIN")
      - amqp-plaintext-listener   (ep.protocol == "AMQP-PLAIN")
      - redis-plaintext-no-auth   (ep.protocol == "REDIS-PLAIN")

    Weak-cipher findings (HIGH) on any broker TLS protocol (KAFKA-TLS, AMQPS,
    AMQPS/Azure-ServiceBus, HTTPS/AWS-SQS, REDIS-TLS) when ``has_weak_tls_suite`` holds for
    a row: a weak verdict of the complete suite check (also when the stored suite is better),
    or a flagged stored suite (Phase 278 D-18, D-35, D-40).
    """
    return [d for d, _ in _broker_pairs(endpoints)]


def _broker_pairs(endpoints) -> List[Tuple[Dict[str, Any], Any]]:
    """Row-paired form of evaluate_broker_endpoints (272 D-11); first row wins."""
    pairs: List[Tuple[Dict[str, Any], Any]] = []
    # Phase 256 D-20: one finding per (host, port, title). The three broker
    # drivers share one port_overrides map, so one endpoint can arrive as rows
    # under several broker labels.
    seen: set = set()
    # Phase 278 D-18: the TLS rows of one host:port, so one finding (and one text, whatever the row
    # order) covers the names every row recorded.
    tls_rows: Dict[Tuple[Any, int], List[Any]] = {}
    for e in endpoints:
        if (getattr(e, "protocol", "") or "") in BROKER_TLS_PROTOCOLS:
            tls_rows.setdefault((getattr(e, "host", ""), int(getattr(e, "port", 0) or 0)), []).append(e)

    def _emit(row: Any, finding: Dict[str, Any], label: str) -> None:
        key = (finding.get("host"), finding.get("port"), finding.get("title"))
        if key in seen:
            return
        seen.add(key)
        # Phase 256 D-22: broker findings carry the source row's protocol label.
        pairs.append((dict(finding, protocol=label), row))

    for e in endpoints:
        host = getattr(e, "host", "")
        port = int(getattr(e, "port", 0) or 0)
        protocol = getattr(e, "protocol", "") or ""

        if protocol == "KAFKA-PLAIN":
            _emit(e, _build_finding(
                severity="HIGH", host=host, port=port,
                title="Plaintext Kafka listener detected",
                description=(
                    "This Kafka broker exposes a PLAINTEXT listener. Topic data, "
                    "consumer offsets, and SASL credentials transit unencrypted "
                    "and are interceptable by anyone on the network path."
                ),
                recommendation="Disable PLAINTEXT listener or restrict access; enforce SSL/SASL_SSL on broker port 9092.",
            ), protocol)
            continue
        if protocol == "AMQP-PLAIN":
            _emit(e, _build_finding(
                severity="HIGH", host=host, port=port,
                title="Plaintext AMQP listener detected",
                description=(
                    "This AMQP broker accepts plaintext connections on port 5672. "
                    "Message bodies, routing keys, and authentication credentials "
                    "are exposed to any in-path attacker."
                ),
                recommendation="Disable plaintext AMQP on port 5672; require AMQPS (port 5671) for all clients.",
            ), protocol)
            continue
        if protocol == "REDIS-PLAIN":
            _kind = redis_reply_kind(getattr(e, "service_detail", None))
            _desc, _rec = redis_plain_finding_text(_kind)
            if _kind == "PONG":
                _emit(e, _build_finding(
                    severity="HIGH", host=host, port=port,
                    title="Plaintext Redis listener (no auth)",
                    description=_desc, recommendation=_rec,
                ), protocol)
            else:
                _emit(e, _build_finding(
                    severity="HIGH", host=host, port=port,
                    title="Plaintext Redis listener",
                    description=_desc, recommendation=_rec,
                ), protocol)
            continue

        # Weak-cipher detection on any broker TLS protocol (Phase 278 D-18, D-35, D-40)
        if protocol in BROKER_TLS_PROTOCOLS and has_weak_tls_suite(e):
            text = weak_suite_text(tls_rows.get((host, port), [e]))
            _desc = text.description
            if broker_type_unconfirmed(getattr(e, "service_detail", None)):
                # Phase 277 D-10/D-23: one sentence, same on every surface.
                # Title, severity and identity are unchanged.
                _desc = f"{_desc} {UNCONFIRMED_SENTENCE}"
            _finding = _build_finding(
                severity="HIGH", host=host, port=port,
                title="Weak cipher suite on broker TLS endpoint",
                description=_desc,
                recommendation=text.recommendation,
                quantum_vulnerable=text.quantum_vulnerable,
                use_catalog_recommendation=False,
            )
            _finding["quantum_risk"] = text.quantum_risk
            _finding["quantum_risk_class"] = text.quantum_risk_class
            _emit(e, _finding, protocol)
    return pairs


def evaluate_codesign_endpoints(endpoints) -> List[Dict[str, Any]]:
    """Phase 99 CTX-03: emit code-signing expiry / weak-algorithm findings.

    Analogue of evaluate_email_endpoints / evaluate_broker_endpoints for
    CODE_SIGNING CryptoEndpoints.  Three branches per endpoint:

    1. ``"expired"`` in reasons → HIGH finding with check_id="CODESIGN_EXPIRY"
       (catalog-wins D-04: _build_finding replaces recommendation with
       REMEDIATION_CATALOG["CODESIGN_EXPIRY"]).
    2. ``"approaching-expiry"`` in reasons → MEDIUM finding with
       check_id="CODESIGN_APPROACHING_EXPIRY".
    3. Any other weak-crypto reason → HIGH quantum-vulnerable finding.

    T-99-04 mitigated: malformed ``codesign_scan_json`` defaults to ``reasons=[]``
    (no crash; no finding emitted for that endpoint).

    All findings are constructed through ``_build_finding`` so they carry
    ``quantum_risk`` automatically (D-06).
    """
    return [d for d, _ in _codesign_pairs(endpoints)]


def _codesign_pairs(endpoints) -> List[Tuple[Dict[str, Any], Any]]:
    """Row-paired form of evaluate_codesign_endpoints (272 D-11): each finding with its source row."""
    pairs: List[Tuple[Dict[str, Any], Any]] = []

    def _add(row: Any, finding: Dict[str, Any]) -> None:
        # 272 IN-01: the source row is passed in, never read from the loop.
        pairs.append((finding, row))

    for e in endpoints:
        host = getattr(e, "host", "") or ""
        port = int(getattr(e, "port", 0) or 0)
        cert_subject = getattr(e, "cert_subject", None) or "unknown"
        cert_not_after = getattr(e, "cert_not_after", None)

        # Compute not_after_date string and days_remaining for description interpolation
        if cert_not_after is not None:
            if cert_not_after.tzinfo is None:
                not_after_utc = cert_not_after.replace(tzinfo=timezone.utc)
            else:
                not_after_utc = cert_not_after.astimezone(timezone.utc)
            not_after_date = not_after_utc.strftime("%Y-%m-%d")
            days_remaining = int((not_after_utc - datetime.now(timezone.utc)).total_seconds() / 86400)
        else:
            not_after_date = "unknown"
            days_remaining = 0

        # T-99-04: guard malformed codesign_scan_json (AUDIT-01: reads dedicated column).
        # WR-01: dual-read fallback to the legacy smime_scan_json column rescues
        # CODE_SIGNING rows checkpointed under v5.7 (pre-rename) and resumed under v5.8.
        # Safe from S/MIME conflation: this loop only ever sees protocol=="CODE_SIGNING"
        # endpoints (run_scan.py filter), whose legacy column held codesign payload.
        reasons: list = []
        try:
            raw = getattr(e, "codesign_scan_json", None) or getattr(e, "smime_scan_json", None)
            if raw:
                parsed = json.loads(raw)
                reasons = parsed.get("reasons") or []
        except Exception:
            reasons = []

        if "expired" in reasons:
            _add(e, _build_finding(
                severity="HIGH",
                host=host,
                port=port,
                title=f"Code-signing certificate expired: {cert_subject}",
                description=(
                    f"The code-signing certificate for '{cert_subject}' expired on"
                    f" {not_after_date}. Software signed by this certificate can no longer"
                    " be verified as authentic, creating a supply-chain trust failure."
                ),
                # Fallback recommendation — _build_finding will replace this with
                # REMEDIATION_CATALOG["CODESIGN_EXPIRY"] via _classify_finding (D-04).
                recommendation=(
                    "Renew the expired code-signing certificate immediately and re-sign"
                    " all artifacts."
                ),
                check_id="CODESIGN_EXPIRY",
            ))
        elif "approaching-expiry" in reasons:
            _add(e, _build_finding(
                severity="MEDIUM",
                host=host,
                port=port,
                title=f"Code-signing certificate expiring within 90 days: {cert_subject}",
                description=(
                    f"The code-signing certificate for '{cert_subject}' expires on"
                    f" {not_after_date} ({days_remaining} days remaining). Failure to"
                    " renew before expiry will break software verification and block"
                    " deployments."
                ),
                recommendation=(
                    "Renew this code-signing certificate before the not_after date."
                ),
                check_id="CODESIGN_APPROACHING_EXPIRY",
            ))
        elif reasons:
            # Weak-crypto branch (non-expiry reasons such as weak-rsa-key, weak-ec-key,
            # weak-signing-alg).  Title follows research Open Question 2 resolution.
            # WR-02 fix: map the dominant reason to a check_id so _classify_finding
            # routes to the algorithm-specific ALGO_IMPACT_MAP entry and catalog
            # recommendation, rather than falling back to FALLBACK_QUANTUM_RISK.
            # "weak-ec-key" → "ECDSA" (ECC key → Shor's discrete-log sentence)
            # "weak-rsa-key" → "RSA"   (RSA key → Shor's factoring sentence)
            # "weak-signing-alg" → "SHA-1" (SHA-1 sig hash → Grover sentence)
            _reason_to_check_id = {
                "weak-ec-key": "ECDSA",
                "weak-rsa-key": "RSA",
                "weak-signing-alg": "SHA-1",
            }
            dominant_check_id = next(
                (_reason_to_check_id[r] for r in reasons if r in _reason_to_check_id),
                "",
            )
            reasons_str = ", ".join(reasons)
            _add(e, _build_finding(
                severity="HIGH",
                host=host,
                port=port,
                title=f"Code-signing certificate uses weak algorithm: {cert_subject}",
                description=(
                    f"The code-signing certificate for '{cert_subject}' uses weak"
                    f" cryptographic algorithm(s): {reasons_str}. This certificate is"
                    " quantum-vulnerable and should be replaced with a stronger algorithm."
                ),
                recommendation=(
                    "Replace this code-signing certificate with one using a modern"
                    " algorithm (RSA≥2048, ECDSA P-256 or stronger, SHA-256 or stronger)."
                    " Plan migration to ML-DSA (FIPS 204) for long-term quantum safety."
                ),
                quantum_vulnerable=True,
                check_id=dominant_check_id,
            ))

    return pairs


# ---------------------------------------------------------------------------
# Phase 210 (XSURF-01/XSURF-02, D-01/D-02/D-05/D-08): SAML identity findings
# ---------------------------------------------------------------------------

def _saml_key_use(service_detail: str) -> Optional[str]:
    """The SAML KeyDescriptor `use` recorded on this endpoint row, if any.

    Mirrors quirk/dashboard/api/routes/scan.py::_saml_key_use verbatim (the
    route now imports this copy instead of defining its own — Phase 210 D-06).
    `service_detail` is pipe-delimited tokens, e.g.
    `http://host:8080/.../metadata.php|use=signing|serial=109f9643...`.

    Returns the lowercased use ("signing" / "encryption" / any future value),
    or None when no `use=` token is present.
    """
    for token in (service_detail or "").split("|"):
        token = token.strip()
        if token.startswith("use="):
            return token[4:].strip().lower() or None
    return None


def _saml_cert_serial(service_detail: str) -> Optional[str]:
    """The SAML certificate serial recorded on this endpoint row, if any.

    Same parsing shape as `_saml_key_use`, matching the `serial=` prefix
    instead of `use=`. Sourced from `quirk/scanner/saml_scanner.py`'s
    `service_detail=f"{entity_id}|use=...|serial={cert_info['serial']}"`
    construction (`serial` is `format(cert.serial_number, 'x')`, lowercase
    hex, no `0x` prefix). Returns None when no `serial=` token is present or
    the token has no value after the prefix.
    """
    for token in (service_detail or "").split("|"):
        token = token.strip()
        if token.startswith("serial="):
            return token[7:].strip().lower() or None
    return None


def _jwks_instance(identity: tuple) -> str:
    """Phase 245 COUNT-08 (D-01): a short, stable instance id for one JWKS key.

    The first 16 hex chars (64 bits) of the sha256 of the key-material tuple
    (kid, kty, alg, n/x, size; every member a str, joined with U+001F). Not
    host (already in the finding key) and not service_detail (the discovery
    route, which can change between scans; code review WR-02). Never the built-in ``hash()``:
    that is salted per process, so the same key would read as a different
    finding on every read and Trends would report phantom new/resolved
    findings. Hashing also keeps raw key material (``n``/``x``) out of the
    field (T-245-01).
    """
    return hashlib.sha256("\x1f".join(identity).encode("utf-8")).hexdigest()[:16]


def _evaluate_jwks_key(e, seen: set) -> List[Dict[str, Any]]:
    """Phase 238 IDENT-05 (D-01, D-02, D-33): findings for one published JWKS key.

    One finding per key, first match wins, deduped on the key's full identity
    (host, service_detail, kid, kty, alg, n or x, size):
      1. ``alg`` is exactly "none" (any case) -> CRITICAL.
      2. the JWKS publishes private or symmetric key material (the scanner's
         marker, or a non-empty secret member) -> CRITICAL.
      3. an HS* alg or ``kty: oct`` -> HIGH.
      4. an RSA key under 2048 bits -> HIGH.
    Any other key (RS256 2048, ES256, EdDSA, ...) yields nothing. JWT rows never
    reach ``OIDC_ALG_SEVERITY`` (RS256 is HIGH there), and an absent alg is
    not read as unsigned for a JWK (unlike a bearer token header).
    ``jwt_scan_json`` comes from an untrusted server: malformed or non-dict
    JSON reads as an empty key and the rules fall back to ``cert_pubkey_alg``.
    """
    host = getattr(e, "host", "") or ""
    port = int(getattr(e, "port", 0) or 0)
    try:
        jwk = json.loads(getattr(e, "jwt_scan_json", None) or "{}")
    except (TypeError, ValueError):
        jwk = {}
    if not isinstance(jwk, dict):
        jwk = {}
    alg = str(getattr(e, "cert_pubkey_alg", "") or "").strip()
    kty = str(jwk.get("kty") or "")
    kid = jwk.get("kid")
    # Dedupe on the key's full identity, not on (host, kid): RFC 7517 lets
    # keys of different types share a kid, and a healthy key must never hide
    # a weak one published under the same kid (Phase 238 CR-01). The same key
    # reached twice (with or without a kid) is still one finding.
    key_material = (
        str(kid or ""),
        kty,
        alg,
        str(jwk.get("n") or jwk.get("x") or ""),
        str(getattr(e, "cert_pubkey_size", None)),
    )
    identity = (host, str(getattr(e, "service_detail", "") or "")) + key_material
    if identity in seen:
        return []
    seen.add(identity)

    label = alg or kty or "unknown"
    kid_text = f" (kid {kid})" if kid else ""
    # Phase 245 COUNT-08 (D-01): several weak keys on one JWKS URL share host,
    # port and title; ``instance`` keeps each its own finding on Trends,
    # Compare and notify (trends.finding_key).
    # Code review WR-02: the instance hashes key material only (kid, kty, alg,
    # n/x, size). host is already in finding_key, and service_detail is the
    # JWKS route that answered on this scan (base path vs OIDC discovery's
    # absolute jwks_uri), so hashing it would make an unchanged key read as
    # resolved + new whenever discovery takes another route. The in-scan
    # ``seen`` dedupe above still uses the full identity tuple.
    extra = dict(
        protocol="JWT", source="jwt", algorithm=alg or kty,
        instance=_jwks_instance(key_material),
    )

    if alg.lower() == "none":
        return [dict(
            _build_finding(
                severity="CRITICAL",
                host=host,
                port=port,
                title="JWKS key declares alg:none",
                description=(
                    f"A key in this JWKS{kid_text} declares alg {alg}. A verifier "
                    "that honours it accepts tokens with no signature."
                ),
                recommendation=(
                    "Remove the alg:none key from the published key set and "
                    "reject unsigned tokens at every verifier."
                ),
            ),
            **extra,
        )]
    if jwk_has_secret_material(jwk):
        return [dict(
            _build_finding(
                severity="CRITICAL",
                host=host,
                port=port,
                title="JWKS publishes secret key material",
                description=(
                    "This JWKS publishes private or symmetric key material. "
                    "Anyone who fetches it can sign valid tokens. "
                    f"Key{kid_text}, alg {label}."
                ),
                recommendation=(
                    "Remove private and symmetric members from the published "
                    "key set and rotate the exposed key."
                ),
            ),
            **extra,
        )]
    if alg.upper().startswith("HS") or kty == "oct":
        return [dict(
            _build_finding(
                severity="HIGH",
                host=host,
                port=port,
                title="JWKS key uses a symmetric (HMAC) algorithm",
                description=(
                    f"A key in this JWKS{kid_text} uses {label}, a shared-secret "
                    "algorithm. Every party that can verify these tokens can "
                    "also sign them."
                ),
                recommendation=(
                    "Sign tokens with an asymmetric algorithm (ES256 or EdDSA) "
                    "and publish only the public key."
                ),
            ),
            **extra,
        )]
    if kty == "RSA" or (not kty and alg.upper()[:2] in ("RS", "PS")):
        size = getattr(e, "cert_pubkey_size", None)
        if is_undersized_rsa("RSA", size):
            return [dict(
                _build_finding(
                    severity="HIGH",
                    host=host,
                    port=port,
                    title="JWKS key uses undersized RSA key",
                    description=(
                        f"A key in this JWKS{kid_text} is a {size}-bit RSA key "
                        f"({label}), below the 2048-bit minimum."
                    ),
                    recommendation=(
                        "Replace the key with RSA-2048 or larger, or move token "
                        "signing to ECDSA (ES256) or EdDSA."
                    ),
                    quantum_vulnerable=True,
                ),
                **extra,
            )]
    return []


# Phase 256 D-04: DNSSEC weak-algorithm table, moved verbatim from the dashboard
# route so both surfaces share one definition. Keys are the upper-cased
# ``cert_pubkey_alg`` values the DNSSEC scanner emits (plus its NONE / SHA1-DS /
# DS-MISMATCH / NSEC pseudo-algorithms). Read by AST in
# tests/test_report_narrative_whole_token_255.py.
_DNSSEC_WEAK_MAP = {
    "RSASHA1": ("CRITICAL", "RSASHA1 (algorithm 5) uses SHA-1 which is collision-vulnerable"),
    "RSASHA1-NSEC3-SHA1": ("CRITICAL", "RSASHA1-NSEC3-SHA1 (algorithm 7) uses SHA-1"),
    "RSAMD5": ("CRITICAL", "RSAMD5 (algorithm 1) uses MD5 which is broken"),
    "DSA": ("CRITICAL", "DSA (algorithm 3) is deprecated by NIST"),
    "DSA-NSEC3-SHA1": ("CRITICAL", "DSA-NSEC3-SHA1 (algorithm 6) is deprecated"),
    "NONE": ("HIGH", "Zone has no DNSSEC signing — DNS responses are unauthenticated"),
    "SHA1-DS": ("HIGH", "DS record uses SHA-1 digest — vulnerable to collision attacks"),
    "DS-MISMATCH": ("HIGH", "DS record key tag does not match any DNSKEY — broken chain of trust"),
    "NSEC": ("MEDIUM", "Zone uses NSEC records — enables zone enumeration by walking"),
}

class DnssecFact(NamedTuple):
    """One DNSSEC condition of a zone (Phase 278 D-12, D-33).

    ``key`` is the finding's identity, (host, port, condition): the finding is one per (host,
    port, title) and the title is one-to-one with the condition, so the KSK and the ZSK of one
    zone that share a condition are one fact and two different conditions are two. The evidence
    counter counts distinct keys, so it follows the finding's grouping.
    """

    host: str
    port: int
    alg: str
    severity: str
    key: Tuple[str, int, str]


def dnssec_weak_fact(e: Any) -> Optional[DnssecFact]:
    """The weak condition of one DNSSEC row, or None (no condition, or a row with a scan_error).

    Every condition of ``_DNSSEC_WEAK_MAP`` counts: a weak algorithm, an unsigned zone, a SHA-1
    DS digest, a broken chain (DS-MISMATCH) and NSEC.
    """
    if getattr(e, "scan_error", None):
        return None
    alg = str(getattr(e, "cert_pubkey_alg", "") or "").upper()
    if alg not in _DNSSEC_WEAK_MAP:
        return None
    host = getattr(e, "host", "") or ""
    port = int(getattr(e, "port", 0) or 0)
    return DnssecFact(host, port, alg, _DNSSEC_WEAK_MAP[alg][0], (host, port, alg))


# Phase 256 D-05: remediation per DNSSEC condition. The CRITICAL text is the
# locked sentence pair; emitted with use_catalog_recommendation=False.
_DNSSEC_REMEDIATION = {
    "NONE": "Deploy DNSSEC signing with a strong algorithm.",
    "SHA1-DS": "Replace SHA-1 DS digest with SHA-256 (digest type 2).",
    "DS-MISMATCH": "Verify DS records match published DNSKEYs.",
    "CRITICAL": (
        "Migrate to ECDSAP256SHA256 (algorithm 13) or Ed25519 (algorithm 15) "
        "per RFC 8624. Both are still quantum-vulnerable; track IETF work on "
        "post-quantum DNSSEC."
    ),
    "NSEC": "Consider using NSEC3 with opt-out to prevent zone walking.",
}


_DS_MISMATCH_PARTIAL_BASE = (
    "Some of this zone's nameservers break the DNSSEC chain of trust."
)


def _ds_mismatch_partial(e: Any) -> Optional[Tuple[str, str]]:
    """Description and recommendation when the DS records match some of the zone's
    nameservers and not others (Phase 276 D-32, D-39), else None.

    Used only when ``dnssec_scan_json["chain_broken_at"]`` is a non-empty list
    shorter than the servers that answered (``ns_answered``). When every server
    fails, or the row predates the keys, the caller keeps the base text and
    recommendation. The base sentence is replaced, not extended: "does not match
    any DNSKEY" is false here, and the usual advice (change the DS) would break
    the nameservers that work. The addresses are scanner-recorded strings,
    sanitised and bounded here.
    """
    data = _json_dict(getattr(e, "dnssec_scan_json", None))
    broken = data.get("chain_broken_at")
    answered = data.get("ns_answered")
    if not (isinstance(broken, list) and broken and isinstance(answered, list)
            and len(broken) < len(answered)):
        return None
    shown = [sanitize_scanner_text(str(a))[:64] for a in broken[:8]]
    names = _join_names(shown) + (f" and {len(broken) - 8} more" if len(broken) > 8 else "")
    if len(broken) == 1:
        detail = (
            f"The DS records match the keys of the other nameservers that "
            f"answered but not those of {names}: it serves keys that no DS record matches, or "
            f"answers without DNSSEC keys. A resolver that asks it cannot "
            f"validate this zone."
        )
        subject = "it serves"
    else:
        detail = (
            f"The DS records match the keys of the other nameservers that "
            f"answered but not those of {names}: they serve keys that no DS record matches, or "
            f"answer without DNSSEC keys. A resolver that asks one of them "
            f"cannot validate this zone."
        )
        subject = "they serve"
    recommendation = (
        f"Bring {names} in line with the zone's current signed copy, so that "
        f"{subject} the same DNSKEY "
        f"records as the nameservers the DS records match. Leave the DS "
        f"records unchanged unless a key rollover is in progress or the zone "
        f"is signed by more than one DNS provider, where each provider's key "
        f"needs its own DS record."
    )
    return f"{_DS_MISMATCH_PARTIAL_BASE} {detail}", recommendation


def _sd_token(service_detail: str, prefix: str) -> Optional[str]:
    """Value of the first ``prefix``-led pipe token in a service_detail string."""
    for token in (service_detail or "").split("|"):
        token = token.strip()
        if token.startswith(prefix):
            return token[len(prefix):].strip()
    return None


def _identity_extra(f: Dict[str, Any], **extra: Any) -> Dict[str, Any]:
    """Attach protocol/source/algorithm/instance/category after the chokepoint."""
    out = dict(f)
    for k, v in extra.items():
        if v is not None:
            out[k] = v
    return out


class SmimeFact(NamedTuple):
    """What one S/MIME row says about its certificate (Phase 278 D-12, D-33, D-58).

    The one classifier of the S/MIME finding and of the three evidence counters, so a counter
    cannot count a certificate the finding does not report, or twice. ``key`` is the dedupe
    identity: ``(host, port, "sha256:<fingerprint>")`` when the row's ``smime_scan_json`` holds a
    valid fingerprint, else ``(host, port, "serial:<serial>")`` (a row written before D-58, or a
    pushed row without one). The two forms cannot collide. ``primary`` is the one reason the
    finding is raised for, in the scanner's order: weak hash, undersized RSA, expired.
    """

    host: str
    port: int
    serial: str
    key: Tuple[str, int, str]
    weak_hash: bool
    weak_rsa: bool
    expired: bool
    primary: str


_SMIME_FINGERPRINT_RE = re.compile(r"[0-9a-f]{64}")
_SMIME_JSON_MAX = 65536
_SMIME_PRIMARY_RANK = {"weak_hash": 0, "weak_rsa": 1, "expired": 2}


def _smime_fingerprint(e: Any) -> Optional[str]:
    """The certificate's SHA-256 fingerprint from ``smime_scan_json``, or None.

    The JSON can come from a pushed payload, so anything but a string of at most 64 KiB holding an
    object whose ``fingerprint_sha256`` is exactly 64 lowercase hex characters is ignored, with no
    exception and no log of its content.
    """
    raw = getattr(e, "smime_scan_json", None)
    if not isinstance(raw, str) or not raw or len(raw) > _SMIME_JSON_MAX:
        return None
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict):
        return None
    fp = data.get("fingerprint_sha256")
    if isinstance(fp, str) and _SMIME_FINGERPRINT_RE.fullmatch(fp):
        return fp
    return None


def _smime_detail_tokens(sd: str) -> Tuple[Optional[str], bool]:
    """(serial, expired) of an S/MIME detail ``DN|attr=NAME|serial=X[|expired=true]``.

    Read from the tokens after the LAST ``|attr=``, expiry as an exact ``expired=true`` token, so a
    DN holding ``|serial=x`` or ``expired=true`` decides neither. A row without ``|attr=`` (hand-built
    or pushed; the scanner always writes it) is read over the whole detail, first ``serial=`` token,
    as it always was: nothing there says where a DN ends. ``_saml_cert_serial`` is left alone, SAML
    and others use it.
    """
    _head, sep, tail = (sd or "").rpartition("|attr=")
    tokens = tail.split("|")[1:] if sep else (sd or "").split("|")
    serial: Optional[str] = None
    expired = False
    for token in tokens:
        low = token.strip().lower()
        if serial is None and low.startswith("serial=") and low[7:].strip():
            serial = low[7:].strip()
        if low == "expired=true":
            expired = True
    return serial, expired


def smime_row_fact(e: Any) -> Optional[SmimeFact]:
    """The S/MIME fact of one row, or None for a row that is no finding.

    A row with a ``scan_error`` counts nothing (D-33). A weak hash is
    ``is_weak_cipher`` on the signature or the key algorithm; an undersized key is RSA below
    2048 bits (``is_undersized_rsa``), so an EC-256 key is never weak; expiry is the exact
    ``expired=true`` token the scanner writes after its last ``|attr=``.
    """
    if getattr(e, "scan_error", None):
        return None
    host = getattr(e, "host", "") or ""
    port = int(getattr(e, "port", 0) or 0)
    sd = getattr(e, "service_detail", "") or ""
    alg = str(getattr(e, "cert_pubkey_alg", "") or "")
    size = getattr(e, "cert_pubkey_size", None)
    sig = str(getattr(e, "cert_sig_alg", "") or "")
    weak_hash = is_weak_cipher(sig) or is_weak_cipher(alg)
    weak_rsa = is_undersized_rsa(alg, size)
    detail_serial, expired = _smime_detail_tokens(sd)
    if not (weak_hash or weak_rsa or expired):
        return None
    serial = (detail_serial or str(getattr(e, "cert_serial", "") or "")).lower()
    fingerprint = _smime_fingerprint(e)
    key = (host, port, "sha256:" + fingerprint) if fingerprint else (host, port, "serial:" + serial)
    primary = "weak_hash" if weak_hash else ("weak_rsa" if weak_rsa else "expired")
    return SmimeFact(host, port, serial, key, weak_hash, weak_rsa, expired, primary)


def smime_representatives(rows: Iterable[Any]) -> Dict[Tuple[str, int, str], Any]:
    """One row per S/MIME certificate key, chosen without regard to row order (Phase 278 D-58).

    The row holding the most severe reason wins; among equals the lowest detail text (then key
    algorithm, size and signature) wins, so the DN that becomes the finding's instance, which is
    stored finding identity, never depends on the order the rows arrive in. Rows of one key normally
    agree (same fingerprint, one certificate); on the serial fallback two certificates can share a
    key and disagree, and the finding and the counter then both report the most severe reason.
    """
    best: Dict[Tuple[str, int, str], Tuple[Tuple[Any, ...], Any]] = {}
    for row in rows:
        if str(getattr(row, "protocol", "") or "").upper() != "SMIME":
            continue
        fact = smime_row_fact(row)
        if fact is None:
            continue
        order = (
            _SMIME_PRIMARY_RANK[fact.primary],
            str(getattr(row, "service_detail", "") or ""),
            str(getattr(row, "cert_pubkey_alg", "") or ""),
            str(getattr(row, "cert_pubkey_size", "") or ""),
            str(getattr(row, "cert_sig_alg", "") or ""),
        )
        held = best.get(fact.key)
        if held is None or order < held[0]:
            best[fact.key] = (order, row)
    return {key: row for key, (_order, row) in best.items()}


def _evaluate_smime_row(
    e: Any, seen: set, representatives: Optional[Dict[Tuple[str, int, str], Any]] = None
) -> List[Dict[str, Any]]:
    """Phase 256 D-07 / OQ11: one finding per certificate (D-58: per fingerprint, else per serial).

    Classified by ``smime_row_fact``, the same function evidence.py counts with (Phase 278
    D-12). Primary reason order matches the scanner: weak hash, undersized RSA, expired. With
    ``representatives`` (``smime_representatives`` over the same rows) only the representative row
    of a key raises its finding, so rows that disagree on one key give the most severe reason.
    """
    fact = smime_row_fact(e)
    if fact is None:
        return []
    if representatives is not None and representatives.get(fact.key) is not e:
        return []
    host, port = fact.host, fact.port
    sd = getattr(e, "service_detail", "") or ""
    alg = str(getattr(e, "cert_pubkey_alg", "") or "")
    size = getattr(e, "cert_pubkey_size", None)
    sig = str(getattr(e, "cert_sig_alg", "") or "")
    weak_hash, weak_rsa, expired = fact.weak_hash, fact.weak_rsa, fact.expired
    if fact.key in seen:
        return []
    seen.add(fact.key)
    # The DN is what precedes the LAST "|attr=" (the scanner's own); a row without one is cut at its
    # first "|serial=" as before. A DN with no "|" reads as it always did (instance is stored identity).
    dn_part = sd.rpartition("|attr=")[0] if "|attr=" in sd else sd.split("|serial=")[0]
    dn = sanitize_scanner_text(dn_part) if sd else ""
    who = f" for {dn}" if dn else ""
    tail = (" The certificate has also expired." if expired and (weak_hash or weak_rsa)
            else "")
    extra = dict(protocol="SMIME", source="smime", instance=dn or None,
                 algorithm=(f"{alg}-{size}" if size else alg) or None)
    if weak_hash:
        f = _build_finding(
            severity="HIGH", host=host, port=port,
            title="S/MIME certificate uses a weak signature hash",
            description=(
                f"An S/MIME certificate published in the directory{who} is "
                f"signed with a weak hash ({sig or alg}), so its signature can be "
                "forged." + tail),
            recommendation=(
                "Reissue the S/MIME certificate from a CA that signs with "
                "SHA-256 or stronger and revoke the weak-hash certificate."),
            quantum_vulnerable=False, use_catalog_recommendation=False)
    elif weak_rsa:
        f = _build_finding(
            severity="HIGH", host=host, port=port,
            title="S/MIME certificate uses undersized RSA key",
            description=(
                f"An S/MIME certificate published in the directory{who} has an "
                f"RSA key of {size} bits, below the 2048-bit minimum." + tail),
            recommendation=(
                "Reissue the S/MIME certificate with an RSA key of at least "
                "2048 bits and revoke the undersized-key certificate."),
            quantum_vulnerable=False, use_catalog_recommendation=False)
    else:
        f = _build_finding(
            severity="MEDIUM", host=host, port=port,
            title="S/MIME certificate expired",
            description=(
                f"An S/MIME certificate published in the directory{who} has "
                "expired and can no longer be used for valid signing or encryption."),
            recommendation=(
                "Renew the expired S/MIME certificate or remove it from the "
                "directory."),
            quantum_vulnerable=False, use_catalog_recommendation=False)
    return [_identity_extra(f, **extra)]


class AdcsFact(NamedTuple):
    """What one AD CS row says (Phase 278 D-13, D-36).

    The one classifier of the AD CS findings and of the four evidence counters. A fact is
    matched on the delimited tokens of the detail, never on a substring: a CA or template NAME
    that looks like a reason (``esc2-web``, ``weak-signing-alg``) ticks nothing. ``kind`` is
    ``ca`` (``variant`` ``hash`` or ``rsa``), ``template`` (``variant`` the ESC class,
    ``ESC1``, ``ESC2``, ``ESC3`` or ``ESC6``) or ``gap`` (``variant`` the ESC class that
    cannot be read over LDAP). ``key`` is the finding's dedupe identity.
    """

    kind: str
    variant: str
    host: str
    port: int
    cn: str
    key: Tuple[Any, ...]


_ADCS_ESC_TEMPLATE = ("esc1", "esc2", "esc3", "esc6")


def adcs_row_fact(e: Any) -> Optional[AdcsFact]:
    """The AD CS fact of one row, or None. A row with a ``scan_error`` is no evidence (D-14).

    Detail formats: ``ca|cn=NAME|reason=weak-signing-alg`` (or ``weak-rsa-key``),
    ``template|cn=NAME|esc1-...``, ``coverage-gap|ESC4|reason=not-ldap-observable``. The head is
    the first ``|`` token; a CA is weak by its ``reason=`` token (or a bare reason token) or by
    its signature hash and key columns; a template by an ``escN-`` token that is not the
    ``cn=`` token.
    """
    if getattr(e, "scan_error", None):
        return None
    host = getattr(e, "host", "") or ""
    port = int(getattr(e, "port", 0) or 0)
    sd = getattr(e, "service_detail", "") or ""
    tokens = [t.strip() for t in sd.split("|")]
    head = tokens[0].lower() if tokens else ""
    if head == "coverage-gap":
        if len(tokens) > 1 and tokens[1]:
            esc = tokens[1].upper()
            return AdcsFact("gap", esc, host, port, "", ("gap", host, port, esc))
        return None
    cn = sanitize_scanner_text(_sd_token(sd, "cn=") or "")
    if head == "ca":
        reasons = set()
        for token in tokens[1:]:
            token = token.lower()
            reasons.add(token[len("reason="):].strip() if token.startswith("reason=") else token)
        sig = str(getattr(e, "cert_sig_alg", "") or "")
        alg = getattr(e, "cert_pubkey_alg", None)
        size = getattr(e, "cert_pubkey_size", None)
        if "weak-signing-alg" in reasons or is_weak_cipher(sig):
            variant = "hash"
        elif "weak-rsa-key" in reasons or is_undersized_rsa(alg, size):
            variant = "rsa"
        else:
            return None
        return AdcsFact("ca", variant, host, port, cn, (host, port, cn, variant))
    if head == "template":
        esc = ""
        for token in tokens[1:]:
            token = token.lower()
            if token[:4] in _ADCS_ESC_TEMPLATE and token[4:5] == "-":
                esc = token[:4].upper()
        if not esc:
            return None
        return AdcsFact("template", esc, host, port, cn, (host, port, cn, esc))
    return None


def _evaluate_adcs_row(e: Any, seen: set, gaps: Dict[Tuple[str, int], List[str]]
                       ) -> List[Dict[str, Any]]:
    """Phase 256 D-07 / A-02: AD CS CA, template and coverage-gap rows.

    CA rows -> one finding per CA by primary reason; template rows -> ESC1/2/3
    HIGH and the ESC6 partial signal MEDIUM; coverage-gap rows are collected
    into ``gaps`` and emitted once per (host, port) by the caller. Classified by
    ``adcs_row_fact``, the function evidence.py counts with (Phase 278 D-13, D-36).
    """
    fact = adcs_row_fact(e)
    if fact is None:
        return []
    host, port, cn = fact.host, fact.port, fact.cn
    if fact.kind == "gap":
        gaps.setdefault((host, port), [])
        if fact.variant not in gaps[(host, port)]:
            gaps[(host, port)].append(fact.variant)
        return []
    if fact.kind == "ca":
        sig = str(getattr(e, "cert_sig_alg", "") or "")
        alg = getattr(e, "cert_pubkey_alg", None)
        size = getattr(e, "cert_pubkey_size", None)
        weak_hash = fact.variant == "hash"
        extra = dict(protocol="ADCS", source="adcs", instance=cn or None,
                     algorithm=(f"{alg}-{size}" if alg and size else alg) or None)
        who = f" '{cn}'" if cn else ""
        if weak_hash:
            f = _build_finding(
                severity="HIGH", host=host, port=port,
                title="AD CS CA certificate uses a weak signature hash",
                description=(
                    f"The AD CS certification authority{who} certificate is "
                    f"signed with a weak hash ({sig or 'weak hash'}), which "
                    "undermines every certificate it issues."),
                recommendation=(
                    "Re-key the CA certificate with SHA-256 or stronger, "
                    "reissue the CA hierarchy and retire the weak-hash CA "
                    "certificate."),
                quantum_vulnerable=False, use_catalog_recommendation=False)
        else:
            f = _build_finding(
                severity="HIGH", host=host, port=port,
                title="AD CS CA certificate uses undersized RSA key",
                description=(
                    f"The AD CS certification authority{who} certificate has "
                    f"an RSA key of {size} bits, below the 2048-bit minimum."
                    if size else
                    f"The AD CS certification authority{who} certificate has "
                    "an RSA key below the 2048-bit minimum."),
                recommendation=(
                    "Re-key the CA certificate with an RSA key of at least "
                    "2048 bits, reissue the CA hierarchy and retire the "
                    "undersized CA certificate."),
                quantum_vulnerable=False, use_catalog_recommendation=False)
        if fact.key in seen:
            return []
        seen.add(fact.key)
        return [_identity_extra(f, **extra)]
    if fact.kind == "template":
        esc = fact.variant
        if fact.key in seen:
            return []
        seen.add(fact.key)
        extra = dict(protocol="ADCS", source="adcs", instance=cn or None,
                     algorithm=esc)
        who = f" '{cn}'" if cn else ""
        common = dict(severity="HIGH", host=host, port=port,
                      quantum_vulnerable=False, use_catalog_recommendation=False)
        if esc == "ESC1":
            f = _build_finding(
                title="AD CS certificate template allows ESC1 escalation",
                description=(
                    f"The AD CS certificate template{who} lets the enrollee "
                    "supply the subject and permits client authentication "
                    "without approval, so any enrollee can impersonate any "
                    "user (ESC1)."),
                recommendation=(
                    "Disable the enrollee-supplies-subject flag on the "
                    "certificate template, require manager approval or an RA "
                    "signature, and restrict enrollment permissions."),
                **common)
        elif esc == "ESC2":
            f = _build_finding(
                title="AD CS certificate template allows ESC2 escalation",
                description=(
                    f"The AD CS certificate template{who} allows any-purpose "
                    "or no EKU usage, so issued certificates can be used for "
                    "any purpose including client authentication (ESC2)."),
                recommendation=(
                    "Restrict the certificate template to the specific EKUs it "
                    "needs and restrict enrollment permissions."),
                **common)
        elif esc == "ESC3":
            f = _build_finding(
                title="AD CS certificate template allows ESC3 escalation",
                description=(
                    f"The AD CS certificate template{who} carries the "
                    "certificate request agent EKU without manager approval, "
                    "so an enrollee can request certificates on behalf of "
                    "other users (ESC3)."),
                recommendation=(
                    "Remove the certificate request agent EKU from the "
                    "template or require manager approval, and restrict "
                    "enrollment permissions."),
                **common)
        else:
            common["severity"] = "MEDIUM"
            f = _build_finding(
                title="AD CS certificate template carries the Subordinate CA EKU",
                description=(
                    f"The AD CS certificate template{who} carries the "
                    "Subordinate CA EKU. This is a partial LDAP-observable "
                    "signal and not ESC6 itself: ESC6 is the CA-level "
                    "EDITF_ATTRIBUTESUBJECTALTNAME2 flag, which LDAP cannot "
                    "read."),
                recommendation=(
                    "Review the certificate template: remove the Subordinate "
                    "CA EKU unless it is a deliberate CA template, and verify "
                    "the CA's EDITF_ATTRIBUTESUBJECTALTNAME2 flag directly."),
                **common)
        return [_identity_extra(f, **extra)]
    return []


def _adcs_coverage_gap_finding(host: str, port: int, escs: List[str]) -> Dict[str, Any]:
    f = _build_finding(
        severity="INFO", host=host, port=port,
        title="AD CS escalation checks not observable over LDAP",
        description=(
            "These AD CS escalation classes cannot be observed over LDAP and "
            f"were not checked: {', '.join(sorted(escs))}. The gap counts in "
            "the identity score only where AD CS is installed."),
        recommendation=(
            "Assess the CA and certificate templates for these escalation "
            "classes with a tool that can read the CA's RPC, web enrollment "
            "and registry settings."),
        quantum_vulnerable=False, use_catalog_recommendation=False)
    return _identity_extra(f, protocol="ADCS", source="adcs",
                           category="coverage_gap")


def evaluate_identity_endpoints(endpoints) -> List[Dict[str, Any]]:
    """Emit SAML identity findings (XSURF-01, XSURF-02), JWKS key findings
    (IDENT-05), Kerberos weak-etype findings (Phase 256 D-02) and DNSSEC
    weak-algorithm findings (Phase 256 D-04) for SAML, JWT, KERBEROS and DNSSEC
    endpoints.

    DNSSEC: one finding per (host, port, title), so a KSK+ZSK pair on one
    RSASHA1 zone is one CRITICAL; scan_error rows and algorithms outside
    ``_DNSSEC_WEAK_MAP`` yield nothing.

    Kerberos: one finding per (host, port, title) for each row whose etype
    ``kerberos_weak_etype`` flags (DES CRITICAL, RC4 HIGH). AES etypes are
    never a finding (A-01); rows with a scan_error are skipped.

    Phase 210, decisions D-05/D-08/D-01. This is the fifth `evaluate_*_endpoints()`
    sibling alongside `evaluate_email_endpoints` / `evaluate_broker_endpoints` /
    `evaluate_codesign_endpoints` — it is composed in `run_scan.py` beside those
    three, and it is the single implementation
    `quirk/dashboard/api/routes/scan.py::_derive_identity_findings` delegates to
    (D-06: one implementation, not a parity-tested pair).

    Reproduces, verbatim in substance, the three SAML sub-branches that used to
    live only in the dashboard route (D-08 — all three, not weak-key alone):
      - OIDC RS-family algorithms (`OIDC_ALG_SEVERITY` lookup).
      - The SHA-1 algorithm URI branch.
      - The weak-key branch (RSA < 2048 bits CRITICAL, EC < 256 bits HIGH;
        Phase 255 D-07), where D-01's `(host, port, cert
        serial)` dedupe collapses a same-`use`-pair-of-rows-per-certificate SAML
        IdP publication pattern into a single finding per certificate. A distinct
        certificate serial on the same host:port is never suppressed (XSURF-01
        safety property; see `.planning/decisions/
        XSURF-01-saml-dual-use-certificate-dedupe.md`).

    Phase 238 D-01: JWT (JWKS key) rows are dispatched to ``_evaluate_jwks_key``
    before the SAML gate, so they never reach the ``OIDC_ALG_SEVERITY`` lookup.
    One finding per weak key, deduped on the key's full identity.
    """
    findings: List[Dict[str, Any]] = []
    seen: set = set()  # (host, port, serial) — dedupe guard, weak-key branch only
    jwt_seen: set = set()  # full JWKS key identity — dedupe guard (238 D-02, CR-01)
    krb_seen: set = set()  # (host, port, title) — Kerberos dedupe guard (256 D-02)
    dnssec_seen: set = set()  # (host, port, condition) — one DNSSEC finding per zone and title (256 OQ3)
    smime_seen: set = set()  # (host, port, fingerprint-or-serial) — one S/MIME finding per certificate
    smime_best = smime_representatives(endpoints)  # D-58: most severe reason per key, any row order
    adcs_seen: set = set()  # (host, port, cn, kind) — one AD CS finding per CA/template
    adcs_gaps: Dict[Tuple[str, int], List[str]] = {}  # (host, port) -> ESC classes

    for e in endpoints:
        protocol = str(getattr(e, "protocol", "") or "").upper()
        # Phase 256 D-15: an errored identity row gets only the shared
        # scan-error finding (``scan_error_findings``), never identity findings.
        if getattr(e, "scan_error", None):
            continue
        if protocol == "JWT":
            findings.extend(_evaluate_jwks_key(e, jwt_seen))
            continue
        if protocol == "KERBEROS":
            if getattr(e, "scan_error", None):
                continue
            weak = kerberos_weak_etype(getattr(e, "service_detail", "") or "")
            if weak is None:
                continue
            etype_id, name, krb_sev = weak
            khost = getattr(e, "host", "") or ""
            kport = int(getattr(e, "port", 0) or 0)
            ktitle = f"Kerberos weak etype: {name}"
            if (khost, kport, ktitle) in krb_seen:
                continue
            krb_seen.add((khost, kport, ktitle))
            if krb_sev == "CRITICAL":
                kdesc = (
                    f"The KDC accepts etype {etype_id} ({name}). DES etypes were "
                    "deprecated by RFC 6649 and are broken classically."
                )
            else:
                kdesc = (
                    f"The KDC accepts etype {etype_id} ({name}). RC4-HMAC was "
                    "deprecated by RFC 8429 and is weak classically."
                )
            findings.append(dict(
                _build_finding(
                    severity=krb_sev,
                    host=khost,
                    port=kport,
                    title=f"Kerberos weak etype: {name}",
                    description=kdesc,
                    recommendation=(
                        "Disable RC4-HMAC and DES etypes in KDC configuration. "
                        "Enforce AES-256 (etype 18/20) as minimum."
                    ),
                    quantum_vulnerable=False,
                    use_catalog_recommendation=False,
                ),
                protocol="KERBEROS",
                source="kerberos",
                algorithm=name,
            ))
            continue
        if protocol == "DNSSEC":
            dfact = dnssec_weak_fact(e)
            if dfact is None:
                continue
            dalg = dfact.alg
            dsev, ddesc = _DNSSEC_WEAK_MAP[dalg]
            partial = _ds_mismatch_partial(e) if dalg == "DS-MISMATCH" else None
            if partial is not None:
                ddesc = partial[0]
            dhost, dport = dfact.host, dfact.port
            if dfact.key in dnssec_seen:
                continue
            dnssec_seen.add(dfact.key)
            drem = _DNSSEC_REMEDIATION.get(
                dalg, _DNSSEC_REMEDIATION["CRITICAL"] if dsev == "CRITICAL"
                else _DNSSEC_REMEDIATION["NSEC"])
            if partial is not None:
                drem = partial[1]
            findings.append(dict(
                _build_finding(
                    severity=dsev,
                    host=dhost,
                    port=dport,
                    title=f"DNSSEC: {dalg.replace('-', ' ').replace('_', ' ')}",
                    description=ddesc,
                    recommendation=drem,
                    quantum_vulnerable=False,
                    use_catalog_recommendation=False,
                ),
                protocol="DNSSEC",
                source="dnssec",
                algorithm=getattr(e, "cert_pubkey_alg", None) or dalg,
            ))
            continue
        if protocol == "SMIME":
            findings.extend(_evaluate_smime_row(e, smime_seen, smime_best))
            continue
        if protocol == "ADCS":
            findings.extend(_evaluate_adcs_row(e, adcs_seen, adcs_gaps))
            continue
        if protocol != "SAML":
            continue

        host = getattr(e, "host", "") or ""
        port = int(getattr(e, "port", 0) or 0)
        alg = (getattr(e, "cert_pubkey_alg", "") or "").upper()
        size = getattr(e, "cert_pubkey_size", None)
        sd = getattr(e, "service_detail", "") or ""

        severity = OIDC_ALG_SEVERITY.get(alg)
        if severity is not None:
            findings.append(dict(
                _build_finding(
                    severity=severity,
                    host=host,
                    port=port,
                    title=f"OIDC RS-family algorithm: {alg}",
                    description=(
                        f"OIDC endpoint uses {alg} which relies on RSA. "
                        f"RSA is quantum-vulnerable and will be broken by Shor's algorithm."
                    ),
                    # Phase 255 D-10: ECDSA/EdDSA are not a PQC target. This
                    # literal is overridden on emission by the RSA catalog
                    # entry (_build_finding), but stays true at the source.
                    recommendation=(
                        "ECDSA (ES256/ES384) or EdDSA shortens keys but "
                        "is still quantum-vulnerable; plan ML-DSA (FIPS 204) "
                        "token signing as libraries support it."
                    ),
                    quantum_vulnerable=True,
                ),
                protocol="SAML",
                source="saml",
                algorithm=alg,
            ))
        elif alg == "SHA1":
            findings.append(dict(
                _build_finding(
                    severity="HIGH",
                    host=host,
                    port=port,
                    title="SHA-1 algorithm URI detected in SAML metadata",
                    description=(
                        "SAML metadata references SHA-1 signing algorithm. "
                        "SHA-1 is collision-vulnerable since 2017 (SHAttered attack)."
                    ),
                    recommendation="Update IdP to use SHA-256 or SHA-384 signature algorithms.",
                    quantum_vulnerable=True,
                ),
                protocol="SAML",
                source="saml",
                algorithm="SHA1",
            ))
        # Phase 255 D-06/D-07: judged by key family through the predicate
        # shared with evidence.saml_weak_signing_count (RSA < 2048, EC < 256).
        elif alg not in OIDC_ALG_SEVERITY and is_weak_saml_key(alg, size):
            serial = _saml_cert_serial(sd)
            if serial is not None:
                dedupe_key = (host, port, serial)
                if dedupe_key in seen:
                    continue
                seen.add(dedupe_key)

            algorithm = f"{alg}-{size}" if size else alg
            # Phase 245 COUNT-08 (D-01): distinct certificates on one host:port
            # share a title; the serial keeps each its own finding in
            # trends.finding_key. A serial-less row carries no instance and
            # keys exactly as before.
            _trailing = dict(protocol="SAML", source="saml", algorithm=algorithm)
            if serial is not None:
                _trailing["instance"] = serial
            if alg in ("ECDSA", "EC"):
                # Phase 255 D-07: an EC key below P-256 is HIGH, not CRITICAL.
                # The description must not name RSA so the finding classifies
                # as ECDSA in _build_finding (A-13: no compliance controls).
                _ec_shared = dict(
                    severity="HIGH",
                    host=host,
                    port=port,
                    recommendation=(
                        "Replace the IdP certificate with an ECDSA P-256 or larger "
                        "key now, and plan ML-DSA (FIPS 204) signing as IdP "
                        "software supports it."
                    ),
                    quantum_vulnerable=True,
                )
                if _saml_key_use(sd) == "encryption":
                    findings.append(dict(
                        _build_finding(
                            title=f"Weak SAML encryption certificate: {alg}-{size}",
                            description=(
                                f"SAML encryption certificate uses a {size}-bit {alg} key, "
                                f"below the P-256 (256-bit) minimum for elliptic-curve keys."
                            ),
                            **_ec_shared,
                        ),
                        **_trailing,
                    ))
                else:
                    findings.append(dict(
                        _build_finding(
                            title=f"Weak SAML signing certificate: {alg}-{size}",
                            description=(
                                f"SAML signing certificate uses a {size}-bit {alg} key, "
                                f"below the P-256 (256-bit) minimum for elliptic-curve keys."
                            ),
                            **_ec_shared,
                        ),
                        **_trailing,
                    ))
                continue
            _shared = dict(
                severity="CRITICAL",
                host=host,
                port=port,
                recommendation=(
                    "Replace the IdP certificate with RSA-2048 minimum "
                    "or switch to ECDSA P-256."
                ),
                quantum_vulnerable=True,
            )
            # D-07: keep each title= as a literal f-string at its own
            # _build_finding call — a title built into a variable first is
            # invisible to tests/fixtures/chaos_lab_findings.py's AST walk.
            if _saml_key_use(sd) == "encryption":
                findings.append(dict(
                    _build_finding(
                        title=f"Weak SAML encryption certificate: {alg}-{size}",
                        description=(
                            f"SAML encryption certificate uses {size}-bit {alg} key, "
                            f"below the 2048-bit minimum for RSA."
                        ),
                        **_shared,
                    ),
                    **_trailing,
                ))
            else:
                # Absent `use` means the key is valid for BOTH purposes per
                # SAML 2.0 metadata; kept as "signing" per the route's
                # pre-existing wording for that case.
                findings.append(dict(
                    _build_finding(
                        title=f"Weak SAML signing certificate: {alg}-{size}",
                        description=(
                            f"SAML signing certificate uses {size}-bit {alg} key, "
                            f"below the 2048-bit minimum for RSA."
                        ),
                        **_shared,
                    ),
                    **_trailing,
                ))

    for (ghost, gport), gescs in adcs_gaps.items():
        findings.append(_adcs_coverage_gap_finding(ghost, gport, gescs))
    return findings


def evaluate_bearer_token_endpoints(endpoints) -> List[Dict[str, Any]]:
    """Phase 230 DETECT-05: CRITICAL for an unsigned bearer token.

    Fires when the operator-supplied bearer JWT declares ``alg: none`` (any
    case) or carries no ``alg`` at all (stored as cert_pubkey_alg=None plus the
    shared absence marker). The signature is never verified by the scanner; the
    finding is about the token's construction. Only the alg metadata reaches
    this function -- the raw token is never available here.
    """
    return [d for d, _ in _bearer_token_pairs(endpoints)]


def _bearer_token_pairs(endpoints) -> List[Tuple[Dict[str, Any], Any]]:
    """Row-paired form of evaluate_bearer_token_endpoints (272 D-11): each finding with its source row."""
    pairs: List[Tuple[Dict[str, Any], Any]] = []

    def _add(row: Any, finding: Dict[str, Any]) -> None:
        # 272 IN-01: the source row is passed in, never read from the loop.
        pairs.append((finding, row))
    for e in endpoints:
        alg = getattr(e, "cert_pubkey_alg", None)
        detail = getattr(e, "service_detail", "") or ""
        if alg:
            if not is_unsigned_jwt_alg(alg):
                continue
            cause = f'The token header declares alg "{alg}" (no signature).'
        elif BEARER_ALG_ABSENT_MARKER in detail:
            cause = "The token header carries no alg, so no signature algorithm is declared."
        else:
            continue
        _add(e, _build_finding(
            severity="CRITICAL",
            host=getattr(e, "host", ""),
            port=int(getattr(e, "port", 0) or 0),
            title="Bearer token is unsigned (alg:none)",
            description=(
                f"{cause} The scanner did not verify the signature, but an unsigned "
                "token can be forged by anyone, so any verifier that accepts it "
                "grants access to whoever constructs it."
            ),
            recommendation=(
                "Issue tokens signed with an asymmetric algorithm (for example "
                "RS256 or ES256), reject alg:none and missing-alg tokens at every "
                "verifier, and rotate this token."
            ),
            quantum_vulnerable=False,
        ))
    return pairs


def evaluate_protocol_service_endpoints(endpoints) -> List[Dict[str, Any]]:
    """Run the email, broker, code-signing and bearer-token evaluators with their partition.

    The email and code-signing evaluators do not self-filter by protocol; the
    broker evaluator does. This partition is shared by the report composer and
    the dashboard (Phase 228 D-20).
    """
    eps = list(endpoints)
    return (
        evaluate_email_endpoints([e for e in eps if getattr(e, "protocol", "") in EMAIL_PROTOCOLS])
        + evaluate_broker_endpoints(eps)
        + evaluate_codesign_endpoints([e for e in eps if getattr(e, "protocol", "") == "CODE_SIGNING"])
        + evaluate_bearer_token_endpoints([e for e in eps if getattr(e, "protocol", "") == "BEARER_TOKEN"])
        + [d for d, _ in _openapi_pairs(eps)]
    )


def _row_id_order(row: Any) -> Tuple[bool, int]:
    """Stable sort key: integer row ids ascending, rows without one last (WR-01)."""
    rid = getattr(row, "id", None)
    if isinstance(rid, int) and not isinstance(rid, bool):
        return (False, rid)
    return (True, 0)


def evaluate_protocol_service_endpoints_with_rows(endpoints) -> List[Tuple[Dict[str, Any], Any]]:
    """Row-paired form of evaluate_protocol_service_endpoints (272 D-11).

    Same partitions, same order; each finding dict comes with the endpoint row
    that produced it so callers read provenance from the row, never by a
    (host, port) lookup.

    272 review WR-01: the broker partition is fed in row-id order (rows with no
    integer id after, in input order), so D-11's first-row-wins dedupe picks
    the lowest-id row whatever order the unordered SQL query returned. Only
    this dashboard pairing path is sorted; the public dict-returning function
    keeps the caller's order, so report output stays byte-identical.
    """
    eps = list(endpoints)
    return (
        _email_pairs([e for e in eps if getattr(e, "protocol", "") in EMAIL_PROTOCOLS])
        + _broker_pairs(sorted(eps, key=_row_id_order))
        + _codesign_pairs([e for e in eps if getattr(e, "protocol", "") == "CODE_SIGNING"])
        + _bearer_token_pairs([e for e in eps if getattr(e, "protocol", "") == "BEARER_TOKEN"])
        + _openapi_pairs(sorted(eps, key=_row_id_order))
    )


def evaluate_container_endpoints(endpoints) -> List[Dict[str, Any]]:
    """Evaluate CONTAINER package rows with the report's own container evaluator.

    Skips rows carrying a scan_error (rejected images, matching the generic
    scan_err branch of evaluate_endpoints), maps cipher_suite -> package name
    and tls_version -> package version, and dedupes like the report. Shared by
    the dashboard derivation (Phase 236 D-06, Phase 228 D-20 pattern); the
    report path reaches the same evaluator through evaluate_endpoints.
    """
    out: List[Dict[str, Any]] = []
    for e in endpoints:
        if getattr(e, "protocol", "") != "CONTAINER" or getattr(e, "scan_error", None):
            continue
        pkg_name = (getattr(e, "cipher_suite", "") or "").strip()
        pkg_version = (getattr(e, "tls_version", "") or "").strip()
        finding = _evaluate_container_package(
            getattr(e, "host", "") or "", getattr(e, "port", 0) or 0, pkg_name, pkg_version
        )
        if finding:
            out.append(finding)
    return _dedupe_findings(out)


def derive_report_findings(endpoints, cfg=None) -> List[Dict[str, Any]]:
    """The report headline finding composition (Phase 228 D-25).

    Default deriver for the merge and notify paths (D-09). With ``cfg=None``
    only WELL_KNOWN_TLS_PORTS are designated TLS ports; the cfg-less callers
    (the merge and trends default derivers, Phase 266 D-15) now pass a cfg
    holding the console's ``scan.tls_designated_ports``
    (``quirk.util.server_config.console_tls_designated_ports``). Limitation
    (D-15): a scan run with a per-job overlay or a different ``--config`` is
    re-derived on those surfaces with the console's ports, since no per-scan
    config is stored.
    """
    eps = list(endpoints)
    if cfg is None:
        cfg = SimpleNamespace(scan=SimpleNamespace(tls_designated_ports=[]))
    return (
        evaluate_endpoints(cfg, eps)
        + evaluate_protocol_service_endpoints(eps)
        + evaluate_identity_endpoints(eps)
    )
