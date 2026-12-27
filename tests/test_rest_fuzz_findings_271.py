"""Phase 271 plan 02 (FUZZ-09 / FUZZ-10): REST fuzz rows become findings.

One builder (``rest_fuzz_findings``) feeds both derivers. Severity comes from
the catalogue (D-01), the three fixed-probe kinds need the observation marker
(D-05), and the two TLS titles are shared with the TLS branch (D-07).
"""
from __future__ import annotations

import datetime
import re

import pytest

from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
from quirk.dashboard.api.finding_title_bridge import canonical_cli_title
from quirk.engine.findings_evaluator import (
    derive_report_findings,
    legacy_tls_versions_finding,
    rest_fuzz_findings,
    weak_tls_cipher_finding,
)
from quirk.models import CryptoEndpoint
from quirk.reports.content_model import _classify_finding
from quirk.scanner.rest_fuzz_catalog import REST_FUZZ_OBSERVED_PREFIX

_NOW = datetime.datetime(2026, 12, 24, 12, 0, 0)
_PAST = datetime.datetime(2020, 1, 1)
_FUTURE = datetime.datetime(2035, 1, 1)

T_ALG = "JWT algorithm confusion: server accepted a forged HS256 token"
T_CIPHER = "Weak TLS cipher suites accepted"
T_LEGACY = "Legacy TLS versions allowed (TLS 1.0/1.1)"
T_HSTS = "HSTS header missing on HTTPS API"
T_CREDS = (
    "Spec sends authenticated requests to a plaintext HTTP server "
    "(declared in the spec, not tested)"
)
FUZZ_ONLY = (T_ALG, T_HSTS, T_CREDS)

_ids = iter(range(5000, 9000))


def _fuzz(host, kind, severity="INFO", notes=None, **kw):
    return CryptoEndpoint(
        id=next(_ids), host=host, port=443, protocol="REST_FUZZ",
        service_detail=kind, severity=severity, tls_enum_notes=notes,
        scanned_at=_NOW, **kw)


def _marked(text="observed"):
    return REST_FUZZ_OBSERVED_PREFIX + text


def _tls(host, **kw):
    base = dict(
        id=next(_ids), host=host, port=443, protocol="TLS", scanned_at=_NOW,
        cert_subject="CN=ok.example", cert_issuer="CN=Real CA",
        cert_pubkey_alg="ECDSA", cert_pubkey_size=256,
        cert_not_before=_PAST, cert_not_after=_FUTURE,
        tls_version="TLSv1.3", tls_supported_versions="TLSv1.3",
        chain_verified=True,
    )
    base.update(kw)
    return CryptoEndpoint(**base)


def _estate():
    return [
        _fuzz("10.271.0.1", "alg_confusion", "CRITICAL", _marked("control=401;forged=200")),
        _fuzz("10.271.0.2", "http_creds", "MEDIUM"),
        _fuzz("10.271.0.3", "cipher_weak", "HIGH", _marked("negotiated=NULL")),
        _fuzz("10.271.0.4", "tls_downgrade_accepted", "LOW", _marked("accepted=TLSv1")),
        _fuzz("10.271.0.5", "hsts_missing", "MEDIUM", _marked("https")),
        _fuzz("10.271.0.6", "probe_skipped", "INFO"),
        CryptoEndpoint(
            id=next(_ids), host="10.271.0.7", port=443, protocol="REST_FUZZ",
            service_detail="schemathesis not installed", severity="INFO",
            scan_error_category="missing_extra", scanned_at=_NOW),
    ]


EXPECTED = {
    T_ALG: "CRITICAL", T_CIPHER: "HIGH", T_LEGACY: "LOW",
    T_HSTS: "MEDIUM", T_CREDS: "MEDIUM",
}


def _canon(title):
    return canonical_cli_title(title) or title


def _rep(eps):
    return sorted((f["host"], f["port"], f["title"], f["severity"])
                  for f in derive_report_findings(eps))


def _dash(eps):
    return sorted((f.host, f.port, f.title, f.severity)
                  for f in derive_dashboard_finding_items(eps))


def test_catalogue_five_findings_on_both_derivers():
    eps = _estate()
    rep = _rep(eps)
    assert {(t, s) for _, _, t, s in rep} == set(EXPECTED.items())
    assert len(rep) == 5
    assert _dash(eps) == rep


def test_severity_comes_from_catalogue_not_stored_row():
    eps = [
        _fuzz("10.271.1.1", "alg_confusion", "HIGH", _marked("control=401;forged=200")),
        _fuzz("10.271.1.2", "hsts_missing", "HIGH", _marked("https")),
    ]
    rep = {f["title"]: f["severity"] for f in derive_report_findings(eps)}
    assert rep == {T_ALG: "CRITICAL", T_HSTS: "MEDIUM"}
    dash = {f.title: f.severity for f in derive_dashboard_finding_items(eps)}
    assert dash == rep


@pytest.mark.parametrize("notes", [None, "", "observed:https", "x rest_fuzz_observed:"])
def test_stored_unmarked_observed_kinds_yield_nothing(notes):
    eps = [
        _fuzz("10.271.2.1", "cipher_weak", "HIGH", notes),
        _fuzz("10.271.2.2", "tls_downgrade_accepted", "HIGH", notes),
        _fuzz("10.271.2.3", "hsts_missing", "HIGH", notes),
    ]
    assert derive_report_findings(eps) == []
    assert derive_dashboard_finding_items(eps) == []


@pytest.mark.parametrize("kind,notes", [
    ("cipher_weak", "rest_fuzz_observed:"),
    ("cipher_weak", "rest_fuzz_observed:https"),
    ("tls_downgrade_accepted", "rest_fuzz_observed:accepted=TLSv1.2"),
    ("hsts_missing", "rest_fuzz_observed:"),
    ("alg_confusion", "rest_fuzz_observed:control=200;forged=200"),
    ("alg_confusion", "rest_fuzz_observed:https"),
])
def test_marker_with_the_wrong_payload_yields_nothing(kind, notes):
    """271 review IN-01: rows arrive as free text through sensor push and merge."""
    eps = [_fuzz("10.271.2.9", kind, "HIGH", notes)]
    assert derive_report_findings(eps) == []
    assert derive_dashboard_finding_items(eps) == []


def test_stored_alg_confusion_and_http_creds_still_yield():
    """Name kept for its UAT-271-01/06 citations. Since A-11 (CR-01) a stored
    alg_confusion row yields only when it carries the control/forged marker the
    fixed probe writes; http_creds stays stored-sound and needs no marker."""
    eps = [_fuzz("10.271.2.4", "alg_confusion", "HIGH", _marked("control=401;forged=200")),
           _fuzz("10.271.2.5", "http_creds", "MEDIUM")]
    assert {f["title"] for f in derive_report_findings(eps)} == {T_ALG, T_CREDS}
    assert {f.title for f in derive_dashboard_finding_items(eps)} == {T_ALG, T_CREDS}


@pytest.mark.parametrize("notes", [None, "", "observed:control=401;forged=200",
                                   "x rest_fuzz_observed:control=401;forged=200"])
def test_stored_unmarked_alg_confusion_yields_nothing(notes):
    """A-11 / CR-01: an alg_confusion row written before the control request
    existed cannot be told from a public endpoint's 2xx, so it raises nothing."""
    eps = [_fuzz("10.271.2.8", "alg_confusion", "CRITICAL", notes)]
    assert derive_report_findings(eps) == []
    assert derive_dashboard_finding_items(eps) == []


def test_empty_service_detail_yields_nothing():
    eps = [_fuzz("10.271.2.6", "", "INFO"), _fuzz("10.271.2.7", "bogus_kind", "CRITICAL")]
    assert derive_report_findings(eps) == []
    assert derive_dashboard_finding_items(eps) == []


def test_cipher_collapses_with_tls_row_one_finding_per_deriver():
    host = "10.271.3.1"
    eps = [_tls(host, tls_weak_ciphers_present=True),
           _fuzz(host, "cipher_weak", "HIGH", _marked("negotiated=NULL"))]
    rep = [f for f in derive_report_findings(eps) if f["title"] == T_CIPHER]
    dash = [f for f in derive_dashboard_finding_items(eps) if _canon(f.title) == T_CIPHER]
    assert len(rep) == 1 and rep[0]["severity"] == "HIGH"
    assert len(dash) == 1 and dash[0].severity == "HIGH"


def test_legacy_collapses_with_tls_row():
    host = "10.271.3.2"
    eps = [_tls(host, tls_version="TLSv1.2", tls_supported_versions="TLSv1.2,TLSv1.1"),
           _fuzz(host, "tls_downgrade_accepted", "LOW", _marked("accepted=TLSv1"))]
    rep = [f for f in derive_report_findings(eps) if f["title"] == T_LEGACY]
    dash = [f for f in derive_dashboard_finding_items(eps) if _canon(f.title) == T_LEGACY]
    assert len(rep) == 1 and rep[0]["severity"] == "LOW"
    assert len(dash) == 1 and dash[0].severity == "LOW"


def test_same_pair_on_different_hosts_gives_two():
    eps = [_tls("10.271.3.3", tls_weak_ciphers_present=True),
           _fuzz("10.271.3.4", "cipher_weak", "HIGH", _marked("negotiated=NULL"))]
    assert len([f for f in derive_report_findings(eps) if f["title"] == T_CIPHER]) == 2
    assert len([f for f in derive_dashboard_finding_items(eps) if _canon(f.title) == T_CIPHER]) == 2


def test_shared_helpers_are_byte_identical_to_tls_branch():
    host = "10.271.4.1"
    weak = [f for f in derive_report_findings([_tls(host, tls_weak_ciphers_present=True)])
            if f["title"] == T_CIPHER]
    assert weak == [weak_tls_cipher_finding(host, 443)]
    leg = [f for f in derive_report_findings([_tls(
        host, tls_version="TLSv1.2", tls_supported_versions="TLSv1.2,TLSv1.1")])
        if f["title"] == T_LEGACY]
    assert leg == [legacy_tls_versions_finding(host, 443)]


def test_dashboard_items_carry_rest_fuzz_source_and_row_id():
    eps = _estate()
    by_id = {e.id: e for e in eps}
    items = derive_dashboard_finding_items(eps)
    assert items
    for it in items:
        assert it.source == "rest_fuzz"
        assert it.id in by_id and by_id[it.id].host == it.host


_KIND_MARK = {"alg_confusion": "control=401;forged=200", "hsts_missing": "https", "http_creds": "https"}


@pytest.mark.parametrize("kind", ["alg_confusion", "hsts_missing", "http_creds"])
def test_fuzz_only_findings_classify_none(kind):
    ep = _fuzz("10.271.5.1", kind, "HIGH", _marked(_KIND_MARK[kind]))
    out = rest_fuzz_findings(ep)
    assert len(out) == 1
    assert out[0]["title"] in FUZZ_ONLY
    assert _classify_finding(out[0]) is None


def test_titles_are_constants_without_instance_data():
    for f in derive_report_findings(_estate()):
        t = f["title"]
        assert "http://" not in t and "/" not in t.replace("1.0/1.1", "")
        assert not re.search(r"10\.271", t)


def test_fixture_marker_matches_catalogue_prefix():
    from tests.fixtures import divergence_rows
    assert divergence_rows._REST_FUZZ_MARKER == REST_FUZZ_OBSERVED_PREFIX
    assert "rest_fuzz_catalog" not in open(divergence_rows.__file__).read()


def test_weak_cipher_finding_advises_removing_the_suites_275():
    """Phase 275: the text says to remove the suites, on the finding and in the
    classes the drawer and the executive report read from it."""
    from quirk.engine.findings_evaluator import weak_tls_cipher_finding
    from quirk.reports.content_model import _classify_finding

    f = weak_tls_cipher_finding("h.example", 443)
    assert f["recommendation"].startswith("Remove RC4/3DES/NULL/EXPORT/MD5 suites")
    assert "sign" not in f["recommendation"].lower()
    assert "MD5" not in f["quantum_risk"]
    assert _classify_finding(f) == "RC4"
