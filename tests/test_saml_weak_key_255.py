"""Phase 255 CLASS-02 (D-06..D-10): SAML weak-key judgement by key family.

An ECDSA P-256 SAML IdP certificate used to raise CRITICAL "Weak SAML
signing certificate: ECDSA-256" because the evaluator tested ``size < 2048``
for every algorithm, and ``evidence.saml_weak_signing_count`` counted it,
capping the readiness score. One shared predicate
(``quirk.util.weak_crypto.is_weak_saml_key``) now judges RSA keys against
2048 bits and EC keys against 256 bits, for the finding and the counter.

Emitted recommendations are asserted against ``REMEDIATION_CATALOG`` because
``_build_finding`` replaces the caller literal with the catalog entry for
CRITICAL/HIGH/MEDIUM findings whose class it recognises.
"""
from __future__ import annotations

import base64
import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from quirk.engine.findings_evaluator import evaluate_identity_endpoints
from quirk.reports.content_model import REMEDIATION_CATALOG

REPO = Path(__file__).resolve().parent.parent


def _saml(alg, size, use="signing", serial=None, host="idp", port=443):
    sd = f"https://idp.example.com|use={use}"
    if serial is not None:
        sd += f"|serial={serial}"
    return SimpleNamespace(
        protocol="SAML", host=host, port=port, cert_pubkey_alg=alg,
        cert_pubkey_size=size, service_detail=sd,
    )


def _weak_saml(findings):
    return [f for f in findings if f["title"].startswith("Weak SAML")]


# ---------------------------------------------------------------------------
# D-06: the shared predicate
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "alg,size,expected",
    [
        ("RSA", 1024, True),
        ("RSA", 2048, False),
        ("RSA-PSS", 1024, True),
        ("ECDSA", 224, True),
        ("EC", 192, True),
        ("ECDSA", 256, False),
        ("ECDSA", 384, False),
        ("ECDSA", 521, False),
        ("Ed25519", 256, False),
        ("Ed448", 456, False),
        ("UNKNOWN", 1024, False),
        (None, 1024, False),
        ("ECDSA", True, False),
        ("ECDSA", 0, False),
        ("ecdsa", 224, True),
    ],
)
def test_is_weak_saml_key(alg, size, expected):
    from quirk.util.weak_crypto import is_weak_saml_key

    assert is_weak_saml_key(alg, size) is expected


# ---------------------------------------------------------------------------
# D-07: the evaluator
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("size", [256, 384, 521])
@pytest.mark.parametrize("use", ["signing", "encryption"])
def test_standard_ec_curve_saml_key_yields_no_weak_finding(size, use):
    assert _weak_saml(evaluate_identity_endpoints([_saml("ECDSA", size, use)])) == []


@pytest.mark.parametrize("use", ["signing", "encryption"])
def test_ecdsa_224_saml_key_is_high(use):
    findings = evaluate_identity_endpoints([_saml("ECDSA", 224, use)])
    assert len(findings) == 1, findings
    (f,) = findings
    assert f["severity"] == "HIGH"
    assert f["title"] == f"Weak SAML {use} certificate: ECDSA-224"
    assert "P-256" in f["description"]
    assert "RSA" not in f["description"]
    assert f["recommendation"] == REMEDIATION_CATALOG["ECDSA"]
    assert f["quantum_vulnerable"] is True


def test_rsa_1024_saml_key_stays_critical():
    findings = evaluate_identity_endpoints([_saml("RSA", 1024)])
    assert len(findings) == 1, findings
    (f,) = findings
    assert f["severity"] == "CRITICAL"
    assert f["title"] == "Weak SAML signing certificate: RSA-1024"
    assert f["description"] == (
        "SAML signing certificate uses 1024-bit RSA key, below the 2048-bit minimum for RSA."
    )
    assert f["recommendation"] == REMEDIATION_CATALOG["RSA"]
    assert f["compliance"], f


@pytest.mark.parametrize("alg,size", [("RSA", 1024), ("ECDSA", 224)])
def test_same_serial_rows_dedupe_to_one_finding(alg, size):
    rows = [
        _saml(alg, size, "signing", serial="ABC"),
        _saml(alg, size, "encryption", serial="ABC"),
    ]
    assert len(_weak_saml(evaluate_identity_endpoints(rows))) == 1


@pytest.mark.parametrize("alg,size", [("Ed25519", 256), ("Ed448", 456)])
def test_eddsa_saml_key_yields_no_finding(alg, size):
    assert evaluate_identity_endpoints([_saml(alg, size)]) == []


# ---------------------------------------------------------------------------
# D-08: the evidence counter shares the predicate
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "alg,size,expected",
    [("ECDSA", 256, 0), ("RSA", 1024, 1), ("ECDSA", 224, 1), ("Ed25519", 256, 0)],
)
def test_saml_weak_signing_count_follows_predicate(alg, size, expected):
    from quirk.intelligence.evidence import build_evidence_summary

    summary = build_evidence_summary([_saml(alg, size)], [])
    assert summary["saml_weak_signing_count"] == expected


def test_saml_sha1_leg_still_counts():
    from quirk.intelligence.evidence import build_evidence_summary

    summary = build_evidence_summary([_saml("SHA1", None)], [])
    assert summary["saml_weak_signing_count"] == 1


# ---------------------------------------------------------------------------
# D-09: the SAML parser names EdDSA keys
# ---------------------------------------------------------------------------

def _cert_b64(key, sign_alg):
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    from cryptography.x509.oid import NameOID

    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "idp-255")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=365))
        .sign(key, sign_alg)
    )
    return base64.b64encode(cert.public_bytes(serialization.Encoding.DER)).decode()


def test_parse_cert_element_names_ed25519():
    from cryptography.hazmat.primitives.asymmetric import ed25519
    from quirk.scanner.saml_scanner import _parse_cert_element

    parsed = _parse_cert_element(_cert_b64(ed25519.Ed25519PrivateKey.generate(), None))
    assert parsed is not None
    assert (parsed["key_alg"], parsed["key_bits"]) == ("Ed25519", 256)


def test_parse_cert_element_names_ed448():
    from cryptography.hazmat.primitives.asymmetric import ed448
    from quirk.scanner.saml_scanner import _parse_cert_element

    parsed = _parse_cert_element(_cert_b64(ed448.Ed448PrivateKey.generate(), None))
    assert parsed is not None
    assert (parsed["key_alg"], parsed["key_bits"]) == ("Ed448", 456)


def test_parse_cert_element_ecdsa_p256_unchanged():
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from quirk.scanner.saml_scanner import _parse_cert_element

    key = ec.generate_private_key(ec.SECP256R1())
    parsed = _parse_cert_element(_cert_b64(key, hashes.SHA256()))
    assert parsed is not None
    assert (parsed["key_alg"], parsed["key_bits"]) == ("ECDSA", 256)


# ---------------------------------------------------------------------------
# D-10: the OIDC RS-family recommendation text
# ---------------------------------------------------------------------------

def test_oidc_rs256_finding_unchanged_on_emission():
    findings = evaluate_identity_endpoints([_saml("RS256", None)])
    assert len(findings) == 1, findings
    (f,) = findings
    assert f["severity"] == "HIGH"
    assert f["recommendation"] == REMEDIATION_CATALOG["RSA"]


def test_oidc_recommendation_literal_no_longer_calls_ecdsa_pqc():
    src = (REPO / "quirk" / "engine" / "findings_evaluator.py").read_text(encoding="utf-8")
    assert "per NIST PQC roadmap recommendations" not in src
    assert "still quantum-vulnerable" in src


# ---------------------------------------------------------------------------
# Dashboard parity: routes/scan.py::_derive_identity_findings
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "alg,size",
    [("ECDSA", 256), ("ECDSA", 224), ("RSA", 1024)],
)
def test_dashboard_identity_matches_report(alg, size):
    from quirk.dashboard.api.routes.scan import _derive_identity_findings

    row = _saml(alg, size, serial="AB12")
    report = sorted((f["title"], f["severity"]) for f in evaluate_identity_endpoints([row]))
    dash = sorted((f.title, f.severity) for f in _derive_identity_findings([row]))
    assert dash == report
    if (alg, size) == ("ECDSA", 256):
        assert dash == []
    elif (alg, size) == ("ECDSA", 224):
        assert dash == [("Weak SAML signing certificate: ECDSA-224", "HIGH")]
    else:
        assert dash == [("Weak SAML signing certificate: RSA-1024", "CRITICAL")]
