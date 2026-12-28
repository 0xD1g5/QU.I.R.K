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

Phase 278 SPEC-05 (D-01, D-28, D-41): ``spec_servers`` is the one place that reads
a server's scheme, host and port for the OpenAPI scanner rows. It looks at scheme
and authority only, never at the path, never keeps userinfo, and never stores raw
spec text as a host. The fuzzer still takes only the path from the spec.

Standard library (plus ``quirk.util.hosts``) only; no network, no logging.
"""
from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from typing import Any, List, Optional, Tuple
from urllib.parse import unquote, urlsplit

from quirk.util.hosts import is_loopback_host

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


def _is_swagger2(value: Any) -> bool:
    """True for the ``swagger`` value of a Swagger 2 document.

    A string starting with ``2``, or a number equal to 2: unquoted ``swagger: 2.0`` is a
    float in YAML. A bool is not a version.
    """
    if isinstance(value, bool):
        return False
    if isinstance(value, str):
        return value.strip().startswith("2")
    return isinstance(value, (int, float)) and value == 2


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


def _expand(url: str, server: dict, allowed: "re.Pattern[str]" = _DEFAULT_OK) -> str:
    """Replace ``{name}`` with the variable's default; refuse a missing or unsafe one.

    ``allowed`` is the pattern a default must match: the base path keeps the strict
    default, an authority allows ``:`` and brackets (278-02 D-41).
    """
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
        try:
            text = str(default)
        except ValueError:  # an integer too large to write out
            raise _Refused(REASON_VARIABLE) from None
        if len(text) > _MAX_DEFAULT_LENGTH or not allowed.match(text):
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
        if _is_swagger2(spec_dict.get("swagger")):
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



# ---------------------------------------------------------------------------
# Phase 278 SPEC-05: scheme, host and port of every declared server
# ---------------------------------------------------------------------------

#: Host stored when an http server's host cannot be resolved (D-41); also what the
#: scanner has always written when a spec names no server.
PLACEHOLDER_HOST = "unknown"
FLAG_HOST = "host"
FLAG_PORT = "port"

_MAX_AUTHORITY_LENGTH = 512
#: Only scheme and authority are read. At most this many significant characters (not counting
#: leading whitespace or tab, CR and LF) of a server URL are collected, and the scan of the
#: original is itself bounded; a host is never taken from text cut inside its authority.
_MAX_SERVER_URL = 4096
_MAX_LEADING_SKIP = 65536
_MAX_URL_SCAN = 262144
_SCAN_CHUNK = 4096
_LEADING = re.compile(r"[\x00-\x20]*")
_DROP = {9: None, 10: None, 13: None}
_MAX_HOST_LENGTH = 253
_AUTH_DEFAULT_OK = re.compile(r"[A-Za-z0-9\-._~:\[\]]*\Z")
_HOST_LABEL = re.compile(r"[a-z0-9_]([a-z0-9_-]*[a-z0-9_])?\Z")
_SCHEME = re.compile(r"([A-Za-z][A-Za-z0-9+.\-]*):")
_DEFAULT_PORTS = {"http": 80, "https": 443}
_LEADING_VARIABLE = re.compile(r"\{([^{}]*)\}:")
_SCHEME_DEFAULT_OK = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]{0,15}\Z")
_NOT_AUTHORITY = re.compile(r"[/?#\\\s{}]")


@dataclass(frozen=True)
class SpecServer:
    """One declared http or https server.

    ``host`` has no port, userinfo or brackets, is lower case and bounded, or is
    ``PLACEHOLDER_HOST``. ``flags`` holds ``"host"`` when the spec did not state a
    usable host and ``"port"`` when its declared port was not a valid port (then
    the scheme's default is in ``port``).
    """

    scheme: str
    host: str
    port: int
    flags: Tuple[str, ...] = ()


def _significant_prefix(url: str) -> Tuple[str, bool]:
    """The first ``_MAX_SERVER_URL`` significant characters of ``url`` and whether more was left.

    Leading whitespace and control characters, and tab, CR and LF anywhere, are not
    significant (the standard parser removes them). The scan of the original is bounded:
    when the bound is reached before the limit is, the text was cut as well. A leading run
    longer than ``_MAX_LEADING_SKIP`` gives no text at all.
    """
    length = len(url)
    start = _LEADING.match(url, 0, _MAX_LEADING_SKIP).end()
    if start >= _MAX_LEADING_SKIP and length > start:
        return "", True
    pos, have, parts = start, 0, []
    while pos < length and have <= _MAX_SERVER_URL and pos - start < _MAX_URL_SCAN:
        chunk = url[pos:pos + _SCAN_CHUNK]
        pos += len(chunk)
        chunk = chunk.translate(_DROP)
        parts.append(chunk)
        have += len(chunk)
    text = "".join(parts)
    return text[:_MAX_SERVER_URL], have > _MAX_SERVER_URL or pos < length


def _cut_authority(rest: str) -> Optional[str]:
    """Text after ``//`` up to the first ``/``, ``?`` or ``#`` outside braces; None if too long."""
    depth = 0
    for index, ch in enumerate(rest):
        if index > _MAX_AUTHORITY_LENGTH:
            return None
        if ch == "{":
            depth += 1
        elif ch == "}" and depth:
            depth -= 1
        elif depth == 0 and ch in "/?#":
            return rest[:index]
    return rest


def _end_at_backslash(authority: str) -> Optional[str]:
    """The authority up to a backslash, as browsers read it (D-52); None when ambiguous.

    A backslash followed by an ``@`` inside the authority (the text before the next
    ``/``, ``?`` or ``#``) makes clients disagree about the host, so no reading is
    chosen and nothing of the text is kept (D-54). ``authority`` is already cut at
    ``/``, ``?`` and ``#`` outside braces.
    """
    index = authority.find("\\")
    if index < 0:
        return authority
    if "@" in authority[index:]:
        return None
    return authority[:index]


def _resolve_host(raw: Optional[str]) -> Optional[str]:
    """A bare lower-case host name or IP literal, or None when it is no host."""
    if not raw:
        return None
    host = raw.strip().lower()
    if ":" in host:
        try:
            ip = ipaddress.ip_address(host.split("%", 1)[0])
        except ValueError:
            return None
        return str(ip) if ip.version == 6 else None
    host = host.rstrip(".")
    if not host:
        return None
    if not host.isascii():
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError:
            return None
    if len(host) > _MAX_HOST_LENGTH:
        return None
    for label in host.split("."):
        if len(label) > 63 or not _HOST_LABEL.match(label):
            return None
    return host


def parse_authority(text: Any) -> Tuple[Optional[str], Optional[int], bool]:
    """Host, declared port and a bad-port flag from ``[userinfo@]host[:port]``.

    Userinfo is discarded. ``host`` is None when none can be resolved; ``port`` is
    None when no valid port is declared; the flag is True when a port was written
    but is not a valid port. Never raises. Also the reader's way into the host
    column of rows stored by older versions (278-02 D-03).
    """
    if not isinstance(text, str) or len(text) > _MAX_AUTHORITY_LENGTH:
        return None, None, False
    boundary = re.search(r"[/?#]", text)
    authority = text[: boundary.start()] if boundary else text
    cut = _end_at_backslash(authority)
    if cut is None:  # D-54: ambiguous, nothing is read from it
        return None, None, False
    text = cut if "\\" in authority else text
    hostport = text.rpartition("@")[2].strip()
    if _NOT_AUTHORITY.search(hostport):  # raw URL text, not an authority
        return None, None, False
    try:
        parts = urlsplit("//" + hostport)
        raw_host = parts.hostname
    except ValueError:
        return None, None, False
    port: Optional[int] = None
    bad = False
    try:
        port = parts.port
    except ValueError:
        bad = True
    if port == 0:
        port, bad = None, True
    return _resolve_host(raw_host), port, bad


def _scheme_default(name: str, server: dict) -> Optional[str]:
    """The default of the server variable ``name`` when it is usable as a scheme, else None."""
    variables = server.get("variables")
    entry = variables.get(name) if isinstance(variables, dict) else None
    default = entry.get("default") if isinstance(entry, dict) else None
    if isinstance(default, str) and _SCHEME_DEFAULT_OK.match(default):
        return default
    return None


def _server_record(url: Any, server: dict, lead: str = "") -> Optional[SpecServer]:
    """The scheme, host and port of one server URL (``lead`` is trusted text put in front of it).

    A URL longer than what is read is cut, and a host is never taken from a cut
    authority: when none of ``/``, ``?`` or ``#`` ends the authority inside the kept text
    (a backslash does not count: what follows it may be a login), the server is kept under
    the placeholder host with the host flag.
    """
    if not isinstance(url, str):
        return None
    text, cut = _significant_prefix(url)
    if lead:
        text = lead + (text if cut else text.rstrip())
    variable = _LEADING_VARIABLE.match(text)
    if variable:  # ``{scheme}://host``: the scheme is the variable's default
        default = _scheme_default(variable.group(1), server)
        if default is None:
            return None
        text = default + text[variable.end() - 1:]
    match = _SCHEME.match(text)
    if not match:
        return None
    scheme = match.group(1).lower()
    if scheme not in _DEFAULT_PORTS:
        return None
    rest = text[match.end():]
    flags = set()
    host: Optional[str] = None
    port: Optional[int] = None
    authority = _cut_authority(rest[2:]) if rest.startswith("//") else ""
    if authority and cut and len(authority) == len(rest) - 2:
        authority = ""  # the end of the authority was cut off: no host is read from it
    if authority:
        authority = _end_at_backslash(authority)
        if authority is None:  # D-54: the host is not known; keep the default port
            authority = ""
    if authority:
        try:
            hostport = _expand(authority.rpartition("@")[2], server, _AUTH_DEFAULT_OK)
        except _Refused:
            hostport = ""
        if hostport:
            host, port, bad_port = parse_authority(hostport)
            if bad_port:
                flags.add(FLAG_PORT)
    if host is None:
        host = PLACEHOLDER_HOST
        flags.add(FLAG_HOST)
    return SpecServer(
        scheme=scheme,
        host=host,
        port=port if port is not None else _DEFAULT_PORTS[scheme],
        flags=tuple(sorted(flags)),
    )


def spec_servers(spec_dict: Any) -> List[SpecServer]:
    """Every declared http or https server of the document, in document order.

    OpenAPI 3: one record per ``servers`` entry. Swagger 2: one record per entry of
    ``schemes`` built from the top-level ``host`` (absent or empty ``schemes`` or
    ``host`` give no record, never a guess); a ``servers`` list on such a document
    is still read, because the scanner raised rows for it before. Entries that are
    relative, have another scheme or are not objects give no record. Only scheme
    and authority are read (D-41): a bad path never removes a server. Never raises.
    """
    records: List[SpecServer] = []
    if not isinstance(spec_dict, dict):
        return records
    try:
        if _is_swagger2(spec_dict.get("swagger")):
            host = spec_dict.get("host")
            schemes = spec_dict.get("schemes")
            if isinstance(host, str) and host and not host.isspace() and isinstance(schemes, list):
                for scheme in schemes:
                    if isinstance(scheme, str) and len(scheme) < 32 and scheme.strip().lower() in _DEFAULT_PORTS:
                        rec = _server_record(host, {}, lead=f"{scheme.strip().lower()}://")
                        if rec is not None:
                            records.append(rec)
        servers = spec_dict.get("servers")
        if isinstance(servers, list):
            for server in servers:
                if not isinstance(server, dict):
                    continue
                try:
                    rec = _server_record(server.get("url"), server)
                except Exception:  # noqa: BLE001 - untrusted input must never abort the scan
                    rec = None
                if rec is not None:
                    records.append(rec)
    except Exception:  # noqa: BLE001
        return records
    return records


def is_spec_loopback(host: Any) -> bool:
    """True for a host only the local machine can reach (D-07, D-34).

    ``quirk.util.hosts.is_loopback_host`` plus ``*.localhost``, trailing dot ignored.
    """
    if not isinstance(host, str):
        return False
    text = host.strip().lower().rstrip(".")
    if text.endswith(".localhost") and len(text) > len(".localhost"):
        return True
    return is_loopback_host(text)
