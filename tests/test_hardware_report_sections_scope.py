"""Phase 262 D-05: report drift and vendor-trend sections are per-scan."""
from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

from quirk.db import get_session, init_db
from quirk.models import HardwareDevice, HardwareDriftEvent, VendorPqcTrendEvent
from quirk.reports.writer import _load_vendor_pqc_trends

RUN_A = "2026-12-21T10:00:00+00:00"
RUN_B = "2026-12-21T11:00:00+00:00"
RUN_C = "2026-12-21T12:00:00+00:00"
T_A = dt.datetime(2026, 12, 21, 10, 0, 5)
T_C = dt.datetime(2026, 12, 21, 12, 0, 5)


def _dev(host, vendor, run, ts, model=None, port=443):
    return HardwareDevice(
        host=host, port=port, vendor=vendor, model=model,
        pqc_status="unsupported", confidence="high", fingerprint_method="banner",
        scanned_at=ts, probe_status="success", scan_run_id=run,
    )


def _trend(vendor, ts):
    return VendorPqcTrendEvent(
        vendor=vendor, event_type="pqc_status_change", old_value="a",
        new_value="b", detected_at=ts,
    )


def _db(tmp_path):
    p = str(tmp_path / "s.db")
    init_db(p)
    return p


# ---- vendor trends ------------------------------------------------------


def test_vendor_trends_falsy_scope_returns_empty(tmp_path):
    p = _db(tmp_path)
    with get_session(p) as s:
        s.add(_dev("10.0.0.1", "Cisco", RUN_A, T_A))
        s.add(_trend("Cisco", T_A))
        s.commit()
    assert _load_vendor_pqc_trends(p, None) == []
    assert _load_vendor_pqc_trends(p, "") == []


def test_vendor_trends_scan_without_hardware_is_empty(tmp_path):
    p = _db(tmp_path)
    with get_session(p) as s:
        s.add(_dev("10.0.0.1", "Cisco", RUN_A, T_A))
        s.add(_trend("Cisco", T_A))
        s.commit()
    assert _load_vendor_pqc_trends(p, RUN_B) == []


def test_vendor_trends_exclude_other_scan_vendor(tmp_path):
    p = _db(tmp_path)
    with get_session(p) as s:
        s.add(_dev("10.0.0.1", "Cisco", RUN_A, T_A))
        s.add(_dev("10.0.0.2", "Juniper", RUN_C, T_C))
        s.add(_trend("Cisco", T_A))
        s.add(_trend("Juniper", T_C))
        s.commit()
    rows = _load_vendor_pqc_trends(p, RUN_A)
    assert [r["vendor"] for r in rows] == ["Cisco"]


def test_vendor_trends_filter_applies_before_limit(tmp_path):
    p = _db(tmp_path)
    with get_session(p) as s:
        s.add(_dev("10.0.0.1", "Cisco", RUN_A, T_A))
        s.add(_trend("Cisco", dt.datetime(2026, 1, 1)))
        for i in range(60):
            s.add(_trend("Other", dt.datetime(2026, 6, 1) + dt.timedelta(seconds=i)))
        s.commit()
    rows = _load_vendor_pqc_trends(p, RUN_A)
    assert [r["vendor"] for r in rows] == ["Cisco"]


# ---- drift section ------------------------------------------------------


def _write(tmp_path, db_path, run_id, monkeypatch):
    import quirk.reports.writer as w

    captured = {}

    def _html(**kw):
        captured["ec"] = kw["exec_content"]

    monkeypatch.setattr(w, "render_html_report", _html)
    monkeypatch.setattr(w, "render_pdf_report", lambda **kw: False)
    monkeypatch.setattr(w, "render_docx_report", lambda *a, **kw: False)
    cfg = SimpleNamespace(
        output=SimpleNamespace(directory=str(tmp_path / "out"), db_path=db_path),
        assessment=SimpleNamespace(
            name="t", report_owner="o", data_classification="Internal", timezone="UTC",
        ),
        intelligence=SimpleNamespace(profile="balanced", calibration_overrides=None),
    )
    try:
        w.write_reports(cfg, endpoints=[], findings=[], run_stats={"started_utc": run_id})
    except Exception:
        if "ec" not in captured:
            raise
    return captured["ec"].hardware_drift_events


def _drift(host, ts, port=443):
    return HardwareDriftEvent(
        host=host, port=port, event_type="model_change", old_value="x",
        new_value="y", detected_at=ts,
    )


def _seed_drift(p):
    with get_session(p) as s:
        s.add(_dev("10.0.0.1", "Cisco", RUN_A, T_A, model="ModelA"))
        s.add(_dev("10.0.0.2", "Juniper", RUN_C, T_C, model="ModelC"))
        # later check-in row for D1 carrying a different model, other scan key
        s.add(_dev("10.0.0.1", "Cisco", "other", dt.datetime(2026, 12, 22), model="ModelZ"))
        s.add(_drift("10.0.0.1", T_A))
        s.add(_drift("10.0.0.2", T_C))
        s.commit()


def test_drift_scan_without_hardware_has_no_rows(tmp_path, monkeypatch):
    p = _db(tmp_path)
    _seed_drift(p)
    assert _write(tmp_path, p, RUN_B, monkeypatch) == []


def test_drift_scan_a_shows_only_its_device_event(tmp_path, monkeypatch):
    p = _db(tmp_path)
    _seed_drift(p)
    rows = _write(tmp_path, p, RUN_A, monkeypatch)
    assert [(r["host"], r["port"]) for r in rows] == [("10.0.0.1", 443)]
    assert rows[0]["model"] == "ModelA"


def test_drift_other_device_event_at_same_timestamp_excluded(tmp_path, monkeypatch):
    p = _db(tmp_path)
    _seed_drift(p)
    with get_session(p) as s:
        s.add(_drift("10.0.0.2", T_A))  # D2 event stamped at scan A's instant
        s.commit()
    rows = _write(tmp_path, p, RUN_A, monkeypatch)
    assert {r["host"] for r in rows} == {"10.0.0.1"}


def test_drift_without_scan_id_has_no_rows(tmp_path, monkeypatch):
    p = _db(tmp_path)
    _seed_drift(p)
    assert _write(tmp_path, p, None, monkeypatch) == []


# ---- 262 review WR-02: the docs must state the drift-section limit -----


def _section_10_0() -> str:
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "docs" / "report-interpretation.md").read_text(
        encoding="utf-8"
    )
    start = text.index("### 10.0 Per-Scan and Fleet-Wide Hardware Views")
    return text[start:text.index("### 10.1 ", start)]


def test_doc_section_10_0_states_drift_events_cross_engagements_on_shared_address():
    """D-05 scopes the report's drift section by (host, port) in this scan's
    device set, and drift events carry no scan key (deferred). An event for an
    address two engagements both probed can therefore carry the other
    engagement's old value. §10.0 must say so, not claim the opposite."""
    sec = _section_10_0()
    assert "another scan's observation of it is never carried in." not in sec
    assert "Known limit: the report's Recent Lifecycle Changes section." in sec
    assert "one database per engagement" in sec
