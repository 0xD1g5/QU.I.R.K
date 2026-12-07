"""Phase 256 AGREE-04: cross-surface population parity.

Both the report composition (``derive_report_findings``) and the dashboard
(``derive_dashboard_scoring_findings``) must list identical
(host, port, severity, title) multisets for each family below. Section 1
(256-09): the quantum-vulnerable certificate-key MEDIUM (D-14) and the
legacy-cipher-suite LOW (D-12). 256-10 and 256-11 add further sections.
"""
from __future__ import annotations

import pytest

from quirk.dashboard.api.routes.scan import derive_dashboard_scoring_findings
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.util.weak_crypto import is_quantum_vulnerable_cert_key
from tests.fixtures.divergence_rows import FAMILY_ROWS, _fam_host, _tls

_QV_PREFIX = "TLS certificate uses quantum-vulnerable "
_KEY_TITLES = (
    _QV_PREFIX,
    "TLS certificate uses undersized ",
    "Legacy TLS cipher suites accepted",
    "Quantum-",
)


def _ml_dsa_leaf():
    return [_tls(_fam_host(95), cert_pubkey_alg="ML-DSA-65", cert_pubkey_size=0)]


def _rows(family):
    if family == "ml_dsa_leaf":
        return _ml_dsa_leaf()
    return FAMILY_ROWS[family]()


def _ms(findings):
    return sorted(
        (f["host"], int(f.get("port") or 0), str(f["severity"]).upper(), f["title"])
        for f in findings
        if str(f["title"]).startswith(_KEY_TITLES)
    )


def _report(family):
    return derive_report_findings(_rows(family))


def _dash(family):
    return derive_dashboard_scoring_findings(_rows(family))


FAMILIES = [
    "rsa_2048", "rsa_size_0", "ecdsa_256", "ecdsa_192", "rsa_1024",
    "rsa_pss_1024", "ed25519_leaf", "ed448_leaf", "dsa_leaf", "ec_leaf",
    "tls_legacy_suites", "ml_dsa_leaf",
]


@pytest.mark.parametrize("family", FAMILIES)
def test_certificate_key_and_legacy_suite_multisets_identical(family):
    assert _ms(_report(family)) == _ms(_dash(family))


@pytest.mark.parametrize("family,alg", [
    ("rsa_2048", "RSA"), ("rsa_size_0", "RSA"), ("ecdsa_256", "ECDSA"),
    ("ed25519_leaf", "Ed25519"), ("ed448_leaf", "Ed448"),
    ("dsa_leaf", "DSA"), ("ec_leaf", "EC"),
])
def test_quantum_vulnerable_key_medium_on_both(family, alg):
    want = f"{_QV_PREFIX}{alg} key"
    for fn in (_report, _dash):
        got = [f for f in fn(family) if f["title"].startswith(_QV_PREFIX)]
        assert [(g["severity"], g["title"]) for g in got] == [("MEDIUM", want)]


@pytest.mark.parametrize("family", ["ecdsa_192", "rsa_1024"])
def test_undersized_key_carries_only_the_high(family):
    for fn in (_report, _dash):
        titles = [f["title"] for f in fn(family)]
        assert not any(t.startswith(_QV_PREFIX) for t in titles)
        assert any(t.startswith("TLS certificate uses undersized ") for t in titles)


@pytest.mark.parametrize("family", ["rsa_pss_1024", "ml_dsa_leaf"])
def test_non_level_zero_keys_get_no_quantum_vulnerable_medium(family):
    for fn in (_report, _dash):
        assert not any(f["title"].startswith(_QV_PREFIX) for f in fn(family))


def test_legacy_suites_low_on_both():
    for fn in (_report, _dash):
        got = [(f["severity"], f["title"]) for f in fn("tls_legacy_suites")
               if f["title"] == "Legacy TLS cipher suites accepted"]
        assert got == [("LOW", "Legacy TLS cipher suites accepted")]


@pytest.mark.parametrize("family", FAMILIES)
def test_no_dashboard_title_starts_with_quantum_dash(family):
    assert not [f["title"] for f in _dash(family) if f["title"].startswith("Quantum-")]


@pytest.mark.parametrize("alg,size,want", [
    ("RSA", 2048, True), ("RSA", 1024, False), ("ECDSA", 256, True),
    ("ECDSA", 192, False), ("Ed25519", None, True), ("RSA-PSS", 2048, False),
    ("ML-DSA-65", None, False), (None, None, False), ("DH", 2048, False),
    ("Unknown", None, False),
])
def test_is_quantum_vulnerable_cert_key(alg, size, want):
    assert is_quantum_vulnerable_cert_key(alg, size) is want
