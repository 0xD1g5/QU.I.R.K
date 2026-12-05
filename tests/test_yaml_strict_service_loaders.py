"""Phase 249 D-10: service/dashboard loaders refuse duplicate YAML keys (CONFIG-005)."""

from __future__ import annotations

import logging

import pytest

SECRET = "https://hooks.example.invalid/SECRET-WEBHOOK-VALUE"


def _write(tmp_path, text, name="c.yaml"):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return str(p)


def test_notify_config_duplicate_warns(tmp_path, monkeypatch, caplog):
    from quirk.notify.config import load_notifications_config

    p = _write(
        tmp_path,
        f"notifications:\n  webhook_url: {SECRET}\nnotifications:\n  webhook_url: {SECRET}x\n",
    )
    monkeypatch.setenv("QUIRK_CONFIG_PATH", p)
    with caplog.at_level(logging.WARNING):
        assert load_notifications_config() is None
    warns = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert any("notifications" in r.getMessage() for r in warns)
    assert not any("SECRET-WEBHOOK-VALUE" in r.getMessage() for r in caplog.records)


def test_siem_and_ticketing_duplicate_warn(tmp_path, caplog):
    from quirk.siem.config import load_siem_config
    from quirk.ticketing.config import load_ticketing_config

    p = _write(tmp_path, "siem:\n  a: 1\nsiem:\n  a: 2\nticketing:\n  a: 1\nticketing:\n  a: 2\n")
    with caplog.at_level(logging.WARNING):
        assert load_siem_config(p) is None
    assert any("siem" in r.getMessage() for r in caplog.records)
    caplog.clear()
    p2 = _write(tmp_path, "ticketing:\n  a: 1\nticketing:\n  a: 2\n", "t.yaml")
    with caplog.at_level(logging.WARNING):
        assert load_ticketing_config(p2) is None
    assert any("ticketing" in r.getMessage() for r in caplog.records)


def test_server_config_duplicate_raises_named(tmp_path, monkeypatch):
    from quirk.util import server_config

    p = _write(tmp_path, "security:\n  a: 1\nsecurity:\n  b: 2\n")
    data, err = server_config.read_server_config(p)
    assert data is None
    assert err and "security" in err


def test_target_trust_duplicate_named(tmp_path, caplog):
    from quirk.util import target_trust

    p = _write(tmp_path, "clusters: []\nclusters: []\n", "kube.yaml")
    fn = target_trust._kubeconfig_server_hosts
    with caplog.at_level(logging.WARNING):
        hosts = fn(p)
    assert hosts == [p]  # fails closed
    assert any("CONFIG-005" in r.getMessage() and "clusters" in r.getMessage() for r in caplog.records)


def test_reports_output_directory_duplicate_warns(tmp_path, monkeypatch, caplog):
    from quirk.dashboard.api.routes import reports

    p = _write(tmp_path, "output:\n  directory: a\noutput:\n  directory: b\n")
    monkeypatch.setenv("QUIRK_CONFIG_PATH", p)
    with caplog.at_level(logging.DEBUG, logger=reports.logger.name):
        assert reports._output_directory() is None
    recs = [r for r in caplog.records if "CONFIG-005" in r.getMessage()]
    assert recs and all(r.levelno == logging.WARNING for r in recs)
    assert "output" in recs[0].getMessage()


def test_exposure_map_crown_jewels_duplicate_warns(tmp_path, monkeypatch, caplog):
    from quirk.dashboard.api.routes import exposure_map

    p = _write(tmp_path, "assessment:\n  a: 1\nassessment:\n  a: 2\n")
    monkeypatch.setenv("QUIRK_CONFIG_PATH", p)
    with caplog.at_level(logging.DEBUG, logger=exposure_map.logger.name):
        assert exposure_map._declared_crown_jewels() == []
    recs = [r for r in caplog.records if "CONFIG-005" in r.getMessage()]
    assert recs and all(r.levelno == logging.WARNING for r in recs)
    assert "assessment" in recs[0].getMessage()
