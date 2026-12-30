"""Phase 250-02 (ADMIN-04): server settings resolver, validators, db overlay."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime

import pytest
import yaml
from sqlalchemy.orm import sessionmaker

from quirk.models import ServerSetting
from quirk.util import server_settings as ss
from quirk.util.server_config import ServerSecurity, load_server_security
from tests.conftest import make_isolated_memory_engine


@pytest.fixture
def db():
    engine = make_isolated_memory_engine()
    session = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _yaml(monkeypatch, tmp_path, doc=None, raw=None):
    path = tmp_path / "server.yaml"
    path.write_text(raw if raw is not None else yaml.safe_dump(doc or {}))
    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(path))
    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)
    return path


def _row(db, key, value):
    db.add(ServerSetting(key=key, value_json=json.dumps(value), updated_at=datetime(2026, 1, 1)))
    db.commit()


def test_default_source_when_nothing_set(db, monkeypatch, tmp_path):
    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(tmp_path / "absent.yaml"))
    r = ss.resolve_server_settings(db)
    assert r.error is None
    assert set(r.values) == set(ss.ADMIN_KEYS)
    assert r.values["security.allow_internal_targets"] is False
    assert r.sources["security.allow_internal_targets"] == "default"
    assert r.values["scan.hardware_history_retention_days"] == 180
    assert r.values["scan.hardware_drift_event_retention_days"] == 365


def test_yaml_source(db, monkeypatch, tmp_path):
    _yaml(monkeypatch, tmp_path, {"security": {"allow_internal_targets": True}})
    r = ss.resolve_server_settings(db)
    assert r.values["security.allow_internal_targets"] is True
    assert r.sources["security.allow_internal_targets"] == "config.yaml"


def test_admin_row_beats_yaml(db, monkeypatch, tmp_path):
    _yaml(monkeypatch, tmp_path, {"security": {"allow_internal_targets": True}})
    _row(db, "security.allow_internal_targets", False)
    r = ss.resolve_server_settings(db)
    assert r.values["security.allow_internal_targets"] is False
    assert r.sources["security.allow_internal_targets"] == "admin"


def test_environment_layer_beats_admin(db, monkeypatch, tmp_path):
    _yaml(monkeypatch, tmp_path, {})
    _row(db, "security.allow_insecure_jwks", False)
    assert ss.ENV_VARS == {}  # A-04: shipped registry has no env var
    monkeypatch.setitem(ss.ENV_VARS, "security.allow_insecure_jwks", "QUIRK_TEST_ENV_X")
    monkeypatch.setenv("QUIRK_TEST_ENV_X", "true")
    r = ss.resolve_server_settings(db)
    assert r.values["security.allow_insecure_jwks"] is True
    assert r.sources["security.allow_insecure_jwks"] == "environment"


def test_yaml_error_fails_closed_with_admin_rows(db, monkeypatch, tmp_path):
    _yaml(monkeypatch, tmp_path, raw="security: [unclosed\n")
    _row(db, "security.allow_internal_targets", True)
    r = ss.resolve_server_settings(db)
    assert r.error
    sec = load_server_security(db=db)
    assert sec == ServerSecurity(False, [], sec.error)
    assert sec.error and sec.error == r.error


def test_load_server_security_without_db_ignores_rows(db, monkeypatch, tmp_path):
    _yaml(monkeypatch, tmp_path, {})
    _row(db, "security.allow_internal_targets", True)
    assert load_server_security().allow_internal_targets is False


def test_load_server_security_db_overlay(db, monkeypatch, tmp_path):
    _yaml(monkeypatch, tmp_path, {"security": {"trusted_targets": ["a.example.com"]}})
    _row(db, "security.allow_cleartext_broker_probe", True)
    _row(db, "security.allow_insecure_jwks", True)
    _row(db, "security.trusted_targets", ["10.0.0.0/8"])
    sec = load_server_security(db=db)
    assert sec.error is None
    assert sec.allow_cleartext_broker_probe is True
    assert sec.allow_insecure_jwks is True
    assert sec.trusted_targets == ["10.0.0.0/8"]
    assert sec.sources["security.trusted_targets"] == "admin"


def test_yaml_flags_read_without_db(monkeypatch, tmp_path):
    _yaml(monkeypatch, tmp_path, {"security": {"allow_cleartext_broker_probe": True}})
    sec = load_server_security()
    assert sec.allow_cleartext_broker_probe is True
    assert sec.allow_insecure_jwks is False


def test_stale_admin_row_is_ignored(db, monkeypatch, tmp_path):
    _yaml(monkeypatch, tmp_path, {})
    _row(db, "scan.hardware_history_retention_days", 0)
    r = ss.resolve_server_settings(db)
    assert r.values["scan.hardware_history_retention_days"] == 180
    assert r.sources["scan.hardware_history_retention_days"] == "default"


@pytest.mark.parametrize(
    "key,value",
    [
        ("scan.hardware_history_retention_days", 0),
        ("scan.hardware_history_retention_days", 3651),
        ("scan.hardware_drift_event_retention_days", True),
        ("security.allow_internal_targets", "yes"),
        ("security.trusted_targets", [1]),
        ("security.trusted_targets", ["10.0.0.0/99"]),
        ("security.trusted_targets", ""),
        ("remediation_aliases", {"a": "a"}),
        ("remediation_aliases", {"a": "b", "b": "c"}),
        ("remediation_aliases", {"a": "b", "b": "a"}),
        ("notifications", {"smtp_password": "hunter2"}),
        ("notifications", {"slack": {"slack_webhook_env": "not a name!"}}),
        ("notifications", {"slack": {"slack_webhook": "https://hooks"}}),
        ("notifications", {"email": {"smtp_host": "h", "smtp_password": "x"}}),
        ("notifications", {"webhook": {"url_env": "1BAD"}}),
        # Security review 2026-12-05: an admin must not name an arbitrary
        # process env var (e.g. a cloud secret) as a credential source and
        # point smtp_host/webhook at a host they control. Admin-layer env
        # names must carry the QUIRK_NOTIFY_ prefix.
        ("notifications", {"email": {"smtp_host": "evil.example", "smtp_password_env": "AWS_SECRET_ACCESS_KEY"}}),
        ("notifications", {"slack": {"slack_webhook_env": "QUIRK_API_TOKEN"}}),
        ("notifications", {"webhook": {"url_env": "QUIRK_NOTIFY_URL", "hmac_key_env": "DATABASE_PASSWORD"}}),
        ("notifications", {"slack": {"slack_webhook_env": "quirk_notify_lower"}}),
        ("no.such.key", 1),
    ],
)
def test_validate_rejects(key, value):
    with pytest.raises(ValueError) as exc:
        ss.validate_admin_value(key, value)
    assert "hunter2" not in str(exc.value)


@pytest.mark.parametrize(
    "key,value",
    [
        ("scan.hardware_history_retention_days", 1),
        ("scan.hardware_drift_event_retention_days", 3650),
        ("security.allow_internal_targets", True),
        ("security.trusted_targets", ["a.example.com", "10.0.0.0/8"]),
        ("remediation_aliases", {"a": "b"}),
        ("notifications", {"slack": {"slack_webhook_env": "QUIRK_NOTIFY_SLACK_URL"}, "trigger_score_floor": -5}),
    ],
)
def test_validate_accepts(key, value):
    assert ss.validate_admin_value(key, value) == value


def _resolved(db):
    return ss.resolve_server_settings(db)


def test_server_job_block_default_is_empty(db, monkeypatch, tmp_path):
    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(tmp_path / "absent.yaml"))
    assert ss.server_job_block(_resolved(db)) == {}


def test_server_job_block_values(db, monkeypatch, tmp_path):
    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(tmp_path / "absent.yaml"))
    _row(db, "scan.hardware_history_retention_days", 90)
    assert ss.server_job_block(_resolved(db)) == {"scan": {"hardware_history_retention_days": 90}}
    _row(db, "remediation_aliases", {"a": "b"})
    _row(db, "security.allow_insecure_jwks", True)
    block = ss.server_job_block(_resolved(db))
    assert block["remediation_aliases"] == {"a": "b"}
    assert block["security"] == {"allow_insecure_jwks": True}
    _row(db, "notifications", {"slack": {"slack_webhook_env": "QUIRK_NOTIFY_SLACK_URL"}})
    assert ss.server_job_block(_resolved(db))["notifications"] == {
        "slack": {"slack_webhook_env": "QUIRK_NOTIFY_SLACK_URL"}
    }


def test_server_job_block_skips_yaml_notifications(db, monkeypatch, tmp_path):
    _yaml(monkeypatch, tmp_path, {"notifications": {"slack": {"slack_webhook_env": "X"}}})
    r = _resolved(db)
    assert r.sources["notifications"] == "config.yaml"
    assert "notifications" not in ss.server_job_block(r)


def test_token_fingerprint():
    assert ss.token_fingerprint("abc") == "sha256:" + hashlib.sha256(b"abc").hexdigest()[:12]


def test_yaml_only_reasons_and_keys():
    assert set(ss.YAML_ONLY_REASONS) == {
        "security.api_token",
        "security.cors_origins",
        "scan.openapi_spec_path",
        "assessment.logo_path",
        "notifications.email.allow_internal",
        "notifications.webhook.allow_internal",
        "notifications.slack.allow_internal",
    }
    assert len(ss.YAML_ONLY_REASONS) == 7
    assert set(ss.ADMIN_KEYS) == {
        "security.allow_internal_targets",
        "security.trusted_targets",
        "security.allow_cleartext_broker_probe",
        "security.allow_insecure_jwks",
        "security.allow_insecure_adcs_password",
        "security.require_current_sensor_push",
        "notifications",
        "scan.hardware_history_retention_days",
        "scan.hardware_drift_event_retention_days",
        "remediation_aliases",
    }
