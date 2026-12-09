"""Phase 252-05: the bulk SNMP sweep (run_snmp_sweep_and_persist).

Pins SNMP-07 (store only real answers, keep results for devices fingerprinted
earlier in the scan, tier every stored device, record the phase) and the
SNMP-06 / SNMP-08 pieces the sweep owns (shared community resolver, v3 level
label). Every persistence assertion reads a FRESH session; in-memory objects
are never trusted (RESEARCH anti-pattern: the sweep used to mutate detached
rows that were never re-added to a session).

CI has no pysnmp: every leg except the missing-extra one monkeypatches
``snmp_scanner._PYSNMP_AVAILABLE`` True and stubs the probe functions.
"""
from __future__ import annotations

import ast
import datetime as _dt
import logging
import os
from types import SimpleNamespace

import pytest

from quirk.db import get_session, init_db
from quirk.models import HardwareDevice, ScanPhaseRecord
from quirk.scanner import snmp_scanner as _snmp
from quirk.scanner.snmp_scanner import parse_sysdescr

SENTINEL = "s3ntinel-C0mmunity-Zq9"
CISCO_DESCR = "Cisco IOS Software, C2960 Software (C2960-LANBASEK9-M), Version 15.0(2)SE"
_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _RecLogger:
    """Records every message on every level (T-140-03 / T-192-03 sweep)."""

    def __init__(self):
        self.lines: list = []

    def _rec(self, msg, *a, **k):
        self.lines.append(str(msg))

    info = debug = warning = error = verbose = _rec


def _ep(host):
    return SimpleNamespace(host=host, port=443)


def _cfg(enable_snmp=True, community="public", explicit=False, v3=None):
    connectors = SimpleNamespace(
        enable_snmp=enable_snmp,
        snmp_community=community,
        _user_set_fields=frozenset({"snmp_community"}) if explicit else frozenset(),
        snmp_v3_credentials=v3 or {},
        enable_modbus=False,
        enable_bacnet=False,
    )
    return SimpleNamespace(
        connectors=connectors,
        scan=SimpleNamespace(timeouts=SimpleNamespace(default_seconds=1)),
        output=SimpleNamespace(db_path=None),
    )


def _run_stats():
    from run_scan import _PhaseRecorder

    return {"timings_sec": {}, "phase_records": _PhaseRecorder()}


@pytest.fixture(autouse=True)
def _no_env_community(monkeypatch):
    monkeypatch.delenv("QUIRK_SNMP_COMMUNITY", raising=False)


@pytest.fixture
def db_path(tmp_path):
    p = str(tmp_path / "snmp_sweep.db")
    init_db(p)
    return p


@pytest.fixture
def snmp_stubs(monkeypatch):
    """pysnmp 'present'; answers keyed by host. Returns a state object."""
    state = SimpleNamespace(answers={}, v3_answers={}, calls=[], communities=[], v3_calls=[],
                            models={})
    monkeypatch.setattr(_snmp, "_PYSNMP_AVAILABLE", True)

    def scan(hosts, community="public", timeout=3, logger=None):
        state.calls.append(list(hosts))
        state.communities.append(community)
        out = []
        for h in hosts:
            descr = state.answers.get(h)
            parsed = parse_sysdescr(descr)
            out.append({
                "host": h,
                "snmp_sysdescr": descr,
                "snmp_sysname": f"name-{h}" if descr else None,
                "snmp_sysobjectid": "1.3.6.1.4.1.9.1.1" if descr else None,
                "vendor": parsed.get("vendor", "Unknown"),
                "model": state.models.get(h, parsed.get("model")),
            })
        return out

    def probe(host, community="public", timeout=3, version="v2c", v3_credential=None):
        state.v3_calls.append((host, version))
        if version == "v3":
            return dict(state.v3_answers.get(host, {}))
        return {"snmp_sysdescr": None}

    monkeypatch.setattr(_snmp, "scan_snmp_targets", scan)
    monkeypatch.setattr(_snmp, "probe_snmp_target", probe)
    return state


def _prefingerprinted(db_path, host, port, *, vendor="Cisco", snmp_version=None,
                      snmp_sysdescr=None, probe_status="success"):
    """Commit a row the way the earlier SSH/hardware persist does, then return
    it DETACHED (get_session uses expire_on_commit=False)."""
    dev = HardwareDevice(
        host=host, port=port, vendor=vendor, model=None,
        pqc_status="unsupported", confidence="high",
        fingerprint_method="ssh_banner", probe_status=probe_status,
        scanned_at=_dt.datetime.now(_dt.timezone.utc).replace(tzinfo=None),
        remediation_tier="Tier 1",
        snmp_version=snmp_version, snmp_sysdescr=snmp_sysdescr,
    )
    with get_session(db_path) as s:
        s.add(dev)
        s.commit()
    return dev


def _sweep(db_path, hosts, *, cfg=None, hw_batch=None, run_stats=None,
           error_endpoints=None, logger=None):
    from run_scan import run_snmp_sweep_and_persist

    run_stats = run_stats if run_stats is not None else _run_stats()
    error_endpoints = error_endpoints if error_endpoints is not None else []
    run_snmp_sweep_and_persist(
        cfg=cfg or _cfg(),
        tls_endpoints=[_ep(h) for h in hosts],
        ssh_endpoints=[],
        pqc_endpoints=[],
        hw_batch=hw_batch if hw_batch is not None else [],
        run_stats=run_stats,
        error_endpoints=error_endpoints,
        logger=logger or _RecLogger(),
        db_path=db_path,
    )
    return run_stats, error_endpoints


def _rows(db_path, host=None):
    with get_session(db_path) as s:
        q = s.query(HardwareDevice)
        if host is not None:
            q = q.filter_by(host=host)
        rows = q.order_by(HardwareDevice.id).all()
        for r in rows:  # touch columns while the session is open
            _ = (r.vendor, r.snmp_version)
        return rows


def _phase(run_stats):
    rows = [r for r in run_stats["phase_records"].rows() if r["phase_name"] == "snmp_scanning"]
    assert len(rows) == 1, rows
    return rows[0]


# --------------------------------------------------------------- D-05 silent host

def test_silent_host_creates_no_row(db_path, snmp_stubs):
    snmp_stubs.answers = {"10.0.0.2": CISCO_DESCR}  # 10.0.0.3 is silent
    _sweep(db_path, ["10.0.0.2", "10.0.0.3"])
    rows = _rows(db_path)
    assert [(r.host, r.port) for r in rows] == [("10.0.0.2", 161)]
    assert rows[0].snmp_version == "v2c"
    assert _rows(db_path, "10.0.0.3") == []


# --------------------------------------------------------------- D-06 / A-07 / A-08

def test_update_lands_for_prefingerprinted_device(db_path, snmp_stubs):
    dev = _prefingerprinted(db_path, "10.0.0.4", 22, vendor="Juniper")
    snmp_stubs.answers = {"10.0.0.4": CISCO_DESCR}
    snmp_stubs.models = {"10.0.0.4": "C2960"}  # SNMP parses a Cisco model
    _sweep(db_path, ["10.0.0.4"], hw_batch=[dev])
    rows = _rows(db_path, "10.0.0.4")
    assert len(rows) == 1  # updated in place, not duplicated
    assert rows[0].id == dev.id
    assert rows[0].snmp_version == "v2c"
    assert rows[0].snmp_sysdescr == CISCO_DESCR
    assert rows[0].vendor == "Juniper"  # banner vendor never overridden
    assert rows[0].model is None  # WR-03: no Cisco model on a Juniper row


@pytest.mark.parametrize("vendor", ["Unknown", "Cisco"])
def test_snmp_model_fills_matching_identity(db_path, snmp_stubs, vendor):
    # WR-03: the SNMP model lands when SNMP also supplied the vendor, or when
    # it parsed the same vendor the row already has.
    dev = _prefingerprinted(db_path, "10.0.0.13", 22, vendor=vendor)
    snmp_stubs.answers = {"10.0.0.13": CISCO_DESCR}
    snmp_stubs.models = {"10.0.0.13": "C2960"}
    _sweep(db_path, ["10.0.0.13"], hw_batch=[dev])
    row = _rows(db_path, "10.0.0.13")[0]
    assert row.vendor == parse_sysdescr(CISCO_DESCR)["vendor"]
    assert row.model == "C2960"


def test_unknown_vendor_is_filled_from_snmp(db_path, snmp_stubs):
    dev = _prefingerprinted(db_path, "10.0.0.5", 22, vendor="Unknown")
    snmp_stubs.answers = {"10.0.0.5": CISCO_DESCR}
    _sweep(db_path, ["10.0.0.5"], hw_batch=[dev])
    rows = _rows(db_path, "10.0.0.5")
    assert len(rows) == 1
    assert rows[0].vendor == parse_sysdescr(CISCO_DESCR)["vendor"] != "Unknown"


def test_update_applies_to_every_row_of_a_host(db_path, snmp_stubs):
    a = _prefingerprinted(db_path, "10.0.0.6", 22)
    b = _prefingerprinted(db_path, "10.0.0.6", 2222)
    snmp_stubs.answers = {"10.0.0.6": CISCO_DESCR}
    _sweep(db_path, ["10.0.0.6"], hw_batch=[a, b])
    rows = _rows(db_path, "10.0.0.6")
    assert len(rows) == 2
    assert all(r.snmp_version == "v2c" and r.snmp_sysdescr == CISCO_DESCR for r in rows)


def test_silent_existing_host_records_none(db_path, snmp_stubs):
    dev = _prefingerprinted(db_path, "10.0.0.7", 22)
    _sweep(db_path, ["10.0.0.7"], hw_batch=[dev])
    rows = _rows(db_path, "10.0.0.7")
    assert len(rows) == 1
    assert rows[0].snmp_version == "none"
    assert rows[0].snmp_sysdescr is None


def test_answered_update_marks_failed_row_success(db_path, snmp_stubs):
    # 252 review WR-02: a row that failed every earlier step and then answered
    # the sweep must read back probe_status="success", or no consumer of
    # successful rows ever sees the update.
    dev = _prefingerprinted(db_path, "10.0.0.11", 502, vendor="Unknown",
                            probe_status="failed")
    snmp_stubs.answers = {"10.0.0.11": CISCO_DESCR}
    _sweep(db_path, ["10.0.0.11"], hw_batch=[dev])
    rows = _rows(db_path, "10.0.0.11")
    assert len(rows) == 1
    assert rows[0].snmp_version == "v2c"
    assert rows[0].probe_status == "success"


def test_silent_update_keeps_failed_row_failed(db_path, snmp_stubs):
    dev = _prefingerprinted(db_path, "10.0.0.12", 502, vendor="Unknown",
                            probe_status="failed")
    _sweep(db_path, ["10.0.0.12"], hw_batch=[dev])
    rows = _rows(db_path, "10.0.0.12")
    assert rows[0].snmp_version == "none"
    assert rows[0].probe_status == "failed"


def test_step3_answer_not_clobbered(db_path, snmp_stubs):
    dev = _prefingerprinted(
        db_path, "10.0.0.8", 22, snmp_version="v2c", snmp_sysdescr="step3 descr",
    )
    snmp_stubs.answers = {"10.0.0.8": CISCO_DESCR}
    _sweep(db_path, ["10.0.0.8"], hw_batch=[dev])
    assert all("10.0.0.8" not in c for c in snmp_stubs.calls)  # not re-probed
    rows = _rows(db_path, "10.0.0.8")
    assert rows[0].snmp_version == "v2c"
    assert rows[0].snmp_sysdescr == "step3 descr"


def test_step3_row_on_mixed_host_not_reprobed_or_clobbered(db_path, snmp_stubs):
    # 252 review WR-01: a banner row (Step 3 never ran, snmp_version None) next
    # to a Step 3 v3 auth+priv row. ONE Step 3 row is enough to skip the host,
    # so the sweep's failing v3 + answering v2c can never replace it (A-07).
    banner = _prefingerprinted(db_path, "10.0.0.10", 22, vendor="Juniper")
    step3 = HardwareDevice(
        host="10.0.0.10", port=2222, vendor="Unknown", model=None,
        pqc_status="unknown", confidence="low", fingerprint_method="none",
        probe_status="success",
        scanned_at=_dt.datetime.now(_dt.timezone.utc).replace(tzinfo=None),
        snmp_version="v3 auth+priv", snmp_auth_protocol="SHA",
        snmp_priv_protocol="AES", snmp_sysdescr=CISCO_DESCR,
        snmp_sysname="edge-1", snmp_vendor="Cisco",
    )
    with get_session(db_path) as s:
        s.add(step3)
        s.commit()
    cred = SimpleNamespace(auth_protocol="SHA", priv_protocol="AES")
    snmp_stubs.answers = {"10.0.0.10": CISCO_DESCR}
    _sweep(db_path, ["10.0.0.10"], cfg=_cfg(v3={"10.0.0.10": cred}),
           hw_batch=[banner, step3])
    assert snmp_stubs.v3_calls == []  # no second round of SNMP traffic
    assert all("10.0.0.10" not in c for c in snmp_stubs.calls)
    by_port = {r.port: r for r in _rows(db_path, "10.0.0.10")}
    assert by_port[2222].snmp_version == "v3 auth+priv"
    assert by_port[2222].snmp_auth_protocol == "SHA"
    assert by_port[2222].snmp_priv_protocol == "AES"
    # WR-07: the Step 3 result reaches the banner row without a new packet,
    # and the banner vendor is never overwritten.
    banner_row = by_port[22]
    assert banner_row.snmp_version == "v3 auth+priv"
    assert banner_row.snmp_auth_protocol == "SHA"
    assert banner_row.snmp_priv_protocol == "AES"
    assert banner_row.snmp_sysdescr == CISCO_DESCR
    assert banner_row.snmp_sysname == "edge-1"
    assert banner_row.vendor == "Juniper"
    assert banner_row.model is None
    assert banner_row.probe_status == "success"


def test_step3_silent_result_copies_label_only(db_path, snmp_stubs):
    # WR-07 with an unanswered Step 3 ("none"): the sibling gets the label
    # (SNMP really was sent to this host) but no fields and no "success".
    banner = _prefingerprinted(db_path, "10.0.0.14", 22, vendor="Juniper",
                               probe_status="failed")
    step3 = _prefingerprinted(db_path, "10.0.0.14", 443, vendor="Unknown",
                              snmp_version="none")
    _sweep(db_path, ["10.0.0.14"], hw_batch=[banner, step3])
    assert snmp_stubs.calls == [] and snmp_stubs.v3_calls == []
    by_port = {r.port: r for r in _rows(db_path, "10.0.0.14")}
    assert by_port[22].snmp_version == "none"
    assert by_port[22].snmp_sysdescr is None
    assert by_port[22].probe_status == "failed"
    assert by_port[22].vendor == "Juniper"


def test_silent_probe_never_overwrites_existing_sysdescr(db_path, snmp_stubs):
    # snmp_version None but a sysdescr present: a silent sweep must not null it.
    dev = _prefingerprinted(db_path, "10.0.0.9", 22, snmp_sysdescr="kept descr")
    _sweep(db_path, ["10.0.0.9"], hw_batch=[dev])
    rows = _rows(db_path, "10.0.0.9")
    assert rows[0].snmp_sysdescr == "kept descr"


# --------------------------------------------- Phase 259 D-07 / D-01 on update

LAB_DESCR = "Cisco IOS Software, Version 15.2(4)M3, RELEASE SOFTWARE (fc2)"


def _reloaded(db_path, dev, **cols):
    """Commit *cols* on *dev*'s row and return it freshly loaded and DETACHED,
    so its committed state (what the sweep's UPDATE diffs against) holds them."""
    with get_session(db_path) as s:
        s.query(HardwareDevice).filter_by(id=dev.id).update(cols)
        s.commit()
    with get_session(db_path) as s:
        row = s.get(HardwareDevice, dev.id)
        for c in cols:
            getattr(row, c)
        s.expunge(row)
    return row


def test_banner_row_keeps_pqc_status_and_confidence(db_path, snmp_stubs):
    # 252 D-06 / 259 D-07: a banner-identified Cisco row (unsupported / high)
    # is never re-rated by the sweep's catalog lookup, even for its own vendor.
    dev = _prefingerprinted(db_path, "10.0.3.1", 22, vendor="Cisco")
    snmp_stubs.answers = {"10.0.3.1": LAB_DESCR}
    _sweep(db_path, ["10.0.3.1"], hw_batch=[dev])
    row = _rows(db_path, "10.0.3.1")[0]
    assert row.snmp_sysdescr == LAB_DESCR  # the update really landed
    assert (row.vendor, row.pqc_status, row.confidence) == ("Cisco", "unsupported", "high")
    assert row.fingerprint_method == "ssh_banner"


def test_unknown_row_gets_catalog_pqc_on_update(db_path, snmp_stubs):
    # The update path fills an unknown status once SNMP supplied the vendor.
    dev = _reloaded(db_path, _prefingerprinted(db_path, "10.0.3.2", 443, vendor="Unknown"),
                    pqc_status="unknown", confidence="low")
    snmp_stubs.answers = {"10.0.3.2": "Palo Alto Networks PA-220 series firewall"}
    _sweep(db_path, ["10.0.3.2"], hw_batch=[dev])
    row = _rows(db_path, "10.0.3.2")[0]
    assert (row.vendor, row.pqc_status, row.confidence) == ("Palo Alto", "unsupported", "high")
    assert row.fingerprint_method == "ssh_banner"  # never touched


def test_update_fills_firmware_from_sysdescr(db_path, snmp_stubs):
    dev = _prefingerprinted(db_path, "10.0.3.3", 22, vendor="Cisco")
    snmp_stubs.answers = {"10.0.3.3": LAB_DESCR}
    _sweep(db_path, ["10.0.3.3"], hw_batch=[dev])
    row = _rows(db_path, "10.0.3.3")[0]
    assert (row.firmware_os_family, row.firmware_version) == ("IOS", "15.2(4)M3")


def test_panos_row_gets_no_version_from_cisco_sysdescr(db_path, snmp_stubs):
    # A-01: the sysDescr family (IOS) differs from the stored family, so the
    # version is not stored and the family is not replaced.
    dev = _reloaded(db_path, _prefingerprinted(db_path, "10.0.3.4", 443, vendor="Palo Alto"),
                    firmware_os_family="PAN-OS")
    snmp_stubs.answers = {"10.0.3.4": LAB_DESCR}
    _sweep(db_path, ["10.0.3.4"], hw_batch=[dev])
    row = _rows(db_path, "10.0.3.4")[0]
    assert row.snmp_sysdescr == LAB_DESCR
    assert row.firmware_os_family == "PAN-OS"
    assert row.firmware_version is None
    assert (row.vendor, row.pqc_status) == ("Palo Alto", "unsupported")


def test_http_identified_row_gets_the_sweep_sysdescr_reading(db_path, snmp_stubs,
                                                              monkeypatch):
    """259 review WR-02, end to end: fingerprint_one identifies the vendor from
    a matched HTTP body, so Step 3 SNMP is skipped and the HTTP body fills
    the firmware reading. The bulk sweep then probes the host (A-07 keeps rows
    with snmp_version None) and its sysDescr, the higher-precedence source,
    replaces the HTTP pair."""
    import quirk.scanner.hardware_scanner as hw_mod
    from quirk.models import CryptoEndpoint

    body = ("<html>Cisco IOS Software, C800 Software (C800-UNIVERSALK9-M), "
            "Version 15.1(1)SY, RELEASE SOFTWARE</html>")
    answers = [{"entry": hw_mod._match_matrix(body), "body": body, "responded": True}]
    monkeypatch.setattr(hw_mod, "_probe_http_mgmt",
                        lambda host, port, timeout: answers.pop(0) if answers else None)
    ep = CryptoEndpoint.__new__(CryptoEndpoint)
    ep.__dict__.update(host="10.0.3.9", port=22, protocol="SSH",
                       service_detail="SSH-2.0-OpenSSH_9.6", ssh_audit_json=None)
    dev = hw_mod.fingerprint_one(ep, timeout=1, cfg=_cfg())
    assert dev.vendor == "Cisco" and dev.snmp_version is None
    assert (dev.firmware_os_family, dev.firmware_version) == ("IOS", "15.1(1)SY")
    with get_session(db_path) as s:
        s.add(dev)
        s.commit()

    snmp_stubs.answers = {"10.0.3.9": LAB_DESCR}
    _sweep(db_path, ["10.0.3.9"], hw_batch=[dev])
    row = _rows(db_path, "10.0.3.9")[0]
    assert row.snmp_sysdescr == LAB_DESCR
    assert (row.firmware_os_family, row.firmware_version) == ("IOS", "15.2(4)M3")


# --------------------------------------------------------------- D-08 tiers

def test_new_row_tier_2_without_eol(db_path, snmp_stubs, monkeypatch):
    monkeypatch.setattr(
        "quirk.scanner.hardware_eol.correlate_eol",
        lambda v, m: SimpleNamespace(eol_date=None),
    )
    snmp_stubs.answers = {"10.0.1.1": CISCO_DESCR}
    _sweep(db_path, ["10.0.1.1"])
    assert _rows(db_path, "10.0.1.1")[0].remediation_tier == "Tier 2"


def test_new_row_tier_na_with_pre_2030_eol(db_path, snmp_stubs, monkeypatch):
    monkeypatch.setattr(
        "quirk.scanner.hardware_eol.correlate_eol",
        lambda v, m: SimpleNamespace(eol_date=_dt.date(2025, 1, 1)),
    )
    snmp_stubs.answers = {"10.0.1.2": CISCO_DESCR}
    _sweep(db_path, ["10.0.1.2"])
    assert _rows(db_path, "10.0.1.2")[0].remediation_tier == "Tier N/A"


# --------------------------------------------------------------- D-09 phase record

def test_phase_record_ran(db_path, snmp_stubs):
    snmp_stubs.answers = {"10.0.2.1": CISCO_DESCR}
    rs, _ = _sweep(db_path, ["10.0.2.1"])
    row = _phase(rs)
    assert row["status"] == "ran"
    assert row["reason"] is None


def test_phase_record_ran_when_all_silent(db_path, snmp_stubs):
    rs, _ = _sweep(db_path, ["10.0.2.2", "10.0.2.3"])
    assert _phase(rs)["status"] == "ran"
    assert _rows(db_path) == []


def test_phase_record_disabled_by_config(db_path, snmp_stubs):
    rs, _ = _sweep(db_path, ["10.0.2.4"], cfg=_cfg(enable_snmp=False))
    row = _phase(rs)
    assert row["status"] == "skipped"
    assert row["reason"] == "disabled-by-config"
    assert row["detail"] == "enable_snmp is false"
    assert snmp_stubs.calls == [] and snmp_stubs.v3_calls == []  # zero probes (T-252-14)


def test_phase_record_no_eligible_targets(db_path, snmp_stubs):
    rs, _ = _sweep(db_path, [])
    row = _phase(rs)
    assert row["status"] == "skipped"
    assert row["reason"] == "no-eligible-targets"


@pytest.mark.parametrize("probe_reported, expected", [(False, 1), (True, 0)])
def test_phase_record_missing_extra(db_path, monkeypatch, probe_reported, expected):
    # IN-06: counted exactly once. When probe_missing_extras did not already
    # report pysnmp the sweep emits the one advisory; when it did, none.
    monkeypatch.setattr(_snmp, "_PYSNMP_AVAILABLE", False)
    monkeypatch.setattr(
        "quirk.util.optional_extra.probe_reports_module",
        lambda cfg, module: probe_reported,
    )
    rs, eps = _sweep(db_path, ["10.0.2.5"])
    row = _phase(rs)
    assert row["status"] == "skipped"
    assert row["reason"] == "missing-extra"
    assert len([e for e in eps if e.scan_error_category == "missing_extra"]) == expected
    assert _rows(db_path) == []


# --------------------------------------------------------------- D-10 / D-11 v3

def test_sweep_v3_auth_no_priv_label(db_path, snmp_stubs):
    cred = SimpleNamespace(auth_protocol="SHA", priv_protocol="AES")
    snmp_stubs.v3_answers = {"10.0.3.1": {
        "snmp_version_used": "v3", "snmp_security_level": "authNoPriv",
        "snmp_sysdescr": CISCO_DESCR, "snmp_sysname": "r1",
        "snmp_sysobjectid": "1.3.6.1.4.1.9.1.1",
    }}
    _sweep(db_path, ["10.0.3.1"], cfg=_cfg(v3={"10.0.3.1": cred}))
    row = _rows(db_path, "10.0.3.1")[0]
    assert row.snmp_version == "v3 authNoPriv"
    assert row.snmp_auth_protocol == "SHA"
    assert row.snmp_priv_protocol is None


# --------------------------------------------------------------- D-03 / D-04 no leak

def test_sweep_community_resolved_and_never_logged(db_path, snmp_stubs, caplog):
    snmp_stubs.answers = {"10.0.4.1": CISCO_DESCR}
    logger = _RecLogger()
    caplog.set_level(logging.DEBUG)
    rs, eps = _sweep(
        db_path, ["10.0.4.1", "10.0.4.2"],
        cfg=_cfg(community=SENTINEL, explicit=True), logger=logger,
    )
    assert snmp_stubs.communities == [SENTINEL]  # resolver value reached the probe
    assert SENTINEL not in caplog.text
    assert not [ln for ln in logger.lines if SENTINEL in ln]
    assert not [r for r in rs["phase_records"].rows() if SENTINEL in str(r)]
    assert not [e for e in eps if SENTINEL in str(getattr(e, "scan_error", ""))]
    for r in _rows(db_path):
        for col in HardwareDevice.__table__.columns:
            assert SENTINEL not in str(getattr(r, col.name, ""))


# --------------------------------------------------------------- W3 main() wiring

def test_main_calls_sweep_helper():
    with open(os.path.join(_REPO, "run_scan.py"), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    main = next(
        n for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name == "main"
    )
    calls = [
        n for n in ast.walk(main)
        if isinstance(n, ast.Call)
        and getattr(n.func, "id", getattr(n.func, "attr", None)) == "run_snmp_sweep_and_persist"
    ]
    assert len(calls) == 1
    assert {k.arg for k in calls[0].keywords} >= {
        "cfg", "tls_endpoints", "ssh_endpoints", "pqc_endpoints", "hw_batch",
        "run_stats", "error_endpoints", "logger", "db_path",
    }


@pytest.mark.slow
def test_main_records_snmp_disabled_row(tmp_path, monkeypatch):
    from tests import connector_coverage_harness as h

    h.scrub_cloud_env(monkeypatch)
    cfg_path = h.build_config(tmp_path, {
        "connectors": {
            "enable_snmp": False,
            "enable_jwt": True, "jwt_targets": ["http://127.0.0.1:1"],
        },
        "security": {"allow_internal_targets": False},
    })
    from quirk.config import load_config

    cfg = load_config(cfg_path)
    h.run_scan_in_process(cfg_path, cfg.output.db_path)
    with get_session(cfg.output.db_path) as s:
        rows = s.query(ScanPhaseRecord).filter_by(phase_name="snmp_scanning").all()
        got = [(r.status, r.reason, r.detail) for r in rows]
    assert got == [("skipped", "disabled-by-config", "enable_snmp is false")]
