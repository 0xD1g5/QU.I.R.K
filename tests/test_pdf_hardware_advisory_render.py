"""Phase 253 HWSURF-01 / D-05 -- the PDF text layer carries the Hardware PQC Advisory rows.

The interactive HTML keeps the advisory collapsed; the PDF must print it expanded, so a
reader of the PDF sees the device table and not just the heading. This test renders a real
PDF through ``render_pdf_report`` and reads its text layer with pypdf. Report render tests
that read HTML only prove presence in markup, not what reaches the printed page.

Needs Chromium: it skips through the registered ``_render_or_skip`` when the PDF renderer
degrades (Linux Full Suite by design) and runs for real in the Browser E2E job (advisory)
and locally. The Chromium-free seam proof is ``tests/test_pdf_hardware_print_transform.py``.
"""
from __future__ import annotations

import os
import re
from types import SimpleNamespace

import pytest

from quirk.reports.html_renderer import render_html_report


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
    "cve_confidence": "high",
    "cve_matches": [
        {
            "cve_id": "CVE-2017-16744",
            "severity": "HIGH",
            "source_url": "https://nvd.nist.gov/vuln/detail/CVE-2017-16744",
        }
    ],
}


def _render_or_skip(html_path: str, pdf_path: str) -> None:
    # Copied from tests/test_report_colophon.py::_render_or_skip (Phase 222), with a Phase 253
    # reason string. The AttributeError branch is the TRIAGE-149 Cluster 2 shared-Playwright
    # singleton contamination: narrow on purpose, any other AttributeError is re-raised.
    from quirk.reports.html_renderer import render_pdf_report

    try:
        result = render_pdf_report(html_path, pdf_path)
    except AttributeError as exc:
        if "PlaywrightContextManager" not in str(exc) or "_playwright" not in str(exc):
            raise
        pytest.skip(f"TRIAGE-149 Cluster 2 Playwright singleton contamination: {exc}")
    if result is False:
        pytest.skip(
            "render_pdf_report() degraded to False (no Chromium in Linux Full Suite by design), "
            "so no PDF exists to assert the Phase 253 expanded hardware advisory against. Runs "
            "for real in the Browser E2E job (advisory) and locally."
        )
    assert os.path.getsize(pdf_path) > 0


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


def test_pdf_prints_hardware_advisory_rows(tmp_path):
    """The PDF text layer names the device model, host and CVE id, not only the heading."""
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
    html_path = str(tmp_path / "report.html")
    pdf_path = str(tmp_path / "report.pdf")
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

    _render_or_skip(html_path, pdf_path)

    import pypdf

    reader = pypdf.PdfReader(pdf_path)
    text = "".join(page.extract_text() or "" for page in reader.pages)
    flat = re.sub(r"\s+", "", text)

    # Independent asserts: each names the one value missing from the printed page.
    assert "HardwarePQCAdvisory" in flat, "advisory heading absent from the PDF text"
    assert "Catalyst9300" in flat, "device model absent: the advisory printed collapsed?"
    assert "10.0.1.2" in flat, "device host absent: the advisory printed collapsed?"
    assert "CVE-2017-16744" in flat, "CVE id absent: the advisory printed collapsed?"
