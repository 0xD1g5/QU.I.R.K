"""Phase 277-02 (DETECT-18): an RSA-PSS leaf key is named RSA-PSS and loses nothing.

Before this phase the key helper reported ``("RSA", size)`` for a certificate whose
SubjectPublicKeyInfo algorithm is id-RSASSA-PSS. Naming it truthfully would have
removed the MEDIUM quantum-vulnerable finding (``is_quantum_vulnerable_cert_key``
asks the classifier, which had no RSA-PSS row), broken the CBOM key reference,
turned the FIPS status and PQC deadline into "unknown", and shown a changed key
in Compare. These tests compare an RSA-PSS key with an RSA key of the same size,
computed in the same test, over every consumer, so label and rules cannot drift
apart again.

Certificates come from ``tests/fixtures/rsa_pss_certs`` (public certificates only)
or are generated here in ``tmp_path``. No network except the loopback peer of the
Redis handshake test.
"""
from __future__ import annotations

import copy
import datetime
import json
import uuid
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import dsa, ec, ed25519, rsa
from cryptography.x509.oid import NameOID
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from quirk.cbom.builder import build_cbom
from quirk.cbom.classifier import classify_algorithm, sized_key_name
from quirk.compliance.fips_approved import fips_status
from quirk.dashboard.api.endpoint_diff import changed_endpoint_reasons
from quirk.dashboard.api.finding_derivation import (
    base_finding_key,
    derive_dashboard_finding_items,
    derive_dashboard_scoring_findings,
)
from quirk.dashboard.api.routes.scan import _cert_quantum_safety, _qs_for_alg
from quirk.engine.findings_evaluator import (
    derive_report_findings,
    evaluate_codesign_endpoints,
)
from quirk.intelligence.confidence import compute_confidence
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.scoring import compute_readiness_score
from quirk.intelligence.trends import finding_key as trends_finding_key
from quirk.models import Base, CryptoEndpoint, QRAMMAnswer
from quirk.qramm.evidence_bridge import populate_cvi_suggestions
from quirk.reports.html_renderer import build_algorithm_inventory
from quirk.scanner import tls_scanner as ts
from quirk.scanner.codesign_scanner import scan_codesign_from_tls_endpoints
from quirk.scanner.pqc_deadlines import deadline_for_algorithm
from quirk.ticketing.base import TicketingChannel
from quirk.util.weak_crypto import is_quantum_vulnerable_cert_key
from tests.broker_tls_helpers import TlsPeer, make_rsa_pss_cert
from tests.fixtures.divergence_rows import _fam_host, _tls

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "rsa_pss_certs"
PSS_FILES = {
    1024: "rsa-pss-1024.pem",
    2048: "rsa-pss-2048.pem",
    3072: "rsa-pss-3072.pem",
    4096: "rsa-pss-4096.pem",
}
SIZES = sorted(PSS_FILES)
QV_TITLE = "TLS certificate uses quantum-vulnerable RSA key"
UNDERSIZED_TITLE = "TLS certificate uses undersized RSA key"


def _cert(name: str) -> x509.Certificate:
    return x509.load_pem_x509_certificate((FIXTURES / name).read_bytes())


def _make_cert(key, *, subject: str = "CN=probe", sign_with=None) -> x509.Certificate:
    """A self-signed certificate over ``key``, generated at test time."""
    signer = sign_with or key
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, subject[3:])])
    now = datetime.datetime(2026, 1, 1)
    builder = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now).not_valid_after(now + datetime.timedelta(days=3650))
    )
    algorithm = None if isinstance(signer, ed25519.Ed25519PrivateKey) else hashes.SHA256()
    return builder.sign(signer, algorithm)


# --------------------------------------------------------------------------
# Row builders
# --------------------------------------------------------------------------

_n = [0]


def _row(alg: str, size: int, **kw) -> CryptoEndpoint:
    _n[0] += 1
    return _tls(f"10.277.{_n[0] % 250}.1", cert_pubkey_alg=alg, cert_pubkey_size=size, **kw)


def _pair(size: int, **kw):
    """The same host and port as an RSA row and as an RSA-PSS row."""
    host = f"10.277.{size % 250}.9"
    return (
        _tls(host, cert_pubkey_alg="RSA", cert_pubkey_size=size, **kw),
        _tls(host, cert_pubkey_alg="RSA-PSS", cert_pubkey_size=size, **kw),
    )


def _view_report(f):
    return (
        f["severity"], f["title"], f.get("recommendation"), f.get("quantum_risk"),
        [(c["framework"], c["control"]) for c in f.get("compliance") or []],
        bool(f.get("quantum_vulnerable", False)),
    )


def _view_dash(f):
    return (
        f.severity, f.title, f.remediation, f.quantum_risk,
        [(c.get("framework"), c.get("control")) if isinstance(c, dict)
         else (c.framework, c.control) for c in f.compliance or []],
    )


# --------------------------------------------------------------------------
# D-12: the label comes from the certificate's key OID
# --------------------------------------------------------------------------

@pytest.mark.parametrize("bits", SIZES)
def test_leaf_key_info_names_a_pss_key_rsa_pss(bits):
    assert ts._leaf_key_info(_cert(PSS_FILES[bits])) == ("RSA-PSS", bits)


@pytest.mark.parametrize("bits", SIZES)
def test_record_leaf_cert_stores_rsa_pss_and_size(bits):
    ep = CryptoEndpoint(host="h", port=443, protocol="TLS")
    ts._record_leaf_cert(ep, _cert(PSS_FILES[bits]))
    assert (ep.cert_pubkey_alg, ep.cert_pubkey_size) == ("RSA-PSS", bits)


def test_pss_signature_on_a_plain_rsa_key_stays_rsa():
    cert = _cert("rsa-key-pss-signature-2048.pem")
    assert ts._leaf_key_info(cert) == ("RSA", 2048)
    ep = CryptoEndpoint(host="h", port=443, protocol="TLS")
    ts._record_leaf_cert(ep, cert)
    assert (ep.cert_pubkey_alg, ep.cert_pubkey_size) == ("RSA", 2048)


def test_oid_is_read_from_the_der_when_the_property_is_missing():
    """The lowest supported ``cryptography`` and the newest both have
    ``public_key_algorithm_oid``; a build without it still reads the OID from the
    certificate's own bytes instead of silently keeping the RSA label."""

    class _NoProperty:
        def __init__(self, real):
            self._real = real

        def __getattr__(self, name):
            if name == "public_key_algorithm_oid":
                raise AttributeError(name)
            return getattr(self._real, name)

    pss = _NoProperty(_cert(PSS_FILES[2048]))
    assert ts._leaf_key_info(pss) == ("RSA-PSS", 2048)
    plain = _NoProperty(_cert("rsa-key-pss-signature-2048.pem"))
    assert ts._leaf_key_info(plain) == ("RSA", 2048)


def test_mock_certificate_never_becomes_rsa_pss():
    """T-277-04: only an exact OID string on a real value relabels."""
    leaf = MagicMock()
    leaf.public_key.return_value = _cert(PSS_FILES[2048]).public_key()
    assert ts._leaf_key_info(leaf)[0] == "RSA"


# --------------------------------------------------------------------------
# D-33: the email and broker rows change only RSA -> RSA-PSS
# --------------------------------------------------------------------------

def _expected_today(cert):
    """What the callers stored before this plan: the direct key call's answer."""
    try:
        return ts._pubkey_info(cert.public_key())
    except Exception:
        return (None, None)


def _other_keys():
    """name -> certificate, generated now (no key is kept)."""
    out = {
        "rsa2048": _make_cert(rsa.generate_private_key(65537, 2048)),
        "ecdsa256": _make_cert(ec.generate_private_key(ec.SECP256R1())),
        "ed25519": _make_cert(ed25519.Ed25519PrivateKey.generate()),
        "dsa2048": _make_cert(dsa.generate_private_key(2048)),
        "pss-signed-rsa": _cert("rsa-key-pss-signature-2048.pem"),
    }
    for fx in ("ml-dsa-44.pem", "slh-dsa-sha2-128s.pem"):
        out[fx] = x509.load_pem_x509_certificate(
            (Path(__file__).resolve().parent / "fixtures" / "pqc_certs" / fx).read_bytes()
        )
    return out


_PSS_CERTS = {f"pss{b}": _cert(PSS_FILES[b]) for b in SIZES}


def _all_certs():
    allc = dict(_other_keys())
    allc.update(_PSS_CERTS)
    return allc


def _sslyze_result(cert):
    """A completed sslyze result whose leaf is the real ``cert``."""
    from sslyze import ScanCommandAttemptStatusEnum, ServerScanStatusEnum

    result = MagicMock()
    result.scan_status = ServerScanStatusEnum.COMPLETED
    suite = MagicMock()
    suite.cipher_suite.name = "AES256-SHA"
    attempt = MagicMock()
    attempt.status = ScanCommandAttemptStatusEnum.COMPLETED
    attempt.result.accepted_cipher_suites = [suite]
    result.scan_result.tls_1_2_cipher_suites = attempt
    attempt13 = MagicMock()
    attempt13.status = ScanCommandAttemptStatusEnum.COMPLETED
    attempt13.result.accepted_cipher_suites = []
    result.scan_result.tls_1_3_cipher_suites = attempt13
    deployment = MagicMock()
    deployment.received_certificate_chain = [cert]
    cert_attempt = MagicMock()
    cert_attempt.status = ScanCommandAttemptStatusEnum.COMPLETED
    cert_attempt.result.certificate_deployments = [deployment]
    result.scan_result.certificate_info = cert_attempt
    scanner = MagicMock()
    scanner.queue_scans.return_value = None
    scanner.get_results.return_value = iter([result])
    return MagicMock(return_value=scanner)


def _broker_ep(cert):
    from quirk.scanner.broker_scanner import _scan_one_sslyze_broker

    with patch("quirk.scanner.broker_scanner.SSLYZE_AVAILABLE", True), \
         patch("quirk.scanner.broker_scanner.SslyzeScanner", _sslyze_result(cert)), \
         patch("quirk.scanner.broker_scanner.ServerNetworkConfiguration", MagicMock()), \
         patch("quirk.scanner.broker_scanner.ServerNetworkLocation", MagicMock()), \
         patch("quirk.scanner.broker_scanner.ServerScanRequest", MagicMock()), \
         patch("quirk.scanner.broker_scanner.ScanCommand", MagicMock()):
        return _scan_one_sslyze_broker("broker.example.com", 9093, timeout=5)


def _email_sslyze_ep(cert):
    from quirk.scanner.email_scanner import _scan_one_sslyze_email

    with patch("quirk.scanner.email_scanner.SslyzeScanner", _sslyze_result(cert)), \
         patch("quirk.scanner.email_scanner.ServerNetworkLocation", MagicMock()), \
         patch("quirk.scanner.email_scanner.ServerScanRequest", MagicMock()):
        return _scan_one_sslyze_email("mail.example.com", 25, MagicMock(), timeout=5)


def _email_fallback_ep(cert):
    from quirk.scanner import email_scanner as es
    from cryptography.hazmat.primitives.serialization import Encoding

    der = cert.public_bytes(Encoding.DER)
    with patch.object(es, "_fallback_implicit_tls", return_value=("TLSv1.2", "AES256-SHA", der)):
        return es._scan_one_fallback_email("mail.example.com", 465, "SMTPS", timeout=5)


def _stdlib_peer_ep(cert):
    """The broker stdlib probe (_probe_redis_tls) over a stubbed handshake."""
    from cryptography.hazmat.primitives.serialization import Encoding
    from quirk.scanner import broker_scanner as bs

    ssock = MagicMock()
    ssock.version.return_value = "TLSv1.2"
    ssock.cipher.return_value = ("AES256-SHA", "TLSv1.2", 256)
    ssock.getpeercert.return_value = cert.public_bytes(Encoding.DER)
    ctx = MagicMock()
    ctx.wrap_socket.return_value.__enter__.return_value = ssock
    sock = MagicMock()
    with patch.object(bs.ssl, "create_default_context", return_value=ctx), \
         patch.object(bs.socket, "create_connection") as cc:
        cc.return_value.__enter__.return_value = sock
        return bs._probe_redis_tls("redis.example.com", 6380, timeout=5)


CALLERS = {
    "broker-sslyze": _broker_ep,
    "email-sslyze": _email_sslyze_ep,
    "email-fallback": _email_fallback_ep,
    "broker-redis-stdlib": _stdlib_peer_ep,
}


@pytest.mark.parametrize("caller", sorted(CALLERS))
@pytest.mark.parametrize("name", sorted(_all_certs()))
def test_email_and_broker_rows_change_only_rsa_to_rsa_pss(caller, name):
    cert = _all_certs()[name]
    ep = CALLERS[caller](cert)
    assert ep is not None
    alg, size = _expected_today(cert)
    if name in _PSS_CERTS:
        assert alg == "RSA"  # the old call answers RSA; that is the bug
        alg = "RSA-PSS"
    assert (ep.cert_pubkey_alg, ep.cert_pubkey_size) == (alg, size), (caller, name)


@pytest.mark.parametrize("caller", ["broker-sslyze", "email-sslyze"])
def test_an_unreadable_key_keeps_todays_fallback(caller):
    leaf = MagicMock()
    leaf.public_key.side_effect = ValueError("no key class")
    leaf.public_key_algorithm_oid.dotted_string = "1.2.840.113549.1.1.10"
    ep = CALLERS[caller](leaf)
    assert ep is not None
    assert ep.cert_pubkey_alg is None


def test_redis_handshake_over_loopback_with_a_pss_key_made_now(tmp_path):
    from quirk.scanner.broker_scanner import _probe_redis_tls

    cert, key = make_rsa_pss_cert(tmp_path, 2048)
    with TlsPeer("redis", certfile=cert, keyfile=key) as peer:
        ep = _probe_redis_tls(peer.host, peer.port, timeout=5)
    assert ep is not None and not ep.scan_error, ep and ep.scan_error
    assert (ep.cert_pubkey_alg, ep.cert_pubkey_size) == ("RSA-PSS", 2048)


# --------------------------------------------------------------------------
# D-13/D-14: same findings on both surfaces, same score
# --------------------------------------------------------------------------

@pytest.mark.parametrize("size", SIZES)
def test_findings_equal_rsa_on_both_surfaces(size):
    rsa_row, pss_row = _pair(size)
    assert sorted(map(_view_report, derive_report_findings([pss_row]))) == \
        sorted(map(_view_report, derive_report_findings([rsa_row])))
    assert sorted(map(_view_dash, derive_dashboard_finding_items([pss_row]))) == \
        sorted(map(_view_dash, derive_dashboard_finding_items([rsa_row])))


@pytest.mark.parametrize("size", SIZES)
def test_the_key_finding_is_present_for_rsa_pss(size):
    """The MEDIUM (2048 and up) or the undersized HIGH (1024) must exist."""
    _, pss_row = _pair(size)
    want = UNDERSIZED_TITLE if size < 2048 else QV_TITLE
    sev = "HIGH" if size < 2048 else "MEDIUM"
    for titles in (
        [(f["severity"], f["title"]) for f in derive_report_findings([pss_row])],
        [(f.severity, f.title) for f in derive_dashboard_finding_items([pss_row])],
    ):
        assert (sev, want) in titles


@pytest.mark.parametrize("size", SIZES)
def test_score_confidence_and_key_counts_equal_rsa(size):
    rsa_row, pss_row = _pair(size)

    def measure(row):
        out = []
        for findings in (derive_report_findings([row]),
                         derive_dashboard_scoring_findings([row])):
            ev = build_evidence_summary(endpoints=[row], findings=findings)
            out.append((
                compute_readiness_score(copy.deepcopy(ev))["score"],
                compute_confidence(copy.deepcopy(ev)),
                dict(ev["cert_key_type_counts"]),
            ))
        return out

    assert measure(pss_row) == measure(rsa_row)


def test_predicate_takes_rsa_pss_at_every_size():
    for size in (2048, 3072, 4096, 0, None):
        assert is_quantum_vulnerable_cert_key("RSA-PSS", size) == \
            is_quantum_vulnerable_cert_key("RSA", size)
    assert is_quantum_vulnerable_cert_key("RSA-PSS", 2048) is True
    assert is_quantum_vulnerable_cert_key("RSA-PSS", 1024) is False  # HIGH instead


def test_finding_text_names_rsa_pss_but_keeps_the_rsa_title():
    _, pss_row = _pair(2048)
    f = [x for x in derive_report_findings([pss_row]) if x["title"] == QV_TITLE]
    assert len(f) == 1 and "RSA-PSS" in f[0]["description"]


# --------------------------------------------------------------------------
# D-15: identity
# --------------------------------------------------------------------------

def test_closure_ticket_and_trends_identity_equal_for_a_stored_rsa_row():
    rsa_row, pss_row = _pair(2048)
    for extract, rows in (
        (lambda f: TicketingChannel.compute_fingerprint(f), derive_report_findings),
        (lambda f: TicketingChannel.compute_ticket_fingerprint(f), derive_report_findings),
        (trends_finding_key, derive_report_findings),
    ):
        a = sorted(map(repr, (extract(f) for f in rows([rsa_row]))))
        b = sorted(map(repr, (extract(f) for f in rows([pss_row]))))
        assert a == b and a
    keys_a = sorted(f.finding_key for f in derive_dashboard_finding_items([rsa_row]))
    keys_b = sorted(f.finding_key for f in derive_dashboard_finding_items([pss_row]))
    assert keys_a == keys_b and keys_a
    one = [f for f in derive_report_findings([pss_row]) if f["title"] == QV_TITLE][0]
    assert base_finding_key(one["host"], one["port"], one["title"], None) in keys_b


# --------------------------------------------------------------------------
# D-25: Compare
# --------------------------------------------------------------------------

def test_compare_is_silent_for_rsa_to_rsa_pss_and_still_reports_ecdsa():
    rsa_row, pss_row = _pair(2048)
    ecdsa_row = _tls(rsa_row.host, cert_pubkey_alg="ECDSA", cert_pubkey_size=256)
    assert changed_endpoint_reasons([rsa_row], [pss_row]) == []
    assert changed_endpoint_reasons([pss_row], [rsa_row]) == []
    got = changed_endpoint_reasons([rsa_row], [ecdsa_row])
    assert got and "cert_pubkey_alg changed" in got[0][1]
    got = changed_endpoint_reasons([pss_row], [ecdsa_row])
    assert got and "cert_pubkey_alg changed" in got[0][1]


# --------------------------------------------------------------------------
# D-27: CBOM, FIPS, deadline, labels
# --------------------------------------------------------------------------

def _cbom_refs(rows):
    bom = build_cbom(rows)
    comps = {getattr(c.bom_ref, "value", None): c for c in bom.components}
    certs = [c for c in bom.components
             if c.crypto_properties and c.crypto_properties.certificate_properties]
    return comps, certs


@pytest.mark.parametrize("size", SIZES + [1536, 8192])
def test_cbom_certificate_key_reference_names_an_existing_component(size):
    _, pss_row = _pair(size)
    comps, certs = _cbom_refs([pss_row])
    assert certs
    for c in certs:
        ref = c.crypto_properties.certificate_properties.subject_public_key_ref.value
        assert ref in comps, (ref, sorted(k for k in comps if k))


def _algo_props(comp):
    return {p.name: p.value for p in comp.properties or []}


@pytest.mark.parametrize("size", SIZES)
def test_cbom_fips_level_and_deadline_equal_rsa(size):
    rsa_row, pss_row = _pair(size)
    a_comps, _ = _cbom_refs([rsa_row])
    b_comps, _ = _cbom_refs([pss_row])
    a = [c for k, c in a_comps.items() if k and k.startswith("crypto/algorithm/rsa")]
    b = [c for k, c in b_comps.items() if k and k.startswith("crypto/algorithm/rsa-pss")]
    assert len(a) == 1 and len(b) == 1
    assert _algo_props(b[0])["quirk:fips140-3-status"] == _algo_props(a[0])["quirk:fips140-3-status"]
    pa = a[0].crypto_properties.algorithm_properties
    pb = b[0].crypto_properties.algorithm_properties
    assert pb.nist_quantum_security_level == pa.nist_quantum_security_level == 0
    assert pb.classical_security_level == pa.classical_security_level
    assert str(pb.primitive).lower().endswith("signature")


@pytest.mark.parametrize("size", SIZES + [1536, 2048, 8192])
def test_classifier_rsa_pss_matches_rsa_by_size(size):
    _, la, ca = classify_algorithm(f"RSA-{size}")
    prim, lb, cb = classify_algorithm(f"RSA-PSS-{size}")
    assert (lb, cb) == (la, ca) and lb == 0
    assert str(prim).lower().endswith("signature")
    assert sized_key_name("RSA-PSS", size) == f"RSA-PSS-{size}"


@pytest.mark.parametrize("size", SIZES)
def test_fips_status_equals_rsa(size):
    assert fips_status("RSA-PSS", size) == fips_status("RSA", size)
    assert fips_status(f"RSA-PSS-{size}") == fips_status(f"RSA-{size}")
    assert fips_status("RSA-PSS", size) == ("non-approved" if size < 2048 else "approved")


def test_pqc_deadline_equals_rsa():
    assert deadline_for_algorithm("RSA-PSS") == deadline_for_algorithm("RSA") == "digital_signature"
    assert deadline_for_algorithm("RSA-PSS-2048") == deadline_for_algorithm("RSA-2048")


def test_dashboard_label_and_report_inventory_equal_rsa():
    assert _cert_quantum_safety("RSA-PSS") == _cert_quantum_safety("RSA") == "Vulnerable"
    assert _qs_for_alg("RSA-PSS") == _qs_for_alg("RSA")
    rsa_row, pss_row = _pair(2048)
    a = {r["name"]: r for r in build_algorithm_inventory([rsa_row])}
    b = {r["name"]: r for r in build_algorithm_inventory([pss_row])}
    assert a["RSA-2048"]["nist_level"] == b["RSA-PSS-2048"]["nist_level"] == 0
    assert a["RSA-2048"]["fips_status"] == b["RSA-PSS-2048"]["fips_status"]
    assert a["RSA-2048"]["cmvp_cell"] == b["RSA-PSS-2048"]["cmvp_cell"]


# --------------------------------------------------------------------------
# D-13: code signing reached from a TLS leaf
# --------------------------------------------------------------------------

_CODESIGN_OID = "1.3.6.1.5.5.7.3.3"


def _codesign_rows(alg, size):
    tls = _tls("10.277.200.1", cert_pubkey_alg=alg, cert_pubkey_size=size,
               cert_eku_oids=_CODESIGN_OID, cert_subject="CN=signer")
    return scan_codesign_from_tls_endpoints([tls])


def test_code_signing_weak_rsa_key_keeps_its_high_and_identity():
    a = _codesign_rows("RSA", 1024)
    b = _codesign_rows("RSA-PSS", 1024)
    assert len(a) == len(b) == 1
    assert a[0].severity == b[0].severity == "HIGH"
    assert "weak-rsa-key" in json.loads(b[0].codesign_scan_json)["reasons"]
    fa = evaluate_codesign_endpoints(a)
    fb = evaluate_codesign_endpoints(b)
    assert [(f["severity"], f["title"]) for f in fa] == [(f["severity"], f["title"]) for f in fb]
    assert [TicketingChannel.compute_fingerprint(f) for f in fa] == \
        [TicketingChannel.compute_fingerprint(f) for f in fb]
    assert fb


def test_one_certificate_from_a_file_and_from_tls_is_one_cbom_component():
    """The code-signing file parser says RSA (D-28); TLS says RSA-PSS."""
    not_after = datetime.datetime(2035, 1, 1)
    tls = _tls("10.277.201.1", cert_pubkey_alg="RSA-PSS", cert_pubkey_size=2048,
               cert_subject="CN=signer", cert_not_after=not_after)
    cs = CryptoEndpoint(
        host="10.277.201.1", port=443, protocol="CODE_SIGNING",
        cert_pubkey_alg="RSA", cert_pubkey_size=2048, cert_subject="CN=signer",
        cert_issuer="CN=Real CA", cert_not_after=not_after, cert_sig_alg="sha256",
        service_detail="fingerprint=" + "ab" * 32,
        scanned_at=datetime.datetime(2026, 10, 15, 12, 0, 0),
    )
    _, certs = _cbom_refs([tls, cs])
    assert len(certs) == 1, [c.name for c in certs]
    assert any(p.name == "quirk:code-signing-eku" for p in certs[0].properties or [])


# --------------------------------------------------------------------------
# D-13: QRAMM evidence bridge
# --------------------------------------------------------------------------

def _qramm_answers(algs):
    name = f"t277_{uuid.uuid4().hex}"
    engine = create_engine(f"sqlite:///file:{name}?mode=memory&cache=shared&uri=true",
                           connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    now = datetime.datetime.now(datetime.timezone.utc)
    for i, (alg, size) in enumerate(algs):
        db.add(CryptoEndpoint(host=f"h{i}.example", port=443, protocol="tls", scanned_at=now,
                              tls_version="TLSv1.2", cipher_suite="ECDHE-RSA-AES256-GCM-SHA384",
                              cert_sig_alg="sha256", cert_pubkey_alg=alg, cert_pubkey_size=size))
    for i, practice in enumerate(("1.1", "1.2", "1.3"), start=1):
        db.add(QRAMMAnswer(session_id=1, question_number=i, dimension="CVI",
                           practice_area=practice, answer_value=None))
    db.commit()
    populate_cvi_suggestions(1, db)
    rows = db.query(QRAMMAnswer).filter(QRAMMAnswer.session_id == 1).all()
    out = {r.practice_area: r.suggested_answer for r in rows}
    db.close()
    engine.dispose()
    return out


@pytest.mark.parametrize("estate", [
    [("RSA", 2048)],
    [("RSA", 2048), ("RSA", 4096), ("ECDSA", 256)],
    [("RSA", 2048), ("ECDSA", 256)],
    [("RSA", 2048), ("RSA", 2048), ("RSA", 2048), ("ECDSA", 256)],
    # Five distinct names with two RSA keys: one more distinct name would move
    # practice 1.3 from 3 to 4 (the scale boundary is at 5), so a PSS key that
    # counted under its own name would show here.
    [("RSA", 2048), ("RSA", 4096), ("ECDSA", 256), ("Ed25519", 256), ("Ed448", 456)],
])
def test_qramm_suggestions_equal_when_every_or_one_rsa_key_is_pss(estate):
    base = _qramm_answers(estate)
    all_pss = _qramm_answers([("RSA-PSS" if a == "RSA" else a, s) for a, s in estate])
    assert all_pss == base
    first = next(i for i, (a, _) in enumerate(estate) if a == "RSA")
    one_pss = [("RSA-PSS", s) if i == first else (a, s) for i, (a, s) in enumerate(estate)]
    assert _qramm_answers(one_pss) == base
