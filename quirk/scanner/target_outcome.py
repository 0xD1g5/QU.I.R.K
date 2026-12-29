"""Phase 235.3 D-05: the single source for the per-target outcome shape.

Every connector scanner records, per configured target, one of seven outcome
kinds (answered / refused / missing_credentials / auth_failed /
unexpected_response / scanner_error / unreachable) into a ``TargetOutcomes`` sink; ``run_scan._classify_connector_outcomes`` turns
the sink into ``ran`` or a named ``skipped`` phase. Keeping the vocabulary, the
skip-reason mapping and the advisory categories in ONE module follows
``quirk/util/scanner_binaries.py``: hand-maintained parallel lists have drifted
repeatedly in this project.

The unexpected_response kind (Phase 238 D-09) is a target that answered with
something other than the expected document (an HTTP 404, an HTML login page,
XML that is not SAML metadata, JSON that is not a JWKS). It is a stronger fact
than a timeout, hence its priority directly after refused and before
unreachable.

The scanner_error kind (Phase 246 code review WR-04) is a target QUIRK could
not assess because its own probe library failed (an sslyze API error: an
AttributeError/TypeError/ImportError raised possibly before any connection).
It asserts nothing about the target, so it is not unexpected_response ("the
target answered"); it sits after unexpected_response and before unreachable.

Import discipline: stdlib plus ``quirk.util`` only. Optional-extra packages
(botocore, hvac, psycopg2, pymysql, ldap3, azure, google) are NEVER imported
here; exceptions are classified by ``type(exc).__mro__`` class names and
duck-typed attributes so the module imports on a minimal install.

Label contract: scanners record only against targets the closure supplied
(iterate the same raw list passed to ``TargetOutcomes(...)`` or use
``sole_target()``); they never rebuild a label. Targets are keyed by the RAW
configured value (``str()``-coerced); ``redact_target`` is display-only.
"""
from __future__ import annotations

import re
import struct
from dataclasses import dataclass
from typing import Dict, Final, Iterable, List, Optional, Tuple

from quirk.util.safe_exc import safe_str
from quirk.util.subprocess_input import image_ref_userinfo_end
from quirk.util.url_allowlist import (
    RC_CONSOLE_ENDPOINT,
    RC_INTERNAL_IP,
    RC_LINK_LOCAL,
    RC_LOOPBACK,
    RC_METADATA_SERVICE_IP,
    RC_SCHEME_PREFIX,
    _redact_url_preview,
)

OUTCOME_ANSWERED: Final[str] = "answered"
OUTCOME_REFUSED: Final[str] = "refused"
OUTCOME_MISSING_CREDENTIALS: Final[str] = "missing_credentials"
OUTCOME_AUTH_FAILED: Final[str] = "auth_failed"
OUTCOME_UNEXPECTED_RESPONSE: Final[str] = "unexpected_response"
OUTCOME_SCANNER_ERROR: Final[str] = "scanner_error"
OUTCOME_UNREACHABLE: Final[str] = "unreachable"
# Phase 247 D-11 (SCORE-14): input refused before any probe (malformed config
# entry, URL source target, invalid image ref / Kerberos name); a config fact,
# not a network fact.
OUTCOME_INVALID_CONFIG: Final[str] = "invalid_config"
OUTCOME_KINDS: Final[frozenset] = frozenset({
    OUTCOME_ANSWERED,
    OUTCOME_REFUSED,
    OUTCOME_MISSING_CREDENTIALS,
    OUTCOME_AUTH_FAILED,
    OUTCOME_UNEXPECTED_RESPONSE,
    OUTCOME_SCANNER_ERROR,
    OUTCOME_UNREACHABLE,
    OUTCOME_INVALID_CONFIG,
})

OUTCOME_TO_SKIP_REASON: Final[Dict[str, str]] = {
    OUTCOME_REFUSED: "internal-target-refused",
    OUTCOME_MISSING_CREDENTIALS: "missing-credentials",
    OUTCOME_AUTH_FAILED: "auth-failed",
    OUTCOME_UNEXPECTED_RESPONSE: "unexpected-response",
    OUTCOME_SCANNER_ERROR: "scanner-error",
    OUTCOME_UNREACHABLE: "failed",
    OUTCOME_INVALID_CONFIG: "invalid-config",
}

SKIP_REASON_TO_ADVISORY_CATEGORY: Final[Dict[str, str]] = {
    "internal-target-refused": "internal_target_refused",
    "auth-failed": "auth_failed",
    "missing-credentials": "missing_credentials",
    "failed": "targets_unreachable",
    "unexpected-response": "unexpected_response",
    "scanner-error": "scanner_error",
    "invalid-config": "invalid_input",
}

COVERAGE_SKIP_ADVISORY_CATEGORIES: Final[frozenset] = frozenset({
    "missing_extra",
    "missing_binary",
    *SKIP_REASON_TO_ADVISORY_CATEGORY.values(),
})

# Phase 245 SCORE-12 (D-06): the scan_error categories whose rows are coverage
# skips (an environment fact or the internal-target guard), not probe failures.
# Shared by Trends (_error_weight) and evidence (probe_error, which feeds the
# confidence ceiling); locked, do not copy it into either module (an identity
# test asserts both read this one object). Deliberately distinct from
# COVERAGE_SKIP_ADVISORY_CATEGORIES above, which also holds outage categories.
# Code review WR-01 (2026-12-02): coverage_gap (host OpenSSL < 3.5 cannot
# confirm PQC-hybrid; CBOM schema advisory) and privilege_fallback (liveness
# SYN pre-pass degraded to TCP connect on a non-root run) record a limit of
# the scanning host, not a target that failed to answer, so they join the set.
ADVISORY_ONLY_ERROR_CATEGORIES: Final[frozenset] = frozenset(
    {
        "missing_extra",
        "missing_binary",
        "internal_target_refused",
        "coverage_gap",
        "privilege_fallback",
        # Phase 247 D-13 (SCORE-14): every writer of invalid_input is a
        # never-probed row (container_scanner, source_scanner,
        # kerberos_scanner), so it is a config fact, not a probe failure.
        "invalid_input",
        # Phase 265 D-09 (DETECT-10): target hosts the email scanner did not
        # probe because none of their scanned ports answered. A configuration
        # limit of the scan (mail ports not in scan.ports_tls), not a failed
        # probe. Deliberately NOT in COVERAGE_SKIP_ADVISORY_CATEGORIES or
        # LIVENESS_PREPASS_CATEGORIES: scan_error_findings shows it on both
        # surfaces as one INFO coverage_gap notice.
        "email_hosts_not_probed",
        # Phase 277 D-02 (DETECT-15): the broker twin. Target hosts the broker
        # stage left out because no open port was found on them; a limit of
        # the scan, not a failed probe. Shown on both surfaces by
        # scan_error_findings as one INFO coverage_gap notice.
        "broker_hosts_not_probed",
    }
)

# Phase 257 SCORE-15 (D-13): the liveness pre-pass categories. A liveness_skip
# row (a host that did not answer the pre-pass) and a privilege_fallback row
# (the SYN pre-pass degraded to TCP connect on a non-root run) are never a
# finding on either surface; read by findings_evaluator.scan_error_findings.
# Disclosure stays in the report's undetermined-host breakdown and its
# privilege-fallback line. Locked, do not copy it into either module.
# Deliberately distinct from ADVISORY_ONLY_ERROR_CATEGORIES above, which holds
# privilege_fallback but not liveness_skip (liveness_skip still lowers
# confidence through probe_error).
LIVENESS_PREPASS_CATEGORIES: Final[frozenset] = frozenset(
    {"liveness_skip", "privilege_fallback"}
)

_FAILED_TARGETS_RE: Final = re.compile(r"^\d+ of (\d+) targets ")

# Phase 247 SCORE-13 (D-17, D-23): persisted marker on a coverage ADVISORY row.
# The value is ``f"{ADVISORY_COUNTED_BY_TARGET_ROWS}={k}"`` where k is the number
# of the advisory's failures already carried by a forwarded, counted per-target
# row. It lives in service_detail (a persisted column) because Trends reads
# stored rows. Label matching that fills k is implemented for the broker only.
ADVISORY_COUNTED_BY_TARGET_ROWS: Final[str] = "coverage-advisory:counted-by-target-rows"


def failed_target_count(detail: Optional[str]) -> Optional[int]:
    """Total target count N from a coverage-skip detail "<k> of <N> targets ...".

    Writer: ``run_scan._classify_connector_outcomes`` (every target failed, so
    N == the number of targets that did not answer). Frontend twin:
    ``NO_TARGET_ANSWERED_DETAIL`` in coverage-reason.ts. Returns None when the
    detail has no such prefix (e.g. the Vault missing-token advisory).
    """
    if not detail:
        return None
    m = _FAILED_TARGETS_RE.match(detail)
    return int(m.group(1)) if m else None


def advisory_rows_counted_elsewhere(ep) -> int:
    """k from the counted-by-target-rows marker on an ADVISORY row, else 0.

    SCORE-13 / D-17. Defensive: a non-str service_detail (e.g. a MagicMock), a
    non-ADVISORY row or an unparseable value all read as 0 (fail toward counting).
    """
    if getattr(ep, "protocol", None) != "ADVISORY":
        return 0
    detail = getattr(ep, "service_detail", None)
    prefix = ADVISORY_COUNTED_BY_TARGET_ROWS + "="
    if not isinstance(detail, str) or not detail.startswith(prefix):
        return 0
    try:
        k = int(detail[len(prefix):])
    except ValueError:
        return 0
    return k if k > 0 else 0


def is_advisory_only_error_row(ep) -> bool:
    """True when *ep*'s scan_error must not count as a probe failure.

    SCORE-13 / D-17: an advisory-only category, or a coverage ADVISORY whose
    every failure is already counted by its own per-target row, so one failure
    counts once. Read by both evidence.probe_error and trends._error_weight.
    """
    if getattr(ep, "scan_error_category", None) in ADVISORY_ONLY_ERROR_CATEGORIES:
        return True
    k = advisory_rows_counted_elsewhere(ep)
    if k <= 0:
        return False
    scan_error = getattr(ep, "scan_error", None)
    n = failed_target_count(scan_error if isinstance(scan_error, str) else None) or 1
    return k >= n


# P-14: a target that did not answer inside an otherwise-ran phase is a real
# scan error (trends may count it), deliberately NOT an advisory category.
PER_TARGET_ERROR_CATEGORY: Final[str] = "target_unanswered"

# P-06 priority (highest first) when no target answered and kinds are mixed.
# Phase 238 D-09: a wrong-document answer sits after refused, before unreachable.
_FAILURE_PRIORITY: Final[Tuple[str, ...]] = (
    OUTCOME_MISSING_CREDENTIALS,
    OUTCOME_AUTH_FAILED,
    OUTCOME_INVALID_CONFIG,  # Phase 247 D-11: a config fact outranks a network fact per target
    OUTCOME_REFUSED,
    OUTCOME_UNEXPECTED_RESPONSE,
    OUTCOME_SCANNER_ERROR,  # Phase 246 review WR-04
    OUTCOME_UNREACHABLE,
)

_NO_OUTCOME_DETAIL: Final[str] = "no outcome recorded by scanner"


class TargetOutcomeContractError(ValueError):
    """Label-contract violation. Scanners must re-raise it, never reclassify."""


def redact_target(raw) -> str:
    """Display label for *raw*: userinfo/query/fragment stripped, max 64. NEVER a key."""
    text = str(raw)
    if "://" not in text:
        # Scheme-less refs (container images, host:port) bypass urlsplit's
        # userinfo handling; drop a ``user:pass@``.  The user part ends where
        # the scanner says it does: a user part may hold "/", so splitting on
        # the first "/" first kept the password (5.29.3).  A user part with no
        # ":" is kept, since S/MIME and codesign targets are email addresses.
        # Query and fragment go first: urlparse never sees a scheme-less value,
        # and an "@" inside a query is not a user part.
        text = re.split(r"[?#]", text, maxsplit=1)[0]
        end = image_ref_userinfo_end(text)
        if end and ":" in text[:end - 1]:
            text = text[end:]
    return _redact_url_preview(text, max_len=64)


@dataclass(frozen=True)
class TargetOutcome:
    target: str  # redacted display label
    kind: str
    detail: str = ""
    row_emitted: bool = False


class TargetOutcomes:
    """Per-target outcome sink keyed by the raw configured value (str()-coerced)."""

    def __init__(self, expected: Iterable) -> None:
        self.expected: List[str] = []
        self.labels: Dict[str, str] = {}
        for raw in expected:
            key = str(raw)
            if key in self.labels:
                continue
            self.expected.append(key)
            self.labels[key] = redact_target(key)
        self._extras: List[str] = []
        # raw key -> list of (kind, detail, row_emitted) in record order
        self.items: Dict[str, List[Tuple[str, str, bool]]] = {}

    def record(
        self,
        target,
        kind: str,
        detail: str = "",
        *,
        row_emitted: bool = False,
        extra: bool = False,
    ) -> None:
        if kind not in OUTCOME_KINDS:
            raise ValueError(f"Unknown target outcome kind: {kind!r}")
        key = str(target)
        if key not in self.labels:
            if not extra:
                raise TargetOutcomeContractError(
                    f"target {redact_target(key)!r} is not in the expected set; "
                    "record against outcomes.expected / sole_target() or pass extra=True"
                )
            self.labels[key] = redact_target(key)
            self._extras.append(key)
        self.items.setdefault(key, []).append((kind, detail, row_emitted))

    def answered(self, target) -> None:
        self.record(target, OUTCOME_ANSWERED)

    def sole_target(self) -> str:
        if len(self.expected) != 1:
            raise TargetOutcomeContractError(
                f"sole_target() requires exactly one expected target, got {len(self.expected)}"
            )
        return self.expected[0]

    def resolved(self) -> List[TargetOutcome]:
        out: List[TargetOutcome] = []
        for key in [*self.expected, *self._extras]:
            label = self.labels[key]
            recs = self.items.get(key, [])
            if not recs:
                out.append(TargetOutcome(label, OUTCOME_UNREACHABLE, _NO_OUTCOME_DETAIL))
                continue
            if any(r[0] == OUTCOME_ANSWERED for r in recs):
                out.append(TargetOutcome(label, OUTCOME_ANSWERED))
                continue
            chosen = None
            for kind in _FAILURE_PRIORITY:
                for r in recs:
                    if r[0] == kind:
                        chosen = r
                        break
                if chosen is not None:
                    break
            assert chosen is not None
            out.append(TargetOutcome(label, chosen[0], chosen[1], chosen[2]))
        return out


# ---------------------------------------------------------------------------
# Exception / reason-code classifiers (pure; no optional-extra imports)
# ---------------------------------------------------------------------------

def outcome_for_url_guard(reason_code: str) -> Tuple[str, str]:
    if reason_code in (RC_LOOPBACK, RC_INTERNAL_IP, RC_LINK_LOCAL):
        return OUTCOME_REFUSED, reason_code
    if reason_code in (RC_METADATA_SERVICE_IP, RC_CONSOLE_ENDPOINT, RC_SCHEME_PREFIX):
        return OUTCOME_UNREACHABLE, f"refused: {reason_code} (always blocked)"
    return OUTCOME_UNREACHABLE, str(reason_code)


# Phase 241 D-11/D-13: client-library-internal DB errors (the library broke, not
# the network). Matched by class name so the module never imports a driver.
_DB_LIBRARY_INTERNAL_CLASSES: Final[frozenset] = frozenset({
    "InternalError", "InterfaceError",
})

_MISSING_CREDENTIAL_CLASSES: Final[frozenset] = frozenset({
    "NoCredentialsError", "PartialCredentialsError", "ProfileNotFound",
    "TokenRetrievalError", "SSOTokenLoadError", "UnauthorizedSSOTokenError",
    "CredentialRetrievalError", "CredentialUnavailableError",
    "DefaultCredentialsError",
})
AUTH_FAILED_CODES: Final[frozenset] = frozenset({
    "InvalidAccessKeyId", "SignatureDoesNotMatch", "InvalidClientTokenId",
    "ExpiredToken", "ExpiredTokenException", "UnrecognizedClientException",
    "AccessDenied", "AccessDeniedException",
    # 235.3 review A-WR-01: AWS EC2-style denial plus Azure ARM / Key Vault
    # RBAC denials and Azure token rejections.
    "UnauthorizedOperation", "AuthorizationFailed", "Forbidden",
    "InvalidAuthenticationToken", "ExpiredAuthenticationToken",
})
_IAM_PERMISSION_CODES: Final[frozenset] = frozenset({
    "AccessDenied", "AccessDeniedException", "UnauthorizedOperation",
    "AuthorizationFailed", "Forbidden",
})

# 235.3 review A-WR-02: DefaultAzureCredential / ChainedTokenCredential raise a
# plain ClientAuthenticationError carrying this sentence when no credential in
# the chain produced a token. Each "Attempted credentials" line that reports
# one of these markers is a credential that never attempted authentication
# (CredentialUnavailableError); a line without any marker is a credential that
# tried and was rejected, which ends the chain.
_AZURE_CHAIN_SENTENCE: Final[str] = "failed to retrieve a token from the included credentials"
_AZURE_UNAVAILABLE_MARKERS: Final[Tuple[str, ...]] = (
    "unavailable", "not found", "not installed", "could not be found",
    "requires the", "no accounts", "not fully configured", "not configured",
    "az login", "connect-azaccount", "azd auth login",
)


def _azure_chain_had_no_credentials(message: str) -> bool:
    if _AZURE_CHAIN_SENTENCE not in message:
        return False
    _head, sep, tail = message.partition("Attempted credentials:")
    if not sep:
        return "unavailable" in message.lower()
    attempts = []
    for line in tail.splitlines():
        line = line.strip()
        if not line or line.lower().startswith(("to mitigate", "visit https")):
            continue
        attempts.append(line.lower())
    if not attempts:
        return "unavailable" in message.lower()
    return all(any(m in a for m in _AZURE_UNAVAILABLE_MARKERS) for a in attempts)


def _http_status(exc: BaseException):
    """HTTP status of a GCP HttpError / Azure HttpResponseError (duck-typed)."""
    status = getattr(getattr(exc, "resp", None), "status", None)
    if status is None:
        status = getattr(exc, "status_code", None)
    try:
        return int(status) if status is not None else None
    except (TypeError, ValueError):
        return None


def _mro_names(exc: BaseException) -> List[str]:
    return [c.__name__ for c in type(exc).__mro__]


def _error_code(exc: BaseException) -> str:
    resp = getattr(exc, "response", None)
    if isinstance(resp, dict):
        err = resp.get("Error")
        if isinstance(err, dict) and err.get("Code"):
            return str(err["Code"])
    err_obj = getattr(exc, "error", None)
    code = getattr(err_obj, "code", None) if err_obj is not None else None
    if code:
        return str(code)
    code = getattr(exc, "code", None)
    return str(code) if isinstance(code, str) else ""


def outcome_for_cloud_exception(exc: BaseException) -> Tuple[str, str]:
    names = _mro_names(exc)
    if any(n in _MISSING_CREDENTIAL_CLASSES for n in names):
        return OUTCOME_MISSING_CREDENTIALS, safe_str(exc)
    if "ClientAuthenticationError" in names:
        try:
            message = str(getattr(exc, "message", None) or exc)
        except Exception:
            message = ""
        if _azure_chain_had_no_credentials(message):
            return (
                OUTCOME_MISSING_CREDENTIALS,
                "no Azure credential source available (DefaultAzureCredential chain "
                "exhausted: no environment credentials, az login, or managed identity)",
            )
        return OUTCOME_AUTH_FAILED, safe_str(exc)
    if "RefreshError" in names:
        # google.auth: expired / revoked ADC (invalid_grant) -- present but rejected.
        return OUTCOME_AUTH_FAILED, safe_str(exc)
    if "ClientError" in names or "HttpResponseError" in names:
        code = _error_code(exc)
        if code in AUTH_FAILED_CODES:
            if code in _IAM_PERMISSION_CODES:
                return (
                    OUTCOME_AUTH_FAILED,
                    "credentials lack a required IAM permission: " + safe_str(exc),
                )
            return OUTCOME_AUTH_FAILED, safe_str(exc)
    if "HttpError" in names or "HttpResponseError" in names:
        # googleapiclient.errors.HttpError (resp.status) / Azure HttpResponseError
        # (status_code) with no recognised error code: 401/403 is a denial.
        if _http_status(exc) in (401, 403):
            return (
                OUTCOME_AUTH_FAILED,
                "credentials lack a required permission: " + safe_str(exc),
            )
    return OUTCOME_UNREACHABLE, safe_str(exc)


def outcome_for_db_exception(exc: BaseException) -> Tuple[str, str]:
    detail = safe_str(exc)
    first = exc.args[0] if exc.args else None
    if first == 1045 or first == "1045":
        return OUTCOME_AUTH_FAILED, detail
    low = (str(exc) + " " + detail).lower()
    # 235.3 review A-WR-08: libpq's "fe_sendauth: no password supplied" is the
    # D-04 case (no password in config, .pgpass or PGPASSWORD); a pg_hba
    # rejection is the server answering and refusing this client.
    if "no password supplied" in low or "password is required" in low:
        return OUTCOME_MISSING_CREDENTIALS, detail
    if "no pg_hba.conf entry" in low:
        return OUTCOME_AUTH_FAILED, detail
    if "authentication failed" in low or "access denied" in low:
        return OUTCOME_AUTH_FAILED, detail
    # WR-03: REVOKE CONNECT hardening; the server answered and denied.
    if "permission denied for database" in low:
        return OUTCOME_AUTH_FAILED, detail
    # D-11/D-13: the client library broke (e.g. PyMySQL 1.2.1-1.2.3 caching_sha2
    # AttributeError), which says nothing about reachability.
    if isinstance(exc, (AttributeError, struct.error)) or any(
        n in _DB_LIBRARY_INTERNAL_CLASSES for n in _mro_names(exc)
    ):
        return OUTCOME_UNEXPECTED_RESPONSE, detail
    return OUTCOME_UNREACHABLE, detail


def outcome_for_vault_exception(exc: BaseException) -> Tuple[str, str]:
    if any(n in ("Unauthorized", "Forbidden") for n in _mro_names(exc)):
        return OUTCOME_AUTH_FAILED, safe_str(exc)
    return OUTCOME_UNREACHABLE, safe_str(exc)
