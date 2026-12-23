"""Phase 262 HWSCOPE-01/02: stamping, fleet endpoint and two-engagement scoping;
later 262 plans append sections.

Stamping section: every hardware row written by a new scan records the key that
says which scan (``scan_run_id``) or sensor push (``push_payload_id``) wrote it,
set at the single ``persist_and_reconcile`` chokepoint (D-02).
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import run_scan
from quirk.db import get_session, init_db
from quirk.models import HardwareDevice
from quirk.scanner.hardware_drift import persist_and_reconcile

_RUN_SCAN_SRC = (Path(run_scan.__file__)).read_text(encoding="utf-8")


def _dev(host="10.0.0.1", port=22, **kw) -> HardwareDevice:
    defaults = dict(
        host=host,
        port=port,
        vendor="Cisco",
        pqc_status="unsupported",
        confidence="high",
        fingerprint_method="ssh_banner",
        probe_status="success",
        scanned_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    defaults.update(kw)
    return HardwareDevice(**defaults)


@pytest.fixture
def db_path(tmp_path):
    p = str(tmp_path / "scope.db")
    init_db(p)
    return p


def _rows(db_path):
    with get_session(db_path) as s:
        rows = s.query(HardwareDevice).order_by(HardwareDevice.id).all()
        return [(r.host, r.scan_run_id, r.push_payload_id) for r in rows]


def test_stamp_fill_if_none_sets_scan_run_id(db_path):
    fresh = _dev(host="10.0.0.1")
    keeps = _dev(host="10.0.0.2", scan_run_id="ORIGINAL")
    with get_session(db_path) as s:
        persist_and_reconcile(s, [fresh, keeps], None, scan_run_id="RUN-A")
    rows = {h: (r, p) for h, r, p in _rows(db_path)}
    assert rows["10.0.0.1"] == ("RUN-A", None)
    assert rows["10.0.0.2"] == ("ORIGINAL", None)


def test_stamp_push_payload_id(db_path):
    with get_session(db_path) as s:
        persist_and_reconcile(s, [_dev()], None, push_payload_id="PAYLOAD-1")
    assert _rows(db_path) == [("10.0.0.1", None, "PAYLOAD-1")]


def test_stamp_no_keys_leaves_rows_null(db_path):
    with get_session(db_path) as s:
        persist_and_reconcile(s, [_dev()], None)
    assert _rows(db_path) == [("10.0.0.1", None, None)]


def test_stamp_args_are_keyword_only():
    import inspect

    sig = inspect.signature(persist_and_reconcile)
    for name in ("scan_run_id", "push_payload_id"):
        assert sig.parameters[name].kind is inspect.Parameter.KEYWORD_ONLY


def _drive_ot(run_stats):
    with patch("run_scan.persist_and_reconcile", return_value=(0, [])) as mock_p, \
         patch("run_scan.get_session"), \
         patch("run_scan.build_ot_supplemental_endpoints", return_value=[]):
        run_scan.run_ot_supplemental_and_persist(
            targets=[],
            ssh_targets=[],
            confirmed_open_ports={},
            cfg=MagicMock(),
            hw_batch=[_dev()],
            run_stats=run_stats,
            error_endpoints=[],
            logger=MagicMock(),
            db_path="x.db",
        )
    return mock_p


def test_stamp_full_scan_caller_passes_started_utc():
    mock_p = _drive_ot({"started_utc": "2026-12-01T10:00:00"})
    assert mock_p.call_count == 1
    assert mock_p.call_args.kwargs["scan_run_id"] == "2026-12-01T10:00:00"


def test_stamp_snmp_sweep_caller_passes_started_utc():
    """The sweep's persist call carries run_stats' started_utc (source leg)."""
    start = _RUN_SCAN_SRC.index("def run_snmp_sweep_and_persist(")
    end = _RUN_SCAN_SRC.index("\ndef ", start + 10)
    body = _RUN_SCAN_SRC[start:end]
    m = re.search(r"persist_and_reconcile\((.*?)\n\s*\)\n", body, re.S)
    assert m, "persist_and_reconcile call not found in run_snmp_sweep_and_persist"
    assert 'scan_run_id=(run_stats or {}).get("started_utc")' in m.group(1)


def test_stamp_resumed_scan_keeps_original_id():
    """A --resume-scan-id continuation overwrites run_stats['started_utc'] with
    the original id BEFORE either persisting stage runs, so both stamp the
    original scan's id (source-order leg: main() cannot be driven to this stage
    without network)."""
    override = _RUN_SCAN_SRC.index('run_stats["started_utc"] = scan_run_id')
    for call in (
        "    run_ot_supplemental_and_persist(\n        targets=",
        "    run_snmp_sweep_and_persist(\n        cfg=cfg",
    ):
        at = _RUN_SCAN_SRC.index(call)
        assert at > override, call
    # behavioural leg: the resumed id flows through to the persist call
    assert _drive_ot({"started_utc": "ORIG-ISO"}).call_args.kwargs[
        "scan_run_id"
    ] == "ORIG-ISO"


def test_stamp_check_in_rows_carry_check_in_id_not_scan_id():
    scan_a = "2026-12-01T10:00:00"
    known = [_dev(scan_run_id=scan_a)]
    rebuilt = [_dev()]  # check-in builds NEW objects
    cfg = MagicMock()
    with patch("run_scan.get_session"), \
         patch("run_scan.latest_successful_hardware_devices", return_value=known), \
         patch("run_scan.check_in_fingerprint_devices", return_value=rebuilt), \
         patch("run_scan.persist_and_reconcile", return_value=(0, [])) as mock_p:
        run_scan.run_check_in(cfg, MagicMock(), MagicMock())
    stamped = mock_p.call_args.kwargs["scan_run_id"]
    assert stamped and stamped != scan_a
    assert all(d.scan_run_id is None for d in rebuilt)


def test_stamp_check_in_end_to_end_row_differs_from_scan_a(db_path):
    with get_session(db_path) as s:
        persist_and_reconcile(s, [_dev()], None, scan_run_id="SCAN-A")
        persist_and_reconcile(s, [_dev()], None, scan_run_id="2026-12-05T00:00:00")
    ids = [r for _h, r, _p in _rows(db_path)]
    assert ids == ["SCAN-A", "2026-12-05T00:00:00"]


def test_stamp_console_ingest_uses_payload_id(tmp_path, monkeypatch):
    from quirk.cli.console_cmd import SKIP_PUSH_CHECK_FOR_TESTS, _ingest_envelope
    from tests.test_hardware_sensor_ingest import (
        _device_dict,
        _hw_rows,
        _make_envelope,
        _seed_sensor,
    )

    db_path = str(tmp_path / "ing.db")
    init_db(db_path)
    sensor_id = str(uuid.uuid4())
    _seed_sensor(db_path, sensor_id)
    monkeypatch.setattr("quirk.dashboard.api.deps._default_db_path", lambda: db_path)
    dev = _device_dict(host="10.0.0.77")
    dev["scan_run_id"] = "FORGED-SCAN"
    dev["push_payload_id"] = "FORGED-PAYLOAD"
    env = _make_envelope(sensor_id, hardware_devices=[dev])
    _ingest_envelope(
        env, config_path="", skip_replay_window=True,
        push_body=SKIP_PUSH_CHECK_FOR_TESTS,
    )
    rows = _hw_rows(db_path, host="10.0.0.77", port=dev["port"])
    assert len(rows) == 1
    assert rows[0].push_payload_id == env["payload_id"]
    assert rows[0].scan_run_id is None


# ---------------------------------------------------------------------------
# Fleet (Phase 262 D-07 / D-08 / D-04)
# ---------------------------------------------------------------------------


def _fleet_dev(host, **kw) -> HardwareDevice:
    return _dev(host=host, **kw)


def _kind(**kw):
    from quirk.dashboard.api.hardware_findings import project_fleet_findings

    items = project_fleet_findings([_fleet_dev("10.9.9.9", **kw)])
    assert len(items) == 1
    return items[0]


def test_fleet_last_seen_kind_scan():
    f = _kind(scan_run_id="2026-12-01T00:00:00")
    assert f.last_seen_kind == "scan"
    assert f.scan_run_id == "2026-12-01T00:00:00"
    assert f.push_payload_id is None
    assert f.scanned_at.endswith("+00:00")


def test_fleet_last_seen_kind_check_in():
    f = _kind(scan_run_id="checkin-1", is_partial_scan=True)
    assert f.last_seen_kind == "check_in"
    assert f.scan_run_id == "checkin-1"


def test_fleet_last_seen_kind_sensor_push():
    f = _kind(push_payload_id="payload-1")
    assert f.last_seen_kind == "sensor_push"
    assert f.push_payload_id == "payload-1"


def test_fleet_last_seen_kind_unrecorded():
    f = _kind()
    assert f.last_seen_kind == "unrecorded"
    assert f.scan_run_id is None and f.push_payload_id is None


def test_fleet_projection_keeps_hardware_finding_fields():
    from quirk.dashboard.api.hardware_findings import (
        project_fleet_findings,
        project_hardware_findings,
    )

    devs = [_fleet_dev("10.1.1.1", scan_run_id="s1"), _fleet_dev("10.1.1.2")]
    base = {(f.host, f.port): f.model_dump() for f in project_hardware_findings(devs)}
    fleet = project_fleet_findings(devs)
    assert len(fleet) == 2
    for f in fleet:
        dumped = f.model_dump()
        for key, value in base[(f.host, f.port)].items():
            assert dumped[key] == value, key


def _client_and_session():
    from tests.test_dashboard_api import _drift_client_and_session

    return _drift_client_and_session()


def _seed(Session, host, **kw):
    from tests.test_dashboard_api import _seed_hw_device

    kw.setdefault("scanned_at", datetime.now(timezone.utc).replace(tzinfo=None))
    _seed_hw_device(Session, host=host, port=kw.pop("port", 22), **kw)


def test_fleet_endpoint_lists_all_scans_and_legacy_rows():
    from datetime import timedelta

    client, Session = _client_and_session()
    t0 = datetime.now(timezone.utc).replace(tzinfo=None)
    _seed(Session, "10.2.0.1", scan_run_id="scan-A", scanned_at=t0)
    _seed(Session, "10.2.0.2", push_payload_id="push-1", scanned_at=t0)
    _seed(Session, "10.2.0.3", scanned_at=t0)  # legacy NULL keys
    _seed(Session, "10.2.0.1", scan_run_id="checkin-1", is_partial_scan=True,
          scanned_at=t0 + timedelta(minutes=5))
    resp = client.get("/api/hardware/fleet")
    assert resp.status_code == 200
    devs = resp.json()["devices"]
    by_host = {d["host"]: d for d in devs}
    assert set(by_host) == {"10.2.0.1", "10.2.0.2", "10.2.0.3"}
    assert by_host["10.2.0.3"]["last_seen_kind"] == "unrecorded"
    assert by_host["10.2.0.2"]["last_seen_kind"] == "sensor_push"
    assert by_host["10.2.0.1"]["last_seen_kind"] == "check_in"
    assert by_host["10.2.0.1"]["scan_run_id"] == "checkin-1"


def test_fleet_endpoint_empty_db_returns_200_empty():
    client, _ = _client_and_session()
    resp = client.get("/api/hardware/fleet")
    assert resp.status_code == 200
    assert resp.json() == {"devices": []}


def test_fleet_endpoint_requires_auth(monkeypatch):
    monkeypatch.setenv("QUIRK_API_TOKEN", "test-token")
    client, _ = _client_and_session()
    resp = client.get("/api/hardware/fleet")
    assert resp.status_code in (401, 403)


def test_fleet_endpoint_projection_error_returns_empty():
    client, Session = _client_and_session()
    _seed(Session, "10.3.0.1", scan_run_id="s")
    with patch(
        "quirk.dashboard.api.routes.hardware_drift.project_fleet_findings",
        side_effect=RuntimeError("boom"),
    ):
        resp = client.get("/api/hardware/fleet")
    assert resp.status_code == 200
    assert resp.json() == {"devices": []}


# ---------------------------------------------------------------------------
# Phase 262 D-13: two-engagement integration suite
#
# One file-backed DB holds scan A (hardware), scan B (TLS only, later: the
# LEDGER 261209 reproduction), a sensor push with hardware, legacy NULL-key
# rows on other hosts, and a check-in row for one of scan A's devices written
# after scan A. Every per-scan surface must list exactly its own devices; the
# fleet must list them all.
# ---------------------------------------------------------------------------

import datetime as _dt
import json as _json
from types import SimpleNamespace as _NS

RUN_A = "2026-12-21T10:00:00"
RUN_B = "2026-12-21T10:03:00"
RUN_CHECKIN = "2026-12-21T10:20:00"
RUN_OTHER = "2026-11-02T09:00:00"
PUSH_ID = "payload-262-sensor"
SENSOR_ID = "00000000-0000-4000-8000-000000000262"

T_A = _dt.datetime(2026, 12, 21, 10, 0, 5)
T_B = _dt.datetime(2026, 12, 21, 10, 3, 0)
T_LEGACY_HW = _dt.datetime(2026, 12, 21, 10, 10, 0)
T_CHECKIN = _dt.datetime(2026, 12, 21, 10, 20, 5)
T_SENSOR = _dt.datetime(2026, 12, 21, 9, 30, 0)
T_LEGACY_EP = _dt.datetime(2026, 12, 1, 8, 0, 0)

A_CISCO = "10.20.1.1"
A_GATEWAY = "10.20.2.1"
A_BACKEND = "10.20.2.2"
SENSOR_DEV = "10.30.1.1"
LEGACY_GATEWAY = "10.40.1.1"
LEGACY_BACKEND = "10.40.1.2"

A_HOSTS = {A_CISCO, A_GATEWAY, A_BACKEND}
OTHER_HOSTS = {SENSOR_DEV, LEGACY_GATEWAY, LEGACY_BACKEND}
LEGACY_LABEL = "Scan not recorded (before 5.33)"
_EOL = _dt.date(2027, 6, 1)

_IOS_SYSDESCR = "Cisco IOS Software, Version 15.2(4)M3, RELEASE SOFTWARE (fc2)"


def _hw(host, *, port=22, vendor, pqc="unsupported", scanned_at, **kw):
    base = dict(
        host=host, port=port, vendor=vendor, pqc_status=pqc, confidence="high",
        fingerprint_method="snmp_sysdescr", scanned_at=scanned_at,
        probe_status="success", eol_date=_EOL,
    )
    base.update(kw)
    return HardwareDevice(**base)


def _ep(host, ts, **kw):
    from quirk.models import CryptoEndpoint

    base = dict(host=host, port=443, protocol="TLS", severity="LOW", scanned_at=ts)
    base.update(kw)
    return CryptoEndpoint(**base)


def _seed_two_engagement_db(path: str) -> str:
    from quirk.models import (
        HardwareDriftEvent,
        Sensor,
        SensorPush,
        VendorPqcTrendEvent,
    )

    init_db(path)
    arp = _json.dumps([{"target_ip": A_BACKEND, "mac": "aa:bb:cc:dd:ee:01"}])
    legacy_arp = _json.dumps([{"target_ip": LEGACY_BACKEND, "mac": "aa:bb:cc:dd:ee:02"}])
    with get_session(path) as s:
        # scan A: endpoints + three devices (Cisco IOS with CVE fields, and a
        # gateway/backend pair that yields a confirmed hardware bridge edge)
        s.add(_ep("a.example.test", T_A, scan_run_id=RUN_A))
        # two earlier rows of scan A itself (a resumed scan keeps its id):
        # the in-scope history the report derives A's drift from (D-05
        # amendment, review WR-02)
        for back, tier in ((2, "Tier 1"), (1, "Tier N/A")):
            s.add(_hw(A_CISCO, vendor="Cisco", pqc="partial", model="ModelA",
                      scanned_at=T_A - _dt.timedelta(seconds=back), scan_run_id=RUN_A,
                      firmware_version="15.2(4)M3", firmware_os_family="IOS",
                      snmp_sysdescr=_IOS_SYSDESCR, remediation_tier=tier))
        s.add(_hw(A_CISCO, vendor="Cisco", pqc="partial", model="ModelA",
                  scanned_at=T_A, scan_run_id=RUN_A,
                  firmware_version="15.2(4)M3", firmware_os_family="IOS",
                  snmp_sysdescr=_IOS_SYSDESCR))
        s.add(_hw(A_GATEWAY, port=502, vendor="Schneider Electric", pqc="supported",
                  scanned_at=T_A, scan_run_id=RUN_A, bridge_evidence_json=arp))
        s.add(_hw(A_BACKEND, port=502, vendor="Legacy Corp", pqc="unsupported",
                  model="BackendA", scanned_at=T_A, scan_run_id=RUN_A))
        # an unrelated earlier engagement probed the same device in the SAME
        # second and was inserted later (higher id): only the scan filter on
        # the outer query keeps it from replacing scan A's row
        s.add(_hw(A_BACKEND, port=502, vendor="Legacy Corp", pqc="unsupported",
                  model="OtherEngagement", scanned_at=T_A, scan_run_id=RUN_OTHER))
        # scan B: TLS only, later (the LEDGER 261209 reproduction)
        s.add(_ep("b.example.test", T_B, scan_run_id=RUN_B))
        # sensor push with hardware (push_payload_id), endpoints carry the key
        s.add(Sensor(sensor_id=SENSOR_ID, segment="seg", enrolled_at=T_SENSOR,
                     expected_cadence_minutes=60))
        s.add(SensorPush(payload_id=PUSH_ID, sensor_id=SENSOR_ID, received_at=T_SENSOR))
        s.add(_ep("s.example.test", T_SENSOR, sensor_id=SENSOR_ID,
                  push_payload_id=PUSH_ID))
        s.add(_hw(SENSOR_DEV, vendor="Juniper", pqc="partial",
                  scanned_at=T_SENSOR + _dt.timedelta(seconds=1),
                  push_payload_id=PUSH_ID))
        # legacy NULL-key rows on other hosts, newer than scan A
        s.add(_ep("old.example.test", T_LEGACY_EP))  # NULL scan_run_id/push id
        s.add(_hw(LEGACY_GATEWAY, vendor="Fortinet", pqc="supported",
                  scanned_at=T_LEGACY_HW, bridge_evidence_json=legacy_arp))
        s.add(_hw(LEGACY_BACKEND, vendor="Palo Alto", pqc="unsupported",
                  scanned_at=T_LEGACY_HW))
        # check-in row for scan A's Cisco device, written after scan A
        s.add(_hw(A_CISCO, vendor="Cisco", pqc="partial", model="ModelCheckin",
                  scanned_at=T_CHECKIN, scan_run_id=RUN_CHECKIN,
                  is_partial_scan=True))
        # drift + vendor trend events: A's device, and vendors only the
        # legacy rows (Fortinet) / the sensor push (Juniper) have
        s.add(HardwareDriftEvent(host=A_CISCO, port=22, event_type="model_change",
                                 old_value="x", new_value="y", detected_at=T_A))
        s.add(HardwareDriftEvent(host=LEGACY_GATEWAY, port=22,
                                 event_type="model_change", old_value="x",
                                 new_value="y", detected_at=T_LEGACY_HW))
        for vendor, ts in (("Cisco", T_A), ("Fortinet", T_LEGACY_HW),
                           ("Juniper", T_SENSOR)):
            s.add(VendorPqcTrendEvent(vendor=vendor, event_type="pqc_status_change",
                                      old_value="a", new_value="b", detected_at=ts))
        s.commit()
    return path


@pytest.fixture
def two_db(tmp_path):
    return _seed_two_engagement_db(str(tmp_path / "two.db"))


def _write_scan(tmp_path, db_path, run_id, monkeypatch):
    """Run the real writer for one scan; return (exec_content, outdir).

    HTML/JSON/XML are rendered for real; PDF and DOCX are stubbed out (they
    render from the same exec_content captured here).
    """
    import quirk.reports.writer as w

    captured = {}
    real_html = w.render_html_report

    def _html(**kw):
        captured["ec"] = kw["exec_content"]
        return real_html(**kw)

    monkeypatch.setattr(w, "render_html_report", _html)
    monkeypatch.setattr(w, "render_pdf_report", lambda **kw: False)
    monkeypatch.setattr(w, "render_docx_report", lambda *a, **kw: False)
    outdir = tmp_path / ("out_" + re.sub(r"\W", "_", run_id))
    cfg = _NS(
        output=_NS(directory=str(outdir), db_path=db_path),
        assessment=_NS(name="t", report_owner="o", data_classification="Internal",
                       timezone="UTC"),
        intelligence=_NS(profile="balanced", calibration_overrides=None),
    )
    w.write_reports(cfg, endpoints=[], findings=[], run_stats={"started_utc": run_id})
    assert "ec" in captured, "report renderer was never reached"
    return captured["ec"], outdir


def _cbom_hw_hosts(path) -> set:
    bom = _json.loads(Path(path).read_text(encoding="utf-8"))
    hosts = set()
    for comp in bom.get("components", []):
        ref = comp.get("bom-ref", "")
        if ref.startswith("hw/device/"):
            hosts.add(ref[len("hw/device/"):].rsplit(":", 1)[0])
    return hosts


def _all_output_bytes(outdir: Path) -> dict:
    files = [p for p in outdir.rglob("*") if p.is_file()]
    assert files, "writer produced no output files"
    return {p.name: p.read_bytes() for p in files}


def _assert_no_forbidden(blobs: dict, forbidden):
    for name, data in blobs.items():
        for needle in forbidden:
            assert needle.encode() not in data, f"{needle!r} leaked into {name}"


def _cbom_path(outdir: Path) -> Path:
    found = sorted(outdir.rglob("*.cbom.json")) or sorted(outdir.rglob("*cbom*.json"))
    assert found, "no CBOM json written"
    return found[0]


def test_two_engagement_writer_scan_a_lists_only_scan_a_devices(
    tmp_path, two_db, monkeypatch
):
    ec, outdir = _write_scan(tmp_path, two_db, RUN_A, monkeypatch)
    assert {d["host"] for d in ec.hardware_devices} == A_HOSTS
    # EOL forecast is built from the same set: only the 3 scan-A devices
    assert ec.eol_forecast["total_devices_with_eol"] == 3
    # Cisco carries its CVE fields from scan A's own row (not the check-in)
    cisco = next(d for d in ec.hardware_devices if d["host"] == A_CISCO)
    assert cisco["model"] == "ModelA"
    backend = next(d for d in ec.hardware_devices if d["host"] == A_BACKEND)
    assert backend["model"] == "BackendA"  # not the same-second other-engagement row
    assert cisco["cve_matches"], "CVE correlation lost on the per-scan advisory"
    # drift + vendor trends: A's device and vendor only
    assert {r["host"] for r in ec.hardware_drift_events} == {A_CISCO}
    assert [(r["event_type"], r["old_value"], r["new_value"])
            for r in ec.hardware_drift_events] == [("tier_crossing", "Tier 1", "Tier N/A")]
    assert {r["vendor"] for r in ec.vendor_pqc_trends} == {"Cisco"}
    # per-scan CBOM DEVICE components: exactly A's devices
    assert _cbom_hw_hosts(_cbom_path(outdir)) == A_HOSTS
    blobs = _all_output_bytes(outdir)
    _assert_no_forbidden(blobs, sorted(OTHER_HOSTS) + [LEGACY_LABEL])


def test_two_engagement_writer_scan_b_lists_no_hardware(
    tmp_path, two_db, monkeypatch
):
    ec, outdir = _write_scan(tmp_path, two_db, RUN_B, monkeypatch)
    assert ec.hardware_devices == []
    assert ec.eol_forecast["total_devices_with_eol"] == 0
    assert ec.hardware_drift_events == []
    assert ec.vendor_pqc_trends == []
    assert _cbom_hw_hosts(_cbom_path(outdir)) == set()
    blobs = _all_output_bytes(outdir)
    _assert_no_forbidden(blobs, sorted(A_HOSTS | OTHER_HOSTS) + [LEGACY_LABEL])


def test_two_engagement_writer_without_scan_id_lists_no_hardware(
    tmp_path, two_db, monkeypatch
):
    ec, outdir = _write_scan(tmp_path, two_db, "", monkeypatch)
    assert ec.hardware_devices == []
    assert ec.hardware_drift_events == []
    assert _cbom_hw_hosts(_cbom_path(outdir)) == set()
    _assert_no_forbidden(_all_output_bytes(outdir), sorted(A_HOSTS | OTHER_HOSTS))


def test_two_engagement_merged_cbom_lists_only_union_devices(tmp_path, two_db):
    from quirk.merge.scan import merge_scan

    outdir = tmp_path / "merged"
    outdir.mkdir()
    with get_session(two_db) as db:
        result = merge_scan(db, stale_days=30, output_dir=str(outdir))
        db.commit()
    path = result["cbom_json_path"]
    assert path
    # union = sensor push + scan A + scan B local rows: A's devices + the
    # sensor device; never the legacy rows, never the check-in row's key
    assert _cbom_hw_hosts(path) == A_HOSTS | {SENSOR_DEV}
    text = Path(path).read_text(encoding="utf-8")
    for needle in (LEGACY_GATEWAY, LEGACY_BACKEND, LEGACY_LABEL, "ModelCheckin"):
        assert needle not in text


def test_two_engagement_exposure_edges_scoped(two_db):
    from quirk.intelligence.exposure_map import derive_exposure_map

    def _hw_edges(run_id):
        with get_session(two_db) as s:
            m = derive_exposure_map(s, scan_run_id=run_id)
        return [e for e in m["edges"] if e["edge_type"] == "hardware_bridge"]

    assert _hw_edges(RUN_B) == []
    a_edges = _hw_edges(RUN_A)
    assert len(a_edges) == 1
    assert {a_edges[0]["source"], a_edges[0]["target"]} == {A_GATEWAY, A_BACKEND}
    for edge in a_edges:
        assert LEGACY_GATEWAY not in edge["evidence"]
        assert LEGACY_BACKEND not in edge["evidence"]


# ---- /api/scan/latest sessions and the fleet endpoint (D-05, D-07, D-04) ----


@pytest.fixture
def two_client(two_db):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db

    engine = create_engine(
        f"sqlite:///{two_db}", connect_args={"check_same_thread": False}
    )
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _override():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override
    yield TestClient(app, headers={"X-Quirk-Request": "1"})
    engine.dispose()


def _latest(client, scan_id):
    resp = client.get("/api/scan/latest", params={"scan_id": scan_id})
    assert resp.status_code == 200, resp.text
    return resp


def _hw_hosts(body) -> tuple:
    return (
        {f["host"] for f in body["hardware_findings"]},
        {c["host"] for c in body["hardware_devices"]},
    )


def test_two_engagement_scan_latest_scan_a(two_client):
    body = _latest(two_client, RUN_A).json()
    assert _hw_hosts(body) == (A_HOSTS, A_HOSTS)
    backend = next(f for f in body["hardware_findings"] if f["host"] == A_BACKEND)
    assert backend["model"] == "BackendA"
    for needle in sorted(OTHER_HOSTS) + [LEGACY_LABEL]:
        assert needle not in _latest(two_client, RUN_A).text


def test_two_engagement_scan_latest_scan_b(two_client):
    resp = _latest(two_client, RUN_B)
    body = resp.json()
    assert body["hardware_findings"] == []
    assert body["hardware_devices"] == []
    for needle in sorted(A_HOSTS | OTHER_HOSTS) + [LEGACY_LABEL]:
        assert needle not in resp.text


def test_two_engagement_scan_latest_sensor_session(two_client):
    resp = _latest(two_client, T_SENSOR.isoformat())
    assert _hw_hosts(resp.json()) == ({SENSOR_DEV}, {SENSOR_DEV})
    for needle in sorted(A_HOSTS | {LEGACY_GATEWAY, LEGACY_BACKEND}):
        assert needle not in resp.text


def test_two_engagement_scan_latest_legacy_session(two_client):
    resp = _latest(two_client, T_LEGACY_EP.isoformat())
    body = resp.json()
    assert body["hardware_findings"] == []
    assert body["hardware_devices"] == []
    for needle in sorted(A_HOSTS | OTHER_HOSTS) + [LEGACY_LABEL]:
        assert needle not in resp.text


def _client_for(path):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db

    engine = create_engine(
        f"sqlite:///{path}", connect_args={"check_same_thread": False}
    )
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _override():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override
    return TestClient(app, headers={"X-Quirk-Request": "1"}), engine


def test_scan_latest_sensor_bracket_excludes_keyed_local_scan_hardware(tmp_path):
    """262 review WR-03: a keyed local scan that finished inside the
    SESSION_BRACKET of a later sensor push lands in the latest-session
    endpoint list (the bracket has no scan_run_id filter). Its hardware must
    not be listed on the sensor session: D-05 scopes a sensor-origin session
    by its endpoints' push_payload_ids only."""
    from quirk.models import Sensor, SensorPush

    path = str(tmp_path / "bracket.db")
    init_db(path)
    t_local = _dt.datetime(2026, 12, 21, 11, 0, 0)
    t_push = t_local + _dt.timedelta(minutes=2)
    local_dev, sensor_dev = "10.50.1.1", "10.60.1.1"
    with get_session(path) as s:
        s.add(_ep("local.example.test", t_local, scan_run_id=RUN_A))
        s.add(_hw(local_dev, vendor="Cisco", scanned_at=t_local, scan_run_id=RUN_A))
        s.add(Sensor(sensor_id=SENSOR_ID, segment="seg", enrolled_at=t_push,
                     expected_cadence_minutes=60))
        s.add(SensorPush(payload_id=PUSH_ID, sensor_id=SENSOR_ID, received_at=t_push))
        s.add(_ep("s.example.test", t_push, sensor_id=SENSOR_ID,
                  push_payload_id=PUSH_ID))
        s.add(_hw(sensor_dev, vendor="Juniper", scanned_at=t_push,
                  push_payload_id=PUSH_ID))
        s.commit()

    client, engine = _client_for(path)
    try:
        resp = client.get("/api/scan/latest")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        # precondition: the bracket really did pull the keyed local endpoint in
        assert body["meta"]["total_endpoints"] == 2
        assert _hw_hosts(body) == ({sensor_dev}, {sensor_dev})
        assert local_dev not in resp.text
    finally:
        engine.dispose()


def test_two_engagement_fleet_lists_everything_labelled(two_client):
    resp = two_client.get("/api/hardware/fleet")
    assert resp.status_code == 200
    by_host = {d["host"]: d for d in resp.json()["devices"]}
    assert set(by_host) == A_HOSTS | OTHER_HOSTS
    # the check-in row is the newest observation of A's Cisco device
    assert by_host[A_CISCO]["last_seen_kind"] == "check_in"
    assert by_host[A_CISCO]["scan_run_id"] == RUN_CHECKIN
    assert by_host[SENSOR_DEV]["last_seen_kind"] == "sensor_push"
    assert by_host[SENSOR_DEV]["push_payload_id"] == PUSH_ID
    assert by_host[LEGACY_GATEWAY]["last_seen_kind"] == "unrecorded"
    assert by_host[LEGACY_BACKEND]["last_seen_kind"] == "unrecorded"
    assert by_host[A_GATEWAY]["last_seen_kind"] == "scan"
