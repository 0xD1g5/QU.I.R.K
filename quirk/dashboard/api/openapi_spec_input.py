"""Browser-supplied OpenAPI spec input gates (Phase 250 / PARITY-10 / D-04, A-07).

``scan.openapi_spec_path`` may be a local file or a scope-gated URL. A browser
must never name a server filesystem path (Phase 198 D-04), so the dashboard
offers exactly two safe inputs:

* ``openapi_spec_url`` -- an http(s) URL whose host is one of the submitted
  target FQDNs, passing the trusted-targets policy and ``validate_external_url``.
* ``openapi_spec_upload`` -- base64 spec bytes, size-capped, strictly parsed,
  free of external ``$ref``; stored under a server-chosen name in the job dir.

Submit (``POST /api/jobs``) and preview (``GET /api/config/effective``) call the
same functions here so they cannot disagree. Error text never contains spec
content; a URL is echoed only through ``_redact_url_preview``.
"""
from __future__ import annotations

import base64
import binascii
import json
import re
from typing import List, Optional, Tuple
from urllib.parse import urlparse

import yaml

from quirk.util.yaml_strict import AliasNotAllowedError, safe_load_strict

# Decoded spec cap (D-04). The wire cap is derived so base64 length can be
# rejected by pydantic max_length before any decode work happens.
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_UPLOAD_B64_CHARS = ((MAX_UPLOAD_BYTES + 2) // 3) * 4 + 16

FIELD_URL = "openapi_spec_url"
FIELD_UPLOAD = "openapi_spec_upload"

_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class SpecInputError(ValueError):
    """A refusal for one of the two OpenAPI fields; ``field`` names it."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field
        self.message = message


def validate_spec_url_shape(url: str) -> str:
    """Pure shape check shared by the request model: http(s), host, no userinfo."""
    if not isinstance(url, str) or not url.strip():
        raise ValueError("openapi_spec_url must be an http(s) URL")
    value = url.strip()
    try:
        parsed = urlparse(value)
        host = parsed.hostname
        _ = parsed.port  # raises ValueError on a malformed port
    except ValueError:
        raise ValueError("openapi_spec_url is not a valid http(s) URL") from None
    if parsed.scheme not in ("http", "https") or not host:
        raise ValueError(
            "openapi_spec_url must be an http(s) URL; a server file path is "
            "not accepted from the dashboard (upload the spec instead)"
        )
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise ValueError("openapi_spec_url must not contain credentials")
    return value


def validate_spec_url_policy(
    url: str,
    target_tokens: List[str],
    trusted_targets: Optional[list],
    allow_internal: bool,
) -> None:
    """Scope / trust / SSRF gates. Raises SpecInputError(FIELD_URL, ...)."""
    from quirk.util.target_trust import is_target_trusted, refusal_message
    from quirk.util.url_allowlist import _redact_url_preview, validate_external_url

    try:
        value = validate_spec_url_shape(url)
    except ValueError as exc:
        raise SpecInputError(FIELD_URL, str(exc)) from None
    host = (urlparse(value).hostname or "").lower()
    allowed = {t.strip().lower() for t in target_tokens if t and "/" not in t}
    if host not in allowed:
        raise SpecInputError(
            FIELD_URL,
            "openapi_spec_url host must equal one of the scan targets "
            f"(a hostname or IP in Targets): {_redact_url_preview(value)!r}",
        )
    if trusted_targets:
        result = is_target_trusted(host, trusted_targets)
        if not result.ok:
            raise SpecInputError(FIELD_URL, refusal_message(result))
    vr = validate_external_url(value, allow_internal=allow_internal)
    if not vr.ok:
        raise SpecInputError(
            FIELD_URL,
            f"openapi_spec_url rejected ({vr.reason}): {vr.redacted_preview!r}",
        )


def decode_spec_upload(content_b64: str) -> Tuple[bytes, str]:
    """Decode and validate an uploaded spec. Returns ``(raw_bytes, ext)``.

    Raises SpecInputError(FIELD_UPLOAD, ...) with a content-free message.
    """
    from quirk.scanner.openapi_scanner import SpecParsingError, _assert_no_external_refs

    if len(content_b64) > MAX_UPLOAD_B64_CHARS:
        raise SpecInputError(FIELD_UPLOAD, "spec upload exceeds the 5 MiB limit")
    try:
        raw = base64.b64decode(content_b64, validate=True)
    except (binascii.Error, ValueError):
        raise SpecInputError(FIELD_UPLOAD, "spec upload is not valid base64") from None
    if not raw:
        raise SpecInputError(FIELD_UPLOAD, "spec upload is empty")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise SpecInputError(FIELD_UPLOAD, "spec upload exceeds the 5 MiB limit")

    doc = None
    ext = "yaml"
    try:
        doc = json.loads(raw)
        ext = "json"
    except (ValueError, RecursionError):
        try:
            # CR-01: no aliases. They let a sub-1 KB upload expand into an
            # exponential (or cyclic) object graph inside the request handler.
            doc = safe_load_strict(raw, allow_aliases=False)
        except AliasNotAllowedError:
            raise SpecInputError(
                FIELD_UPLOAD,
                "spec upload uses YAML aliases (*name), which are not accepted; "
                "expand them or upload the spec as JSON",
            ) from None
        except (yaml.YAMLError, ValueError, RecursionError):
            raise SpecInputError(
                FIELD_UPLOAD, "spec upload is not a valid JSON or YAML document"
            ) from None
    if not isinstance(doc, dict):
        raise SpecInputError(
            FIELD_UPLOAD, "spec upload must be a JSON or YAML mapping (an OpenAPI document)"
        )
    try:
        _assert_no_external_refs(doc)
    except SpecParsingError:
        raise SpecInputError(
            FIELD_UPLOAD,
            "spec upload contains external $ref entries; only intra-document "
            "refs (#/...) are permitted",
        ) from None
    except RecursionError:
        raise SpecInputError(
            FIELD_UPLOAD, "spec upload is nested too deeply to check"
        ) from None
    return raw, ext


def upload_display_name(filename: str) -> str:
    """Display-only name for the preview: control chars stripped, basename, capped."""
    name = _CONTROL_RE.sub("", filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    return name[:255] or "spec"


def http_detail(exc: SpecInputError) -> list:
    """422 detail in the pydantic shape so the frontend routes it by ``loc``."""
    return [{"type": "value_error", "loc": ["body", exc.field], "msg": exc.message}]
