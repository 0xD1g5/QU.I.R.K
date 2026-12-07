"""Phase 255 CBOM-05 (D-26/D-27/D-28): the CBOM lists only real components.

A PQC ADVISORY row, a CLOSED row and an email probe the service never answered
(CONNECTION_REFUSED / TIMEOUT, no negotiated TLS version) are not assets
(Phase 228/229 decided this in quirk.intelligence.evidence). Before this phase
Pass 3 of build_cbom fell back to ``protocol:tls`` for every row, so a TLS row
plus an ADVISORY row on one host:port emitted two
``crypto/protocol/tls/h:443`` components and a refused SMTP probe emitted one.

These tests count components as a LIST (not a set of bom_refs), because the
builder does not dedup bom_refs and a duplicate is exactly the defect.
HTTP / UNKNOWN rows are out of scope (D-27); their output is pinned below as
literal bom_refs captured at 7f25b459 so the guard cannot widen silently.
"""
from __future__ import annotations

from quirk.cbom.builder import build_cbom
from quirk.models import CryptoEndpoint
from tests.test_cbom_motion_endpoints import _tls_endpoint


def _refs(endpoints: list[CryptoEndpoint]) -> list[str]:
    """Every component bom_ref, duplicates kept, in emission order."""
    bom = build_cbom(endpoints)
    out: list[str] = []
    for c in bom.components:
        value = getattr(getattr(c, "bom_ref", None), "value", None)
        if value:
            out.append(value)
    return out


def _advisory_row(host: str = "h.example", port: int = 443, **overrides) -> CryptoEndpoint:
    """Shaped like run_scan.py's PQC advisory-fallback row (_run_pqc_phase)."""
    fields = dict(
        host=host, port=port, protocol="ADVISORY",
        scan_error=(
            "PQC-hybrid detection requires host OpenSSL >= 3.5 / OQS-compiled "
            "tooling (X25519MLKEM768 / NamedGroup 4588)."
        ),
        scan_error_category="coverage_gap",
        service_detail="pqc-hybrid-detected|advisory=openssl-too-old",
    )
    fields.update(overrides)
    return CryptoEndpoint(**fields)


def _unanswered_email_row(label: str, port: int, blocker: str) -> CryptoEndpoint:
    return CryptoEndpoint(
        host="mail.example", port=port, protocol=label,
        tls_version=None, cipher_suite=None,
        cert_pubkey_alg=None, cert_pubkey_size=None, cert_sig_alg=None,
        cert_subject=None, cert_issuer=None,
        tls_blocker_reason=blocker,
    )


# --------------------------------------------------------------------------- #
# ADVISORY / CLOSED                                                            #
# --------------------------------------------------------------------------- #

def test_tls_plus_advisory_on_one_port_yields_one_protocol_component():
    refs = _refs([
        _tls_endpoint(host="h.example", port=443, protocol="TLS"),
        _advisory_row(),
    ])
    proto = [r for r in refs if r == "crypto/protocol/tls/h.example:443"]
    assert len(proto) == 1, refs
    certs = [r for r in refs if r == "crypto/certificate/h.example:443"]
    assert len(certs) == 1, refs


def test_advisory_row_alone_yields_no_component():
    assert _refs([_advisory_row()]) == []


def test_closed_row_yields_no_component():
    row = _tls_endpoint(host="h.example", port=8443, protocol="CLOSED")
    assert _refs([row]) == []


def test_advisory_row_with_crypto_fields_registers_no_algorithm_or_certificate():
    row = _advisory_row(
        cipher_suite="TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384",
        cert_pubkey_alg="RSA", cert_pubkey_size=2048,
        cert_sig_alg="sha256WithRSAEncryption",
        cert_subject="CN=h.example", cert_issuer="CN=h.example",
    )
    refs = _refs([row])
    assert not [r for r in refs if r.startswith("crypto/algorithm/")], refs
    assert not [r for r in refs if r.startswith("crypto/certificate/")], refs
    assert refs == []


# --------------------------------------------------------------------------- #
# Unanswered email probes                                                      #
# --------------------------------------------------------------------------- #

def test_refused_smtp_starttls_probe_yields_no_component():
    row = _unanswered_email_row("SMTP-STARTTLS", 25, "CONNECTION_REFUSED")
    assert _refs([row]) == []


def test_timed_out_imap_starttls_probe_yields_no_component():
    row = _unanswered_email_row("IMAP-STARTTLS", 143, "TIMEOUT")
    assert _refs([row]) == []


def test_answered_smtp_starttls_row_still_yields_one_protocol_component():
    row = _tls_endpoint(host="mail.example", port=587, protocol="SMTP-STARTTLS",
                        tls_version="TLSv1.2")
    refs = _refs([row])
    proto = [r for r in refs if r.startswith("crypto/protocol/tls/mail.example:587")]
    assert proto == ["crypto/protocol/tls/mail.example:587"], refs
    assert "crypto/certificate/mail.example:587" in refs


# --------------------------------------------------------------------------- #
# D-27: HTTP / UNKNOWN unchanged (pinned literals captured at 7f25b459)        #
# --------------------------------------------------------------------------- #

_FULL_ROW_REFS_8080 = sorted([
    "crypto/algorithm/aes-256-gcm",
    "crypto/algorithm/rsa",
    "crypto/algorithm/rsa-2048",
    "crypto/algorithm/sha-384",
    "crypto/algorithm/sha256withrsaencryption",
    "crypto/algorithm/x25519",
    "crypto/certificate/h.example:8080",
    "crypto/protocol/tls/h.example:8080",
])


def test_http_rows_unchanged():
    full = _tls_endpoint(host="h.example", port=8080, protocol="HTTP")
    bare = CryptoEndpoint(host="h.example", port=8081, protocol="HTTP")
    assert sorted(_refs([full])) == _FULL_ROW_REFS_8080
    assert _refs([bare]) == ["crypto/protocol/tls/h.example:8081"]


def test_unknown_rows_unchanged():
    full = _tls_endpoint(host="h.example", port=8080, protocol="UNKNOWN")
    bare = CryptoEndpoint(host="h.example", port=8081, protocol="UNKNOWN")
    assert sorted(_refs([full])) == _FULL_ROW_REFS_8080
    assert _refs([bare]) == ["crypto/protocol/tls/h.example:8081"]


# --------------------------------------------------------------------------- #
# Public alias (D-26: reuse the predicate, never copy it)                      #
# --------------------------------------------------------------------------- #

def test_public_is_unanswered_email_probe_alias():
    from quirk.intelligence import evidence

    assert hasattr(evidence, "is_unanswered_email_probe"), (
        "quirk.intelligence.evidence must export is_unanswered_email_probe"
    )
    assert evidence.is_unanswered_email_probe is evidence._is_unanswered_email_probe
