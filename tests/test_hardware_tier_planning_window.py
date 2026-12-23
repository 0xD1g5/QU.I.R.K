"""Phase 253 D-11 / A-02 / A-03 (HWSURF-04): one planning-window constant, read by every surface.

The hardware advisory's tier strings ("Replace by 2030", ...) are QU.I.R.K.'s own PQC
migration planning windows, not NSA CNSA 2.0 deadlines. Before Phase 253 they lived in four
hand-kept copies that had drifted apart (html_renderer, routes/scan.py, writer.py and the
executive prose). These tests pin the one constant, prove no year string lives outside
``quirk/scanner/hardware_tier.py``, and check each surface renders the constant.
"""
from __future__ import annotations

import datetime
import pathlib
from types import SimpleNamespace

import pytest

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]

_EXPECTED = {
    "Tier 1": "Replace by 2030",
    "Tier 2": "Firmware upgrade 2030–2033",
    "Tier 3": "Monitor; re-evaluate 2033+",
    "Tier N/A": "EOL before PQC migration window",
}

_NOTE = (
    "Listed for post-quantum migration planning only. Planning windows are QU.I.R.K. "
    "targets, not NSA CNSA 2.0 deadlines."
)


def _device(tier: str, **overrides) -> dict:
    device = {
        "host": "10.0.0.5",
        "port": 22,
        "vendor": "Schneider Electric",
        "model": "M221",
        "pqc_status": "unsupported",
        "confidence": "high",
        "eol_date": None,
        "remediation_tier": tier,
    }
    device.update(overrides)
    return device


def test_tier_planning_window_values() -> None:
    from quirk.scanner.hardware_tier import TIER_ORDER, TIER_PLANNING_WINDOW

    assert TIER_PLANNING_WINDOW == _EXPECTED
    assert set(TIER_PLANNING_WINDOW) == set(TIER_ORDER)


def test_tier_strings_single_sourced() -> None:
    needles = ("2030–2033", "2030-2033", "re-evaluate 2033")
    owner = PROJECT_ROOT / "quirk" / "scanner" / "hardware_tier.py"
    offenders: list[str] = []
    scanned = 0
    for path in sorted((PROJECT_ROOT / "quirk").rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        scanned += 1
        if path == owner:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for lineno, line in enumerate(text.splitlines(), start=1):
            for needle in needles:
                if needle in line:
                    offenders.append(f"{path.relative_to(PROJECT_ROOT)}:{lineno}: {needle!r}")
    assert scanned > 0
    assert not offenders, (
        "Tier planning-window strings must live only in quirk/scanner/hardware_tier.py "
        "(read TIER_PLANNING_WINDOW instead):\n" + "\n".join(offenders)
    )


def test_tier_planning_window_is_read_only() -> None:
    """253-REVIEW IN-08: four modules share this object, so no caller may mutate it."""
    from quirk.scanner.hardware_tier import TIER_PLANNING_WINDOW

    with pytest.raises(TypeError):
        TIER_PLANNING_WINDOW["Tier 1"] = "Replace by 2099"  # type: ignore[index]
    with pytest.raises(TypeError):
        del TIER_PLANNING_WINDOW["Tier 1"]  # type: ignore[attr-defined]
    assert TIER_PLANNING_WINDOW["Tier 1"] == _EXPECTED["Tier 1"]


def test_html_section_renders_planning_windows() -> None:
    from quirk.reports.html_renderer import render_hardware_section
    from quirk.scanner.hardware_tier import TIER_PLANNING_WINDOW

    for tier, window in TIER_PLANNING_WINDOW.items():
        html = render_hardware_section([_device(tier)])
        assert f"<td>{window}</td>" in html, (tier, window)
    html = render_hardware_section([_device(t) for t in TIER_PLANNING_WINDOW])
    assert ">Planning Window<" in html
    assert "CNSA 2.0 Timeline" not in html
    assert _NOTE in html


def test_docx_note_sentence_relabelled(tmp_path) -> None:
    from docx import Document

    from quirk.reports.content_model import ExecContent
    from quirk.reports.docx_renderer import render_docx_report

    cfg = SimpleNamespace(
        assessment=SimpleNamespace(
            name="Test Org",
            report_owner="Test Owner",
            data_classification="CONFIDENTIAL",
            timezone="UTC",
            logo_path=None,
        ),
        output=SimpleNamespace(directory=str(tmp_path)),
    )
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
        hardware_devices=[_device("Tier 1")],
    )
    path = str(tmp_path / "report.docx")
    assert render_docx_report(path=path, cfg=cfg, findings=[], exec_content=exec_content) is True
    body = "\n".join(p.text for p in Document(path).paragraphs)
    assert _NOTE in body
    assert "Listed for CNSA 2.0 migration planning purposes only." not in body


def test_executive_prose_uses_planning_windows() -> None:
    from quirk.reports.content_model import ExecContent
    from quirk.reports.executive import build_exec_markdown
    from quirk.scanner.hardware_tier import TIER_PLANNING_WINDOW

    cfg = SimpleNamespace(
        assessment=SimpleNamespace(
            name="Exec Test Org",
            report_owner="Exec Tester",
            data_classification="CONFIDENTIAL",
            timezone="UTC",
            logo_path=None,
        ),
        output=SimpleNamespace(directory="/tmp/quirk_test_planning_window"),
        intelligence=SimpleNamespace(profile="balanced", calibration_overrides=None),
    )
    exec_content = ExecContent(
        narrative_lead="Test narrative lead.",
        narrative_drivers=[],
        top_risks=[],
        roadmap_items=[],
        score_total=70,
        score_band="FAIR",
        subscores={},
        raw_sum=0,
        sev_counts={},
        hardware_devices=[
            {"remediation_tier": "Tier 1"},
            {"remediation_tier": "Tier 2"},
            {"remediation_tier": "Tier 3"},
        ],
    )
    output = build_exec_markdown(cfg=cfg, endpoints=[], findings=[], exec_content=exec_content)
    assert "### Hardware PQC Advisory" in output
    assert f"Tier 1 ({TIER_PLANNING_WINDOW['Tier 1']}): 1" in output
    assert f"Tier 2 ({TIER_PLANNING_WINDOW['Tier 2']}): 1" in output
    assert f"Tier 3 ({TIER_PLANNING_WINDOW['Tier 3']}): 1" in output
    assert f"N/A ({TIER_PLANNING_WINDOW['Tier N/A']}): 0" in output


def test_api_remediation_uses_planning_window() -> None:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    import quirk.models as m
    from quirk.dashboard.api.routes.scan import _derive_hardware_findings
    from quirk.models import HardwareDevice
    from quirk.scanner.hardware_tier import TIER_PLANNING_WINDOW

    engine = create_engine("sqlite:///:memory:")
    m.Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    scanned_at = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    for host, tier in (("10.0.9.1", "Tier 1"), ("10.0.9.2", "Tier 9")):
        session.add(
            HardwareDevice(
                host=host,
                port=22,
                vendor="Schneider Electric",
                pqc_status="unsupported",
                confidence="high",
                fingerprint_method="ssh_banner",
                scanned_at=scanned_at,
                probe_status="success",
                scan_run_id="262-W",  # Phase 262 D-05 scope key
                remediation_tier=tier,
            )
        )
    session.commit()
    try:
        findings = _derive_hardware_findings(
            session, scanned_at, scan_run_ids={"262-W"}
        )
    finally:
        session.close()
    by_tier = {f.remediation_tier: f.remediation for f in findings}
    assert by_tier.get("Tier 1") == TIER_PLANNING_WINDOW["Tier 1"], by_tier
    assert by_tier.get("Tier 9") == "Review device PQC roadmap", by_tier
