"""Phase 268-04: Export PDF route truth (EXPORT-01 route leg, EXPORT-02).

D-03 expected_scan_id -> /print?expect=, D-04 pinned scan after a newer one,
D-05 fast refusal before Playwright, D-06/D-07 status mapping, A-01 precedence.
No real Playwright anywhere (Pitfall 11).
"""
from __future__ import annotations

import time
import unittest.mock as mock
from datetime import datetime
from urllib.parse import parse_qs, urlparse

import pytest

from quirk.errors import format_error
from tests.test_pdf_export import _FakePage, _fake_playwright, _seed_keyed_scan

PW = "quirk.dashboard.api.routes.pdf.sync_playwright"
RUN = "2026-11-10T10:00:00.123456+00:00"


def _post(client, launcher, **kw):
    with mock.patch(PW, launcher):
        return client.post("/api/export/pdf", **kw)


def test_unknown_scan_id_is_404_before_launch(dashboard_client):
    launcher = mock.MagicMock()
    t0 = time.monotonic()
    resp = _post(dashboard_client, launcher, json={"scan_id": "2001-01-01T00:00:00"})
    elapsed = time.monotonic() - t0
    assert resp.status_code == 404, resp.text
    assert resp.json()["detail"] == format_error("DASHBOARD-005")
    assert "playwright" not in resp.json()["detail"].lower()
    launcher.assert_not_called()
    assert elapsed < 1.0


def test_unknown_scan_id_is_404_without_playwright(dashboard_client):
    with mock.patch(PW, None):
        resp = dashboard_client.post("/api/export/pdf", json={"scan_id": "2001-01-01T00:00:00"})
    assert resp.status_code == 404, resp.text
    assert resp.json()["detail"] == format_error("DASHBOARD-005")


def test_non_iso_scan_id_is_400(dashboard_client):
    launcher = mock.MagicMock()
    resp = _post(dashboard_client, launcher, json={"scan_id": "not-a-date"})
    assert resp.status_code == 400, resp.text
    assert resp.json()["detail"] == format_error("DASHBOARD-004")
    launcher.assert_not_called()


def test_expected_scan_id_reaches_print_as_expect(dashboard_client):
    page = _FakePage()
    resp = _post(dashboard_client, _fake_playwright(page), json={"expected_scan_id": "2026-11-10T10:07:00"})
    assert resp.status_code == 200, resp.text
    assert page.urls[0].endswith("/print?expect=2026-11-10T10%3A07%3A00")
    assert parse_qs(urlparse(page.urls[0]).query) == {"expect": ["2026-11-10T10:07:00"]}


def test_scan_id_wins_over_expected_scan_id(dashboard_client):
    _seed_keyed_scan(dashboard_client, RUN)
    page = _FakePage()
    resp = _post(
        dashboard_client, _fake_playwright(page),
        json={"scan_id": RUN, "expected_scan_id": "2026-11-10T10:07:00"},
    )
    assert resp.status_code == 200, resp.text
    assert parse_qs(urlparse(page.urls[0]).query) == {"scan_id": [RUN]}


@pytest.mark.parametrize("bad", ["", "x" * 65, "x?y", "a/b", "a#b", "a&b=c", "../print"])
def test_expected_scan_id_rejects_injection(dashboard_client, bad):
    launcher = mock.MagicMock()
    resp = _post(dashboard_client, launcher, json={"expected_scan_id": bad})
    assert resp.status_code == 422, resp.text
    launcher.assert_not_called()


def test_dashboard_016_wording():
    text = format_error("DASHBOARD-016")
    assert "The latest scan changed after this page loaded, so the PDF would not match the screen." in text
    assert "Reload the page and export again." in text


@pytest.mark.parametrize(
    "status,named,expect_status,code",
    [
        ("400", True, 400, "DASHBOARD-004"),
        ("404", True, 404, "DASHBOARD-005"),
        ("404", False, 404, "DASHBOARD-006"),
        ("409", False, 409, "DASHBOARD-016"),
        ("500", True, 500, "DASHBOARD-013"),
        ("0", False, 500, "DASHBOARD-013"),
        ("garbage", False, 500, "DASHBOARD-013"),
        # IN-06: Arabic-Indic digits are str.isdigit() and int() parses them to 404;
        # only an ASCII-digit status may be mapped.
        ("\u0664\u0660\u0664", False, 500, "DASHBOARD-013"),
        (None, False, 500, "DASHBOARD-013"),
    ],
)
def test_print_error_maps(dashboard_client, status, named, expect_status, code):
    page = _FakePage(ready="error", error_status=status)
    launcher = _fake_playwright(page)
    if named:
        _seed_keyed_scan(dashboard_client, RUN)  # pre-check passes; render then reports the error
        body = {"scan_id": RUN}
    else:
        body = {"expected_scan_id": "2026-11-10T10:07:00"}
    resp = _post(dashboard_client, launcher, json=body)
    assert resp.status_code == expect_status, resp.text
    assert resp.json()["detail"] == format_error(code)
    assert resp.json()["detail"] != format_error("DASHBOARD-012")
    assert page.selectors == ["body[data-ready]"]
    assert page.pdf_calls == 0
    browser = launcher.return_value.__enter__.return_value.chromium.launch.return_value
    browser.close.assert_called_once()


def test_print_ready_true_still_exports(dashboard_client):
    page = _FakePage(ready="true")
    resp = _post(dashboard_client, _fake_playwright(page))
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"
    assert page.pdf_calls == 1


def test_real_wait_timeout_still_reports_dashboard_012(dashboard_client):
    class _Slow(_FakePage):
        def wait_for_selector(self, *a, **k):
            raise Exception("Timeout 15000ms exceeded")

    resp = _post(dashboard_client, _fake_playwright(_Slow()))
    assert resp.status_code == 503
    assert resp.json()["detail"] == format_error("DASHBOARD-012")


def test_export_follows_the_displayed_scan_after_a_newer_one(dashboard_client):
    """D-04 route leg: a POST built per D-02 pins the first run after a newer one lands."""
    run2 = "2026-11-10T11:00:00.654321+00:00"
    _seed_keyed_scan(dashboard_client, RUN, host="a-1", scanned_at=datetime(2026, 11, 10, 10, 5, 0))
    captured = dashboard_client.get("/api/scan/latest").json()["meta"]["scan_run_id"]
    assert captured == RUN
    _seed_keyed_scan(dashboard_client, run2, host="b-1", scanned_at=datetime(2026, 11, 10, 11, 5, 0))
    assert dashboard_client.get("/api/scan/latest").json()["meta"]["scan_run_id"] == run2
    page = _FakePage()
    resp = _post(dashboard_client, _fake_playwright(page), json={"scan_id": captured})
    assert resp.status_code == 200, resp.text
    assert parse_qs(urlparse(page.urls[0]).query) == {"scan_id": [RUN]}


def test_browser_close_failure_does_not_replace_a_mapped_error(dashboard_client, caplog):
    """IN-07: a dead Chromium raising from close() keeps the already-decided answer."""
    import logging

    page = _FakePage(ready="error", error_status="409")
    launcher = _fake_playwright(page)
    browser = launcher.return_value.__enter__.return_value.chromium.launch.return_value
    browser.close.side_effect = RuntimeError("browser already dead")
    with caplog.at_level(logging.WARNING, logger="quirk.dashboard.api.routes.pdf"):
        resp = _post(dashboard_client, launcher, json={"expected_scan_id": "2026-11-10T10:07:00"})
    assert resp.status_code == 409
    assert resp.json()["detail"] == format_error("DASHBOARD-016")
    assert any(
        r.levelno == logging.WARNING and "browser.close() failed" in r.getMessage()
        for r in caplog.records
    )


def test_browser_close_failure_does_not_discard_the_pdf(dashboard_client):
    page = _FakePage(ready="true")
    launcher = _fake_playwright(page)
    browser = launcher.return_value.__enter__.return_value.chromium.launch.return_value
    browser.close.side_effect = RuntimeError("browser already dead")
    resp = _post(dashboard_client, launcher)
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"


@pytest.mark.parametrize("with_scan_id", [True, False])
def test_request_session_is_closed_before_the_render_starts(dashboard_client, with_scan_id):
    """IN-08: the DB session is released after the pre-check, before Playwright launches."""
    from sqlalchemy.orm import Session

    events: list[str] = []
    real_close = Session.close

    def _spy_close(self):
        events.append("close")
        return real_close(self)

    page = _FakePage(ready="true")
    launcher = _fake_playwright(page)

    def _launch(*a, **k):
        events.append("launch")
        return launcher(*a, **k)

    body = None
    if with_scan_id:
        _seed_keyed_scan(dashboard_client, RUN)
        body = {"scan_id": RUN}
    with mock.patch.object(Session, "close", _spy_close):
        resp = _post(dashboard_client, _launch, json=body)
    assert resp.status_code == 200
    assert "launch" in events and "close" in events
    assert events.index("close") < events.index("launch")
