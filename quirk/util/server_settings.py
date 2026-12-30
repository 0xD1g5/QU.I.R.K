"""Server settings registry and layered resolver (Phase 250, ADMIN-04).

Nine server-wide settings can be set from the dashboard (D-15). They are
stored in the ``server_settings`` table; the server never writes config.yaml.
The effective value of each key comes from, highest first:

    environment > admin row > config.yaml > default

``ENV_VARS`` is empty by design (A-04): none of the nine keys has an
environment variable, and none is introduced here. The layer stays generic so
a future key that does have one gets the right source label.

Fail closed (D-13): when the server config file cannot be read, the resolver
returns that error and never falls back to admin rows.

Validation errors name the key only, never the value, and the notifications
block holds environment-variable NAMES only, never a secret.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any, Callable, List, Mapping, Optional

from quirk.util.identity_aliases import validate_alias_map
from quirk.util.server_config import read_server_config, server_config_path
from quirk.util.target_trust import as_target_list

_LOGGER = logging.getLogger(__name__)

SOURCES = ("environment", "admin", "config.yaml", "default")
AUDIT_ACTIONS = ("set", "clear")

# quirk/config.py has no bound check for the two retention fields (they are
# rejected only at run time when <= 0), so the admin bound is 1..3650 (A-06).
RETENTION_MIN_DAYS = 1
RETENTION_MAX_DAYS = 3650

_ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# An admin-layer notification may only name env vars under this prefix.
# Without it, a token holder could set smtp_host (or a webhook URL env) to a
# host they control and smtp_password_env / hmac_key_env to ANY process
# variable (a cloud secret, a DB password), and the server would send that
# value to them. YAML-authored notification blocks are not affected: the
# operator who edits config.yaml already controls the process environment.
ADMIN_NOTIFY_ENV_PREFIX = "QUIRK_NOTIFY_"

# D-16: keys that stay YAML-only, with the reason the settings page shows.
_NOTIFY_INTERNAL_REASON = (
    "Server policy: lets this channel reach loopback and private addresses, "
    "which loosens the SSRF guard. Set it in config.yaml; a channel saved on "
    "this page cannot reach internal hosts. Cloud-metadata and link-local "
    "addresses are refused when the destination is checked before sending."
)

YAML_ONLY_REASONS: dict[str, str] = {
    "security.api_token": "This page is protected by the API token, so it cannot change the token.",
    "security.cors_origins": "Read once at startup. A change needs a server restart.",
    "scan.openapi_spec_path": (
        "The browser cannot name files on the server. Upload a spec or use a URL on New Scan."
    ),
    "assessment.logo_path": "The browser cannot name files on the server.",
    "notifications.email.allow_internal": _NOTIFY_INTERNAL_REASON,
    "notifications.webhook.allow_internal": _NOTIFY_INTERNAL_REASON,
    "notifications.slack.allow_internal": _NOTIFY_INTERNAL_REASON,
}

# No D-15 key has an environment variable (A-04).
ENV_VARS: dict[str, str] = {}


def _bool(key: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{key}: must be true or false")
    return value


def _retention(key: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{key}: must be a whole number of days")
    if not RETENTION_MIN_DAYS <= value <= RETENTION_MAX_DAYS:
        raise ValueError(
            f"{key}: must be between {RETENTION_MIN_DAYS} and {RETENTION_MAX_DAYS} days"
        )
    return value


def _trusted_targets(key: str, value: Any) -> list:
    if not isinstance(value, list):
        raise ValueError(f"{key}: must be a list of hosts, IPs or CIDR ranges")
    for entry in value:
        if not isinstance(entry, str) or not entry.strip() or not entry.isascii():
            raise ValueError(f"{key}: every entry must be a non-empty ASCII string")
        if "/" in entry:
            try:
                ipaddress.ip_network(entry, strict=False)
            except ValueError:
                raise ValueError(f"{key}: an entry is not a valid CIDR range") from None
    return value


def _aliases(key: str, value: Any) -> dict:
    if not isinstance(value, Mapping):
        raise ValueError(f"{key}: must be a mapping of alias to canonical name")
    _usable, warnings = validate_alias_map(value)
    if warnings or len(_usable) != len(value):
        raise ValueError(f"{key}: has entries that are ignored (self-map, chain or cycle)")
    return dict(value)


def _derive_notify_schema(root: type) -> tuple:
    """Admin notifications schema derived from the ``NotifyCfg`` dataclasses.

    Returns ``(schema, env_fields, top, types)``: channel -> field names,
    channel -> env-var-NAME fields (every ``*_env`` field, so a new one gets
    the A-08 prefix check automatically), top-level scalar names, and
    ``(channel or None, field) -> type hint``. Derived, not hand-listed (WR-06).
    """
    import dataclasses
    import typing

    schema: dict[str, set] = {}
    env_fields: dict[str, set] = {}
    top: set = set()
    types: dict = {}
    for name, hint in typing.get_type_hints(root).items():
        inner = [a for a in typing.get_args(hint) if dataclasses.is_dataclass(a)]
        if not inner:
            top.add(name)
            types[(None, name)] = hint
            continue
        sub_hints = typing.get_type_hints(inner[0])
        names = {f.name for f in dataclasses.fields(inner[0])}
        schema[name] = names
        env_fields[name] = {n for n in names if n.endswith("_env")}
        for n in names:
            types[(name, n)] = sub_hints[n]
    return schema, env_fields, top, types


def _notify_root() -> type:
    from quirk.notify.config import NotifyCfg

    return NotifyCfg


# notifications: env-var NAME fields only (T-250-05). Anything else is refused.
_NOTIFY_SCHEMA, _NOTIFY_ENV_NAME_FIELDS, _NOTIFY_TOP, _NOTIFY_TYPES = _derive_notify_schema(
    _notify_root()
)


def _required_notify_fields(root: type) -> dict:
    """channel -> fields with no default; the channel is dropped without them."""
    import dataclasses
    import typing

    out: dict[str, set] = {}
    for name, hint in typing.get_type_hints(root).items():
        inner = [a for a in typing.get_args(hint) if dataclasses.is_dataclass(a)]
        if inner:
            out[name] = {
                f.name for f in dataclasses.fields(inner[0])
                if f.default is dataclasses.MISSING
                and f.default_factory is dataclasses.MISSING
            }
    return out


_NOTIFY_REQUIRED = _required_notify_fields(_notify_root())

# Ranges for the integer fields the dispatcher hands to sockets / timers.
_NOTIFY_INT_RANGES = {"smtp_port": (1, 65535), "timeout_seconds": (1, 600)}


def _type_ok(hint: Any, value: Any) -> bool:
    import typing

    args = typing.get_args(hint)
    if typing.get_origin(hint) is typing.Union and type(None) in args:
        if value is None:
            return True
        hint = next(a for a in args if a is not type(None))
    if hint is bool:
        return isinstance(value, bool)
    if hint is int:
        return isinstance(value, int) and not isinstance(value, bool)
    if hint is str:
        return isinstance(value, str)
    if typing.get_origin(hint) in (list, List):
        (item,) = typing.get_args(hint) or (Any,)
        return isinstance(value, list) and all(_type_ok(item, v) for v in value)
    return False


def _check_notify_field(label: str, hint: Any, name: str, value: Any) -> None:
    if not _type_ok(hint, value):
        raise ValueError(f"{label}: has the wrong type")
    bounds = _NOTIFY_INT_RANGES.get(name)
    if bounds and value is not None and not bounds[0] <= value <= bounds[1]:
        raise ValueError(f"{label}: must be between {bounds[0]} and {bounds[1]}")


def _notifications(key: str, value: Any) -> dict:
    """Validate an admin notifications block (WR-02: types, ranges, required
    fields), so a block the dispatcher would reject is a 422 at PUT, never a
    "Saved" that is silently ignored at dispatch."""
    if not isinstance(value, Mapping):
        raise ValueError(f"{key}: must be a mapping")
    for top, sub in value.items():
        if top in _NOTIFY_TOP:
            _check_notify_field(f"{key}.{top}", _NOTIFY_TYPES[(None, top)], top, sub)
            continue
        if top not in _NOTIFY_SCHEMA:
            raise ValueError(f"{key}: unknown field {str(top)[:32]!r}")
        if not isinstance(sub, Mapping):
            raise ValueError(f"{key}.{top}: must be a mapping")
        for field_name, field_value in sub.items():
            if field_name == "allow_internal":
                # Phase 270 D-02: SSRF reach widens only through config.yaml.
                # Refused before the schema check so it holds whether or not
                # the dataclass field exists; names the key, never the value.
                raise ValueError(
                    f"{key}.{top}.allow_internal: is server policy; set it in config.yaml"
                )
            if field_name not in _NOTIFY_SCHEMA[top]:
                raise ValueError(f"{key}.{top}: unknown field {str(field_name)[:32]!r}")
            _check_notify_field(
                f"{key}.{top}.{field_name}", _NOTIFY_TYPES[(top, field_name)],
                field_name, field_value,
            )
            if field_name in _NOTIFY_ENV_NAME_FIELDS[top] and field_value not in (None, ""):
                if not isinstance(field_value, str) or not _ENV_NAME_RE.match(field_value):
                    raise ValueError(
                        f"{key}.{top}.{field_name}: must be an environment variable name"
                    )
                if not field_value.startswith(ADMIN_NOTIFY_ENV_PREFIX):
                    raise ValueError(
                        f"{key}.{top}.{field_name}: must be an environment variable "
                        f"name starting with {ADMIN_NOTIFY_ENV_PREFIX}"
                    )
        for required in sorted(_NOTIFY_REQUIRED.get(top, ())):
            if not sub.get(required):
                raise ValueError(f"{key}.{top}.{required}: is required for this channel")
    # Save-time and dispatch-time parsing must agree.
    from quirk.notify.config import _parse_notify_cfg

    try:
        _parse_notify_cfg(dict(value))
    except Exception:  # noqa: BLE001 - message names the key only
        raise ValueError(f"{key}: the notifications block cannot be used") from None
    return json.loads(json.dumps(value))


@dataclass(frozen=True)
class AdminKey:
    key: str
    yaml_path: tuple
    default: Any
    validator: Callable[[str, Any], Any]
    secret: bool = False


def _k(key, default, validator):
    return AdminKey(key, tuple(key.split(".")), default, validator)


ADMIN_KEYS: dict[str, AdminKey] = {
    a.key: a
    for a in (
        _k("security.allow_internal_targets", False, _bool),
        _k("security.trusted_targets", [], _trusted_targets),
        _k("security.allow_cleartext_broker_probe", False, _bool),
        _k("security.allow_insecure_jwks", False, _bool),
        _k("security.allow_insecure_adcs_password", False, _bool),
        _k("security.require_current_sensor_push", False, _bool),
        _k("notifications", None, _notifications),
        _k("scan.hardware_history_retention_days", 180, _retention),
        _k("scan.hardware_drift_event_retention_days", 365, _retention),
        _k("remediation_aliases", {}, _aliases),
    )
}


def validate_admin_value(key: str, value: Any) -> Any:
    """Return the validated value or raise ``ValueError`` (message names the key only)."""
    entry = ADMIN_KEYS.get(key)
    if entry is None:
        raise ValueError("unknown server setting")
    return entry.validator(key, value)


@dataclass(frozen=True)
class ResolvedServerSettings:
    values: Mapping[str, Any] = field(default_factory=dict)
    sources: Mapping[str, str] = field(default_factory=dict)
    error: Optional[str] = None


def token_fingerprint(token: str) -> str:
    """Non-reversible label for audit rows: sha256 prefix of the operator token."""
    return "sha256:" + hashlib.sha256(token.encode("utf-8")).hexdigest()[:12]


def _yaml_value(data: Mapping, entry: AdminKey) -> tuple[bool, Any]:
    node: Any = data
    for part in entry.yaml_path:
        if not isinstance(node, Mapping) or part not in node:
            return False, None
        node = node[part]
    return True, node


def _coerce_yaml(entry: AdminKey, raw: Any) -> Any:
    """Tolerant YAML read, matching quirk/config.py's coercion."""
    if entry.key == "security.allow_insecure_adcs_password":
        return raw is True      # a quoted "false" must not turn it on
    if entry.validator is _bool:
        return bool(raw)
    if entry.validator is _trusted_targets:
        return as_target_list(raw)
    if entry.validator is _retention:
        if isinstance(raw, int) and not isinstance(raw, bool):
            if RETENTION_MIN_DAYS <= raw <= RETENTION_MAX_DAYS:
                return raw
            # IN-03: an out-of-range value would overflow timedelta in the job.
            _LOGGER.warning(
                "server setting %s: config.yaml value is outside %d..%d days; "
                "using the default", entry.key, RETENTION_MIN_DAYS, RETENTION_MAX_DAYS,
            )
        return entry.default
    if entry.validator is _aliases:
        return dict(raw) if isinstance(raw, Mapping) else {}
    if entry.validator is _notifications:
        return _project_yaml_notifications(raw)
    return raw if isinstance(raw, Mapping) else None


def _display_scalar(name: str, value: Any, env_field: bool) -> tuple[bool, Any]:
    """Keep a config.yaml notifications value only if it cannot carry a secret."""
    from quirk.config_redaction import _scrub_url_userinfo

    if env_field:
        ok = value is None or (isinstance(value, str) and bool(_ENV_NAME_RE.match(value)))
        return ok, value
    if value is None or isinstance(value, (bool, int)):
        return True, value
    if isinstance(value, str):
        return True, _scrub_url_userinfo(value)
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return True, [_scrub_url_userinfo(v) for v in value]
    return False, None


def _project_yaml_notifications(raw: Any) -> Optional[dict]:
    """WR-01: the config.yaml notifications block as the settings page and the
    audit table may see it. Only schema fields survive; env-name fields must be
    names; strings lose URL userinfo; nested or unknown values are dropped.
    The dispatcher reads config.yaml itself, so this is display-only."""
    if not isinstance(raw, Mapping):
        return None
    out: dict = {}
    for top, sub in raw.items():
        if top in _NOTIFY_TOP:
            keep, val = _display_scalar(top, sub, False)
            if keep and not isinstance(val, (str, list)):
                out[top] = val
            continue
        if top not in _NOTIFY_SCHEMA or not isinstance(sub, Mapping):
            continue
        channel: dict = {}
        for name, value in sub.items():
            if name not in _NOTIFY_SCHEMA[top]:
                continue
            keep, val = _display_scalar(name, value, name in _NOTIFY_ENV_NAME_FIELDS[top])
            if keep:
                channel[name] = val
        out[top] = channel
    return out


def _admin_rows(db) -> dict[str, Any]:
    from quirk.models import ServerSetting

    out: dict[str, Any] = {}
    for row in db.query(ServerSetting).all():
        entry = ADMIN_KEYS.get(row.key)
        if entry is None:
            continue
        try:
            out[row.key] = entry.validator(row.key, json.loads(row.value_json))
        except (ValueError, TypeError):
            _LOGGER.warning("server setting %s: stored value is invalid and was ignored", row.key)
    return out


def _env_value(key: str, entry: AdminKey) -> tuple[bool, Any]:
    name = ENV_VARS.get(key)
    raw = os.environ.get(name) if name else None
    if not raw:
        return False, None
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = raw
    try:
        return True, entry.validator(key, parsed)
    except (ValueError, TypeError):
        _LOGGER.warning("server setting %s: environment value is invalid and was ignored", key)
        return False, None


def resolve_server_settings(db, path: Optional[str] = None) -> ResolvedServerSettings:
    """Effective value and source for every ``ADMIN_KEYS`` entry (D-13, A-04)."""
    path = path or server_config_path()
    data, error = read_server_config(path)
    if error:
        return ResolvedServerSettings(error=error)
    data = data or {}
    for top in ("security", "scan"):
        if top in data and data[top] is not None and not isinstance(data[top], Mapping):
            return ResolvedServerSettings(error=f"{path}: '{top}' is not a mapping")
    admin = _admin_rows(db) if db is not None else {}
    values: dict[str, Any] = {}
    sources: dict[str, str] = {}
    # WR-03: the dispatcher reads notifications only from
    # notifications_config_path(); without it the config.yaml layer is absent.
    from quirk.util import server_config as _server_config

    notify_yaml = _server_config.notifications_config_path() is not None
    for key, entry in ADMIN_KEYS.items():
        value, source = entry.default, "default"
        found, raw = _yaml_value(data, entry)
        if key == "notifications" and not notify_yaml:
            found = False
        if found and raw is not None:
            value, source = _coerce_yaml(entry, raw), "config.yaml"
        if key in admin:
            value, source = admin[key], "admin"
        env_found, env_val = _env_value(key, entry)
        if env_found:
            value, source = env_val, "environment"
        values[key] = value
        sources[key] = source
    return ResolvedServerSettings(values=values, sources=sources, error=None)


def server_job_block(resolved: ResolvedServerSettings) -> dict:
    """Job-YAML overlay holding only non-default values (empty when all default).

    Emits the three switches a job's scan reads from its own config
    (allow_cleartext_broker_probe, allow_insecure_jwks,
    allow_insecure_adcs_password), the retention
    values, aliases, and notifications only when set by an admin row
    (config.yaml notifications are found by run_scan through QUIRK_CONFIG_PATH).
    allow_internal_targets / trusted_targets are enforced at submit time, not
    carried in the job YAML.
    """
    v, s = resolved.values, resolved.sources
    block: dict = {}
    security = {
        k: True
        for k in (
            "allow_cleartext_broker_probe", "allow_insecure_jwks",
            "allow_insecure_adcs_password",
        )
        if v.get(f"security.{k}")
    }
    if security:
        block["security"] = security
    scan = {
        k: v[f"scan.{k}"]
        for k in ("hardware_history_retention_days", "hardware_drift_event_retention_days")
        if f"scan.{k}" in v and v[f"scan.{k}"] != ADMIN_KEYS[f"scan.{k}"].default
    }
    if scan:
        block["scan"] = scan
    if v.get("remediation_aliases"):
        block["remediation_aliases"] = dict(v["remediation_aliases"])
    if s.get("notifications") == "admin" and v.get("notifications"):
        block["notifications"] = _without_allow_internal(v["notifications"])
    return block


def _without_allow_internal(notifications: Mapping) -> dict:
    """Copy of an admin notifications block with every channel's
    ``allow_internal`` removed (270 review IN-04).

    The admin validator already refuses the key, so this never changes a value
    today. It keeps the job YAML, which the hardware-lifecycle notifier reads
    through ``load_notifications_config``, from carrying an opt-in that did not
    come from config.yaml if that validator is ever relaxed (Phase 270 D-02).
    """
    out: dict = {}
    for top, sub in notifications.items():
        if isinstance(sub, Mapping):
            out[top] = {k: val for k, val in sub.items() if k != "allow_internal"}
        else:
            out[top] = sub
    return out


def apply_server_block(config: dict, server_block: Optional[Mapping]) -> dict:
    """Merge a ``server_job_block`` overlay into a scan-config dict in place.

    The one merge shared by dashboard jobs (``build_job_config_dict``) and
    config-less scheduled scans (``_materialize_scan_config``), so both carry
    identical server-owned keys (Phase 250 D-15). The overlay is deep-copied so
    it never aliases the caller's block. Returns ``config``.
    """
    if not server_block:
        return config
    import copy

    block = copy.deepcopy(dict(server_block))
    config.setdefault("security", {}).update(block.get("security") or {})
    config.setdefault("scan", {}).update(block.get("scan") or {})
    for top in ("remediation_aliases", "notifications"):
        if top in block:
            config[top] = block[top]
    return config
