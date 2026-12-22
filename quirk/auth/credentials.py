"""Ephemeral credential context for QU.I.R.K. authenticated scans (Phase 93).

Decision enforcement:
  D-04: Secret stored as bytearray; zeroed in close()/finally block.
  D-05: Zeroization is best-effort — Python GC may retain heap copies.
  D-14: Zero imports from quirk.scanner.* to prevent circular deps.

Public surface:
  CredentialContext.from_cli(...)  -> Optional[CredentialContext]
  CredentialContext.as_headers()   -> dict[str, str]
  CredentialContext.query_param()  -> tuple[str, str] | None
  CredentialContext.redact(text)   -> str   # Phase 266 D-04 value-based scrub
  CredentialContext.bearer_alg_state() -> tuple[str, str | None]   # Phase 230 DETECT-05
  CredentialContext.close()        -> None
"""
from __future__ import annotations

import base64
import getpass
import os
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import quote, quote_plus

from quirk.util.targets import (
    load_targets_file,
    TargetFileError,
    _BLOCKED_PREFIXES,
    RC_PATH_TRAVERSAL,
    RC_PATH_NOT_ALLOWED_PREFIX,
)
from quirk.util.safe_exc import safe_str  # noqa: F401  (required by the credential-surface import gate)

# D-14 enforcement note: NO imports from quirk.scanner.* below this line.
# quirk.util.* imports (targets, safe_exc) are permitted and required.


@dataclass
class CredentialContext:
    """In-memory credential holder for a single authenticated scan run.

    Secret is stored as bytearray (D-04). Call close() or use as a
    context manager to zero the buffer when the scan completes.

    Fields:
        scheme: one of "bearer" | "api_key_header" | "api_key_query" | "basic"
        _secret_buf: bytearray holding the secret (repr=False to prevent leakage)
        _header_name: custom header name for api_key_header scheme (repr=False)
        _query_param: query parameter name for api_key_query scheme (repr=False)
    """

    scheme: str  # "bearer" | "api_key_header" | "api_key_query" | "basic"
    _secret_buf: bytearray = field(default_factory=bytearray, repr=False, compare=False)
    _header_name: Optional[str] = field(default=None, repr=False)
    _query_param: Optional[str] = field(default=None, repr=False)

    def as_headers(self) -> dict[str, str]:
        """Materialize auth headers — str only at injection boundary (D-04).

        Returns {} for api_key_query scheme; query placement via query_param() (D-03).
        Basic: the secret is user:password and is base64-encoded here (RFC 7617).
        """
        # D-02/D-05: This decode materializes a new immortal str the GC controls and
        # close() cannot zero. The str-copy proliferation is explicitly accepted under
        # v5.1 D-05 (best-effort zeroization). Call is bounded: as_headers is invoked
        # once per scan_jwt_endpoint, i.e. once per endpoint per scan. (D-05)
        secret = self._secret_buf.decode("utf-8")
        if self.scheme == "bearer":
            return {"Authorization": f"Bearer {secret}"}
        if self.scheme == "api_key_header":
            return {self._header_name or "X-Api-Key": secret}
        if self.scheme == "basic":
            # RFC 7617: secret is user:password; encoded here (UTF-8), never by the operator.
            if ":" not in secret:
                raise ValueError(_BASIC_FORM_ERROR)
            token = base64.b64encode(secret.encode("utf-8")).decode("ascii")
            return {"Authorization": "Basic " + token}
        # api_key_query: secret goes on query string, never in headers (D-03)
        return {}

    def query_param(self) -> Optional[tuple[str, str]]:
        """Return (param_name, secret) for api_key_query scheme; None otherwise.

        The caller appends this to the URL query string — the secret never
        lands in a header (D-03).
        """
        if self.scheme != "api_key_query":
            return None
        # D-02/D-05: This decode materializes a new immortal str the GC controls and
        # close() cannot zero. The str-copy proliferation is explicitly accepted under
        # v5.1 D-05 (best-effort zeroization). Call is bounded: query_param is invoked
        # once per _get, i.e. once per endpoint per scan. (D-05)
        secret = self._secret_buf.decode("utf-8")
        return (self._query_param or "api_key", secret)

    def redact(self, text: object) -> str:
        """Replace every rendering of the live secret in ``text`` with ``REDACTED``.

        Phase 266 D-04 (redaction by value, not by shape). Covers the raw secret,
        its ``quote_plus`` and ``quote(safe="")`` URL forms, its ``repr()``-escaped
        form and whitespace-trimmed forms (code review 266 WR-01) and, for ``basic``,
        the base64 token exactly as ``as_headers()`` builds it. Longest variant
        first, so a form that contains another is replaced whole.

        After ``close()`` (buffer all ``\\x00``) or with an empty secret the text is
        returned unchanged. Nothing is cached on the object: the secret is decoded
        inside this call only (same accepted D-05 str-copy caveat as as_headers).
        Non-str input is ``str()``-ed first.
        """
        text = text if isinstance(text, str) else str(text)
        buf = self._secret_buf
        if not buf or not any(buf):
            return text
        try:
            raw = buf.decode("utf-8")
        except UnicodeDecodeError:
            return text
        variants = {raw, quote_plus(raw), quote(raw, safe="")}
        # Library error text may render the value escaped (``repr()``), and a
        # secret read from an env var or prompt can carry surrounding whitespace
        # or control characters, so the escaped and trimmed forms count too.
        stripped = raw.strip()
        variants.update({
            repr(raw)[1:-1],
            stripped,
            quote_plus(stripped),
            quote(stripped, safe=""),
        })
        if self.scheme == "basic":
            variants.add(base64.b64encode(raw.encode("utf-8")).decode("ascii"))
        for variant in sorted((v for v in variants if v), key=len, reverse=True):
            text = text.replace(variant, "REDACTED")
        return text

    def bearer_declared_alg(self) -> Optional[str]:
        """Return the DECLARED JWT algorithm of a bearer token, or None (Phase 94 TOKEN-02).

        For scheme == "bearer" only: decodes the JWT header (UNVERIFIED — signature is
        never checked) and returns the ``alg`` value (e.g. "RS256", "HS256", "none").
        Returns None for non-bearer schemes or when the token is not a JWT (opaque).

        Security: only the declared algorithm string is returned — the raw token is
        never returned, logged, or persisted. The token leaves this object only as
        metadata (the alg), satisfying TOKEN-02's "declared_algorithm (unverified)"
        contract without exposing the secret. The classification is non-enforced.
        """
        if self.scheme != "bearer":
            return None
        try:
            import jwt  # PyJWT (core dep); lazy import keeps module load light
            token = self._secret_buf.decode("utf-8")
            header = jwt.get_unverified_header(token)
            alg = header.get("alg")
            return str(alg) if alg else None
        except Exception:
            # Opaque (non-JWT) bearer token or malformed header — no declared alg.
            return None

    def bearer_alg_state(self) -> tuple[str, Optional[str]]:
        """Tri-state view of a bearer token's declared JWT algorithm (Phase 230 DETECT-05).

        Returns ``("declared", alg)``, ``("missing", None)`` (a JWT whose header has
        no alg) or ``("opaque", None)`` (non-bearer scheme, non-JWT, or any decode
        failure). ``bearer_declared_alg`` cannot tell missing from opaque.

        Security: only the alg string is returned; the raw token is never returned,
        logged, or persisted.
        """
        if self.scheme != "bearer":
            return ("opaque", None)
        try:
            import jwt  # PyJWT (core dep); lazy import keeps module load light
            token = self._secret_buf.decode("utf-8")
            header = jwt.get_unverified_header(token)
        except Exception:
            return ("opaque", None)
        alg = header.get("alg")
        if not alg:
            return ("missing", None)
        return ("declared", str(alg))

    def close(self) -> None:
        """Zero the secret buffer in place (best-effort, D-04/D-05)."""
        n = len(self._secret_buf)
        if n:
            self._secret_buf[:] = b"\x00" * n

    def __enter__(self) -> "CredentialContext":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @classmethod
    def from_cli(
        cls,
        *,
        bearer: Optional[str] = None,
        api_key: Optional[str] = None,
        api_key_query: Optional[str] = None,
        basic: Optional[str] = None,
    ) -> Optional["CredentialContext"]:
        """Build CredentialContext from CLI reference args (D-01/D-02).

        Each scheme arg is a REFERENCE, not a secret:
          - Empty string or "PROMPT" sentinel: interactive getpass prompt
          - Starts with "@": read file via load_targets_file path-traversal guard
          - any name present in the environment (D-01): read and delete the env var
            (prevents subprocess inheritance, PITFALLS Pitfall 1)
          - Anything else: raise ValueError with reference-usage guidance (teach
            the consultant the correct pattern; the error names the scheme and
            reference kind only, never the reference text)

        Precedence (D-02): prompt > env var > @file / flag-reference.
        Returns None when no scheme arg is supplied.
        """
        # Resolve in priority order: bearer, api_key, api_key_query, basic.
        # Only one scheme is active per call (first non-None wins for precedence).
        if bearer is not None:
            raw = _resolve_reference("bearer", bearer, prompt="Bearer token: ")
            return cls(
                scheme="bearer",
                _secret_buf=bytearray(raw.encode("utf-8")),
            )

        if api_key is not None:
            raw = _resolve_reference("api_key", api_key, prompt="API key (header): ")
            return cls(
                scheme="api_key_header",
                _secret_buf=bytearray(raw.encode("utf-8")),
                _header_name=None,  # defaults to X-Api-Key
            )

        if api_key_query is not None:
            raw = _resolve_reference("api_key_query", api_key_query, prompt="API key (query): ")
            return cls(
                scheme="api_key_query",
                _secret_buf=bytearray(raw.encode("utf-8")),
                _query_param="api_key",
            )

        if basic is not None:
            raw = _resolve_reference("basic", basic, prompt="Basic auth (user:password): ")
            if ":" not in raw:
                raise ValueError(_BASIC_FORM_ERROR)
            return cls(
                scheme="basic",
                _secret_buf=bytearray(raw.encode("utf-8")),
            )

        return None


_FILE_REF_PLACEHOLDER = "<@file reference>"

# Phase 230 / D-12: fixed text, never interpolates the resolved value.
_BASIC_FORM_ERROR = (
    "The 'basic' credential must resolve to user:password (QUIRK base64-encodes "
    "it); the resolved value contains no ':'. Do not pre-encode it."
)


def _resolve_reference(scheme: str, ref: str, *, prompt: str) -> str:
    """Resolve a credential reference to the raw secret string.

    Precedence (D-02): prompt > env var > @file / flag-reference.

    Args:
        scheme: credential scheme name (for error messages)
        ref: the reference string from the CLI arg
        prompt: prompt text for interactive getpass

    Returns:
        The resolved credential string.

    Raises:
        TargetFileError: if @file path fails traversal/prefix guard
        ValueError: if the ref is neither a known pattern nor a set env var
    """
    # 1. Empty string or "PROMPT" sentinel → interactive getpass (highest precedence)
    if ref == "" or ref == "PROMPT":
        return getpass.getpass(prompt)

    # 2. @file reference → load via the v4.8 hardened guard (D-13/D-14 / CR-09).
    #    Apply the same traversal + blocked-prefix checks as parse_target_tokens
    #    before delegating to load_targets_file.
    if ref.startswith("@"):
        file_path = ref[1:]
        _real = os.path.realpath(file_path)
        _cwd_real = os.path.realpath(os.getcwd())
        if not (_real.startswith(_cwd_real + os.sep) or _real == _cwd_real):
            raise TargetFileError(_FILE_REF_PLACEHOLDER, RC_PATH_TRAVERSAL) from None
        if any(_real.startswith(p) for p in _BLOCKED_PREFIXES):
            raise TargetFileError(_FILE_REF_PLACEHOLDER, RC_PATH_NOT_ALLOWED_PREFIX) from None
        try:
            return load_targets_file(file_path).strip()
        except TargetFileError as exc:
            raise TargetFileError(_FILE_REF_PLACEHOLDER, exc.reason) from None
        except OSError as exc:
            raise TargetFileError(_FILE_REF_PLACEHOLDER, type(exc).__name__) from None

    # 3. Env-var name → read and delete (prevents subprocess inheritance)
    if ref in os.environ:
        raw = os.environ[ref]
        del os.environ[ref]
        return raw

    # 4. Nothing matched: the message names only the scheme and the reference
    #    kind; the reference text is never interpolated.
    raise ValueError(
        f"Cannot resolve the {scheme!r} credential reference (kind: literal: "
        f"not an @file path, not a set environment variable, not a bare flag). "
        f"Pass one of: @<file-path>, the name of an environment variable that "
        f"holds the secret, or a bare flag for an interactive prompt. "
        f"Do not pass the secret value on the command line."
    )
