"""Phase 249 plan 09 (CFG-06 first half; D-13 as amended by A-04).

Hardware lifecycle notifications follow the scan's own config file when that
file carries a ``notifications:`` block, otherwise ``QUIRK_CONFIG_PATH``. The
scheduler path (``dispatch_notifications``) stays environment-only.

No packet leaves the host: the webhook sender is patched and the URL is a
TEST-NET address.
"""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import yaml

from quirk.config import load_config
from quirk.db import get_session, init_db
from quirk.models import (
    HardwareDevice,
    HardwareDriftEvent,
    IntegrationDelivery,
)
from quirk.scanner.hardware_drift import persist_and_reconcile

_BASE = {
    "assessment": {
        "name": "t",
        "data_classification": "internal",
        "report_owner": "o",
        "timezone": "UTC",
    },
    "targets": {
        "fqdns": [],
        "cidrs": [],
        "include_ips": ["192.0.2.10"],
        "exclude_ips": [],
    },
    "scan": {"concurrency": 1, "ports_tls": [443]},
    "output": {"directory": "out", "db_path": "out/q.db"},
}


@pytest.fixture(autouse=True)
def _hook_url(monkeypatch):
    # TEST-NET address; the sender is patched anyway so nothing is transmitted.
    monkeypatch.setenv("LIFECYCLE_TEST_HOOK_URL", "http://192.0.2.1:9/hook")


def _write(path, notifications=None):
    raw = dict(_BASE)
    if notifications is not None:
        raw["notifications"] = notifications
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    return str(path)


def _notif(lifecycle):
    return {
        "notify_on_hardware_lifecycle": lifecycle,
        "webhook": {"url_env": "LIFECYCLE_TEST_HOOK_URL", "timeout_seconds": 1},
    }


def _device():
    return HardwareDevice(
        host="10.0.0.5",
        port=22,
        vendor="Cisco",
        pqc_status="unsupported",
        confidence="high",
        fingerprint_method="ssh_banner",
        probe_status="success",
        scanned_at=datetime(2026, 8, 20, 12, 0, 0),
        remediation_tier="Tier 2",
    )


def _drift():
    return HardwareDriftEvent(
        host="10.0.0.5",
        port=22,
        event_type="tier_crossing",
        old_value="Tier 2",
        new_value="Tier 1",
        detected_at=datetime(2026, 8, 20, 12, 0, 0),
    )


def _rows_after_reconcile(tmp_path, cfg):
    db_path = str(tmp_path / "n.db")
    init_db(db_path)
    with get_session(db_path) as session, patch(
        "quirk.scanner.hardware_drift.reconcile_device_history",
        return_value=[_drift()],
    ), patch(
        "quirk.scanner.hardware_drift.reconcile_vendor_pqc_trend", return_value=[]
    ), patch("quirk.notify.dispatcher._channel_send_webhook", MagicMock()):
        persist_and_reconcile(session, [_device()], cfg=cfg, logger=None)
    with get_session(db_path) as session:
        return session.query(IntegrationDelivery).count()


def test_scan_config_only(tmp_path, monkeypatch):
    monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
    cfg = load_config(_write(tmp_path / "scan.yaml", _notif(True)))
    assert _rows_after_reconcile(tmp_path, cfg) == 1


def test_job_config_without_block_uses_env(tmp_path, monkeypatch):
    env_file = _write(tmp_path / "server.yaml", _notif(True))
    monkeypatch.setenv("QUIRK_CONFIG_PATH", env_file)
    cfg = load_config(_write(tmp_path / "job.yaml"))
    assert _rows_after_reconcile(tmp_path, cfg) == 1


def test_scan_false_beats_env_true(tmp_path, monkeypatch):
    env_file = _write(tmp_path / "server.yaml", _notif(True))
    monkeypatch.setenv("QUIRK_CONFIG_PATH", env_file)
    cfg = load_config(_write(tmp_path / "scan.yaml", _notif(False)))
    assert _rows_after_reconcile(tmp_path, cfg) == 0


def test_cfg_none_uses_env(tmp_path, monkeypatch):
    monkeypatch.setenv("QUIRK_CONFIG_PATH", _write(tmp_path / "s.yaml", _notif(True)))
    assert _rows_after_reconcile(tmp_path, None) == 1


def test_scheduler_path_stays_env_only(tmp_path):
    from quirk.notify import dispatcher

    with patch.object(
        dispatcher, "load_notifications_config", return_value=None
    ) as loader:
        dispatcher.dispatch_notifications(
            SimpleNamespace(), SimpleNamespace(), MagicMock()
        )
    assert loader.call_count >= 1
    for call in loader.call_args_list:
        assert call.args == () and call.kwargs == {}


def test_fork_b3_probe_shape(tmp_path, monkeypatch):
    """Reproduce the archived Fork B3 probe in-process: env unset, config
    enabling the lifecycle key reached only through the scan's own config."""
    monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
    cfg = load_config(_write(tmp_path / "scan.yaml", _notif(True)))
    assert _rows_after_reconcile(tmp_path, cfg) == 1
