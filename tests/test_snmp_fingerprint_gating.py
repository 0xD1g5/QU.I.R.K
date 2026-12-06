"""Phase 252-03 SNMP-06 / SNMP-08: fingerprinting honours enable_snmp.

With enable_snmp false (or cfg absent) no fingerprint path calls an SNMP
function; with it true every path uses the resolved community, none logs it
(T-140-03), and Step 3 labels a v3 success by its real security level.

No network and no pysnmp: probe functions are patched at module attribute,
and ``snmp_scanner._PYSNMP_AVAILABLE`` is forced True so the stubs are
reached (CI has no pysnmp; 252 review WR-04 gates sending on that flag).
"""
from __future__ import annotations

import logging
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from sqlalchemy.orm import configure_mappers

from quirk.models import CryptoEndpoint, HardwareDevice

# _make_ep builds endpoints with __new__; ORM attribute access needs configured
# mappers, otherwise the bridge-walk tests fail when run on their own.
configure_mappers()

SENTINEL = "s3ntinel-c0mmunity-252"
_SYSDESCR = "Cisco IOS Software, C2960 Software, Version 15.2(2)E"


def _make_ep(host="10.1.1.5", port=22, service_detail="SSH-2.0-UnknownThing"):
    ep = CryptoEndpoint.__new__(CryptoEndpoint)
    ep.__dict__["host"] = host
    ep.__dict__["port"] = port
    ep.__dict__["protocol"] = "TCP"
    ep.__dict__["service_detail"] = service_detail
    ep.__dict__["ssh_audit_json"] = None
    return ep


def _cfg(enable_snmp=True, community=None, v3=None):
    user_set = frozenset({"snmp_community"}) if community else frozenset()
    connectors = SimpleNamespace(
        enable_snmp=enable_snmp,
        snmp_community=community or "public",
        _user_set_fields=user_set,
        snmp_v3_credentials=v3 or {},
        enable_modbus=False,
        enable_bacnet=False,
    )
    return SimpleNamespace(connectors=connectors)


class _RecLogger:
    def __init__(self):
        self.lines = []

    def _rec(self, msg, *a, **k):
        self.lines.append(str(msg))

    info = debug = warning = error = v = stamp = _rec


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("QUIRK_SNMP_COMMUNITY", raising=False)
    from quirk.scanner import snmp_scanner

    monkeypatch.setattr(snmp_scanner, "_PYSNMP_AVAILABLE", True)


@pytest.fixture(autouse=True)
def _no_http():
    with patch("quirk.scanner.hardware_scanner._probe_http_mgmt", return_value=None):
        yield


def _recording_probe(result=None, calls=None):
    calls = calls if calls is not None else []

    def _stub(host, *a, **kw):
        calls.append(kw)
        return dict(result or {"snmp_sysdescr": _SYSDESCR})

    return _stub, calls


def _cred(auth="SHA", priv="AES"):
    return SimpleNamespace(
        username="u", auth_protocol=auth, priv_protocol=priv,
        auth_key_env="A", priv_key_env="P",
    )


# ---------------------------------------------------------------- gating

def _assert_no_snmp(cfg):
    from quirk.scanner.hardware_scanner import fingerprint_one

    with patch("quirk.scanner.snmp_scanner.probe_snmp_target") as p, \
         patch("quirk.scanner.snmp_scanner.walk_arp_table") as w, \
         patch("quirk.scanner.snmp_scanner._async_probe") as a, \
         patch("quirk.scanner.snmp_scanner._async_probe_v3") as a3:
        device = fingerprint_one(_make_ep(), timeout=1, cfg=cfg)
    p.assert_not_called()
    w.assert_not_called()
    a.assert_not_called()
    a3.assert_not_called()
    assert device.snmp_version is None


def test_disabled_sends_no_snmp_for_unidentified_ssh_host():
    _assert_no_snmp(_cfg(enable_snmp=False))


def test_cfg_none_sends_no_snmp():
    _assert_no_snmp(None)


def test_connectors_without_enable_snmp_sends_no_snmp():
    _assert_no_snmp(SimpleNamespace(connectors=SimpleNamespace()))


def test_snmp_enabled_helper_fails_closed():
    from quirk.scanner.hardware_scanner import _snmp_enabled

    assert _snmp_enabled(None) is False
    assert _snmp_enabled(SimpleNamespace()) is False
    assert _snmp_enabled(_cfg(enable_snmp=False)) is False
    assert _snmp_enabled(_cfg(enable_snmp=True)) is True


def test_enabled_runs_step3():
    from quirk.scanner.hardware_scanner import fingerprint_one

    stub, calls = _recording_probe()
    with patch("quirk.scanner.snmp_scanner.probe_snmp_target", side_effect=stub):
        device = fingerprint_one(_make_ep(), timeout=1, cfg=_cfg())
    assert len(calls) == 1
    assert device.snmp_version == "v2c"


@pytest.mark.parametrize("answer, label", [
    ({"snmp_sysdescr": None, "snmp_sysname": "edge-1"}, "v2c"),
    ({"snmp_sysdescr": None, "snmp_sysobjectid": "1.3.6.1.4.1.9.1.1"}, "v2c"),
    ({"snmp_sysdescr": None, "snmp_sysname": None, "snmp_sysobjectid": None}, "none"),
])
def test_step3_uses_the_sweeps_answered_predicate(answer, label):
    # 252 review WR-05: Step 3 and the sweep share snmp_answered(), so a host
    # returning only sysName/sysObjectID is "v2c" in both, not "No SNMP".
    from quirk.scanner.hardware_scanner import fingerprint_one
    from quirk.scanner.snmp_scanner import snmp_answered

    stub, _ = _recording_probe(result=answer)
    with patch("quirk.scanner.snmp_scanner.probe_snmp_target", side_effect=stub):
        device = fingerprint_one(_make_ep(), timeout=1, cfg=_cfg())
    assert snmp_answered(answer) is (label == "v2c")
    assert device.snmp_version == label
    if label == "v2c":
        assert device.probe_status == "success"
        assert device.snmp_sysname == answer.get("snmp_sysname")


def test_sweep_and_step3_share_one_predicate():
    import run_scan
    from quirk.scanner import snmp_scanner

    assert not hasattr(run_scan, "_snmp_answered")  # no second copy
    assert snmp_scanner.snmp_answered(None) is False
    assert snmp_scanner.snmp_answered({}) is False


def test_enabled_without_pysnmp_sends_nothing_and_records_none(monkeypatch):
    # 252 review WR-04 / D-02: pysnmp missing means no packet left, so Step 3
    # records snmp_version None (em-dash, never attempted), not "none".
    from quirk.scanner import snmp_scanner

    monkeypatch.setattr(snmp_scanner, "_PYSNMP_AVAILABLE", False)
    _assert_no_snmp(_cfg(enable_snmp=True))


# ------------------------------------------------------------ bridge walk

def _fp_side_effect(ep, *a, **kw):
    if ep.host.endswith(".1"):
        return HardwareDevice(host=ep.host, port=22, vendor="X", pqc_status="supported")
    return HardwareDevice(host=ep.host, port=22, vendor="Y", pqc_status="unknown")


def _run_batch(cfg, ot_only=False):
    from quirk.scanner.hardware_scanner import fingerprint_hardware

    eps = [_make_ep(host="10.9.9.1"), _make_ep(host="10.9.9.2")]
    with patch("quirk.scanner.hardware_scanner.fingerprint_one", side_effect=_fp_side_effect), \
         patch("quirk.scanner.snmp_scanner.walk_arp_table", return_value=[]) as walk:
        fingerprint_hardware(eps, timeout=1, cfg=cfg, ot_only=ot_only)
    return walk


def test_disabled_bridge_walk_not_called():
    assert not _run_batch(_cfg(enable_snmp=False)).called


def test_enabled_bridge_walk_called_once_with_resolved_community():
    walk = _run_batch(_cfg(enable_snmp=True, community=SENTINEL))
    assert walk.call_count == 1
    assert walk.call_args.kwargs["community"] == SENTINEL


def test_ot_only_bridge_walk_not_called():
    assert not _run_batch(_cfg(enable_snmp=True), ot_only=True).called


def test_bridge_walk_not_called_without_pysnmp(monkeypatch):
    from quirk.scanner import snmp_scanner

    monkeypatch.setattr(snmp_scanner, "_PYSNMP_AVAILABLE", False)
    assert not _run_batch(_cfg(enable_snmp=True)).called


# -------------------------------------------------------------- community

def test_community_plain_v2c():
    from quirk.scanner.hardware_scanner import fingerprint_one

    stub, calls = _recording_probe()
    with patch("quirk.scanner.snmp_scanner.probe_snmp_target", side_effect=stub):
        fingerprint_one(_make_ep(), timeout=1, cfg=_cfg(community=SENTINEL))
    assert calls and all(c["community"] == SENTINEL for c in calls)


def test_community_v3_protocol_mismatch_fallback():
    from quirk.scanner.hardware_scanner import fingerprint_one

    calls = []

    def stub(host, *a, **kw):
        calls.append(kw)
        if kw.get("version") == "v3":
            return {"snmp_v3_failure_kind": "protocol-mismatch"}
        return {"snmp_sysdescr": _SYSDESCR}

    cfg = _cfg(community=SENTINEL, v3={"10.1.1.5": _cred()})
    with patch("quirk.scanner.snmp_scanner.probe_snmp_target", side_effect=stub):
        device = fingerprint_one(_make_ep(), timeout=1, cfg=cfg)
    v2 = [c for c in calls if c.get("version") != "v3"]
    assert v2 and all(c["community"] == SENTINEL for c in v2)
    assert device.snmp_version == "v3-protocol-mismatch"


def test_community_v3_failed_fallback():
    from quirk.scanner.hardware_scanner import fingerprint_one

    calls = []

    def stub(host, *a, **kw):
        calls.append(kw)
        if kw.get("version") == "v3":
            return {"snmp_v3_failure_kind": "auth-failed"}
        return {"snmp_sysdescr": _SYSDESCR}

    cfg = _cfg(community=SENTINEL, v3={"10.1.1.5": _cred()})
    with patch("quirk.scanner.snmp_scanner.probe_snmp_target", side_effect=stub):
        fingerprint_one(_make_ep(), timeout=1, cfg=cfg)
    v2 = [c for c in calls if c.get("version") != "v3"]
    assert v2 and all(c["community"] == SENTINEL for c in v2)


def test_community_env_beats_default(monkeypatch):
    from quirk.scanner.hardware_scanner import fingerprint_one

    monkeypatch.setenv("QUIRK_SNMP_COMMUNITY", "env-comm-252")
    stub, calls = _recording_probe()
    with patch("quirk.scanner.snmp_scanner.probe_snmp_target", side_effect=stub):
        fingerprint_one(_make_ep(), timeout=1, cfg=_cfg())
    assert calls and all(c["community"] == "env-comm-252" for c in calls)


def test_no_literal_public_in_source():
    import inspect
    import quirk.scanner.hardware_scanner as hs

    assert 'community="public"' not in inspect.getsource(hs)


# ---------------------------------------------------------------- no leak

def _assert_no_leak(caplog, logger, device):
    assert SENTINEL not in caplog.text
    for rec in caplog.records:
        assert SENTINEL not in rec.getMessage()
        assert SENTINEL not in repr(rec.args)
    assert all(SENTINEL not in line for line in logger.lines)
    if device is not None:
        assert all(SENTINEL not in str(v) for v in vars(device).values())


def test_community_never_logged_step3(caplog):
    from quirk.scanner.hardware_scanner import fingerprint_one

    lg = _RecLogger()
    stub, _ = _recording_probe()
    with caplog.at_level(logging.DEBUG), \
         patch("quirk.scanner.snmp_scanner.probe_snmp_target", side_effect=stub):
        device = fingerprint_one(_make_ep(), timeout=1, logger=lg,
                                 cfg=_cfg(community=SENTINEL))
    _assert_no_leak(caplog, lg, device)


def test_community_never_logged_bridge_walk(caplog):
    from quirk.scanner.hardware_scanner import fingerprint_hardware

    lg = _RecLogger()
    eps = [_make_ep(host="10.9.9.1"), _make_ep(host="10.9.9.2")]

    def boom(*a, **kw):
        raise RuntimeError("walk failed")

    with caplog.at_level(logging.DEBUG), \
         patch("quirk.scanner.hardware_scanner.fingerprint_one", side_effect=_fp_side_effect), \
         patch("quirk.scanner.snmp_scanner.walk_arp_table", side_effect=boom):
        devices = fingerprint_hardware(eps, timeout=1, logger=lg,
                                       cfg=_cfg(community=SENTINEL))
    _assert_no_leak(caplog, lg, None)
    for d in devices:
        assert all(SENTINEL not in str(v) for v in vars(d).values())


# ------------------------------------------------------- Step 3 v3 levels

def _v3(level):
    from quirk.scanner.hardware_scanner import fingerprint_one

    stub, _ = _recording_probe({
        "snmp_version_used": "v3",
        "snmp_security_level": level,
        "snmp_sysdescr": _SYSDESCR,
    })
    cfg = _cfg(v3={"10.1.1.5": _cred("SHA", "AES")})
    with patch("quirk.scanner.snmp_scanner.probe_snmp_target", side_effect=stub):
        return fingerprint_one(_make_ep(), timeout=1, cfg=cfg)


def test_v3_auth_no_priv_step3():
    d = _v3("authNoPriv")
    assert d.snmp_version == "v3 authNoPriv"
    assert d.snmp_auth_protocol == "SHA"
    assert d.snmp_priv_protocol is None


def test_v3_no_auth_no_priv_step3():
    d = _v3("noAuthNoPriv")
    assert d.snmp_version == "v3 noAuthNoPriv"
    assert d.snmp_auth_protocol is None
    assert d.snmp_priv_protocol is None


def test_v3_auth_priv_step3():
    d = _v3("authPriv")
    assert d.snmp_version == "v3 auth+priv"
    assert d.snmp_auth_protocol == "SHA"
    assert d.snmp_priv_protocol == "AES"
