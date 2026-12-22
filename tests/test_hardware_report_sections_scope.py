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


def _history(host, run, ts, model):
    """Three rows of one scan for one device: Tier 1 then Tier 3 twice, so
    the in-scope N-of-M window confirms a tier_crossing ending at ``ts``."""
    rows = []
    for i, tier in enumerate(("Tier 1", "Tier 3", "Tier 3")):
        d = _dev(host, "Cisco", run, ts - dt.timedelta(seconds=2 - i), model=model)
        d.remediation_tier = tier
        rows.append(d)
    return rows


def _seed_drift(p):
    with get_session(p) as s:
        s.add_all(_history("10.0.0.1", RUN_A, T_A, "ModelA"))
        s.add_all(_history("10.0.0.2", RUN_C, T_C, "ModelC"))
        # later check-in row for D1 carrying a different model, other scan key
        s.add(_dev("10.0.0.1", "Cisco", "other", dt.datetime(2026, 12, 22), model="ModelZ"))
        # persisted fleet events are never read by the per-scan report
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
    assert [(r["host"], r["port"], r["event_type"]) for r in rows] == [
        ("10.0.0.1", 443, "tier_crossing")
    ]
    assert rows[0]["model"] == "ModelA"
    assert rows[0]["detected_at"] == T_A.isoformat()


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


def test_doc_section_10_0_states_drift_section_uses_this_scans_rows_only():
    """D-05 amendment (2026-12-22): the report derives drift from this scan's
    own rows, so the shared-address limit the review documented is gone.
    §10.0 must state the fixed behaviour and its cost, not the old limit."""
    sec = _section_10_0()
    assert "another scan's observation of it is never carried in." not in sec
    assert "Known limit: the report's Recent Lifecycle Changes section." not in sec
    assert "one database per engagement" not in sec
    assert "compares this scan's own rows only" in sec
    assert "recorded a device more than once" in sec


# ---- 262 review WR-02 (code half): drift never crosses engagements ------
#
# Ledger 261221-report-drift-events-cross-engagements-shared-address. Two
# engagements in one database probe the same private host:port. The
# fleet-wide reconcile (persist_and_reconcile) records a tier_crossing whose
# old_value is engagement A's observation; engagement B's report must not
# show it. The report derives drift from this scan's own rows only (D-05
# amendment, 2026-12-22).

SHARED = "10.0.0.1"


def _tier_dev(host, tier, ts, run, port=22, model=None):
    return HardwareDevice(
        host=host, port=port, vendor="Cisco", model=model,
        pqc_status="unsupported", confidence="high", fingerprint_method="ssh_banner",
        scanned_at=ts, probe_status="success", scan_run_id=run, remediation_tier=tier,
    )


def _now():
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, microsecond=0)


def test_drift_two_engagements_sharing_host_port_do_not_cross(tmp_path, monkeypatch):
    from quirk.scanner.hardware_drift import persist_and_reconcile

    p = _db(tmp_path)
    base = _now() - dt.timedelta(hours=3)
    scans = (
        ("ENG-A-RUN-1", "Tier 1", base),                         # engagement A
        ("ENG-B-RUN-1", "Tier 3", base + dt.timedelta(hours=1)),  # engagement B
        ("ENG-B-RUN-2", "Tier 3", base + dt.timedelta(hours=2)),  # engagement B
    )
    for run, tier, ts in scans:
        with get_session(p) as s:
            persist_and_reconcile(s, [_tier_dev(SHARED, tier, ts, run)], None, scan_run_id=run)
    # precondition: the fleet reconcile did build the cross-engagement event
    with get_session(p) as s:
        fleet = [(e.event_type, e.old_value, e.new_value) for e in s.query(HardwareDriftEvent).all()]
    assert ("tier_crossing", "Tier 1", "Tier 3") in fleet
    rows = _write(tmp_path, p, "ENG-B-RUN-2", monkeypatch)
    assert [r for r in rows if r["old_value"] == "Tier 1"] == [], rows
    assert rows == []


def test_drift_same_scan_rows_still_report_change_per_device(tmp_path, monkeypatch):
    """Drift inside one scan's own rows (for example a resumed scan, which
    keeps its scan_run_id) is still reported, per device at that device's own
    newest scanned_at, and another engagement's row in between is ignored."""
    p = _db(tmp_path)
    t0 = dt.datetime(2026, 12, 21, 10, 0, 0)
    with get_session(p) as s:
        for host, offset in ((SHARED, 0), ("10.0.0.9", -2)):
            for i, tier in enumerate(("Tier 1", "Tier 3", "Tier 3")):
                ts = t0 + dt.timedelta(minutes=i, seconds=offset)
                s.add(_tier_dev(host, tier, ts, RUN_A, model="ModelA"))
        # another engagement's row on the shared address, between A's rows
        s.add(_tier_dev(SHARED, "Tier 2", t0 + dt.timedelta(seconds=30), "ENG-OTHER",
                        model="OtherEngagement"))
        s.commit()
    rows = _write(tmp_path, p, RUN_A, monkeypatch)
    got = [(r["host"], r["event_type"], r["old_value"], r["new_value"]) for r in rows]
    assert got == [
        ("10.0.0.1", "tier_crossing", "Tier 1", "Tier 3"),
        ("10.0.0.9", "tier_crossing", "Tier 1", "Tier 3"),
    ]
    assert rows[1]["detected_at"] == (t0 + dt.timedelta(minutes=2, seconds=-2)).isoformat()
    assert {r["model"] for r in rows} == {"ModelA"}
