"""Phase 250-07 (ADMIN-04, D-13..D-16, A-06): /api/settings admin API.

Auth matrix first (no token -> refuse every route incl. GET; wrong token ->
401; CSRF on mutations), then CRUD, audit and history.
"""
from __future__ import annotations

import json

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from quirk.dashboard.api.app import create_app
from quirk.dashboard.api.deps import get_db
from quirk.models import ServerSetting, ServerSettingAudit
from quirk.util.server_settings import ADMIN_KEYS, YAML_ONLY_REASONS, token_fingerprint
from tests.conftest import make_isolated_memory_engine

TOKEN = "tok-250-07-test"
H = {"X-API-Key": TOKEN, "X-Quirk-Request": "1"}
HREAD = {"X-API-Key": TOKEN}


@pytest.fixture
def env(monkeypatch, tmp_path):
    path = tmp_path / "server.yaml"
    path.write_text(yaml.safe_dump({"scan": {"profile": "standard"}}))
    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(path))
    monkeypatch.setenv("QUIRK_API_TOKEN", TOKEN)
    engine = make_isolated_memory_engine()
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override
    client = TestClient(app, raise_server_exceptions=False)
    return client, Session, path


def _put(client, changes, headers=H):
    return client.put("/api/settings", json={"changes": changes}, headers=headers)


# ---------------------------------------------------------------- auth matrix

def test_auth_no_token_refuses_every_route_including_get(env, monkeypatch):
    client, _S, _p = env
    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)
    h = {"X-Quirk-Request": "1"}
    responses = [
        client.get("/api/settings"),
        client.get("/api/settings/history"),
        client.put("/api/settings", json={"changes": {}}, headers=h),
        client.delete("/api/settings/security.allow_internal_targets", headers=h),
    ]
    for r in responses:
        assert r.status_code == 403, r.text
        detail = r.json()["detail"]
        assert detail["code"] == "admin_requires_token"
        assert "QUIRK_API_TOKEN" in detail["message"]


def test_auth_wrong_token_is_401(env):
    client, _S, _p = env
    bad = {"X-API-Key": "nope", "X-Quirk-Request": "1"}
    assert client.get("/api/settings", headers=bad).status_code == 401
    assert client.get("/api/settings/history", headers=bad).status_code == 401
    assert _put(client, {}, bad).status_code == 401
    assert client.delete("/api/settings/x", headers=bad).status_code == 401
    assert client.get("/api/settings").status_code == 401


def test_auth_right_token_get_ok(env):
    client, _S, _p = env
    assert client.get("/api/settings", headers=HREAD).status_code == 200


def test_auth_mutation_without_csrf_refused(env):
    client, _S, _p = env
    r = client.put("/api/settings", json={"changes": {}}, headers=HREAD)
    assert r.status_code == 403
    assert "admin_requires_token" not in r.text
    r = client.delete("/api/settings/security.allow_internal_targets", headers=HREAD)
    assert r.status_code == 403


# ---------------------------------------------------------------- GET

def test_get_lists_every_admin_key_and_yaml_only(env):
    client, _S, _p = env
    body = client.get("/api/settings", headers=HREAD).json()
    assert {s["key"] for s in body["settings"]} == set(ADMIN_KEYS)
    for s in body["settings"]:
        assert {"key", "value", "source"} <= set(s)
    assert {y["key"] for y in body["yaml_only"]} == set(YAML_ONLY_REASONS)
    assert len(body["yaml_only"]) == 7
    by_key = {y["key"]: y["reason"] for y in body["yaml_only"]}
    for ch in ("email", "webhook", "slack"):
        assert by_key[f"notifications.{ch}.allow_internal"].startswith("Server policy: lets this channel")


def test_get_fail_closed_on_malformed_yaml_with_admin_row(env):
    client, Session, path = env
    assert _put(client, {"security.allow_internal_targets": True}).status_code == 200
    path.write_text("security: [unclosed\n  : :")
    r = client.get("/api/settings", headers=HREAD)
    assert r.status_code == 503
    assert "DASHBOARD-014" in json.dumps(r.json())


# ---------------------------------------------------------------- PUT

def test_put_writes_rows_and_audit(env):
    client, Session, _p = env
    r = _put(client, {"security.allow_internal_targets": True,
                      "scan.hardware_history_retention_days": 90})
    assert r.status_code == 200, r.text
    db = Session()
    assert db.query(ServerSetting).count() == 2
    audits = db.query(ServerSettingAudit).all()
    assert len(audits) == 2
    for a in audits:
        assert a.action == "set"
        assert a.changed_by == token_fingerprint(TOKEN)
    by_key = {a.key: a for a in audits}
    assert json.loads(by_key["scan.hardware_history_retention_days"].old_value_json) == 180
    assert json.loads(by_key["security.allow_internal_targets"].new_value_json) is True
    body = client.get("/api/settings", headers=HREAD).json()
    src = {s["key"]: s["source"] for s in body["settings"]}
    assert src["security.allow_internal_targets"] == "admin"
    assert {s["key"]: s["source"] for s in r.json()["settings"]} == src


def test_put_unchanged_writes_no_audit(env):
    client, Session, _p = env
    _put(client, {"security.allow_internal_targets": True})
    _put(client, {"security.allow_internal_targets": True})
    assert Session().query(ServerSettingAudit).count() == 1


@pytest.mark.parametrize("changes,named", [
    ({"security.api_token": "x"}, "security.api_token"),
    ({"security.cors_origins": ["http://a"]}, "security.cors_origins"),
    ({"bogus": 1}, "bogus"),
    ({"scan.hardware_history_retention_days": 0}, "scan.hardware_history_retention_days"),
    ({"scan.hardware_drift_event_retention_days": 3651},
     "scan.hardware_drift_event_retention_days"),
    ({"remediation_aliases": {"a": "a"}}, "remediation_aliases"),
    ({"remediation_aliases": {"a": "b", "b": "c"}}, "remediation_aliases"),
    ({"notifications": {"slack": {"webhook_url": "https://hooks.example/x"}}},
     "notifications"),
    ({"notifications": {"slack": {"slack_webhook_env": "1BAD"}}}, "notifications"),
    ({"notifications": {"slack": {"slack_webhook_env": "AWS_SECRET_ACCESS_KEY"}}},
     "notifications"),
])
def test_put_invalid_is_422_naming_key_and_atomic(env, changes, named):
    client, Session, _p = env
    mixed = dict(changes)
    mixed["security.allow_internal_targets"] = True  # valid sibling must not persist
    r = _put(client, mixed)
    assert r.status_code == 422, r.text
    assert named in json.dumps(r.json())
    db = Session()
    assert db.query(ServerSetting).count() == 0
    assert db.query(ServerSettingAudit).count() == 0


def test_put_notifications_env_names_only(env):
    client, Session, _p = env
    r = _put(client, {"notifications": {"slack": {"slack_webhook_env": "QUIRK_NOTIFY_SLACK"}}})
    assert r.status_code == 200, r.text
    a = Session().query(ServerSettingAudit).one()
    assert "QUIRK_NOTIFY_SLACK" in a.new_value_json


def test_no_secret_value_in_responses_or_audit(env, monkeypatch):
    client, Session, _p = env
    secret = "https://hooks.example/SECRET-PLANTED-9f3a"
    monkeypatch.setenv("QUIRK_NOTIFY_SLACK", secret)
    r = _put(client, {"notifications": {"slack": {"slack_webhook_env": "QUIRK_NOTIFY_SLACK"}}})
    texts = [r.text, client.get("/api/settings", headers=HREAD).text,
             client.get("/api/settings/history", headers=HREAD).text]
    db = Session()
    for a in db.query(ServerSettingAudit).all():
        texts += [a.old_value_json or "", a.new_value_json or "", a.changed_by]
    for row in db.query(ServerSetting).all():
        texts.append(row.value_json)
    assert not any("SECRET-PLANTED" in t for t in texts)
    assert not any(TOKEN in t for t in texts)


# ---------------------------------------------------------------- DELETE

def test_delete_clears_with_audit(env):
    client, Session, _p = env
    _put(client, {"security.allow_internal_targets": True})
    r = client.delete("/api/settings/security.allow_internal_targets", headers=H)
    assert r.status_code == 204
    db = Session()
    assert db.query(ServerSetting).count() == 0
    last = db.query(ServerSettingAudit).order_by(ServerSettingAudit.id.desc()).first()
    assert last.action == "clear"
    assert json.loads(last.old_value_json) is True


def test_delete_missing_or_non_admin_is_404(env):
    client, _S, _p = env
    assert client.delete("/api/settings/security.allow_internal_targets", headers=H).status_code == 404
    assert client.delete("/api/settings/security.api_token", headers=H).status_code == 404


# ---------------------------------------------------------------- history

def test_history_newest_first_and_limit_clamped(env):
    client, _S, _p = env
    _put(client, {"scan.hardware_history_retention_days": 10})
    _put(client, {"scan.hardware_history_retention_days": 20})
    entries = client.get("/api/settings/history", headers=HREAD).json()["entries"]
    assert [json.dumps(e["new_value"]) for e in entries] == ["20", "10"]
    assert {"when", "key", "old_value", "new_value", "changed_by", "action"} <= set(entries[0])
    assert client.get("/api/settings/history?limit=0", headers=HREAD).status_code == 422
    assert client.get("/api/settings/history?limit=51", headers=HREAD).status_code == 422
    one = client.get("/api/settings/history?limit=1", headers=HREAD).json()["entries"]
    assert len(one) == 1
