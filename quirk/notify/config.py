"""quirk.notify.config — Notification configuration loader (Phase 101 NOTIFY-06).

Resolves the QUIRK config YAML (via QUIRK_CONFIG_PATH env var or an explicit
path arg), reads the [notifications] sub-block, and returns a NotifyCfg.

CRITICAL CONSTRAINT (Pitfall 1):
  The scheduler's --config is a SQLite .db path, NOT a YAML file.  This loader
  MUST resolve the YAML config via QUIRK_CONFIG_PATH (or an explicit path),
  never via the scheduler DB-path argument plumbed from _dispatch_schedule.  If a
  binary/non-YAML file is encountered the function returns None after one
  WARNING naming the path and the error class (never file content), so
  notification failure never aborts a running scan.  There is no ``.db``
  suffix exception.

NOTIFY-06: Secrets are stored as env-var NAMES (e.g. smtp_password_env="SMTP_PASS"),
  never as literal values.  The caller resolves os.environ[name] at delivery time.
"""
from __future__ import annotations

import dataclasses
import os
from dataclasses import dataclass, field
from typing import List, Optional

import logging

import yaml

from quirk.util.yaml_strict import DuplicateKeyError, safe_load_strict


# ---------------------------------------------------------------------------
# Dataclasses — env-var-NAME fields only, no literal-secret fields
# ---------------------------------------------------------------------------


@dataclass
class SlackNotifyCfg:
    """Slack incoming-webhook configuration (NOTIFY-03).

    slack_webhook_env — NAME of the env var holding the webhook URL.
    """

    slack_webhook_env: str              # name of env var holding the webhook URL
    dashboard_base_url: Optional[str] = None
    allow_internal: bool = False  # YAML/server policy only (Phase 270 D-02); never set from the admin layer


@dataclass
class EmailNotifyCfg:
    """SMTP email notification configuration (NOTIFY-04).

    smtp_password_env — NAME of the env var holding the SMTP password.
    """

    smtp_host: str
    smtp_port: int = 587
    smtp_from: str = ""
    recipients: List[str] = field(default_factory=list)
    smtp_user: Optional[str] = None
    smtp_password_env: Optional[str] = None   # env-var NAME, not the password
    use_ssl: bool = False
    timeout_seconds: int = 10
    allow_internal: bool = False  # YAML/server policy only (Phase 270 D-02); never set from the admin layer


@dataclass
class WebhookNotifyCfg:
    """Generic outbound webhook configuration (NOTIFY-05).

    url_env      — NAME of the env var holding the target webhook URL.
    hmac_key_env — NAME of the env var holding the HMAC signing key (optional).
    """

    url_env: str
    hmac_key_env: Optional[str] = None   # env-var NAME, not the key material
    timeout_seconds: int = 10
    allow_internal: bool = False  # YAML/server policy only (Phase 270 D-02); never set from the admin layer


@dataclass
class NotifyCfg:
    """Top-level notification configuration object.

    trigger_score_floor — minimum score delta (negative) that triggers a
        notification.  Defaults to -5 (notify when score drops by >5 points).
    notify_on_hardware_lifecycle — HWLC-14 global, deployment-level opt-in
        (D-01) for hardware tier-crossing / EOL-state-change notifications.
        Explicitly NOT a per-consultant or per-device preference. Defaults
        to False.
    """

    trigger_score_floor: int = -5
    notify_on_hardware_lifecycle: bool = False
    slack: Optional[SlackNotifyCfg] = None
    email: Optional[EmailNotifyCfg] = None
    webhook: Optional[WebhookNotifyCfg] = None


# ---------------------------------------------------------------------------
# Private helpers — mirrors config_from_dict nested raw.get() style
# ---------------------------------------------------------------------------


def _parse_slack(raw: dict) -> Optional[SlackNotifyCfg]:
    if not raw:
        return None
    webhook_env = raw.get("slack_webhook_env")
    if not webhook_env:
        return None
    return SlackNotifyCfg(
        slack_webhook_env=str(webhook_env),
        dashboard_base_url=raw.get("dashboard_base_url") or None,
        allow_internal=raw.get("allow_internal") is True,
    )


def _parse_email(raw: dict) -> Optional[EmailNotifyCfg]:
    if not raw:
        return None
    smtp_host = raw.get("smtp_host")
    if not smtp_host:
        return None
    recipients_raw = raw.get("recipients") or []
    if isinstance(recipients_raw, str):
        recipients_raw = [recipients_raw]
    return EmailNotifyCfg(
        smtp_host=str(smtp_host),
        smtp_port=int(raw.get("smtp_port", 587)),
        smtp_from=str(raw.get("smtp_from", "") or ""),
        recipients=list(recipients_raw),
        smtp_user=raw.get("smtp_user") or None,
        smtp_password_env=raw.get("smtp_password_env") or None,
        use_ssl=bool(raw.get("use_ssl", False)),
        timeout_seconds=int(raw.get("timeout_seconds", 10)),
        allow_internal=raw.get("allow_internal") is True,
    )


def _parse_webhook(raw: dict) -> Optional[WebhookNotifyCfg]:
    if not raw:
        return None
    url_env = raw.get("url_env")
    if not url_env:
        return None
    return WebhookNotifyCfg(
        url_env=str(url_env),
        hmac_key_env=raw.get("hmac_key_env") or None,
        timeout_seconds=int(raw.get("timeout_seconds", 10)),
        allow_internal=raw.get("allow_internal") is True,
    )


def _parse_notify_cfg(raw: dict) -> NotifyCfg:
    """Construct NotifyCfg from the raw [notifications] dict.

    Mirrors config_from_dict's nested raw.get() → dataclass construction style.
    Only present sub-blocks are populated; absent channels are None.
    """
    floor = int(raw.get("trigger_score_floor", -5))
    # HWLC-14 D-01: read from the TOP LEVEL of the [notifications] block, not
    # nested under slack/email/webhook. bool() coercion never raises.
    notify_on_hardware_lifecycle = bool(raw.get("notify_on_hardware_lifecycle", False))
    slack_raw = raw.get("slack") or {}
    email_raw = raw.get("email") or {}
    webhook_raw = raw.get("webhook") or {}
    return NotifyCfg(
        trigger_score_floor=floor,
        notify_on_hardware_lifecycle=notify_on_hardware_lifecycle,
        slack=_parse_slack(slack_raw),
        email=_parse_email(email_raw),
        webhook=_parse_webhook(webhook_raw),
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def load_notifications_config(path: str | None = None) -> "NotifyCfg | None":
    """Load the [notifications] block from the QUIRK YAML config.

    Priority: explicit path > QUIRK_CONFIG_PATH env var > None (disabled).

    Returns None when:
    - No path is resolvable (notifications disabled — not an error).
    - The file does not exist.
    - The file exists but cannot be read or parsed (e.g. a SQLite .db file —
      Pitfall 1): one WARNING names the path and error class, never content.
    - The YAML has no [notifications] top-level key.

    Notification config failure MUST NEVER abort a running scan.
    """
    from quirk.util import server_config as _server_config

    effective_path = path or _server_config.notifications_config_path()
    if not effective_path or not os.path.isfile(effective_path):
        return None
    try:
        with open(effective_path, encoding="utf-8") as f:
            raw = safe_load_strict(f)
        notify_raw = (raw or {}).get("notifications")
        if not notify_raw:
            return None
        return _parse_notify_cfg(notify_raw)
    except DuplicateKeyError as exc:
        # 249 D-10: name the key path and lines (never a value: this file holds
        # credentials) instead of silently dropping the block.
        logging.getLogger(__name__).warning(
            "%s config ignored: CONFIG-005 %s", "notifications", exc
        )
        return None
    except Exception as exc:  # noqa: BLE001
        # Phase 270 D-05: an existing file we cannot use is announced once,
        # by path + exception class (+ position). Never the message: PyYAML
        # messages quote file lines and this file holds credential references.
        mark = getattr(exc, "problem_mark", None)
        line = getattr(exc, "line", None)
        if mark is not None:
            where = f" at line {mark.line + 1}, column {mark.column + 1}"
        elif isinstance(line, int) and not isinstance(line, bool):
            # 270 review IN-03: AliasNotAllowedError carries a 1-based .line
            # and no problem_mark. Only an int is printed, never text.
            where = f" at line {line}"
        else:
            where = ""
        logging.getLogger(__name__).warning(
            "notifications config ignored: %s could not be read (%s%s)",
            effective_path,
            type(exc).__name__,
            where,
        )
        return None


def load_admin_notifications_config(db) -> "NotifyCfg | None":
    """Return the admin-layer [notifications] block as a NotifyCfg, else None.

    Phase 250 D-13: when an admin ``notifications`` row exists in the session
    (``resolve_server_settings(db)`` source == "admin") the scheduler's alert
    config comes from it. None means "no admin layer; fall back to
    ``load_notifications_config()``" (QUIRK_CONFIG_PATH). Never raises:
    notification config failure must never abort a run.
    """
    if db is None:
        return None
    try:
        from quirk.util.server_settings import resolve_server_settings

        resolved = resolve_server_settings(db)
        if resolved.error or resolved.sources.get("notifications") != "admin":
            return None
        value = resolved.values.get("notifications")
        if not value:
            return None
        cfg = _parse_notify_cfg(value)
        # Phase 270 D-02 (defense in depth): the admin layer can never widen
        # SSRF reach, even if a stored value carries allow_internal. The admin
        # validator refuses the key, so this only fires if that check is ever
        # relaxed; server_job_block strips it on the job-YAML path the same way
        # (270 review IN-04; pinned by test_load_admin_notifications_force_clear_fires).
        for name in ("slack", "email", "webhook"):
            channel = getattr(cfg, name)
            if channel is not None:
                setattr(cfg, name, dataclasses.replace(channel, allow_internal=False))
        return cfg
    except Exception as exc:  # noqa: BLE001
        logging.getLogger(__name__).warning(
            "admin notifications block ignored (%s); falling back to the config file",
            type(exc).__name__,
        )
        return None
