"""Phase 253 HWSURF-01 / D-05 / A-01 -- the PDF prints the Hardware PQC Advisory expanded.

The PDF is rendered by loading the already-written HTML report in a JavaScript-disabled
Chromium page, so a collapsed ``<details>`` prints only its ``<summary>`` and the device
table never reaches the reader of the PDF. The fix keeps the interactive HTML collapsed and
opens the marked ``<details>`` only in a temporary copy that ``render_pdf_report`` loads.

These tests prove that seam without Chromium (a fake ``playwright.sync_api`` module), so they
run in the required Linux Full Suite job. The real-PDF text probe lives in
``tests/test_pdf_hardware_advisory_render.py`` (Browser E2E job and local runs).
"""
from __future__ import annotations

import os
import sys
from types import SimpleNamespace
from unittest import mock

from quirk.reports import html_renderer as hr
from quirk.reports.html_renderer import (
    render_hardware_section,
    render_html_report,
    render_pdf_report,
)
from tests.test_pdf_render_hardening import _patch_playwright


_DEVICE = {
    "remediation_tier": "Tier 2",
    "vendor": "Cisco",
    "model": "Catalyst 9300",
    "host": "10.0.1.2",
    "port": 22,
    "pqc_status": "unknown",
    "confidence": "high",
    "eol_date": None,
    "modbus_probe_state": None,
    "bacnet_probe_state": None,
    "cve_attempted": True,
    "cve_matches": [
        {
            "cve_id": "CVE-2017-16744",
            "severity": "HIGH",
            "source_url": "https://nvd.nist.gov/vuln/detail/CVE-2017-16744",
        }
    ],
}


def _make_cfg(directory: str):
    return SimpleNamespace(
        assessment=SimpleNamespace(
            name="Test Org",
            report_owner="Test Owner",
            data_classification="CONFIDENTIAL",
            timezone="UTC",
            logo_path=None,
        ),
        output=SimpleNamespace(directory=directory),
    )


def _write_report(tmp_path) -> str:
    from quirk.reports.content_model import ExecContent

    exec_content = ExecContent(
        narrative_lead="Test narrative lead.",
        narrative_drivers=[],
        top_risks=[],
        roadmap_items=[],
        score_total=80,
        score_band="GOOD",
        subscores={},
        raw_sum=0,
        sev_counts={},
        hardware_devices=[dict(_DEVICE)],
    )
    html_path = os.path.join(str(tmp_path), "report.html")
    render_html_report(
        path=html_path,
        cfg=_make_cfg(str(tmp_path)),
        endpoints=[],
        findings=[],
        score={"drivers": []},
        conf={"confidence": 60, "confidence_factors": {}},
        roadmap_items=[],
        exec_content=exec_content,
    )
    return html_path


def test_transform_opens_marked_details():
    out = hr._open_details_for_print(render_hardware_section([dict(_DEVICE)]))
    assert "<details open" in out
    assert "data-quirk-print-open" in out


def test_transform_leaves_unmarked_details_alone():
    src = (
        '<details class="other"><summary>a</summary></details>'
        '<details data-quirk-print-open style="margin:24px 0"><summary>b</summary></details>'
    )
    out = hr._open_details_for_print(src)
    assert '<details class="other">' in out
    assert out.count("<details open") == 1
    assert '<details open data-quirk-print-open style="margin:24px 0">' in out


def test_transform_is_idempotent():
    once = hr._open_details_for_print(render_hardware_section([dict(_DEVICE)]))
    twice = hr._open_details_for_print(once)
    assert twice == once
    assert "open open" not in twice
    already = hr._open_details_for_print(render_hardware_section([dict(_DEVICE)], expanded=True))
    assert already.count(" open") == render_hardware_section(
        [dict(_DEVICE)], expanded=True
    ).count(" open")


def test_section_collapsed_by_default_and_open_when_expanded():
    collapsed = render_hardware_section([dict(_DEVICE)])
    assert "data-quirk-print-open" in collapsed
    assert "<details open" not in collapsed
    expanded = render_hardware_section([dict(_DEVICE)], expanded=True)
    assert "<details open" in expanded
    assert "data-quirk-print-open" in expanded


def test_written_html_report_stays_collapsed(tmp_path):
    html_path = _write_report(tmp_path)
    with open(html_path, encoding="utf-8") as fh:
        written = fh.read()
    assert "data-quirk-print-open" in written
    assert "<details open" not in written


def test_pdf_goto_target_is_open_temp_copy_and_is_removed(tmp_path):
    html_path = _write_report(tmp_path)
    with open(html_path, "rb") as fh:
        original_bytes = fh.read()
    pdf_path = str(tmp_path / "report.pdf")

    fake_mod, mock_browser, _err, _to = _patch_playwright(None)
    page = mock_browser.new_context.return_value.new_page.return_value
    seen = {}

    def _goto(url, *args, **kwargs):
        assert url.startswith("file://")
        target = url[len("file://"):]
        seen["target"] = target
        with open(target, encoding="utf-8") as fh:
            seen["content"] = fh.read()

    page.goto.side_effect = _goto

    with mock.patch.dict(sys.modules, {"playwright.sync_api": fake_mod}), mock.patch(
        "quirk.reports.html_renderer._inject_pdf_metadata"
    ):
        result = render_pdf_report(html_path, pdf_path)

    assert result is True
    assert "target" in seen, "page.goto was never called"
    assert os.path.abspath(seen["target"]) != os.path.abspath(html_path)
    assert os.path.dirname(os.path.abspath(seen["target"])) == os.path.dirname(
        os.path.abspath(html_path)
    )
    assert "<details open" in seen["content"]
    # 253-REVIEW IN-04: a copy stranded by a hard kill must be identifiable and sweepable, and
    # must never match the dashboard's ``report-*.html`` listing glob.
    assert os.path.basename(seen["target"]).startswith(".quirk-print-")
    assert not os.path.exists(seen["target"]), "temporary print copy was not removed"
    with open(html_path, "rb") as fh:
        assert fh.read() == original_bytes


def test_pdf_missing_html_falls_back_to_original_path(tmp_path, capsys):
    html_path = str(tmp_path / "nonexistent.html")
    pdf_path = str(tmp_path / "out.pdf")

    fake_mod, mock_browser, _err, _to = _patch_playwright(None)
    page = mock_browser.new_context.return_value.new_page.return_value

    with mock.patch.dict(sys.modules, {"playwright.sync_api": fake_mod}), mock.patch(
        "quirk.reports.html_renderer._inject_pdf_metadata"
    ):
        render_pdf_report(html_path, pdf_path)

    page.goto.assert_called_once_with(f"file://{os.path.abspath(html_path)}")
    assert sorted(os.listdir(tmp_path)) == [], "no temp copy may be left behind"
    # 253-REVIEW WR-03: the fallback prints the advisory collapsed, so it must announce itself.
    err = capsys.readouterr().err
    assert "could not prepare print copy" in err
    assert "hardware advisory will print collapsed" in err


def test_pdf_fdopen_failure_closes_fd_and_removes_copy(tmp_path, capsys):
    """253-REVIEW IN-04: if os.fdopen raises, the mkstemp descriptor must still be closed."""
    html_path = _write_report(tmp_path)
    pdf_path = str(tmp_path / "report.pdf")

    fake_mod, mock_browser, _err, _to = _patch_playwright(None)
    page = mock_browser.new_context.return_value.new_page.return_value

    real_mkstemp = hr.tempfile.mkstemp
    real_close = os.close
    made = {}
    closed = []

    def _mkstemp(*args, **kwargs):
        fd, name = real_mkstemp(*args, **kwargs)
        made["fd"], made["name"] = fd, name
        return fd, name

    def _close(fd):
        closed.append(fd)
        real_close(fd)

    with mock.patch.dict(sys.modules, {"playwright.sync_api": fake_mod}), mock.patch(
        "quirk.reports.html_renderer._inject_pdf_metadata"
    ), mock.patch.object(hr.tempfile, "mkstemp", side_effect=_mkstemp), mock.patch.object(
        hr.os, "fdopen", side_effect=OSError("fdopen refused")
    ), mock.patch.object(hr.os, "close", side_effect=_close):
        render_pdf_report(html_path, pdf_path)

    assert "fd" in made, "mkstemp was never called"
    assert made["fd"] in closed, "the mkstemp descriptor leaked when os.fdopen failed"
    assert not os.path.exists(made["name"]), "temporary print copy was not removed"
    page.goto.assert_called_once_with(f"file://{os.path.abspath(html_path)}")
    assert "could not prepare print copy" in capsys.readouterr().err
