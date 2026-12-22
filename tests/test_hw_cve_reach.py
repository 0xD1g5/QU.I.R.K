"""Phase 259 (HWCVE-01, D-01 / D-02 / A-01): firmware CVE reach, end to end.

LEDGER.md:115 had three defects: no version reached ``correlate_device``, the
network-OS catalog key ``("Cisco", "IOS")`` never matched (it was keyed on
``device.model``), and ``sysdescrparser`` could not read the lab string. This
file builds ``HardwareDevice`` rows in a tmp SQLite DB and drives them through
all three correlation call sites:

1. the dashboard API (``routes/scan.py::_derive_hardware_findings``),
2. the CLI report writer's hardware device dicts (``reports/writer.py``),
3. drift (``hardware_drift.cve_delta`` / ``_cve_ids_for_row``).

Two row styles must both reach the catalog:

- an *old-style* (pre-259) row with only ``snmp_sysdescr`` set -> the
  read-time sysDescr fallback in ``hw_cve._firmware_reading``;
- a *new-style* row with ``firmware_version`` / ``firmware_os_family`` set.

Mutation proofs (D-13): (e) removing the ``os_family`` key lookup in
``correlate_device`` turns the new-row tests red; (k) removing the
``snmp_sysdescr`` fallback turns the old-row tests red.

259 review WR-07: the NX-OS and ASA negatives must be able to fail. Both rows
carry ``model="IOS"`` (any string reaches the console ingest's ``model``), so
the ``("Cisco", "IOS")`` entries ARE one lookup away from them: an NX-OS row
with a stored family and an ASA row with a stored version and no family (the
A-01 hazard, ``9.16(3) < 15.7``). Re-adding the model-keyed lookup in
``correlate_device`` (WR-03) turns every ``*_nxos_*`` / ``*_asa_*`` test red.
"""
from __future__ import annotations

import datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from quirk.models import HardwareDevice
from quirk.scanner import hw_cve

LAB_SYSDESCR = "Cisco IOS Software, Version 15.2(4)M3, RELEASE SOFTWARE (fc2)"
IOS_CVES = {"CVE-2017-12240", "CVE-2016-6382"}

OLD_HOST = "10.9.0.1"   # pre-259 row: snmp_sysdescr only
NEW_HOST = "10.9.0.2"   # post-259 row: stored columns
NXOS_HOST = "10.9.0.3"  # Cisco NX-OS: must not reach IOS entries
UNK_HOST = "10.9.0.4"   # vendor "Unknown": skipped at the call site
ASA_HOST = "10.9.0.5"   # Cisco ASA, no family: must not reach IOS entries
NOCMP_HOST = "10.9.0.6"  # IOS family, version not read: "not compared"

NXOS_SYSDESCR = (
    "Cisco NX-OS(tm) n9000, Software (n9000-dk9), Version 9.3(8), "
    "RELEASE SOFTWARE (fc1)"
)
ASA_SYSDESCR = "Cisco Adaptive Security Appliance Version 9.16(3)"


REACH_RUN_ID = "2026-12-21T10:00:00+00:00"


def _base(host: str, **kw) -> dict:
    row = dict(
        host=host,
        port=22,
        vendor="Cisco",
        model=None,
        pqc_status="partial",
        confidence="medium",
        fingerprint_method="snmp_sysdescr",
        scanned_at=datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None),
        probe_status="success",
        scan_run_id=REACH_RUN_ID,  # Phase 262 D-05: the writer reads only its own scan
    )
    row.update(kw)
    return row


def _rows() -> list[dict]:
    return [
        _base(OLD_HOST, snmp_sysdescr=LAB_SYSDESCR),
        _base(
            NEW_HOST,
            firmware_version="15.2(4)M3",
            firmware_os_family="IOS",
        ),
        _base(
            NXOS_HOST,
            model="IOS",
            snmp_sysdescr=NXOS_SYSDESCR,
            firmware_version="9.3(8)",
            firmware_os_family="NX-OS",
        ),
        _base(UNK_HOST, vendor="Unknown", snmp_sysdescr=LAB_SYSDESCR),
        _base(
            ASA_HOST,
            model="IOS",
            snmp_sysdescr=ASA_SYSDESCR,
            firmware_version="9.16(3)",
            firmware_os_family=None,
        ),
        _base(NOCMP_HOST, firmware_os_family="IOS"),
    ]


@pytest.fixture()
def reach_db(tmp_path):
    from quirk.db import init_db

    db_path = str(tmp_path / "reach.db")
    init_db(db_path)
    engine = create_engine(f"sqlite:///{db_path}")
    session = sessionmaker(bind=engine)()
    for kw in _rows():
        session.add(HardwareDevice(**kw))
    session.commit()
    session.close()
    engine.dispose()
    return db_path


def _session(db_path):
    engine = create_engine(f"sqlite:///{db_path}")
    return sessionmaker(bind=engine)()


# ---------------------------------------------------------------------------
# Reading functions (D-01)
# ---------------------------------------------------------------------------


def test_firmware_reading_chain_order() -> None:
    from quirk.scanner.hw_cve import (
        firmware_for_correlation,
        os_family_for_correlation,
    )

    full = SimpleNamespace(
        modbus_firmware="1.2",
        bacnet_firmware="9",
        firmware_version="15.2(4)M3",
        firmware_os_family="IOS",
        snmp_sysdescr=LAB_SYSDESCR,
    )
    assert firmware_for_correlation(full) == "1.2"
    assert os_family_for_correlation(full) is None

    full.modbus_firmware = None
    assert firmware_for_correlation(full) == "9"
    assert os_family_for_correlation(full) is None

    full.bacnet_firmware = ""
    assert firmware_for_correlation(full) == "15.2(4)M3"
    assert os_family_for_correlation(full) == "IOS"

    old = SimpleNamespace(snmp_sysdescr=LAB_SYSDESCR)
    assert firmware_for_correlation(old) == "15.2(4)M3"
    assert os_family_for_correlation(old) == "IOS"

    nothing = SimpleNamespace(snmp_sysdescr="Linux router 5.10")
    assert firmware_for_correlation(nothing) is None
    assert os_family_for_correlation(nothing) is None


def test_stored_family_never_borrows_a_foreign_sysdescr_version() -> None:
    """A-01: a stored family with no stored version takes the sysDescr
    version only when the sysDescr's family is the same family."""
    from quirk.scanner.hw_cve import (
        firmware_for_correlation,
        os_family_for_correlation,
    )

    row = SimpleNamespace(
        firmware_version=None,
        firmware_os_family="NX-OS",
        snmp_sysdescr=LAB_SYSDESCR,  # IOS text
    )
    assert os_family_for_correlation(row) == "NX-OS"
    assert firmware_for_correlation(row) is None


# ---------------------------------------------------------------------------
# Path 1: dashboard API
# ---------------------------------------------------------------------------


def _api_by_host(db_path) -> dict:
    from quirk.dashboard.api.routes.scan import _derive_hardware_findings

    session = _session(db_path)
    try:
        findings = _derive_hardware_findings(
            session,
            datetime.datetime.now(datetime.timezone.utc),
            scan_run_ids={REACH_RUN_ID},
        )
    finally:
        session.close()
    return {f.host: f for f in findings}


def test_api_old_row_reaches_ios_cves(reach_db) -> None:
    f = _api_by_host(reach_db)[OLD_HOST]
    assert {m["cve_id"] for m in f.cve_matches} == IOS_CVES
    assert f.cve_confidence == "high"


def test_api_new_row_reaches_ios_cves(reach_db) -> None:
    f = _api_by_host(reach_db)[NEW_HOST]
    assert {m["cve_id"] for m in f.cve_matches} == IOS_CVES
    assert f.cve_confidence == "high"


def test_asa_sysdescr_reads_no_family() -> None:
    """A-01: ASA text names no network-OS family the extractor knows, so a
    row carrying it has no family and no version from it."""
    assert hw_cve.extract_os_version(ASA_SYSDESCR) == (None, None)
    row = SimpleNamespace(snmp_sysdescr=ASA_SYSDESCR, firmware_version="9.16(3)")
    assert hw_cve.os_family_for_correlation(row) is None


@pytest.mark.parametrize("host", [NXOS_HOST, ASA_HOST], ids=["nxos", "asa"])
def test_api_nxos_and_asa_rows_get_no_cve(reach_db, host) -> None:
    f = _api_by_host(reach_db)[host]
    assert f.cve_attempted is True
    assert f.cve_matches == []
    assert f.cve_confidence is None


def test_api_not_compared_row_carries_the_count(reach_db) -> None:
    """259 review WR-05: an IOS row whose version was not read reaches the
    two version-ranged IOS entries without comparing either; the API says so
    (cve_not_compared), so /print does not render "no CVE match"."""
    by_host = _api_by_host(reach_db)
    f = by_host[NOCMP_HOST]
    assert f.cve_attempted is True
    assert f.cve_matches == []
    assert f.cve_not_compared == 2
    assert by_host[NEW_HOST].cve_not_compared == 0
    assert by_host[UNK_HOST].cve_not_compared is None


def test_api_unknown_vendor_skipped(reach_db) -> None:
    f = _api_by_host(reach_db)[UNK_HOST]
    assert f.cve_matches is None
    assert f.cve_attempted is None


# ---------------------------------------------------------------------------
# Path 2: CLI report writer hardware dicts
# ---------------------------------------------------------------------------


def _writer_by_host(tmp_path, db_path, monkeypatch) -> dict:
    import quirk.cbom.bridge as bridge_mod

    real_confirm = bridge_mod._confirm_upstream_mitigation
    captured: dict = {}

    def _spy(devices):
        captured["devices"] = devices
        return real_confirm(devices)

    monkeypatch.setattr("quirk.reports.writer._confirm_upstream_mitigation", _spy)
    from quirk.reports.writer import write_reports

    cfg = SimpleNamespace(
        output=SimpleNamespace(directory=str(tmp_path / "out"), db_path=db_path),
        assessment=SimpleNamespace(
            name="Phase 259-04 reach",
            report_owner="Test Owner",
            data_classification="Internal",
            timezone="UTC",
        ),
        intelligence=SimpleNamespace(profile="balanced", calibration_overrides=None),
    )
    (tmp_path / "out").mkdir()
    write_reports(cfg, endpoints=[], findings=[], run_stats={"started_utc": REACH_RUN_ID})
    assert captured.get("devices"), "writer built no hardware dicts"
    return {d["host"]: d for d in captured["devices"]}


def test_writer_old_and_new_rows_reach_ios_cves(tmp_path, reach_db, monkeypatch) -> None:
    by_host = _writer_by_host(tmp_path, reach_db, monkeypatch)
    for host in (OLD_HOST, NEW_HOST):
        d = by_host[host]
        assert {m["cve_id"] for m in d["cve_matches"]} == IOS_CVES, host
        assert d["cve_confidence"] == "high", host
    for host in (NXOS_HOST, ASA_HOST):
        assert by_host[host]["cve_attempted"] is True, host
        assert by_host[host]["cve_matches"] == [], host
    assert by_host[UNK_HOST]["cve_matches"] is None
    # 259 review WR-05: the CLI report's dict carries the not-compared count.
    assert by_host[NOCMP_HOST]["cve_not_compared"] == 2
    assert by_host[NEW_HOST]["cve_not_compared"] == 0


# ---------------------------------------------------------------------------
# Path 3: drift
# ---------------------------------------------------------------------------


def _rows_by_host(db_path) -> dict:
    session = _session(db_path)
    try:
        rows = session.query(HardwareDevice).all()
        session.expunge_all()
    finally:
        session.close()
    return {r.host: r for r in rows}


def test_drift_old_row_correlates_ios_cves(reach_db) -> None:
    from quirk.scanner.hardware_drift import _cve_ids_for_row

    assert _cve_ids_for_row(_rows_by_host(reach_db)[OLD_HOST]) == IOS_CVES


def test_drift_new_row_correlates_ios_cves(reach_db) -> None:
    from quirk.scanner.hardware_drift import _cve_ids_for_row

    assert _cve_ids_for_row(_rows_by_host(reach_db)[NEW_HOST]) == IOS_CVES


def test_drift_no_delta_between_pre_and_post_259_rows(reach_db) -> None:
    """A-03: an SNMP row read before 259 (sysDescr only) and after 259
    (columns filled) resolve the same reading, so no cve_delta event."""
    from quirk.scanner.hardware_drift import cve_delta

    rows = _rows_by_host(reach_db)
    old, new = rows[OLD_HOST], rows[NEW_HOST]
    assert cve_delta(old, new) == set()
    assert cve_delta(new, old) == set()
    assert cve_delta(new, new) == set()


@pytest.mark.parametrize("host", [NXOS_HOST, ASA_HOST], ids=["nxos", "asa"])
def test_drift_nxos_and_asa_rows_get_no_cve(reach_db, host) -> None:
    from quirk.scanner.hardware_drift import _cve_ids_for_row

    assert _cve_ids_for_row(_rows_by_host(reach_db)[host]) == set()
