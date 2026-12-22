"""Phase 160 Plan 01 (HWLC-17) — unit tests for
``quirk.models_util.vendor_fleet_snapshot()``: the vendor-scoped,
distinct-device fleet window that backs the catalog-level PQC vendor trend
N-of-M confirmation gate.

Mirrors the tmp_path-free in-memory SQLite + create_engine + sessionmaker
pattern already used in tests/test_hardware_drift.py's reconcile_* section.
"""
from __future__ import annotations

import datetime as dt

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import quirk.models as _m
from quirk.models import HardwareDevice
from quirk.models_util import (
    latest_successful_hardware_devices,
    scan_hardware_devices,
    vendor_fleet_snapshot,
)


def _memory_session():
    engine = create_engine("sqlite:///:memory:")
    _m.Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    return Session()


def _seed(session, host, port, scanned_at, vendor, pqc_status="unsupported", probe_status="success"):
    device = HardwareDevice(
        host=host,
        port=port,
        vendor=vendor,
        model=None,
        pqc_status=pqc_status,
        confidence="high",
        fingerprint_method="ssh_banner",
        probe_status=probe_status,
        scanned_at=scanned_at,
        remediation_tier="Tier 1",
    )
    session.add(device)
    session.commit()
    return device


def test_vendor_fleet_snapshot_returns_at_most_limit_rows_newest_first() -> None:
    session = _memory_session()
    base = dt.datetime(2026, 8, 1)
    _seed(session, "10.0.0.1", 443, base, vendor="Cisco")
    _seed(session, "10.0.0.2", 443, base + dt.timedelta(days=1), vendor="Cisco")
    _seed(session, "10.0.0.3", 443, base + dt.timedelta(days=2), vendor="Cisco")
    _seed(session, "10.0.0.4", 443, base + dt.timedelta(days=3), vendor="Cisco")
    try:
        result = vendor_fleet_snapshot(session, "Cisco", limit=3)
        assert len(result) == 3
        hosts = [row.host for row in result]
        assert hosts == ["10.0.0.4", "10.0.0.3", "10.0.0.2"]
    finally:
        session.close()


def test_vendor_fleet_snapshot_dedupes_repeatedly_rescanned_host() -> None:
    """Pitfall 1 defence: a host rescanned 3 times contributes 1 row, not 3."""
    session = _memory_session()
    base = dt.datetime(2026, 8, 1)
    _seed(session, "10.0.0.1", 443, base, vendor="Cisco")
    _seed(session, "10.0.0.1", 443, base + dt.timedelta(days=1), vendor="Cisco")
    _seed(session, "10.0.0.1", 443, base + dt.timedelta(days=2), vendor="Cisco")
    _seed(session, "10.0.0.2", 443, base + dt.timedelta(days=1), vendor="Cisco")
    try:
        result = vendor_fleet_snapshot(session, "Cisco", limit=3)
        assert len(result) == 2
        hosts = {row.host for row in result}
        assert hosts == {"10.0.0.1", "10.0.0.2"}
    finally:
        session.close()


def test_vendor_fleet_snapshot_excludes_failed_probes() -> None:
    session = _memory_session()
    base = dt.datetime(2026, 8, 1)
    _seed(session, "10.0.0.1", 443, base, vendor="Cisco", probe_status="failed")
    try:
        result = vendor_fleet_snapshot(session, "Cisco", limit=3)
        assert result == []
    finally:
        session.close()


def test_vendor_fleet_snapshot_excludes_other_vendors() -> None:
    session = _memory_session()
    base = dt.datetime(2026, 8, 1)
    _seed(session, "10.0.0.1", 443, base, vendor="Cisco")
    _seed(session, "10.0.0.2", 443, base, vendor="Juniper")
    try:
        result = vendor_fleet_snapshot(session, "Cisco", limit=3)
        assert len(result) == 1
        assert result[0].vendor == "Cisco"
    finally:
        session.close()


def test_vendor_fleet_snapshot_scopes_on_literal_unknown_vendor() -> None:
    session = _memory_session()
    base = dt.datetime(2026, 8, 1)
    _seed(session, "10.0.0.1", 443, base, vendor="Unknown")
    _seed(session, "10.0.0.2", 443, base, vendor="Cisco")
    try:
        result = vendor_fleet_snapshot(session, "Unknown", limit=3)
        assert len(result) == 1
        assert result[0].vendor == "Unknown"
    finally:
        session.close()


def test_vendor_fleet_snapshot_returns_empty_for_no_successful_rows() -> None:
    session = _memory_session()
    try:
        result = vendor_fleet_snapshot(session, "Cisco", limit=3)
        assert result == []
    finally:
        session.close()


def test_vendor_fleet_snapshot_deterministic_tie_break_on_identical_scanned_at() -> None:
    session = _memory_session()
    same_ts = dt.datetime(2026, 8, 1, 12, 0, 0)
    d1 = _seed(session, "10.0.0.1", 443, same_ts, vendor="Cisco")
    d2 = _seed(session, "10.0.0.2", 443, same_ts, vendor="Cisco")
    try:
        result = vendor_fleet_snapshot(session, "Cisco", limit=3)
        assert len(result) == 2
        # newest-first ordering: higher id sorts first for identical scanned_at
        assert result[0].id == max(d1.id, d2.id)
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Phase 262 HWSCOPE-01 (D-03/D-04): scan_hardware_devices
# ---------------------------------------------------------------------------

_T0 = dt.datetime(2026, 12, 1, 10, 0, 0)


def _seed_scoped(session, host, *, run=None, payload=None, at=_T0, probe="success", port=443):
    device = _seed(session, host, port, at, vendor="Acme", probe_status=probe)
    device.scan_run_id = run
    device.push_payload_id = payload
    session.commit()
    return device


def test_scan_hardware_devices_empty_scope_returns_empty() -> None:
    session = _memory_session()
    _seed_scoped(session, "10.0.0.1", run="A")
    _seed_scoped(session, "10.0.0.2")
    assert scan_hardware_devices(session) == []
    assert scan_hardware_devices(session, scan_run_ids=(), push_payload_ids=()) == []
    assert scan_hardware_devices(session, scan_run_ids=(None, "")) == []


def test_scan_hardware_devices_excludes_other_scan_and_legacy() -> None:
    session = _memory_session()
    a = _seed_scoped(session, "10.0.0.1", run="A")
    _seed_scoped(session, "10.0.0.2", run="B")
    _seed_scoped(session, "10.0.0.3")  # legacy NULL keys
    got = scan_hardware_devices(session, scan_run_ids=("A",))
    assert [d.id for d in got] == [a.id]


def test_scan_hardware_devices_later_checkin_row_does_not_hide_scan_row() -> None:
    session = _memory_session()
    a = _seed_scoped(session, "10.0.0.1", run="A", at=_T0)
    _seed_scoped(session, "10.0.0.1", run="CHECKIN-1", at=_T0 + dt.timedelta(hours=1))
    got = scan_hardware_devices(session, scan_run_ids=("A",))
    assert [d.id for d in got] == [a.id]


def test_scan_hardware_devices_same_second_out_of_scope_row_with_higher_id() -> None:
    session = _memory_session()
    a = _seed_scoped(session, "10.0.0.1", run="A", at=_T0)
    other = _seed_scoped(session, "10.0.0.1", run="B", at=_T0)
    assert other.id > a.id
    got = scan_hardware_devices(session, scan_run_ids=("A",))
    assert [d.id for d in got] == [a.id]


def test_scan_hardware_devices_failed_probe_in_scope_is_absent() -> None:
    session = _memory_session()
    _seed_scoped(session, "10.0.0.1", run="A", probe="failed")
    _seed_scoped(session, "10.0.0.1", run="B", at=_T0 - dt.timedelta(days=1))
    assert scan_hardware_devices(session, scan_run_ids=("A",)) == []


def test_scan_hardware_devices_push_payload_scope() -> None:
    session = _memory_session()
    p1 = _seed_scoped(session, "10.0.0.1", payload="P1")
    r1 = _seed_scoped(session, "10.0.0.2", run="A")
    _seed_scoped(session, "10.0.0.3", payload="P3")
    assert [d.id for d in scan_hardware_devices(session, push_payload_ids=("P1",))] == [p1.id]
    assert scan_hardware_devices(session, push_payload_ids=("P2",)) == []
    both = scan_hardware_devices(session, scan_run_ids=("A",), push_payload_ids=("P1",))
    assert {d.id for d in both} == {p1.id, r1.id}


def test_latest_successful_hardware_devices_fleet_includes_legacy_and_carries_last_known_good() -> None:
    session = _memory_session()
    legacy = _seed_scoped(session, "10.0.0.9")
    good = _seed_scoped(session, "10.0.0.1", run="A", at=_T0)
    _seed_scoped(session, "10.0.0.1", run="B", at=_T0 + dt.timedelta(days=1), probe="failed")
    got = {d.id for d in latest_successful_hardware_devices(session)}
    assert got == {legacy.id, good.id}
