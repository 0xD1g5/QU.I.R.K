"""Phase 252 HWFP-01 (D-14/A-10): check-in re-probe rows carry a computed
remediation tier, so repeated check-ins emit no spurious tier_crossing drift."""
from __future__ import annotations

import datetime as _dt
from types import SimpleNamespace
from unittest.mock import patch

from quirk.db import get_session, init_db
from quirk.models import CryptoEndpoint, HardwareDevice, HardwareDriftEvent
from quirk.scanner.hardware_drift import persist_and_reconcile
from quirk.scanner.hardware_scanner import check_in_fingerprint_devices

_HOST = "10.0.0.77"


def _cfg():
    return SimpleNamespace(
        connectors=SimpleNamespace(
            enable_modbus=False, enable_bacnet=False, snmp_v3_credentials={}
        )
    )


def _known():
    return HardwareDevice(
        host=_HOST, port=22, vendor="Unknown", confidence="low",
        pqc_status="unknown", fingerprint_method="ssh_banner",
        probe_status="success",
    )


def _check_in():
    def _ssh(host, port, timeout, logger=None):
        return CryptoEndpoint(host=host, port=port, service_detail="")

    with patch("quirk.scanner.ssh_scanner.scan_ssh_one", side_effect=_ssh), patch(
        "quirk.scanner.hardware_scanner._probe_http_mgmt", return_value=None
    ):
        return check_in_fingerprint_devices([_known()], cfg=_cfg(), timeout=1)


def test_check_in_row_gets_tier_2() -> None:
    rows = _check_in()
    assert len(rows) == 1
    assert rows[0].remediation_tier == "Tier 2"


def test_two_check_ins_emit_no_tier_crossing(tmp_path) -> None:
    db_path = str(tmp_path / "check_in_tier.db")
    init_db(db_path)
    t0 = _dt.datetime(2026, 12, 1, 12, 0, 0)
    with get_session(db_path) as s:
        s.add(HardwareDevice(
            host=_HOST, port=22, vendor="Unknown", confidence="low",
            pqc_status="unknown", fingerprint_method="ssh_banner",
            probe_status="success", scanned_at=t0, remediation_tier="Tier 2",
        ))
        s.commit()

    for n in (1, 2):
        devices = _check_in()
        for d in devices:
            d.scanned_at = t0 + _dt.timedelta(hours=n)
        with get_session(db_path) as s:
            persist_and_reconcile(s, devices, None, None)

    with get_session(db_path) as s:
        tiers = [r.remediation_tier for r in s.query(HardwareDevice).all()]
        events = s.query(HardwareDriftEvent).filter_by(event_type="tier_crossing").all()
    assert tiers == ["Tier 2"] * 3
    assert events == []
