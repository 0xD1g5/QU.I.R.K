"""Phase 252 HWFP-02 (D-15/D-16/A-03): one Modbus and one BACnet probe per host
per call, never overlapping on a host, still concurrent across hosts.

No network: probes are patched at their defining module attribute.
"""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

from quirk.models import CryptoEndpoint, HardwareDevice
from quirk.scanner.hardware_scanner import (
    check_in_fingerprint_devices,
    fingerprint_hardware,
    fingerprint_one,
)

_MODBUS = "quirk.scanner.modbus_scanner.probe_modbus_target"
_BACNET = "quirk.scanner.bacnet_scanner.probe_bacnet_target"
_HTTP = "quirk.scanner.hardware_scanner._probe_http_mgmt"


def _ep(host: str, port: int) -> CryptoEndpoint:
    ep = CryptoEndpoint.__new__(CryptoEndpoint)
    ep.__dict__.update(
        host=host, port=port, protocol="TCP", service_detail=None,
        ssh_audit_json=None,
    )
    return ep


def _cfg(modbus=True, bacnet=True):
    return SimpleNamespace(
        connectors=SimpleNamespace(
            enable_modbus=modbus, enable_bacnet=bacnet, snmp_v3_credentials={}
        )
    )


class _Recorder:
    """Records (host, kind, start, end) per probe call under a lock."""

    def __init__(self, delay: float = 0.1):
        self.lock = threading.Lock()
        self.records = []
        self.delay = delay

    def make(self, kind: str, result: dict):
        def _probe(host, *a, **kw):
            start = time.monotonic()
            time.sleep(self.delay)
            end = time.monotonic()
            with self.lock:
                self.records.append((host, kind, start, end))
            return dict(result)

        return _probe

    def for_host(self, host, kind=None):
        return [r for r in self.records if r[0] == host and (kind in (None, r[1]))]


_MB = {
    "modbus_vendor": "Schneider Electric",
    "modbus_model": "M221",
    "modbus_firmware": "1.6",
    "modbus_probe_state": "identified",
}
_BN = {
    "bacnet_vendor": "Trane",
    "bacnet_model": "Tracer",
    "bacnet_firmware": "2.0",
    "bacnet_probe_state": "identified",
}
_A, _B = "10.0.0.20", "10.0.0.21"
_OPEN = {_A: {502}, _B: {502}}


def _run_three(rec: _Recorder):
    eps = [_ep(_A, 22), _ep(_A, 2222), _ep(_B, 22)]
    with patch(_MODBUS, side_effect=rec.make("modbus", _MB)), patch(
        _BACNET, side_effect=rec.make("bacnet", _BN)
    ), patch(_HTTP, return_value=None):
        return fingerprint_hardware(
            eps, timeout=1, cfg=_cfg(), confirmed_open_ports=_OPEN
        )


def test_one_probe_per_host_per_kind() -> None:
    rec = _Recorder()
    _run_three(rec)
    assert len(rec.for_host(_A, "modbus")) == 1
    assert len(rec.for_host(_A, "bacnet")) == 1
    assert len(rec.for_host(_B, "modbus")) == 1
    assert len(rec.for_host(_B, "bacnet")) == 1


def test_no_overlap_on_one_host() -> None:
    rec = _Recorder()
    _run_three(rec)
    spans = sorted(rec.for_host(_A), key=lambda r: r[2])
    assert len(spans) == 2
    for prev, cur in zip(spans, spans[1:]):
        assert cur[2] >= prev[3]


def test_both_rows_get_the_same_result() -> None:
    rec = _Recorder()
    devices = _run_three(rec)
    rows = [d for d in devices if d.host == _A]
    assert len(rows) == 2
    for field in (
        "modbus_vendor", "modbus_model", "modbus_firmware", "modbus_probe_state",
        "bacnet_vendor", "bacnet_model", "bacnet_firmware", "bacnet_probe_state",
    ):
        assert getattr(rows[0], field) == getattr(rows[1], field)
    assert rows[0].modbus_probe_state == "identified"
    assert rows[0].bacnet_probe_state == "identified"


def test_failed_probe_not_retried() -> None:
    calls = []

    def _boom(host, *a, **kw):
        calls.append(host)
        raise RuntimeError("breaker tripped")

    eps = [_ep(_A, 22), _ep(_A, 2222)]
    with patch(_MODBUS, side_effect=_boom), patch(
        _BACNET, return_value=dict(_BN)
    ), patch(_HTTP, return_value=None):
        devices = fingerprint_hardware(
            eps, timeout=1, cfg=_cfg(), confirmed_open_ports={_A: {502}}
        )
    assert calls == [_A]
    assert len(devices) == 2
    assert all(d.modbus_probe_state is None for d in devices)


def test_two_hosts_probe_concurrently() -> None:
    ev_a, ev_b = threading.Event(), threading.Event()
    seen = {}

    def _modbus(host, *a, **kw):
        mine, other = (ev_a, ev_b) if host == _A else (ev_b, ev_a)
        mine.set()
        seen[host] = other.wait(2)
        return dict(_MB)

    eps = [_ep(_A, 22), _ep(_B, 22)]
    with patch(_MODBUS, side_effect=_modbus), patch(_HTTP, return_value=None):
        fingerprint_hardware(
            eps, timeout=1, cfg=_cfg(bacnet=False), confirmed_open_ports=_OPEN
        )
    assert seen == {_A: True, _B: True}


def test_check_in_two_bacnet_devices_one_host_one_probe() -> None:
    known = [
        HardwareDevice(host=_A, port=47808, vendor="Trane",
                       fingerprint_method="bacnet", probe_status="success"),
        HardwareDevice(host=_A, port=47809, vendor="Trane",
                       fingerprint_method="bacnet", probe_status="success"),
    ]
    with patch(_BACNET, return_value=dict(_BN)) as mock_bn, patch(_HTTP, return_value=None):
        out = check_in_fingerprint_devices(known, cfg=_cfg(modbus=False), timeout=1)
    assert len(out) == 2
    assert mock_bn.call_count == 1


def test_direct_fingerprint_one_without_cache_unchanged() -> None:
    with patch(_BACNET, return_value=dict(_BN)) as mock_bn, patch(_HTTP, return_value=None):
        dev = fingerprint_one(_ep(_A, 22), timeout=1, cfg=_cfg(modbus=False))
    assert mock_bn.call_count == 1
    assert dev.bacnet_probe_state == "identified"
