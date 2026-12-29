"""Phase 279-02 (DASH-19, D-08, D-18, D-19): every finding carries ``quantum_risk_class``.

The class is set in the statement that sets the quantum_risk text, never looked up from a
title or a sentence by a consumer. It is ``"Vulnerable"``, ``"At Risk"`` or ``None``.
The findings JSON file a scan writes does not carry the key (D-19).
"""
from __future__ import annotations

import glob
import json
from types import SimpleNamespace

import pytest

from quirk.dashboard.api.finding_derivation import (
    _member_order,
    derive_dashboard_finding_items,
)
from quirk.dashboard.api.schemas import FindingItem, IdentityFinding
from quirk.engine.findings_evaluator import _build_finding, derive_report_findings
from quirk.reports import content_model
from quirk.reports.content_model import ALGO_IMPACT_MAP, FALLBACK_QUANTUM_RISK
from quirk.scanner.tls_suite_check import weak_suite_text
from tests.fixtures.divergence_rows import FAMILY_ROWS

VULNERABLE = "Vulnerable"
AT_RISK = "At Risk"

EXPECTED_CLASS = {
    "RSA": VULNERABLE, "ECC": VULNERABLE, "ECDSA": VULNERABLE, "DH": VULNERABLE, "DSA": VULNERABLE,
    "WEAK_HASH": AT_RISK, "MD5": AT_RISK, "SHA1": AT_RISK, "SHA-1": AT_RISK,
    "WEAK_KEY_EXCHANGE": AT_RISK, "DHE_EXPORT": AT_RISK, "RC4": AT_RISK, "3DES": AT_RISK, "DES": AT_RISK,
    "CODESIGN_EXPIRY": None, "CODESIGN_APPROACHING_EXPIRY": None,
}


def _suite_rows(*names):
    return [SimpleNamespace(tls_weak_suites=",".join(names), cipher_suite=None)]


# ---------------------------------------------------------------------------
# The table
# ---------------------------------------------------------------------------

def test_class_table_has_exactly_the_keys_of_algo_impact_map():
    # A new crypto class without a class decision goes red here.
    assert set(content_model.QUANTUM_RISK_CLASS_MAP) == set(ALGO_IMPACT_MAP)


@pytest.mark.parametrize("key", sorted(ALGO_IMPACT_MAP))
def test_every_crypto_class_has_the_decided_class(key):
    assert key in EXPECTED_CLASS, f"{key} has no decision in this test"
    sentence, cls = content_model.quantum_risk_for(key)
    assert sentence == ALGO_IMPACT_MAP[key][2]
    assert cls == EXPECTED_CLASS[key]


def test_fallback_has_no_class():
    assert content_model.quantum_risk_for(None) == (FALLBACK_QUANTUM_RISK, None)
    assert content_model.quantum_risk_for("NO_SUCH_CLASS") == (FALLBACK_QUANTUM_RISK, None)


def test_build_finding_sets_text_and_class_together():
    rsa = _build_finding(severity="HIGH", host="h", port=1, title="RSA-2048 weak key",
                         description="d", recommendation="r")
    assert rsa["quantum_risk"] == ALGO_IMPACT_MAP["RSA"][2]
    assert rsa["quantum_risk_class"] == VULNERABLE
    fallback = _build_finding(severity="HIGH", host="h", port=1, title="some unknown weakness",
                              description="d", recommendation="r")
    assert fallback["quantum_risk"] == FALLBACK_QUANTUM_RISK
    assert fallback["quantum_risk_class"] is None


# ---------------------------------------------------------------------------
# Weak suites
# ---------------------------------------------------------------------------

RSA_KEX = "TLS_RSA_WITH_AES_128_CBC_SHA"
RSA_NULL = "TLS_RSA_WITH_NULL_SHA"
NULL_ONLY = "TLS_NULL_WITH_NULL_NULL"
ANON_ONLY = "TLS_DH_anon_WITH_AES_128_CBC_SHA"
BROKEN = "TLS_ECDHE_RSA_WITH_3DES_EDE_CBC_SHA"
EXPORT = "TLS_DH_anon_EXPORT_WITH_RC4_40_MD5"


@pytest.mark.parametrize("names, cls", [
    ((RSA_KEX,), VULNERABLE),
    ((RSA_NULL,), VULNERABLE),            # RSA key exchange wins beside a "Not a quantum risk" sentence
    ((RSA_KEX, BROKEN), VULNERABLE),      # Vulnerable wins over At Risk
    ((BROKEN,), AT_RISK),
    ((EXPORT,), AT_RISK),
    ((BROKEN, NULL_ONLY), AT_RISK),
    ((NULL_ONLY,), None),
    ((ANON_ONLY,), None),
    ((NULL_ONLY, ANON_ONLY), None),
    # Review WR-03: a static (EC)DH key exchange is quantum-vulnerable beside a broken cipher (At Risk alone).
    (("TLS_DH_RSA_WITH_3DES_EDE_CBC_SHA",), VULNERABLE),
    (("TLS_ECDH_RSA_WITH_RC4_128_SHA",), VULNERABLE),
])
def test_weak_suite_class_follows_the_facts_of_the_sentence(names, cls):
    text = weak_suite_text(_suite_rows(*names))
    assert text.names_recorded is True
    assert text.quantum_risk_class == cls


def test_weak_suite_class_agrees_with_the_sentence():
    for names in ((RSA_KEX,), (RSA_NULL,), (BROKEN,), (EXPORT,), (NULL_ONLY,), (ANON_ONLY,)):
        t = weak_suite_text(_suite_rows(*names))
        if "Shor" in t.quantum_risk:
            assert t.quantum_risk_class == VULNERABLE
        elif "Not a quantum risk" in t.quantum_risk and "classical" not in t.quantum_risk:
            assert t.quantum_risk_class is None, (names, t.quantum_risk)


def test_weak_suite_without_recorded_names_has_no_class():
    for rows in ([], [SimpleNamespace(tls_weak_suites=None, cipher_suite=None)]):
        t = weak_suite_text(rows)
        assert t.names_recorded is False
        assert t.quantum_risk_class is None
        assert t.quantum_risk.startswith("Not determined")


# ---------------------------------------------------------------------------
# Every fixture family, report and dashboard
# ---------------------------------------------------------------------------

def _all_report_findings():
    out = []
    for name, build in sorted(FAMILY_ROWS.items()):
        for f in derive_report_findings(build()):
            out.append((name, f))
    return out


# D-18: the dashboard's own weak-hash and weak-cipher findings are At Risk with no sentence.
_NAMED_EMPTY_TEXT = {"TLS certificate uses a weak signature hash", "Weak cipher suites enabled"}


def _is_cert_key_title(title):
    # D-34: the one builder that sets "Vulnerable" beside the fallback sentence (Ed25519, Ed448, EC).
    return title.startswith("TLS certificate uses quantum-vulnerable ") and title.endswith(" key")


def _check_text_and_class(where, text, cls):
    assert cls in (VULNERABLE, AT_RISK, None), (where, cls)
    text = text or ""
    if _is_cert_key_title(where[-1]):
        assert cls == VULNERABLE, (where, cls)
    elif (not text or text == FALLBACK_QUANTUM_RISK) and where[-1] not in _NAMED_EMPTY_TEXT:
        assert cls is None, (where, "no statement, no class", cls)
    if "Shor's algorithm" in text:
        assert cls == VULNERABLE, (where, text, cls)
    elif text.startswith("Not a quantum risk") and "classical" not in text and "Grover" not in text:
        assert cls is None, (where, "text says it is not a quantum risk", cls)
    elif "Grover" in text or "classical" in text:
        if "Shor" not in text:
            assert cls == AT_RISK or "CODESIGN" in where or "code-signing" in text, (where, text, cls)


def test_every_report_finding_has_the_key_and_class_agrees_with_text():
    found = _all_report_findings()
    assert found
    seen = set()
    for name, f in found:
        assert "quantum_risk_class" in f, (name, f["title"])
        _check_text_and_class((name, f["title"]), f.get("quantum_risk"), f["quantum_risk_class"])
        seen.add(f["quantum_risk_class"])
    assert VULNERABLE in seen and AT_RISK in seen and None in seen


# Phase 279 review WR-02 (D-34): cert_key_quantum_findings has already decided the key is
# quantum-vulnerable, so every finding it builds carries the class "Vulnerable" set where it is
# built. Nothing else about the finding moves (D-34): sentence, recommendation, severity.
_CERT_KEY_ROWS = [("Ed25519", 256), ("Ed448", 456), ("DSA", 2048), ("EC", 256), ("ECDSA", 256), ("RSA", 2048)]


def _cert_key_row(alg, size):
    return SimpleNamespace(host="h.example", port=443, cert_pubkey_alg=alg, cert_pubkey_size=size)


@pytest.mark.parametrize("alg,size", _CERT_KEY_ROWS)
def test_cert_key_finding_is_vulnerable_where_it_is_built(alg, size):
    from quirk.engine.findings_evaluator import cert_key_quantum_findings

    found = cert_key_quantum_findings(_cert_key_row(alg, size))
    assert len(found) == 1
    f = found[0]
    assert f["severity"] == "MEDIUM"
    assert "quantum-vulnerable" in f["title"]
    assert f["quantum_risk_class"] == VULNERABLE, (alg, f["quantum_risk"])


def test_cert_key_class_leaves_the_sentence_untouched():
    """D-34: Ed25519, Ed448 and EC keep the fallback sentence, DSA and ECDSA keep their own."""
    from quirk.engine.findings_evaluator import cert_key_quantum_findings

    for alg, size in (("Ed25519", 256), ("Ed448", 456), ("EC", 256)):
        assert cert_key_quantum_findings(_cert_key_row(alg, size))[0]["quantum_risk"] == FALLBACK_QUANTUM_RISK
    dsa = cert_key_quantum_findings(_cert_key_row("DSA", 2048))[0]
    assert dsa["quantum_risk"] == ALGO_IMPACT_MAP["DSA"][2]
    ecdsa = cert_key_quantum_findings(_cert_key_row("ECDSA", 256))[0]
    assert ecdsa["quantum_risk"] == ALGO_IMPACT_MAP["ECC"][2] or ecdsa["quantum_risk"] == ALGO_IMPACT_MAP["ECDSA"][2]


def test_the_class_survives_every_surface_for_an_ed25519_row():
    """The report dict, the dashboard item and the findings JSON bytes (which never carry the key)."""
    from quirk.models import CryptoEndpoint

    row = CryptoEndpoint(host="h.example", port=443, protocol="TLS", tls_version="TLSv1.2",
                         cert_pubkey_alg="Ed25519", cert_pubkey_size=256)
    report = [f for f in derive_report_findings([row]) if "Ed25519" in f["title"]]
    assert report and report[0]["quantum_risk_class"] == VULNERABLE
    items = [i for i in derive_dashboard_finding_items([row]) if "Ed25519" in i.title]
    assert items and items[0].quantum_risk_class == VULNERABLE
    assert items[0].quantum_risk == FALLBACK_QUANTUM_RISK


def test_openapi_and_not_completed_findings_have_no_class():
    checked = 0
    for name, f in _all_report_findings():
        if f.get("protocol") == "OPENAPI" or f["title"].endswith("checks not completed"):
            assert f["quantum_risk"] == "" and f["quantum_risk_class"] is None, (name, f["title"])
            checked += 1
    assert checked >= 2


def test_null_and_anonymous_weak_suite_findings_have_no_class_on_every_surface():
    hits = 0
    for name, build in sorted(FAMILY_ROWS.items()):
        rows = build()
        for f in derive_report_findings(rows):
            if (f["quantum_risk"] or "").startswith("Not a quantum risk"):
                assert f["quantum_risk_class"] is None, (name, f["title"])
                hits += 1
        for item in derive_dashboard_finding_items(rows):
            if (item.quantum_risk or "").startswith("Not a quantum risk"):
                assert item.quantum_risk_class is None, (name, item.title)
    assert hits >= 1


def test_every_dashboard_finding_carries_a_class_that_agrees_with_text():
    named_empty_text = _NAMED_EMPTY_TEXT
    n = 0
    for name, build in sorted(FAMILY_ROWS.items()):
        for item in derive_dashboard_finding_items(build()):
            n += 1
            _check_text_and_class((name, item.title), item.quantum_risk, item.quantum_risk_class)
            if not item.quantum_risk and item.quantum_risk_class is not None:
                assert item.title in named_empty_text, (name, item.title, item.quantum_risk_class)
            if item.quantum_risk == "Vulnerable":
                assert item.quantum_risk_class == VULNERABLE, (name, item.title)
            if item.title in named_empty_text:
                assert item.quantum_risk_class == AT_RISK, (name, item.title)
    assert n > 100


def test_the_one_known_difference_between_the_evaluator_and_the_dashboard_class():
    """Review IN-02: the LOW self-signed SHA-1 finding is the only bridged title where the two classes differ.

    ``_classify_finding`` ignores severities below MEDIUM, so the evaluator's "TLS certificate uses a weak
    signature hash" at LOW has no class, while the dashboard constructor sends At Risk. No consumer reads the
    evaluator's value today. A later consumer must not trust it for this title; if the two ever agree this test
    goes red and the exception can be removed.
    """
    rows = FAMILY_ROWS["cert_sha1_self_signed"]()
    report = [f for f in derive_report_findings(rows) if f["title"] == "TLS certificate uses a weak signature hash"]
    dashboard = [i for i in derive_dashboard_finding_items(rows) if i.title == "TLS certificate uses a weak signature hash"]
    assert report and dashboard
    assert {f["severity"] for f in report} == {"LOW"}
    assert [f["quantum_risk_class"] for f in report] == [None] * len(report)
    assert [i.quantum_risk_class for i in dashboard] == [AT_RISK] * len(dashboard)


def test_every_adapter_copy_carries_the_class():
    """A copy that forgets the field reads None: each path must show a non-None class somewhere."""
    by_protocol = {}
    for name, build in sorted(FAMILY_ROWS.items()):
        for item in derive_dashboard_finding_items(build()):
            if item.quantum_risk_class:
                by_protocol.setdefault(item.protocol, set()).add(item.quantum_risk_class)
    # evaluator-item path (TLS cert key), service path (email and broker), identity path (SAML/JWT/...)
    assert VULNERABLE in by_protocol.get("TLS", set())
    assert any(p in by_protocol for p in ("SMTP-STARTTLS", "SMTPS", "IMAPS", "IMAP-STARTTLS", "POP3S"))
    assert any(p in by_protocol for p in ("KAFKA-TLS", "AMQPS", "REDIS-TLS"))
    ident = [i for n, b in FAMILY_ROWS.items() for i in derive_dashboard_finding_items(b())
             if i.protocol in ("SAML", "JWT", "KERBEROS", "DNSSEC", "SMIME", "ADCS")
             and (i.quantum_risk or "")]
    assert ident, "no identity finding with a quantum sentence in the fixtures"
    for i in ident:
        assert i.quantum_risk_class is not None or not (
            "Shor's algorithm" in i.quantum_risk), (i.protocol, i.title)


def test_schemas_carry_the_field_optional():
    assert FindingItem.model_fields["quantum_risk_class"].default is None
    assert IdentityFinding.model_fields["quantum_risk_class"].default is None


def test_member_order_does_not_read_the_class():
    base = dict(host="h", port=1, severity="HIGH", title="t", protocol="TLS", description="d",
                remediation="r", source="tls")
    a = FindingItem(**base, quantum_risk_class=VULNERABLE)
    b = FindingItem(**base, quantum_risk_class=None)
    assert _member_order(a) == _member_order(b)


# ---------------------------------------------------------------------------
# The API, through a scratch in-memory database
# ---------------------------------------------------------------------------

def test_scan_latest_findings_carry_the_class():
    from sqlalchemy.orm import sessionmaker

    try:
        from fastapi.testclient import TestClient

        from quirk.dashboard.api.app import create_app
        from quirk.dashboard.api.deps import get_db
    except ImportError:
        pytest.skip("Dashboard dependencies not available")
    from tests.conftest import make_isolated_memory_engine

    engine = make_isolated_memory_engine()
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    run_id = "2026-12-27T00:00:00"
    wanted = ("broker_weak", "email_weak", "rsa_1024", "rsa_2048", "weak_cipher", "dsa_leaf", "cert_sha1",
              "saml", "jwks", "dnssec_rsa", "codesign")
    names = [n for n in sorted(FAMILY_ROWS) if n.startswith(wanted)]
    assert names
    db = Session()
    try:
        for n in names:
            for r in FAMILY_ROWS[n]():
                r.id = None
                r.scan_run_id = run_id
                db.add(r)
        db.commit()
    finally:
        db.close()
    try:
        resp = client.get("/api/scan/latest")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        findings = body["findings"]
        assert findings
        classes = {f.get("quantum_risk_class") for f in findings}
        assert VULNERABLE in classes
        for f in findings:
            assert "quantum_risk_class" in f, f["title"]
            _check_text_and_class((f["protocol"], f["title"]), f.get("quantum_risk"), f["quantum_risk_class"])
        for f in body.get("identity_findings", []):
            assert "quantum_risk_class" in f, f["title"]
    finally:
        engine.dispose()


# ---------------------------------------------------------------------------
# The findings JSON file is unchanged (D-19)
# ---------------------------------------------------------------------------

def test_findings_json_has_no_class_key_and_html_input_is_untouched(tmp_path, monkeypatch):
    from quirk.reports import writer

    monkeypatch.setattr("quirk.reports.writer.render_pdf_report", lambda html_path, pdf_path: False)
    rows = [r for n in ("broker_weak_ecdhe_3des", "email_weak_null", "rsa_1024", "cert_sha1_leaf")
            for r in FAMILY_ROWS[n]()]
    findings = derive_report_findings(rows)
    assert findings and all("quantum_risk_class" in f for f in findings)
    cfg = SimpleNamespace(
        output=SimpleNamespace(directory=str(tmp_path), db_path=str(tmp_path / "t.db")),
        assessment=SimpleNamespace(name="279-02", report_owner="T", data_classification="Internal",
                                   timezone="UTC"),
        intelligence=SimpleNamespace(profile="balanced", calibration_overrides=None),
    )
    writer.write_reports(cfg, rows, findings)
    files = glob.glob(str(tmp_path / "findings-*.json"))
    assert len(files) == 1
    text = open(files[0], encoding="utf-8").read()
    assert "quantum_risk_class" not in text
    dumped = json.loads(text)
    assert len(dumped) == len(findings)
    # the original dicts still carry the key for the HTML, DOCX and markdown steps
    assert all("quantum_risk_class" in f for f in findings)
    # and the file is the old bytes: the same dicts without the key
    stripped = [{k: v for k, v in f.items() if k != "quantum_risk_class"} for f in findings]
    assert dumped == json.loads(json.dumps(stripped, sort_keys=True, default=str))
