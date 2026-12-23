"""Strict reader for the server-side operator token.

Resolves ``security.api_token`` from ``QUIRK_API_TOKEN`` or the server config
file as a tri-state: a token, auth not configured, or a config file that
exists but cannot be read. Only ``security.api_token`` is consulted, so a
file holding just a ``security:`` section is valid. ``api_token`` is YAML-only
(Phase 250 D-16): the DB is never read for the token. ``load_server_security``
reads the security block and, when given a ``db``, layers the dashboard's admin
rows over it (environment > admin > config.yaml > default; see
``quirk.util.server_settings``). Error reasons are built
from an allow-list (path, exception class, line/column) and never carry
file content or the token.

Only a path that does not exist is "no config" (fresh install). A path that
exists but cannot be reached (permission denied, a directory, a dangling
symlink) is the error state. Once this process has read a populated file at a
path, a later missing or empty read of that same path is also the error state,
so a running server never drops to "auth not configured" because its config
file was moved aside, truncated mid-edit, or briefly unavailable. Restart the
process after deliberately removing a config file.
"""
from __future__ import annotations

import logging
import os
import stat
import threading
from dataclasses import dataclass, field
from typing import List, Mapping, Optional

import yaml

from quirk.util.yaml_strict import DuplicateKeyError, safe_load_strict

from quirk.util.target_trust import as_target_list


class ServerConfigError(RuntimeError):
    """The server config file exists but cannot be used (DASHBOARD-014).

    The message is the allow-listed reason from ``read_server_config``.
    """


@dataclass(frozen=True)
class TokenState:
    token: str
    error: Optional[str]


def server_config_path() -> str:
    return os.environ.get("QUIRK_CONFIG_PATH", "./config.yaml")


logger = logging.getLogger(__name__)

# Phase 266 D-14: memo for console_tls_designated_ports, keyed by
# (realpath, st_mtime_ns, st_size) so an edited file is re-read.
_designated_ports_memo: dict = {}
_designated_ports_lock = threading.Lock()


def console_tls_designated_ports(
    config_path: Optional[str] = None,
    db_path: Optional[str] = None,
) -> List[int]:
    """The console's ``scan.tls_designated_ports`` (Phase 266 D-14).

    Uses the exact path rule of
    ``quirk.intelligence.calibration.load_console_calibration``: the explicit
    path, else ``QUIRK_CONFIG_PATH``, else ./config.yaml only when
    ``db_pairs_with_cwd_config(db_path)``. Only ``scan.tls_designated_ports``
    is read, validated like the scan loader (``quirk.config._as_int_list``).
    Never raises: a missing, unreadable or non-mapping file, or a bad port
    list, gives ``[]`` (bad values log a WARNING naming the key and path
    only). Results are memoized per file version, so cfg-less derivations
    can call this per endpoint. Returns a fresh list each call.
    """
    from quirk.intelligence.calibration import db_pairs_with_cwd_config

    try:
        if (
            not config_path
            and not os.environ.get("QUIRK_CONFIG_PATH")
            and not db_pairs_with_cwd_config(db_path)
        ):
            return []
        effective = config_path or server_config_path()
        if not effective or not os.path.isfile(effective):
            return []
        st = os.stat(effective)
        key = (os.path.realpath(effective), st.st_mtime_ns, st.st_size)
    except Exception:  # noqa: BLE001 - never raise to a derivation
        return []
    with _designated_ports_lock:
        cached = _designated_ports_memo.get(key)
    if cached is not None:
        return list(cached)
    ports = _parse_designated_ports(effective)
    with _designated_ports_lock:
        _designated_ports_memo[key] = tuple(ports)
    return list(ports)


def _parse_designated_ports(path: str) -> List[int]:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = safe_load_strict(fh)
    except DuplicateKeyError as exc:
        # Phase 260 D-06: a repeated key is named, never silently swallowed.
        logger.warning(
            "scan.tls_designated_ports: console config %s has a repeated key "
            "(%s); using no designated ports", path, exc,
        )
        return []
    except Exception as exc:  # noqa: BLE001 - any parse failure is "no ports"
        logger.warning(
            "scan.tls_designated_ports: cannot read console config %s (%s); "
            "using no designated ports", path, type(exc).__name__,
        )
        return []
    if not isinstance(raw, dict):
        return []
    scan = raw.get("scan")
    if not isinstance(scan, dict):
        return []
    value = scan.get("tls_designated_ports")
    if value is None:
        return []
    try:
        from quirk.config import _as_int_list

        return list(_as_int_list(value, field_name="scan.tls_designated_ports"))
    except Exception as exc:  # noqa: BLE001 - coded QRK-CONFIG-001 and friends
        logger.warning(
            "scan.tls_designated_ports in %s is invalid (%s); using no "
            "designated ports", path, type(exc).__name__,
        )
        return []


def notifications_config_path() -> Optional[str]:
    """The one config file the notifications dispatcher reads, or None.

    Unlike ``server_config_path`` there is no ``./config.yaml`` fallback: the
    scheduler's loader has only ever read ``QUIRK_CONFIG_PATH`` (Pitfall 1 in
    ``quirk.notify.config``). The settings page asks this same function, so it
    never shows a notifications block the dispatcher will not use (WR-03).
    """
    return os.environ.get("QUIRK_CONFIG_PATH") or None


def _reason(path: str, exc: BaseException) -> str:
    reason = f"{path}: {type(exc).__name__}"
    if isinstance(exc, DuplicateKeyError):
        # Key path and line numbers only, never a value (249 D-10).
        return f"{reason}: {exc}"
    mark = getattr(exc, "problem_mark", None)
    if mark is not None:
        reason += f" at line {mark.line + 1}, column {mark.column + 1}"
    if isinstance(exc, OSError) and exc.strerror:
        reason += f" ({exc.strerror})"
    return reason


# Absolute paths this process has read as a populated mapping.
_populated_paths: set = set()
_populated_lock = threading.Lock()


def _key(path: str) -> str:
    return os.path.abspath(path)


def _seen_populated(path: str) -> bool:
    with _populated_lock:
        return _key(path) in _populated_paths


def _read_once(path: str) -> tuple[Optional[dict], Optional[str]]:
    try:
        st = os.stat(path)
    except FileNotFoundError:
        if os.path.lexists(path):
            return None, f"{path}: dangling symbolic link"
        return None, None
    except OSError as exc:
        return None, _reason(path, exc)
    if not stat.S_ISREG(st.st_mode):
        return None, f"{path}: not a regular file"
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = safe_load_strict(fh)
    except Exception as exc:  # noqa: BLE001 - YAMLError, OSError, and constructor errors
        # The loader's constructors raise plain ValueError/TypeError (for
        # example an impossible date literal) as well as YAMLError; every
        # failure to build the document is the unreadable state.
        return None, _reason(path, exc)
    if data is None:
        return {}, None
    if not isinstance(data, dict):
        return None, f"{path}: top level is not a mapping"
    return data, None


def read_server_config(path: str) -> tuple[Optional[dict], Optional[str]]:
    """Return ``(data, error)``.

    ``(None, None)`` for a missing file, ``({}, None)`` for an empty or
    comment-only file, ``(None, reason)`` when the path cannot be reached, is
    not a regular file, cannot be read or is not a mapping. A missing or empty
    read of a path this process already read as populated is ``(None, reason)``.
    """
    data, error = _read_once(path)
    if error:
        return None, error
    if data:
        with _populated_lock:
            _populated_paths.add(_key(path))
        return data, None
    if _seen_populated(path):
        state = "missing" if data is None else "empty"
        return None, (
            f"{path}: {state} after this process read it with settings; "
            "restore the file or restart"
        )
    return data, None


def resolve_operator_token() -> TokenState:
    env = os.environ.get("QUIRK_API_TOKEN")
    if env:
        return TokenState(env, None)
    path = server_config_path()
    data, error = read_server_config(path)
    if error:
        return TokenState("", error)
    if not data:
        return TokenState("", None)
    security = data.get("security")
    if security is None:
        return TokenState("", None)
    if not isinstance(security, dict):
        return TokenState("", f"{path}: 'security' is not a mapping")
    return TokenState(str(security.get("api_token", "") or ""), None)


@dataclass(frozen=True)
class ServerSecurity:
    allow_internal_targets: bool
    trusted_targets: list
    error: Optional[str]
    allow_cleartext_broker_probe: bool = False
    allow_insecure_jwks: bool = False
    sources: Mapping[str, str] = field(default_factory=dict)


def load_server_security(db=None) -> ServerSecurity:
    """Tolerant reader for the server's ``security`` block (D-07, D-03).

    Supplies ``allow_internal_targets`` and ``trusted_targets`` to dashboard
    jobs and the Effective Config preview. A missing or empty file is the
    documented default (False, allow-all); a file that exists but cannot be
    read is an ``error`` the caller must refuse on, never an empty list.
    Coercion matches ``quirk/config.py``.

    With ``db`` (Phase 250, ADMIN-04) the dashboard's admin rows overlay the
    YAML values (see ``quirk.util.server_settings``). Without it the DB is
    never consulted. A YAML error is returned as-is, never replaced by rows.
    """
    path = server_config_path()
    data, error = read_server_config(path)
    if error:
        return ServerSecurity(False, [], error)
    if db is not None:
        return _overlay_admin(db, path)
    if not data:
        return ServerSecurity(False, [], None)
    security = data.get("security")
    if security is None:
        return ServerSecurity(False, [], None)
    if not isinstance(security, dict):
        return ServerSecurity(False, [], f"{path}: 'security' is not a mapping")
    return ServerSecurity(
        bool(security.get("allow_internal_targets", False)),
        as_target_list(security.get("trusted_targets")),
        None,
        bool(security.get("allow_cleartext_broker_probe", False)),
        bool(security.get("allow_insecure_jwks", False)),
    )


def _overlay_admin(db, path: str) -> ServerSecurity:
    from quirk.util.server_settings import resolve_server_settings

    resolved = resolve_server_settings(db, path)
    if resolved.error:
        return ServerSecurity(False, [], resolved.error)
    v = resolved.values
    return ServerSecurity(
        bool(v["security.allow_internal_targets"]),
        list(v["security.trusted_targets"]),
        None,
        bool(v["security.allow_cleartext_broker_probe"]),
        bool(v["security.allow_insecure_jwks"]),
        dict(resolved.sources),
    )
