"""OpenAPI/Swagger spec scanner — Phase 94 SPEC-01/02/03.

Parses a local or scope-gated-URL OpenAPI spec for crypto posture:
  - Security schemes (type, algorithm, bearerFormat)
  - Plaintext http:// server declarations
  - Unauthenticated endpoints (paths with no security requirement)

All findings surface as CryptoEndpoint(protocol="OPENAPI") rows — no new
findings surface or table introduced.

SSRF hardening (T-94-05):
  _assert_no_external_refs() pre-scans ALL $ref values and raises SpecParsingError
  on any ref not starting with '#' — BEFORE calling openapi_spec_validator.validate().
  This is CRITICAL because validate() follows external $refs via urllib (confirmed
  live: 169.254.169.254 TCP connection on validate() call). Subclassing the resolver
  does NOT block it.

DoS hardening (T-94-07):
  MAX_SPEC_BYTES = 10 MB gate applied BEFORE yaml.safe_load on both file and URL paths.

Graceful degradation (Pitfall 4):
  OPENAPI_AVAILABLE = False when [api] extras not installed → returns a single
  CryptoEndpoint(scan_error_category="missing_extra") without raising.
"""
from __future__ import annotations

import logging
import re
import threading
import time
import zlib
import os
from datetime import datetime, timezone
from typing import Any, List, Optional

import yaml

try:
    from openapi_spec_validator import validate as _oas_validate
    OPENAPI_AVAILABLE = True
except ImportError:
    _oas_validate = None  # type: ignore[assignment]
    OPENAPI_AVAILABLE = False

from quirk.models import CryptoEndpoint
from quirk.scanner.spec_base_path import PLACEHOLDER_HOST, spec_servers
from quirk.scanner.target_outcome import (
    OUTCOME_ANSWERED,
    OUTCOME_UNREACHABLE,
    TargetOutcomeContractError,
    outcome_for_url_guard,
)
from quirk.util.openapi_rows import (
    MAX_BEARER_FORMAT,
    MAX_LISTED_OPERATIONS,
    MAX_OPERATION_TEXT,
    MAX_PLAINTEXT_SERVERS,
    MAX_SCHEME_NAME,
    MAX_SECURITY_SCHEMES,
    SERVICE_PLAINTEXT_SERVER,
    SERVICE_SECURITY_SCHEME_PREFIX,
    SERVICE_UNAUTHENTICATED_OPERATIONS,
    clean_text,
    is_spec_loopback,
    operations_note,
    primary_server,
    server_note,
)
from quirk.util.outbound_fetch import OutboundFetchRejected, fetch_validated
from quirk.util.safe_exc import safe_str
from quirk.util.url_allowlist import _redact_url_preview, validate_external_url

logger = logging.getLogger(__name__)

# A validator keyword ("type", "required", ...) that is safe to log (D-53).
_PLAIN_KEYWORD = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,30}")
_REF_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]{0,15}(?=:)")

# Hard limit: reject specs over 10 MB before parse (SPEC-03 DoS guard, T-94-07).
MAX_SPEC_BYTES = 10 * 1024 * 1024  # 10 MB
# Longest time one spec download may take in total.
SPEC_FETCH_SECONDS = 60.0

# Hard limits on the document's size once YAML aliases are expanded, measured on the composed
# node graph BEFORE any Python object is built from it. A document without aliases that passes
# the 10 MB input limit has at most MAX_SPEC_BYTES / 2 nodes (two bytes per node at the least)
# and at most MAX_SPEC_BYTES scalar characters, so neither limit can refuse it; a real
# specification with aliases is far below both.
MAX_SPEC_EXPANDED_NODES = 10_000_000
MAX_SPEC_EXPANDED_CHARS = 50_000_000

#: Stands for a ``$ref`` value that is not text. It never starts with ``#``, so it is external.
_NON_TEXT_REF = "<not text>"


class SpecParsingError(Exception):
    """Raised for SSRF attempts, oversized specs, out-of-scope URLs, or parse failures.

    Messages must not contain the raw URL/ref value — use _redact_url_preview() instead.
    """


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _collect_refs(obj: Any, refs: Optional[list] = None) -> list:
    """Collect all $ref string values from a parsed spec dict.

    Only values under the "$ref" key are collected — other keys are traversed
    but their values are not added to the ref list.

    Iterative, and each container is visited once (by identity), so a YAML
    alias graph cannot make the walk exponential and a cyclic alias cannot
    recurse forever (Phase 250 CR-01).
    """
    if refs is None:
        refs = []
    seen: set = set()
    stack = [obj]
    while stack:
        cur = stack.pop()
        if not isinstance(cur, (dict, list)):
            continue
        if id(cur) in seen:
            continue
        seen.add(id(cur))
        if isinstance(cur, dict):
            ref = cur.get("$ref")
            if ref is not None:
                # Never convert a value to text: an alias can stand for a very large
                # structure. A $ref that is not text is external (refused) like any other.
                refs.append(ref if isinstance(ref, str) else _NON_TEXT_REF)
            stack.extend(reversed(list(cur.values())))
        else:
            stack.extend(reversed(cur))
    return refs


def _assert_no_external_refs(spec_dict: dict) -> None:
    """Raise SpecParsingError if any $ref is external (not starting with '#').

    CRITICAL: This MUST be called BEFORE openapi_spec_validator.validate() to
    prevent SSRF. The validator follows external $refs via urllib during
    validation — confirmed live in openapi-spec-validator 0.9.0 / jsonschema-path 0.5.0.
    Subclassing the resolver is INSUFFICIENT (RESEARCH Pitfall 2).

    External refs include: http://, https://, ./relative-file, ../parent-file.
    Local (intra-document) refs start with '#' and are safe.

    T-94-05: Messages use _redact_url_preview() — never the raw ref value.
    """
    refs = _collect_refs(spec_dict)
    external = [r for r in refs if not r.startswith("#")]
    if external:
        # No text of the document goes into the message (D-53): only the kind.
        scheme = _REF_SCHEME.match(external[0])
        if external[0] == _NON_TEXT_REF:
            kind = "value that is not text"
        else:
            kind = f"{scheme.group(0).lower()}: URL" if scheme else "relative path"
        raise SpecParsingError(
            f"Spec contains {len(external)} external $ref(s) — blocked to prevent SSRF. "
            f"Only intra-document refs (#/...) are permitted. "
            f"First rejected is a {kind}."
        )


def _node_children(node: Any) -> list:
    if isinstance(node, yaml.SequenceNode):
        return list(node.value)
    if isinstance(node, yaml.MappingNode):
        return [part for pair in node.value for part in pair]
    return []


def _assert_node_graph_bounded(root: Any) -> None:
    """Refuse a composed YAML document whose expanded size is too large, or that refers to itself.

    ``root`` is a node of ``yaml.compose``: every alias is the same node object as its anchor,
    so the graph is small even when its expansion is not. Each distinct node is measured once
    (memoised by identity, iteratively, without building the expansion): the number of nodes
    and the number of scalar characters (keys and values) it stands for, a merge key's value
    counting like any other child. Stops as soon as either passes its limit. A node that
    contains itself is refused: the OpenAPI way to recurse is ``$ref``. The messages hold no
    text of the document.
    """
    if not isinstance(root, (yaml.SequenceNode, yaml.MappingNode)):
        return
    memo: dict = {}
    active = {id(root)}
    stack = [[root, _node_children(root), 0, 1, 0]]  # node, children, next index, nodes, chars
    while stack:
        frame = stack[-1]
        node, children, index = frame[0], frame[1], frame[2]
        if index < len(children):
            frame[2] = index + 1
            child = children[index]
            if isinstance(child, yaml.ScalarNode):
                frame[3] += 1
                frame[4] += len(child.value)
            elif id(child) in memo:
                frame[3] += memo[id(child)][0]
                frame[4] += memo[id(child)][1]
            elif id(child) in active:
                raise SpecParsingError("Spec has a YAML alias that refers to itself — refused to read.")
            else:
                active.add(id(child))
                stack.append([child, _node_children(child), 0, 1, 0])
                continue
        else:
            stack.pop()
            active.discard(id(node))
            memo[id(node)] = (frame[3], frame[4])
            if stack:
                stack[-1][3] += frame[3]
                stack[-1][4] += frame[4]
        top = stack[-1] if stack else frame
        if top[3] > MAX_SPEC_EXPANDED_NODES or top[4] > MAX_SPEC_EXPANDED_CHARS:
            raise SpecParsingError(
                "Spec is too large once YAML aliases are expanded "
                f"(limit {MAX_SPEC_EXPANDED_NODES} nodes or {MAX_SPEC_EXPANDED_CHARS} characters) "
                "— refused to read."
            )


def _load_spec_bytes_from_file(path: str) -> bytes:
    """Read raw bytes from a local file, applying the 10 MB gate BEFORE yaml.safe_load.

    Raises SpecParsingError if file is missing or exceeds MAX_SPEC_BYTES.
    T-94-07: size gate is the first thing checked to prevent decompression bombs.
    """
    if not os.path.isfile(path):
        raise SpecParsingError(f"Spec file not found: {_redact_url_preview(path)!r}")

    # Read exactly MAX_SPEC_BYTES + 1 bytes — if we get more than the limit, reject.
    with open(path, "rb") as fh:
        raw = fh.read(MAX_SPEC_BYTES + 1)
    if len(raw) > MAX_SPEC_BYTES:
        size = os.path.getsize(path)
        raise SpecParsingError(
            f"Spec file exceeds 10 MB limit ({size} bytes) — refused to parse."
        )
    return raw


class _SpecTooLarge(Exception):
    """Internal: the response body passed the size limit while it was being read."""


def _read_bounded(url: str, headers: dict, deadline: float) -> Any:
    """The transfer behind :func:`_get_bounded`. Counts what arrives and what it decodes to."""
    import httpx

    with httpx.stream("GET", url, timeout=15, follow_redirects=False, headers=headers) as resp:
        body = bytearray()
        if resp.is_success:
            encoding = resp.headers.get("content-encoding", "").strip().lower()
            if encoding not in ("", "identity", "gzip"):
                raise httpx.DecodingError("unsupported content encoding")
            gz = zlib.decompressobj(31) if encoding == "gzip" else None
            received = 0
            for data in resp.iter_raw():
                if time.monotonic() > deadline:
                    raise httpx.ReadTimeout("the spec was not received in time")
                received += len(data)
                if received > MAX_SPEC_BYTES:
                    raise _SpecTooLarge()
                if gz is not None:
                    try:  # one byte past the limit is enough to know
                        data = gz.decompress(data, MAX_SPEC_BYTES + 1 - len(body))
                    except zlib.error:
                        raise httpx.DecodingError("invalid gzip body") from None
                body += data
                if len(body) > MAX_SPEC_BYTES:
                    raise _SpecTooLarge()
                if gz is not None and gz.unused_data:
                    raise httpx.DecodingError("data after the end of the gzip body")
            if gz is not None and not gz.eof:
                raise httpx.DecodingError("incomplete gzip body")
        kept = [(k, v) for k, v in resp.headers.items() if k.lower() == "location"]
        return httpx.Response(resp.status_code, headers=kept, content=bytes(body), request=resp.request)


def _get_bounded(url: str, headers: dict) -> Any:
    """One GET without redirects, bounded in size and in total time.

    The body is read only up to ``MAX_SPEC_BYTES``, both as received and as decoded; plain and
    one gzip layer are supported. The transfer runs on a daemon thread that is waited for
    ``SPEC_FETCH_SECONDS``, so a peer that sends slowly in any phase cannot hold the scan.
    Only a 2xx body is read.
    """
    import httpx

    sent = dict(headers)
    sent["Accept-Encoding"] = "gzip, identity"
    outcome: dict = {}
    deadline = time.monotonic() + SPEC_FETCH_SECONDS

    def _run() -> None:
        try:
            outcome["response"] = _read_bounded(url, sent, deadline)
        except BaseException as exc:  # noqa: BLE001 - handed to the caller below
            outcome["error"] = exc

    worker = threading.Thread(target=_run, name="quirk-spec-fetch", daemon=True)
    worker.start()
    worker.join(max(0.0, SPEC_FETCH_SECONDS))
    if "error" in outcome:
        raise outcome["error"]
    if "response" not in outcome:
        raise httpx.ReadTimeout("the spec was not received in time")
    return outcome["response"]


def _fetch_spec_bytes_from_url(
    url: str,
    cfg_targets: list,
    *,
    allow_internal: bool = False,
    outcomes=None,
    outcome_target=None,
) -> bytes:
    """Fetch raw spec bytes from URL — ONLY when within configured scan-target scope.

    Scope gate (SPEC-02): the URL's HOST must match one of cfg_targets (T-94-06).
    cfg_targets are bare FQDNs (e.g. "api.example.com"); a full URL is also accepted
    and reduced to its host. Raises SpecParsingError BEFORE any network request if the
    URL host is out of scope.

    Then validate_external_url() (SSRF guard): blocks metadata IPs always,
    blocks private/loopback unless allow_internal. Raises SpecParsingError on not-ok.

    Finally fetches with httpx, reading the response only up to the 10 MB gate.

    235.3 D-05: when ``outcomes`` is given, the outcome is recorded against
    ``outcome_target`` BEFORE the SpecParsingError is raised (guard refusal ->
    outcome_for_url_guard; non-2xx, oversize or other failure -> unreachable),
    so the caller can classify it. ``answered`` is recorded by
    ``scan_openapi_spec`` only after the spec parses (235.3 review A-CR-02).
    """
    import httpx

    def _rec(kind: str, detail: str = "") -> None:
        if outcomes is not None:
            outcomes.record(outcome_target, kind, detail)

    from urllib.parse import urlparse

    # CR-01 fix: compare the URL HOST against target FQDNs, not a string-prefix of the
    # full URL (a bare FQDN like "api.example.com" never prefix-matches "https://...").
    url_host = (urlparse(url).hostname or "").lower()
    allowed_hosts = {
        (urlparse(t).hostname or t.split("/")[0]).lower().rstrip("/")
        for t in (cfg_targets or [])
    }
    # Scope gate — reject before any network request (SPEC-02, T-94-06)
    if not url_host or url_host not in allowed_hosts:
        _rec(OUTCOME_UNREACHABLE, "spec URL outside configured scan-target scope")
        raise SpecParsingError(
            f"OpenAPI spec URL is outside configured scan-target scope — "
            f"URL fetch is only permitted for URLs whose host is in the targets list: "
            f"{_redact_url_preview(url)!r}"
        )

    # SSRF gate — validate_external_url blocks metadata IPs always; loopback/private
    # only permitted when allow_internal is set (WR-01: thread --allow-internal-targets).
    vr = validate_external_url(url, allow_internal=allow_internal)
    if not vr.ok:
        _rec(*outcome_for_url_guard(vr.reason))
        raise SpecParsingError(
            f"OpenAPI spec URL rejected ({vr.reason}): {vr.redacted_preview!r}"
        )

    def _in_scope(hop_url: str) -> None:
        host = (urlparse(hop_url).hostname or "").lower()
        if not host or host not in allowed_hosts:
            _rec(OUTCOME_UNREACHABLE, "redirect target outside configured scan-target scope")
            raise SpecParsingError(
                f"OpenAPI spec URL is outside configured scan-target scope — "
                f"URL fetch is only permitted for URLs whose host is in the targets list: "
                f"{_redact_url_preview(hop_url)!r}"
            )

    try:
        resp = fetch_validated(
            url,
            fetch=_get_bounded,
            allow_internal=allow_internal,
            extra_check=_in_scope,
        )
        resp.raise_for_status()
        if len(resp.content) > MAX_SPEC_BYTES:
            raise _SpecTooLarge()
    except _SpecTooLarge:
        _rec(OUTCOME_UNREACHABLE, "fetched spec content exceeds 10 MB limit")
        raise SpecParsingError("Fetched spec content exceeds 10 MB limit.") from None
    except (SpecParsingError, TargetOutcomeContractError):
        raise
    except OutboundFetchRejected as exc:
        _rec(*outcome_for_url_guard(exc.reason))
        raise SpecParsingError(
            f"OpenAPI spec URL rejected ({exc.reason}): {exc.preview!r}"
        ) from exc
    except Exception as exc:
        detail = type(exc).__name__
        if isinstance(exc, httpx.HTTPStatusError):
            # 235.3 review A-CR-02: a non-2xx response is not "the target
            # answered" for a single-document phase -- the spec was never
            # read. The OpenAPI connector has no credential option, so a
            # 401/403 is not ``auth_failed`` (D-06: credentials present but
            # rejected); it is recorded unreachable with the status named.
            code = exc.response.status_code
            detail += f" HTTP {code}"
            if code in (401, 403):
                _rec(
                    OUTCOME_UNREACHABLE,
                    f"HTTP {code}: spec URL requires authentication, which the "
                    "OpenAPI connector cannot supply",
                )
            else:
                _rec(OUTCOME_UNREACHABLE, f"HTTP {code}: spec could not be fetched")
        else:
            _rec(OUTCOME_UNREACHABLE, safe_str(exc))
        raise SpecParsingError(
            f"Failed to fetch OpenAPI spec URL ({detail}): {_redact_url_preview(url)!r}"
        ) from exc

    return resp.content


def _parse_spec_dict(raw_bytes: bytes) -> dict:
    """Parse raw YAML/JSON bytes into a spec dict.

    JSON is valid YAML so both formats work. The document is composed first (aliases
    share one node, nothing is expanded), its expanded size is bounded, and only then
    are Python objects built from it. Raises SpecParsingError on parse failure, an
    oversized expansion, a self-referring alias or nesting too deep to read.
    """
    loader = None
    try:
        loader = yaml.SafeLoader(raw_bytes)  # reads the first bytes: bad text fails here
        node = loader.get_single_node()
        if node is not None:
            _assert_node_graph_bounded(node)
            result = loader.construct_document(node)
        else:
            result = None
    except SpecParsingError:
        raise
    except RecursionError:
        raise SpecParsingError("Spec is nested too deeply to read.") from None
    except Exception as exc:
        # The parser echoes the offending lines of the document: say only where (D-53).
        mark = getattr(exc, "problem_mark", None) or getattr(exc, "context_mark", None)
        line, column = getattr(mark, "line", None), getattr(mark, "column", None)
        where = (
            f" at line {line + 1}, column {column + 1}"
            if isinstance(line, int) and isinstance(column, int) else ""
        )
        raise SpecParsingError(
            f"Spec YAML/JSON parse error: {type(exc).__name__}{where}"
        ) from None
    finally:
        if loader is not None:
            loader.dispose()
    if not isinstance(result, dict):
        raise SpecParsingError(
            f"Spec did not parse as a dict (got {type(result).__name__!r})."
        )
    return result


def _validate_spec_lenient(spec_dict: dict) -> None:
    """Run openapi-spec-validator.validate() in lenient mode.

    Per CONTEXT: validate structure but don't block on validation errors.
    A ValidationError produces a warning and we continue (lenient parse-what-we-can).
    RESEARCH Pitfall 7: strict validation breaks on real-world Swagger 2.0 specs.

    MUST be called only AFTER _assert_no_external_refs() (SPEC-03 SSRF guard).
    """
    if not OPENAPI_AVAILABLE or _oas_validate is None:
        return
    try:
        _oas_validate(spec_dict)
    except Exception as exc:
        # Lenient: log warning but continue with raw spec dict
        # The validator echoes parts of the document (a server URL or host with
        # user:pw@ in it): log no text taken from it, only the exception class and
        # a short plain validator keyword (278-03 D-53).
        keyword = getattr(exc, "validator", None)
        keyword = keyword if isinstance(keyword, str) and _PLAIN_KEYWORD.fullmatch(keyword) else ""
        logger.warning(
            "OpenAPI spec structural validation warning (continuing): %s %s",
            type(exc).__name__, keyword,
        )


def _scanned_at() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# Crypto posture extraction
# ---------------------------------------------------------------------------

def extract_crypto_posture(spec_dict: dict) -> List[CryptoEndpoint]:
    """Extract crypto-relevant findings from a parsed OpenAPI or Swagger 2 spec dict.

    Returns CryptoEndpoint rows (protocol="OPENAPI"), in the format that
    ``quirk.util.openapi_rows`` documents and reads:
      - Security scheme declarations -> service_detail "security_scheme:<name>"
        - bearerFormat JWT -> cert_pubkey_alg set to the bearerFormat value
      - Plaintext http:// servers -> service_detail "plaintext_server", one row per
        distinct (host, port), HIGH (INFO on loopback)
      - Unauthenticated operations -> ONE row "unauthenticated_operations", MEDIUM,
        with the total and a bounded list of operations in tls_enum_notes

    Host and port come from ``spec_servers`` (278-02 D-01); userinfo is never stored.
    """
    endpoints: List[CryptoEndpoint] = []
    _now = _scanned_at()

    servers = spec_servers(spec_dict)
    primary = primary_server(servers)
    primary_host = primary.host if primary is not None else PLACEHOLDER_HOST
    primary_port = primary.port if primary is not None else 443

    # ---- Security scheme declarations ----
    components = spec_dict.get("components")
    components = components if isinstance(components, dict) else {}
    security_schemes = components.get("securitySchemes") or {}
    # Swagger 2.0 uses top-level securityDefinitions
    if not security_schemes:
        security_schemes = spec_dict.get("securityDefinitions") or {}
    if not isinstance(security_schemes, dict):
        security_schemes = {}

    scheme_rows = 0
    schemes_left_out = 0
    for scheme_name, scheme_def in security_schemes.items():
        if not isinstance(scheme_def, dict):
            continue
        if scheme_rows >= MAX_SECURITY_SCHEMES:
            schemes_left_out += 1
            continue
        scheme_rows += 1
        raw_type = scheme_def.get("type")
        scheme_type = raw_type.lower() if isinstance(raw_type, str) else ""
        bearer_format = scheme_def.get("bearerFormat")
        # For bearer JWT schemes, use bearerFormat as the declared algorithm hint,
        # printable and cut to the column's length like every other spec text.
        cert_pubkey_alg: Optional[str] = None
        raw_scheme = scheme_def.get("scheme")
        if scheme_type == "http" and isinstance(raw_scheme, str) and raw_scheme.lower() == "bearer":
            if isinstance(bearer_format, str):
                cert_pubkey_alg = clean_text(bearer_format, MAX_BEARER_FORMAT) or None

        endpoints.append(CryptoEndpoint(
            host=primary_host,
            port=primary_port,
            protocol="OPENAPI",
            cert_pubkey_alg=cert_pubkey_alg,
            service_detail=SERVICE_SECURITY_SCHEME_PREFIX + clean_text(scheme_name, MAX_SCHEME_NAME),
            severity="INFO",
            scanned_at=_now,
        ))

    if schemes_left_out:
        logger.warning(
            "OpenAPI spec declares more than %d security schemes: %d were left out of the inventory",
            MAX_SECURITY_SCHEMES, schemes_left_out,
        )

    # ---- Plaintext server declarations: one row per distinct (host, port) ----
    plaintext: dict = {}
    for server in servers:
        if server.scheme != "http":
            continue
        flags = plaintext.setdefault((server.host, server.port), set())
        flags.update(server.flags)
    listed = list(plaintext.items())
    left_out = max(0, len(listed) - MAX_PLAINTEXT_SERVERS)
    if left_out:
        # A development server on loopback raises no finding: keep those last.
        listed.sort(key=lambda item: is_spec_loopback(item[0][0]))
        listed = listed[:MAX_PLAINTEXT_SERVERS]
        logger.warning(
            "OpenAPI spec declares more than %d plain-HTTP servers: %d were left out of the rows",
            MAX_PLAINTEXT_SERVERS, left_out,
        )
    for index, ((host, port), flags) in enumerate(listed):
        # Plaintext server - HIGH severity (T-94-07 / SPEC-01); a development
        # server on loopback is INFO (278 D-07).
        endpoints.append(CryptoEndpoint(
            host=host,
            port=port,
            protocol="OPENAPI",
            service_detail=SERVICE_PLAINTEXT_SERVER,
            severity="INFO" if is_spec_loopback(host) else "HIGH",
            tls_enum_notes=server_note(flags, left_out if index == 0 else 0),
            scanned_at=_now,
        ))

    # ---- Unauthenticated path operations (one row per API) ----
    # A path operation is unauthenticated if it has no security requirement
    # and the global security is also absent or empty.
    global_security = spec_dict.get("security", [])
    paths = spec_dict.get("paths", {}) or {}
    if not isinstance(paths, dict):
        paths = {}
    http_methods = {"get", "post", "put", "delete", "patch", "options", "head", "trace"}
    unauthenticated: List[str] = []
    unauthenticated_total = 0

    for path_str, path_item in paths.items():
        if not isinstance(path_item, dict):
            continue
        # Handle $ref-resolved path items (if any remain after guard)
        if "$ref" in path_item:
            continue
        seen_methods: set = set()
        for method, operation in path_item.items():
            if not isinstance(method, str) or method.lower() not in http_methods:
                continue
            if not isinstance(operation, dict):
                continue
            # Per-operation security overrides global. Empty list [] means "no auth required".
            op_security = operation.get("security")
            if op_security is None:
                # Falls back to global; if global is empty/absent -> unauthenticated
                effective_security = global_security
            else:
                effective_security = op_security

            if not effective_security:  # empty list or no security at all
                # "get" and "GET" in one path item are one operation (D-53): an
                # unauthenticated variant counts once, and an authenticated one
                # never hides it.
                if method.lower() in seen_methods:
                    continue
                seen_methods.add(method.lower())
                # Count as an integer; keep only the first few, each cut BEFORE it
                # is formatted, so a huge path cannot multiply memory (D-53).
                unauthenticated_total += 1
                if len(unauthenticated) < MAX_LISTED_OPERATIONS:
                    unauthenticated.append(f"{method.upper()} {str(path_str)[:MAX_OPERATION_TEXT]}")

    if unauthenticated_total:
        endpoints.append(CryptoEndpoint(
            host=primary_host,
            port=primary_port,
            protocol="OPENAPI",
            service_detail=SERVICE_UNAUTHENTICATED_OPERATIONS,
            severity="MEDIUM",
            tls_enum_notes=operations_note(unauthenticated_total, unauthenticated),
            scanned_at=_now,
        ))

    return endpoints


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def load_openapi_spec(
    path_or_url: str,
    *,
    cfg_targets: Optional[list] = None,
    allow_internal: bool = False,
    outcomes=None,
) -> dict:
    """Read, parse and guard an OpenAPI spec; return the guarded spec dict.

    266 D-09: this is the single load step for both the OpenAPI phase and the
    REST fuzz phase, so a URL spec is fetched once per scan and the fuzzer sees
    exactly the document the scope, SSRF and external-$ref guards accepted.

    Args:
        path_or_url: Local file path or HTTP/HTTPS URL to the spec.
        cfg_targets: Target hosts from AppConfig.targets. Required when
            path_or_url is a URL (scope gate enforced). Safe to pass [] for local files.
        allow_internal: Permit loopback/private spec URLs (SSRF gate).
        outcomes: Optional TargetOutcomes sink with the spec location as its sole target.

    Raises:
        SpecParsingError: On SSRF attempt, oversized spec, out-of-scope URL,
            missing file, parse failure or external $ref. The outcome is recorded
            (when ``outcomes`` is given) before the raise.

    Security:
        - _assert_no_external_refs() called BEFORE _oas_validate() (SPEC-03 SSRF)
        - 10 MB gate applied BEFORE yaml.safe_load (SPEC-03 DoS)
        - URL scope gate applied BEFORE any network request (SPEC-02)
        - SpecParsingError messages use _redact_url_preview() — never raw URL/ref values
    """
    _targets = cfg_targets or []
    # 235.3 D-05: the single target is the spec location (label contract).
    _outcome_target = outcomes.sole_target() if outcomes is not None else None

    if _is_spec_url(path_or_url):
        raw_bytes = _fetch_spec_bytes_from_url(
            path_or_url, _targets, allow_internal=allow_internal,
            outcomes=outcomes, outcome_target=_outcome_target,
        )
    else:
        try:
            raw_bytes = _load_spec_bytes_from_file(path_or_url)
        except SpecParsingError as exc:
            if outcomes is not None:
                outcomes.record(_outcome_target, OUTCOME_UNREACHABLE, safe_str(exc))
            raise

    # 235.3 review A-CR-02: ``answered`` only once the spec parsed and passed
    # the external-ref guard, on both the URL and the file path; any
    # SpecParsingError here records a failure first so the phase is never
    # ``ran`` with 0 rows and no error row.
    try:
        spec_dict = _parse_spec_dict(raw_bytes)
        # CRITICAL ORDER: assert_no_external_refs BEFORE _oas_validate (T-94-05 SSRF guard)
        _assert_no_external_refs(spec_dict)
    except SpecParsingError as exc:
        if outcomes is not None:
            outcomes.record(_outcome_target, OUTCOME_UNREACHABLE, safe_str(exc))
        raise
    if outcomes is not None:
        outcomes.record(_outcome_target, OUTCOME_ANSWERED)
    return spec_dict


def _is_spec_url(path_or_url: str) -> bool:
    return bool(path_or_url) and (
        path_or_url.startswith("http://") or path_or_url.startswith("https://")
    )


def scan_openapi_spec(
    path_or_url: str,
    *,
    cfg_targets: Optional[list] = None,
    allow_internal: bool = False,
    outcomes=None,
    spec_dict: Optional[dict] = None,
) -> List[CryptoEndpoint]:
    """Parse an OpenAPI spec from a local file or scope-gated URL and return findings.

    Args:
        path_or_url: Local file path or HTTP/HTTPS URL to the spec.
        cfg_targets: List of target base URLs from AppConfig.targets. Required when
            path_or_url is a URL (scope gate enforced). Safe to pass [] for local files.
        spec_dict: 266 D-09 seam. A dict already returned by load_openapi_spec();
            when given, the load step (read/fetch, parse, guards, outcome
            recording) is skipped and only validation and extraction run.

    Returns:
        List of CryptoEndpoint(protocol="OPENAPI") rows.

    Raises:
        SpecParsingError: On SSRF attempt, oversized spec, out-of-scope URL, or missing file.
        Does NOT raise on missing optional dep — returns a degraded endpoint instead.

    Security: see load_openapi_spec(), which performs every guarded step.
    """
    # Graceful degradation: missing optional dep → missing_extra endpoint, never raise.
    # A URL is recorded without userinfo, query or fragment (D-10).
    if not OPENAPI_AVAILABLE:
        if not path_or_url:
            degraded_host = "unknown"
        elif _is_spec_url(path_or_url):
            degraded_host = _redact_url_preview(path_or_url, max_len=64)
        else:
            degraded_host = path_or_url[:64]
        return [CryptoEndpoint(
            host=degraded_host,
            port=0,
            protocol="OPENAPI",
            service_detail="openapi-spec-validator not installed",
            severity="INFO",
            scan_error_category="missing_extra",
            scanned_at=_scanned_at(),
        )]

    if spec_dict is None:
        spec_dict = load_openapi_spec(
            path_or_url, cfg_targets=cfg_targets,
            allow_internal=allow_internal, outcomes=outcomes,
        )

    # Lenient structural validation (warns but does not block on ValidationError)
    _validate_spec_lenient(spec_dict)

    return extract_crypto_posture(spec_dict)
