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


# --------------------------------------------------------------------------
# Phase 250-09: scheduler paths (D-13, D-15, ADMIN-04)
# --------------------------------------------------------------------------

def _sched_db(tmp_path):
    from quirk.db import init_db

    p = str(tmp_path / "sched.db")
    init_db(p)
    return p


def _sched(target="example.com"):
    from quirk.models import ScheduledScan

    return ScheduledScan(
        name="s1", cron_expr="0 2 * * *", target=target, enabled=True,
        created_at=datetime(2026, 1, 1),
    )


def _materialize(tmp_path, db, scan_config_path=None):
    from quirk.cli.scheduler_cmd import _materialize_scan_config

    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    path = _materialize_scan_config(
        _sched(), scan_config_path, out, db_path="x.db", db=db
    )
    return Path(path).read_text(encoding="utf-8")


def _admin_session(tmp_path, rows):
    from quirk.db import get_session

    p = _sched_db(tmp_path)
    cm = get_session(p)
    db = cm.__enter__()
    for k, v in rows.items():
        db.add(ServerSetting(key=k, value_json=json.dumps(v), updated_at=datetime(2026, 1, 1)))
    db.commit()
    return cm, db


def test_scheduler_materialize_carries_admin_server_block(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _yaml(monkeypatch, tmp_path, {})
    cm, db = _admin_session(tmp_path, {
        "remediation_aliases": {"old.corp": "new.corp"},
        "scan.hardware_history_retention_days": 7,
        "security.allow_insecure_jwks": True,
    })
    try:
        doc = yaml.safe_load(_materialize(tmp_path, db))
    finally:
        cm.__exit__(None, None, None)
    assert doc["remediation_aliases"] == {"old.corp": "new.corp"}
    assert doc["scan"]["hardware_history_retention_days"] == 7
    assert doc["security"]["allow_insecure_jwks"] is True


def test_scheduler_materialize_without_admin_rows_matches_no_db(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _yaml(monkeypatch, tmp_path, {})
    cm, db = _admin_session(tmp_path, {})
    try:
        with_db = _materialize(tmp_path, db)
    finally:
        cm.__exit__(None, None, None)
    assert with_db == _materialize(tmp_path, None)


def test_scheduler_materialize_explicit_scan_config_gets_no_server_block(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _yaml(monkeypatch, tmp_path, {})
    own = tmp_path / "own.yaml"
    own.write_text(yaml.safe_dump({"output": {"directory": str(tmp_path / "o")}}))
    cm, db = _admin_session(tmp_path, {
        "remediation_aliases": {"old.corp": "new.corp"},
        "security.allow_insecure_jwks": True,
    })
    try:
        doc = yaml.safe_load(_materialize(tmp_path, db, scan_config_path=str(own)))
    finally:
        cm.__exit__(None, None, None)
    assert "remediation_aliases" not in doc
    assert "allow_insecure_jwks" not in (doc.get("security") or {})


def test_scheduler_materialize_unreadable_yaml_with_admin_rows_raises(tmp_path, monkeypatch):
    from quirk.cli.scheduler_cmd import ServerConfigUnreadable

    monkeypatch.chdir(tmp_path)
    _yaml(monkeypatch, tmp_path, raw="security: [unclosed\n")
    cm, db = _admin_session(tmp_path, {"remediation_aliases": {"a": "b"}})
    try:
        with pytest.raises(ServerConfigUnreadable):
            _materialize(tmp_path, db)
    finally:
        cm.__exit__(None, None, None)


def test_scheduler_materialize_admin_trusted_targets_reach_config(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _yaml(monkeypatch, tmp_path, {})
    cm, db = _admin_session(tmp_path, {"security.trusted_targets": ["example.com"]})
    try:
        doc = yaml.safe_load(_materialize(tmp_path, db))
    finally:
        cm.__exit__(None, None, None)
    assert doc["security"]["trusted_targets"] == ["example.com"]


def test_schedule_create_refuses_target_outside_admin_trusted_targets(env):
    client, seed, tmp_path, mp = env
    _bypass_auth(client)
    _yaml(mp, tmp_path, {})
    _row(seed, "security.trusted_targets", ["example.com"])
    payload = {"name": "s1", "cron_expr": "0 2 * * *", "target": "evil.example.net"}
    resp = client.post("/api/schedules", json=payload, headers={"X-Quirk-Request": "1"})
    assert resp.status_code == 422, resp.text
    ok = client.post(
        "/api/schedules", json={**payload, "target": "example.com"},
        headers={"X-Quirk-Request": "1"},
    )
    assert ok.status_code == 201, ok.text


def test_schedule_create_malformed_yaml_with_admin_rows_is_503(env):
    client, seed, tmp_path, mp = env
    _bypass_auth(client)
    _yaml(mp, tmp_path, raw="security: [unclosed\n")
    _row(seed, "security.trusted_targets", ["example.com"])
    resp = client.post(
        "/api/schedules",
        json={"name": "s1", "cron_expr": "0 2 * * *", "target": "example.com"},
        headers={"X-Quirk-Request": "1"},
    )
    assert resp.status_code == 503, resp.text


# ---- dispatcher admin layer ------------------------------------------------

def _dispatch_with(monkeypatch, tmp_path, rows, yaml_cfg):
    """Run dispatch_notifications with only the channel senders mocked.

    The YAML loader returns ``yaml_cfg`` (a webhook-less slack cfg) so a result
    that used the webhook channel can only have come from the admin layer.
    """
    from unittest.mock import MagicMock, patch

    from quirk.notify import dispatcher

    cm, db = _admin_session(tmp_path, rows)
    run = MagicMock(status="completed", scan_id="x")
    dt = datetime(2026, 6, 13, 12, 0, 0)
    try:
        with patch.object(dispatcher, "load_notifications_config", return_value=yaml_cfg), \
             patch.object(dispatcher, "_find_two_sessions", return_value=(dt, None)), \
             patch.object(dispatcher, "_newest_session_is_incomplete", return_value=False), \
             patch.object(dispatcher, "compute_trend_report", return_value=MagicMock()), \
             patch.object(dispatcher, "should_notify", return_value=True), \
             patch.object(dispatcher, "build_drift_summary", return_value=MagicMock()), \
             patch.object(dispatcher, "to_integration_payload", return_value=MagicMock()), \
             patch.object(dispatcher, "_channel_send_slack") as slack, \
             patch.object(dispatcher, "_channel_send_webhook") as webhook:
            dispatcher.dispatch_notifications(run, MagicMock(), db)
        return slack, webhook
    finally:
        cm.__exit__(None, None, None)


def _slack_cfg():
    from quirk.notify.config import NotifyCfg, SlackNotifyCfg

    return NotifyCfg(
        trigger_score_floor=5, slack=SlackNotifyCfg(slack_webhook_env="QUIRK_SLACK_X")
    )


def test_dispatch_uses_admin_notifications_when_row_exists(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _yaml(monkeypatch, tmp_path, {})
    slack, webhook = _dispatch_with(
        monkeypatch, tmp_path,
        {"notifications": {"webhook": {"url_env": "QUIRK_NOTIFY_TEST_WEBHOOK"}}},
        _slack_cfg(),
    )
    assert webhook.called
    assert not slack.called


def test_dispatch_without_admin_row_uses_yaml_loader(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _yaml(monkeypatch, tmp_path, {})
    slack, webhook = _dispatch_with(monkeypatch, tmp_path, {}, _slack_cfg())
    assert slack.called
    assert not webhook.called


def test_dispatch_bad_admin_block_falls_back_never_raises(tmp_path, monkeypatch):
    from quirk.notify import config as ncfg

    monkeypatch.chdir(tmp_path)
    _yaml(monkeypatch, tmp_path, {})

    def boom(_raw):
        raise ValueError("bad block")

    monkeypatch.setattr(ncfg, "_parse_notify_cfg", boom)
    slack, webhook = _dispatch_with(
        monkeypatch, tmp_path,
        {"notifications": {"webhook": {"url_env": "QUIRK_NOTIFY_TEST_WEBHOOK"}}},
        _slack_cfg(),
    )
    assert slack.called
    assert not webhook.called


def test_dispatch_schedule_threads_session_into_generated_config(tmp_path, monkeypatch):
    """End to end: the config a recurring run is launched with carries the admin block."""
    from quirk.cli.scheduler_cmd import _dispatch_schedule
    from quirk.db import get_session

    monkeypatch.chdir(tmp_path)
    _yaml(monkeypatch, tmp_path, {})
    monkeypatch.setenv("QUIRK_OUTPUT_DIR", str(tmp_path / "output"))
    captured = []

    class _P:
        returncode = 0

        def __init__(self, cmd, **kw):
            captured.append(cmd)

        def communicate(self, *a, **k):
            return ("", "")

        def wait(self, *a, **k):
            return 0

        def poll(self):
            return 0

    monkeypatch.setattr("quirk.cli.scheduler_cmd.subprocess.Popen", _P)
    p = _sched_db(tmp_path)
    with get_session(p) as db:
        db.add(ServerSetting(
            key="remediation_aliases", value_json=json.dumps({"o": "n"}),
            updated_at=datetime(2026, 1, 1),
        ))
        sched = _sched()
        db.add(sched)
        db.flush()
        _dispatch_schedule(sched, db, p)
    cfg = Path(captured[0][captured[0].index("--config") + 1])
    assert yaml.safe_load(cfg.read_text())["remediation_aliases"] == {"o": "n"}


def test_admin_loader_ignores_yaml_sourced_notifications(tmp_path, monkeypatch):
    """A config.yaml notifications block is not the admin layer: the loader
    returns None so the dispatcher's own YAML path handles it as today."""
    from quirk.notify.config import load_admin_notifications_config

    monkeypatch.chdir(tmp_path)
    _yaml(monkeypatch, tmp_path, {"notifications": {"webhook": {"url_env": "X_URL"}}})
    cm, db = _admin_session(tmp_path, {})
    try:
        assert load_admin_notifications_config(db) is None
        assert load_admin_notifications_config(None) is None
    finally:
        cm.__exit__(None, None, None)


# --------------------------------------------------------------------------
# WR-04: the job-block resolve fails closed on its own error
# --------------------------------------------------------------------------

def _split_reads(mp):
    """Security read succeeds, the later server-settings resolve fails: the
    'populated then missing' race isolated to the resolve_server_settings layer."""
    from quirk.util.server_config import ServerSecurity

    ok = ServerSecurity(False, [], None)
    mp.setattr("quirk.util.server_config.load_server_security", lambda db=None: ok)
    mp.setattr("quirk.dashboard.api.config_preview.load_server_security", lambda db=None: ok)
    mp.setattr(
        ss, "resolve_server_settings",
        lambda db, path=None: ss.ResolvedServerSettings(error="config vanished"),
    )


def test_post_jobs_resolve_error_is_503_not_silent_drop(env):
    client, seed, tmp_path, mp = env
    _patch_probe_all_available(mp)
    mp.setattr("quirk.dashboard.api.routes.jobs.subprocess.Popen", _fake_popen)
    _bypass_auth(client)
    _yaml(mp, tmp_path, {})
    _row(seed, "remediation_aliases", {"a": "b"})
    _split_reads(mp)
    resp = _post(client)
    assert resp.status_code == 503, resp.text
    assert "DASHBOARD-014" in resp.text
    assert not list(Path(".").glob("output/jobs/*/config.yaml"))


def test_preview_resolve_error_is_503(env):
    client, seed, tmp_path, mp = env
    _bypass_auth(client)
    _yaml(mp, tmp_path, {})
    _row(seed, "remediation_aliases", {"a": "b"})
    _split_reads(mp)
    resp = client.get("/api/config/effective", params={"targets": "example.com"})
    assert resp.status_code == 503, resp.text
    assert "DASHBOARD-014" in resp.text
    from quirk.dashboard.api.config_preview import resolve_effective_config
    from quirk.util.server_config import ServerConfigError

    with pytest.raises(ServerConfigError):
        resolve_effective_config(targets="example.com", db=seed)


def test_post_jobs_job_block_resolve_error_alone_is_503(env):
    """Only create_job's own job-block read fails (the later preview-path read
    succeeds), so this pins the check in create_job itself."""
    client, seed, tmp_path, mp = env
    _patch_probe_all_available(mp)
    mp.setattr("quirk.dashboard.api.routes.jobs.subprocess.Popen", _fake_popen)
    _bypass_auth(client)
    _yaml(mp, tmp_path, {})
    _row(seed, "remediation_aliases", {"a": "b"})
    _split_reads(mp)
    calls = []

    def first_call_fails(db, path=None):
        calls.append(1)
        if len(calls) == 1:
            return ss.ResolvedServerSettings(error="config vanished")
        return _REAL_RESOLVE(db, path)

    mp.setattr(ss, "resolve_server_settings", first_call_fails)
    resp = _post(client)
    assert resp.status_code == 503, resp.text
    assert "DASHBOARD-014" in resp.text


_REAL_RESOLVE = ss.resolve_server_settings
