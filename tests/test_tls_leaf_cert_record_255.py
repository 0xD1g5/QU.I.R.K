"""Phase 255 CLASS-03: one never-raise leaf-certificate recorder for both TLS paths.

``quirk.scanner.tls_scanner._record_leaf_cert(ep, cert)`` replaces the two
duplicated certificate blocks (sslyze path and stdlib-ssl fallback). These tests
pin what it records for certificates the ``cryptography`` package cannot fully
describe:

* ML-DSA-44/65/87 and SLH-DSA-SHA2-128s leaves (committed PEMs under
  ``tests/fixtures/pqc_certs/``, generated with OpenSSL >= 3.5; see the README
  there). The key and signature names come from the AlgorithmIdentifier OID
  (D-13/D-14), and the SPKI fingerprint from a DER walk of the TBS bytes when
  ``public_bytes()`` cannot serialise the key (D-15).
* MD2- and MD4-signed RSA leaves, built here by rewriting the signature OID of a
  SHA-256 certificate (OpenSSL 3+ cannot sign with MD2/MD4). They must record
  ``md2``/``md4`` and raise the weak-signature-hash finding, not a scan error.
* Ed25519/Ed448 leaves, whose signature has no separate hash: the record is the
  algorithm name, never the literal ``"unknown"``.

A-02: the installed ``cryptography`` decides what ``public_key()`` does with a
PQC key (46 raises ``ValueError``; 50 returns an ML-DSA key class QU.I.R.K. does
not recognise, but still raises for SLH-DSA). The tests never assume either
behaviour. They wrap the real certificate and simulate both lines, and they also
run the unwrapped certificate on whatever library is installed.
"""
from __future__ import annotations

import ast
import datetime
import hashlib
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from cryptography import x509
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ed448, ed25519, rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from cryptography.x509.oid import NameOID

from quirk.models import CryptoEndpoint
from quirk.scanner import tls_scanner as ts

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "tests" / "fixtures" / "pqc_certs"
EXPECTED = json.loads((FIXTURES / "expected.json").read_text(encoding="utf-8"))

# fixture file -> the parameter-set name D-13 records for key and signature
PQC_FIXTURES = {
    "ml-dsa-44.pem": "ML-DSA-44",
    "ml-dsa-65.pem": "ML-DSA-65",
    "ml-dsa-87.pem": "ML-DSA-87",
    "slh-dsa-sha2-128s.pem": "SLH-DSA-SHA2-128s",
}

# sha256WithRSAEncryption AlgorithmIdentifier OID (tag, length, content)
_SHA256_RSA_OID_TLV = bytes.fromhex("06092a864886f70d01010b")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _load_fixture(name: str) -> x509.Certificate:
    return x509.load_pem_x509_certificate((FIXTURES / name).read_bytes())


class _Unrecognised:
    """Stand-in for a public-key object QU.I.R.K. has no class check for
    (cryptography 50's ML-DSA key classes)."""


def _wrap(cert, *, key_raises: bool):
    """Simulate one dependency line over a real certificate (A-02).

    key_raises=True: cryptography 46 (and SLH-DSA on 50): public_key() raises
    and signature_hash_algorithm raises UnsupportedAlgorithm.
    key_raises=False: cryptography 50 on ML-DSA: public_key() returns an object
    QU.I.R.K. does not recognise and signature_hash_algorithm is None.
    """

    class W:
        def __getattr__(self, n):
            return getattr(cert, n)

        def public_key(self):
            if key_raises:
                raise ValueError("Unknown key type")
            return _Unrecognised()

        @property
        def signature_hash_algorithm(self):
            if key_raises:
                raise UnsupportedAlgorithm("Signature algorithm OID not recognized")
            return None

    return W()


class _RaisingEverything:
    """A leaf whose every risky read raises; the safe fields still answer."""

    def __init__(self, cert):
        self._cert = cert

    def __getattr__(self, n):
        return getattr(self._cert, n)

    def public_key(self):
        raise ValueError("Unknown key type")

    @property
    def signature_hash_algorithm(self):
        raise UnsupportedAlgorithm("nope")

    @property
    def signature_algorithm_oid(self):
        raise ValueError("bad sig oid")

    @property
    def public_key_algorithm_oid(self):
        raise ValueError("bad key oid")

    @property
    def tbs_certificate_bytes(self):
        raise ValueError("bad tbs")


def _name(cn: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def _rsa_cert(issuer_cn: str = "quirk-test-ca", subject_cn: str = "quirk-test-leaf"):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.datetime.now(datetime.timezone.utc)
    return (
        x509.CertificateBuilder()
        .subject_name(_name(subject_cn))
        .issuer_name(_name(issuer_cn))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=365))
        .sign(key, hashes.SHA256())
    )


def make_md_signed_rsa_cert(last_byte: int) -> x509.Certificate:
    """An RSA-2048 leaf whose signatureAlgorithm OIDs read md2 (0x02) or md4
    (0x03) WithRSAEncryption (D-17).

    Built as a SHA-256 certificate, then both copies of the AlgorithmIdentifier
    OID (TBS signature and outer signatureAlgorithm) are rewritten in place. The
    signature no longer verifies; the scanner never verifies it. Issuer and
    subject differ, so the weak-hash finding is the HIGH (CA-issued) one.
    """
    der = _rsa_cert().public_bytes(Encoding.DER)
    assert der.count(_SHA256_RSA_OID_TLV) == 2, "expected tbs + outer AlgorithmIdentifier"
    rewritten = der.replace(_SHA256_RSA_OID_TLV, _SHA256_RSA_OID_TLV[:-1] + bytes([last_byte]))
    return x509.load_der_x509_certificate(rewritten)


def _self_signed(private_key, cn: str):
    now = datetime.datetime.now(datetime.timezone.utc)
    return (
        x509.CertificateBuilder()
        .subject_name(_name(cn))
        .issuer_name(_name(cn))
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=365))
        .sign(private_key, None)
    )


def _ep(**kw) -> CryptoEndpoint:
    base = dict(host="198.51.100.7", port=443, protocol="TLS")
    base.update(kw)
    return CryptoEndpoint(**base)


def _record(cert) -> CryptoEndpoint:
    ep = _ep()
    ts._record_leaf_cert(ep, cert)
    return ep


def _assert_pqc_record(ep, fixture: str, name: str) -> None:
    exp = EXPECTED[fixture]
    assert ep.cert_pubkey_alg == name
    assert ep.cert_pubkey_size is None
    assert ep.cert_sig_alg == name
    assert ep.cert_not_after == datetime.datetime.fromisoformat(exp["not_after"])
    assert ep.cert_not_before == datetime.datetime.fromisoformat(exp["not_before"])
    assert ep.cert_not_after.tzinfo is None and ep.cert_not_before.tzinfo is None
    stem = fixture[: -len(".pem")]
    assert ep.cert_subject == f"CN=quirk-test-{stem}"
    assert ep.cert_issuer == f"CN=quirk-test-{stem}"
    assert ep.cert_spki_fingerprint == exp["spki_sha256"]
    assert ep.scan_error is None


# ---------------------------------------------------------------------------
# PQC leaves (D-13, D-14, D-15; A-02)
# ---------------------------------------------------------------------------

def test_fixture_oids_match_the_recorded_names():
    """expected.json (OpenSSL-derived) and the name table agree on the OIDs."""
    arc = "2.16.840.1.101.3.4.3."
    want = {"ml-dsa-44.pem": "17", "ml-dsa-65.pem": "18", "ml-dsa-87.pem": "19",
            "slh-dsa-sha2-128s.pem": "20"}
    for fixture, suffix in want.items():
        assert EXPECTED[fixture]["key_oid"] == arc + suffix
        assert EXPECTED[fixture]["sig_oid"] == arc + suffix


@pytest.mark.parametrize("key_raises", [True, False], ids=["crypto46-raises", "crypto50-unrecognised"])
@pytest.mark.parametrize("fixture", sorted(PQC_FIXTURES))
def test_pqc_leaf_recorded_on_both_dependency_lines(fixture, key_raises):
    cert = _wrap(_load_fixture(fixture), key_raises=key_raises)
    ep = _record(cert)
    _assert_pqc_record(ep, fixture, PQC_FIXTURES[fixture])


@pytest.mark.parametrize("fixture", sorted(PQC_FIXTURES))
def test_pqc_leaf_recorded_on_installed_library(fixture):
    """Whatever the installed cryptography does with the key, the record is the same."""
    ep = _record(_load_fixture(fixture))
    _assert_pqc_record(ep, fixture, PQC_FIXTURES[fixture])


def test_unknown_key_oid_stays_unknown():
    """D-13: an OID not in the table is never guessed."""
    real = _load_fixture("ml-dsa-65.pem")

    class W:
        def __getattr__(self, n):
            return getattr(real, n)

        def public_key(self):
            raise ValueError("Unknown key type")

        @property
        def public_key_algorithm_oid(self):
            return x509.ObjectIdentifier("1.3.6.1.4.1.55555.1.2")

    ep = _record(W())
    assert (ep.cert_pubkey_alg, ep.cert_pubkey_size) == ("Unknown", None)
    assert ep.scan_error is None


def test_unknown_signature_oid_records_dotted_string():
    """D-14: a signature OID nobody can name records its dotted string."""
    real = _load_fixture("ml-dsa-65.pem")

    class W:
        def __getattr__(self, n):
            return getattr(real, n)

        @property
        def signature_hash_algorithm(self):
            raise UnsupportedAlgorithm("Signature algorithm OID not recognized")

        @property
        def signature_algorithm_oid(self):
            return x509.ObjectIdentifier("1.3.6.1.4.1.55555.1.1")

    ep = _record(W())
    assert ep.cert_sig_alg == "1.3.6.1.4.1.55555.1.1"
    assert ep.scan_error is None


def test_every_risky_read_raising_still_records_safe_fields():
    """D-12: each risky read is guarded on its own; the helper never raises."""
    fixture = "ml-dsa-65.pem"
    ep = _record(_RaisingEverything(_load_fixture(fixture)))
    exp = EXPECTED[fixture]
    assert ep.cert_subject == "CN=quirk-test-ml-dsa-65"
    assert ep.cert_issuer == "CN=quirk-test-ml-dsa-65"
    assert ep.cert_not_after == datetime.datetime.fromisoformat(exp["not_after"])
    assert ep.cert_not_before == datetime.datetime.fromisoformat(exp["not_before"])
    assert (ep.cert_pubkey_alg, ep.cert_pubkey_size) == ("Unknown", None)
    assert ep.cert_sig_alg != "unknown"
    assert ep.cert_spki_fingerprint is None
    assert ep.scan_error is None


# ---------------------------------------------------------------------------
# MD2 / MD4 (D-14, D-17)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("last_byte,expected", [(0x02, "md2"), (0x03, "md4")])
def test_md2_md4_leaf_records_hash_and_never_raises(last_byte, expected):
    from quirk.engine.findings_evaluator import derive_report_findings

    cert = make_md_signed_rsa_cert(last_byte)
    ep = _record(cert)
    assert ep.cert_sig_alg == expected
    assert (ep.cert_pubkey_alg, ep.cert_pubkey_size) == ("RSA", 2048)
    assert ep.cert_spki_fingerprint == hashlib.sha256(
        cert.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    ).hexdigest()
    assert ep.scan_error is None

    ep.tls_version = "TLSv1.3"
    findings = derive_report_findings([ep])
    weak = [f for f in findings if f.get("title") == "TLS certificate uses a weak signature hash"]
    assert [f.get("severity") for f in weak] == ["HIGH"]
    assert ep.scan_error is None


# ---------------------------------------------------------------------------
# EdDSA (D-14: never the literal "unknown")
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "factory,expected_alg,expected_size",
    [(ed25519.Ed25519PrivateKey.generate, "Ed25519", 256),
     (ed448.Ed448PrivateKey.generate, "Ed448", 456)],
    ids=["Ed25519", "Ed448"],
)
def test_eddsa_leaf_signature_named(factory, expected_alg, expected_size):
    ep = _record(_self_signed(factory(), "quirk-test-eddsa"))
    assert ep.cert_sig_alg == expected_alg
    assert (ep.cert_pubkey_alg, ep.cert_pubkey_size) == (expected_alg, expected_size)
    assert ep.scan_error is None


# ---------------------------------------------------------------------------
# MagicMock leaves (existing sslyze tests) never leak a mock repr
# ---------------------------------------------------------------------------

def test_magicmock_leaf_records_no_mock_repr():
    from cryptography.hazmat.primitives.asymmetric import rsa as _rsa_module

    leaf = MagicMock()
    leaf.subject.rfc4514_string.return_value = "CN=example.com"
    leaf.issuer.rfc4514_string.return_value = "CN=Test CA"
    sig = MagicMock()
    sig.name = "sha256"
    leaf.signature_hash_algorithm = sig
    pubkey = MagicMock(spec=_rsa_module.RSAPublicKey)
    pubkey.key_size = 2048
    leaf.public_key.return_value = pubkey
    leaf.not_valid_before_utc = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
    leaf.not_valid_after_utc = datetime.datetime(2027, 1, 1, tzinfo=datetime.timezone.utc)
    ext = MagicMock()
    ext.value.get_values_for_type.return_value = []
    leaf.extensions.get_extension_for_class.return_value = ext

    ep = _record(leaf)
    assert ep.cert_sig_alg == "sha256"
    assert (ep.cert_pubkey_alg, ep.cert_pubkey_size) == ("RSA", 2048)
    for col in ("cert_subject", "cert_issuer", "cert_sans", "cert_sig_alg",
                "cert_pubkey_alg", "cert_spki_fingerprint", "cert_eku_oids"):
        assert "MagicMock" not in repr(getattr(ep, col)), col
    assert ep.scan_error is None


def test_magicmock_leaf_with_no_hash_records_no_mock_repr():
    """A MagicMock leaf whose hash is None must not record the auto-vivified
    signature_algorithm_oid.dotted_string."""
    leaf = MagicMock()
    leaf.subject.rfc4514_string.return_value = "CN=example.com"
    leaf.issuer.rfc4514_string.return_value = "CN=Test CA"
    leaf.signature_hash_algorithm = None
    leaf.public_key.side_effect = ValueError("Unknown key type")
    leaf.not_valid_before_utc = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
    leaf.not_valid_after_utc = datetime.datetime(2027, 1, 1, tzinfo=datetime.timezone.utc)

    ep = _record(leaf)
    for col in ("cert_sig_alg", "cert_pubkey_alg", "cert_spki_fingerprint"):
        assert "MagicMock" not in repr(getattr(ep, col)), col
    assert (ep.cert_pubkey_alg, ep.cert_pubkey_size) == ("Unknown", None)
    assert ep.cert_sig_alg != "unknown"
    assert ep.scan_error is None


# ---------------------------------------------------------------------------
# SPKI DER walker (D-15, T-255-13)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "bad",
    [b"", b"\x30\x84\xff\xff\xff\xff", b"\x1f\x01\x00", b"\x30\x85\x01\x02\x03\x04\x05\x00",
     b"\x30\x03\x02\x01", MagicMock(), None, "30820100"],
    ids=["empty", "oversized-length", "high-tag", "length-over-4-bytes", "truncated",
         "magicmock", "none", "str"],
)
def test_spki_walker_rejects_malformed_input(bad):
    assert ts._spki_der_from_tbs(bad) is None


def test_spki_walker_rejects_truncated_real_tbs():
    tbs = _load_fixture("ml-dsa-65.pem").tbs_certificate_bytes
    for cut in (1, 10, 100, len(tbs) // 2, len(tbs) - 1):
        assert ts._spki_der_from_tbs(tbs[:cut]) is None


def test_spki_walker_matches_public_bytes_for_rsa():
    cert = _rsa_cert()
    want = cert.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    got = ts._spki_der_from_tbs(cert.tbs_certificate_bytes)
    assert got == want
    assert hashlib.sha256(got).hexdigest() == hashlib.sha256(want).hexdigest()


@pytest.mark.parametrize("fixture", sorted(PQC_FIXTURES))
def test_spki_walker_matches_openssl_for_pqc(fixture):
    got = ts._spki_der_from_tbs(_load_fixture(fixture).tbs_certificate_bytes)
    assert hashlib.sha256(got).hexdigest() == EXPECTED[fixture]["spki_sha256"]


# ---------------------------------------------------------------------------
# Evidence and score credit (D-16)
# ---------------------------------------------------------------------------

def test_ml_dsa_leaf_earns_pqc_certificate_credit():
    from quirk.intelligence.evidence import build_evidence_summary
    from quirk.intelligence.scoring import compute_readiness_score

    ep = _ep(tls_version="TLSv1.3", cipher_suite="TLS_AES_256_GCM_SHA384")
    ts._record_leaf_cert(ep, _wrap(_load_fixture("ml-dsa-65.pem"), key_raises=True))
    assert ep.scan_error is None
    assert isinstance(ep.cert_not_after, datetime.datetime)

    evidence = build_evidence_summary([ep])
    assert evidence["cert_key_type_counts"]["PQC"] == 1

    score = compute_readiness_score(evidence)
    reasons = [d["reason"] for d in score["drivers"]]
    assert "Post-quantum key exchange or certificate key" in reasons
    assert "Certificate key types undetermined" not in reasons


# ---------------------------------------------------------------------------
# Source shape (D-12)
# ---------------------------------------------------------------------------

_ALLOWED_RISKY_READERS = {"_record_leaf_cert", "_leaf_key_info", "_leaf_sig_alg", "_spki_sha256"}


def _scanner_tree():
    path = REPO / "quirk" / "scanner" / "tls_scanner.py"
    return path.read_text(encoding="utf-8"), ast.parse(path.read_text(encoding="utf-8"))


def test_public_key_and_hash_read_only_inside_the_helper():
    _, tree = _scanner_tree()
    offenders = []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for node in ast.walk(fn):
            if isinstance(node, ast.Attribute) and node.attr in (
                "public_key", "signature_hash_algorithm"
            ):
                if fn.name not in _ALLOWED_RISKY_READERS:
                    offenders.append((fn.name, node.attr, node.lineno))
    # ast.walk(fn) also descends into nested defs, so a read inside a closure
    # of a non-helper function is reported against that outer function too.
    assert not offenders, offenders


def test_both_paths_call_the_helper_and_unknown_literal_is_gone():
    src, tree = _scanner_tree()
    assert "_record_leaf_cert(ep, leaf)" in src
    assert "_record_leaf_cert(ep, cert)" in src
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Attribute) and t.attr == "cert_sig_alg" for t in node.targets
        ):
            for sub in ast.walk(node.value):
                assert not (isinstance(sub, ast.Constant) and sub.value == "unknown"), node.lineno


# ---------------------------------------------------------------------------
# scan_one merge gate (RESEARCH Sites C)
# ---------------------------------------------------------------------------

def test_merge_gate_keeps_sslyze_pqc_name(monkeypatch):
    """With size None for a PQC key the merge copy fires; it must not replace a
    named sslyze algorithm with the fallback's "Unknown"."""
    sslyze_ep = _ep(cert_pubkey_alg="ML-DSA-65", cert_pubkey_size=None,
                    cert_subject="CN=x", cert_not_after=None)
    fb_ep = _ep(cert_pubkey_alg="Unknown", cert_pubkey_size=None,
                cert_subject="CN=x", cert_not_after=datetime.datetime(2030, 1, 1))
    monkeypatch.setattr(ts, "SSLYZE_AVAILABLE", True)
    monkeypatch.setattr(ts, "_scan_one_sslyze", lambda *a, **k: sslyze_ep)
    monkeypatch.setattr(ts, "_scan_one_fallback", lambda *a, **k: fb_ep)
    ep = ts.scan_one("198.51.100.7", 443, 5, True)
    assert ep.cert_pubkey_alg == "ML-DSA-65"
    assert ep.cert_not_after == datetime.datetime(2030, 1, 1)


def test_merge_gate_never_pairs_pqc_name_with_fallback_size(monkeypatch):
    """Code review WR-02: a dual-certificate server can serve the fallback
    handshake an RSA leaf while sslyze saw the ML-DSA leaf. The algorithm and
    size are merged as one pair, so the row never reads ML-DSA-65 / 2048."""
    sslyze_ep = _ep(cert_pubkey_alg="ML-DSA-65", cert_pubkey_size=None,
                    cert_subject="CN=x", cert_not_after=None)
    fb_ep = _ep(cert_pubkey_alg="RSA", cert_pubkey_size=2048,
                cert_subject="CN=x", cert_not_after=datetime.datetime(2030, 1, 1))
    monkeypatch.setattr(ts, "SSLYZE_AVAILABLE", True)
    monkeypatch.setattr(ts, "_scan_one_sslyze", lambda *a, **k: sslyze_ep)
    monkeypatch.setattr(ts, "_scan_one_fallback", lambda *a, **k: fb_ep)
    ep = ts.scan_one("198.51.100.7", 443, 5, True)
    assert (ep.cert_pubkey_alg, ep.cert_pubkey_size) == ("ML-DSA-65", None)


@pytest.mark.parametrize("sslyze_alg", [None, "", "Unknown"])
def test_merge_gate_takes_fallback_pair_when_sslyze_alg_unknown(monkeypatch, sslyze_alg):
    sslyze_ep = _ep(cert_pubkey_alg=sslyze_alg, cert_pubkey_size=None,
                    cert_subject="CN=x", cert_not_after=None)
    fb_ep = _ep(cert_pubkey_alg="RSA", cert_pubkey_size=2048,
                cert_subject="CN=x", cert_not_after=datetime.datetime(2030, 1, 1))
    monkeypatch.setattr(ts, "SSLYZE_AVAILABLE", True)
    monkeypatch.setattr(ts, "_scan_one_sslyze", lambda *a, **k: sslyze_ep)
    monkeypatch.setattr(ts, "_scan_one_fallback", lambda *a, **k: fb_ep)
    ep = ts.scan_one("198.51.100.7", 443, 5, True)
    assert (ep.cert_pubkey_alg, ep.cert_pubkey_size) == ("RSA", 2048)
