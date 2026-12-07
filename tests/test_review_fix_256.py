"""Phase 256 code-review fixes (256-REVIEW.md), one section per finding.

Every test runs the real derivers (``derive_report_findings`` and the
dashboard recipe) or the real routes; none reads source text.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta

import pytest

from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.models import CryptoEndpoint
from tests.test_dashboard_finding_storyline import _client_and_session, _seed_endpoint

_T0 = datetime(2026, 9, 12, 12, 0, 0)


def _ep(**kw) -> CryptoEndpoint:
    base = dict(id=kw.pop("id", None), host="10.256.1.1", port=443,
                protocol="TLS", scanned_at=_T0)
    base.update(kw)
    return CryptoEndpoint(**base)


def _pairs(findings):
    return Counter((f["host"], int(f.get("port") or 0), f["severity"], f["title"])
                   for f in findings)


def _both(rows):
    return (_pairs(derive_report_findings(rows)),
            _pairs(derive_dashboard_scoring_findings(rows)))


# ---------------------------------------------------------------------------
# CR-01: the HTTP rewrite does not depend on row order
# ---------------------------------------------------------------------------
def _http():
    return _ep(id=1, protocol="HTTP")


def _tls_post_handshake_mtls():
    return _ep(id=2, tls_blocker_reason="MTLS_REQUIRED")


@pytest.mark.parametrize("tls_first", [False, True], ids=["http_first", "tls_first"])
def test_cr01_http_mtls_pair_gives_one_info_in_either_order(tls_first):
    rows = [_http(), _tls_post_handshake_mtls()]
    if tls_first:
        rows.reverse()
    rep, dash = _both(rows)
    want = Counter({("10.256.1.1", 443, "INFO", "mTLS required"): 1})
    assert rep == want, rep
    assert dash == want, dash


def test_cr01_storyline_resolves_exactly_the_titles_the_list_renders_tls_first():
    """TLS row inserted first (SQLite rowid order is the list's order): the
    list and the storyline must agree on the HTTP row's titles."""
    client, Session = _client_and_session()
    _seed_endpoint(Session, host="10.256.2.1", port=443, protocol="TLS",
                   scanned_at=_T0, scan_run_id="run-cr01",
                   tls_blocker_reason="MTLS_REQUIRED")
    http_id = _seed_endpoint(Session, host="10.256.2.1", port=443, protocol="HTTP",
                             scanned_at=_T0, scan_run_id="run-cr01")
    resp = client.get("/api/scan/latest")
    assert resp.status_code == 200
    findings = resp.json()["findings"]
    listed = {f["title"] for f in findings if f["id"] == http_id}
    assert [f["title"] for f in findings if f["port"] == 443] == ["mTLS required"]
    for title in listed:
        assert client.get("/api/findings/%d/storyline" % http_id,
                          params={"title": title}).status_code == 200, title
    for title in ("HTTP on TLS-designated port", "TLS handshake blocked assessment"):
        assert client.get("/api/findings/%d/storyline" % http_id,
                          params={"title": title}).status_code == 404, title


def test_cr01_storyline_window_matches_the_list_window():
    """Legacy NULL scan_run_id rows: the list reads [anchor - bracket, anchor]
    with anchor the newest row. A TLS sibling 4 minutes before the HTTP row is
    outside that window when the newest row is 3 minutes after it, so the list
    shows the HIGH and the storyline must resolve the HIGH, not mTLS."""
    client, Session = _client_and_session()
    _seed_endpoint(Session, host="10.256.3.1", port=443, protocol="TLS",
                   scanned_at=_T0 - timedelta(minutes=4),
                   tls_blocker_reason="MTLS_REQUIRED")
    http_id = _seed_endpoint(Session, host="10.256.3.1", port=443,
                             protocol="HTTP", scanned_at=_T0)
    _seed_endpoint(Session, host="10.256.3.2", port=22, protocol="SSH",
                   scanned_at=_T0 + timedelta(minutes=3))
    resp = client.get("/api/scan/latest")
    assert resp.status_code == 200
    listed = {f["title"] for f in resp.json()["findings"] if f["id"] == http_id}
    assert listed == {"HTTP on TLS-designated port"}, listed
    assert client.get("/api/findings/%d/storyline" % http_id,
                      params={"title": "HTTP on TLS-designated port"}).status_code == 200
    assert client.get("/api/findings/%d/storyline" % http_id,
                      params={"title": "mTLS required"}).status_code == 404
