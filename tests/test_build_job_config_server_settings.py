"""Phase 250 plan 08 (ADMIN-04; D-13, D-15, A-07): admin settings reach job YAMLs.

run_scan reads only the job YAML, so ``build_job_config_dict`` writes the
server's effective block, and every dashboard path reading server security
threads the DB.  Fail-closed behaviour on an unreadable config.yaml is kept.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from quirk.config import load_config
from quirk.dashboard.api.app import create_app
from quirk.dashboard.api.deps import get_db
from quirk.dashboard.api.routes.jobs import build_job_config_dict
from quirk.models import ServerSetting
from quirk.util import server_settings as ss
from tests.conftest import make_isolated_memory_engine
from tests.test_job_trusted_targets import (
    _fake_popen,
    _patch_probe_all_available,
)

NOTIFY = {"slack": {"slack_webhook_env": "QUIRK_NOTIFY_SLACK_URL"}}


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)
    engine = make_isolated_memory_engine()
    maker = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override():
        s = maker()
        try:
            yield s
        finally:
            s.close()

    app = create_app()
    app.dependency_overrides[get_db] = override
    client = TestClient(app, raise_server_exceptions=False)
    seed = maker()
    yield client, seed, tmp_path, monkeypatch
    seed.close()


def _bypass_auth(client):
    """require_auth itself 503s on an unreadable config (its own gate); bypass
    it so the HANDLER-level fail-closed behaviour is what these tests prove."""
    from quirk.dashboard.api.middleware.auth import require_auth

    client.app.dependency_overrides[require_auth] = lambda: None


def _yaml(monkeypatch, tmp_path, doc=None, raw=None):
    path = tmp_path / "server.yaml"
    path.write_text(raw if raw is not None else yaml.safe_dump(doc or {}))
    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(path))
    return path


def _row(db, key, value):
    db.add(ServerSetting(key=key, value_json=json.dumps(value), updated_at=datetime(2026, 1, 1)))
    db.commit()


def _build(tmp_path, **kw):
    return build_job_config_dict(
        tmp_path / "out", "example.com", "db.sqlite", "balanced", **kw
    )


def _load(tmp_path, config):
    p = tmp_path / "job.yaml"
    p.write_text(yaml.dump(config))
    return load_config(str(p))


# --------------------------------------------------------------------------
# build_job_config_dict
# --------------------------------------------------------------------------

@pytest.mark.parametrize("port_scope", ["common", "top1000", "all", "custom"])
def test_none_and_empty_server_settings_are_byte_identical(tmp_path, port_scope):
    kw = {"custom_ports": "443,8443"} if port_scope == "custom" else {}
    base = _build(tmp_path, port_scope=port_scope, **kw)
    assert _build(tmp_path, port_scope=port_scope, server_settings=None, **kw) == base
    assert _build(tmp_path, port_scope=port_scope, server_settings={}, **kw) == base
    assert yaml.dump(_build(tmp_path, port_scope=port_scope, server_settings={}, **kw)) == yaml.dump(base)


def test_aliases_flags_retention_notifications_written(tmp_path):
    block = {
        "remediation_aliases": {"old.corp": "new.corp"},
        "security": {"allow_cleartext_broker_probe": True, "allow_insecure_jwks": True},
        "scan": {
            "hardware_history_retention_days": 90,
            "hardware_drift_event_retention_days": 400,
        },
        "notifications": NOTIFY,
    }
    cfg = _build(tmp_path, server_settings=block, trusted_targets=["a.example.com"])
    assert cfg["remediation_aliases"] == {"old.corp": "new.corp"}
    assert cfg["security"]["allow_cleartext_broker_probe"] is True
    assert cfg["security"]["allow_insecure_jwks"] is True
    assert cfg["security"]["trusted_targets"] == ["a.example.com"]
    assert cfg["security"]["allow_internal_targets"] is False
    assert cfg["scan"]["hardware_history_retention_days"] == 90
    assert cfg["scan"]["hardware_drift_event_retention_days"] == 400
    assert cfg["notifications"] == NOTIFY
    loaded = _load(tmp_path, cfg)
    assert loaded.remediation_aliases == {"old.corp": "new.corp"}
    assert loaded.security.allow_cleartext_broker_probe is True
    assert loaded.security.allow_insecure_jwks is True
    assert loaded.scan.hardware_history_retention_days == 90
    assert loaded.scan.hardware_drift_event_retention_days == 400


def test_server_block_is_not_aliased_into_the_caller_dict(tmp_path):
    block = {"remediation_aliases": {"a": "b"}, "scan": {"hardware_history_retention_days": 7}}
    cfg = _build(tmp_path, server_settings=block)
    cfg["remediation_aliases"]["x"] = "y"
    assert block["remediation_aliases"] == {"a": "b"}


def test_yaml_sourced_aliases_reach_the_job_yaml(env):
    _client, seed, tmp_path, mp = env
    _yaml(mp, tmp_path, {"remediation_aliases": {"y.old": "y.new"}})
    cfg = _build(tmp_path, server_settings=ss.server_job_block(ss.resolve_server_settings(seed)))
    assert cfg["remediation_aliases"] == {"y.old": "y.new"}


def test_yaml_sourced_notifications_not_written(env):
    _client, seed, tmp_path, mp = env
    _yaml(mp, tmp_path, {"notifications": {"slack": {"slack_webhook_env": "X_URL"}}})
    cfg = _build(tmp_path, server_settings=ss.server_job_block(ss.resolve_server_settings(seed)))
    assert "notifications" not in cfg


def test_no_admin_rows_no_yaml_keys_is_byte_identical(env):
    _client, seed, tmp_path, mp = env
    _yaml(mp, tmp_path, {})
    block = ss.server_job_block(ss.resolve_server_settings(seed))
    assert block == {}
    assert _build(tmp_path, server_settings=block) == _build(tmp_path)


def test_scan_overlay_cannot_carry_retention(tmp_path):
    with pytest.raises(ValueError):
        _build(tmp_path, scan_overlay={"hardware_history_retention_days": 1})


# --------------------------------------------------------------------------
# POST /api/jobs end to end
# --------------------------------------------------------------------------

def _post(client):
    return client.post(
        "/api/jobs", json={"targets": "example.com"}, headers={"X-Quirk-Request": "1"}
    )


def test_post_jobs_writes_admin_values_into_job_yaml(env):
    client, seed, tmp_path, mp = env
    _patch_probe_all_available(mp)
    mp.setattr("quirk.dashboard.api.routes.jobs.subprocess.Popen", _fake_popen)
    _yaml(mp, tmp_path, {})
    _row(seed, "remediation_aliases", {"old.corp": "new.corp"})
    _row(seed, "security.allow_insecure_jwks", True)
    _row(seed, "scan.hardware_history_retention_days", 90)
    _row(seed, "notifications", NOTIFY)
    resp = _post(client)
    assert resp.status_code == 201, resp.text
    path = Path("output/jobs") / resp.json()["job_id"] / "config.yaml"
    written = yaml.safe_load(path.read_text())
    assert written["remediation_aliases"] == {"old.corp": "new.corp"}
    assert written["security"]["allow_insecure_jwks"] is True
    assert written["scan"]["hardware_history_retention_days"] == 90
    assert written["notifications"] == NOTIFY


def test_post_jobs_admin_trusted_targets_are_enforced(env):
    client, seed, tmp_path, mp = env
    _patch_probe_all_available(mp)
    mp.setattr("quirk.dashboard.api.routes.jobs.subprocess.Popen", _fake_popen)
    _yaml(mp, tmp_path, {})
    _row(seed, "security.trusted_targets", ["10.0.0.0/24"])
    resp = _post(client)
    assert resp.status_code == 422, resp.text


def test_post_jobs_without_admin_rows_has_no_server_keys(env):
    client, _seed, tmp_path, mp = env
    _patch_probe_all_available(mp)
    mp.setattr("quirk.dashboard.api.routes.jobs.subprocess.Popen", _fake_popen)
    _yaml(mp, tmp_path, {})
    resp = _post(client)
    assert resp.status_code == 201, resp.text
    written = yaml.safe_load(
        (Path("output/jobs") / resp.json()["job_id"] / "config.yaml").read_text()
    )
    for k in ("remediation_aliases", "notifications"):
        assert k not in written
    assert written["security"] == {"allow_internal_targets": False}
    assert "hardware_history_retention_days" not in written["scan"]


def test_post_jobs_malformed_yaml_with_admin_rows_is_503(env):
    client, seed, tmp_path, mp = env
    _patch_probe_all_available(mp)
    mp.setattr("quirk.dashboard.api.routes.jobs.subprocess.Popen", _fake_popen)
    _bypass_auth(client)
    _yaml(mp, tmp_path, raw="security: [unclosed\n")
    _row(seed, "remediation_aliases", {"a": "b"})
    resp = _post(client)
    assert resp.status_code == 503, resp.text
    assert "DASHBOARD-014" in resp.text


# --------------------------------------------------------------------------
# Preview / internal-target-check (task 2)
# --------------------------------------------------------------------------

def test_preview_shows_admin_values_like_the_submitted_job(env):
    client, seed, tmp_path, mp = env
    _yaml(mp, tmp_path, {})
    _row(seed, "remediation_aliases", {"old.corp": "new.corp"})
    _row(seed, "security.allow_cleartext_broker_probe", True)
    _row(seed, "scan.hardware_history_retention_days", 90)
    resp = client.get("/api/config/effective", params={"targets": "example.com"})
    assert resp.status_code == 200, resp.text
    raw = resp.json()["raw"]
    assert raw["security"]["allow_cleartext_broker_probe"] is True
    assert raw["scan"]["hardware_history_retention_days"] == 90
    from quirk.dashboard.api.config_preview import resolve_effective_config

    cfg, overlay, _ = resolve_effective_config(targets="example.com", db=seed)
    assert overlay["remediation_aliases"] == {"old.corp": "new.corp"}
    assert cfg.remediation_aliases == {"old.corp": "new.corp"}


def test_preview_without_db_ignores_admin_rows(env):
    _client, seed, tmp_path, mp = env
    _yaml(mp, tmp_path, {})
    _row(seed, "remediation_aliases", {"old.corp": "new.corp"})
    from quirk.dashboard.api.config_preview import resolve_effective_config

    _cfg, overlay, _ = resolve_effective_config(targets="example.com")
    assert "remediation_aliases" not in overlay


def test_internal_target_check_honours_admin_allow_internal(env):
    client, seed, tmp_path, mp = env
    _yaml(mp, tmp_path, {})
    _row(seed, "security.allow_internal_targets", True)
    resp = client.post(
        "/api/config/internal-target-check",
        json={"connectors": {}},
        headers={"X-Quirk-Request": "1"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["allow_internal_targets"] is True


def test_preview_malformed_yaml_with_admin_rows_is_503(env):
    client, seed, tmp_path, mp = env
    _bypass_auth(client)
    _yaml(mp, tmp_path, raw="security: [unclosed\n")
    _row(seed, "remediation_aliases", {"a": "b"})
    resp = client.get("/api/config/effective", params={"targets": "example.com"})
    assert resp.status_code == 503, resp.text


def test_resolve_effective_config_raises_on_unreadable_yaml_with_admin_rows(env):
    _client, seed, tmp_path, mp = env
    _yaml(mp, tmp_path, raw="security: [unclosed\n")
    _row(seed, "remediation_aliases", {"a": "b"})
    from quirk.dashboard.api.config_preview import resolve_effective_config
    from quirk.util.server_config import ServerConfigError

    with pytest.raises(ServerConfigError):
        resolve_effective_config(targets="example.com", db=seed)


def test_internal_target_check_unreadable_yaml_reports_config_error(env):
    client, seed, tmp_path, mp = env
    _bypass_auth(client)
    _yaml(mp, tmp_path, raw="security: [unclosed\n")
    _row(seed, "security.allow_internal_targets", True)
    resp = client.post(
        "/api/config/internal-target-check",
        json={"connectors": {}},
        headers={"X-Quirk-Request": "1"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["allow_internal_targets"] is False
    assert "DASHBOARD-014" in body["config_error"]
