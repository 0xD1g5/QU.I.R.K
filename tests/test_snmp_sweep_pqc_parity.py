"""Phase 259 D-07 / HWCVE-03: the bulk SNMP sweep and fingerprinting agree.

One sysDescr through ``fingerprint_one`` (Step 3, probes stubbed) and through
``run_snmp_sweep_and_persist`` (the ``snmp_stubs`` fixture) must give the same
``pqc_status`` and ``confidence``, because both take them from
``hardware_scanner.matrix_pqc``. With ``correlate_eol`` patched to no date the
remediation tier is equal too (RESEARCH Pitfall 8: the two paths store
different models, so a real EOL lookup could differ for reasons outside D-07).

Sweep rows are read back from a FRESH session, never trusted in memory.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from quirk.scanner.hardware_scanner import apply_eol_date
from quirk.scanner.hardware_tier import assign_tier
from tests.test_hardware_scanner import _run_fingerprint
from tests.test_snmp_sweep_persistence import (  # noqa: F401  (fixtures)
    _no_env_community,
    _rows,
    _sweep,
    db_path,
    snmp_stubs,
)

PANOS_DESCR = "Palo Alto Networks PA-220 series firewall"
LAB_DESCR = "Cisco IOS Software, Version 15.2(4)M3, RELEASE SOFTWARE (fc2)"


@pytest.fixture
def no_eol(monkeypatch):
    monkeypatch.setattr(
        "quirk.scanner.hardware_eol.correlate_eol",
        lambda v, m: SimpleNamespace(eol_date=None),
    )


def _both_paths(monkeypatch, db_path, snmp_stubs, host, descr):
    fp = _run_fingerprint(monkeypatch, banner="SSH-2.0-OpenSSH_9.6", sysdescr=descr)
    apply_eol_date(fp)
    fp.remediation_tier = assign_tier(fp)
    snmp_stubs.answers = {host: descr}
    _sweep(db_path, [host])
    rows = _rows(db_path, host)
    assert len(rows) == 1
    return fp, rows[0]


def test_palo_alto_sweep_matches_fingerprint(monkeypatch, db_path, snmp_stubs, no_eol):
    fp, row = _both_paths(monkeypatch, db_path, snmp_stubs, "10.0.5.1", PANOS_DESCR)
    assert fp.fingerprint_method == "snmp"  # the Step 3 path really ran
    assert (row.pqc_status, row.confidence) == (fp.pqc_status, fp.confidence)
    assert row.pqc_status == "unsupported"
    assert row.confidence == "high"
    assert row.remediation_tier == fp.remediation_tier == "Tier 1"


def test_lab_cisco_sweep_matches_fingerprint(monkeypatch, db_path, snmp_stubs, no_eol):
    fp, row = _both_paths(monkeypatch, db_path, snmp_stubs, "10.0.5.2", LAB_DESCR)
    assert (row.pqc_status, row.confidence) == (fp.pqc_status, fp.confidence)
    assert (row.pqc_status, row.confidence) == ("partial", "medium")
    assert row.remediation_tier == fp.remediation_tier == "Tier 2"


def test_sweep_only_palo_alto_is_not_unknown(db_path, snmp_stubs):
    snmp_stubs.answers = {"10.0.5.3": PANOS_DESCR}
    _sweep(db_path, ["10.0.5.3"])
    row = _rows(db_path, "10.0.5.3")[0]
    assert row.vendor == "Palo Alto"
    assert row.pqc_status != "unknown"
    assert row.fingerprint_method == "snmp"


def test_sweep_new_row_fills_lab_firmware(db_path, snmp_stubs):
    snmp_stubs.answers = {"10.0.5.4": LAB_DESCR}
    _sweep(db_path, ["10.0.5.4"])
    row = _rows(db_path, "10.0.5.4")[0]
    assert row.firmware_os_family == "IOS"
    assert row.firmware_version == "15.2(4)M3"


def test_sweep_firmware_matches_fingerprint(monkeypatch, db_path, snmp_stubs, no_eol):
    fp, row = _both_paths(monkeypatch, db_path, snmp_stubs, "10.0.5.5", LAB_DESCR)
    assert (row.firmware_os_family, row.firmware_version) == (
        fp.firmware_os_family, fp.firmware_version,
    )
