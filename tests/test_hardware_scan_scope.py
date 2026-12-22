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
