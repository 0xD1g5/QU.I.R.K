"""Email TLS scanner — Phase 32 (v4.4 Data in Motion).

Covers all 7 standard email protocol ports via sslyze (primary) with
stdlib smtplib/imaplib/poplib fallback when sslyze fails or is absent.

Requirements: STRUCT-01, EMAIL-01..07, EMAIL-10
Reference: .planning/phases/32-email-scanner/32-RESEARCH.md (Pattern 1)

Reuses _pubkey_info() and _extract_sans() from quirk.scanner.tls_scanner —
does NOT duplicate them (D-10).
"""
import errno
import json
import ssl
import socket
import smtplib
import imaplib
import poplib
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import List, Optional, Tuple

from cryptography import x509
from cryptography.hazmat.backends import default_backend

from quirk.models import CryptoEndpoint
from quirk.logging_util import Logger
from quirk.scanner.tls_scanner import (  # D-10: reuse, do NOT duplicate
    _pubkey_info, _extract_sans, _relabel_rsa_pss,
)
from quirk.util.safe_exc import safe_str
from quirk.scanner.tls_suite_check import (  # Phase 278 D-19: the helper the broker uses
    TLS_SUITE_WEAK,
    encode_weak_names,
    judge_suite_commands,
    per_command_from_readings,
    read_suite_command,
    settle_doubts,
)
from quirk.scanner.sslyze_worker import (  # Phase 278 D-64: shared with the broker scanner
    PerHostCap,
    ProcessSlotsBusy,
    SlotsAbandoned,
    SlotUnavailable,
    SlotWaitExpired,
    Ticket,
    WorkerTimeout,
    run_in_daemon,
)
from quirk.scanner.sslyze_compat import (
    FALLBACK_API_ERROR,
    FALLBACK_ERROR,
    FALLBACK_NO_CONNECTIVITY,
    FALLBACK_NO_SSLYZE_SLOT,
    FALLBACK_NOT_CONCLUSIVE,
    FALLBACK_TIMED_OUT,
    SslyzeOutcome,
    classify_sslyze_exception,
    classify_sslyze_import_error,
)
from quirk.util.weak_crypto import (  # Phase 77 D-05 — closes scanners-protocol/IN-05
    is_pfs_cipher,
    is_weak_cipher_classification,
)

# Phase 265 D-01: bound at import time. Tests @patch the whole poplib module, and
# `except poplib.error_proto` would then become `except <MagicMock>` (TypeError).
_POP3_ERROR_PROTO = poplib.error_proto
# Phase 278-09b D-61: bound at import, because tests (and nothing else) replace whole library modules.
_SMTP_CONNECT_ERROR = smtplib.SMTPConnectError
_SMTP_SERVER_DISCONNECTED = smtplib.SMTPServerDisconnected
_IMAP_GREETING_ERRORS = (imaplib.IMAP4.abort, imaplib.IMAP4.error)
# The peer ended the connection without an answer (a close is SSLEOFError or SSLZeroReturnError inside a handshake).
_DROPPED_CONNECTION_ERRORS = (
    ConnectionResetError, ConnectionAbortedError, BrokenPipeError, ssl.SSLEOFError, ssl.SSLZeroReturnError,
)


# Phase 265 D-05 (DETECT-09): connect-time failures that mean nothing answered,
# by errno constant (macOS and Linux number them differently; a name missing on
# a platform is skipped). Windows socket codes come from the same errno module.
_UNREACHABLE_ERRNOS = frozenset(
    code for code in (
        getattr(errno, name, None)
        for name in (
            "ENETUNREACH", "EHOSTUNREACH", "ENETDOWN", "EHOSTDOWN",
            "WSAENETUNREACH", "WSAEHOSTUNREACH", "WSAENETDOWN", "WSAEHOSTDOWN",
        )
    )
    if code is not None
)
_REFUSED_ERRNOS = frozenset(
    code for code in (
        getattr(errno, name, None) for name in ("ECONNREFUSED", "WSAECONNREFUSED")
    )
    if code is not None
)


def _is_unreachable(exc: BaseException) -> bool:
    """True for a DNS failure or a no-route/host-down connect error (D-05).

    socket.gaierror is checked by type first: its errno is an EAI_* code, which
    can collide with an unrelated errno value.
    """
    if isinstance(exc, socket.gaierror):
        return True
    return getattr(exc, "errno", None) in _UNREACHABLE_ERRNOS


class _StartTlsNotOffered(Exception):
    """The mail server answered but its own capability list has no STARTTLS/STLS.

    Phase 265 D-01 (DETECT-08): raised by the STARTTLS fallback helpers before
    any upgrade is attempted, and recorded by _scan_one_fallback_email as the
    assessed tls_blocker_reason "STARTTLS_NOT_OFFERED" (no scan_error). The
    decision comes from the capability list, never from exception text, so a
    STARTTLS that is offered and then fails still stays a scan error.
    """


class _GreetingNotAnswered(Exception):
    """The connection was accepted but the server gave no usable greeting (Phase 278-09b D-61).

    Raised by the STARTTLS fallback helpers around the constructor of the client class only, which is exactly
    the greeting: an SMTP 4xx or a close before the banner, an IMAP BYE or close, a POP3 -ERR or close. Recorded
    as ``tls_blocker_reason = NOT_ANSWERED``. Not an OSError subclass, so the D-05 branch never classifies it.
    """


class _SmtpGreetingNotAccepted(Exception):
    """EHLO got a transient/malformed reply, or EHLO and HELO were both rejected.

    Phase 265 review WR-03: neither case confirms D-01's HELO-only server, so
    the row keeps a scan_error. Deliberately not an OSError subclass (unlike
    smtplib.SMTPResponseException), so the D-05 ``except OSError`` branch of
    ``_scan_one_fallback_email`` never catches it: the server answered, so the
    row belongs to the generic scan_error handler, not the unreachable/refused
    classification. (An SMTPResponseException would not be misread there
    either, since its errno is always None, but it would enter that branch.)
    """

# ---------------------------------------------------------------------------
# sslyze optional import (mirrors tls_scanner.py guard, plus
# ProtocolWithOpportunisticTlsEnum for STARTTLS port negotiation)
# ---------------------------------------------------------------------------
_SSLYZE_IMPORT_ERROR: Optional[ImportError] = None
try:
    from sslyze import (
        Scanner as SslyzeScanner,
        ServerScanRequest,
        ServerNetworkLocation,
        ScanCommand,
        ServerNetworkConfiguration,
        ScanCommandAttemptStatusEnum,
        ServerScanStatusEnum,
        ProtocolWithOpportunisticTlsEnum,
    )
    SSLYZE_AVAILABLE = True
except ImportError as _exc:
    SSLYZE_AVAILABLE = False
    _SSLYZE_IMPORT_ERROR = _exc  # Phase 246 review WR-02: classified below
    # Provide module-level names so tests can `patch("...email_scanner.SslyzeScanner")`
    # and so the EMAIL_PORTS table can reference ProtocolWithOpportunisticTlsEnum
    # without raising NameError when sslyze is absent.
    SslyzeScanner = None  # type: ignore[assignment]
    ServerScanRequest = None  # type: ignore[assignment]
    ServerNetworkLocation = None  # type: ignore[assignment]
    ScanCommand = None  # type: ignore[assignment]
    ServerNetworkConfiguration = None  # type: ignore[assignment]

    class ScanCommandAttemptStatusEnum:  # noqa: N801
        COMPLETED = "COMPLETED"
        ERROR = "ERROR"

    class ServerScanStatusEnum:  # noqa: N801
        COMPLETED = "COMPLETED"
        ERROR_NO_CONNECTIVITY = "ERROR_NO_CONNECTIVITY"

    class ProtocolWithOpportunisticTlsEnum:  # noqa: N801
        SMTP = "SMTP"
        IMAP = "IMAP"
        POP3 = "POP3"

_sslyze_warned = False
# Phase 246 code review WR-02: an sslyze that is installed but fails to
# import is api_error (marker + once-per-scan warning), not a silent
# "unavailable".
_SSLYZE_IMPORT_REASON, _SSLYZE_IMPORT_EXC_TYPE = classify_sslyze_import_error(
    _SSLYZE_IMPORT_ERROR
)


# ---------------------------------------------------------------------------
# EMAIL_PORTS table — exact 7 rows
# (port, protocol_label, service_detail_prefix, starttls_enum_or_None)
# ---------------------------------------------------------------------------
EMAIL_PORTS = [
    (25,  "SMTP-STARTTLS", "SMTP-STARTTLS",
        ProtocolWithOpportunisticTlsEnum.SMTP if SSLYZE_AVAILABLE else None),
    (465, "SMTPS",         "SMTPS",          None),   # implicit TLS
    (587, "SMTP-STARTTLS", "SMTP-STARTTLS",
        ProtocolWithOpportunisticTlsEnum.SMTP if SSLYZE_AVAILABLE else None),
    (143, "IMAP-STARTTLS", "IMAP-STARTTLS",
        ProtocolWithOpportunisticTlsEnum.IMAP if SSLYZE_AVAILABLE else None),
    (993, "IMAPS",         "IMAPS",          None),   # implicit TLS
    (110, "POP3-STARTTLS", "POP3-STARTTLS",
        ProtocolWithOpportunisticTlsEnum.POP3 if SSLYZE_AVAILABLE else None),
    (995, "POP3S",         "POP3S",          None),   # implicit TLS
]

# Phase 265 D-11: the scanner's own label set, exported so the resume filter in
# run_scan.py (and the evaluator/evidence pin tests) use the labels this module
# actually emits instead of a hand-maintained copy.
EMAIL_PROTOCOL_LABELS = frozenset(row[1] for row in EMAIL_PORTS)


# ---------------------------------------------------------------------------
# sslyze primary scanner
# ---------------------------------------------------------------------------

# Protocol attribute → (display_name, priority); higher priority wins for ep.tls_version
_EMAIL_PROTO_MAP = [
    ("tls_1_3_cipher_suites", "TLSv1.3", 4),
    ("tls_1_2_cipher_suites", "TLSv1.2", 3),
]

# Phase 278 D-19/D-30: the second step looks at TLS 1.0 and 1.1 for the suite verdict only. Their
# results move no stored field of the row (D-21): version, suite, flags and certificate come from step one.
_EMAIL_LEGACY_MAP = [
    ("tls_1_1_cipher_suites", "TLSv1.1", 2),
    ("tls_1_0_cipher_suites", "TLSv1.0", 1),
]
_EMAIL_STEP_ONE_ATTRS = tuple(a for a, _, _ in _EMAIL_PROTO_MAP)
_EMAIL_ALL_ATTRS = _EMAIL_STEP_ONE_ATTRS + tuple(a for a, _, _ in _EMAIL_LEGACY_MAP)
_EMAIL_VERSION_OF = {a: v for a, v, _ in _EMAIL_PROTO_MAP + _EMAIL_LEGACY_MAP}

# ---------------------------------------------------------------------------
# Deadline of one port (Phase 278 D-30, D-36, D-42, D-46)
#
# There was no overall email deadline: ``email_seconds`` is a network timeout of ONE connection, and a
# peer that stalls costs one timeout per handshake sslyze tries. The whole check of a port, from the
# start of ``scan_one_email`` to the returned row, now takes at most EMAIL_PORT_DEADLINE_SECONDS.
#
# Measured on loopback, by version of sslyze (review part A, A-IN-02: the figure depends on the version). With
# sslyze 6.3.1 step one (certificate, TLS 1.2, TLS 1.3) is about 170 connections, a clean server about 413 in all
# (step two, TLS 1.0 and 1.1, about 245), two at a time (per_server_concurrent_connections_limit=2). With
# sslyze 7.1.0, which sends up to 40 suites in one handshake, a server whose first step finds a weak suite costs
# 15, a clean one 33 and one that accepts nearly everything 76. On a link with a 100 ms round
# trip a STARTTLS connection costs about five round trips (TCP, EHLO, STARTTLS, a two-round-trip
# handshake) = 0.5 s, an implicit-TLS one three = 0.3 s. So on sslyze 6 a normal server needs about
# 170 * 0.5 / 2 = 42 s for step one and 413 * 0.5 / 2 = 103 s for both steps, on sslyze 7 a few seconds. 240 s is
# more than twice the sslyze 6 figure, and bounds a stalling server: a link at 250 ms on sslyze 6 (413 * 1.25 / 2 =
# 258 s) still gets step one but not always step two (verdict NULL, never wrong).
#
# D-64: the 240 s run from the grant of the port's sslyze worker, not from the start of its task. A host has seven
# ports and three workers, so a port may first wait for one (at most twice the deadline). The worst case of one
# port is that wait plus 240 s, and of one host whose ports all stall about 240 s plus the fallback reserve, as the
# workers of a stalling host are abandoned and its waiting ports are refused at once.
#
# D-46: the stdlib fallback is ONE handshake plus the STARTTLS dialogue. Its time, EMAIL_FALLBACK_RESERVE_
# SECONDS, is kept back: step one is stopped at deadline - reserve, so a server that stalls sslyze but
# answers one handshake still gives version, suite and certificate (verdict NULL). Step two uses the time
# up to the deadline and nothing is reserved after it: its row already exists.
# ---------------------------------------------------------------------------
EMAIL_PORT_DEADLINE_SECONDS = 240.0
EMAIL_FALLBACK_RESERVE_SECONDS = 20.0

# D-42: bound on what a stalled peer can leave behind. A step that misses the deadline is not killed
# (sslyze has no cancel): its daemon thread runs on until sslyze gives up by itself, each connection at
# most ``email_seconds`` long. Slots are taken when a worker starts and returned only when it really
# ends, so at most this many sslyze scans (each at most two connections open after its connectivity
# test) and this many fallback handshakes (one connection each) are alive in the whole process, however
# many ports stall. A task that finds no free slot inside its own deadline records no sslyze result.
EMAIL_MAX_SSLYZE_WORKERS = 64
EMAIL_MAX_FALLBACK_WORKERS = 64
_SSLYZE_SLOTS = threading.BoundedSemaphore(EMAIL_MAX_SSLYZE_WORKERS)
_FALLBACK_SLOTS = threading.BoundedSemaphore(EMAIL_MAX_FALLBACK_WORKERS)
# D-56: the confirmation handshakes of a port (at most four, each bounded by ``email_seconds``) run on
# their own daemon worker with their own slots, so a peer that stalls them leaves a bounded number behind.
EMAIL_MAX_CONFIRM_WORKERS = 32
_CONFIRM_SLOTS = threading.BoundedSemaphore(EMAIL_MAX_CONFIRM_WORKERS)

# D-57: a host has seven ports and an abandoned worker lives for minutes, so nine stalling hosts were
# enough to take all 64 workers and deny every other host an sslyze run. A host now keeps at most this
# many workers (live or abandoned) of each kind; with 64 workers about 21 hosts must stall at once
# before another host finds none. A port that finds no worker records FALLBACK_NO_SSLYZE_SLOT (not
# "no_connectivity"), and the driver prints one warning naming the count and the ports.
EMAIL_MAX_SSLYZE_PER_HOST = 3
# tls_blocker_reason of a port that could not be assessed because no worker was free for the built-in check.
# What is known is only that: sslyze may or may not have run and connected for it (it did, and timed out,
# when the fallback slots were the ones exhausted), so the row claims nothing about the server.
NOT_ASSESSED = "NOT_ASSESSED"
# Phase 278-09b D-61: the server accepted the connection and did not greet (an SMTP 4xx, an IMAP BYE, a POP3 -ERR, or a
# close before any greeting): a mail server limiting connections. Nothing is known about its TLS, so the row is an
# unanswered probe, like a timeout: no charge, no finding, never a closure. A refusal in the middle of the dialogue
# keeps its scan_error (Phase 265 WR-03).
NOT_ANSWERED = "NOT_ANSWERED"
# Every port of a host gets its one fallback handshake as far as the host's own cap goes, so the cap of the
# fallback is derived from the number of ports and never refuses a port (a refused port would be recorded
# as never assessed). The process-wide _FALLBACK_SLOTS (64) stays the bound. Measured (tests/
# test_email_fallback_drip_278.py): a peer that drips a byte at a time used to hold its worker for as long
# as it dripped, because the library timeouts are per recv; an abandoned fallback now has its connection
# shut down at the deadline and ends, returning its slot, within a second of it, in every phase. So an
# abandoned fallback does not accumulate. The pool of ``motion_concurrency`` (default 50) tasks holds at
# most one live fallback worker per task, 50 of the 64 slots, so one scan cannot exhaust them; only other
# concurrent scans in the process can, and a port that then finds none is named NOT_ASSESSED.
# NOT covered: the sslyze workers and the confirmation worker (_handshake) use sslyze's own connection, whose
# timeout is also per socket operation, so a dripping peer can hold one past its deadline; they are bounded
# only by the per-host caps (3 and 2) and the process slots (64 and 32). Ledger item, see the 278-06 SUMMARY.
EMAIL_MAX_FALLBACK_PER_HOST = len(EMAIL_PORTS)
EMAIL_MAX_CONFIRM_PER_HOST = 2


# Phase 278 D-64: the bounded daemon worker is shared with the broker scanner (quirk/scanner/sslyze_worker.py).
# The old private names stay, so tests and callers that use them are unaffected.
_WorkerTimeout = WorkerTimeout
_SlotUnavailable = SlotUnavailable
_SlotWaitExpired = SlotWaitExpired
_SlotsAbandoned = SlotsAbandoned
_Ticket = Ticket
_PerHostCap = PerHostCap
_run_in_daemon = run_in_daemon


_SSLYZE_HOST_CAP = _PerHostCap(EMAIL_MAX_SSLYZE_PER_HOST)
_FALLBACK_HOST_CAP = _PerHostCap(EMAIL_MAX_FALLBACK_PER_HOST)
_CONFIRM_HOST_CAP = _PerHostCap(EMAIL_MAX_CONFIRM_PER_HOST)


def _cap_key(host, port):
    """The key a port's workers are counted under: its host (tests map ports to host labels)."""
    return str(host).lower()


def _fallback_reserve() -> float:
    """Seconds kept back for the one fallback handshake (a quarter of the deadline at most)."""
    return min(EMAIL_FALLBACK_RESERVE_SECONDS, EMAIL_PORT_DEADLINE_SECONDS / 4.0)


# Phase 278 D-64 (review A-WR-01): the deadline of a port starts when its per-host sslyze worker is granted, not
# when its task starts. A host has seven ports and three workers, so four ports wait for one, and a wait is
# no sign of a slow server: counted from the start, a healthy host far away lost the weak suites of the ports that
# waited. The wait for a worker has its own bound, twice the deadline, and its own warning (``_report_no_slot``).
EMAIL_SLOT_WAIT_FACTOR = 2.0

# Why a port got no sslyze worker (``_PortBudget.slot_cause``), told apart for the warning.
SLOT_CAUSE_WAITED = "waited"  # the host's other ports kept its workers busy for the whole bound
SLOT_CAUSE_STALLED = "stalled"  # every worker of the host was abandoned: its ports stalled
SLOT_CAUSE_PROCESS = "process"  # the process-wide limit of workers was reached


class _PortBudget:
    """The time of one mail port (D-64): ``deadline_at`` is None until the port's first sslyze worker is
    granted, then ``EMAIL_PORT_DEADLINE_SECONDS`` after the grant. ``slot_cause`` says why no worker came."""

    __slots__ = ("deadline_at", "slot_cause", "slot_wait")

    def __init__(self) -> None:
        self.deadline_at = None
        self.slot_cause = None
        self.slot_wait = EMAIL_SLOT_WAIT_FACTOR * EMAIL_PORT_DEADLINE_SECONDS  # read when the port starts

    def granted(self) -> float:
        """Called once the worker is granted: starts the deadline and returns how long step one may run
        (up to the deadline, minus the time kept back for the built-in check, D-46)."""
        if self.deadline_at is None:
            self.deadline_at = time.monotonic() + EMAIL_PORT_DEADLINE_SECONDS
        return self.deadline_at - _fallback_reserve() - time.monotonic()

    def fallback_wait(self) -> float:
        """The time the built-in check may take: what is left of the deadline, or, when no worker was ever
        granted (the clock never started), the time kept back for it."""
        if self.deadline_at is None:
            if self.slot_cause is not None:
                return _fallback_reserve()  # a long wait for a worker is over: the deadline never started
            self.deadline_at = time.monotonic() + EMAIL_PORT_DEADLINE_SECONDS  # sslyze never asked for a worker
        return self.deadline_at - time.monotonic()


def _sslyze_request(host: str, port: int, starttls_enum, timeout: int, commands):
    net_cfg_kwargs = {
        "tls_server_name_indication": host,
        "network_timeout": timeout,
    }
    if starttls_enum is not None:
        net_cfg_kwargs["tls_opportunistic_encryption"] = starttls_enum
    return ServerScanRequest(
        server_location=ServerNetworkLocation(hostname=host, port=port),
        network_configuration=ServerNetworkConfiguration(**net_cfg_kwargs),
        scan_commands=commands,
    )


def _sslyze_results(request, wait):
    """The results of one sslyze request (``_WorkerTimeout`` when they do not come in time).

    ``wait`` is a number of seconds for the wait for a worker and the run together, or a ``_PortBudget`` (D-64):
    the wait for a worker is then bounded by ``budget.slot_wait``, the budget's deadline starts when the worker
    is granted and the run is bounded by it. A refusal records its cause in the budget."""

    def _run():
        scanner = SslyzeScanner(per_server_concurrent_connections_limit=2)
        scanner.queue_scans([request])
        return list(scanner.get_results())

    location = request.server_location
    key = _cap_key(location.hostname, location.port)
    if not isinstance(wait, _PortBudget):
        return _run_in_daemon(_run, wait, _SSLYZE_SLOTS, "quirk-email-sslyze", _SSLYZE_HOST_CAP, key)
    try:
        return _run_in_daemon(
            _run, 0.0, _SSLYZE_SLOTS, "quirk-email-sslyze", _SSLYZE_HOST_CAP, key,
            acquire_wait=wait.slot_wait, after_grant=wait.granted,
        )
    except _SlotsAbandoned:
        wait.slot_cause = SLOT_CAUSE_STALLED
        raise
    except ProcessSlotsBusy:
        wait.slot_cause = SLOT_CAUSE_PROCESS
        raise
    except _SlotWaitExpired:
        wait.slot_cause = SLOT_CAUSE_WAITED
        raise


def _enumerate_legacy_versions(host, port, starttls_enum, timeout, wait, logger=None):
    """Step two (D-30): TLS 1.0 and 1.1 only, as one more sslyze request. ``({attr: reading}, result)``
    of the commands that completed; ``({}, None)`` when nothing came back in time. Never raises: a
    failure here can only leave the verdict of the row NULL (D-46)."""
    try:
        request = _sslyze_request(
            host, port, starttls_enum, timeout,
            {ScanCommand.TLS_1_0_CIPHER_SUITES, ScanCommand.TLS_1_1_CIPHER_SUITES},
        )
        results = _sslyze_results(request, wait)
        if not results or results[0].scan_status != ServerScanStatusEnum.COMPLETED:
            return {}, None
        scan = results[0].scan_result
        readings = {}
        for attr, _, _ in _EMAIL_LEGACY_MAP:
            reading = read_suite_command(getattr(scan, attr, None), ScanCommandAttemptStatusEnum.COMPLETED)
            if reading is not None:
                readings[attr] = reading
        return readings, results[0]
    except _WorkerTimeout:
        if logger:
            logger.v(f"email TLS 1.0/1.1 step for {host}:{port} did not finish in time; verdict stays NULL")
    except Exception as exc:
        if logger:
            logger.v(f"email TLS 1.0/1.1 step for {host}:{port} failed ({type(exc).__name__}); verdict stays NULL")
    return {}, None


def _location_of(server_result) -> tuple:
    """``(host, port)`` of an sslyze server result, for the per-host cap (never raises)."""
    try:
        return server_result.server_location.hostname, server_result.server_location.port
    except Exception:
        return "unknown", 0


def _settle_in_time(server_result, readings, deadline_at, control_from=None) -> dict:
    """D-56 confirmation of the flagged suites in doubt, inside the port's deadline. ``{}`` when nothing
    is in doubt; ``None`` per command when the confirmation did not finish in time or failed."""
    pending = [a for a, r in readings.items() if r is not None and r.doubtful]
    if not pending:
        return {}
    try:
        return _run_in_daemon(
            lambda: settle_doubts(server_result, readings, deadline_at=deadline_at, control_from=control_from),
            deadline_at - time.monotonic(), _CONFIRM_SLOTS, "quirk-email-confirm",
            _CONFIRM_HOST_CAP, _cap_key(*_location_of(server_result)),
        )
    except Exception:  # _WorkerTimeout, or anything else: the verdict can only stay NULL (or weak)
        return {a: None for a in pending}


def _scan_one_sslyze_email(
    host: str,
    port: int,
    starttls_enum,
    timeout: int,
    logger: Optional[Logger] = None,
    *,
    outcome: Optional[SslyzeOutcome] = None,
    deadline_at: Optional[float] = None,
    budget: Optional["_PortBudget"] = None,
) -> Optional[CryptoEndpoint]:
    """Primary TLS probe via sslyze.

    Returns a populated CryptoEndpoint on success, None on any failure
    (so the caller falls back to the stdlib path). Per D-03,
    ConnectionRefusedError is silent at DEBUG.

    Phase 278: step one (certificate, TLS 1.2, TLS 1.3) is stopped at ``deadline_at`` minus the
    fallback reserve (D-46), a stop counts as a failed probe. The verdict ``tls_suite_check`` and the
    weak names come from the same helper the broker uses; TLS 1.0 and 1.1 are a second step, only
    when step one finished both commands and found nothing weak (D-30).
    """
    global _sslyze_warned

    if SslyzeScanner is None:
        if not _sslyze_warned:
            if logger:
                logger.v(
                    "sslyze failed to import (a core dependency; "
                    "reinstall quirk-scanner) for full cipher enumeration "
                    "(stdlib fallback in use)"
                )
            _sslyze_warned = True
        if outcome is not None:
            outcome.reason = _SSLYZE_IMPORT_REASON
            outcome.exc_type = _SSLYZE_IMPORT_EXC_TYPE
        return None

    # D-64: with no fixed ``deadline_at`` the clock of the port starts when its sslyze worker is granted
    # (``budget``); a caller that passes ``deadline_at`` keeps the old fixed deadline.
    if deadline_at is None and budget is None:
        budget = _PortBudget()

    try:
        scan_request = _sslyze_request(
            host, port, starttls_enum, timeout,
            {
                ScanCommand.CERTIFICATE_INFO,
                ScanCommand.TLS_1_2_CIPHER_SUITES,
                ScanCommand.TLS_1_3_CIPHER_SUITES,
            },
        )

        try:
            if budget is not None:
                results = _sslyze_results(scan_request, budget)
                if budget.deadline_at is None:  # a replaced _sslyze_results never asked for a worker
                    budget.granted()
                deadline_at = budget.deadline_at
            else:
                results = _sslyze_results(scan_request, deadline_at - _fallback_reserve() - time.monotonic())
        except _SlotUnavailable:
            # D-57: sslyze never ran for this port (its host holds its share of workers, or the
            # process limit is reached): its own reason, so it is not read as a stalled server.
            if logger:
                logger.v(f"no sslyze worker free for {host}:{port} — using fallback")
            if outcome is not None:
                outcome.reason = FALLBACK_NO_SSLYZE_SLOT
            return None
        except _WorkerTimeout:
            # D-42/D-46: the step is left running on its daemon thread; the caller gets the time
            # reserved for one fallback handshake. D-64: its own reason (sslyze_timeout), not no_connectivity,
            # which would read as a closed port; the fallback row carries what the built-in check found.
            if logger:
                logger.v(f"sslyze for {host}:{port} did not finish in time — using fallback")
            if outcome is not None:
                outcome.reason = FALLBACK_TIMED_OUT
            return None
        if not results:
            if outcome is not None:
                outcome.reason = FALLBACK_ERROR
            return None

        server_result = results[0]
        if server_result.scan_status != ServerScanStatusEnum.COMPLETED:
            if logger:
                logger.v(f"sslyze ERROR for {host}:{port} — using fallback")
            if outcome is not None:
                outcome.reason = FALLBACK_NO_CONNECTIVITY
            return None

        scan = server_result.scan_result

        ep = CryptoEndpoint(
            host=host,
            port=port,
            protocol="",  # set by orchestrator
        )

        # ----------------------------------------------------------------
        # Cipher suites per protocol (TLS 1.2 + 1.3 stored on the row)
        # ----------------------------------------------------------------
        accepted_by_version: dict = {}
        all_accepted_ciphers: List[str] = []
        pfs_supported = False
        weak_present = False
        highest_version: Optional[str] = None
        highest_priority = -999
        readings: dict = {}

        for attr, version_label, priority in _EMAIL_PROTO_MAP:
            attempt = getattr(scan, attr, None)
            if attempt is None:
                continue
            reading = read_suite_command(attempt, ScanCommandAttemptStatusEnum.COMPLETED)
            if reading is None:
                continue
            readings[attr] = reading  # D-56: what each refusal proves is judged below, not here
            names = list(reading.names)
            if names:
                accepted_by_version[version_label] = names
                all_accepted_ciphers.extend(names)
                if priority > highest_priority:
                    highest_priority = priority
                    highest_version = version_label
                for cipher_name in names:
                    if is_pfs_cipher(cipher_name):
                        pfs_supported = True
                    if is_weak_cipher_classification(cipher_name):
                        weak_present = True

        # ----------------------------------------------------------------
        # Phase 278-09b D-61: did this run observe the port at all? sslyze connected, but a server limiting
        # connections refuses every probe and sslyze still reports the scan COMPLETED with nothing accepted.
        # When no TLS version command (1.2, 1.3) ended conclusively (a TLS alert or protocol error, or a refusal
        # confirmed by D-56) and no suite was accepted, the run proved nothing: the row would carry no version,
        # no verdict, no error and no blocker, and the scorer would read it as "STARTTLS missing". Return to
        # the built-in check, with a reason of its own. A server that conclusively refuses 1.2 and 1.3 (it speaks
        # only 1.0/1.1, D-40) finished both commands and is not such a row. The confirmation (D-56) is the
        # same one the verdict below needs, so a normal server costs no extra connection.
        # ----------------------------------------------------------------
        settled_step_one = None
        try:
            settled = _settle_in_time(server_result, readings, deadline_at)
            per_command, partial_weak = per_command_from_readings(readings, settled)
            settled_step_one = (per_command, partial_weak)
        except Exception as exc:
            if logger:
                logger.v(f"email suite confirmation for {host}:{port} failed ({type(exc).__name__}); verdict left NULL")
        if not accepted_by_version and not (settled_step_one and settled_step_one[1]) and (
            settled_step_one is None  # the confirmation itself failed: nothing is known either
            or not any(
                # A finished command with dropped probes of unflagged suites (all of TLS 1.3) is no answer,
                # unless the confirmation found an accepted (weak) suite in it: that is always kept.
                settled_step_one[0].get(attr)
                or (attr in settled_step_one[0] and not readings[attr].unconfirmed)
                for attr in _EMAIL_STEP_ONE_ATTRS
            )
        ):
            if logger:
                logger.v(f"sslyze concluded nothing for {host}:{port} — using fallback")
            if outcome is not None:
                outcome.reason = FALLBACK_NOT_CONCLUSIVE
            return None

        ep.tls_version = highest_version
        ep.cipher_suite = (
            accepted_by_version[highest_version][0] if highest_version else None
        )
        ep.tls_pfs_supported = pfs_supported
        ep.tls_weak_ciphers_present = weak_present

        # ----------------------------------------------------------------
        # Certificate info
        # ----------------------------------------------------------------
        try:
            cert_attempt = scan.certificate_info
            if cert_attempt.status == ScanCommandAttemptStatusEnum.COMPLETED:
                deployment = cert_attempt.result.certificate_deployments[0]
                leaf = deployment.received_certificate_chain[0]

                try:
                    ep.cert_subject = leaf.subject.rfc4514_string()
                except Exception:
                    pass
                try:
                    ep.cert_issuer = leaf.issuer.rfc4514_string()
                except Exception:
                    pass
                try:
                    ep.cert_sans = _extract_sans(leaf)
                except Exception:
                    pass
                try:
                    sig = leaf.signature_hash_algorithm
                    ep.cert_sig_alg = sig.name if sig else "unknown"
                except Exception:
                    pass
                try:
                    pubkey = leaf.public_key()
                    alg, size = _pubkey_info(pubkey)
                    alg = _relabel_rsa_pss(leaf, alg)  # Phase 277 D-12
                    ep.cert_pubkey_alg = alg
                    ep.cert_pubkey_size = size
                except Exception:
                    # MagicMock public_key() may not match _pubkey_info isinstance checks
                    try:
                        size = leaf.public_key().key_size
                        if isinstance(size, int):
                            ep.cert_pubkey_size = size
                    except Exception:
                        pass
        except Exception:
            pass

        # ----------------------------------------------------------------
        # Suite verdict (Phase 278 D-19, D-30, D-38, D-46). The row above is complete; nothing below
        # can change one of its stored fields, so a failure here only leaves the verdict NULL.
        # ----------------------------------------------------------------
        try:
            # D-56: a reset, close or timeout is not a refusal. The flagged suites in doubt are confirmed
            # (inside the deadline, once, above); a command that stays in doubt is not finished, so never 'clean'.
            if settled_step_one is None:
                raise RuntimeError("the confirmation of step one failed")
            per_command, partial_weak = settled_step_one
            first = judge_suite_commands(per_command, _EMAIL_STEP_ONE_ATTRS, _EMAIL_VERSION_OF, partial_weak)
            if first.verdict == TLS_SUITE_WEAK:
                judged = first  # weak without step two (D-30), whatever else did not finish
            elif set(_EMAIL_STEP_ONE_ATTRS) <= first.finished:
                legacy, legacy_result = _enumerate_legacy_versions(
                    host, port, starttls_enum, timeout,
                    deadline_at - time.monotonic(), logger,
                )
                legacy_settled = _settle_in_time(legacy_result, legacy, deadline_at, control_from=readings)
                legacy_per, legacy_partial = per_command_from_readings(legacy, legacy_settled)
                judged = judge_suite_commands(
                    {**per_command, **legacy_per}, _EMAIL_ALL_ATTRS, _EMAIL_VERSION_OF,
                    partial_weak | legacy_partial,
                )
            else:
                judged = None  # a stalled, refused or partial first step: NULL, no second step
            if judged is not None and judged.verdict is not None:
                ep.tls_suite_check = judged.verdict
                if judged.verdict == TLS_SUITE_WEAK:
                    ep.tls_weak_suites = encode_weak_names(judged.weak_names)
        except Exception as exc:
            if logger:
                logger.v(f"email suite verdict for {host}:{port} failed ({type(exc).__name__}); left NULL")

        if logger:
            logger.v(
                f"sslyze EMAIL {host}:{port} version={ep.tls_version} "
                f"weak={ep.tls_weak_ciphers_present} pfs={ep.tls_pfs_supported} "
                f"suite_check={ep.tls_suite_check}"
            )

        return ep

    except ConnectionRefusedError:
        # D-03: CONNECTION_REFUSED is non-fatal and silent at DEBUG
        if logger:
            try:
                logger.debug(f"Email port {port} CONNECTION_REFUSED on {host} (sslyze)")
            except AttributeError:
                pass
        if outcome is not None:
            outcome.reason = FALLBACK_NO_CONNECTIVITY
        return None
    except Exception as e:
        if logger:
            logger.v(f"sslyze exception for {host}:{port}: {e} — using fallback")
        if outcome is not None:
            outcome.reason = classify_sslyze_exception(e)
            outcome.exc_type = type(e).__name__
        return None


# ---------------------------------------------------------------------------
# Stdlib fallback helpers — each returns (tls_version, cipher_name, der_bytes)
# ---------------------------------------------------------------------------

def _peer_metadata(ssock) -> Tuple[Optional[str], Optional[str], Optional[bytes]]:
    """Pull (version, cipher_name, DER cert) from a wrapped SSLSocket-like object.

    Duck-typed so MagicMock fixtures with .version()/.cipher()/.getpeercert()
    satisfy the contract without strict isinstance(ssl.SSLSocket).
    """
    try:
        version = ssock.version() if callable(ssock.version) else ssock.version
    except Exception:
        version = None
    try:
        cipher = ssock.cipher() if callable(ssock.cipher) else ssock.cipher
        cipher_name = cipher[0] if cipher else None
    except Exception:
        cipher_name = None
    try:
        der = ssock.getpeercert(binary_form=True)
    except Exception:
        der = None
    return version, cipher_name, der


# ---------------------------------------------------------------------------
# D-57 review: an abandoned fallback must end. smtplib, imaplib and poplib apply their timeout per recv, so
# a peer that drips one byte (or an endless "250-" line) restarts it each time and kept the worker and its
# _FALLBACK_SLOTS slot almost for ever. When the caller leaves at the deadline the connection is shut down:
# the socket is captured where the library creates it and a dup() of it is held, because shutdown() on the
# dup reaches the connection even after wrap_socket detached the original. Every phase is covered: the
# greeting (read inside the constructor), EHLO/CAPABILITY/CAPA, the TLS handshake and quit/logout, since all
# of them block on that one connection. Limit: name resolution (getaddrinfo) cannot be interrupted, and a
# connect() that is still pending is bounded by ``timeout`` once, not per byte.
# ---------------------------------------------------------------------------
_REAL_SMTP = smtplib.SMTP
_REAL_IMAP4 = imaplib.IMAP4
_REAL_POP3 = poplib.POP3
_HOLD_LOCAL = threading.local()


class _FallbackHold:
    """The connections one fallback opened, so the caller can shut them down when it leaves."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._dups: list = []
        self.abandoned = False

    def register(self, sock) -> None:
        """Hold a dup of ``sock``. Raises OSError (after shutting it down) if the caller already left."""
        try:
            dup = sock.dup()
        except Exception:
            dup = None
        with self._lock:
            left = self.abandoned
            if dup is not None and not left:
                self._dups.append(dup)
        if left:
            for s in (dup, sock):
                try:
                    if s is not None:
                        s.shutdown(socket.SHUT_RDWR)
                except Exception:
                    pass
            try:
                if dup is not None:
                    dup.close()
            except Exception:
                pass
            raise OSError("email fallback abandoned at the port deadline")

    def abandon(self) -> None:
        """The caller leaves: shut every held connection down so a blocked read returns."""
        with self._lock:
            self.abandoned = True
            dups = list(self._dups)
        for d in dups:
            try:
                d.shutdown(socket.SHUT_RDWR)
            except Exception:
                pass

    def release(self) -> None:
        """Close every dup (the worker ended, whatever the way)."""
        with self._lock:
            dups, self._dups = self._dups, []
        for d in dups:
            try:
                d.close()
            except Exception:
                pass


def _hold_socket(sock):
    """Register ``sock`` with the fallback running on this thread, if there is one. Returns ``sock``."""
    hold = getattr(_HOLD_LOCAL, "hold", None)
    if hold is not None and sock is not None:
        hold.register(sock)
    return sock


class _HeldSMTP(smtplib.SMTP):
    def _get_socket(self, host, port, timeout):
        return _hold_socket(super()._get_socket(host, port, timeout))


class _HeldIMAP4(imaplib.IMAP4):
    def _create_socket(self, *args, **kwargs):
        return _hold_socket(super()._create_socket(*args, **kwargs))

    def _connect(self):
        """imaplib reads the greeting AND then the CAPABILITY response here. Only a failure while
        ``state`` is still LOGOUT (set by __init__; imaplib moves it to NONAUTH or AUTH straight
        after an OK or PREAUTH greeting, on 3.11 and 3.14) means no usable greeting arrived. A
        failure after it came from a server that spoke and keeps its own exception."""
        try:
            super()._connect()
        except _IMAP_GREETING_ERRORS:
            if self.state == "LOGOUT":
                raise _GreetingNotAnswered("IMAP greeting refused or connection closed") from None
            raise


class _HeldPOP3(poplib.POP3):
    def _create_socket(self, *args, **kwargs):
        return _hold_socket(super()._create_socket(*args, **kwargs))


def _smtp_class():
    """The held subclass for the real library; whatever a test patched in, untouched."""
    return _HeldSMTP if smtplib.SMTP is _REAL_SMTP else smtplib.SMTP


def _imap_class():
    return _HeldIMAP4 if imaplib.IMAP4 is _REAL_IMAP4 else imaplib.IMAP4


def _pop3_class():
    return _HeldPOP3 if poplib.POP3 is _REAL_POP3 else poplib.POP3


def _fallback_smtp_starttls(host, port, timeout, ctx):
    try:
        smtp = _smtp_class()(host, port, timeout=timeout)
    except _SMTP_CONNECT_ERROR as exc:
        # A non-220 greeting. A transient 4xx (421 is a busy or limiting server) says nothing about TLS; a
        # permanent refusal (554 and the like) keeps its scan_error as before.
        if 400 <= int(getattr(exc, "smtp_code", 0) or 0) < 500:
            raise _GreetingNotAnswered("SMTP greeting deferred") from None
        raise
    except _SMTP_SERVER_DISCONNECTED:
        raise _GreetingNotAnswered("SMTP connection closed before the greeting") from None
    try:
        code, _msg = smtp.ehlo()
        if code != 250:
            # Phase 265 review WR-03: ehlo() does not raise on a non-250 reply.
            # A transient 4xx (e.g. 421 from a busy MTA) or a malformed reply
            # (-1) is not a HELO-only server, so it stays a scan error.
            if code < 500:
                raise _SmtpGreetingNotAccepted(f"SMTP EHLO deferred ({code})")
            # Phase 265 D-01: a server that rejects EHLO and accepts HELO
            # cannot advertise STARTTLS. Confirm HELO is accepted first.
            hcode, _hmsg = smtp.helo()
            if hcode != 250:
                raise _SmtpGreetingNotAccepted(
                    f"SMTP EHLO rejected ({code}) and HELO rejected ({hcode})"
                )
            raise _StartTlsNotOffered("SMTP")
        if not smtp.has_extn("starttls"):
            raise _StartTlsNotOffered("SMTP")
        smtp.starttls(context=ctx)
        smtp.ehlo()
        ssock = smtp.sock
        if ssock is None:
            ssock = getattr(getattr(smtp, "file", None), "_sock", None)
        if ssock is None:
            raise RuntimeError("smtplib STARTTLS did not yield an SSL socket")
        return _peer_metadata(ssock)
    finally:
        try:
            smtp.quit()
        except Exception:
            try:
                smtp.close()
            except Exception:
                pass


def _fallback_imap_starttls(host, port, timeout, ctx):
    # _HeldIMAP4._connect raises _GreetingNotAnswered for a BYE greeting or a close before it;
    # a server that greeted and then failed CAPABILITY keeps its imaplib error (scan_error).
    imap = _imap_class()(host, port, timeout=timeout)
    try:
        # Phase 265 D-01: imaplib reads CAPABILITY at connect.
        if "STARTTLS" not in imap.capabilities:
            raise _StartTlsNotOffered("IMAP")
        imap.starttls(ssl_context=ctx)
        ssock = getattr(imap, "sock", None)
        if ssock is None:
            ssock = getattr(getattr(imap, "file", None), "_sock", None)
        if ssock is None:
            raise RuntimeError("imaplib STARTTLS did not yield an SSL socket")
        return _peer_metadata(ssock)
    finally:
        try:
            imap.logout()
        except Exception:
            pass


def _fallback_pop3_starttls(host, port, timeout, ctx):
    try:
        pop = _pop3_class()(host, port=port, timeout=timeout)
    except _POP3_ERROR_PROTO:
        # -ERR as the greeting, or a close before it (constructor only: the greeting).
        raise _GreetingNotAnswered("POP3 greeting refused or connection closed") from None
    try:
        # Phase 265 D-01: STLS is advertised through CAPA (RFC 2595), so a CAPA
        # -ERR means the server cannot have advertised it either.
        try:
            caps = pop.capa()
        except _POP3_ERROR_PROTO:
            raise _StartTlsNotOffered("POP3")
        if "STLS" not in caps:
            raise _StartTlsNotOffered("POP3")
        pop.stls(context=ctx)
        ssock = getattr(pop, "sock", None)
        if ssock is None:
            raise RuntimeError("poplib STARTTLS did not yield an SSL socket")
        return _peer_metadata(ssock)
    finally:
        try:
            pop.quit()
        except Exception:
            pass


def _fallback_implicit_tls(host, port, timeout, ctx):
    """SMTPS/IMAPS/POP3S — direct TLS handshake on connect."""
    sock = socket.create_connection((host, port), timeout=timeout)
    try:
        _hold_socket(sock)
        ssock = ctx.wrap_socket(sock, server_hostname=host)
        try:
            return _peer_metadata(ssock)
        finally:
            try:
                ssock.close()
            except Exception:
                pass
    finally:
        try:
            sock.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Stdlib fallback orchestrator
# ---------------------------------------------------------------------------

def _scan_one_fallback_email(
    host: str,
    port: int,
    protocol_label: str,
    timeout: int,
    logger: Optional[Logger] = None,
) -> CryptoEndpoint:
    """Stdlib fallback path. Always returns a CryptoEndpoint — never raises."""
    ep = CryptoEndpoint(host=host, port=port, protocol=protocol_label)

    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE

        if protocol_label == "SMTP-STARTTLS":
            tls_version, cipher_name, der = _fallback_smtp_starttls(host, port, timeout, ctx)
        elif protocol_label == "IMAP-STARTTLS":
            tls_version, cipher_name, der = _fallback_imap_starttls(host, port, timeout, ctx)
        elif protocol_label == "POP3-STARTTLS":
            tls_version, cipher_name, der = _fallback_pop3_starttls(host, port, timeout, ctx)
        else:
            # Implicit TLS (SMTPS 465 / IMAPS 993 / POP3S 995)
            tls_version, cipher_name, der = _fallback_implicit_tls(host, port, timeout, ctx)

        ep.tls_version = tls_version
        ep.cipher_suite = cipher_name

        if cipher_name:
            ep.tls_pfs_supported = is_pfs_cipher(cipher_name)
            ep.tls_weak_ciphers_present = is_weak_cipher_classification(cipher_name)

        if der and isinstance(der, (bytes, bytearray)):
            try:
                cert = x509.load_der_x509_certificate(bytes(der), default_backend())
                try:
                    ep.cert_subject = cert.subject.rfc4514_string()
                except Exception:
                    pass
                try:
                    ep.cert_issuer = cert.issuer.rfc4514_string()
                except Exception:
                    pass
                try:
                    ep.cert_sans = _extract_sans(cert)
                except Exception:
                    pass
                try:
                    sig = cert.signature_hash_algorithm
                    ep.cert_sig_alg = sig.name if sig else "unknown"
                except Exception:
                    pass
                try:
                    alg, size = _pubkey_info(cert.public_key())
                    alg = _relabel_rsa_pss(cert, alg)  # Phase 277 D-12
                    ep.cert_pubkey_alg = alg
                    ep.cert_pubkey_size = size
                except Exception:
                    pass
            except Exception as e:
                if logger:
                    logger.v(f"Email cert parse failure {host}:{port}: {e}")

        if logger:
            logger.v(
                f"Email fallback {host}:{port} ({protocol_label}) "
                f"version={ep.tls_version} cipher={ep.cipher_suite}"
            )

    except _GreetingNotAnswered:
        # Phase 278-09b D-61: a server limiting connections. An unanswered probe, not a scan_error.
        ep.tls_blocker_reason = NOT_ANSWERED
        if logger:
            logger.v(f"Email port {port} on {host} gave no usable greeting; not assessed")
    except _StartTlsNotOffered:
        # Phase 265 D-01/D-03: the server answered without offering STARTTLS.
        # An assessed plaintext result, not a probe error: tls_version stays
        # empty and scan_error stays None.
        ep.tls_blocker_reason = "STARTTLS_NOT_OFFERED"
        if logger:
            try:
                logger.debug(f"Email port {port} STARTTLS_NOT_OFFERED on {host}")
            except AttributeError:
                pass
    except ConnectionRefusedError:
        # D-03: silent at DEBUG, no exception propagates
        ep.tls_blocker_reason = "CONNECTION_REFUSED"
        if logger:
            try:
                logger.debug(f"Email port {port} CONNECTION_REFUSED on {host}")
            except AttributeError:
                pass
    except (socket.timeout, TimeoutError):
        ep.tls_blocker_reason = "TIMEOUT"
        if logger:
            logger.v(f"Email fallback timeout {host}:{port}")
    except OSError as e:
        # Phase 265 D-05: classified by exception type and errno constant, never
        # by message text. ConnectionReset/Aborted and BrokenPipe mean something
        # answered at TCP, so they keep their scan_error below.
        if _is_unreachable(e):
            ep.tls_blocker_reason = "UNREACHABLE"
            if logger:
                try:
                    logger.debug(f"Email port {port} UNREACHABLE on {host}")
                except AttributeError:
                    pass
        elif getattr(e, "errno", None) in _REFUSED_ERRNOS:
            ep.tls_blocker_reason = "CONNECTION_REFUSED"
            if logger:
                try:
                    logger.debug(f"Email port {port} CONNECTION_REFUSED on {host} (OSError)")
                except AttributeError:
                    pass
        else:
            ep.scan_error = safe_str(e)
            ep._connection_dropped = isinstance(e, _DROPPED_CONNECTION_ERRORS)  # transient, for D-61
            if logger:
                logger.v(f"Email fallback OSError {host}:{port}: {e}")
    except Exception as e:
        ep.scan_error = safe_str(e)
        if logger:
            logger.v(f"Email fallback error {host}:{port}: {e}")

    return ep


# ---------------------------------------------------------------------------
# Per-target orchestrator
# ---------------------------------------------------------------------------

def _fallback_before_deadline(host, port, protocol_label, timeout, logger, wait: float) -> CryptoEndpoint:
    """The stdlib fallback, left at the deadline (D-42). A fallback that does not finish records a
    timeout, as a probe that stalls does when it ends by itself. Its connection is then shut down (D-57
    review) so the worker ends promptly and returns its slot even when the peer drips bytes; the worker
    is bounded by ``_FALLBACK_SLOTS`` and the host's cap. The row stays TIMEOUT: the shutdown is ours."""
    hold = _FallbackHold()

    def _work():
        _HOLD_LOCAL.hold = hold
        try:
            return _scan_one_fallback_email(host, port, protocol_label, timeout, logger)
        finally:
            _HOLD_LOCAL.hold = None
            hold.release()

    try:
        return _run_in_daemon(
            _work, wait, _FALLBACK_SLOTS, "quirk-email-fallback",
            _FALLBACK_HOST_CAP, _cap_key(host, port),
        )
    except _SlotUnavailable:
        # No worker was free, so this port was never contacted. "TIMEOUT" would state an observation
        # nobody made; NOT_ASSESSED is read like an unanswered probe (no counter, no coverage, no
        # inventory), is a failed row for closure (a finding is never closed on it) and raises nothing.
        ep = CryptoEndpoint(host=host, port=port, protocol=protocol_label)
        ep.tls_blocker_reason = NOT_ASSESSED
        if logger:
            logger.v(f"Email fallback for {host}:{port} had no free worker; the port was not assessed")
        return ep
    except _WorkerTimeout:
        hold.abandon()
        ep = CryptoEndpoint(host=host, port=port, protocol=protocol_label)
        ep.tls_blocker_reason = "TIMEOUT"
        if logger:
            logger.v(f"Email fallback for {host}:{port} did not finish before the port deadline")
        return ep
    except Exception as e:
        ep = CryptoEndpoint(host=host, port=port, protocol=protocol_label)
        ep.scan_error = safe_str(e)
        return ep


def scan_one_email(
    host: str,
    port: int,
    protocol_label: str,
    starttls_enum,
    timeout: int,
    logger: Optional[Logger] = None,
    session_start=None,
) -> CryptoEndpoint:
    """Try sslyze → stdlib fallback. Sets protocol, service_detail, scanned_at.

    Phase 278 D-42: the whole check of this port, both sslyze steps and the fallback, ends within
    EMAIL_PORT_DEADLINE_SECONDS, measured with a monotonic clock (D-46: the fallback keeps the time
    reserved for one handshake). D-64: the clock starts when the port's sslyze worker is granted, after a
    wait of at most twice the deadline for one; so a port's worst case is that wait plus its deadline.
    """
    budget = _PortBudget()
    outcome = SslyzeOutcome()
    ep = _scan_one_sslyze_email(
        host, port, starttls_enum, timeout, logger, outcome=outcome, budget=budget
    )
    if ep is None:
        ep = _fallback_before_deadline(
            host, port, protocol_label, timeout, logger, budget.fallback_wait()
        )
        ep._slot_cause = budget.slot_cause  # transient, not a mapped column: the warning of _report_no_slot
        # TLSENG-02 (D-12): the fallback is recorded, never silent
        ep.sslyze_fallback = outcome.reason or FALLBACK_ERROR
        if ep.sslyze_fallback == FALLBACK_API_ERROR:
            ep._sslyze_exc_type = outcome.exc_type  # transient, not a mapped column
        # Phase 278-09b D-61: sslyze connected and concluded nothing, and the built-in check was dropped as well.
        # Neither saw the service, so the row is an unanswered probe. After any other sslyze failure a drop keeps
        # its scan_error (Phase 265 D-05), and so does a server that answered with a refusal of its own.
        if ep.sslyze_fallback == FALLBACK_NOT_CONCLUSIVE and getattr(ep, "_connection_dropped", False):
            ep.scan_error = None
            ep.tls_blocker_reason = NOT_ANSWERED
    ep.protocol = protocol_label
    ep.service_detail = f"{protocol_label}:{port}"
    # STRUCT-01: shared session_start, no bare datetime.now() inside scanner
    ep.scanned_at = (session_start or datetime.now(timezone.utc)).replace(tzinfo=None)
    return ep


def _report_no_slot(results, logger) -> None:
    """One warning for the ports that could not be assessed or got no sslyze run for lack of a worker (D-57, D-64).

    The groups are selected independently. ``unassessed``: every NOT_ASSESSED row (no worker was free
    for the built-in check; sslyze may have run and timed out, so nothing is known about the server).
    ``waited``: the port waited for one of its own host's workers for the whole bound (twice the deadline) and
    got none: nothing stalled, the host's other ports kept the workers busy (D-64). ``missed``: no worker was
    free for sslyze for another reason (the host's workers were abandoned by stalled ports, or the process
    limit was reached) and the built-in check ran. Neither has a cipher-suite verdict."""
    unassessed = [e for e in results if getattr(e, "tls_blocker_reason", None) == NOT_ASSESSED]
    no_run = [
        e for e in results
        if getattr(e, "sslyze_fallback", None) == FALLBACK_NO_SSLYZE_SLOT
        and getattr(e, "tls_blocker_reason", None) != NOT_ASSESSED
    ]
    waited = [e for e in no_run if getattr(e, "_slot_cause", None) == SLOT_CAUSE_WAITED]
    missed = [e for e in no_run if getattr(e, "_slot_cause", None) != SLOT_CAUSE_WAITED]
    if not (unassessed or missed or waited) or not logger:
        return

    def _named(group) -> str:
        named = sorted({f"{getattr(e, 'host', '?')}:{getattr(e, 'port', '?')}" for e in group})
        return ", ".join(named[:12]) + (f" and {len(named) - 12} more" if len(named) > 12 else "")

    parts = []
    if unassessed:
        parts.append(
            f"{len(unassessed)} could not be assessed: no worker was free for the built-in check "
            f"({_named(unassessed)})"
        )
    if missed:
        parts.append(
            f"{len(missed)} were scanned with the built-in check only and have no cipher-suite verdict "
            f"({_named(missed)})"
        )
    if waited:
        bound = EMAIL_SLOT_WAIT_FACTOR * EMAIL_PORT_DEADLINE_SECONDS
        parts.append(
            f"{len(waited)} waited {bound:.0f} seconds for one of their host's {EMAIL_MAX_SSLYZE_PER_HOST} scanner "
            f"workers and got none (the host's other ports kept them busy), so they were scanned with the "
            f"built-in check only and have no cipher-suite verdict ({_named(waited)})"
        )
    if unassessed or missed:
        lead = f"too many stalling hosts still hold scanner workers, so of {len(results)} email endpoints "
        tail = ". Rescan them, or lower the number of hosts that stall."
        if waited:
            tail = ". Rescan them, or lower the number of hosts that stall and the number of ports of one host."
    else:
        lead = f"of {len(results)} email endpoints "
        tail = ". Rescan them: a host that answers slowly keeps its few workers busy for a long time."
    logger.warning(lead + "; ".join(parts) + tail)


# ---------------------------------------------------------------------------
# Top-level driver — expand hosts × EMAIL_PORTS, scan in parallel
# ---------------------------------------------------------------------------

def scan_email_targets(
    hosts: List[str],
    timeout: int,
    logger: Optional[Logger] = None,
    session_start=None,
    motion_concurrency: int = 50,
) -> List[CryptoEndpoint]:
    """Scan each host across all 7 EMAIL_PORTS via ThreadPoolExecutor."""
    results: List[CryptoEndpoint] = []
    tasks = [
        (host, port, label, starttls_enum)
        for host in hosts
        for (port, label, _, starttls_enum) in EMAIL_PORTS
    ]
    if not tasks:
        return results

    if logger:
        logger.stamp(
            f"Starting email TLS scans: {len(tasks)} tasks "
            f"({len(hosts)} hosts × {len(EMAIL_PORTS)} ports)"
        )

    with ThreadPoolExecutor(max_workers=min(len(tasks), motion_concurrency)) as ex:
        futures = {
            ex.submit(
                scan_one_email, host, port, label, starttls_enum,
                timeout, logger, session_start,
            ): (host, port)
            for host, port, label, starttls_enum in tasks
        }
        for f in as_completed(futures):
            try:
                ep = f.result()
            except Exception as e:
                if logger:
                    logger.v(f"Email scan task crashed: {e}")
                continue
            if ep is not None:
                results.append(ep)

    # ------------------------------------------------------------------
    # Phase 32 SC-1 / EMAIL-11: per-host email_scan_json aggregation.
    # Mirrors the kerberos_scan_json attachment pattern at
    # quirk/scanner/kerberos_scanner.py:294,329,340 — group endpoints by
    # host, build a structured summary of every port scan, and attach the
    # JSON to the first endpoint (lowest port) per host for determinism.
    # ------------------------------------------------------------------
    def _port_key(ep) -> int:
        """Sort key that tolerates MagicMock-backed endpoints in unit tests
        (their .port is a MagicMock that can't be compared to int)."""
        try:
            return int(getattr(ep, "port", 0))
        except (TypeError, ValueError):
            return 0

    by_host: dict = {}
    for ep in results:
        host_key = getattr(ep, "host", None)
        # Skip aggregation for MagicMock-backed endpoints (unit-test stubs):
        # their host attribute is a MagicMock, not a hashable string. The real
        # scanner always sets ep.host to a str via CryptoEndpoint(host=...).
        if not isinstance(host_key, str):
            continue
        by_host.setdefault(host_key, []).append(ep)

    session_start_iso = (
        session_start.isoformat() if session_start is not None else None
    )

    for host, host_endpoints in by_host.items():
        host_endpoints_sorted = sorted(host_endpoints, key=_port_key)
        payload = {
            "host": host,
            "session_start": session_start_iso,
            "ports": [
                {
                    "port": ep.port,
                    "service_detail": getattr(ep, "service_detail", None),
                    "tls_version": getattr(ep, "tls_version", None),
                    "cipher_suite": getattr(ep, "cipher_suite", None),
                    "cert_pubkey_alg": getattr(ep, "cert_pubkey_alg", None),
                    "cert_subject": getattr(ep, "cert_subject", None),
                    "cert_issuer": getattr(ep, "cert_issuer", None),
                    "cert_not_after": getattr(ep, "cert_not_after", None),
                    "scan_error": getattr(ep, "scan_error", None),
                    "tls_blocker_reason": getattr(ep, "tls_blocker_reason", None),
                    "sslyze_fallback": getattr(ep, "sslyze_fallback", None),
                }
                for ep in host_endpoints_sorted
            ],
        }
        host_endpoints_sorted[0].email_scan_json = json.dumps(payload, default=str)

    _report_no_slot(results, logger)
    if logger:
        api_errs = [
            e for e in results
            if getattr(e, "sslyze_fallback", None) == FALLBACK_API_ERROR
        ]
        if api_errs:
            names = sorted({
                str(getattr(e, "_sslyze_exc_type", None) or "unknown") for e in api_errs
            })
            logger.warning(
                f"sslyze API error on {len(api_errs)} of {len(results)} email endpoints "
                f"({', '.join(names)}); they were scanned with the built-in check "
                f"instead. Reinstall quirk-scanner or report this."
            )
        # Phase 265 D-03: a STARTTLS_NOT_OFFERED row is an assessed result
        # (the server answered in plaintext), so it counts as assessed.
        ok = len([
            e for e in results
            if not getattr(e, "scan_error", None)
            and getattr(e, "tls_blocker_reason", None) in (None, "", "STARTTLS_NOT_OFFERED")
        ])
        logger.stamp(f"Email scans complete: {ok}/{len(results)} assessed")
    return results
