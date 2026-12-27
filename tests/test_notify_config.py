"""Tests for quirk/notify/config.py — NOTIFY-06.

Covers:
- Unset QUIRK_CONFIG_PATH + no path → None (disabled)
- Valid YAML with [notifications] block → populated NotifyCfg
- Binary / SQLite file path → None (Pitfall 1 guard)
- Default trigger_score_floor when absent
- Env-var NAME fields (not literal secrets) in returned cfg
"""
from __future__ import annotations

import os
import textwrap

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _write_valid_yaml(tmp_path, extra: str = "") -> str:
    """Write a minimal valid QUIRK YAML config with a [notifications] block."""
    content = textwrap.dedent(f"""\
        notifications:
          trigger_score_floor: -10
          slack:
            slack_webhook_env: MY_SLACK_URL
            dashboard_base_url: https://dashboard.example.com
          email:
            smtp_host: smtp.example.com
            smtp_port: 587
            smtp_from: quirk@example.com
            recipients:
              - alice@example.com
              - bob@example.com
            smtp_password_env: SMTP_PASS
            use_ssl: false
          webhook:
            url_env: WEBHOOK_URL
            hmac_key_env: WEBHOOK_HMAC
            timeout_seconds: 15
        {extra}
    """)
    p = tmp_path / "config.yaml"
    p.write_text(content)
    return str(p)


def _write_notifications_only(tmp_path) -> str:
    """Minimal YAML with just trigger_score_floor, no sub-channels."""
    content = textwrap.dedent("""\
        notifications:
          trigger_score_floor: -3
    """)
    p = tmp_path / "minimal.yaml"
    p.write_text(content)
    return str(p)


def _write_no_notifications_block(tmp_path) -> str:
    """Valid YAML but NO [notifications] key."""
    content = textwrap.dedent("""\
        assessment:
          name: test
          data_classification: internal
          report_owner: test
          timezone: UTC
    """)
    p = tmp_path / "no_notify.yaml"
    p.write_text(content)
    return str(p)


def _write_binary_file(tmp_path) -> str:
    """Write a binary (SQLite-header-like) file."""
    p = tmp_path / "quirk.db"
    # SQLite magic header bytes
    p.write_bytes(b"SQLite format 3\x00" + b"\x00" * 100)
    return str(p)


# ---------------------------------------------------------------------------
# Tests — load_notifications_config
# ---------------------------------------------------------------------------

class TestLoadNotificationsConfigNoPath:
    """QUIRK_CONFIG_PATH unset + no explicit path → None."""

    def test_no_env_no_path_returns_none(self, monkeypatch):
        monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
        from quirk.notify.config import load_notifications_config

        result = load_notifications_config()
        assert result is None

    def test_explicit_none_path_returns_none(self, monkeypatch):
        monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
        from quirk.notify.config import load_notifications_config

        result = load_notifications_config(path=None)
        assert result is None

    def test_nonexistent_path_returns_none(self, monkeypatch, tmp_path):
        monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
        from quirk.notify.config import load_notifications_config

        result = load_notifications_config(path=str(tmp_path / "missing.yaml"))
        assert result is None


class TestLoadNotificationsConfigValidYAML:
    """Valid YAML referenced by QUIRK_CONFIG_PATH → populated NotifyCfg."""

    def test_env_var_path_loads_config(self, monkeypatch, tmp_path):
        path = _write_valid_yaml(tmp_path)
        monkeypatch.setenv("QUIRK_CONFIG_PATH", path)
        from quirk.notify.config import load_notifications_config

        cfg = load_notifications_config()
        assert cfg is not None

    def test_explicit_path_loads_config(self, monkeypatch, tmp_path):
        monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
        path = _write_valid_yaml(tmp_path)
        from quirk.notify.config import load_notifications_config

        cfg = load_notifications_config(path=path)
        assert cfg is not None

    def test_trigger_score_floor_populated(self, monkeypatch, tmp_path):
        path = _write_valid_yaml(tmp_path)
        monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
        from quirk.notify.config import load_notifications_config

        cfg = load_notifications_config(path=path)
        assert cfg.trigger_score_floor == -10

    def test_slack_env_var_name_not_literal(self, monkeypatch, tmp_path):
        """NOTIFY-06: slack config stores env-var NAME, not the secret itself."""
        path = _write_valid_yaml(tmp_path)
        monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
        from quirk.notify.config import load_notifications_config

        cfg = load_notifications_config(path=path)
        assert cfg.slack is not None
        assert cfg.slack.slack_webhook_env == "MY_SLACK_URL"

    def test_email_config_populated(self, monkeypatch, tmp_path):
        path = _write_valid_yaml(tmp_path)
        monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
        from quirk.notify.config import load_notifications_config

        cfg = load_notifications_config(path=path)
        assert cfg.email is not None
        assert cfg.email.smtp_host == "smtp.example.com"
        assert cfg.email.smtp_port == 587
        assert cfg.email.smtp_from == "quirk@example.com"
        assert "alice@example.com" in cfg.email.recipients
        # smtp_password_env stores the ENV VAR NAME, not a password literal
        assert cfg.email.smtp_password_env == "SMTP_PASS"

    def test_webhook_config_populated(self, monkeypatch, tmp_path):
        path = _write_valid_yaml(tmp_path)
        monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
        from quirk.notify.config import load_notifications_config

        cfg = load_notifications_config(path=path)
        assert cfg.webhook is not None
        assert cfg.webhook.url_env == "WEBHOOK_URL"
        assert cfg.webhook.hmac_key_env == "WEBHOOK_HMAC"
        assert cfg.webhook.timeout_seconds == 15

    def test_absent_channels_are_none(self, monkeypatch, tmp_path):
        """Channels absent from YAML are None, not error."""
        path = _write_notifications_only(tmp_path)
        monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
        from quirk.notify.config import load_notifications_config

        cfg = load_notifications_config(path=path)
        assert cfg is not None
        assert cfg.slack is None
        assert cfg.email is None
        assert cfg.webhook is None


class TestLoadNotificationsConfigDefaultFloor:
    """trigger_score_floor defaults to -5 when absent."""

    def test_default_floor(self, monkeypatch, tmp_path):
        monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
        # Write YAML with no trigger_score_floor key
        content = "notifications:\n  slack:\n    slack_webhook_env: FOO\n"
        path = tmp_path / "cfg.yaml"
        path.write_text(content)
        from quirk.notify.config import load_notifications_config

        cfg = load_notifications_config(path=str(path))
        assert cfg is not None
        assert cfg.trigger_score_floor == -5


class TestLoadNotificationsConfigNoBlock:
    """YAML with no [notifications] key returns None."""

    def test_no_notifications_block_returns_none(self, monkeypatch, tmp_path):
        monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
        path = _write_no_notifications_block(tmp_path)
        from quirk.notify.config import load_notifications_config

        result = load_notifications_config(path=path)
        assert result is None


class TestLoadNotificationsConfigBinaryFile:
    """Pitfall 1: binary / SQLite DB path must return None, not raise."""

    def test_binary_file_returns_none(self, monkeypatch, tmp_path):
        monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
        path = _write_binary_file(tmp_path)
        from quirk.notify.config import load_notifications_config

        # Must not raise — scheduler passes --config (DB path) in some flows
        result = load_notifications_config(path=path)
        assert result is None

    def test_binary_file_warns_once_with_class(self, tmp_path, caplog):
        import logging

        from quirk.notify.config import load_notifications_config

        path = _write_binary_file(tmp_path)
        with caplog.at_level(logging.WARNING, logger="quirk.notify.config"):
            assert load_notifications_config(path=path) is None
        recs = [r for r in caplog.records if r.name == "quirk.notify.config"]
        assert len(recs) == 1
        assert path in recs[0].getMessage()
        assert "Error" in recs[0].getMessage()

    def test_non_utf8_file_warns_unicode_decode_error(self, tmp_path, caplog):
        import logging

        from quirk.notify.config import load_notifications_config

        p = tmp_path / "bad.yaml"
        p.write_bytes(b"notifications:\n  x: \xff\xfe\xfa\n")
        with caplog.at_level(logging.WARNING, logger="quirk.notify.config"):
            assert load_notifications_config(path=str(p)) is None
        recs = [r for r in caplog.records if r.name == "quirk.notify.config"]
        assert len(recs) == 1
        assert "UnicodeDecodeError" in recs[0].getMessage()
        assert str(p) in recs[0].getMessage()

    def test_binary_env_path_returns_none(self, monkeypatch, tmp_path):
        path = _write_binary_file(tmp_path)
        monkeypatch.setenv("QUIRK_CONFIG_PATH", path)
        from quirk.notify.config import load_notifications_config

        result = load_notifications_config()
        assert result is None


class TestNotifyOnHardwareLifecycle:
    """HWLC-14 D-01: notify_on_hardware_lifecycle global opt-in."""

    def test_default_is_false(self):
        from quirk.notify.config import NotifyCfg

        assert NotifyCfg().notify_on_hardware_lifecycle is False

    def test_parse_true_sets_field_true(self):
        from quirk.notify.config import _parse_notify_cfg

        cfg = _parse_notify_cfg({"notify_on_hardware_lifecycle": True})
        assert cfg.notify_on_hardware_lifecycle is True

    def test_parse_absent_key_defaults_off(self):
        from quirk.notify.config import _parse_notify_cfg

        cfg = _parse_notify_cfg({})
        assert cfg.notify_on_hardware_lifecycle is False

    def test_parse_truthy_string_coerces_true(self):
        """bool() coercion, no raise, on a truthy non-bool value."""
        from quirk.notify.config import _parse_notify_cfg

        cfg = _parse_notify_cfg({"notify_on_hardware_lifecycle": "yes"})
        assert cfg.notify_on_hardware_lifecycle is True

    def test_top_level_key_not_nested_under_email(self, monkeypatch, tmp_path):
        """The key is read from the TOP LEVEL of [notifications], not nested."""
        content = textwrap.dedent("""\
            notifications:
              notify_on_hardware_lifecycle: true
              email:
                smtp_host: smtp.example.com
        """)
        path = tmp_path / "hwlc.yaml"
        path.write_text(content)
        monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
        from quirk.notify.config import load_notifications_config

        cfg = load_notifications_config(path=str(path))
        assert cfg is not None
        assert cfg.notify_on_hardware_lifecycle is True
        assert not hasattr(cfg.email, "notify_on_hardware_lifecycle")


class TestNotifyCfgNoLiteralSecrets:
    """NOTIFY-06: The returned dataclass must only contain env-var NAMES."""

    def test_no_secret_literal_in_email_cfg(self, monkeypatch, tmp_path):
        """smtp_password_env must be a name ('SMTP_PASS'), not the secret value."""
        # Even if SMTP_PASS is set in the env, the config must NOT expand it
        monkeypatch.setenv("SMTP_PASS", "super-secret-password-literal")
        path = _write_valid_yaml(tmp_path)
        monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
        from quirk.notify.config import load_notifications_config

        cfg = load_notifications_config(path=path)
        assert cfg is not None
        assert cfg.email is not None
        # The field must be the env-var NAME, not the expanded value
        assert cfg.email.smtp_password_env == "SMTP_PASS"
        assert cfg.email.smtp_password_env != "super-secret-password-literal"


# ---------------------------------------------------------------------------
# Phase 270 NOTIFY-08 (D-01, D-02): allow_internal is strict and YAML-only
# ---------------------------------------------------------------------------

_CHANNEL_RAW = {
    "slack": {"slack_webhook_env": "S"},
    "email": {"smtp_host": "smtp.example.com"},
    "webhook": {"url_env": "W"},
}


@pytest.mark.parametrize("ch", ["slack", "email", "webhook"])
@pytest.mark.parametrize(
    "value,expected",
    [(True, True), ("true", False), ("yes", False), (1, False), (False, False), (None, False)],
)
def test_allow_internal_strict_bool(ch, value, expected):
    from quirk.notify.config import _parse_notify_cfg

    block = dict(_CHANNEL_RAW[ch])
    block["allow_internal"] = value
    assert getattr(_parse_notify_cfg({ch: block}), ch).allow_internal is expected


@pytest.mark.parametrize("ch", ["slack", "email", "webhook"])
def test_allow_internal_absent_is_false(ch):
    from quirk.notify.config import _parse_notify_cfg

    assert getattr(_parse_notify_cfg({ch: dict(_CHANNEL_RAW[ch])}), ch).allow_internal is False


def test_admin_config_forces_allow_internal_false(monkeypatch):
    import types

    import quirk.util.server_settings as ss
    from quirk.notify.config import load_admin_notifications_config

    resolved = types.SimpleNamespace(
        error=None,
        sources={"notifications": "admin"},
        values={"notifications": {
            "webhook": {"url_env": "QUIRK_NOTIFY_X", "allow_internal": True},
            "slack": {"slack_webhook_env": "QUIRK_NOTIFY_S", "allow_internal": True},
            "email": {"smtp_host": "h", "allow_internal": True},
        }},
    )
    monkeypatch.setattr(ss, "resolve_server_settings", lambda db: resolved)
    cfg = load_admin_notifications_config(object())
    assert cfg.webhook.allow_internal is False
    assert cfg.slack.allow_internal is False
    assert cfg.email.allow_internal is False


# ---------------------------------------------------------------------------
# Phase 270 NOTIFY-09 (D-05): a config file that exists but cannot be parsed
# warns once, naming path + exception class, never content.
# ---------------------------------------------------------------------------


def _warnings(caplog):
    return [r for r in caplog.records if r.name == "quirk.notify.config" and r.levelname == "WARNING"]


def test_parse_failure_warns_without_content(tmp_path, caplog):
    import logging

    from quirk.notify.config import load_notifications_config

    p = tmp_path / "broken.yaml"
    p.write_text("notifications:\n  slack: {slack_webhook_env: SENTINEL_CRED_9f3\n")
    with caplog.at_level(logging.WARNING, logger="quirk.notify.config"):
        assert load_notifications_config(path=str(p)) is None
    recs = _warnings(caplog)
    assert len(recs) == 1
    msg = recs[0].getMessage()
    assert str(p) in msg
    assert "ScannerError" in msg or "ParserError" in msg
    assert "line" in msg
    assert "SENTINEL_CRED_9f3" not in caplog.text


def test_non_mapping_notifications_warns(tmp_path, caplog):
    import logging

    from quirk.notify.config import load_notifications_config

    p = tmp_path / "list.yaml"
    p.write_text("notifications: [1, 2]\n")
    with caplog.at_level(logging.WARNING, logger="quirk.notify.config"):
        assert load_notifications_config(path=str(p)) is None
    recs = _warnings(caplog)
    assert len(recs) == 1
    assert "AttributeError" in recs[0].getMessage()
    assert str(p) in recs[0].getMessage()


def test_bad_smtp_port_warns(tmp_path, caplog):
    import logging

    from quirk.notify.config import load_notifications_config

    p = tmp_path / "port.yaml"
    p.write_text("notifications:\n  email:\n    smtp_host: h\n    smtp_port: abc\n")
    with caplog.at_level(logging.WARNING, logger="quirk.notify.config"):
        assert load_notifications_config(path=str(p)) is None
    recs = _warnings(caplog)
    assert len(recs) == 1
    assert "ValueError" in recs[0].getMessage()
    assert "abc" not in caplog.text


def test_missing_file_and_absent_key_do_not_warn(tmp_path, caplog):
    import logging

    from quirk.notify.config import load_notifications_config

    ok = tmp_path / "other.yaml"
    ok.write_text("scan:\n  x: 1\n")
    with caplog.at_level(logging.WARNING, logger="quirk.notify.config"):
        assert load_notifications_config(path=str(tmp_path / "nope.yaml")) is None
        assert load_notifications_config(path=str(ok)) is None
    assert _warnings(caplog) == []


def test_duplicate_key_still_logs_config_005(tmp_path, caplog):
    import logging

    from quirk.notify.config import load_notifications_config

    p = tmp_path / "dup.yaml"
    p.write_text("notifications:\n  slack: {slack_webhook_env: A}\n  slack: {slack_webhook_env: B}\n")
    with caplog.at_level(logging.WARNING, logger="quirk.notify.config"):
        assert load_notifications_config(path=str(p)) is None
    recs = _warnings(caplog)
    assert len(recs) == 1
    assert "CONFIG-005" in recs[0].getMessage()


def test_alias_parse_failure_warning_names_the_line(tmp_path, caplog, monkeypatch):
    """270 review IN-03: an error that carries ``.line`` but no problem_mark
    (AliasNotAllowedError) gets its line in the WARNING, and still no content.

    The notify loader allows aliases today, so the error is injected at the
    loader boundary to pin the fallback for any future alias-refusing load.
    """
    import logging

    import quirk.notify.config as notify_config
    from quirk.util.yaml_strict import AliasNotAllowedError

    p = tmp_path / "alias.yaml"
    p.write_text("notifications:\n  slack:\n    slack_webhook_env: SENTINEL_ALIAS_7c1\n")

    def _raise(_stream, **_kw):
        raise AliasNotAllowedError(4)

    monkeypatch.setattr(notify_config, "safe_load_strict", _raise)
    with caplog.at_level(logging.WARNING, logger="quirk.notify.config"):
        assert notify_config.load_notifications_config(path=str(p)) is None
    recs = _warnings(caplog)
    assert len(recs) == 1
    msg = recs[0].getMessage()
    assert str(p) in msg
    assert "AliasNotAllowedError" in msg
    assert "at line 4" in msg
    assert "aliases are not allowed" not in msg
    assert "SENTINEL_ALIAS_7c1" not in caplog.text


def test_non_int_line_attribute_is_never_logged(tmp_path, caplog, monkeypatch):
    """IN-03: only an int ``.line`` is printed, never a str that could be content."""
    import logging

    import quirk.notify.config as notify_config

    class _Odd(Exception):
        line = "SENTINEL_LINE_TEXT"

    p = tmp_path / "odd.yaml"
    p.write_text("notifications: {}\n")
    monkeypatch.setattr(
        notify_config, "safe_load_strict", lambda *_a, **_k: (_ for _ in ()).throw(_Odd())
    )
    with caplog.at_level(logging.WARNING, logger="quirk.notify.config"):
        assert notify_config.load_notifications_config(path=str(p)) is None
    assert "SENTINEL_LINE_TEXT" not in caplog.text
    assert "_Odd" in caplog.text
