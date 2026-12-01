"""Subprocess input validators for QUIRK — Phase 57 / CR-02, CR-03.

Decision enforcement:
  D-02: sibling validators in one module — validate_repo_path (CR-02) +
        validate_image_ref (CR-03).
  D-03: ValidationResult shape (ok, reason, redacted_preview) — duplicated here
        from url_allowlist for module independence.
  D-08: redacted_preview strips control chars, truncates to 32 chars.

Public surface:
  validate_repo_path(p) -> ValidationResult
  validate_image_ref(r) -> ValidationResult
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Final


# ---------------------------------------------------------------------------
# ValidationResult
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ValidationResult:
    """Frozen result returned by validation functions.

    Intentionally re-defined here (not imported from url_allowlist) to keep
    this module independently testable and importable (D-02 / D-03).

    Attributes:
        ok: True when the input passed all checks.
        reason: Empty string when ok=True; a reason-code constant otherwise.
        redacted_preview: Empty string when ok=True; a <= 32-char, control-char-
            stripped preview of the rejected input otherwise.
    """

    ok: bool
    reason: str            # "" when ok=True; reason-code constant otherwise
    redacted_preview: str  # "" when ok=True; <=32-char preview otherwise


# ---------------------------------------------------------------------------
# Reason-code constants (D-03 — fixed enum, NOT free-form strings)
# ---------------------------------------------------------------------------

RC_SHELL_METACHAR: Final[str] = "shell_metachar"
RC_PATH_TRAVERSAL: Final[str] = "path_traversal"
RC_NONEXISTENT_PATH: Final[str] = "nonexistent_path"
RC_INVALID_IMAGE_REF: Final[str] = "invalid_image_ref"
RC_LEADING_DASH: Final[str] = "leading_dash"
RC_URL_NOT_SUPPORTED: Final[str] = "url_not_supported"
RC_PATH_SHAPED_REF: Final[str] = "path_shaped_ref"  # SSRF-03 / SP-04: path-shaped ref (e.g. etc/passwd) to syft
RC_IMAGE_REF_NOT_PLAIN: Final[str] = "image_ref_not_plain"  # not a plain registry reference; write host/repository:tag


# ---------------------------------------------------------------------------
# Internal constants
# ---------------------------------------------------------------------------

# Shell metacharacter set.  Matches semicolon, pipe, ampersand, dollar,
# backtick, angle brackets, glob chars, parens, backslash, and whitespace
# (including newline / carriage return) so that user-supplied paths and image
# refs cannot be used for command injection in subprocess.run invocations.
_SHELL_METACHARS: re.Pattern[str] = re.compile(r"[;|&$`<>*?()\\\s]")

# URL-shaped source targets: scheme://... or scp form user@host:path.
_URL_SCHEME_RE: re.Pattern[str] = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
_SCP_URL_RE: re.Pattern[str] = re.compile(r"^[^/\\\s@]+@[^/\\\s:]+:")

# OCI distribution-spec subset: [registry/]repo[:tag][@digest]
# Allowed chars: alnum, '.', '-', '_', '/', ':', '@'
# Starts with an alphanumeric character; max 255 chars total.
_IMAGE_REF_RE: re.Pattern[str] = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._\-/:@]{0,254}$")

# Source schemes other than a registry pull.  A reference that starts with one
# is refused in any letter case as a second layer: the scanner already asks
# syft for registry sources only, so the reference text never picks the source.
# The list follows the source schemes in ``syft scan --help`` plus the ones the
# binary also resolves.  Prefixes are stored lowercase and matched against the
# lowercased reference.  tests/test_connector_target_shape.py ties this tuple
# to the agreement test's syft scheme model at run time.
_LOCAL_REF_PREFIXES = (
    "dir:", "file:", "oci:", "docker-daemon:", "podman:", "docker-archive:",
    "oci-archive:", "oci-dir:", "singularity:", "docker:", "containerd:", "snap:",
    "image:", "local-file:", "local-directory:", "daemon:", "pull:",
    "containers-storage:",
)

# Registry-type scheme words, kept only to classify the syft scheme model in
# tests/test_connector_target_shape.py.  validate_image_ref does not consult
# this tuple: the plain-reference rule below keeps the accepted form to plain
# registry references, which syft parses under the scanner's argv and the trust
# gate reads.
_REGISTRY_SCHEME_PREFIXES = ("registry:", "oci-registry:", "oci-model:", "oci-model-registry:")

# Pattern for stripping ASCII control characters (D-08).
_CTRL_RE: re.Pattern[str] = re.compile(r"[\x00-\x1f\x7f]")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _truncate_preview(raw: str, max_len: int = 32) -> str:
    """Strip ASCII control characters from *raw* and truncate to *max_len* chars.

    Phase 172 D-03: renamed for honesty from this module's former, differently-
    named twin — this helper only truncates, it does not redact. Its inputs
    (filesystem paths, container image refs) are NOT URL-shaped: ``@`` and
    ``?`` are legal characters in both, and a ``@sha256:...`` digest would be
    mis-parsed as URL userinfo if run through URL-component-parsing logic
    (Phase 172 RESEARCH.md Pitfall 3). The body is deliberately unchanged from
    before the rename — only the name changed, so this twin no longer shares a
    name (and false behavioural promise) with
    ``quirk.util.url_allowlist``'s ``_redact_url_preview``, which does perform
    real URL-component stripping.

    Args:
        raw: The raw input string (path, image ref, …).
        max_len: Maximum length of the returned string (default 32 per D-08).

    Returns:
        A sanitised, truncated substring of *raw*.
    """
    cleaned = _CTRL_RE.sub("", raw)
    return cleaned[:max_len]


# An image digest tail, ``algorithm:hex``, as found after the ``@`` of
# ``repo@sha256:<hex>``.  Only the OCI digest algorithms are accepted, so a
# ``host:port`` that follows a user part is not mistaken for a digest.  Any
# other ``@`` in an image reference is registry user information
# (``user[:secret]@host``), which a plain registry reference never has.
# A digest is always the last part of a reference, so no ``/`` can follow it:
# an ``algorithm:hex`` with a path after it is a registry ``host:port``.  The
# first-slash guard alone is not enough, since a user part may hold a ``/``.
_DIGEST_TAIL_RE: re.Pattern[str] = re.compile(
    r"(?:sha256|sha384|sha512|blake3):[0-9A-Fa-f]+", re.IGNORECASE
)


def image_ref_userinfo_end(r: str) -> int:
    """Index just past the last ``@`` of *r* that does not start a digest, else 0.

    The one parser for where the user part of a scheme-less reference ends.
    ``target_outcome.redact_target`` and ``target_trust._registry_host`` use it
    too, so the label, the trust gate and the scanner agree (5.29.3).
    """
    first_slash = r.find("/")
    pos = r.rfind("@")
    while pos >= 0:
        is_digest = (
            (first_slash < 0 or pos > first_slash)
            and _DIGEST_TAIL_RE.match(r, pos + 1)
            and "/" not in r[pos + 1:]
        )
        if not is_digest:
            return pos + 1
        pos = r.rfind("@", 0, pos)
    return 0


_userinfo_end = image_ref_userinfo_end


def redact_image_ref_userinfo(r: str) -> str:
    """Return the image reference *r* without registry user information.

    Everything up to and including the last ``@`` that does not start an
    ``algorithm:hex`` digest is dropped, so a ``@sha256:...`` digest is kept.
    Use it for every preview, log line or result row built from an image
    reference.  ``_truncate_preview`` is not a substitute: it only truncates.
    """
    return r[_userinfo_end(r):]


def _image_ref_preview(r: str) -> str:
    """Redacted, control-character-free, truncated preview of an image reference."""
    return _truncate_preview(redact_image_ref_userinfo(r))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def validate_repo_path(p: str) -> ValidationResult:
    """Validate *p* is safe to pass to semgrep as a target path (CR-02).

    Rejects:
    - Paths starting with ``-`` → RC_LEADING_DASH (argv injection guard).
    - URL-shaped targets (``scheme://`` or ``user@host:path``) → RC_URL_NOT_SUPPORTED.
    - Paths containing ``..`` or empty string → RC_PATH_TRAVERSAL.
    - Paths containing shell metacharacters → RC_SHELL_METACHAR.
    - Paths that do not point to an existing directory → RC_NONEXISTENT_PATH.

    Check order: leading-dash → url → path-traversal → shell-metachar → existence.
    An empty string is caught by the ``p == ""`` branch of the path-traversal
    check (documented choice: prefer RC_PATH_TRAVERSAL over RC_SHELL_METACHAR
    since an empty path is semantically a traversal / missing target rather than
    a metacharacter injection attempt).

    Args:
        p: Repository path string to validate.

    Returns:
        ``ValidationResult(ok=True, ...)`` when the path is safe and exists.
        ``ValidationResult(ok=False, reason=<code>, redacted_preview=<snippet>)``
        otherwise.
    """
    if p.startswith("-"):
        return ValidationResult(False, RC_LEADING_DASH, _truncate_preview(p))

    if _URL_SCHEME_RE.match(p) or _SCP_URL_RE.match(p):
        return ValidationResult(False, RC_URL_NOT_SUPPORTED, "<url>")

    if ".." in p or p == "":
        return ValidationResult(False, RC_PATH_TRAVERSAL, _truncate_preview(p))

    if _SHELL_METACHARS.search(p):
        return ValidationResult(False, RC_SHELL_METACHAR, _truncate_preview(p))

    real = os.path.realpath(p)
    if ".." in real:
        return ValidationResult(False, RC_PATH_TRAVERSAL, _truncate_preview(p))
    if not os.path.isdir(real):
        return ValidationResult(False, RC_NONEXISTENT_PATH, _truncate_preview(p))

    return ValidationResult(True, "", "")


def validate_image_ref(r: str) -> ValidationResult:
    """Validate *r* is a safe OCI image reference (CR-03).

    Rejects:
    - Refs starting with ``-`` → RC_LEADING_DASH (argv injection guard).
    - Refs starting with any non-registry source scheme prefix in
      ``_LOCAL_REF_PREFIXES``, in any letter case → RC_INVALID_IMAGE_REF
      (second layer; the scanner asks syft for registry sources only).
    - Refs carrying registry user information (an ``@`` that does not start a
      digest, e.g. ``user@host/img``) → RC_IMAGE_REF_NOT_PLAIN.  Previews of
      every rejection drop that part.
    - Refs whose explicit registry part (the text before the first ``/``)
      carries a port that is not empty and not ASCII digits → RC_IMAGE_REF_NOT_PLAIN
      (write the plain registry reference ``host/repository:tag``).
    - Refs containing shell metacharacters → RC_SHELL_METACHAR.
    - Empty string or refs not matching the OCI distribution-spec regex →
      RC_INVALID_IMAGE_REF.

    Args:
        r: Image reference string to validate.

    Returns:
        ``ValidationResult(ok=True, ...)`` for valid OCI refs.
        ``ValidationResult(ok=False, reason=<code>, redacted_preview=<snippet>)``
        otherwise.
    """
    if r.startswith("-"):
        return ValidationResult(False, RC_LEADING_DASH, _image_ref_preview(r))

    if any(r.lower().startswith(p) for p in _LOCAL_REF_PREFIXES):
        return ValidationResult(False, RC_INVALID_IMAGE_REF, _image_ref_preview(r))

    if _SHELL_METACHARS.search(r):
        return ValidationResult(False, RC_SHELL_METACHAR, _image_ref_preview(r))

    if not _IMAGE_REF_RE.match(r):
        return ValidationResult(False, RC_INVALID_IMAGE_REF, _image_ref_preview(r))

    # Only plain registry references are accepted: an explicit registry part with
    # a non-empty, non-digit port is not one.  An empty port stays accepted
    # because syft's parser accepts it.
    if _userinfo_end(r):
        return ValidationResult(False, RC_IMAGE_REF_NOT_PLAIN, _image_ref_preview(r))
    if "/" in r:
        _registry_part = r.split("/", 1)[0]
        if ":" in _registry_part:
            _port = _registry_part.split(":", 1)[1]
            if _port and not (_port.isascii() and _port.isdigit()):
                return ValidationResult(False, RC_IMAGE_REF_NOT_PLAIN, _image_ref_preview(r))

    # SSRF-03 / SP-04: reject path-shaped refs (e.g. ``etc/passwd``) before syft.
    # OCI Distribution Spec registry-authority rule: when a ref contains ``/``, the
    # first segment is the registry host and MUST look like one — contain a ``.``
    # (domain) or ``:`` (host:port), or be the literal ``localhost``. A first
    # segment that is a bare word (``etc``, ``home``, ``tmp``, ``library``) is a
    # filesystem path, not a registry. Docker Hub two-part short-form
    # (``library/ubuntu``) is intentionally blocked here — use the bare name
    # (``ubuntu``) or a fully-qualified ref (``docker.io/library/ubuntu``).
    if "/" in r:
        first_seg = r.split("/", 1)[0]
        if "." not in first_seg and ":" not in first_seg and first_seg != "localhost":
            return ValidationResult(False, RC_PATH_SHAPED_REF, _image_ref_preview(r))

    return ValidationResult(True, "", "")
