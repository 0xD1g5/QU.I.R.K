"""Phase 141 Plan 05 (OTICS-06) — three-site projection parity tests.

Confirms that HardwareDevice modbus_*/bacnet_* fields (added in 141-01) flow
through all three projection sites — quirk/reports/writer.py,
quirk/merge/scan.py, and quirk/dashboard/api/routes/scan.py — plus the
dashboard Pydantic schemas (HardwareComponent/HardwareFinding), mirroring the
existing snmp_* / bridge_* precedent (v5.8 "B-01" lesson).

Phase 154 Plan 03 (HWLC-02) extends this file with a fourth site (dashboard
_derive_hw_components joins _derive_hardware_findings as the second dashboard
site) and a last-known-good parity test group: all four current-state
projections must select the latest probe_status="success" row PER
(host, port) — a device whose most recent probe FAILED still appears,
carrying its last-known-good row's data, never the failed row's data (D-13).

Phase 155 Plan 02 (HWLC-04) adds coverage for
quirk/models_util.py::recent_successful_hardware_rows — the N-of-M history
window helper the drift reconciliation engine (plan 155-03) relies on.
"""
from __future__ import annotations

import datetime
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import quirk.models as m
from quirk.models import HardwareDevice


_OTICS_FIELDS = dict(
    modbus_vendor="Schneider Electric",
    modbus_model="M221",
    modbus_firmware="1.6",
    modbus_probe_state="matched",
    bacnet_vendor="Honeywell",
    bacnet_model="XL Web II",
    bacnet_firmware="2.0",
    bacnet_probe_state="matched",
)

_OTICS_KEYS = tuple(_OTICS_FIELDS.keys())

# Phase 262: per-scan surfaces read only rows stamped with their own scan id.
_RUN_ID = "2026-12-21T10:00:00+00:00"
_OTHER_RUN_ID = "2026-12-20T10:00:00+00:00"


# ---------------------------------------------------------------------------
# Site 1 — quirk/reports/writer.py
# ---------------------------------------------------------------------------


def _make_writer_cfg(tmp_path, db_path):
    return SimpleNamespace(
        output=SimpleNamespace(directory=str(tmp_path), db_path=db_path),
        assessment=SimpleNamespace(
            name="Phase 141-05 OTICS Test Assessment",
            report_owner="Test Owner",
            data_classification="Internal",
            timezone="UTC",
        ),
        intelligence=SimpleNamespace(
            profile="balanced",
            calibration_overrides=None,
        ),
    )


def test_writer_projection_carries_otics_keys(tmp_path, monkeypatch):
    """reports/writer.py's HardwareDevice projection dict must carry all eight
    modbus_*/bacnet_* keys for a device with OTICS fields set."""
    db_path = str(tmp_path / "quirk.db")
    from quirk.db import init_db

    init_db(db_path)

    engine = create_engine(f"sqlite:///{db_path}")
    Session = sessionmaker(bind=engine)
    session = Session()
    scanned_at = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    session.add(HardwareDevice(
        host="10.0.5.5",
        port=502,
        vendor="Schneider Electric",
        pqc_status="unsupported",
        confidence="high",
        fingerprint_method="modbus_probe",
        scanned_at=scanned_at,
        probe_status="success",  # Phase 154 D-13: required for the row to be projected
        scan_run_id=_RUN_ID,  # Phase 262 D-05: the writer reads only its own scan
        **_OTICS_FIELDS,
    ))
    session.commit()
    session.close()

    # Spy on _confirm_upstream_mitigation (the last stage before assignment to
    # exec_content.hardware_devices) — wraps the real function so downstream
    # rendering behavior is unchanged, but captures the projected dict.
    import quirk.cbom.bridge as bridge_mod

    real_confirm = bridge_mod._confirm_upstream_mitigation
    captured: dict = {}

    def _spy(devices):
        captured["devices"] = devices
        return real_confirm(devices)

    monkeypatch.setattr("quirk.reports.writer._confirm_upstream_mitigation", _spy)

    from quirk.reports.writer import write_reports

    cfg = _make_writer_cfg(tmp_path, db_path)
    write_reports(cfg, endpoints=[], findings=[], run_stats={"started_utc": _RUN_ID})

    assert captured.get("devices"), "writer.py did not build any hardware_devices dicts"
    dev = captured["devices"][0]
    for key in _OTICS_KEYS:
        assert key in dev, f"writer.py projection dict missing key: {key}"
        assert dev[key] == _OTICS_FIELDS[key]


# ---------------------------------------------------------------------------
# Site 2 — quirk/merge/scan.py
# ---------------------------------------------------------------------------


def test_merge_projection_carries_otics_keys(tmp_path, monkeypatch):
    """merge/scan.py's hw_devices_for_cbom projection dict must carry all eight
    modbus_*/bacnet_* keys for a device with OTICS fields set."""
    db_path = str(tmp_path / "quirk_merge.db")
    from quirk.db import init_db, get_session

    init_db(db_path)

    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=engine)
    session = Session()
    scanned_at = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    session.add(HardwareDevice(
        host="10.0.5.6",
        port=502,
        vendor="Schneider Electric",
        pqc_status="unsupported",
        confidence="high",
        fingerprint_method="modbus_probe",
        scanned_at=scanned_at,
        probe_status="success",  # Phase 154 D-13: required for the row to be projected
        scan_run_id=_RUN_ID,  # Phase 262 D-06: scoped to the union's own run ids
        **_OTICS_FIELDS,
    ))
    # merge_scan() guards an empty union — seed one NULL-sensor CryptoEndpoint
    # so the union is non-empty and build_cbom() is reached.
    from quirk.models import CryptoEndpoint

    session.add(CryptoEndpoint(
        host="10.0.5.6",
        port=502,
        protocol="TLS",
        scanned_at=scanned_at,
        scan_run_id=_RUN_ID,
    ))
    session.commit()
    session.close()

    import quirk.cbom.bridge as bridge_mod

    real_confirm = bridge_mod._confirm_upstream_mitigation
    captured: dict = {}

    def _spy(devices):
        captured["devices"] = devices
        return real_confirm(devices)

    monkeypatch.setattr("quirk.merge.scan._confirm_upstream_mitigation", _spy)

    from quirk.merge.scan import merge_scan

    with get_session(db_path) as db:
        merge_scan(db, stale_days=30, output_dir=str(tmp_path))

    assert captured.get("devices"), "merge/scan.py did not build any hw_devices_for_cbom dicts"
    dev = captured["devices"][0]
    for key in _OTICS_KEYS:
        assert key in dev, f"merge/scan.py projection dict missing key: {key}"
        assert dev[key] == _OTICS_FIELDS[key]


# ---------------------------------------------------------------------------
# Site 3 — quirk/dashboard/api/routes/scan.py + dashboard schemas
# ---------------------------------------------------------------------------


def _make_dashboard_session():
    engine = create_engine("sqlite:///:memory:")
    m.Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    scanned_at = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    device = HardwareDevice(
        host="10.0.5.7",
        port=502,
        vendor="Schneider Electric",
        pqc_status="unsupported",
        confidence="high",
        fingerprint_method="modbus_probe",
        scanned_at=scanned_at,
        probe_status="success",  # Phase 154 D-13: required for the row to be projected
        **_OTICS_FIELDS,
    )
    session.add(device)
    session.commit()
    return session, scanned_at


def test_dashboard_projection_carries_otics_keys():
    """dashboard/api/routes/scan.py's _derive_hardware_findings and
    _derive_hw_components must project the eight modbus_*/bacnet_* fields onto
    HardwareFinding/HardwareComponent."""
    from quirk.dashboard.api.routes.scan import (
        _derive_hardware_findings,
        _derive_hw_components,
    )

    session, scanned_at = _make_dashboard_session()
    try:
        findings = _derive_hardware_findings(session, scanned_at)
        components = _derive_hw_components(session, scanned_at)
    finally:
        session.close()

    assert findings, "no HardwareFinding rows derived"
    assert components, "no HardwareComponent rows derived"

    finding = findings[0]
    component = components[0]
    for key, value in _OTICS_FIELDS.items():
        assert getattr(finding, key, None) == value, f"HardwareFinding.{key} missing/incorrect"
        assert getattr(component, key, None) == value, f"HardwareComponent.{key} missing/incorrect"


def test_dashboard_projection_carries_is_partial_scan():
    """Phase 253 D-06 / A-07: _derive_hardware_findings must project
    HardwareDevice.is_partial_scan onto HardwareFinding so the dashboard can
    mark check-in rows. The column is nullable (pre-Phase-159 rows are NULL);
    a NULL row must read False, not None — that leg is the mutation proof of
    the bool() coercion."""
    from quirk.dashboard.api.routes.scan import _derive_hardware_findings
    from quirk.dashboard.api.schemas import HardwareFinding

    assert "is_partial_scan" in HardwareFinding.model_fields
    assert HardwareFinding.model_fields["is_partial_scan"].default is False

    engine = create_engine("sqlite:///:memory:")
    m.Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    scanned_at = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    for host, partial in (("10.0.6.1", True), ("10.0.6.2", None)):
        session.add(HardwareDevice(
            host=host,
            port=502,
            vendor="Schneider Electric",
            pqc_status="unsupported",
            confidence="high",
            fingerprint_method="modbus_probe",
            scanned_at=scanned_at,
            probe_status="success",
            is_partial_scan=partial,
        ))
    session.commit()
    try:
        findings = _derive_hardware_findings(session, scanned_at)
    finally:
        session.close()

    by_host = {f.host: f for f in findings}
    assert set(by_host) == {"10.0.6.1", "10.0.6.2"}
    assert by_host["10.0.6.1"].is_partial_scan is True
    assert by_host["10.0.6.2"].is_partial_scan is False


def test_dashboard_schemas_expose_otics_fields():
    """HardwareFinding/HardwareComponent Pydantic schemas accept and round-trip
    the new modbus_*/bacnet_* Optional[str] fields."""
    from quirk.dashboard.api.schemas import HardwareComponent, HardwareFinding

    finding = HardwareFinding(
        host="10.0.5.8",
        port=502,
        severity="INFO",
        title="Test",
        vendor="Schneider Electric",
        pqc_status="unsupported",
        remediation_tier="Tier 1",
        confidence="high",
        fingerprint_method="modbus_probe",
        **_OTICS_FIELDS,
    )
    component = HardwareComponent(
        host="10.0.5.8",
        port=502,
        vendor="Schneider Electric",
        model="M221",
        pqc_status="unsupported",
        remediation_tier="Tier 1",
        **_OTICS_FIELDS,
    )
    for key, value in _OTICS_FIELDS.items():
        assert getattr(finding, key) == value
        assert getattr(component, key) == value


# ---------------------------------------------------------------------------
# Regression: stamp_utc_iso must not raise on a DATE-typed column
# (HardwareDevice.eol_date), which silently emptied the ENTIRE /hardware
# table for every device once any one row had a non-null eol_date (the
# broad advisory-only try/except in _derive_hardware_findings swallowed the
# AttributeError and returned []). Found during Phase 185 UAT-158-01 setup;
# regression origin commit db293448 (184.3-02).
# ---------------------------------------------------------------------------


def test_dashboard_projection_survives_non_null_eol_date():
    """A device with a non-null eol_date (a datetime.date, via SQL DATE
    column) must NOT empty out the whole projection. Before the fix,
    stamp_utc_iso(eol_raw) raised AttributeError on the date's missing
    .tzinfo, and _derive_hardware_findings's broad try/except silently
    swallowed it and returned []."""
    from quirk.dashboard.api.routes.scan import _derive_hardware_findings

    engine = create_engine("sqlite:///:memory:")
    m.Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    scanned_at = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    device = HardwareDevice(
        host="10.0.5.9",
        port=502,
        vendor="Schneider Electric",
        pqc_status="unsupported",
        confidence="high",
        fingerprint_method="modbus_probe",
        scanned_at=scanned_at,
        probe_status="success",
        eol_date=datetime.date(2027, 3, 15),
    )
    session.add(device)
    session.commit()
    try:
        findings = _derive_hardware_findings(session, scanned_at)
    finally:
        session.close()

    assert findings, "eol_date-bearing device vanished from the projection"
    assert findings[0].host == "10.0.5.9"


# ---------------------------------------------------------------------------
# Phase 154 Plan 03 (HWLC-02) — per-(host, port) last-known-good parity
# ---------------------------------------------------------------------------
#
# Confirms that all four current-state projection sites (writer, merge,
# dashboard findings, dashboard components) select the latest
# probe_status="success" row PER (host, port) rather than a single global
# MAX(scanned_at) window — a device whose most recent probe FAILED still
# appears, showing its last-known-good row's data (D-13), never a failed
# row's data (D-14).

_LKG_HOST = "10.0.9.9"
_LKG_PORT = 22
_LKG_UNKNOWN_HOST = "10.0.9.10"


def _seed_last_known_good_rows(session, unmapped_ok: bool = False) -> datetime.datetime:
    """Seed a two-row history for one device (older success, newer failed) plus
    a second, honest-unknown device (success + vendor="Unknown" only).

    Returns the newer (failed) row's scanned_at, which callers pass as the
    `latest_ts` argument some projection functions accept for signature parity
    (the functions themselves derive their own anchor from the DB).
    """
    older_success_ts = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) - datetime.timedelta(minutes=5)
    newer_failed_ts = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

    session.add(HardwareDevice(
        host=_LKG_HOST,
        port=_LKG_PORT,
        vendor="Cisco Systems",
        pqc_status="unsupported",
        confidence="high",
        match_confidence="high",
        ssh_host_key_fingerprint="SHA256:abc123",
        fingerprint_method="ssh_banner",
        probe_status="success",
        scanned_at=older_success_ts,
    ))
    session.add(HardwareDevice(
        host=_LKG_HOST,
        port=_LKG_PORT,
        vendor="Unknown",
        pqc_status="unknown",
        confidence="unknown",
        fingerprint_method="ssh_banner",
        probe_status="failed",
        scanned_at=newer_failed_ts,
    ))
    session.add(HardwareDevice(
        host=_LKG_UNKNOWN_HOST,
        port=_LKG_PORT,
        vendor="Unknown",
        pqc_status="unknown",
        confidence="unknown",
        fingerprint_method="ssh_banner",
        probe_status="success",
        scanned_at=older_success_ts,
    ))
    session.commit()
    return newer_failed_ts


def _seed_scoped_lkg_rows(session):
    """Phase 262: run A (_RUN_ID) is the scan under test.

    - _LKG_HOST: failed in run A, older success only in run B (other scan) ->
      must be ABSENT from run A's surfaces (D-03).
    - _LKG_UNKNOWN_HOST: success in run A -> present.
    - 10.0.9.11: success row with NULL scan ids (legacy) -> absent (D-04).
    """
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    older = now - datetime.timedelta(minutes=5)
    common = dict(port=_LKG_PORT, pqc_status="unsupported", confidence="high",
                  fingerprint_method="ssh_banner")
    session.add(HardwareDevice(host=_LKG_HOST, vendor="Cisco Systems",
                               probe_status="success", scanned_at=older,
                               scan_run_id=_OTHER_RUN_ID, **common))
    session.add(HardwareDevice(host=_LKG_HOST, vendor="Unknown",
                               probe_status="failed", scanned_at=now,
                               scan_run_id=_RUN_ID, **common))
    session.add(HardwareDevice(host=_LKG_UNKNOWN_HOST, vendor="Unknown",
                               probe_status="success", scanned_at=now,
                               scan_run_id=_RUN_ID, **common))
    session.add(HardwareDevice(host="10.0.9.11", vendor="Cisco Systems",
                               probe_status="success", scanned_at=now, **common))
    session.commit()


def test_writer_projection_shows_last_known_good_not_failed_row(tmp_path, monkeypatch):
    """writer.py: a device whose probe FAILED in this scan is absent (another
    scan's success row is not carried), a legacy NULL-scope row is absent, and
    an in-scope success row is listed.

    Phase 262 D-03: per-scan surfaces no longer carry another scan's
    last-known-good row; the fleet keeps that behaviour (tests/test_models_util.py).
    """
    db_path = str(tmp_path / "quirk_lkg_writer.db")
    from quirk.db import init_db

    init_db(db_path)

    engine = create_engine(f"sqlite:///{db_path}")
    session = sessionmaker(bind=engine)()
    _seed_scoped_lkg_rows(session)
    session.close()

    import quirk.cbom.bridge as bridge_mod

    real_confirm = bridge_mod._confirm_upstream_mitigation
    captured: dict = {}

    def _spy(devices):
        captured["devices"] = devices
        return real_confirm(devices)

    monkeypatch.setattr("quirk.reports.writer._confirm_upstream_mitigation", _spy)

    from quirk.reports.writer import write_reports

    cfg = _make_writer_cfg(tmp_path, db_path)
    write_reports(cfg, endpoints=[], findings=[], run_stats={"started_utc": _RUN_ID})

    hosts = [d["host"] for d in captured.get("devices") or []]
    assert hosts == [_LKG_UNKNOWN_HOST], hosts


def test_writer_no_scan_run_id_lists_no_hardware(tmp_path, monkeypatch):
    """Phase 262 D-05: no derivable scan id -> no hardware, never the fleet."""
    db_path = str(tmp_path / "quirk_noid.db")
    from quirk.db import init_db

    init_db(db_path)
    engine = create_engine(f"sqlite:///{db_path}")
    session = sessionmaker(bind=engine)()
    _seed_scoped_lkg_rows(session)
    session.close()

    import quirk.cbom.bridge as bridge_mod

    real_confirm = bridge_mod._confirm_upstream_mitigation
    captured: dict = {}

    def _spy(devices):
        captured["devices"] = devices
        return real_confirm(devices)

    monkeypatch.setattr("quirk.reports.writer._confirm_upstream_mitigation", _spy)

    from quirk.reports.writer import write_reports

    write_reports(_make_writer_cfg(tmp_path, db_path), endpoints=[], findings=[])
    assert captured.get("devices") == []


def test_merge_projection_shows_last_known_good_not_failed_row(tmp_path, monkeypatch):
    """merge/scan.py: the merged CBOM lists only devices whose success row
    belongs to the merge's own union; another scan's success row and legacy
    NULL rows are absent, an in-union success row is present.

    Phase 262 D-03: per-scan surfaces no longer carry another scan's
    last-known-good row; the fleet keeps that behaviour (tests/test_models_util.py).
    """
    db_path = str(tmp_path / "quirk_lkg_merge.db")
    from quirk.db import init_db, get_session

    init_db(db_path)

    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    session = sessionmaker(bind=engine)()
    _seed_scoped_lkg_rows(session)
    from quirk.models import CryptoEndpoint

    session.add(CryptoEndpoint(
        host=_LKG_UNKNOWN_HOST,
        port=_LKG_PORT,
        protocol="SSH",
        scanned_at=datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None),
        scan_run_id=_RUN_ID,
    ))
    session.commit()
    session.close()

    import quirk.cbom.bridge as bridge_mod

    real_confirm = bridge_mod._confirm_upstream_mitigation
    captured: dict = {}

    def _spy(devices):
        captured["devices"] = devices
        return real_confirm(devices)

    monkeypatch.setattr("quirk.merge.scan._confirm_upstream_mitigation", _spy)

    from quirk.merge.scan import merge_scan

    with get_session(db_path) as db:
        merge_scan(db, stale_days=30, output_dir=str(tmp_path))

    hosts = [d["host"] for d in captured.get("devices") or []]
    assert hosts == [_LKG_UNKNOWN_HOST], hosts



def test_dashboard_findings_shows_last_known_good_not_failed_row():
    """dashboard/api/routes/scan.py::_derive_hardware_findings: same guarantee."""
    from quirk.dashboard.api.routes.scan import _derive_hardware_findings

    engine = create_engine("sqlite:///:memory:")
    m.Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    scanned_at = _seed_last_known_good_rows(session)
    try:
        out = _derive_hardware_findings(session, scanned_at)
    finally:
        session.close()

    by_host: dict = {}
    for f in out:
        by_host.setdefault(f.host, []).append(f)

    assert len(by_host.get(_LKG_HOST, [])) == 1, "device appeared more than once or vanished"
    assert by_host[_LKG_HOST][0].vendor == "Cisco Systems"
    assert _LKG_UNKNOWN_HOST in by_host, "honest-unknown device (success + Unknown) must be present"


def test_dashboard_components_shows_last_known_good_not_failed_row():
    """dashboard/api/routes/scan.py::_derive_hw_components: same guarantee."""
    from quirk.dashboard.api.routes.scan import _derive_hw_components

    engine = create_engine("sqlite:///:memory:")
    m.Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    scanned_at = _seed_last_known_good_rows(session)
    try:
        out = _derive_hw_components(session, scanned_at)
    finally:
        session.close()

    by_host: dict = {}
    for c in out:
        by_host.setdefault(c.host, []).append(c)

    assert len(by_host.get(_LKG_HOST, [])) == 1, "device appeared more than once or vanished"
    assert by_host[_LKG_HOST][0].vendor == "Cisco Systems"
    assert _LKG_UNKNOWN_HOST in by_host, "honest-unknown device (success + Unknown) must be present"


def test_null_probe_status_excluded_from_dashboard_projection():
    """A row with probe_status=None (pre-Phase-154 legacy data) is excluded
    from the dashboard projection — pinning the documented
    invisible-until-rescanned behavior as intentional (D-13/RESEARCH)."""
    from quirk.dashboard.api.routes.scan import _derive_hardware_findings

    engine = create_engine("sqlite:///:memory:")
    m.Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    scanned_at = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    session.add(HardwareDevice(
        host="10.0.9.20",
        port=22,
        vendor="Legacy Vendor",
        pqc_status="unknown",
        confidence="unknown",
        fingerprint_method="ssh_banner",
        probe_status=None,  # pre-Phase-154 row: never migrated/re-scanned
        scanned_at=scanned_at,
    ))
    session.commit()
    try:
        out = _derive_hardware_findings(session, scanned_at)
    finally:
        session.close()

    hosts = {f.host for f in out}
    assert "10.0.9.20" not in hosts, "NULL probe_status row must not surface in the projection"


def test_snmp_only_device_creation_sets_probe_status_success():
    """CR-01 regression: run_scan.py's SNMP-only bulk-fingerprint branch
    (the `else:` new-row path around run_scan.py:2176-2198) must set
    probe_status="success" on newly-created HardwareDevice rows, mirroring
    the same-shaped row this branch produces, so that SNMP-only devices
    (e.g. a managed switch with no SSH/HTTP interface) surface in the
    dashboard projections instead of being silently excluded forever by
    the probe_status == "success" filter."""
    from quirk.dashboard.api.routes.scan import (
        _derive_hardware_findings,
        _derive_hw_components,
    )

    engine = create_engine("sqlite:///:memory:")
    m.Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    scanned_at = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    # Same construction shape as run_scan.py's SNMP-only new-row branch.
    session.add(HardwareDevice(
        host="10.0.9.30",
        port=161,
        vendor="Cisco Systems",
        model="Catalyst 2960",
        pqc_status="unknown",
        confidence="medium",
        fingerprint_method="snmp",
        scanned_at=scanned_at,
        raw_banner="Cisco IOS Software",
        snmp_sysdescr="Cisco IOS Software",
        snmp_sysname="switch-30",
        snmp_sysobjectid="1.3.6.1.4.1.9.1.1",
        snmp_vendor="Cisco Systems",
        remediation_tier="Tier N/A",
        probe_status="success",
    ))
    session.commit()
    try:
        findings = _derive_hardware_findings(session, scanned_at)
        components = _derive_hw_components(session, scanned_at)
    finally:
        session.close()

    assert "10.0.9.30" in {f.host for f in findings}, (
        "SNMP-only device with probe_status='success' must surface in "
        "_derive_hardware_findings"
    )
    assert "10.0.9.30" in {c.host for c in components}, (
        "SNMP-only device with probe_status='success' must surface in "
        "_derive_hw_components"
    )


def test_hardware_component_schema_has_no_match_confidence_or_probe_status_fields():
    """D-15 guard: HardwareComponent gets NO new fields this phase — pins the
    deferral to Phase 156 deliberately rather than letting it drift in
    unnoticed."""
    from quirk.dashboard.api.schemas import HardwareComponent

    field_names = set(HardwareComponent.model_fields.keys())
    assert "match_confidence" not in field_names
    assert "probe_status" not in field_names


# ---------------------------------------------------------------------------
# Phase 155 Plan 02 (HWLC-04) — recent_successful_hardware_rows() N-of-M window
# ---------------------------------------------------------------------------


def _seed_recent_rows(session, host="10.0.0.1", port=22):
    """Seed a mix of successful/failed rows across two (host, port) pairs to
    exercise recent_successful_hardware_rows()'s filtering/ordering/tie-break."""
    base = datetime.datetime(2026, 8, 1, 12, 0, 0)
    rows = [
        # Oldest success first.
        dict(host=host, port=port, vendor="Cisco Systems", pqc_status="unsupported",
             confidence="high", fingerprint_method="ssh_banner", probe_status="success",
             scanned_at=base),
        dict(host=host, port=port, vendor="Cisco Systems", pqc_status="unsupported",
             confidence="high", fingerprint_method="ssh_banner", probe_status="success",
             scanned_at=base + datetime.timedelta(days=1)),
        # A failed row that is the most recent by scanned_at — must be excluded.
        dict(host=host, port=port, vendor="Cisco Systems", pqc_status="unknown",
             confidence="unknown", fingerprint_method="ssh_banner", probe_status="failed",
             scanned_at=base + datetime.timedelta(days=2)),
        # Newest success.
        dict(host=host, port=port, vendor="Cisco Systems", pqc_status="unsupported",
             confidence="high", fingerprint_method="ssh_banner", probe_status="success",
             scanned_at=base + datetime.timedelta(days=3)),
        # Different (host, port) — must be excluded.
        dict(host="10.0.0.2", port=22, vendor="Cisco Systems", pqc_status="unsupported",
             confidence="high", fingerprint_method="ssh_banner", probe_status="success",
             scanned_at=base + datetime.timedelta(days=3)),
    ]
    for row in rows:
        session.add(HardwareDevice(**row))
    session.commit()
    return base


def test_recent_successful_hardware_rows_returns_at_most_limit_newest_first():
    from quirk.models_util import recent_successful_hardware_rows

    engine = create_engine("sqlite:///:memory:")
    m.Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    base = _seed_recent_rows(session)
    try:
        rows = recent_successful_hardware_rows(session, "10.0.0.1", 22, limit=3)
    finally:
        session.close()

    assert len(rows) == 3
    assert [r.scanned_at for r in rows] == [
        base + datetime.timedelta(days=3),
        base + datetime.timedelta(days=1),
        base,
    ]


def test_recent_successful_hardware_rows_excludes_failed_rows():
    from quirk.models_util import recent_successful_hardware_rows

    engine = create_engine("sqlite:///:memory:")
    m.Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    _seed_recent_rows(session)
    try:
        rows = recent_successful_hardware_rows(session, "10.0.0.1", 22, limit=10)
    finally:
        session.close()

    assert all(r.probe_status == "success" for r in rows)
    assert len(rows) == 3


def test_recent_successful_hardware_rows_excludes_other_host_port():
    from quirk.models_util import recent_successful_hardware_rows

    engine = create_engine("sqlite:///:memory:")
    m.Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    _seed_recent_rows(session)
    try:
        rows = recent_successful_hardware_rows(session, "10.0.0.1", 22, limit=10)
    finally:
        session.close()

    assert all(r.host == "10.0.0.1" and r.port == 22 for r in rows)


def test_recent_successful_hardware_rows_same_second_tie_break_highest_id_first():
    from quirk.models_util import recent_successful_hardware_rows

    engine = create_engine("sqlite:///:memory:")
    m.Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    scanned_at = datetime.datetime(2026, 8, 1, 12, 0, 0)
    row_a = HardwareDevice(
        host="10.0.0.9", port=22, vendor="Cisco Systems", pqc_status="unsupported",
        confidence="high", fingerprint_method="ssh_banner", probe_status="success",
        scanned_at=scanned_at,
    )
    session.add(row_a)
    session.commit()
    row_b = HardwareDevice(
        host="10.0.0.9", port=22, vendor="Cisco Systems", pqc_status="unsupported",
        confidence="high", fingerprint_method="ssh_banner", probe_status="success",
        scanned_at=scanned_at,
    )
    session.add(row_b)
    session.commit()
    assert row_b.id > row_a.id

    try:
        rows = recent_successful_hardware_rows(session, "10.0.0.9", 22, limit=10)
    finally:
        session.close()

    assert rows[0].id == row_b.id
    assert rows[1].id == row_a.id


def test_recent_successful_hardware_rows_empty_for_no_success_rows():
    from quirk.models_util import recent_successful_hardware_rows

    engine = create_engine("sqlite:///:memory:")
    m.Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        rows = recent_successful_hardware_rows(session, "10.0.0.99", 22)
    finally:
        session.close()

    assert rows == []


def test_recent_successful_hardware_rows_limit_default_and_limit1_matches_latest():
    from quirk.models_util import (
        latest_successful_hardware_devices,
        recent_successful_hardware_rows,
    )

    engine = create_engine("sqlite:///:memory:")
    m.Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    _seed_recent_rows(session)
    try:
        default_rows = recent_successful_hardware_rows(session, "10.0.0.1", 22)
        limit1_rows = recent_successful_hardware_rows(session, "10.0.0.1", 22, limit=1)
        latest = latest_successful_hardware_devices(session)
    finally:
        session.close()

    assert len(default_rows) == 3  # limit defaults to 3
    assert len(limit1_rows) == 1
    expected_latest = next(d for d in latest if d.host == "10.0.0.1" and d.port == 22)
    assert limit1_rows[0].id == expected_latest.id


# ---------------------------------------------------------------------------
# 259 review WR-06: one device's CVE correlation error never drops the section
# ---------------------------------------------------------------------------


def _seed_two_network_devices(session, scan_run_id=_RUN_ID):
    scanned_at = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    for host, vendor, family, version in (
        ("10.0.7.1", "Cisco", "IOS", "15.2(4)M3"),
        ("10.0.7.2", "Juniper", "Junos", "19.2R2-S1"),
    ):
        session.add(HardwareDevice(
            host=host, port=22, vendor=vendor, pqc_status="unsupported",
            confidence="high", fingerprint_method="ssh_banner",
            scanned_at=scanned_at, probe_status="success",
            remediation_tier="Tier 1",
            firmware_os_family=family, firmware_version=version,
            scan_run_id=scan_run_id,
        ))
    session.commit()
    return scanned_at


def _raise_for_juniper(monkeypatch):
    from quirk.scanner import hw_cve

    real = hw_cve.correlate_device

    def _correlate(vendor, *args, **kwargs):
        if vendor == "Juniper":
            raise TypeError("'<' not supported between instances of 'int' and 'str'")
        return real(vendor, *args, **kwargs)

    monkeypatch.setattr(hw_cve, "correlate_device", _correlate)


def test_dashboard_one_device_correlation_error_keeps_the_advisory(monkeypatch):
    from quirk.dashboard.api.routes.scan import _derive_hardware_findings

    engine = create_engine("sqlite:///:memory:")
    m.Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    scanned_at = _seed_two_network_devices(session)
    _raise_for_juniper(monkeypatch)
    try:
        findings = _derive_hardware_findings(session, scanned_at)
    finally:
        session.close()

    by_host = {f.host: f for f in findings}
    assert set(by_host) == {"10.0.7.1", "10.0.7.2"}
    assert {c["cve_id"] for c in by_host["10.0.7.1"].cve_matches} == {
        "CVE-2017-12240", "CVE-2016-6382",
    }
    assert by_host["10.0.7.2"].cve_attempted is None
    assert by_host["10.0.7.2"].cve_matches is None


def test_writer_one_device_correlation_error_keeps_the_advisory(tmp_path, monkeypatch):
    db_path = str(tmp_path / "quirk.db")
    from quirk.db import init_db

    init_db(db_path)
    engine = create_engine(f"sqlite:///{db_path}")
    session = sessionmaker(bind=engine)()
    _seed_two_network_devices(session)
    session.close()

    import quirk.cbom.bridge as bridge_mod

    real_confirm = bridge_mod._confirm_upstream_mitigation
    captured: dict = {}

    def _spy(devices):
        captured["devices"] = devices
        return real_confirm(devices)

    monkeypatch.setattr("quirk.reports.writer._confirm_upstream_mitigation", _spy)
    _raise_for_juniper(monkeypatch)

    from quirk.reports.writer import write_reports

    write_reports(
        _make_writer_cfg(tmp_path, db_path), endpoints=[], findings=[],
        run_stats={"started_utc": _RUN_ID},
    )

    by_host = {d["host"]: d for d in captured.get("devices") or []}
    assert set(by_host) == {"10.0.7.1", "10.0.7.2"}
    assert {c["cve_id"] for c in by_host["10.0.7.1"]["cve_matches"]} == {
        "CVE-2017-12240", "CVE-2016-6382",
    }
    assert by_host["10.0.7.2"]["cve_attempted"] is None


# ---------------------------------------------------------------------------
# Phase 262 D-09 — shared fastapi-free projection module
# ---------------------------------------------------------------------------

_CVE_KEYS = ("cve_matches", "cve_confidence", "cve_attempted", "cve_not_compared")


def test_hardware_projection_imports_no_fastapi():
    import subprocess
    import sys

    out = subprocess.run(
        [sys.executable, "-c",
         "import sys, quirk.scanner.hardware_projection, quirk.merge.scan; "
         "print('fastapi' in sys.modules)"],
        capture_output=True, text=True, check=True,
    )
    assert out.stdout.strip() == "False"


def test_correlate_hardware_cves_unknown_vendor_not_attempted():
    from quirk.scanner.hardware_projection import correlate_hardware_cves

    for vendor in ("Unknown", None):
        res = correlate_hardware_cves(SimpleNamespace(vendor=vendor, model=None))
        assert res == dict.fromkeys(_CVE_KEYS)


def test_correlate_hardware_cves_error_is_per_device(monkeypatch, caplog):
    from quirk.scanner import hw_cve
    from quirk.scanner.hardware_projection import correlate_hardware_cves

    def _boom(*a, **k):
        raise TypeError("boom")

    monkeypatch.setattr(hw_cve, "correlate_device", _boom)
    dev = SimpleNamespace(vendor="Juniper", model=None, firmware_version="1",
                          firmware_os_family="Junos")
    with caplog.at_level("WARNING"):
        res = correlate_hardware_cves(dev)
    assert res == dict.fromkeys(_CVE_KEYS)
    assert "CVE correlation failed" in caplog.text


def test_project_hardware_device_keys_match_writer():
    from quirk.scanner.hardware_projection import project_hardware_device

    dev = HardwareDevice(
        host="10.0.0.1", port=22, vendor="Unknown", pqc_status="unknown",
        confidence="low", fingerprint_method="ssh_banner",
    )
    keys = list(project_hardware_device(dev))
    expected = [
        "vendor", "model", "host", "port", "pqc_status", "remediation_tier",
        "confidence", "fingerprint_method", "eol_date",
        "snmp_sysdescr", "snmp_sysname", "snmp_sysobjectid", "snmp_vendor",
        "snmp_version", "snmp_auth_protocol", "snmp_priv_protocol",
        "bridge_evidence_json", "bridge_confirmed_at",
        "modbus_vendor", "modbus_model", "modbus_firmware", "modbus_probe_state",
        "bacnet_vendor", "bacnet_model", "bacnet_firmware", "bacnet_probe_state",
        "cve_matches", "cve_confidence", "cve_attempted", "cve_not_compared",
        "is_partial_scan",
    ]
    assert keys == expected


# ---------------------------------------------------------------------------
# Phase 262 D-10 — per-scan vs merged CBOM CVE parity
# ---------------------------------------------------------------------------


def _firmware_props(bom_path):
    import json

    bom = json.loads(open(bom_path, encoding="utf-8").read())
    out = []

    def _walk(comps):
        for comp in comps or []:
            if comp.get("type") == "firmware":
                out.append({p["name"]: p["value"] for p in comp.get("properties", [])})
            _walk(comp.get("components"))

    _walk(bom.get("components"))
    return out


def test_cve_parity_merged_and_per_scan_cbom_hw_cve_ids_equal(tmp_path):
    import glob

    db_path = str(tmp_path / "parity.db")
    from quirk.db import init_db, get_session
    from quirk.models import CryptoEndpoint

    init_db(db_path)
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    session = sessionmaker(bind=engine)()
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    session.add(HardwareDevice(
        host="10.0.7.1", port=22, vendor="Cisco", pqc_status="unsupported",
        confidence="high", fingerprint_method="ssh_banner", scanned_at=now,
        probe_status="success", remediation_tier="Tier 1",
        firmware_os_family="IOS", firmware_version="15.2(4)M3",
        scan_run_id=_RUN_ID,
    ))
    session.add(CryptoEndpoint(
        host="10.0.7.1", port=22, protocol="SSH", scanned_at=now,
        scan_run_id=_RUN_ID,
    ))
    session.commit()
    session.close()

    from quirk.reports.writer import write_reports

    out_a = tmp_path / "per_scan"
    cfg = _make_writer_cfg(out_a, db_path)
    write_reports(cfg, endpoints=[], findings=[], run_stats={"started_utc": _RUN_ID})

    from quirk.merge.scan import merge_scan

    out_b = tmp_path / "merged"
    out_b.mkdir()
    with get_session(db_path) as db:
        merge_scan(db, stale_days=30, output_dir=str(out_b))

    def _cve_props(directory):
        paths = glob.glob(str(directory / "**" / "*cbom*.json"), recursive=True)
        assert paths, f"no CBOM JSON under {directory}"
        found = []
        for path in paths:
            found += [p for p in _firmware_props(path) if "quirk:hw-cve-ids" in p]
        return found

    per_scan = _cve_props(out_a)
    merged = _cve_props(out_b)
    assert per_scan and merged, (per_scan, merged)
    ids_a = per_scan[0]["quirk:hw-cve-ids"]
    ids_b = merged[0]["quirk:hw-cve-ids"]
    assert ids_a and ids_a == ids_b
    assert "CVE-2017-12240" in ids_a and "CVE-2016-6382" in ids_a
    conf_a = per_scan[0]["quirk:hw-cve-confidence"]
    assert conf_a and conf_a == merged[0]["quirk:hw-cve-confidence"]
