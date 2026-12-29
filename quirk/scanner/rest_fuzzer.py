"""REST crypto-posture fuzzer — Phase 96 FUZZ-01/02/03/04.

This module provides the CONFIRM gate, budget enforcement, and the active
request dispatch loop for opt-in REST crypto-posture fuzzing.

SAFETY DESIGN
-------------
- ``confirm_fuzz_gate`` is the FIRST call in any scan path. No network I/O
  occurs before the gate returns True.
- Non-TTY stdin causes a HARD ABORT (returns False). Unlike the nmap gate
  (quirk/util/targets.py::maybe_confirm_probe_budget which auto-proceeds in
  non-TTY), the fuzz gate NEVER auto-proceeds in headless/CI environments.
- TTY path requires the operator to type the literal word ``CONFIRM``; any
  other input (including "y", "yes", bare Enter) aborts cleanly.
- ``_resolve_budget`` enforces a hard ceiling of MAX_FUZZ_BUDGET=500 that
  cannot be bypassed via CLI args or config files.
- ``validate_external_url`` is called BEFORE every ``session.request()`` call.
  Rejected URLs are skipped and do NOT consume budget (T-96-04).
- ``TokenBucket.acquire()`` is called BEFORE every dispatch (T-96-05).
- Budget counter increments ONLY after ``session.request()`` returns (Pitfall 3).
- Loop breaks after 3 consecutive 5xx responses (T-96-05).

Gate functions are fully injectable (prompt_fn, stderr_print_fn, is_tty) so
tests never touch real sys.stdin/sys.stderr.

Threat mitigations:
- T-96-04: SSRF → validate_external_url before every dispatch
- T-96-05: DoS → budget cap + rate limit + 5xx cascade pause
- T-96-06: Token leak → no bearer/forged token in CryptoEndpoint fields
- T-96-07: HMAC secret disclosure → public key bytes; no disclosure risk
- T-96-08: iss/header-claim SSRF → probe never follows token claim key URLs; only /.well-known/jwks.json
"""

from __future__ import annotations

import http.cookiejar
import json
import logging
import pathlib
import re
import ssl
import socket
import sys
import warnings
from datetime import datetime, timezone
from typing import Any, Final, List, Optional
from urllib.parse import urlparse

import requests

from quirk.auth.credentials import CredentialContext
from quirk.engine.rate_limiter import TokenBucket
from quirk.models import CryptoEndpoint
from quirk.util.safe_exc import safe_str
from quirk.util.url_allowlist import validate_external_url
from quirk.util.pinned_adapter import PinnedIPAdapter
from quirk.util.weak_crypto import is_weak_cipher_classification
from quirk.scanner.rest_fuzz_catalog import (
    REST_FUZZ_OBSERVED_PREFIX,
    REST_FUZZ_SEVERITY,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Optional schemathesis import — present only when 'quirk-scanner[api]' is installed
# ---------------------------------------------------------------------------

try:
    import schemathesis
    from schemathesis.core.result import Ok as _SchemaOk
    SCHEMATHESIS_AVAILABLE = True
except ImportError:
    SCHEMATHESIS_AVAILABLE = False
    _SchemaOk = None  # type: ignore[assignment,misc]

# ---------------------------------------------------------------------------
# Module-level constants (FUZZ-02)
# ---------------------------------------------------------------------------

#: Absolute hard ceiling on the number of HTTP requests the fuzzer may dispatch
#: in a single run. This value is enforced inside _resolve_budget() and cannot
#: be bypassed via CLI arguments or config files.
MAX_FUZZ_BUDGET: Final[int] = 500

#: Default number of HTTP requests to dispatch when the operator does not
#: specify --fuzz-budget.
DEFAULT_FUZZ_BUDGET: int = 50

#: Default rate cap in requests per second. Uses the TokenBucket primitive from
#: quirk/engine/rate_limiter.py (same pattern as the nmap scanner).
FUZZ_RATE_DEFAULT: float = 5.0

#: Number of consecutive failures (5xx responses OR connection/request exceptions)
#: that trigger a cascade pause/abort (D-06 / TD-02).
_CONSECUTIVE_5XX_LIMIT: int = 3


# ---------------------------------------------------------------------------
# Secret redaction at the logging boundary (Phase 266 FUZZ-05 / D-04)
# ---------------------------------------------------------------------------

class _RedactSecretFilter(logging.Filter):
    """Rewrite any log record that renders the operator secret (D-04).

    Value-based: asks ``CredentialContext.redact`` (raw, URL-encoded and Basic
    base64 forms) rather than matching a shape, so a short ``api_key_query``
    value that ``safe_str``'s 8+ char pattern misses is still caught in
    urllib3's DEBUG request line. Exception tracebacks are rendered, redacted
    into ``exc_text`` and ``exc_info`` is cleared. Never raises.
    """

    def __init__(self, cred_ctx: CredentialContext) -> None:
        super().__init__()
        self._ctx = cred_ctx

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
            redacted = self._ctx.redact(message)
            if redacted != message:
                record.msg = redacted
                record.args = None
            if record.exc_info:
                text = logging.Formatter().formatException(record.exc_info)
                record.exc_text = self._ctx.redact(text)
                record.exc_info = None
            elif record.exc_text:
                record.exc_text = self._ctx.redact(record.exc_text)
            if record.stack_info:
                record.stack_info = self._ctx.redact(record.stack_info)
        except Exception:  # noqa: BLE001 - a log filter must never break logging
            pass
        return True


# Loggers known to emit records during a fuzz dispatch (urllib3 2.x modules that
# call logging.getLogger(__name__)). Baseline for frozen builds that ship bytecode
# only; _fuzz_logger_names() adds whatever the installed source actually names.
_URLLIB3_LOGGER_BASELINE = (
    "urllib3",
    "urllib3.connection",
    "urllib3.connectionpool",
    "urllib3.poolmanager",
    "urllib3.response",
    "urllib3.util.retry",
    "urllib3.contrib.pyopenssl",
    "urllib3.http2.connection",
)

_GETLOGGER_DUNDER_RE = re.compile(r"getLogger\(\s*__name__\s*\)")
_GETLOGGER_LITERAL_RE = re.compile(
    r"""getLogger\(\s*["']((?:urllib3|requests)(?:\.[\w.]+)?)["']\s*\)"""
)


def _package_logger_names(package_name: str) -> set:
    """Dotted names of every module in ``package_name`` that creates a logger."""
    names: set = set()
    try:
        import importlib

        pkg = importlib.import_module(package_name)
        root = pathlib.Path(pkg.__file__).parent
        for py in root.rglob("*.py"):
            try:
                src = py.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            names.update(_GETLOGGER_LITERAL_RE.findall(src))
            if _GETLOGGER_DUNDER_RE.search(src):
                parts = list(py.relative_to(root.parent).with_suffix("").parts)
                if parts and parts[-1] == "__init__":
                    parts = parts[:-1]
                names.add(".".join(parts))
    except Exception:  # noqa: BLE001 - enumeration must never break a scan
        pass
    return names


def _fuzz_logger_names() -> set:
    """Every logger that can render a fuzz request URL or its exception text.

    ``Logger.addFilter`` filters only records created on that exact logger, not
    records propagating up from children, so the filter must sit on each
    emitting logger. Names come from the installed urllib3/requests source at
    run time plus live loggers (a hand-written list alone is not a safeguard),
    with a baseline for bytecode-only builds.
    """
    names = set(_URLLIB3_LOGGER_BASELINE) | {"requests", __name__}
    for package_name in ("urllib3", "requests"):
        names |= _package_logger_names(package_name)
    for existing in list(logging.root.manager.loggerDict):
        if existing.split(".", 1)[0] in ("urllib3", "requests"):
            names.add(existing)
    return names


def _install_secret_filters(cred_ctx: CredentialContext) -> list:
    """Attach one redaction filter for this run; return (logger, filter) pairs."""
    flt = _RedactSecretFilter(cred_ctx)
    installed = []
    for name in sorted(_fuzz_logger_names()):
        lg = logging.getLogger(name)
        lg.addFilter(flt)
        installed.append((lg, flt))
    return installed


def _remove_secret_filters(installed: list) -> None:
    """Remove exactly the filter instances this run installed."""
    for lg, flt in installed:
        lg.removeFilter(flt)


def _scrub(value: object, cred_ctx: Optional[CredentialContext]) -> str:
    """safe_str plus value-based redaction of the operator secret (D-04)."""
    text = safe_str(value)  # type: ignore[arg-type]
    return cred_ctx.redact(text) if cred_ctx is not None else text


# ---------------------------------------------------------------------------
# Budget enforcement (FUZZ-02)
# ---------------------------------------------------------------------------

def _resolve_budget(requested: int | None) -> int:
    """Validate and return the effective request budget.

    Args:
        requested: Operator-supplied budget, or None to use DEFAULT_FUZZ_BUDGET.

    Returns:
        The effective budget (>= 1 and <= MAX_FUZZ_BUDGET).

    Raises:
        ValueError: If the effective budget is below 1 (Phase 266 FUZZ-08 / D-12:
            a budget of 0 or less would send no requests and report a silent clean
            result; the message includes "below the minimum of 1"), or if it
            exceeds MAX_FUZZ_BUDGET (the message includes the substring
            "hard maximum" so tests can match it).
    """
    effective = requested if requested is not None else DEFAULT_FUZZ_BUDGET
    if effective < 1:
        raise ValueError(
            f"Requested fuzz budget {effective} is below the minimum of 1; a budget of 0 "
            f"or less sends no requests. Use a value from 1 to {MAX_FUZZ_BUDGET}."
        )
    if effective > MAX_FUZZ_BUDGET:
        raise ValueError(
            f"Requested fuzz budget {effective} exceeds hard maximum {MAX_FUZZ_BUDGET}. "
            "Reduce --fuzz-budget."
        )
    return effective


# ---------------------------------------------------------------------------
# CONFIRM gate (FUZZ-03) — must be the first call before any network I/O
# ---------------------------------------------------------------------------

def _printable(text: object) -> str:
    """Text for the consent prompt with line breaks and every other non-printable character removed."""
    return "".join(ch for ch in str(text) if ch.isprintable() and ch not in "\u2028\u2029")[:600]


def confirm_fuzz_gate(
    budget: int,
    target_count: int,
    is_tty: bool | None = None,
    prompt_fn=input,
    stderr_print_fn=None,
    *,
    base_url: Optional[str] = None,
    base_path_note: Optional[str] = None,
) -> bool:
    """Return True if the operator has authorized the fuzz run; False to abort.

    CRITICAL difference from maybe_confirm_probe_budget (quirk/util/targets.py):
    - Non-TTY / headless context → HARD ABORT (returns False, prints error).
      The nmap gate auto-proceeds in non-TTY; the fuzz gate never does (FUZZ-03).
    - TTY context → present a budget summary and require the literal word
      ``CONFIRM`` (case-sensitive); any other input aborts.

    Args:
        budget:          Number of requests the fuzzer will dispatch at most.
        target_count:    Number of discovered endpoint targets (for UX display).
        is_tty:          Override for TTY detection. When None, auto-detects via
                         sys.stdin.isatty() (the correct check per run_scan.py:960).
        prompt_fn:       Callable accepting a prompt string and returning the
                         operator's answer. Defaults to built-in ``input``.
                         Injected in tests via ``lambda _: "CONFIRM"``.
        stderr_print_fn: Callable accepting a string, used for non-TTY error
                         messages. When None, falls back to ``print(..., file=sys.stderr)``.
                         Injected in tests via a list-appending lambda.
        base_url:        Phase 277 D-18: the full base URL (origin plus the checked
                         spec base path) the requests will go under. Shown on its own
                         line before the operator types CONFIRM, control characters removed.
        base_path_note:  Fixed reason phrase when the spec's base path was refused and
                         the root is used; shown on its own line, same treatment.

    Returns:
        True if fuzzing should proceed; False to abort (no requests sent).
    """
    if is_tty is None:
        is_tty = sys.stdin.isatty()

    if not is_tty:
        msg = (
            "ERROR: REST fuzzing requires interactive confirmation "
            "(non-TTY / headless mode detected). "
            "Fuzzing is disabled in non-interactive contexts. Aborting."
        )
        if stderr_print_fn is not None:
            stderr_print_fn(msg)
        else:
            print(msg, file=sys.stderr)
        return False  # HARD ABORT — never auto-proceed in non-TTY

    # TTY: present budget summary and require the exact literal word "CONFIRM"
    # Note: NO .strip() — "CONFIRM " (trailing space) and " CONFIRM" (leading space)
    # are intentionally rejected. The operator must type exactly "CONFIRM" with no
    # extra whitespace. This is the strictest interpretation of the FUZZ-03 spec.
    shown = ""
    if base_url:
        shown += f"Base URL: {_printable(base_url)}\n"
    if base_path_note:
        shown += f"Base path note: {_printable(base_path_note)}\n"
    answer = prompt_fn(
        f"[QUIRK FUZZ] About to send up to {budget} active requests to "
        f"{target_count} endpoint(s).\n"
        f"{shown}"
        "Type CONFIRM to proceed (any other input aborts): "
    )
    return answer == "CONFIRM"


# ---------------------------------------------------------------------------
# Crypto probes
# ---------------------------------------------------------------------------

def probe_hsts(response_headers: Any) -> bool:
    """Return True if the Strict-Transport-Security header is absent (a finding).

    Phase 271 D-04.1: the lookup is case-insensitive for any mapping. The old
    lowercase-only ``.get`` read a canonical-case ``Strict-Transport-Security``
    key as missing, so every plain-dict caller reported a false ``hsts_missing``.

    Args:
        response_headers: Mapping of response headers in any key case (a
            ``requests`` CaseInsensitiveDict or a plain dict).

    Returns:
        True when HSTS is missing (a crypto weakness); False when present.
    """
    for key, value in dict(response_headers or {}).items():
        if str(key).lower() == "strict-transport-security" and value:
            return False
    return True


def _probe_tls_downgrade(host: str, port: int, *, server_hostname: str = "") -> Optional[str]:
    """Return the legacy TLS version the server accepts, or None.

    Attempts a handshake pinned to TLS 1.1 then TLS 1.0. Returns the accepted
    version string (``"TLSv1.1"`` or ``"TLSv1"``) on the first success, None if
    all are rejected/refused.

    Phase 271 D-04.3: the client offers ``DEFAULT:@SECLEVEL=0``. At the default
    security level OpenSSL refuses to offer TLS 1.0/1.1 at all, so the old probe
    could never succeed against a genuinely legacy server (measured).

    Wraps the deprecated TLSVersion constants with warnings.catch_warnings to
    suppress DeprecationWarning on Python 3.12+ (Pitfall 7).

    Args:
        host: Target connect address — the pinned/validated IP when supplied by
            the caller (SSRF-01/05), so the socket goes to the address the scope
            gate approved, not a re-resolved one.
        port: Target port.
        server_hostname: Original hostname for TLS SNI. When empty, falls back to
            ``host`` (preserves behavior for IP-literal targets).

    Returns:
        The accepted legacy version string, or None.
    """
    sni = server_hostname or host
    for tls_ver in (ssl.TLSVersion.TLSv1_1, ssl.TLSVersion.TLSv1):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            try:
                ctx.minimum_version = tls_ver
                ctx.maximum_version = tls_ver
            except (AttributeError, ssl.SSLError, ValueError):
                continue
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        try:
            ctx.set_ciphers("DEFAULT:@SECLEVEL=0")
        except ssl.SSLError:
            continue
        try:
            with socket.create_connection((host, port), timeout=5) as sock:
                with ctx.wrap_socket(sock, server_hostname=sni) as tls_sock:
                    negotiated = tls_sock.version()
        except (ssl.SSLError, OSError):
            continue  # refused or unsupported
        # 271 review IN-02: report only a legacy version. If an OpenSSL build or
        # provider ignored the min=max pin, a TLS 1.2+ handshake is not a downgrade.
        if negotiated in _LEGACY_DOWNGRADE_VERSIONS:
            return negotiated
    return None


_LEGACY_DOWNGRADE_VERSIONS = frozenset({"TLSv1", "TLSv1.1"})


# Phase 271 A-01: classifier-weak families only. aNULL is dropped because the TLS
# scanner's predicate (is_weak_cipher_classification) does not count anonymous
# suites, so a probe that reported one would disagree with the TLS scanner.
# 271 review IN-03: DES and LOW are dropped for the same reason. The predicate
# matches RC4/3DES/CBC3/NULL/EXPORT/MD5 only, so a negotiated single-DES suite
# (DES-CBC-SHA) could only ever return None; offering it changed no result.
_WEAK_CIPHER_OFFER = "eNULL:RC4:EXPORT:3DES:MD5:@SECLEVEL=0"


def _probe_cipher_weak(host: str, port: int, *, server_hostname: str = "") -> Optional[str]:
    """Return the negotiated weak cipher suite name, or None.

    Phase 271 D-04.2 + A-01. The client is capped at TLS 1.2 and offers only
    classifier-weak suites at ``@SECLEVEL=0``. Without the cap a TLS 1.3 server
    negotiated a TLS 1.3 suite (the weak list does not constrain 1.3) and the old
    probe reported "weak cipher" on every modern server (measured false positive).
    The suite is returned only when the TLS scanner's own predicate calls it weak.

    Args:
        host: Target connect address — the pinned/validated IP when supplied by
            the caller (SSRF-01/05).
        port: Target port.
        server_hostname: Original hostname for TLS SNI. Falls back to ``host``
            when empty.

    Returns:
        The negotiated suite name when it is classifier-weak; None otherwise.
    """
    sni = server_hostname or host
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        try:
            ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        except (AttributeError, ssl.SSLError, ValueError):
            return None
    try:
        ctx.set_ciphers(_WEAK_CIPHER_OFFER)
    except ssl.SSLError:
        # Nothing weak can be built on this host's OpenSSL: no observation.
        return None
    try:
        with socket.create_connection((host, port), timeout=5) as sock:
            with ctx.wrap_socket(sock, server_hostname=sni) as tls_sock:
                name = (tls_sock.cipher() or (None,))[0]
    except (ssl.SSLError, OSError):
        return None
    return name if is_weak_cipher_classification(name) else None


def _is_http_url(url: str) -> bool:
    """Return True if the URL uses the http:// scheme (not https://)."""
    return urlparse(url).scheme == "http"


def _spec_declares_http_creds(spec_dict: Any) -> bool:
    """Return True when the spec sends authenticated requests to a plaintext server.

    Phase 266 FUZZ-06 / D-07: a spec-level statement, derived from the spec alone
    (never from a dispatched URL or the operator credential). True when a top-level
    ``servers[].url`` uses ``http://`` AND the spec declares authentication: a
    non-empty ``components.securitySchemes`` mapping, a non-empty
    ``securityDefinitions`` mapping, or a non-empty top-level ``security`` list.

    Reads top-level ``servers`` only, mirroring openapi_scanner's ``plaintext_server``;
    Swagger 2.0 ``schemes``/``host`` is deliberately not counted. Malformed shapes
    (non-dict spec, non-list servers, non-mapping schemes) return False.
    """
    if not isinstance(spec_dict, dict):
        return False
    servers = spec_dict.get("servers")
    if not isinstance(servers, list):
        return False
    has_http_server = False
    for srv in servers:
        url = srv.get("url") if isinstance(srv, dict) else None
        if not isinstance(url, str):
            continue
        try:
            if urlparse(url.strip()).scheme.lower() == "http":
                has_http_server = True
                break
        except ValueError:
            continue
    if not has_http_server:
        return False
    components = spec_dict.get("components")
    schemes = components.get("securitySchemes") if isinstance(components, dict) else None
    if isinstance(schemes, dict) and schemes:
        return True
    definitions = spec_dict.get("securityDefinitions")
    if isinstance(definitions, dict) and definitions:
        return True
    security = spec_dict.get("security")
    return isinstance(security, list) and bool(security)


# ---------------------------------------------------------------------------
# JWT alg-confusion probe helpers
# ---------------------------------------------------------------------------

def attach_credential(
    kwargs: dict,
    cred_headers: dict,
    cred_query: Optional[tuple],
    base_host: str,
) -> dict:
    """Return request kwargs carrying the operator credential (Phase 266 FUZZ-05).

    D-01/D-06: the credential is attached only when the request's final URL is
    ``https://`` and its host equals the validated ``base_host`` (compared
    case-insensitively). Any other URL — plaintext ``http://``, another host, or
    no URL — gets ``kwargs`` back unchanged, so no caller can send a credential
    over plaintext HTTP or to a foreign host.

    D-02: per-request only. A new dict is returned (the input and its nested
    headers/params are never mutated); nothing is set on any session.

    D-03: an operator header replaces a generated header of the same name,
    compared case-insensitively; ``cred_query`` (name, value) replaces a
    generated parameter of the same name in ``params`` (dict or list of pairs).
    """
    if not cred_headers and not cred_query:
        return kwargs
    try:
        parsed = urlparse(str(kwargs.get("url", "") or ""))
        scheme = (parsed.scheme or "").lower()
        hostname = (parsed.hostname or "").lower()
    except ValueError:
        return kwargs
    if scheme != "https" or not hostname or hostname != (base_host or "").lower():
        return kwargs

    out = dict(kwargs)
    if cred_headers:
        headers = dict(out.get("headers") or {})
        for name, value in cred_headers.items():
            for existing in [k for k in headers if str(k).lower() == name.lower()]:
                del headers[existing]
            headers[name] = value
        out["headers"] = headers
    if cred_query:
        qname, qvalue = cred_query
        params = out.get("params")
        if isinstance(params, (list, tuple)):
            new_params: Any = [p for p in params if not (len(p) == 2 and p[0] == qname)]
            new_params.append((qname, qvalue))
        else:
            new_params = dict(params or {})
            new_params[qname] = qvalue
        out["params"] = new_params
    return out


def _forge_hs256_token(bearer_token: str, public_key_pem: bytes) -> bytes | None:
    """Forge an HS256 token using the RS256 public key as the HMAC secret.

    This is the classic JWT alg-confusion attack: the server verifies with
    the public key, but the attacker signs with the same key as an HMAC secret.
    A vulnerable server will accept the forged token.

    Implementation note: PyJWT 2.x includes a security check that rejects
    asymmetric key material as HMAC secrets. To implement the alg-confusion
    attack correctly, we manually construct the JWT using stdlib hmac/hashlib
    with the PEM bytes as the raw HMAC-SHA256 key. This is the authentic
    attack vector — the HMAC key IS the raw PEM bytes.

    Args:
        bearer_token:    The original bearer JWT (must use alg=RS256).
        public_key_pem:  The RS256 public key in PEM format (used as HMAC secret).

    Returns:
        The forged HS256 token as bytes, or None if the source token is not
        RS256 (including alg:none, HS256, or any other algorithm).

    Security: The HMAC secret is the target's PUBLIC key — public by definition;
    no disclosure risk (T-96-07 accept disposition in threat register).
    """
    import base64
    import hashlib
    import hmac as _hmac
    import json

    try:
        import jwt  # PyJWT (core dep)
        header = jwt.get_unverified_header(bearer_token)
    except Exception:
        return None

    if header.get("alg", "").upper() != "RS256":
        return None  # only applicable to RS256 source tokens

    try:
        claims = jwt.decode(
            bearer_token,
            options={"verify_signature": False, "verify_exp": False},
            algorithms=["RS256"],
        )
    except Exception:
        return None

    try:
        # Manually construct HS256 JWT:
        # PyJWT 2.x rejects PEM bytes as HMAC secret (security check).
        # The authentic attack uses the raw PEM bytes as the HMAC-SHA256 key.
        forged_header = {"alg": "HS256", "typ": "JWT"}
        h_enc = base64.urlsafe_b64encode(
            json.dumps(forged_header, separators=(",", ":")).encode()
        ).rstrip(b"=")
        p_enc = base64.urlsafe_b64encode(
            json.dumps(claims, separators=(",", ":")).encode()
        ).rstrip(b"=")
        signing_input = h_enc + b"." + p_enc
        sig = _hmac.new(public_key_pem, signing_input, hashlib.sha256).digest()
        sig_enc = base64.urlsafe_b64encode(sig).rstrip(b"=")
        return signing_input + b"." + sig_enc
    except Exception:
        return None


def _control_token(forged: bytes) -> str:
    """The forged token with its signature replaced by one no key produces.

    271 review CR-01 / A-11: the control request for the alg-confusion probe.
    Header and claims are the forged token's, so a server that checks signatures
    must refuse it, while a server that ignores the Authorization header (a
    public endpoint) accepts it as readily as the forged token. The replacement
    is 43 ``A`` characters, the base64url form of 32 zero bytes, or 43 ``B``
    characters if the forged signature happens to be that string.
    """
    text = forged.decode("utf-8", "replace")
    head, sep, sig = text.rpartition(".")
    if not sep:
        head = text
    bad = "A" * 43
    if sig == bad:
        bad = "B" * 43
    return f"{head}.{bad}"


def _fetch_jwks_public_key_pem(
    base_url: str,
    session: requests.Session,
    allow_internal: bool = False,
) -> bytes | None:
    """Fetch the RS256 public key from /.well-known/jwks.json on the in-scope origin.

    Per Open Question 1 resolution (96-CONTEXT.md): the probe ONLY fetches
    /.well-known/jwks.json from the in-scope base_url. It NEVER follows iss
    claims or token header key-url hints — those are separate SSRF risks (T-96-08).

    Args:
        base_url:       The target ORIGIN (scheme + host + optional port). Phase 277
                        D-29: callers pass the origin, never the spec base path; any
                        path given here is ignored, so the lookup is always at the
                        origin's /.well-known/ and happens once.
        session:        The requests.Session to use.
        allow_internal: Whether to allow internal/loopback targets.

    Returns:
        The first RS256 public key as PEM bytes, or None if not found/not RS256.
    """
    from urllib.parse import urljoin
    _o = urlparse(base_url)
    _origin = f"{_o.scheme}://{_o.netloc}" if _o.scheme and _o.netloc else base_url
    jwks_url = urljoin(_origin.rstrip("/") + "/", ".well-known/jwks.json")

    # Scope gate — still subject to validate_external_url (T-96-08)
    scope_result = validate_external_url(jwks_url, allow_internal=allow_internal)
    if not scope_result.ok:
        logger.debug("JWKS URL %s rejected by scope gate: %s", safe_str(jwks_url), scope_result.reason)
        return None

    # SSRF-05 / D-03: pin to the validated IP so connect-time DNS cannot rebind.
    _jwks_pinned = getattr(scope_result, "resolved_ip", "")
    if _jwks_pinned:
        session.mount(jwks_url, PinnedIPAdapter(_jwks_pinned))

    try:
        # record the status; do not follow redirects (the pinned adapter covers only the validated URL)
        resp = session.request("GET", jwks_url, timeout=10, allow_redirects=False)
        if resp.status_code != 200:
            return None
        jwks = resp.json()
    except Exception as exc:
        logger.debug("JWKS fetch failed: %s", safe_str(str(exc)))
        return None

    # Extract the first RS256 public key from the JWKS
    try:
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.backends import default_backend
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        import base64

        keys = jwks.get("keys", [])
        for key_entry in keys:
            if key_entry.get("kty") != "RSA":
                continue
            if key_entry.get("alg", "RS256") != "RS256":
                continue
            n_b64 = key_entry.get("n")
            e_b64 = key_entry.get("e")
            if not n_b64 or not e_b64:
                continue

            # Decode modulus and exponent from base64url
            def _b64url_to_int(b64: str) -> int:
                padded = b64 + "=" * (-len(b64) % 4)
                return int.from_bytes(base64.urlsafe_b64decode(padded), "big")

            n = _b64url_to_int(n_b64)
            e = _b64url_to_int(e_b64)

            from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicNumbers
            pub_numbers = RSAPublicNumbers(e=e, n=n)
            pub_key = pub_numbers.public_key(default_backend())
            return pub_key.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    except Exception as exc:
        logger.debug("JWKS key extraction failed: %s", safe_str(str(exc)))
        return None

    return None


# ---------------------------------------------------------------------------
# Timestamp helper
# ---------------------------------------------------------------------------

def _now_utc() -> datetime:
    """Naive UTC, like every other scanner's ``scanned_at`` (Phase 278 D-59).

    An aware value mixed with the naive rows of the other scanners made the report
    writer's ``max()`` over ``scanned_at`` raise ``TypeError``.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# Main fuzzer entry point (FUZZ-01)
# ---------------------------------------------------------------------------

def run_fuzz_scan(
    spec_dict: dict,
    base_url: str,
    cfg: Any,
    cred_ctx: Optional[CredentialContext] = None,
    budget: Optional[int] = DEFAULT_FUZZ_BUDGET,
    prompt_fn=input,
    is_tty: bool | None = None,
    run_alg_confusion: bool = False,
    _session: Optional[requests.Session] = None,
    *,
    base_path_note: Optional[str] = None,
) -> List[CryptoEndpoint]:
    """Run the active REST crypto-posture fuzz scan against a target.

    Implements FUZZ-01 (TLS/cipher/HSTS probes, plus the spec-level MEDIUM
    ``http_creds`` row: spec declares an http:// server and authentication, declared
    in the spec, not tested — Phase 266 D-07), FUZZ-02 (six
    guardrails), FUZZ-03 (gate-first), and FUZZ-04 (optional alg-confusion).

    Safety invariant: ``confirm_fuzz_gate`` is the FIRST executable statement.
    No network I/O of any kind precedes it. (Pitfall 1)

    Args:
        spec_dict:        Parsed OpenAPI spec dict (Phase 94 output).
        base_url:         Target base URL: the configured origin plus, since Phase 277,
                          the spec's checked base path (e.g. "https://api.example.com/v1").
                          Scheme, host and port are the operator's; the path is the part
                          every request goes under. JWKS is fetched at the origin only.
        base_path_note:   Fixed reason phrase when the spec's base path was refused and
                          the root is used; shown in the consent text (D-18).
        cfg:              QUIRK scan configuration (provides cfg.security.*).
        cred_ctx:         Optional credential context. Its header/query credential is
                          attached to every ordinary probe whose URL is https:// on
                          the base host (never http://, another host or the forged
                          alg-confusion probe); a bearer token also drives alg-confusion.
        budget:           Max requests to dispatch (None → DEFAULT_FUZZ_BUDGET).
        prompt_fn:        Injectable TTY prompt function (tests pass lambda).
        is_tty:           Override TTY detection (None = auto-detect).
        run_alg_confusion: If True, attempt JWT RS256→HS256 alg-confusion probe.
        _session:         Injectable requests.Session (tests inject mock session).

    Returns:
        List of CryptoEndpoint findings with protocol="REST_FUZZ".
    """
    # FIRST: gate check — no network I/O before this returns True (FUZZ-03 / Pitfall 1)
    effective_budget = _resolve_budget(budget)
    target_count = len(spec_dict.get("paths", {}) or {})

    if not confirm_fuzz_gate(
        effective_budget,
        target_count,
        is_tty=is_tty,
        prompt_fn=prompt_fn,
        base_url=base_url,
        base_path_note=base_path_note,
    ):
        return []

    # Phase 266 FUZZ-06 / D-07, D-08: http_creds is a spec-level MEDIUM statement,
    # derived once per run from the spec (http:// top-level server AND declared
    # authentication), never from a dispatched URL or the credential context, and no
    # credential is ever sent to an http:// URL to test it (D-06; attach_credential
    # refuses http). Display text (docs, 266-08): "Spec sends authenticated requests
    # to a plaintext HTTP server (declared in the spec, not tested)". MEDIUM keeps it
    # out of evidence's fuzz_finding_count (CRITICAL/HIGH only). Emitted here, after
    # the CONFIRM gate and before the schemathesis check, so it appears either way.
    spec_rows: List[CryptoEndpoint] = []
    if _spec_declares_http_creds(spec_dict):
        _parsed_base = urlparse(base_url)
        spec_rows.append(CryptoEndpoint(
            host=_parsed_base.hostname or "",
            port=_parsed_base.port or (443 if _parsed_base.scheme == "https" else 80),
            protocol="REST_FUZZ",
            service_detail="http_creds",
            severity=REST_FUZZ_SEVERITY["http_creds"],
            scanned_at=_now_utc(),
        ))

    # Graceful degradation: schemathesis not installed → missing_extra finding
    if not SCHEMATHESIS_AVAILABLE:
        return [CryptoEndpoint(
            host=urlparse(base_url).hostname or base_url[:64],
            port=urlparse(base_url).port or 443,
            protocol="REST_FUZZ",
            service_detail="schemathesis not installed",
            severity="INFO",
            scan_error_category="missing_extra",
            scanned_at=_now_utc(),
        )] + spec_rows

    # Phase 266 D-04: redact the operator secret on every fuzz/urllib3/requests
    # logger for exactly the duration of this run; the same instances are removed.
    _installed = _install_secret_filters(cred_ctx) if cred_ctx is not None else []
    try:
        return spec_rows + _run_fuzz_dispatch(
            spec_dict, base_url, cfg, cred_ctx, effective_budget, run_alg_confusion, _session,
        )
    finally:
        _remove_secret_filters(_installed)


def _run_fuzz_dispatch(
    spec_dict: dict,
    base_url: str,
    cfg: Any,
    cred_ctx: Optional[CredentialContext],
    effective_budget: int,
    run_alg_confusion: bool,
    _session: Optional[requests.Session],
) -> List[CryptoEndpoint]:
    """Probe dispatch for run_fuzz_scan; only ever called after the CONFIRM gate."""
    findings: List[CryptoEndpoint] = []
    # Phase 266 D-01/D-02: materialise the operator credential once per run; it is
    # merged per request by attach_credential, never set on the session.
    cred_headers: dict = cred_ctx.as_headers() if cred_ctx is not None else {}
    cred_query: Optional[tuple] = cred_ctx.query_param() if cred_ctx is not None else None
    allow_internal: bool = bool(getattr(getattr(cfg, "security", None), "allow_internal_targets", False))

    session = _session if _session is not None else requests.Session()
    # Code review 266 WR-02: accept no cookies. Probes share one session, so a
    # server-set session cookie would otherwise ride on every later probe (the
    # forged-token probe included) and could make a rejection read as acceptance.
    if isinstance(getattr(session, "cookies", None), http.cookiejar.CookieJar):
        session.cookies.clear()
        session.cookies.set_policy(http.cookiejar.DefaultCookiePolicy(allowed_domains=[]))

    # Rate limiter — 5 req/s (FUZZ-02 guardrail 3)
    limiter = TokenBucket(rate_per_sec=FUZZ_RATE_DEFAULT, capacity=FUZZ_RATE_DEFAULT)

    parsed_base = urlparse(base_url)
    host = parsed_base.hostname or ""
    port = parsed_base.port or (443 if parsed_base.scheme == "https" else 80)

    budget_used = 0
    # D-06 (TD-02): combined failure counter — 5xx responses AND connection/request
    # exceptions both count toward the cascade pause limit (_CONSECUTIVE_5XX_LIMIT).
    # Resets only on a genuine success response (2xx/3xx/<500, no exception).
    consecutive_failures = 0
    _scanned_at = _now_utc()

    # Alg-confusion pre-check: fetch public key ONCE before the dispatch loop
    alg_confusion_pub_pem: Optional[bytes] = None
    alg_confusion_bearer: Optional[str] = None
    alg_confusion_info_emitted = False

    if run_alg_confusion and cred_ctx is not None and cred_ctx.scheme == "bearer":
        declared_alg = cred_ctx.bearer_declared_alg()
        if declared_alg and declared_alg.upper() == "RS256":
            # WR-02: guard the secret decode — a corrupt buffer must not abort the phase.
            try:
                alg_confusion_bearer = cred_ctx._secret_buf.decode("utf-8")
            except Exception as exc:
                logger.debug("Alg-confusion bearer decode failed: %s", _scrub(exc, cred_ctx))
                alg_confusion_bearer = None
            # Phase 277 D-29: the origin, never base_url (which carries the spec path).
            alg_confusion_pub_pem = _fetch_jwks_public_key_pem(
                f"{parsed_base.scheme}://{parsed_base.netloc}", session,
                allow_internal=allow_internal,
            )
            if alg_confusion_pub_pem is None:
                # No public key available — emit INFO probe_skipped and skip alg-confusion
                findings.append(CryptoEndpoint(
                    host=host,
                    port=port,
                    protocol="REST_FUZZ",
                    service_detail="probe_skipped",
                    severity="INFO",
                    scanned_at=_scanned_at,
                ))
                alg_confusion_info_emitted = True
                alg_confusion_bearer = None  # prevent any alg-confusion requests

    # CR-02: TLS-downgrade + weak-cipher probes are CONNECTION-level (host:port), not
    # per-endpoint. Run them ONCE here (counted against budget + rate-limited) rather than
    # re-opening raw sockets every loop iteration (which duplicated findings and bypassed
    # the budget ceiling — the central DoS guardrail).
    # SSRF-01 / SSRF-05 (D-04+D-03): the raw-socket TLS probes are CONNECTION-level.
    # Validate base_url through the same scope gate as every session dispatch BEFORE
    # opening any socket, then connect to the pinned resolved_ip (closing the
    # DNS-rebinding TOCTOU on the raw-socket path) while preserving the original
    # hostname as TLS SNI. One validation, shared by both probes.
    _probe_scope = validate_external_url(base_url, allow_internal=allow_internal)
    if parsed_base.scheme == "https" and not _probe_scope.ok:
        logger.warning(
            "Raw TLS probes skipped — target rejected by scope gate (%s): %s",
            _probe_scope.reason, _scrub(host, cred_ctx),
        )
    elif parsed_base.scheme == "https":
        _pinned_ip = getattr(_probe_scope, "resolved_ip", "") or host
        if budget_used < effective_budget:
            limiter.acquire()
            budget_used += 1
            try:
                accepted = _probe_tls_downgrade(_pinned_ip, port, server_hostname=host)
                # Phase 271 D-02: the product's severity for the same fact (legacy TLS
                # accepted alongside 1.2+ is LOW), so this kind leaves fuzz_finding_count
                # (CRITICAL/HIGH only). D-05: the marker is built only from the
                # OpenSSL-reported version string (266 D-04: no URL, header or body).
                if isinstance(accepted, str) and accepted:
                    findings.append(CryptoEndpoint(
                        host=host, port=port, protocol="REST_FUZZ",
                        service_detail="tls_downgrade_accepted",
                        severity=REST_FUZZ_SEVERITY["tls_downgrade_accepted"],
                        tls_enum_notes=f"{REST_FUZZ_OBSERVED_PREFIX}accepted={accepted}",
                        scanned_at=_scanned_at,
                    ))
            except Exception as exc:
                logger.debug("TLS downgrade probe error: %s", _scrub(exc, cred_ctx))
        if budget_used < effective_budget:
            limiter.acquire()
            budget_used += 1
            try:
                negotiated = _probe_cipher_weak(_pinned_ip, port, server_hostname=host)
                if isinstance(negotiated, str) and negotiated:
                    findings.append(CryptoEndpoint(
                        host=host, port=port, protocol="REST_FUZZ",
                        service_detail="cipher_weak",
                        severity=REST_FUZZ_SEVERITY["cipher_weak"],
                        tls_enum_notes=f"{REST_FUZZ_OBSERVED_PREFIX}negotiated={negotiated}",
                        scanned_at=_scanned_at,
                    ))
            except Exception as exc:
                logger.debug("Cipher probe error: %s", _scrub(exc, cred_ctx))

    # AUDIT-02: per-scan dedup set — each finding type is emitted at most once per
    # run_fuzz_scan call, regardless of how many operations match.  Keyed by the
    # service_detail literal (hsts_missing and, Phase 271 D-03, alg_confusion;
    # http_creds is spec-level and emitted once by run_fuzz_scan before dispatch,
    # Phase 266 D-07).
    _dedup_seen: set = set()

    # 271 review WR-01: HSTS is judged per run, on 2xx/3xx https responses only, and
    # the row is written after the loop if none of them carried the header. nginx's
    # add_header without ``always`` sends HSTS on 2xx/3xx only, so a fuzzed 400/404
    # without it says nothing about the API's real responses.
    hsts_judged = False
    hsts_present = False

    # Enumerate GET-only operations via schemathesis (FUZZ-02 guardrail 1)
    try:
        schema = schemathesis.openapi.from_dict(spec_dict)
        get_schema = schema.include(method="GET")

        for result in get_schema.get_all_operations():
            # Budget check (FUZZ-02 guardrail 2)
            if budget_used >= effective_budget:
                break

            # Only process successful schema results (Anti-Pattern: never call is_ok())
            if not isinstance(result, _SchemaOk):
                continue

            # WR-04: one malformed operation must not abort the whole fuzz loop.
            try:
                op = result.ok()
                case = op.as_strategy().example()
                kwargs = case.as_transport_kwargs(base_url=base_url)
            except Exception as exc:
                logger.debug("Skipping operation (case generation failed): %s", _scrub(exc, cred_ctx))
                continue

            url = kwargs.get("url", "")

            # Scope gate: validate BEFORE dispatch, no budget consumed on rejection (Pitfall 3 / T-96-04)
            scope_result = validate_external_url(url, allow_internal=allow_internal)
            if not scope_result.ok:
                logger.warning(
                    "Fuzz target URL rejected by scope gate (%s): %s",
                    scope_result.reason,
                    _scrub(url, cred_ctx),
                )
                continue  # skip — no budget consumed

            # Rate limit: acquire token BEFORE dispatch (FUZZ-02 guardrail 3)
            limiter.acquire()

            # Ensure a timeout is set
            kwargs.setdefault("timeout", 10)

            # SSRF-05 / D-03: pin to the validated IP so connect-time DNS cannot rebind.
            _dispatch_pinned = getattr(scope_result, "resolved_ip", "")
            if _dispatch_pinned:
                session.mount(url, PinnedIPAdapter(_dispatch_pinned))

            # record the status; do not follow redirects (the pinned adapter covers only the validated URL)
            kwargs["allow_redirects"] = False
            # Phase 266 D-01/D-02/D-06: operator credential on HTTPS base-host probes only,
            # merged into this request's kwargs (never the session, never the forged probe).
            kwargs = attach_credential(kwargs, cred_headers, cred_query, host)
            try:
                response = session.request(**kwargs)
                # Budget counter increments ONLY after successful dispatch (Pitfall 3)
                budget_used += 1
            except Exception as exc:
                # D-06 (TD-02): connection/request exceptions are a cascade-failure
                # signal — increment toward _CONSECUTIVE_5XX_LIMIT instead of
                # resetting, so timeout-only servers cannot escape the back-off.
                # safe_str scrubs any credential-bearing exception text (T-97-04).
                logger.warning(
                    "Fuzz request failed (failure %d/%d): %s",
                    consecutive_failures + 1,
                    _CONSECUTIVE_5XX_LIMIT,
                    _scrub(exc, cred_ctx),
                )
                consecutive_failures += 1
                if consecutive_failures >= _CONSECUTIVE_5XX_LIMIT:
                    logger.warning(
                        "REST fuzzer: %d consecutive failures (exceptions/5xx); pausing scan.",
                        _CONSECUTIVE_5XX_LIMIT,
                    )
                    break
                continue

            resp_status = getattr(response, "status_code", 0)
            resp_headers = getattr(response, "headers", {}) or {}

            # 5xx cascade tracker (FUZZ-02 guardrail 6)
            # D-06 (TD-02): consecutive_failures counts both 5xx and request
            # exceptions; resets only on genuine success response.
            if resp_status >= 500:
                consecutive_failures += 1
                if consecutive_failures >= _CONSECUTIVE_5XX_LIMIT:
                    logger.warning(
                        "REST fuzzer: %d consecutive failures (exceptions/5xx); pausing scan.", _CONSECUTIVE_5XX_LIMIT
                    )
                    break
            else:
                consecutive_failures = 0

            # ---- Crypto probes ----

            # HSTS probe (AUDIT-02: at most one row per scan, written after the loop)
            # Phase 271 D-04.1: only an https:// response can be missing HSTS. RFC 6797
            # section 8.1: a user agent ignores the header over plain HTTP, so its
            # absence there is not a finding (plaintext has its own rows).
            # 271 review WR-01: only 2xx/3xx responses are judged.
            # 271 review IN-08: a response whose headers are not a mapping is skipped
            # (not judged) instead of raising out of the loop and ending the run.
            if urlparse(url).scheme == "https" and 200 <= resp_status < 400:
                try:
                    missing = probe_hsts(resp_headers)
                except Exception as exc:
                    logger.debug("HSTS check skipped for one response: %s", _scrub(exc, cred_ctx))
                else:
                    hsts_judged = True
                    if not missing:
                        hsts_present = True

            # (TLS-downgrade + cipher probes are connection-level and run once before this
            # loop — see the CR-02 block above. Not repeated per request.)

            # (http_creds is spec-level since Phase 266 D-07: emitted once by run_fuzz_scan
            # from the spec before dispatch, never per dispatched URL.)

            # ---- Alg-confusion probe (FUZZ-04) ----
            if (
                run_alg_confusion
                and alg_confusion_bearer is not None
                and alg_confusion_pub_pem is not None
                and budget_used < effective_budget  # CR-01: this dispatch counts against budget
            ):
                forged = _forge_hs256_token(alg_confusion_bearer, alg_confusion_pub_pem)
                if forged is not None:
                    # Dispatch the forged token to this endpoint
                    alg_kwargs = {
                        "method": "GET",
                        "url": url,
                        "headers": {"Authorization": f"Bearer {forged.decode('utf-8')}"},
                        "timeout": 10,
                    }
                    # Scope gate for alg-confusion request
                    alg_scope = validate_external_url(url, allow_internal=allow_internal)
                    if alg_scope.ok:
                        limiter.acquire()
                        # SSRF-05 / D-03: pin to the validated IP (no connect-time rebind).
                        _alg_pinned = getattr(alg_scope, "resolved_ip", "")
                        if _alg_pinned:
                            session.mount(url, PinnedIPAdapter(_alg_pinned))
                        # record the status; do not follow redirects (the pinned adapter covers only the validated URL)
                        alg_kwargs["allow_redirects"] = False
                        try:
                            alg_resp = session.request(**alg_kwargs)
                            # CR-01: count the forged-token request against the budget ceiling.
                            budget_used += 1
                            alg_status = getattr(alg_resp, "status_code", 0)
                            # WR-01 / D-06: alg-confusion responses feed the combined
                            # failure cascade tracker too; consistent with main dispatch path.
                            if alg_status >= 500:
                                consecutive_failures += 1
                            else:
                                consecutive_failures = 0
                        except Exception as exc:
                            alg_status = None
                            logger.debug("Alg-confusion probe request failed: %s", _scrub(exc, cred_ctx))
                        # 271 review CR-01 / A-11: a 2xx to the forged token alone proves
                        # nothing; a public endpoint answers 2xx whatever token is sent.
                        # Send a control (the forged token with a bad signature) and count
                        # acceptance only when the control is refused with 401/403. The
                        # control goes out only for an operation whose forged request got
                        # a 2xx, until the row is written, so the forged-request count per
                        # run is unchanged. It counts against the budget like any request.
                        if (
                            alg_status is not None
                            and 200 <= alg_status < 300
                            and "alg_confusion" not in _dedup_seen
                            and budget_used < effective_budget
                        ):
                            limiter.acquire()
                            try:
                                ctrl_resp = session.request(
                                    method="GET",
                                    url=url,
                                    headers={"Authorization": f"Bearer {_control_token(forged)}"},
                                    timeout=10,
                                    allow_redirects=False,
                                )
                                budget_used += 1
                                ctrl_status = getattr(ctrl_resp, "status_code", 0)
                            except Exception as exc:
                                ctrl_status = None
                                logger.debug(
                                    "Alg-confusion control request failed: %s", _scrub(exc, cred_ctx)
                                )
                            if ctrl_status in (401, 403):
                                # Server refused a bad signature and accepted the token
                                # signed with its public key as the HMAC secret: CRITICAL.
                                # Phase 271 D-03 / A-02: one row per run. D-05 / A-11: the
                                # marker holds only the two status codes (T-96-06: no token).
                                _dedup_seen.add("alg_confusion")
                                findings.append(CryptoEndpoint(
                                    host=host,
                                    port=port,
                                    protocol="REST_FUZZ",
                                    service_detail="alg_confusion",
                                    severity=REST_FUZZ_SEVERITY["alg_confusion"],
                                    tls_enum_notes=(
                                        f"{REST_FUZZ_OBSERVED_PREFIX}"
                                        f"control={ctrl_status};forged={alg_status}"
                                    ),
                                    scanned_at=_scanned_at,
                                ))

    except Exception as exc:
        logger.error("REST fuzz scan error: %s", _scrub(exc, cred_ctx))

    # 271 review WR-01: one hsts_missing row when at least one 2xx/3xx https response
    # was judged and none of them carried the header (case-insensitive, D-04.1).
    if hsts_judged and not hsts_present and "hsts_missing" not in _dedup_seen:
        _dedup_seen.add("hsts_missing")
        findings.append(CryptoEndpoint(
            host=host,
            port=port,
            protocol="REST_FUZZ",
            service_detail="hsts_missing",
            # Phase 271 D-02: MEDIUM is the product's severity for a missing header.
            severity=REST_FUZZ_SEVERITY["hsts_missing"],
            tls_enum_notes=f"{REST_FUZZ_OBSERVED_PREFIX}https",
            scanned_at=_scanned_at,
        ))

    return findings
