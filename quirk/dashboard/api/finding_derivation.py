"""FastAPI-free dashboard finding derivation (Phase 236 D-10).

The derivation block that used to live in ``routes/scan.py``.  It must stay
FastAPI-free: ``quirk.notify.dispatcher`` and the CLI scheduler import it
without the ``[dashboard]`` extra installed.  Never import fastapi, starlette,
``quirk.dashboard.api.deps`` or ``middleware.auth`` here.  ``routes/scan.py``
re-exports every public name for backward compatibility.
"""
from __future__ import annotations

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
    evaluate_protocol_service_endpoints,
    legacy_suite_findings,
    rewrite_http_findings,
    scan_error_findings,
    scan_error_is_terminal,
    ssh_advisory_findings,
    unknown_service_findings,
)
from quirk.dashboard.api._timestamp_utils import SESSION_BRACKET
from quirk.util.ports import WELL_KNOWN_TLS_PORTS
# Phase 238 WR-07: the TLS-row predicates shared with the evaluator and closure.
from quirk.util.tls_rows import mtls_required_variant, runs_tls_certificate_checks
from quirk.dashboard.api.schemas import FindingItem, IdentityFinding
from quirk.models import CryptoEndpoint
from quirk.util.weak_crypto import (
    has_legacy_tls_versions_signal,
    is_max_legacy_tls,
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


def _evaluator_item(ep: CryptoEndpoint, d: dict) -> FindingItem:
    """Adapt one shared-evaluator finding dict to a FindingItem for ``ep``
    (Phase 256 D-12/D-14). The one place the dashboard takes ``title`` from an
    evaluator dict; the bridge extractor allows it here only."""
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
        category=d.get("category"),
        source="tls",
        sensor_id=ep.sensor_id,
        segment=ep.segment,
    )


def findings_for_endpoint(ep: CryptoEndpoint) -> list[FindingItem]:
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
            source="tls",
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
            source="tls",
            sensor_id=ep.sensor_id,
            segment=ep.segment,
        ))

    # Phase 236 D-04 (XSURF-11): an ECDSA key under 256 bits is HIGH, as in the
    # report (findings_evaluator ECDSA branch, same threshold); that row then
    # skips the quantum-vulnerable MEDIUM so there is one ECDSA finding per row.
    _undersized_ecdsa = (
        (ep.cert_pubkey_alg or "").strip().upper() == "ECDSA"
        and ep.cert_pubkey_size is not None
        and ep.cert_pubkey_size < 256
    )
    if _undersized_ecdsa:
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
    findings: list[FindingItem] = []

    for ep in endpoints:
        # D-03: skip identity protocol endpoints — handled exclusively by
        # _derive_identity_findings(); none of the TLS checks apply to them.
        proto = (ep.protocol or "").upper()
        if proto in {"KERBEROS", "SAML", "DNSSEC", "JWT"} and not getattr(
            ep, "scan_error", None
        ):
            continue

        findings.extend(findings_for_endpoint(ep))

    # Sort: CRITICAL > HIGH > MEDIUM > LOW > INFO
    _severity_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}
    findings.sort(key=lambda f: _severity_order.get(f.severity, 99))
    return findings


def _apply_http_rewrite(eps, findings: list[FindingItem]) -> list[FindingItem]:
    """Phase 256 D-06/D-13: the report's HTTP-finding rewrite, one implementation.

    Dumps the items to dicts, calls ``findings_evaluator.rewrite_http_findings``
    (the function ``_postprocess_findings`` calls) with the dashboard's HTTP
    title, the ``remediation`` key and WELL_KNOWN_TLS_PORTS (what
    ``derive_report_findings(cfg=None)`` uses), and rebuilds the items. Ids and
    every other field are preserved.
    """
    if not any(f.title == "Unencrypted HTTP service" for f in findings):
        return findings
    dicts = [f.model_dump() for f in findings]
    rewritten = rewrite_http_findings(
        dicts, eps, set(WELL_KNOWN_TLS_PORTS),
        http_titles=("Unencrypted HTTP service",),
        rec_key="remediation",
    )
    return [FindingItem(**d) for d in rewritten]


_SEVERITY_RANK = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}


def _rewrite_and_dedupe(eps, findings: list[FindingItem]) -> list[FindingItem]:
    """The report's post-processing for the per-endpoint findings, in the
    report's order: the shared HTTP rewrite, then a same-address dedupe
    (256 review WR-02). Several rows at one host:port that yield the same
    finding (AD CS CA and template enumeration both unreachable, multi-source
    TLS/SSH rows) are one finding, as ``_dedupe_findings`` makes them in the
    report.

    The key is (host, port, title, remediation, description), the report's
    (host, port, title, recommendation) plus the description: the dashboard's
    own TLS items carry constant remediation text where the report's
    recommendation varies (an expiry date, a catalog text per hash), so the
    report key alone would collapse findings the report keeps. The higher
    severity wins, as in the report. The kept item keeps its own row id, so
    the storyline resolves it.
    """
    out: list[FindingItem] = []
    at: dict = {}
    for f in _apply_http_rewrite(eps, findings):
        key = (f.host, f.port, f.title, f.remediation or "", f.description or "")
        i = at.get(key)
        if i is None:
            at[key] = len(out)
            out.append(f)
        elif _SEVERITY_RANK.get(f.severity, 99) < _SEVERITY_RANK.get(out[i].severity, 99):
            out[i] = f
    return out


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
    findings = _rewrite_and_dedupe(eps, _derive_findings(eps))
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
            source=idf.source,
            instance=idf.instance,  # Phase 245 COUNT-08: Pydantic drops it otherwise
            category=idf.category,  # Phase 256 AGREE-02
        ))
    for d in evaluate_protocol_service_endpoints(eps):
        findings.append(FindingItem(
            host=d["host"],
            port=d["port"],
            severity=d["severity"],
            title=d["title"],
            protocol=d.get("protocol"),
            description=d.get("description"),
            remediation=d.get("recommendation"),
            quantum_risk=d.get("quantum_risk"),
            source=d.get("source"),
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
            source=d.get("source"),
        ))
    return findings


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
    # siblings: the same scan_run_id, or, when it is NULL, the list's own
    # window [anchor - SESSION_BRACKET, anchor] where the anchor is the newest
    # NULL-run row at most SESSION_BRACKET after this one (256 review CR-01;
    # the rewrite itself is order-independent). No segment filter: the
    # Findings page filters segments client-side after derivation, so its
    # rewrite saw siblings from every segment.
    if (ep.protocol or "").upper() == "HTTP" and ep.port in WELL_KNOWN_TLS_PORTS:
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
            source=d.get("source"),
            algorithm=d.get("algorithm") or "",  # required field, no default
            instance=d.get("instance"),  # Phase 245 COUNT-08 D-01
            category=d.get("category"),  # Phase 256 AGREE-02
        ))

    # Sort by severity
    _severity_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}
    results.sort(key=lambda f: _severity_order.get(f.severity, 99))
    return results

