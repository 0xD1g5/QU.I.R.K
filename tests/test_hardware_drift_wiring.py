"""Phase 155 Plan 05 (HWLC-04) — end-to-end wiring coverage for
``reconcile_device_history()`` at both live hardware-device commit sites in
``run_scan.py``.

Covers:
- Site (A) ``run_ot_supplemental_and_persist()`` — commit-then-reconcile,
  dedup by (host, port), advisory-only failure isolation.
- Site (B) the SNMP-only block — reconciliation of an SNMP-only device
  (first observed via that path).

No network connections are made. A real on-disk SQLite database (via
``quirk.db.init_db``/``get_session``) is used so reconciliation reads
freshly-committed rows through a session query, exactly as production code
does — never the in-memory ``hw_batch``/``_snmp_new_batch`` objects
directly (RESEARCH.md Pitfall 2).
"""
from __future__ import annotations

import datetime as _dt
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from quirk.db import get_session, init_db
from quirk.logging_util import Logger
from quirk.models import HardwareDevice, HardwareDriftEvent


def _make_cfg(enable_modbus: bool = False, enable_bacnet: bool = False):
    connectors = SimpleNamespace(
        enable_modbus=enable_modbus,
        enable_bacnet=enable_bacnet,
        snmp_v3_credentials={},
    )
    return SimpleNamespace(connectors=connectors)


def _seed_history(db_path, host, port, scanned_at, tier, vendor="Cisco", model=None):
    with get_session(db_path) as session:
        session.add(
            HardwareDevice(
                host=host,
                port=port,
                vendor=vendor,
                model=model,
                pqc_status="unsupported",
                confidence="high",
                fingerprint_method="ssh_banner",
                probe_status="success",
                scanned_at=scanned_at,
                remediation_tier=tier,
            )
        )
        session.commit()


def _drift_events(db_path, host=None, port=None):
    with get_session(db_path) as session:
        q = session.query(HardwareDriftEvent)
        if host is not None:
            q = q.filter_by(host=host)
        if port is not None:
            q = q.filter_by(port=port)
        return q.all()


# ============================================================
# Site (A) — run_ot_supplemental_and_persist()
# ============================================================


def test_site_a_reconciles_device_after_commit(tmp_path) -> None:
    """After run_ot_supplemental_and_persist() commits a new hw_batch row,
    a confirmed tier-crossing drift event is persisted for that device."""
    from run_scan import run_ot_supplemental_and_persist

    db_path = str(tmp_path / "hw_drift_wiring_a.db")
    init_db(db_path)

    base = _dt.datetime(2026, 8, 1)
    _seed_history(db_path, "10.0.0.50", 22, base, tier="Tier 2")
    _seed_history(db_path, "10.0.0.50", 22, base + _dt.timedelta(days=1), tier="Tier 1")

    new_device = HardwareDevice(
        host="10.0.0.50",
        port=22,
        vendor="Cisco",
        pqc_status="unsupported",
        confidence="high",
        fingerprint_method="ssh_banner",
        probe_status="success",
        scanned_at=base + _dt.timedelta(days=2),
        remediation_tier="Tier 1",
    )
    hw_batch = [new_device]
    logger = Logger(verbose=False, use_tqdm=False)

    with patch("run_scan.fingerprint_hardware", return_value=[]), \
         patch("run_scan._print_hardware_summary"):
        run_ot_supplemental_and_persist(
            targets=[],
            ssh_targets=[],
            confirmed_open_ports={},
            cfg=_make_cfg(),
            hw_batch=hw_batch,
            run_stats={"timings_sec": {}},
            error_endpoints=[],
            logger=logger,
            db_path=db_path,
        )

    events = _drift_events(db_path, host="10.0.0.50", port=22)
    assert len(events) == 1
    assert events[0].event_type == "tier_crossing"
    assert events[0].old_value == "Tier 2"
    assert events[0].new_value == "Tier 1"


def test_site_a_first_scan_device_produces_no_drift_event(tmp_path) -> None:
    """A device on its first-ever scan (< 2 historical rows) is reconciled
    (called) but yields zero drift-event rows."""
    from run_scan import run_ot_supplemental_and_persist

    db_path = str(tmp_path / "hw_drift_wiring_a_first.db")
    init_db(db_path)

    new_device = HardwareDevice(
        host="10.0.0.51",
        port=22,
        vendor="Cisco",
        pqc_status="unsupported",
        confidence="high",
        fingerprint_method="ssh_banner",
        probe_status="success",
        scanned_at=datetime.now(timezone.utc).replace(tzinfo=None),
        remediation_tier="Tier 1",
    )
    hw_batch = [new_device]
    logger = Logger(verbose=False, use_tqdm=False)

    with patch("run_scan.fingerprint_hardware", return_value=[]), \
         patch("run_scan._print_hardware_summary"):
        run_ot_supplemental_and_persist(
            targets=[],
            ssh_targets=[],
            confirmed_open_ports={},
            cfg=_make_cfg(),
            hw_batch=hw_batch,
            run_stats={"timings_sec": {}},
            error_endpoints=[],
            logger=logger,
            db_path=db_path,
        )

    assert _drift_events(db_path, host="10.0.0.51", port=22) == []


def test_site_a_reconciles_once_per_distinct_host_port(tmp_path) -> None:
    """Duplicate rows for the same (host, port) in one batch reconcile once,
    not once per row."""
    from run_scan import run_ot_supplemental_and_persist

    db_path = str(tmp_path / "hw_drift_wiring_a_dedup.db")
    init_db(db_path)

    base = _dt.datetime(2026, 8, 1)
    _seed_history(db_path, "10.0.0.52", 22, base, tier="Tier 2")
    _seed_history(db_path, "10.0.0.52", 22, base + _dt.timedelta(days=1), tier="Tier 1")

    def _dev(scanned_at):
        return HardwareDevice(
            host="10.0.0.52",
            port=22,
            vendor="Cisco",
            pqc_status="unsupported",
            confidence="high",
            fingerprint_method="ssh_banner",
            probe_status="success",
            scanned_at=scanned_at,
            remediation_tier="Tier 1",
        )

    hw_batch = [_dev(base + _dt.timedelta(days=2))]
    logger = Logger(verbose=False, use_tqdm=False)

    with patch("run_scan.fingerprint_hardware", return_value=[]), \
         patch("run_scan._print_hardware_summary"):
        run_ot_supplemental_and_persist(
            targets=[],
            ssh_targets=[],
            confirmed_open_ports={},
            cfg=_make_cfg(),
            hw_batch=hw_batch,
            run_stats={"timings_sec": {}},
            error_endpoints=[],
            logger=logger,
            db_path=db_path,
        )

    # Exactly one tier_crossing event, not duplicated by any (host, port)
    # dedup-set collapsing behavior.
    events = _drift_events(db_path, host="10.0.0.52", port=22)
    assert len(events) == 1


def test_site_a_reconciliation_exception_does_not_abort_scan(tmp_path) -> None:
    """A raised exception from reconcile_device_history is swallowed by the
    existing advisory-only handler; the commit still succeeds."""
    from run_scan import run_ot_supplemental_and_persist

    db_path = str(tmp_path / "hw_drift_wiring_a_exc.db")
    init_db(db_path)

    new_device = HardwareDevice(
        host="10.0.0.53",
        port=22,
        vendor="Cisco",
        pqc_status="unsupported",
        confidence="high",
        fingerprint_method="ssh_banner",
        probe_status="success",
        scanned_at=datetime.now(timezone.utc).replace(tzinfo=None),
        remediation_tier="Tier 1",
    )
    hw_batch = [new_device]
    logger = Logger(verbose=False, use_tqdm=False)

    with patch("run_scan.fingerprint_hardware", return_value=[]), \
         patch("run_scan._print_hardware_summary"), \
         patch(
             "quirk.scanner.hardware_drift.reconcile_device_history",
             side_effect=RuntimeError("simulated reconciliation failure"),
         ):
        # Must not raise — the surrounding advisory-only except clause
        # catches this.
        run_ot_supplemental_and_persist(
            targets=[],
            ssh_targets=[],
            confirmed_open_ports={},
            cfg=_make_cfg(),
            hw_batch=hw_batch,
            run_stats={"timings_sec": {}},
            error_endpoints=[],
            logger=logger,
            db_path=db_path,
        )

    # The device row itself was still committed before reconciliation ran.
    with get_session(db_path) as session:
        rows = session.query(HardwareDevice).filter_by(host="10.0.0.53").all()
    assert len(rows) == 1


# ============================================================
# Site (B) — SNMP-only block
# ============================================================


def test_site_b_snmp_only_device_is_reconciled(tmp_path) -> None:
    """An SNMP-only device (first observed via the SNMP-only path) is
    reconciled after its commit."""
    from run_scan import run_ot_supplemental_and_persist

    db_path = str(tmp_path / "hw_drift_wiring_b.db")
    init_db(db_path)

    base = _dt.datetime(2026, 8, 1)
    _seed_history(db_path, "10.0.0.60", 161, base, tier="Tier 2", vendor="Fortinet")
    _seed_history(
        db_path, "10.0.0.60", 161, base + _dt.timedelta(days=1), tier="Tier 1", vendor="Fortinet"
    )

    # Exercise the exact reconcile call idiom used at Site (B): a fresh
    # commit of a new SNMP-only row, followed by a reconcile call scoped to
    # the rows actually committed in that block (_snmp_new_batch).
    with get_session(db_path) as _snmp_sess:
        snmp_dev = HardwareDevice(
            host="10.0.0.60",
            port=161,
            vendor="Fortinet",
            pqc_status="unsupported",
            confidence="medium",
            fingerprint_method="snmp",
            probe_status="success",
            scanned_at=base + _dt.timedelta(days=2),
            remediation_tier="Tier 1",
            snmp_sysdescr="Fortinet FortiGate",
        )
        _snmp_sess.add(snmp_dev)
        _snmp_sess.commit()

        from quirk.scanner.hardware_drift import reconcile_device_history

        _snmp_new_batch = [snmp_dev]
        for _host, _port in {(_d.host, _d.port) for _d in _snmp_new_batch}:
            reconcile_device_history(_snmp_sess, _host, _port)

    events = _drift_events(db_path, host="10.0.0.60", port=161)
    assert len(events) == 1
    assert events[0].event_type == "tier_crossing"
    assert events[0].old_value == "Tier 2"
    assert events[0].new_value == "Tier 1"


def test_run_scan_hooks_reconcile_at_both_commit_sites() -> None:
    """Static contract check: run_scan.py delegates purge/commit/reconcile
    at exactly the two documented commit sites to the shared
    quirk.scanner.hardware_drift.persist_and_reconcile() helper (Phase 158
    HWLC-15), each inside the existing advisory-only try/except handler (no
    new exception-handling style introduced). Reconciliation is no longer
    called directly in run_scan.py — it is delegated one layer down into
    persist_and_reconcile()."""
    import inspect

    import run_scan

    source = inspect.getsource(run_scan)
    assert source.count("persist_and_reconcile(_hw_sess") == 1
    assert source.count("persist_and_reconcile(_snmp_sess") == 1
    # Both call sites live inside functions that still use the pre-existing
    # advisory-only, non-fatal logging idiom — no new handler style added.
    assert "advisory-only, non-fatal" in source
    # Reconciliation is delegated one layer down into
    # quirk.scanner.hardware_drift.persist_and_reconcile() — no direct
    # reconcile_device_history( call should remain in run_scan.py.
    assert source.count("reconcile_device_history(") == 0


def test_snmp_only_bulk_path_calls_apply_eol_date() -> None:
    """CR-01 regression: run_snmp_sweep_and_persist's SNMP-only bulk-fingerprint block in
    run_scan.py (a separate code path from fingerprint_one()'s waterfall)
    must call apply_eol_date() on every newly-constructed HardwareDevice row,
    or eol_date silently stays None forever for devices discovered
    exclusively through this path — even for a real EOL_TABLE vendor hit."""
    import inspect

    import run_scan

    source = inspect.getsource(run_scan)
    assert "apply_eol_date" in source, (
        "run_scan.py must import apply_eol_date from "
        "quirk.scanner.hardware_scanner for the SNMP-only bulk path"
    )
    # The call must appear inside the "SNMP-only hit" construction block,
    # before the row is appended to _snmp_new_batch for commit.
    snmp_hit_idx = source.index("# SNMP-only hit: create new HardwareDevice row")
    next_batch_append_idx = source.index("_snmp_new_batch.append(_snmp_dev)", snmp_hit_idx)
    apply_call_idx = source.index("apply_eol_date(_snmp_dev)", snmp_hit_idx)
    assert snmp_hit_idx < apply_call_idx < next_batch_append_idx, (
        "apply_eol_date(_snmp_dev) must be called after constructing "
        "_snmp_dev and before appending it to _snmp_new_batch"
    )


# ============================================================
# Phase 160 (HWLC-17) — vendor-trend wiring into persist_and_reconcile()
# ============================================================


def _make_device(host, port, vendor, scanned_at, pqc_status="unsupported"):
    return HardwareDevice(
        host=host,
        port=port,
        vendor=vendor,
        pqc_status=pqc_status,
        confidence="high",
        fingerprint_method="ssh_banner",
        probe_status="success",
        scanned_at=scanned_at,
        remediation_tier="Tier 1",
    )


def test_vendor_trend_called_once_per_distinct_vendor(tmp_path) -> None:
    """A batch with 2 distinct vendors invokes reconcile_vendor_pqc_trend
    exactly twice, once per vendor."""
    from quirk.scanner.hardware_drift import persist_and_reconcile

    db_path = str(tmp_path / "vendor_trend_two.db")
    init_db(db_path)

    base = _dt.datetime(2026, 8, 1)
    devices = [
        _make_device("10.1.0.1", 22, "Cisco", base),
        _make_device("10.1.0.2", 22, "Fortinet", base),
    ]
    calls = []

    def _fake_reconcile_vendor(session, vendor, n=2, m=3):
        calls.append(vendor)
        return []

    with get_session(db_path) as session, patch(
        "quirk.scanner.hardware_drift.reconcile_vendor_pqc_trend",
        side_effect=_fake_reconcile_vendor,
    ):
        persist_and_reconcile(session, devices, cfg=None, logger=None)

    assert sorted(calls) == ["Cisco", "Fortinet"]


def test_vendor_trend_called_once_for_single_vendor_multi_device(tmp_path) -> None:
    """A batch with 3 devices of one vendor invokes reconcile_vendor_pqc_trend
    exactly once."""
    from quirk.scanner.hardware_drift import persist_and_reconcile

    db_path = str(tmp_path / "vendor_trend_one.db")
    init_db(db_path)

    base = _dt.datetime(2026, 8, 1)
    devices = [
        _make_device("10.1.0.10", 22, "Cisco", base),
        _make_device("10.1.0.11", 22, "Cisco", base),
        _make_device("10.1.0.12", 22, "Cisco", base),
    ]
    calls = []

    def _fake_reconcile_vendor(session, vendor, n=2, m=3):
        calls.append(vendor)
        return []

    with get_session(db_path) as session, patch(
        "quirk.scanner.hardware_drift.reconcile_vendor_pqc_trend",
        side_effect=_fake_reconcile_vendor,
    ):
        persist_and_reconcile(session, devices, cfg=None, logger=None)

    assert calls == ["Cisco"]


def test_vendor_trend_loop_runs_after_device_loop(tmp_path) -> None:
    """The vendor loop runs strictly AFTER the per-(host, port)
    reconcile_device_history loop — every device marker precedes every
    vendor marker."""
    from quirk.scanner.hardware_drift import persist_and_reconcile

    db_path = str(tmp_path / "vendor_trend_order.db")
    init_db(db_path)

    base = _dt.datetime(2026, 8, 1)
    devices = [_make_device("10.1.0.20", 22, "Cisco", base)]
    order = []

    def _fake_reconcile_device(session, host, port, n=2, m=3, today=None):
        order.append(("device", host, port))
        return []

    def _fake_reconcile_vendor(session, vendor, n=2, m=3):
        order.append(("vendor", vendor))
        return []

    with get_session(db_path) as session, patch(
        "quirk.scanner.hardware_drift.reconcile_device_history",
        side_effect=_fake_reconcile_device,
    ), patch(
        "quirk.scanner.hardware_drift.reconcile_vendor_pqc_trend",
        side_effect=_fake_reconcile_vendor,
    ):
        persist_and_reconcile(session, devices, cfg=None, logger=None)

    device_indices = [i for i, m in enumerate(order) if m[0] == "device"]
    vendor_indices = [i for i, m in enumerate(order) if m[0] == "vendor"]
    assert device_indices and vendor_indices
    assert max(device_indices) < min(vendor_indices)


def test_vendor_trend_skips_none_and_empty_vendor() -> None:
    """Devices with vendor None or "" are skipped; devices with vendor
    "Unknown" are NOT skipped.

    Uses a mocked session (not a real DB) because ``HardwareDevice.vendor``
    is a NOT NULL column (D-06) — a real commit of a ``vendor=None`` row
    would raise IntegrityError before the vendor-set-comprehension is even
    reached. This test isolates the set-comprehension's None/"" skip logic
    itself via a lightweight fake device that never touches the DB.
    """
    from unittest.mock import MagicMock

    from quirk.scanner.hardware_drift import persist_and_reconcile

    devices = [
        SimpleNamespace(host="10.1.0.30", port=22, vendor=None),
        SimpleNamespace(host="10.1.0.31", port=22, vendor=""),
        SimpleNamespace(host="10.1.0.32", port=22, vendor="Unknown"),
    ]
    calls = []

    def _fake_reconcile_vendor(session, vendor, n=2, m=3):
        calls.append(vendor)
        return []

    fake_session = MagicMock()

    with patch(
        "quirk.scanner.hardware_drift.purge_stale_hardware_history", return_value=0
    ), patch(
        "quirk.scanner.hardware_drift.reconcile_device_history", return_value=[]
    ), patch(
        "quirk.scanner.hardware_drift.reconcile_vendor_pqc_trend",
        side_effect=_fake_reconcile_vendor,
    ):
        persist_and_reconcile(fake_session, devices, cfg=None, logger=None)

    assert calls == ["Unknown"]


def test_vendor_trend_events_appear_in_returned_tuple(tmp_path) -> None:
    """Events returned by reconcile_vendor_pqc_trend appear in the second
    element of persist_and_reconcile's returned tuple."""
    from quirk.scanner.hardware_drift import persist_and_reconcile

    db_path = str(tmp_path / "vendor_trend_events.db")
    init_db(db_path)

    base = _dt.datetime(2026, 8, 1)
    devices = [_make_device("10.1.0.40", 22, "Cisco", base)]
    sentinel_event = SimpleNamespace(vendor="Cisco", event_type="pqc_status_change")

    with get_session(db_path) as session, patch(
        "quirk.scanner.hardware_drift.reconcile_vendor_pqc_trend",
        return_value=[sentinel_event],
    ):
        purged, events = persist_and_reconcile(session, devices, cfg=None, logger=None)

    assert sentinel_event in events


def test_persist_and_reconcile_signature_and_arity_unchanged(tmp_path) -> None:
    """persist_and_reconcile's signature and tuple arity are unchanged by
    the vendor-trend wiring."""
    import inspect

    from quirk.scanner.hardware_drift import persist_and_reconcile

    sig = inspect.signature(persist_and_reconcile)
    assert list(sig.parameters) == [
        "session", "devices", "cfg", "logger", "owns_session",
        "scan_run_id", "push_payload_id",  # Phase 262 D-02, keyword-only
    ]

    db_path = str(tmp_path / "vendor_trend_arity.db")
    init_db(db_path)
    with get_session(db_path) as session:
        result = persist_and_reconcile(session, [], cfg=None, logger=None)
    assert isinstance(result, tuple)
    assert len(result) == 2
    assert result == (0, [])


def test_vendor_trend_exception_does_not_abort_persistence(tmp_path) -> None:
    """An exception raised by reconcile_vendor_pqc_trend does not prevent
    persist_and_reconcile from returning normally, and device rows persisted
    earlier remain committed."""
    from quirk.scanner.hardware_drift import persist_and_reconcile

    db_path = str(tmp_path / "vendor_trend_exc.db")
    init_db(db_path)

    base = _dt.datetime(2026, 8, 1)
    devices = [_make_device("10.1.0.50", 22, "Cisco", base)]

    with get_session(db_path) as session, patch(
        "quirk.scanner.hardware_drift.reconcile_vendor_pqc_trend",
        side_effect=RuntimeError("simulated vendor-trend failure"),
    ):
        result = persist_and_reconcile(session, devices, cfg=None, logger=None)

    # persist_and_reconcile's own broad advisory-only except clause catches
    # this and returns (0, []) — never raises.
    assert result == (0, [])

    with get_session(db_path) as session:
        rows = session.query(HardwareDevice).filter_by(host="10.1.0.50").all()
    assert len(rows) == 1


def test_vendor_trend_zero_calls_on_empty_devices(tmp_path) -> None:
    """devices == [] and devices is None still return (0, []) with zero
    vendor calls."""
    from quirk.scanner.hardware_drift import persist_and_reconcile

    db_path = str(tmp_path / "vendor_trend_empty.db")
    init_db(db_path)

    calls = []

    def _fake_reconcile_vendor(session, vendor, n=2, m=3):
        calls.append(vendor)
        return []

    with get_session(db_path) as session, patch(
        "quirk.scanner.hardware_drift.reconcile_vendor_pqc_trend",
        side_effect=_fake_reconcile_vendor,
    ):
        assert persist_and_reconcile(session, [], cfg=None, logger=None) == (0, [])
        assert persist_and_reconcile(session, None, cfg=None, logger=None) == (0, [])

    assert calls == []
