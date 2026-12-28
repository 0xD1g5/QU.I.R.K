"""Where the REST fuzzer finds an API: the spec's base PATH, never its host.

Phase 277 FUZZ-12 (D-16, D-17, D-26). The OpenAPI document is untrusted input
(someone other than the operator may have written it). Scheme, host and port of
every fuzz request come only from the configured, scope-checked target. From the
spec this module takes a path and nothing else:

1. choose a server: the first whose host is the target host (case-insensitive),
   else the first server; a Swagger 2 document uses ``basePath`` and ignores
   ``servers``, an OpenAPI 3 document ignores ``basePath``;
2. put in the server variables' defaults (a bad default refuses the path);
3. parse the server URL and take only its path (host, port, userinfo, query and
   fragment are dropped);
4. percent-decode ONCE, resolve ``.``, ``..`` and empty segments, then validate
   the result against an allowlist (D-26). The checked result is what is sent.
   schemathesis unquotes the joined URL again, so a checked path holds no percent
   sign, and a double-encoded value such as ``%252e%252e`` is refused.

Anything refused gives the root path plus a fixed reason phrase. Reasons never
repeat spec text, so they are safe to print in the consent prompt.

Standard library only; no network, no logging.
"""
from __future__ import annotations

import re
from typing import Any, Optional, Tuple
from urllib.parse import unquote, urlsplit

#: Longest path (after decoding and resolving) that is used.
MAX_BASE_PATH_LENGTH: int = 512
#: Longest raw spec text looked at (server URL or a variable default).
_MAX_RAW_LENGTH: int = 2048
_MAX_DEFAULT_LENGTH: int = 128

# RFC 3986 unreserved + sub-delims + ':' and '@' (pchar without '%'), per segment.
_SEGMENT_OK = re.compile(r"[A-Za-z0-9\-._~!$&'()*+,;=:@]*\Z")
_DEFAULT_OK = re.compile(r"[A-Za-z0-9\-._~/]*\Z")
_VARIABLE = re.compile(r"\{([^{}]*)\}")

REASON_SPEC_SHAPE = "the spec's server list could not be read, so the root path is used"
REASON_BAD_CHARACTER = (
    "the spec's base path was not used: it holds a character that is not allowed"
)
REASON_TOO_LONG = "the spec's base path was not used: it is too long"
REASON_VARIABLE = (
    "the spec's base path was not used: a server variable has no usable default"
)
REASON_UNPARSABLE = "the spec's base path was not used: the server URL could not be parsed"
REASON_SCHEME = "the spec's base path was not used: the server URL has an unsupported scheme"


class _Refused(Exception):
    """Internal: carries one of the fixed reason phrases."""


def _normalise_host(value: Any) -> str:
    """Lower-case bare host from a hostname, host:port, [v6] or bare v6; '' if unknown."""
    if not isinstance(value, str) or not value or len(value) > _MAX_RAW_LENGTH:
        return ""
    text = value.strip()
    try:
        if text.count(":") > 1 and not text.startswith("["):
            host = text  # bare IPv6 literal
        else:
            host = urlsplit("//" + text).hostname or ""
    except ValueError:
        return ""
    return host.lower()


def _check_raw(text: str) -> None:
    """Refuse control characters, whitespace and non-ASCII before any parsing.

    The standard parser silently removes tab, CR and LF and strips leading
    control characters, so the raw text is checked first.
    """
    if len(text) > _MAX_RAW_LENGTH:
        raise _Refused(REASON_TOO_LONG)
    for ch in text:
        if ord(ch) <= 0x20 or ord(ch) >= 0x7F:
            raise _Refused(REASON_BAD_CHARACTER)


def _expand(url: str, server: dict) -> str:
    """Replace ``{name}`` with the variable's default; refuse a missing or unsafe one."""
    variables = server.get("variables")

    def sub(match: "re.Match[str]") -> str:
        name = match.group(1)
        if not isinstance(variables, dict):
            raise _Refused(REASON_VARIABLE)
        entry = variables.get(name)
        if not isinstance(entry, dict):
            raise _Refused(REASON_VARIABLE)
        default = entry.get("default")
        if isinstance(default, bool) or not isinstance(default, (str, int, float)):
            raise _Refused(REASON_VARIABLE)
        text = str(default)
        if len(text) > _MAX_DEFAULT_LENGTH or not _DEFAULT_OK.match(text):
            raise _Refused(REASON_VARIABLE)
        return text

    return _VARIABLE.sub(sub, url)


def _split(url: str):
    try:
        parts = urlsplit(url)
        parts.hostname  # noqa: B018 - bad IPv6 literals raise here
        parts.port  # noqa: B018 - a bad port raises here
    except ValueError:
        raise _Refused(REASON_UNPARSABLE) from None
    if parts.scheme and parts.scheme.lower() not in ("http", "https"):
        raise _Refused(REASON_SCHEME)
    return parts


def _checked_path(raw_path: str) -> str:
    """Decode once, resolve dot segments, then validate (D-26)."""
    if len(raw_path) > MAX_BASE_PATH_LENGTH * 3:
        raise _Refused(REASON_TOO_LONG)
    try:
        decoded = unquote(raw_path, encoding="utf-8", errors="strict")
    except UnicodeDecodeError:
        raise _Refused(REASON_BAD_CHARACTER) from None
    segments: list = []
    for segment in decoded.split("/"):
        if segment in ("", "."):
            continue
        if segment == "..":
            if segments:
                segments.pop()
            continue
        segments.append(segment)
    for segment in segments:
        if not _SEGMENT_OK.match(segment):
            raise _Refused(REASON_BAD_CHARACTER)
    path = "/" + "/".join(segments) if segments else ""
    if len(path) > MAX_BASE_PATH_LENGTH:
        raise _Refused(REASON_TOO_LONG)
    return path


def _path_of_server_url(url: str, server: dict) -> str:
    _check_raw(url)
    return _checked_path(_split(_expand(url, server)).path)


def _server_host(server: Any) -> str:
    """Expanded host of a server, '' when it cannot be known (never raises)."""
    if not isinstance(server, dict) or not isinstance(server.get("url"), str):
        return ""
    try:
        _check_raw(server["url"])
        return (_split(_expand(server["url"], server)).hostname or "").lower()
    except _Refused:
        return ""


def spec_base_path(spec_dict: Any, target_host: Any) -> Tuple[str, Optional[str]]:
    """Return ``(path, reason)`` for the spec's base path.

    ``path`` is ``""`` or starts with ``/``, has no trailing slash, no percent
    sign, and only allowlisted characters. ``reason`` is None when the path was
    used or the spec names none; otherwise it is a fixed phrase and ``path`` is
    ``""``. Never raises.
    """
    try:
        if not isinstance(spec_dict, dict):
            return "", REASON_SPEC_SHAPE
        swagger = spec_dict.get("swagger")
        if isinstance(swagger, str) and swagger.strip().startswith("2"):
            base = spec_dict.get("basePath")
            if base is None:
                return "", None
            if not isinstance(base, str):
                return "", REASON_SPEC_SHAPE
            _check_raw(base)
            return _checked_path(urlsplit(base).path if "?" in base or "#" in base else base), None

        servers = spec_dict.get("servers")
        if servers is None or servers == []:
            return "", None
        if not isinstance(servers, list):
            return "", REASON_SPEC_SHAPE

        target = _normalise_host(target_host)
        chosen = servers[0]
        if target:
            for server in servers:
                if _server_host(server) == target:
                    chosen = server
                    break
        if not isinstance(chosen, dict) or not isinstance(chosen.get("url"), str):
            return "", REASON_SPEC_SHAPE
        return _path_of_server_url(chosen["url"], chosen), None
    except _Refused as exc:
        return "", str(exc)
    except Exception:  # noqa: BLE001 - untrusted input must never abort the scan
        return "", REASON_UNPARSABLE
