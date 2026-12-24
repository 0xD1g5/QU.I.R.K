"""Phase 250 review fixes for the admin ``notifications`` setting.

WR-06: the admin schema is derived from ``NotifyCfg`` at import time, and a
run-time gate dispositions every live field, so a new ``*_env`` field always
gets the A-08 ``QUIRK_NOTIFY_`` prefix check and a new plain field cannot
slip in unreviewed.
"""
from __future__ import annotations

import dataclasses
import typing
from dataclasses import dataclass
from typing import List, Optional

import pytest

from quirk.notify import config as notify_config
from quirk.util import server_settings as ss
from tests.test_server_settings_api import H, env  # noqa: F401 - fixture

# Every channel field that is NOT an env-var name, reviewed as never holding a
# secret value. A new field must be added here deliberately (or be *_env).
PLAIN_NOTIFY_FIELDS = {
    "slack": {"dashboard_base_url"},
    "email": {
        "smtp_host", "smtp_port", "smtp_from", "recipients", "smtp_user",
        "use_ssl", "timeout_seconds",
    },
    "webhook": {"timeout_seconds"},
}
# Phase 270 D-02: reviewed fields that exist but are NEVER admin-settable
# (YAML / server policy only). Deliberately not part of PLAIN_NOTIFY_FIELDS.
SERVER_POLICY_NOTIFY_FIELDS = {
    "slack": {"allow_internal"},
    "email": {"allow_internal"},
    "webhook": {"allow_internal"},
}
PLAIN_NOTIFY_TOP = {"trigger_score_floor", "notify_on_hardware_lifecycle"}


def _live_channels(root=notify_config.NotifyCfg) -> dict:
    out = {}
    for name, hint in typing.get_type_hints(root).items():
        inner = [a for a in typing.get_args(hint) if dataclasses.is_dataclass(a)]
        if inner:
            out[name] = inner[0]
    return out


def test_notify_schema_equals_live_notifycfg_fields():
    channels = _live_channels()
    assert set(ss._NOTIFY_SCHEMA) == set(channels)
    for ch, cls in channels.items():
        names = {f.name for f in dataclasses.fields(cls)}
        assert ss._NOTIFY_SCHEMA[ch] == names, ch
        assert ss._NOTIFY_ENV_NAME_FIELDS[ch] == {n for n in names if n.endswith("_env")}
    top = {f.name for f in dataclasses.fields(notify_config.NotifyCfg)} - set(channels)
    assert ss._NOTIFY_TOP == top


def test_every_live_notify_field_is_dispositioned():
    channels = _live_channels()
    for ch, cls in channels.items():
        for f in dataclasses.fields(cls):
            if f.name.endswith("_env"):
                continue
            assert f.name in (
                PLAIN_NOTIFY_FIELDS.get(ch, set())
                | SERVER_POLICY_NOTIFY_FIELDS.get(ch, set())
            ), (
                f"notifications.{ch}.{f.name} is new: name it *_env if it holds a "
                "secret's env-var name, or review it and add it to PLAIN_NOTIFY_FIELDS"
            )
    top = {f.name for f in dataclasses.fields(notify_config.NotifyCfg)} - set(channels)
    assert top <= PLAIN_NOTIFY_TOP


@dataclass
class _Email:
    smtp_host: str
    starttls_key_env: Optional[str] = None
    recipients: List[str] = dataclasses.field(default_factory=list)


@dataclass
class _Root:
    trigger_score_floor: int = -5
    email: Optional[_Email] = None


def test_a_new_env_field_gets_the_prefix_check():
    """Derivation, not a hand list: a hypothetical ``email.starttls_key_env``
    lands in the env-name set without anyone editing server_settings."""
    schema, env_fields, top, _types = ss._derive_notify_schema(_Root)
    assert schema == {"email": {"smtp_host", "starttls_key_env", "recipients"}}
    assert env_fields == {"email": {"starttls_key_env"}}
    assert top == {"trigger_score_floor"}


# ---------------------------------------------------------------- WR-02

_GOOD_EMAIL = {
    "smtp_host": "smtp.example.com", "smtp_port": 587, "smtp_from": "q@example.com",
    "recipients": ["a@example.com"], "smtp_user": "q", "use_ssl": False,
    "smtp_password_env": "QUIRK_NOTIFY_SMTP_PASSWORD", "timeout_seconds": 10,
}


@pytest.mark.parametrize("value", [
    {"email": {**_GOOD_EMAIL, "smtp_port": None}},     # NaN from the page -> null
    {"email": {**_GOOD_EMAIL, "smtp_port": "587"}},
    {"email": {**_GOOD_EMAIL, "smtp_port": 0}},
    {"email": {**_GOOD_EMAIL, "smtp_port": 65536}},
    {"email": {**_GOOD_EMAIL, "smtp_port": True}},
    {"email": {**_GOOD_EMAIL, "timeout_seconds": 0}},
    {"email": {**_GOOD_EMAIL, "timeout_seconds": 601}},
    {"email": {**_GOOD_EMAIL, "recipients": "a@example.com"}},
    {"email": {**_GOOD_EMAIL, "recipients": [1]}},
    {"email": {**_GOOD_EMAIL, "use_ssl": "yes"}},
    {"email": {k: v for k, v in _GOOD_EMAIL.items() if k != "smtp_host"}},
    {"email": {**_GOOD_EMAIL, "smtp_host": ""}},
    {"email": {**_GOOD_EMAIL, "smtp_host": 5}},
    {"slack": {}},
    {"slack": {"dashboard_base_url": "https://dash.example.com"}},
    {"webhook": {"hmac_key_env": "QUIRK_NOTIFY_HMAC"}},
    {"webhook": {"url_env": "QUIRK_NOTIFY_URL", "timeout_seconds": None}},
    {"email": {**_GOOD_EMAIL, "allow_internal": True}},
    {"trigger_score_floor": None},
    {"trigger_score_floor": "-5"},
    {"notify_on_hardware_lifecycle": "yes"},
])
def test_notifications_structure_is_validated_at_put(value):
    with pytest.raises(ValueError) as exc:
        ss.validate_admin_value("notifications", value)
    assert str(exc.value).startswith("notifications")
    assert "smtp.example.com" not in str(exc.value)


def test_valid_full_notifications_block_is_accepted():
    value = {
        "trigger_score_floor": -3,
        "notify_on_hardware_lifecycle": True,
        "slack": {"slack_webhook_env": "QUIRK_NOTIFY_SLACK", "dashboard_base_url": None},
        "email": _GOOD_EMAIL,
        "webhook": {"url_env": "QUIRK_NOTIFY_URL", "hmac_key_env": None, "timeout_seconds": 5},
    }
    assert ss.validate_admin_value("notifications", value) == value


def test_put_null_smtp_port_is_422_not_saved(env):
    client, Session, _p = env
    r = client.put(
        "/api/settings",
        json={"changes": {"notifications": {"email": {**_GOOD_EMAIL, "smtp_port": None}}}},
        headers=H,
    )
    assert r.status_code == 422, r.text
    assert "notifications.email.smtp_port" in r.text
    from quirk.models import ServerSetting

    assert Session().query(ServerSetting).count() == 0


_CHANNEL_BLOCKS = {
    "email": _GOOD_EMAIL,
    "webhook": {"url_env": "QUIRK_NOTIFY_URL"},
    "slack": {"slack_webhook_env": "QUIRK_NOTIFY_SLACK"},
}


@pytest.mark.parametrize("flag", [True, False])
@pytest.mark.parametrize("ch", ["email", "webhook", "slack"])
def test_put_allow_internal_is_422_server_policy(env, ch, flag):
    client, Session, _p = env
    r = client.put(
        "/api/settings",
        json={"changes": {"notifications": {ch: {**_CHANNEL_BLOCKS[ch], "allow_internal": flag}}}},
        headers=H,
    )
    assert r.status_code == 422, r.text
    expected = f"notifications.{ch}.allow_internal: is server policy; set it in config.yaml"
    assert expected in r.text
    # names the key only: the submitted value never follows it
    assert expected + "true" not in r.text.lower()
    assert "true" not in r.text.lower().replace(expected, "")
    from quirk.models import ServerSetting

    assert Session().query(ServerSetting).count() == 0


# ---------------------------------------------------------------- WR-01

_YAML_NOTIFY_WITH_LITERALS = {
    "trigger_score_floor": -5,
    "smtp_password": "LEAK-TOP-1",
    "email": {
        "smtp_host": "smtp.example.com",
        "smtp_password": "LEAK-EMAIL-2",
        "smtp_password_env": "SMTP_PASS",
        "recipients": ["a@example.com"],
    },
    "webhook": {"url_env": "https://hook.example/LEAK-URL-3", "timeout_seconds": 5},
    "slack": {
        "slack_webhook_env": "SLACK_URL",
        "dashboard_base_url": "https://admin:LEAK-USERINFO-4@dash.example.com",
        "extra": {"token": "LEAK-NESTED-5"},
    },
}


def test_yaml_notifications_are_filtered_before_leaving_the_server(env):
    import json as _json
    import yaml as _yaml

    from quirk.models import ServerSettingAudit

    client, Session, path = env
    path.write_text(_yaml.safe_dump({"notifications": _YAML_NOTIFY_WITH_LITERALS}))
    got = client.get("/api/settings", headers={"X-API-Key": H["X-API-Key"]})
    assert got.status_code == 200, got.text
    entry = next(s for s in got.json()["settings"] if s["key"] == "notifications")
    assert entry["source"] == "config.yaml"
    # Env NAMES the operator wrote stay visible; literal values never do.
    assert entry["value"]["email"]["smtp_password_env"] == "SMTP_PASS"
    assert entry["value"]["slack"]["slack_webhook_env"] == "SLACK_URL"
    put = client.put(
        "/api/settings",
        json={"changes": {"notifications": {"slack": {"slack_webhook_env": "QUIRK_NOTIFY_S"}}}},
        headers=H,
    )
    assert put.status_code == 200, put.text
    texts = [got.text, put.text,
             client.get("/api/settings/history", headers={"X-API-Key": H["X-API-Key"]}).text]
    for a in Session().query(ServerSettingAudit).all():
        texts += [a.old_value_json or "", a.new_value_json or ""]
    blob = _json.dumps(texts)
    assert "LEAK" not in blob


def test_yaml_allow_internal_is_projected_read_only():
    out = ss._project_yaml_notifications(
        {"email": {"smtp_host": "smtp.corp.example", "allow_internal": True}}
    )
    assert out["email"]["allow_internal"] is True


# ---------------------------------------------------------------- WR-03

_SLACK_YAML = {"notifications": {"slack": {"slack_webhook_env": "SLACK_URL"}}}


def _db():
    from sqlalchemy.orm import sessionmaker

    from tests.conftest import make_isolated_memory_engine

    return sessionmaker(bind=make_isolated_memory_engine())()


def test_page_source_matches_dispatcher_when_config_path_unset(monkeypatch, tmp_path):
    """No QUIRK_CONFIG_PATH but a ./config.yaml with notifications: the
    scheduler's loader never reads it, so the page must not claim it."""
    import yaml as _yaml

    monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "config.yaml").write_text(_yaml.safe_dump(_SLACK_YAML))
    resolved = ss.resolve_server_settings(_db())
    assert resolved.error is None
    assert notify_config.load_notifications_config() is None
    assert resolved.sources["notifications"] == "default"
    assert resolved.values["notifications"] is None


def test_page_source_matches_dispatcher_when_config_path_set(monkeypatch, tmp_path):
    import yaml as _yaml

    path = tmp_path / "server.yaml"
    path.write_text(_yaml.safe_dump(_SLACK_YAML))
    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(path))
    resolved = ss.resolve_server_settings(_db())
    cfg = notify_config.load_notifications_config()
    assert cfg is not None and cfg.slack.slack_webhook_env == "SLACK_URL"
    assert resolved.sources["notifications"] == "config.yaml"


def test_both_readers_share_one_notifications_path_resolver(monkeypatch, tmp_path):
    """Both readers ask server_config.notifications_config_path(); turning it
    off turns off the config.yaml layer in both."""
    import yaml as _yaml

    from quirk.util import server_config

    path = tmp_path / "server.yaml"
    path.write_text(_yaml.safe_dump(_SLACK_YAML))
    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(path))
    monkeypatch.setattr(server_config, "notifications_config_path", lambda: None)
    assert notify_config.load_notifications_config() is None
    assert ss.resolve_server_settings(_db()).sources["notifications"] == "default"


# ---------------------------------------------------------------- IN-03

@pytest.mark.parametrize("raw", [0, -1, 1000000, 3651])
def test_yaml_retention_out_of_bounds_falls_back_to_default(monkeypatch, tmp_path, caplog, raw):
    import yaml as _yaml

    path = tmp_path / "server.yaml"
    path.write_text(_yaml.safe_dump({"scan": {"hardware_history_retention_days": raw}}))
    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(path))
    key = "scan.hardware_history_retention_days"
    with caplog.at_level("WARNING"):
        r = ss.resolve_server_settings(_db())
    assert r.values[key] == ss.ADMIN_KEYS[key].default
    assert any(key in rec.getMessage() for rec in caplog.records)
    assert "scan" not in ss.server_job_block(r)


def test_yaml_retention_in_bounds_is_kept(monkeypatch, tmp_path):
    import yaml as _yaml

    path = tmp_path / "server.yaml"
    path.write_text(_yaml.safe_dump({"scan": {"hardware_drift_event_retention_days": 3650}}))
    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(path))
    r = ss.resolve_server_settings(_db())
    assert r.values["scan.hardware_drift_event_retention_days"] == 3650


def test_allow_internal_reason_does_not_overstate_the_metadata_guard():
    """270 review WR-05: the guard checks the destination once before sending and
    the channel then reconnects by name (accepted DNS-rebind window, T-120-04),
    so the user-facing reason must not promise an unconditional refusal."""
    from quirk.util.server_settings import YAML_ONLY_REASONS

    for ch in ("email", "slack", "webhook"):
        reason = YAML_ONLY_REASONS[f"notifications.{ch}.allow_internal"]
        assert "always" not in reason.lower()
        assert "checked before sending" in reason
        assert "link-local" in reason


# ---------------------------------------------------------------------------
# 270 review IN-04: allow_internal never leaves the server through a
# non-config.yaml source. Today the admin validator refuses the key, so these
# tests simulate a stored value that got past it (a future relaxation, or a
# row written by hand) and prove each defensive strip fires.
# ---------------------------------------------------------------------------

_ADMIN_NOTIFY_WITH_INTERNAL = {
    "trigger_score_floor": -5,
    "slack": {"slack_webhook_env": "QUIRK_NOTIFY_SLACK", "allow_internal": True},
    "email": {
        "smtp_host": "relay.internal", "smtp_port": 587, "from_addr": "a@b.c",
        "to_addrs": ["x@y.z"], "allow_internal": True,
    },
    "webhook": {"url_env": "QUIRK_NOTIFY_HOOK", "allow_internal": True},
}


def test_server_job_block_strips_allow_internal_from_admin_notifications():
    from quirk.util import server_settings as ss

    resolved = ss.ResolvedServerSettings(
        values={"notifications": _ADMIN_NOTIFY_WITH_INTERNAL},
        sources={"notifications": "admin"},
    )
    block = ss.server_job_block(resolved)
    notif = block["notifications"]
    for ch in ("slack", "email", "webhook"):
        assert "allow_internal" not in notif[ch], ch
    # The resolved value itself is not mutated.
    assert _ADMIN_NOTIFY_WITH_INTERNAL["slack"]["allow_internal"] is True
    # The job YAML the lifecycle notifier reads therefore cannot opt in.
    cfg = ss.apply_server_block({}, block)
    assert all("allow_internal" not in cfg["notifications"][c] for c in ("slack", "email", "webhook"))


def test_load_admin_notifications_force_clear_fires(monkeypatch):
    import quirk.util.server_settings as ss
    from quirk.notify.config import load_admin_notifications_config

    resolved = ss.ResolvedServerSettings(
        values={"notifications": _ADMIN_NOTIFY_WITH_INTERNAL},
        sources={"notifications": "admin"},
    )
    monkeypatch.setattr(ss, "resolve_server_settings", lambda db: resolved)
    cfg = load_admin_notifications_config(object())
    assert cfg is not None
    assert cfg.slack.allow_internal is False
    assert cfg.email.allow_internal is False
    assert cfg.webhook.allow_internal is False
