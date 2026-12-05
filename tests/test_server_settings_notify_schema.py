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

from quirk.notify import config as notify_config
from quirk.util import server_settings as ss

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
            assert f.name in PLAIN_NOTIFY_FIELDS.get(ch, set()), (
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
