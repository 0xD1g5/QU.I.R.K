"""The one writer format and the one reader of OPENAPI rows (Phase 278 SPEC-05).

An OPENAPI row is a statement made by a document, not an observation of a port.
Three kinds exist, all ``protocol == "OPENAPI"``:

* ``security_scheme:<name>`` (INFO), one per declared scheme;
* ``plaintext_server`` (HIGH, INFO on loopback), one per distinct (host, port) of
  the http servers the spec declares. ``tls_enum_notes`` may carry
  ``openapi_server:{"flags":["host","port"]}`` when the spec did not state a usable
  host or a valid port;
* ``unauthenticated_operations`` (MEDIUM), ONE per spec: ``tls_enum_notes`` holds
  ``openapi_operations:{"total":N,"operations":[...],"omitted":M}`` with at most
  ``MAX_LISTED_OPERATIONS`` sanitised ``METHOD path`` strings.

Rows written by older versions put ``host:port`` (and even ``user:pw@host``) in the
host column, port 80 on every plaintext row, and one ``unauthenticated_endpoint:``
row per operation. ``read_openapi_rows`` reads old and new rows into the same
facts (D-03); nothing stored is rewritten and no row is mutated.

This module imports no scanner and no optional package, so every deriver, evaluator
and report can use it without the ``[api]`` extra.
"""
from __future__ import annotations

import ipaddress
import json
from dataclasses import dataclass, field
from typing import Any, Iterable, List, Optional, Sequence, Tuple

from quirk.scanner.spec_base_path import (
    FLAG_HOST,
    FLAG_PORT,
    PLACEHOLDER_HOST,
    SpecServer,
    is_spec_loopback,
    parse_authority,
)

__all__ = [
    "FLAG_HOST",
    "FLAG_PORT",
    "MAX_BEARER_FORMAT",
    "MAX_LISTED_OPERATIONS",
    "MAX_PLAINTEXT_SERVERS",
    "MAX_SECURITY_SCHEMES",
    "MAX_OPERATION_TEXT",
    "MAX_SCHEME_NAME",
    "NOTES_OPERATIONS_PREFIX",
    "NOTES_SERVER_PREFIX",
    "OpenApiFacts",
    "OperationsFact",
    "PLACEHOLDER_HOST",
    "PlaintextFact",
    "SERVICE_PLAINTEXT_SERVER",
    "SERVICE_SECURITY_SCHEME_PREFIX",
    "SERVICE_UNAUTHENTICATED_ENDPOINT_PREFIX",
    "SERVICE_UNAUTHENTICATED_OPERATIONS",
    "clean_text",
    "display_host",
    "display_hosts",
    "is_spec_loopback",
    "operations_note",
    "primary_server",
    "read_openapi_rows",
    "host_without_port",
    "scan_identity",
    "server_note",
    "source_label",
]

SERVICE_PLAINTEXT_SERVER = "plaintext_server"
SERVICE_UNAUTHENTICATED_OPERATIONS = "unauthenticated_operations"
#: Written by versions before 278: one row per operation. Read, never written.
SERVICE_UNAUTHENTICATED_ENDPOINT_PREFIX = "unauthenticated_endpoint:"
SERVICE_SECURITY_SCHEME_PREFIX = "security_scheme:"

NOTES_SERVER_PREFIX = "openapi_server:"
NOTES_OPERATIONS_PREFIX = "openapi_operations:"

MAX_LISTED_OPERATIONS = 20
MAX_OPERATION_TEXT = 200
MAX_SCHEME_NAME = 100
#: ``cert_pubkey_alg`` is String(64).
MAX_BEARER_FORMAT = 64
#: Rows written per spec for plaintext servers and for security schemes.
MAX_PLAINTEXT_SERVERS = 200
MAX_SECURITY_SCHEMES = 200


# ---------------------------------------------------------------------------
# text safety
# ---------------------------------------------------------------------------

def clean_text(value: Any, limit: int) -> str:
    """Printable, bounded text: control characters become a space, ``|`` becomes ``/``."""
    try:
        # Cut first: each character maps to exactly one, so the result is the same
        # and nothing past the limit is looked at.
        text = str(value)[:limit]
    except Exception:  # noqa: BLE001
        return ""
    text = "".join(ch if ch.isprintable() else " " for ch in text)
    return text.replace("|", "/")


# ---------------------------------------------------------------------------
# writer side
# ---------------------------------------------------------------------------

def primary_server(servers: Sequence[SpecServer]) -> Optional[SpecServer]:
    """The API's server (D-02, D-52): the first resolved server that is not loopback,
    else the first resolved, else the first at all."""
    resolved = [s for s in servers if FLAG_HOST not in s.flags]
    for server in resolved:
        if not is_spec_loopback(server.host):
            return server
    if resolved:
        return resolved[0]
    return servers[0] if servers else None


def operations_note(total: int, operations: Sequence[Any]) -> str:
    """``tls_enum_notes`` text for the one unauthenticated-operations row.

    ``total`` is the count of all operations; ``operations`` is the bounded list the
    writer kept (D-53), cut again here to the row's limits.
    """
    listed = [clean_text(op, MAX_OPERATION_TEXT) for op in operations[:MAX_LISTED_OPERATIONS]]
    payload = {"total": total, "operations": listed, "omitted": total - len(listed)}
    return NOTES_OPERATIONS_PREFIX + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def server_note(flags: Iterable[str], omitted: int = 0) -> Optional[str]:
    """``tls_enum_notes`` text for a plaintext row whose host or port the spec did not state.

    ``omitted`` is the number of further http servers the spec declares that were not
    written as rows (``MAX_PLAINTEXT_SERVERS``); it is carried on one row.
    """
    wanted = sorted({f for f in flags if f in (FLAG_HOST, FLAG_PORT)})
    payload: dict = {}
    if wanted:
        payload["flags"] = wanted
    if omitted > 0:
        payload["omitted"] = int(omitted)
    if not payload:
        return None
    return NOTES_SERVER_PREFIX + json.dumps(payload, separators=(",", ":"))


# ---------------------------------------------------------------------------
# reader side
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PlaintextFact:
    """A plaintext http server the spec declares, one per (scan, host, port)."""

    host: str
    port: int
    loopback: bool
    host_unresolved: bool
    port_invalid: bool
    scan_key: Optional[str]
    source: Any = field(default=None, compare=False)
    scan_kind: Optional[str] = None
    #: further http servers the spec declares that were not written as rows
    omitted_servers: int = 0


@dataclass(frozen=True)
class OperationsFact:
    """The operations a spec leaves unauthenticated. ``total`` is None when unknown."""

    host: str
    port: int
    total: Optional[int]
    operations: Tuple[str, ...]
    omitted: Optional[int]
    host_unresolved: bool
    scan_key: Optional[str]
    source: Any = field(default=None, compare=False)
    scan_kind: Optional[str] = None


@dataclass(frozen=True)
class OpenApiFacts:
    plaintext: Tuple[PlaintextFact, ...]
    operations: Tuple[OperationsFact, ...]


def _get(row: Any, name: str) -> Any:
    if isinstance(row, dict):
        return row.get(name)
    return getattr(row, name, None)


def scan_identity(row: Any) -> Optional[Tuple[str, str]]:
    """``("run", scan_run_id)``, else ``("push", push_payload_id)``, else None (D-44).

    The tag keeps a scan run id and a pushed payload id that happen to be equal
    strings apart; a row with neither identifies no scan.
    """
    for kind, name in (("run", "scan_run_id"), ("push", "push_payload_id")):
        value = _get(row, name)
        if value is not None and str(value).strip():
            return (kind, str(value))
    return None


def _scan_key(row: Any) -> Optional[Tuple[str, str]]:
    return scan_identity(row)


def _row_port(row: Any, default: int) -> int:
    port = _get(row, "port")
    if isinstance(port, bool) or not isinstance(port, int) or not 0 < port < 65536:
        return default
    return port


def _notes(row: Any, prefix: str) -> Optional[dict]:
    """The JSON object after ``prefix`` in ``tls_enum_notes``; None when absent or broken."""
    text = _get(row, "tls_enum_notes")
    if not isinstance(text, str) or not text.startswith(prefix):
        return None
    try:
        data = json.loads(text[len(prefix):])
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _bare_ipv6(value: Any) -> Optional[str]:
    if not isinstance(value, str) or ":" not in value or len(value) > 64:
        return None
    try:
        ip = ipaddress.ip_address(value.strip().split("%", 1)[0])
    except ValueError:
        return None
    return str(ip) if ip.version == 6 else None


def _normalised_host(row: Any, default_port: int) -> Tuple[str, int, bool, bool]:
    """(host, port, host_unresolved, port_invalid) from the stored host and port columns.

    Handles ``host:port``, ``[v6]:port`` and ``user@host`` in the host column of
    older rows; a port declared in the host text wins over the stored 80 or 443.
    """
    stored = _get(row, "host")
    bare = _bare_ipv6(stored)
    if bare is not None:  # a row written now holds an IPv6 literal without brackets
        return bare, _row_port(row, default_port), False, False
    host, declared, bad_port = parse_authority(stored if isinstance(stored, str) else "")
    unresolved = host is None or host == PLACEHOLDER_HOST
    port = declared if declared is not None else _row_port(row, default_port)
    return (PLACEHOLDER_HOST if unresolved else host), port, unresolved, bad_port


def display_host(host: Any, protocol: Any = "OPENAPI") -> Any:
    """The host of a row as a surface may print it (Phase 278 D-51).

    Rows stored by older versions may hold ``user:pw@host`` in the host column of an
    OPENAPI row. Only OPENAPI rows are touched: any other protocol, a non-string host and a
    host with no userinfo or backslash come back unchanged. Otherwise the text is read with
    the shared authority parser: userinfo is dropped, a port written in the host text is
    kept, and an ambiguous or unusable authority becomes the placeholder host. Nothing
    stored is rewritten.
    """
    if protocol != "OPENAPI" or not isinstance(host, str) or ("@" not in host and "\\" not in host):
        return host
    name, port, _bad = parse_authority(host)
    if name is None or name == PLACEHOLDER_HOST:
        return PLACEHOLDER_HOST
    shown = f"[{name}]" if ":" in name else name
    return f"{shown}:{port}" if port is not None else shown


def _is_clean_openapi_row(row: Any) -> bool:
    return (
        _get(row, "protocol") == "OPENAPI"
        and isinstance(_get(row, "host"), str)
        and not _get(row, "scan_error")
        and not _get(row, "scan_error_category")
    )


def host_without_port(row: Any) -> Any:
    """The host of a row as a surface may print it, without a port (D-03, D-51).

    An OPENAPI row that is not an error row is read with the shared authority parser, so
    a row stored by an older version (``host:port``, ``user:pw@host``) and a current row
    give the same name. Every other row keeps what ``display_host`` gives.
    """
    if not _is_clean_openapi_row(row):
        return display_host(_get(row, "host"), _get(row, "protocol"))
    return _normalised_host(row, 443)[0]


def source_label(row: Any) -> str:
    """``host:port`` of one row for a list of sources (CBOM ``source_systems``).

    An OPENAPI row that is not an error row is read with the shared authority parser:
    no userinfo, the port written in an old host text wins over the stored port (so it
    is never written twice) and an IPv6 literal is bracketed. Every other row is
    ``host:port`` as stored.
    """
    host, port = _get(row, "host"), _get(row, "port")
    if not _is_clean_openapi_row(row):
        return f"{display_host(host, _get(row, 'protocol'))}:{port}"
    name, shown_port, _unresolved, _bad = _normalised_host(row, 443)
    return f"[{name}]:{shown_port}" if ":" in name else f"{name}:{shown_port}"


class _DisplayRow:
    """A read-only view of an endpoint row whose host is the display host (templates take it as the row)."""

    __slots__ = ("_row", "host")

    def __init__(self, row: Any, host: Any) -> None:
        self._row = row
        self.host = host

    def __getattr__(self, name: str) -> Any:
        return getattr(self._row, name)


def display_hosts(endpoints: Iterable[Any]) -> List[Any]:
    """The same rows, in order, with every OPENAPI row's host made printable (D-51).

    A row that needs no change is passed through as itself; one that does is wrapped in a
    read-only view, so the stored row and the caller's list are never mutated.
    """
    out: List[Any] = []
    for row in endpoints:
        host = _get(row, "host")
        shown = display_host(host, _get(row, "protocol"))
        if shown == host:
            out.append(row)
        elif isinstance(row, dict):
            out.append({**row, "host": shown})
        else:
            out.append(_DisplayRow(row, shown))
    return out


def _ordered(rows: Iterable[Any]) -> List[Any]:
    listed = list(rows)
    return sorted(listed, key=lambda r: (_get(r, "id") is None, _get(r, "id") or 0))


def _ints(value: Any) -> Optional[int]:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def read_openapi_rows(endpoints: Iterable[Any]) -> OpenApiFacts:
    """Plaintext and operations facts of every OPENAPI row, old or new.

    ``endpoints`` is any iterable of rows (ORM rows, ``CryptoEndpoint`` objects or
    dicts); rows of other protocols and rows with a ``scan_error`` are ignored.
    Plaintext rows of one scan, host and port become one fact. Operations of one
    scan, host and port become one fact: a new row is read from its note, old
    ``unauthenticated_endpoint:`` rows are counted in row-id order, so the result
    never depends on query order. A broken record gives a fact with ``total`` None,
    never an exception and never a lost finding. Each fact carries ``scan_key``
    (``scan_run_id``, else ``push_payload_id``, else None; D-44); facts of different
    keys are kept apart. No row is changed.
    """
    plaintext: dict = {}
    operations: dict = {}
    for row in _ordered(endpoints):
        try:
            if str(_get(row, "protocol") or "").upper() != "OPENAPI":
                continue
            if _get(row, "scan_error") or _get(row, "scan_error_category"):
                continue
            detail = _get(row, "service_detail")
            if not isinstance(detail, str):
                continue
            key = _scan_key(row)
            if detail == SERVICE_PLAINTEXT_SERVER:
                _read_plaintext(row, key, plaintext)
            elif detail == SERVICE_UNAUTHENTICATED_OPERATIONS:
                _read_new_operations(row, key, operations)
            elif detail.startswith(SERVICE_UNAUTHENTICATED_ENDPOINT_PREFIX):
                _read_old_operation(row, key, detail, operations)
        except Exception:  # noqa: BLE001 - a broken row must not drop the others
            continue
    return OpenApiFacts(
        plaintext=tuple(plaintext.values()),
        operations=tuple(_finish_operations(entry) for entry in operations.values()),
    )


def _read_plaintext(row: Any, key: Optional[Tuple[str, str]], found: dict) -> None:
    host, port, unresolved, bad_port = _normalised_host(row, 80)
    note = _notes(row, NOTES_SERVER_PREFIX) or {}
    flags = note.get("flags")
    flags = flags if isinstance(flags, list) else []
    omitted = _ints(note.get("omitted")) or 0
    unresolved = unresolved or FLAG_HOST in flags
    bad_port = bad_port or FLAG_PORT in flags
    slot = (key, host, port)
    previous = found.get(slot)
    if previous is not None:
        unresolved = unresolved or previous.host_unresolved
        bad_port = bad_port or previous.port_invalid
        omitted = max(omitted, previous.omitted_servers)
    found[slot] = PlaintextFact(
        host=host,
        port=port,
        loopback=is_spec_loopback(host),
        host_unresolved=unresolved,
        port_invalid=bad_port,
        scan_key=key[1] if key else None,
        scan_kind=key[0] if key else None,
        source=previous.source if previous is not None else row,
        omitted_servers=omitted,
    )


def _read_new_operations(row: Any, key: Optional[Tuple[str, str]], found: dict) -> None:
    host, port, unresolved, _bad = _normalised_host(row, 443)
    note = _notes(row, NOTES_OPERATIONS_PREFIX)
    total: Optional[int] = None
    listed: Tuple[str, ...] = ()
    omitted: Optional[int] = None
    if note is not None:
        total = _ints(note.get("total"))
        raw = note.get("operations")
        if isinstance(raw, list):
            listed = tuple(
                clean_text(op, MAX_OPERATION_TEXT) for op in raw[:MAX_LISTED_OPERATIONS] if isinstance(op, str)
            )
        omitted = _ints(note.get("omitted"))
        if omitted is None and total is not None:
            omitted = max(0, total - len(listed))
    # One new row is one spec: never merged with a neighbour, whatever the key.
    found[("new", id(row), key, host, port)] = {
        "host": host, "port": port, "total": total, "ops": list(listed), "omitted": omitted,
        "unresolved": unresolved, "key": key, "source": row, "old": False,
    }


def _read_old_operation(row: Any, key: Optional[Tuple[str, str]], detail: str, found: dict) -> None:
    host, port, unresolved, _bad = _normalised_host(row, 443)
    slot = ("old", key, host, port)
    entry = found.get(slot)
    if entry is None:
        entry = found[slot] = {
            "host": host, "port": port, "total": 0, "ops": [], "omitted": 0,
            "unresolved": unresolved, "key": key, "source": row, "old": True,
        }
    entry["total"] += 1
    if len(entry["ops"]) < MAX_LISTED_OPERATIONS:
        start = len(SERVICE_UNAUTHENTICATED_ENDPOINT_PREFIX)
        entry["ops"].append(clean_text(detail[start:start + MAX_OPERATION_TEXT], MAX_OPERATION_TEXT))


def _finish_operations(entry: dict) -> OperationsFact:
    omitted = entry["omitted"]
    if entry["old"]:
        omitted = entry["total"] - len(entry["ops"])
    return OperationsFact(
        host=entry["host"],
        port=entry["port"],
        total=entry["total"],
        operations=tuple(entry["ops"]),
        omitted=omitted,
        host_unresolved=entry["unresolved"],
        scan_key=entry["key"][1] if entry["key"] else None,
        source=entry["source"],
        scan_kind=entry["key"][0] if entry["key"] else None,
    )
