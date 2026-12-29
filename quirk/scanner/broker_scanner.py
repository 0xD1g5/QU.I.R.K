"""Broker TLS scanner — Kafka, RabbitMQ/AMQP, Redis, Azure Service Bus, AWS SQS.

Phase 33 / BROKER-ARCH: single module, three protocol-family functions
(scan_kafka_targets, scan_rabbitmq_targets, scan_redis_targets), parallel to
quirk/scanner/db_connector.py.

STRUCT-01: scanner accepts session_start; no bare now() calls inside the scanner.
D-07: kafka-python and redis-py are import-guarded optional sub-extras.
"""
import base64
import json
import os
import re
import socket
import ssl
import struct
import threading
import time
import urllib.error
import urllib.request
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set, Tuple

from cryptography import x509
from cryptography.hazmat.backends import default_backend

from quirk.models import CryptoEndpoint
from quirk.logging_util import Logger
from quirk.scanner.tls_scanner import _pubkey_info, _extract_sans, _relabel_rsa_pss
from quirk.util.broker_detail import redis_kind_from_reply, redis_plain_detail
from quirk.util.no_redirect import _NoRedirectHandler
from quirk.util.safe_exc import safe_str
from quirk.scanner.target_outcome import OUTCOME_SCANNER_ERROR
from quirk.scanner.sslyze_compat import (
    FALLBACK_API_ERROR,
    FALLBACK_ERROR,
    FALLBACK_NO_CONNECTIVITY,
    FALLBACK_NO_SSLYZE_SLOT,
    FALLBACK_TIMED_OUT,
    NOT_ASSESSED_FALLBACKS,
    SslyzeOutcome,
    classify_sslyze_exception,
    classify_sslyze_import_error,
)
from quirk.scanner.sslyze_worker import (  # Phase 278 D-64: the bounded daemon worker email uses
    PerHostCap,
    SlotUnavailable,
    WorkerTimeout,
    run_in_daemon,
)
from quirk.scanner.tls_suite_check import (  # Phase 278 D-20: the verdict helper shared with email
    TLS_SUITE_CLEAN,
    TLS_SUITE_WEAK,
    encode_weak_names,
    judge_suite_commands,
    per_command_from_readings,
    read_suite_command,
    settle_doubts,
)
from quirk.util.weak_crypto import (  # Phase 77 D-05 — closes scanners-protocol/IN-05
    is_pfs_cipher,
    is_weak_cipher_classification,
)

# ---------------------------------------------------------------------------
# sslyze optional import (same guard as email_scanner.py)
# ---------------------------------------------------------------------------
_SSLYZE_IMPORT_ERROR: Optional[ImportError] = None
try:
    from sslyze import (
        Scanner as SslyzeScanner,
        ServerScanRequest,
        ServerNetworkLocation,
        ServerNetworkConfiguration,
        ScanCommand,
        ScanCommandAttemptStatusEnum,
        ServerScanStatusEnum,
    )
    SSLYZE_AVAILABLE = True
except ImportError as _exc:
    _SSLYZE_IMPORT_ERROR = _exc  # Phase 246 review WR-02: classified below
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

    SSLYZE_AVAILABLE = False

# Optional kafka-python (KAFKA-04, D-06/D-07)
try:
    from kafka.admin import KafkaAdminClient, ConfigResource, ConfigResourceType
    KAFKA_AVAILABLE = True
except ImportError:
    KafkaAdminClient = None  # type: ignore[assignment]
    ConfigResource = None  # type: ignore[assignment]
    ConfigResourceType = None  # type: ignore[assignment]
    KAFKA_AVAILABLE = False

# Optional redis-py (REDIS-03, D-06/D-07)
try:
    import redis as redis_lib
    REDIS_AVAILABLE = True
except ImportError:
    redis_lib = None  # type: ignore[assignment]
    REDIS_AVAILABLE = False

_sslyze_warned = False
# Phase 246 code review WR-02: an sslyze that is installed but fails to
# import is api_error (marker + once-per-scan warning), not a silent
# "unavailable".
_SSLYZE_IMPORT_REASON, _SSLYZE_IMPORT_EXC_TYPE = classify_sslyze_import_error(
    _SSLYZE_IMPORT_ERROR
)

# ---------------------------------------------------------------------------
# Phase 57 / D-09: HIGH advisory service_detail constants (CR-05 / CR-06)
# ---------------------------------------------------------------------------

ADVISORY_BROKER_CLEARTEXT  = "BROKER/cleartext-mgmt-api"
ADVISORY_BROKER_CREDENTIAL = "BROKER/credential-probe"
# Phase 190 / TRIAGE-06 / T-190-03: distinct from the two HIGH advisories above —
# this one is informational (severity="INFO"), not a posture risk.
ADVISORY_BROKER_TARGET_UNREACHED = "BROKER/target-unreached"


def build_unreached_target_advisories(
    explicit_targets: "List[Tuple[str, int]]",
    results: "List[CryptoEndpoint]",
    session_start: Optional[datetime] = None,
) -> "List[CryptoEndpoint]":
    """Phase 190 / TRIAGE-06 / T-190-03. Pure function, no I/O.

    An operator-declared broker target (host:port from `connectors.broker_targets`)
    that produced no scanner endpoint gets one visible ADVISORY row here — distinct
    from the D-03 silent skip that remains correct for speculative default-port
    probes that find nothing. These are different signals: an explicitly named
    target that refuses connection is INFORMATION (the operator asserted a broker
    lives there); a default-port probe finding nothing is expected and silent.

    severity="INFO": informational, not a vulnerability — mirrors the
    `quirk/scanner/db_connector.py` "emit scan_error (INFO, not vulnerability)"
    precedent rather than the HIGH severity used by ADVISORY_BROKER_CLEARTEXT /
    ADVISORY_BROKER_CREDENTIAL above (those flag an actual posture risk; this
    flags a config assertion that could not be confirmed reachable).

    `explicit_targets`: (host, port) pairs that carried an explicit port in
    `connectors.broker_targets` (bare-host entries, with no declared port, are
    not checked here — there is no specific port to confirm reachable).
    `results`: the collected endpoints from all three broker drivers for this run.
    Returns one ADVISORY CryptoEndpoint per unreached pair, [] when all were reached.
    """
    # Phase 190 CR-01: only endpoints carrying actual probe evidence count as
    # "reached". An error-only row (scan_error set, no TLS/cipher evidence —
    # e.g. a firewalled target whose TLS probe timed out) must NOT suppress
    # the advisory: a reached-but-errored and an unreached-but-timed-out
    # target would otherwise be indistinguishable here.
    reached = {
        (ep.host, ep.port)
        for ep in results
        if not ep.scan_error or ep.tls_version or ep.cipher_suite
    }
    # Phase 246 code review WR-01: a D-20 sslyze API-error row is not evidence
    # the broker answered, but it is not evidence it was silent either: sslyze
    # broke. That row is already the visible record for the target, so no
    # "did not respond to any probe" advisory is added beside it.
    api_errored = {
        (ep.host, ep.port)
        for ep in results
        if getattr(ep, "sslyze_fallback", None) in NOT_ASSESSED_FALLBACKS
    }
    now_ts = (session_start or datetime.now(timezone.utc)).replace(tzinfo=None)
    advisories: List[CryptoEndpoint] = []
    for host, port in explicit_targets:
        if (host, port) in reached or (host, port) in api_errored:
            continue
        advisories.append(CryptoEndpoint(
            host=host, port=port, protocol="ADVISORY",
            service_detail=ADVISORY_BROKER_TARGET_UNREACHED,
            severity="INFO",
            scan_error=f"Configured broker target {host}:{port} did not respond to any probe",
            scan_error_category="config",
            scanned_at=now_ts,
        ))
    return advisories

# ---------------------------------------------------------------------------
# Plaintext detection helpers
# ---------------------------------------------------------------------------

AMQP_HEADER = b'AMQP\x00\x00\x09\x01'   # AMQP 0-9-1 protocol header (Plan 04 uses this)


_KAFKA_API_VERSIONS_KEY = 18          # Kafka ApiVersions api_key
_KAFKA_PROBE_CORRELATION_ID = 0x51524B31   # fixed int32, echoed by a broker
_KAFKA_PROBE_CLIENT_ID = b"quirk"
_KAFKA_MAX_REPLY = 1 << 20            # 1 MiB plausibility cap on the size prefix


def _read_exact(sock: socket.socket, n: int, deadline: float) -> bytes:
    """Read up to ``n`` bytes, stopping early on EOF or at ``deadline``.

    257 review WR-02: ``deadline`` is a ``time.monotonic()`` value shared by
    the whole probe. Each ``recv`` gets only the time left, so a peer that
    drips one byte just under the per-recv timeout cannot stretch the probe
    to a multiple of ``timeout``. A short result means EOF or deadline.
    """
    buf = b""
    while len(buf) < n:
        left = deadline - time.monotonic()
        if left <= 0:
            break
        sock.settimeout(left)
        chunk = sock.recv(n - len(buf))
        if not chunk or not isinstance(chunk, (bytes, bytearray)):
            break
        buf += chunk
    return buf


def _kafka_judge(sock: socket.socket, deadline: float) -> bool:
    """Phase 277 D-09: send ApiVersions v0 on an open socket and judge the reply.

    True only when exactly 8 reply bytes arrive by ``deadline`` whose int32 size
    is >= 4 and below ``_KAFKA_MAX_REPLY`` and whose next int32 equals the
    correlation id. The same exchange serves the plaintext detector and the TLS
    greeting; it sends one request, no credential and no client identity beyond
    the fixed client id. Raises OSError / struct.error; callers decide.
    """
    header = struct.pack(
        ">hhih",
        _KAFKA_API_VERSIONS_KEY,
        0,
        _KAFKA_PROBE_CORRELATION_ID,
        len(_KAFKA_PROBE_CLIENT_ID),
    ) + _KAFKA_PROBE_CLIENT_ID
    frame = struct.pack(">i", len(header)) + header
    sock.settimeout(max(deadline - time.monotonic(), 0.001))
    sock.sendall(frame)
    buf = _read_exact(sock, 8, deadline)
    if len(buf) < 8:
        return False
    size, corr = struct.unpack(">ii", buf)
    return 4 <= size < _KAFKA_MAX_REPLY and corr == _KAFKA_PROBE_CORRELATION_ID


def _detect_kafka_plaintext(host: str, port: int, timeout: int = 2) -> bool:
    """KAFKA-02 / SCORE-26 (Phase 257 D-36): True only when the port speaks Kafka.

    Sends a Kafka ApiVersions v0 request (int32 size, int16 api_key 18,
    int16 api_version 0, int32 correlation_id, int16 client_id length +
    client_id) and returns True only when it reads exactly 8 reply bytes whose
    int32 size is >= 4 and below ``_KAFKA_MAX_REPLY`` and whose next int32
    equals the correlation id, within ``timeout``. Anything else (a TLS alert,
    Redis ``-ERR``, the AMQP header, random bytes, silence, reset, short read)
    is False. The reply body is never parsed and the claimed size is never
    allocated. A bare TCP connect used to be enough, which reported Redis,
    AMQP and TLS ports as plaintext Kafka (a false HIGH).

    Known limits:
    - Kafka brokers older than 0.10 have no ApiVersions; they close the
      connection and are not detected.
    - Kafka 4.x removed ApiVersions v0-v1 (KIP-896). Detection there relies on
      the broker's UNSUPPORTED_VERSION error reply still echoing the
      correlation id (257-RESEARCH A1, unverified).
    """
    # 257 review WR-02: one overall deadline for connect + send + reads.
    deadline = time.monotonic() + timeout
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            return _kafka_judge(sock, deadline)
    except (OSError, struct.error):
        # OSError covers socket.timeout, ConnectionResetError and
        # ConnectionRefusedError; struct.error a malformed buffer.
        return False


def _tcp_listening(host: str, port: int, timeout: int = 2) -> bool:
    """Phase 247 D-19: True when a bare TCP connect succeeds.

    Gates the broken-sslyze scanner_error row so a closed speculative port
    stays silent instead of flooding rows.
    """
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except (ConnectionRefusedError, OSError, socket.timeout):
        return False


# ---------------------------------------------------------------------------
# Phase 277 DETECT-15: speculative hosts (D-21, D-22, D-31)
# ---------------------------------------------------------------------------

def _norm_host(host) -> str:
    """The form hosts are compared in: trimmed, IPv6 brackets off, lower case."""
    return str(host or "").strip().strip("[]").strip().lower()


def _speculative_set(speculative_hosts) -> frozenset:
    """Normalised form of the hosts the run added only because a port was open."""
    return frozenset(_norm_host(h) for h in (speculative_hosts or ()) if _norm_host(h))


def _log_speculative_drop(logger, host, port, family) -> None:
    """D-31: the one verbose line left when a guessed host's TLS port is not ``family``."""
    if logger is not None:
        try:
            logger.v(
                f"{family} TLS probe of {host}:{port} dropped: the host was only "
                f"guessed from open ports and the port did not answer a {family} greeting"
            )
        except Exception:
            pass


def _spec_kwargs(host, port, spec: frozenset, override_map) -> dict:
    """``{"speculative": True}`` for a guessed host, else nothing: the per-probe
    call of every other host stays exactly what it was."""
    return {"speculative": True} if _is_speculative(host, port, spec, override_map) else {}


def _is_speculative(host, port, spec: frozenset, override_map) -> bool:
    """True when ``host`` was only guessed from open ports and ``port`` is not
    one the operator listed for it. Guessed hosts get the family's own greeting
    as the price of a row (D-31) and never a credential (D-22)."""
    if not spec or _norm_host(host) not in spec:
        return False
    return port not in (override_map or {}).get(host, ())


# ---------------------------------------------------------------------------
# Phase 277 DETECT-17: TLS family greeting (D-09, D-11, D-34)
# ---------------------------------------------------------------------------

def _left(deadline: float) -> float:
    """Seconds to ``deadline`` for a socket timeout; TimeoutError once it has passed."""
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError("broker probe deadline reached")
    return left


def _is_timeout_error(exc: BaseException) -> bool:
    """True for a timeout however this Python version words it.

    A handshake timeout is a TimeoutError / socket.timeout on current Pythons
    and an ``ssl.SSLError`` whose text says "timed out" on some others. Neither
    is ever retried (D-34).
    """
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return True
    text = str(exc).lower()
    return "timed out" in text or "timeout" in text


def _default_client_context() -> "ssl.SSLContext":
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _permissive_client_context() -> "ssl.SSLContext":
    """Phase 277 D-34: a client context for servers that offer only old suites.

    The default client context cannot reach a server that offers only RSA key
    exchange. This one allows every suite OpenSSL still has that a
    certificate authenticates (no anonymous, PSK or SRP), from TLS 1.0, and
    verifies nothing. It exists to read the greeting and the negotiated suite
    after the default context failed with a non-timeout SSLError, never first.
    """
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        ctx.set_ciphers("ALL:!aNULL:!PSK:!SRP:@SECLEVEL=0")
    except ssl.SSLError:
        pass
    try:
        with warnings.catch_warnings():
            # Allowing TLS 1.0 is the point of this context; the deprecation
            # notice for it is not news to the caller.
            warnings.simplefilter("ignore", DeprecationWarning)
            ctx.minimum_version = ssl.TLSVersion.TLSv1
    except (ValueError, ssl.SSLError):
        pass
    return ctx


# An OpenSSL TLS 1.2-or-lower suite name with no key-exchange prefix is RSA key
# exchange: AES256-GCM-SHA384 is TLS_RSA_WITH_AES_256_GCM_SHA384.
_OPENSSL_RSA_KX = re.compile(
    r"(?P<alg>AES|ARIA|CAMELLIA)(?P<bits>128|256)-(?P<mode>GCM-|CCM8|CCM)?(?P<mac>SHA\d*)?\Z"
)
_OPENSSL_RSA_KX_OLD = {
    "DES-CBC3-SHA": "TLS_RSA_WITH_3DES_EDE_CBC_SHA",
    "RC4-SHA": "TLS_RSA_WITH_RC4_128_SHA",
    "RC4-MD5": "TLS_RSA_WITH_RC4_128_MD5",
    "SEED-SHA": "TLS_RSA_WITH_SEED_CBC_SHA",
    "IDEA-CBC-SHA": "TLS_RSA_WITH_IDEA_CBC_SHA",
    "NULL-MD5": "TLS_RSA_WITH_NULL_MD5",
    "NULL-SHA": "TLS_RSA_WITH_NULL_SHA",
    "NULL-SHA256": "TLS_RSA_WITH_NULL_SHA256",
}


def _stored_suite_name(name: Optional[str]) -> Optional[str]:
    """The suite name a Redis row stores: IANA for RSA key exchange, else unchanged.

    The weak-cipher rule knows RSA key exchange by ``TLS_RSA_WITH_``, the form
    sslyze stores. OpenSSL's name does not say it, so AES256-GCM-SHA384 would read
    as a suite with forward secrecy.
    """
    if not name:
        return name
    if name in _OPENSSL_RSA_KX_OLD:
        return _OPENSSL_RSA_KX_OLD[name]
    m = _OPENSSL_RSA_KX.match(name)
    if not m:
        return name
    mode = {"GCM-": "GCM", "CCM": "CCM", "CCM8": "CCM_8", None: "CBC"}[m["mode"]]
    mac = f"_{m['mac']}" if m["mac"] else ""
    return f"TLS_RSA_WITH_{m['alg']}_{m['bits']}_{mode}{mac}"


def _may_retry_permissive(exc: BaseException, deadline: float) -> bool:
    """D-34: only a non-timeout SSLError, and only while the shared deadline has time."""
    return (
        isinstance(exc, ssl.SSLError)
        and not _is_timeout_error(exc)
        and deadline - time.monotonic() > 0.05
    )


def _tls_greeting(host: str, port: int, timeout: float, judge) -> bool:
    """Phase 277 D-09/D-11/D-34: did this TLS port answer ``judge``'s family greeting?

    One TLS connection, bounded by ONE deadline taken from ``timeout`` that
    covers connect, handshake and the reply. After a handshake that failed with
    a non-timeout ``ssl.SSLError`` exactly one more connection is made with the
    permissive context, inside what is left of the same deadline. The judge
    sends only its family's greeting (Kafka ApiVersions, the AMQP header or a
    Redis PING): no credential, no SASL, no AUTH. Never raises, never loops;
    False for no answer, an error or the deadline.
    """
    deadline = time.monotonic() + timeout
    server_hostname = host if not _is_ip_redis(host) else None
    retried = False
    for ctx_factory in (_default_client_context, _permissive_client_context):
        try:
            with socket.create_connection((host, port), timeout=_left(deadline)) as sock:
                sock.settimeout(_left(deadline))
                ctx = ctx_factory()
                try:
                    ssock = ctx.wrap_socket(sock, server_hostname=server_hostname)
                except Exception as exc:
                    if retried or not _may_retry_permissive(exc, deadline):
                        return False
                    retried = True
                    continue
                with ssock:
                    try:
                        return bool(judge(ssock, deadline))
                    except Exception:
                        return False
        except Exception:
            return False
    return False


# ---------------------------------------------------------------------------
# sslyze cipher helpers
# ---------------------------------------------------------------------------

# Phase 277 review D-36: values of CryptoEndpoint.tls_suite_check (NULL = unknown). Phase 278 D-20
# renamed the column and moved the helper to quirk.scanner.tls_suite_check; these names stay for callers.
BROKER_SUITE_CLEAN = TLS_SUITE_CLEAN
BROKER_SUITE_WEAK = TLS_SUITE_WEAK

# The commands whose results are stored on the row (D-41: TLS 1.0/1.1 feed the verdict only).
_BROKER_STORED_ATTRS = frozenset({"tls_1_3_cipher_suites", "tls_1_2_cipher_suites"})

_BROKER_PROTO_MAP = [
    ("tls_1_3_cipher_suites", "TLSv1.3", 4),
    ("tls_1_2_cipher_suites", "TLSv1.2", 3),
    ("tls_1_1_cipher_suites", "TLSv1.1", 2),
    ("tls_1_0_cipher_suites", "TLSv1.0", 1),
]


# ---------------------------------------------------------------------------
# sslyze probe for Kafka TLS ports (9093, 9094)
# ---------------------------------------------------------------------------

# Phase 278 D-56: the confirmation of the flagged suites a broker reset or closed on (at most two
# handshakes per TLS version, each bounded by the scan's network timeout) must finish within this.
BROKER_CONFIRM_SECONDS = 120.0

# Phase 278 D-64 (review A-WR-02): the whole sslyze run of one broker endpoint (certificate, all four TLS
# versions) used to run on the caller's thread with no bound, so one odd reply could block a scan for ever:
# on sslyze 6 a connectivity tester thread that dies on an unexpected TLS record leaves ``get_results()``
# waiting for it without end. It now runs on the bounded daemon worker email uses. Measured: a normal
# endpoint is about 415 connections on sslyze 6 (about 35 on sslyze 7), two at a time, three round trips
# each, so 600 s allows a link of nearly a second round trip. A run that is not done by then is left
# running on its daemon thread (sslyze has no cancel), the endpoint records no TLS probe, and the worker
# keeps its slots until it really ends: a worker that ends for any reason, an exception included, returns its
# slots in one ``finally``. A run that never ends (the sslyze 6 case) keeps one of its host's workers and one
# process slot for the life of the process: the caps below bound what that can cost.
BROKER_SSLYZE_DEADLINE_SECONDS = 600.0
BROKER_MAX_SSLYZE_WORKERS = 32
BROKER_MAX_SSLYZE_PER_HOST = 3
_BROKER_SSLYZE_SLOTS = threading.BoundedSemaphore(BROKER_MAX_SSLYZE_WORKERS)
_BROKER_HOST_CAP = PerHostCap(BROKER_MAX_SSLYZE_PER_HOST)


def _scan_one_sslyze_broker(
    host: str,
    port: int,
    timeout: int,
    logger: Optional[Logger] = None,
    *,
    outcome: Optional[SslyzeOutcome] = None,
) -> Optional[CryptoEndpoint]:
    """Protocol-agnostic sslyze TLS probe (used by Kafka + RabbitMQ/AMQPS + cloud broker probes).

    Returns a populated CryptoEndpoint on success, None on any failure.
    The caller is responsible for setting ep.protocol to the correct label.
    ConnectionRefusedError is silent at DEBUG (D-03 carry-forward).
    No tls_opportunistic_encryption — broker TLS is always direct.
    """
    global _sslyze_warned

    if not SSLYZE_AVAILABLE:
        if not _sslyze_warned:
            if logger:
                logger.v(
                    "sslyze failed to import (a core dependency; "
                    "reinstall quirk-scanner) to enable broker scanning "
                    "(TLS probe skipped)"
                )
            _sslyze_warned = True
        if outcome is not None:
            outcome.reason = _SSLYZE_IMPORT_REASON
            outcome.exc_type = _SSLYZE_IMPORT_EXC_TYPE
        return None

    try:
        net_cfg = ServerNetworkConfiguration(
            tls_server_name_indication=host,
            network_timeout=timeout,
        )

        scan_request = ServerScanRequest(
            server_location=ServerNetworkLocation(hostname=host, port=port),
            network_configuration=net_cfg,
            scan_commands={
                ScanCommand.CERTIFICATE_INFO,
                ScanCommand.TLS_1_2_CIPHER_SUITES,
                ScanCommand.TLS_1_3_CIPHER_SUITES,
                # Phase 277 review D-41: asked for the suite verdict only (see below).
                ScanCommand.TLS_1_0_CIPHER_SUITES,
                ScanCommand.TLS_1_1_CIPHER_SUITES,
            },
        )

        def _run():
            scanner = SslyzeScanner(per_server_concurrent_connections_limit=2)
            scanner.queue_scans([scan_request])
            return list(scanner.get_results())

        try:
            results = run_in_daemon(
                _run, BROKER_SSLYZE_DEADLINE_SECONDS, _BROKER_SSLYZE_SLOTS, "quirk-broker-sslyze",
                _BROKER_HOST_CAP, str(host).lower(),
                acquire_wait=2.0 * BROKER_SSLYZE_DEADLINE_SECONDS,
                after_grant=lambda: BROKER_SSLYZE_DEADLINE_SECONDS,
            )
        except SlotUnavailable:
            if logger:
                logger.v(f"no sslyze worker free for broker {host}:{port}; no TLS probe")
            if outcome is not None:
                outcome.reason = FALLBACK_NO_SSLYZE_SLOT
            return None
        except WorkerTimeout:
            if logger:
                logger.v(f"sslyze for broker {host}:{port} did not finish in {BROKER_SSLYZE_DEADLINE_SECONDS:.0f} s")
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
                logger.v(f"sslyze ERROR for broker {host}:{port}")
            if outcome is not None:
                outcome.reason = FALLBACK_NO_CONNECTIVITY
            return None

        scan = server_result.scan_result

        # Placeholder — callers (scan_one_kafka, scan_one_rabbitmq) set the final ep.protocol
        ep = CryptoEndpoint(host=host, port=port, protocol="KAFKA-TLS")

        # ----------------------------------------------------------------
        # Cipher suites per protocol
        # ----------------------------------------------------------------
        accepted_by_version: dict = {}
        all_accepted_ciphers: List[str] = []
        pfs_supported = False
        weak_present = False
        highest_version: Optional[str] = None
        highest_priority = -999
        # Phase 277: did both requested cipher commands (TLS 1.2 and 1.3) finish? A
        # row where one did not has not looked for that version's suites (run_scan's
        # dedupe marks it). TLS 1.0 and 1.1 are in the map but never requested.
        finished = set()
        # Phase 277 review D-41: the suite verdict looks at all four versions; the
        # stored row (version, suite, flags, ``_enumerated``) keeps judging TLS 1.2
        # and 1.3 only, so the TLS 1.0/1.1 results move no row, score or finding.
        # Phase 278 D-20: the verdict itself and the weak names come from the shared helper.
        readings: dict = {}

        for attr, version_label, priority in _BROKER_PROTO_MAP:
            attempt = getattr(scan, attr, None)
            if attempt is None:
                continue
            reading = read_suite_command(attempt, ScanCommandAttemptStatusEnum.COMPLETED)
            if reading is None:
                continue
            names = list(reading.names)
            readings[attr] = reading  # Phase 278 D-56: what each refusal proves is judged below
            if attr not in _BROKER_STORED_ATTRS:
                continue
            finished.add(attr)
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

        ep._enumerated = {"tls_1_2_cipher_suites", "tls_1_3_cipher_suites"} <= finished  # transient, not a mapped column
        # Phase 277 review D-36: the verdict of this enumeration, judged on EVERY
        # accepted suite of both versions with the predicate the finding uses. The
        # row stores one suite only (the first of the highest version), so a weak
        # TLS 1.2 suite behind a TLS 1.3 one would otherwise be invisible.
        # D-41: "clean" needs all four commands finished, at least one accepted suite
        # in total and none flagged; a flagged suite in any version is "weak".
        # Phase 278 D-38: a weak verdict is stored with the names that made it weak.
        # Phase 278 D-56: a reset, close or timeout is not a refusal. The flagged suites in doubt are
        # confirmed (bounded by BROKER_CONFIRM_SECONDS); a command left in doubt is not finished.
        try:
            settled = settle_doubts(
                server_result, readings, deadline_at=time.monotonic() + BROKER_CONFIRM_SECONDS,
            )
        except Exception:
            settled = {a: None for a, r in readings.items() if r is not None and r.doubtful}
        per_command, partial_weak = per_command_from_readings(readings, settled)
        judged = judge_suite_commands(
            per_command, [a for a, _, _ in _BROKER_PROTO_MAP], {a: v for a, v, _ in _BROKER_PROTO_MAP},
            partial_weak,
        )
        ep._accepted_versions = set(judged.accepted_versions)  # transient, not a mapped column
        if judged.verdict is not None:
            ep.tls_suite_check = judged.verdict
        if judged.verdict == TLS_SUITE_WEAK:
            ep.tls_weak_suites = encode_weak_names(judged.weak_names)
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
                    try:
                        size = leaf.public_key().key_size
                        if isinstance(size, int):
                            ep.cert_pubkey_size = size
                    except Exception:
                        pass
        except Exception:
            pass

        if logger:
            logger.v(
                f"sslyze BROKER {host}:{port} version={ep.tls_version} "
                f"weak={ep.tls_weak_ciphers_present} pfs={ep.tls_pfs_supported}"
            )

        return ep

    except ConnectionRefusedError:
        # D-03: CONNECTION_REFUSED is non-fatal and silent at DEBUG
        if logger:
            try:
                logger.debug(f"Broker port {port} CONNECTION_REFUSED on {host} (sslyze)")
            except AttributeError:
                pass
        if outcome is not None:
            outcome.reason = FALLBACK_NO_CONNECTIVITY
        return None
    except Exception as e:
        if logger:
            logger.v(f"sslyze exception for broker {host}:{port}: {e}")
        if outcome is not None:
            outcome.reason = classify_sslyze_exception(e)
            outcome.exc_type = type(e).__name__
        return None


def _sslyze_api_error_row(
    host: str,
    port: int,
    protocol: str,
    exc_type: Optional[str],
    session_start: Optional[datetime],
) -> CryptoEndpoint:
    """TLSENG-02 (D-20): an sslyze programming error is a visible error row,
    not a dropped endpoint. Class name only; no exception message."""
    ep = CryptoEndpoint(
        host=host, port=port, protocol=protocol,
        service_detail=f"{protocol}:{port}",
        scan_error=f"sslyze API error: {exc_type or 'unknown'}",
        # Phase 247 D-06: unassessed by a broken sslyze -> scanner_error (was exception)
        scan_error_category=OUTCOME_SCANNER_ERROR,
        sslyze_fallback=FALLBACK_API_ERROR,
        scanned_at=(session_start or datetime.now(timezone.utc)).replace(tzinfo=None),
    )
    ep._sslyze_exc_type = exc_type  # transient, not a mapped column
    return ep


_NOT_ASSESSED_TEXT = {
    FALLBACK_NO_SSLYZE_SLOT: "no scanner worker was free for this port, so its cipher suites were not enumerated",
    FALLBACK_TIMED_OUT: "the sslyze run did not finish in time, so its cipher suites were not enumerated",
}


def _sslyze_not_assessed_row(
    host: str,
    port: int,
    protocol: str,
    reason: str,
    session_start: Optional[datetime],
) -> CryptoEndpoint:
    """Phase 278 D-64: a listening broker port whose sslyze run was not made (no worker free) or did not finish.

    In the style of ``_sslyze_api_error_row``: ``sslyze_fallback`` carries the reason, ``scan_error`` says
    truthfully what happened, and there is no version and no verdict. It says nothing about the server, so it is
    scored as the api-error row is (``quirk.intelligence.evidence``), is never plaintext, and its ``scan_error``
    keeps closure from closing any finding at this host:port."""
    ep = CryptoEndpoint(
        host=host, port=port, protocol=protocol,
        service_detail=f"{protocol}:{port}",
        scan_error=f"TLS not assessed: {_NOT_ASSESSED_TEXT[reason]}",
        scan_error_category=OUTCOME_SCANNER_ERROR,
        sslyze_fallback=reason,
        scanned_at=(session_start or datetime.now(timezone.utc)).replace(tzinfo=None),
    )
    return ep


def _not_assessed_or_none(outcome, host, port, protocol, session_start, family_check=None):
    """The row for an outcome that left no sslyze result and no api error, or None (closed port, speculative
    port without its family's greeting, or any other reason)."""
    if outcome.reason not in (FALLBACK_NO_SSLYZE_SLOT, FALLBACK_TIMED_OUT) or not _tcp_listening(host, port):
        return None
    row = _sslyze_not_assessed_row(host, port, protocol, outcome.reason, session_start)
    if family_check is not None:
        row._family_confirmed = True
    return row


def _warn_not_assessed(logger, results, family: str) -> None:
    """One warning per driver call naming the broker ports whose TLS was not assessed (Phase 278 D-64)."""
    if not logger:
        return
    rows = [e for e in results
            if getattr(e, "sslyze_fallback", None) in (FALLBACK_NO_SSLYZE_SLOT, FALLBACK_TIMED_OUT)
            and getattr(e, "scan_error", None) and not getattr(e, "tls_version", None)]
    if not rows:
        return
    named = sorted({f"{getattr(e, 'host', '?')}:{getattr(e, 'port', '?')}" for e in rows})
    shown = ", ".join(named[:12]) + (f" and {len(named) - 12} more" if len(named) > 12 else "")
    logger.warning(
        f"{len(rows)} of {len(results)} {family} endpoints were not assessed, because no scanner worker was "
        f"free or the sslyze run did not finish in time, so their cipher suites were not enumerated ({shown}). "
        f"They are listed as errors and score nothing; rescan them."
    )


def _warn_api_errors(logger, results, family: str) -> None:
    """One warning per driver call when any endpoint hit an sslyze API error."""
    if not logger:
        return
    api_errs = [
        e for e in results
        if getattr(e, "sslyze_fallback", None) == FALLBACK_API_ERROR
    ]
    if api_errs:
        names = sorted({
            str(getattr(e, "_sslyze_exc_type", None) or "unknown") for e in api_errs
        })
        logger.warning(
            f"sslyze API error on {len(api_errs)} of {len(results)} {family} endpoints "
            f"({', '.join(names)}); the TLS probe produced an error row. "
            f"Reinstall quirk-scanner or report this."
        )


# Backward-compat alias — Plan 03 tests import _scan_one_sslyze_kafka by name
_scan_one_sslyze_kafka = _scan_one_sslyze_broker


# ---------------------------------------------------------------------------
# RabbitMQ: AMQP plaintext detection (RABBIT-02)
# ---------------------------------------------------------------------------

_AMQP_FRAME_METHOD = 1
_AMQP_CONNECTION_START = (10, 10)     # class Connection, method Start
_AMQP_MAX_FRAME = 1 << 20             # 1 MiB plausibility cap on the frame size


def _amqp_judge(sock: socket.socket, deadline: float) -> bool:
    """Phase 277 D-09: send the AMQP 0-9-1 header on an open socket and judge the reply.

    Accepts exactly the two replies ``_detect_amqp_plaintext`` documents. One
    header is sent, nothing else. Raises OSError / struct.error; callers decide.
    """
    sock.settimeout(max(deadline - time.monotonic(), 0.001))
    sock.sendall(AMQP_HEADER)
    head = _read_exact(sock, 8, deadline)
    if len(head) < 8:
        return False
    if head[:4] == b"AMQP":
        # 257 review WR-01: a broker answers with a protocol header only
        # to name a version it DOES support, so a reply byte-identical to
        # the 0-9-1 header we sent is a reflection (echo service, mirroring
        # middlebox), not a version offer.
        return head != AMQP_HEADER
    frame = head + _read_exact(sock, 3, deadline)
    if len(frame) < 11:
        return False
    ftype, channel, size, class_id, method_id = struct.unpack(">BHIHH", frame)
    return (
        ftype == _AMQP_FRAME_METHOD
        and channel == 0
        and 4 <= size < _AMQP_MAX_FRAME
        and (class_id, method_id) == _AMQP_CONNECTION_START
    )


def _detect_amqp_plaintext(host: str, port: int, timeout: int = 2) -> bool:
    """RABBIT-02 / SCORE-27 (Phase 257 A-03): True only when the port speaks AMQP.

    Sends the AMQP 0-9-1 protocol header and accepts exactly two replies:

    - a Connection.Start METHOD frame: type 1, channel 0, size >= 4 and below
      ``_AMQP_MAX_FRAME``, payload starting class 10 / method 10 (the reply is
      binary, not ``b'AMQP'``-prefixed, which is why a prefix match alone was
      rejected in Phase 33);
    - an AMQP protocol-header reply (``b'AMQP'`` + 4 bytes), which a broker
      sends when it does not support the requested version (incl. AMQP 1.0).
      It names a different version, so a reply byte-identical to the header
      the probe sent is a reflection and is rejected (257 review WR-01).

    Anything else is False: a TLS alert record (AMQPS / Redis TLS ports), Redis
    ``-ERR``, Kafka bytes, random bytes, another frame or method, silence,
    reset, short read. The old rule (any non-empty reply) reported TLS ports as
    plaintext AMQP. The frame body is never parsed beyond the method ids.
    """
    # 257 review WR-02: one overall deadline for connect + send + reads.
    deadline = time.monotonic() + timeout
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            return _amqp_judge(sock, deadline)
    except (OSError, struct.error):
        return False


# ---------------------------------------------------------------------------
# RabbitMQ: management API enrichment (RABBIT-03 / D-09)
# ---------------------------------------------------------------------------

def _enrich_rabbitmq_mgmt(
    host: str,
    port: int = 15672,
    logger=None,
    *,
    credentials: "dict | None" = None,
    allow_cleartext: bool = False,
) -> dict:
    """Phase 57 / CR-05, CR-06. urllib.request GET /api/overview.

    Default (allow_cleartext=False): refuses HTTP probing entirely (returns {}).
    Cleartext opt-in (allow_cleartext=True): issues HTTP request anonymously
    unless `credentials` dict carries {"user", "pass_env"} AND the env var is
    set; then sends Basic auth.

    No `requests` dependency (D-09).
    Returns {} on connection failure or non-401 HTTP error.
    Returns {"mgmt_auth": "rejected_401"} on 401 (informational).
    """
    # Default: no probe over plaintext (CR-06).
    if not allow_cleartext:
        return {}

    url = f"http://{host}:{port}/api/overview"
    headers: dict = {}
    sent_auth = False
    if credentials:
        user = credentials.get("user", "") if isinstance(credentials, dict) else getattr(credentials, "user", "")
        pass_env = credentials.get("pass_env", "") if isinstance(credentials, dict) else getattr(credentials, "pass_env", "")
        password = os.environ.get(str(pass_env), "") if pass_env else ""
        if password:
            creds_bytes = base64.b64encode(f"{user}:{password}".encode()).decode()
            headers["Authorization"] = f"Basic {creds_bytes}"
            sent_auth = True
        # Else: anonymous fallback (D-05) — no header, no error
    req = urllib.request.Request(url, headers=headers)
    # do not follow redirects: a 3xx surfaces as HTTPError below
    opener = urllib.request.build_opener(_NoRedirectHandler)
    try:
        with opener.open(req, timeout=5) as resp:
            data = json.loads(resp.read())
            return {
                "rabbitmq_version": data.get("rabbitmq_version"),
                "erlang_version": data.get("erlang_version"),
                "listeners": data.get("listeners", []),
                "node": data.get("node"),
                "_sent_auth": sent_auth,
            }
    except urllib.error.HTTPError as e:
        if e.code == 401:
            if logger:
                logger.debug(
                    f"RabbitMQ mgmt API anonymous probe rejected on {host}:{port} (401 — informational)"
                )
            return {"mgmt_auth": "rejected_401", "_sent_auth": sent_auth}
        if logger:
            logger.debug(f"RabbitMQ mgmt API HTTP error {e.code} on {host}:{port}")
        return {}
    except Exception as e:
        if logger:
            logger.debug(f"RabbitMQ mgmt API failed on {host}:{port}: {e}")
        return {}


# ---------------------------------------------------------------------------
# KAFKA-04 enrichment helper (kafka-python AdminClient)
# ---------------------------------------------------------------------------

def _enrich_kafka_admin(host: str, port: int, logger=None) -> dict:
    """KAFKA-04: best-effort kafka-python AdminClient enrichment. Returns {} on any failure (D-08)."""
    if not KAFKA_AVAILABLE:
        return {}
    try:
        admin = KafkaAdminClient(
            bootstrap_servers=[f"{host}:{port}"],
            security_protocol="SSL",
            ssl_check_hostname=False,
            ssl_cafile=None,
            request_timeout_ms=5000,
        )
        result = admin.describe_configs([ConfigResource(ConfigResourceType.BROKER, "0")])
        interesting = {"ssl.enabled.protocols", "ssl.cipher.suites", "ssl.client.auth",
                       "listeners", "advertised.listeners"}
        enrichment = {}
        for _resource, entries in result.items():
            for entry in entries:
                if entry.name in interesting:
                    enrichment[entry.name] = entry.value
        admin.close()
        return enrichment
    except Exception as e:
        if logger:
            logger.debug(f"kafka-python enrichment failed for {host}:{port}: {e}")
        return {}


# ---------------------------------------------------------------------------
# Per-host orchestrator
# ---------------------------------------------------------------------------

def scan_one_kafka(
    host: str,
    port: int,
    timeout: int,
    logger: Optional[Logger] = None,
    session_start: Optional[datetime] = None,
    *,
    probe_mode: Optional[str] = None,
    speculative: bool = False,
) -> Optional[CryptoEndpoint]:
    """Probe a single Kafka host:port. Returns endpoint or None.

    Phase 277 D-31: ``speculative`` marks a host added only because a port was
    open. A TLS row there is kept only when this family's own greeting was
    answered, an sslyze error row only when the greeting is answered too;
    otherwise one verbose log line and no row.

    Port 9092 -> plaintext detection (KAFKA-02). Port 9093/9094 -> sslyze (KAFKA-01/KAFKA-03).
    Optionally enriches with kafka-python AdminClient (KAFKA-04).

    Phase 190 / TRIAGE-06: `probe_mode` decouples the plaintext-vs-TLS decision from
    the literal port number, keyword-only, default None. `probe_mode=None` preserves
    the legacy `port == 9092` dispatch byte-for-byte (every existing caller/test is
    unaffected). `probe_mode="plaintext"` / `"tls"` selects the path directly and the
    port number is not consulted for routing — needed because operator-declared
    non-default ports (e.g. this lab's Kafka 29092 PLAINTEXT listener) would
    otherwise be silently misrouted to the sslyze TLS path and return None.
    """
    if probe_mode is None:
        is_plaintext = (port == 9092)
    elif probe_mode == "plaintext":
        is_plaintext = True
    elif probe_mode == "tls":
        is_plaintext = False
    else:
        raise ValueError(f"scan_one_kafka: unrecognized probe_mode={probe_mode!r}")

    if is_plaintext:
        if _detect_kafka_plaintext(host, port):
            ep = CryptoEndpoint(host=host, port=port, protocol="KAFKA-PLAIN")
            ep.service_detail = f"KAFKA-PLAIN:{port}"
            ep.scanned_at = (session_start or datetime.now(timezone.utc)).replace(tzinfo=None)
            return ep
        return None

    # TLS ports 9093 / 9094
    outcome = SslyzeOutcome()
    ep = _scan_one_sslyze_kafka(host, port, timeout, logger, outcome=outcome)
    if ep is None:
        if outcome.reason == FALLBACK_API_ERROR and _tcp_listening(host, port):
            if speculative:
                if not _tls_greeting(host, port, timeout, _kafka_judge):
                    _log_speculative_drop(logger, host, port, "Kafka")
                    return None
                row = _sslyze_api_error_row(host, port, "KAFKA-TLS", outcome.exc_type, session_start)
                row._family_confirmed = True
                return row
            return _sslyze_api_error_row(host, port, "KAFKA-TLS", outcome.exc_type, session_start)
        # Phase 278 D-64: no worker free, or the run did not finish: a not-assessed row, never a silence
        if outcome.reason in (FALLBACK_NO_SSLYZE_SLOT, FALLBACK_TIMED_OUT) and _tcp_listening(host, port):
            if speculative and not _tls_greeting(host, port, timeout, _kafka_judge):
                _log_speculative_drop(logger, host, port, "Kafka")
                return None
            return _not_assessed_or_none(outcome, host, port, "KAFKA-TLS", session_start,
                                         family_check=True if speculative else None)
        return None
    ep.protocol = "KAFKA-TLS"
    ep.service_detail = f"KAFKA-TLS:{port}"
    ep.scanned_at = (session_start or datetime.now(timezone.utc)).replace(tzinfo=None)

    # Phase 277 D-09: ask this port for Kafka's own greeting over TLS. The
    # answer names the row (run_scan's dedupe) and gates the enrichment (D-24).
    ep._family_confirmed = _tls_greeting(host, port, timeout, _kafka_judge)
    if speculative and not ep._family_confirmed:
        _log_speculative_drop(logger, host, port, "Kafka")
        return None

    # KAFKA-04 optional enrichment — never fails the scan. Phase 277 D-24: only
    # after the port answered a Kafka greeting; a Redis or AMQP port is not
    # handed a SASL-capable admin client.
    if ep._family_confirmed:
        enrichment = _enrich_kafka_admin(host, port, logger)
        if enrichment:
            # Stash enrichment dict on a discoverable attribute for Plan 06 aggregation
            setattr(ep, "_kafka_admin_enrichment", enrichment)
    return ep


# ---------------------------------------------------------------------------
# Top-level driver — Kafka
# ---------------------------------------------------------------------------

def scan_kafka_targets(
    hosts: List[str],
    timeout: int,
    profile: str = "standard",
    logger: Optional[Logger] = None,
    session_start: Optional[datetime] = None,
    motion_concurrency: int = 50,
    *,
    port_overrides: Optional[Dict[str, List[int]]] = None,
    speculative_hosts: Optional[List[str]] = None,
) -> List[CryptoEndpoint]:
    """Probe Kafka hosts on 9092 (plaintext), 9093 (TLS), and 9094 (TLS, standard/deep only).

    KAFKA-01: sslyze probe on 9093.
    KAFKA-02: TCP detection on 9092.
    KAFKA-03: 9094 included for standard/deep profiles.
    STRUCT-01: session_start propagated to every ep.scanned_at; no bare now() calls in this module.

    Phase 190 / TRIAGE-06 / RQ-1: `port_overrides` is a shared flat `host -> [ports]`
    map (the SAME map is handed to all three drivers, RESEARCH Pitfall 1) built from
    `connectors.broker_targets`. Override ports are ADDITIVE to the family defaults —
    an operator can't lose coverage by declaring an extra port. Each override port is
    probed in BOTH modes (`probe_mode="plaintext"` and `"tls"`), since the operator
    names a port, not a listener type. A port that duplicates a default is not
    re-probed. A foreign-family port (e.g. RabbitMQ's 25671) harmlessly probes and
    finds nothing — no protocol-family inference is attempted from the port number.
    `port_overrides=None`/`{}` reproduces today's exact task list.

    Phase 277 D-31: `speculative_hosts` names hosts added only because a port was
    open (DETECT-15); see `scan_one_kafka`. `None` keeps every host as before.
    """
    results: List[CryptoEndpoint] = []
    spec = _speculative_set(speculative_hosts)
    ports = [9092, 9093]
    if profile in ("standard", "deep"):
        ports.append(9094)
    tasks: List[Tuple[str, int, Optional[str]]] = [(h, p, None) for h in hosts for p in ports]
    override_map = port_overrides or {}
    for h in hosts:
        for p in override_map.get(h, []):
            if p in ports:
                if p == 9092:
                    # Phase 277 D-23: 9092 is probed in plaintext as a default, so
                    # an explicit 9092 that speaks TLS was never asked. The
                    # operator listed it, so ask once in TLS as well.
                    tasks.append((h, p, "tls"))
                continue
            tasks.append((h, p, "plaintext"))
            tasks.append((h, p, "tls"))
    if not tasks:
        return results
    if logger:
        logger.stamp(
            f"Starting Kafka scans: {len(tasks)} probes "
            f"({len(hosts)} hosts x {len(ports)} default ports + overrides)"
        )
    with ThreadPoolExecutor(max_workers=min(len(tasks), motion_concurrency)) as ex:
        futs = {
            ex.submit(
                scan_one_kafka, h, p, timeout, logger, session_start,
                probe_mode=mode,
                **_spec_kwargs(h, p, spec, override_map),
            ): (h, p)
            for h, p, mode in tasks
        }
        for f in as_completed(futs):
            ep = f.result()
            if ep is not None:
                results.append(ep)
    _warn_api_errors(logger, results, "Kafka")
    _warn_not_assessed(logger, results, "Kafka")
    if logger:
        logger.stamp(f"Kafka scans complete: {len(results)} endpoints")
    return results


# ---------------------------------------------------------------------------
# RabbitMQ: per-host orchestrator
# ---------------------------------------------------------------------------

def scan_one_rabbitmq(
    host: str,
    port: int,
    timeout: int,
    *,
    protocol_label: str = "AMQPS",
    logger: Optional[Logger] = None,
    session_start: Optional[datetime] = None,
    probe_mode: Optional[str] = None,
    speculative: bool = False,
) -> Optional[CryptoEndpoint]:
    """Probe a single RabbitMQ-family endpoint.

    Phase 277 D-31: ``speculative`` as in `scan_one_kafka`, with the AMQP greeting.

    Port 5672 -> AMQP plaintext detection (RABBIT-02).
    Other ports -> sslyze direct-TLS probe with caller-supplied protocol_label.
    protocol_label values: "AMQPS" (5671 self-hosted), "AMQPS/Azure-ServiceBus" (5671 cloud),
    "HTTPS/AWS-SQS" (443 cloud).

    Phase 190 / TRIAGE-06: `probe_mode` (keyword-only, default None) decouples the
    plaintext-vs-TLS decision from the literal port number the same way
    `scan_one_kafka` does. `probe_mode=None` preserves the legacy `port == 5672`
    dispatch byte-for-byte; `"plaintext"`/`"tls"` selects the path directly.
    """
    if probe_mode is None:
        is_plaintext = (port == 5672)
    elif probe_mode == "plaintext":
        is_plaintext = True
    elif probe_mode == "tls":
        is_plaintext = False
    else:
        raise ValueError(f"scan_one_rabbitmq: unrecognized probe_mode={probe_mode!r}")

    if is_plaintext:
        if _detect_amqp_plaintext(host, port):
            ep = CryptoEndpoint(host=host, port=port, protocol="AMQP-PLAIN")
            ep.service_detail = f"AMQP-PLAIN:{port}"
            ep.scanned_at = (session_start or datetime.now(timezone.utc)).replace(tzinfo=None)
            return ep
        return None

    outcome = SslyzeOutcome()
    ep = _scan_one_sslyze_broker(host, port, timeout, logger, outcome=outcome)
    if ep is None:
        if outcome.reason == FALLBACK_API_ERROR and _tcp_listening(host, port):
            if speculative:
                if not _tls_greeting(host, port, timeout, _amqp_judge):
                    _log_speculative_drop(logger, host, port, "AMQP")
                    return None
                row = _sslyze_api_error_row(host, port, protocol_label, outcome.exc_type, session_start)
                row._family_confirmed = True
                return row
            return _sslyze_api_error_row(host, port, protocol_label, outcome.exc_type, session_start)
        # Phase 278 D-64: no worker free, or the run did not finish: a not-assessed row, never a silence
        if outcome.reason in (FALLBACK_NO_SSLYZE_SLOT, FALLBACK_TIMED_OUT) and _tcp_listening(host, port):
            if speculative and not _tls_greeting(host, port, timeout, _amqp_judge):
                _log_speculative_drop(logger, host, port, "AMQP")
                return None
            return _not_assessed_or_none(outcome, host, port, protocol_label, session_start,
                                         family_check=True if speculative else None)
        return None
    ep.protocol = protocol_label
    ep.service_detail = f"{protocol_label}:{port}"
    ep.scanned_at = (session_start or datetime.now(timezone.utc)).replace(tzinfo=None)
    if protocol_label == "AMQPS":
        # Phase 277 D-09: self-hosted AMQP only. The Azure Service Bus and AWS
        # SQS labels name a cloud endpoint, not a guess, and are not asked.
        ep._family_confirmed = _tls_greeting(host, port, timeout, _amqp_judge)
        if speculative and not ep._family_confirmed:
            _log_speculative_drop(logger, host, port, "AMQP")
            return None
    return ep


# ---------------------------------------------------------------------------
# RabbitMQ: top-level driver (RABBIT-01..05 + Azure SB + AWS SQS)
# ---------------------------------------------------------------------------

def scan_rabbitmq_targets(
    hosts: List[str],
    azure_namespaces: Optional[List[str]] = None,
    sqs_regions: Optional[List[str]] = None,
    timeout: int = 5,
    logger: Optional[Logger] = None,
    session_start: Optional[datetime] = None,
    *,
    security=None,
    broker_credentials: "Optional[Dict]" = None,
    motion_concurrency: int = 50,
    port_overrides: Optional[Dict[str, List[int]]] = None,
    speculative_hosts: Optional[List[str]] = None,
) -> List[CryptoEndpoint]:
    """RABBIT-01..05. Probe self-hosted RabbitMQ + Azure SB + AWS SQS in parallel.

    Phase 57 / CR-05, CR-06:
    - security: SecurityCfg instance (controls allow_cleartext_broker_probe flag)
    - broker_credentials: dict[host:port -> BrokerCredential] for per-host auth

    Self-hosted: ports 5672 (AMQP plaintext detection) and 5671 (AMQPS via sslyze).
    Azure Service Bus: {namespace}.servicebus.windows.net:5671 (D-03, RABBIT-04).
    AWS SQS: sqs.{region}.amazonaws.com:443 (D-04, RABBIT-05).
    RABBIT-03: Management API enrichment (best-effort, attaches to 5671 ep for that host).
    STRUCT-01: session_start propagated; no bare now() calls in this module.

    Phase 190 / TRIAGE-06 / RQ-1: `port_overrides` (shared flat `host -> [ports]` map,
    same map handed to all three drivers) adds ADDITIVE self-hosted probes only —
    Azure SB / AWS SQS cloud task construction is untouched. Each override port not
    already a self-hosted default (5672/5671) is probed in both plaintext and TLS
    modes. `port_overrides=None`/`{}` reproduces today's exact task list.

    Phase 277 D-22 / D-31: `speculative_hosts` names hosts added only because a
    port was open (DETECT-15). They are left out of the management loop below, so
    no credential is looked up for them, no request goes to port 15672 and no
    cleartext or credential advisory names them, whatever
    `allow_cleartext_broker_probe` says. Their TLS rows need the AMQP greeting.
    """
    results: List[CryptoEndpoint] = []
    spec = _speculative_set(speculative_hosts)
    azure_namespaces = azure_namespaces or []
    sqs_regions = sqs_regions or []

    # Self-hosted: 5672 (AMQP plaintext), 5671 (AMQPS)
    default_self_ports = {5672, 5671}
    self_tasks: List[Tuple[str, int, str, Optional[str]]] = (
        [(h, 5672, "AMQPS", None) for h in hosts]
        + [(h, 5671, "AMQPS", None) for h in hosts]
    )
    override_map = port_overrides or {}
    for h in hosts:
        for p in override_map.get(h, []):
            if p in default_self_ports:
                if p == 5672:
                    # Phase 277 D-23: see scan_kafka_targets for 9092.
                    self_tasks.append((h, p, "AMQPS", "tls"))
                continue
            self_tasks.append((h, p, "AMQPS", "plaintext"))
            self_tasks.append((h, p, "AMQPS", "tls"))
    # Azure SB: {ns}.servicebus.windows.net:5671 (D-03)
    azure_tasks = [
        (f"{ns}.servicebus.windows.net", 5671, "AMQPS/Azure-ServiceBus", None)
        for ns in azure_namespaces
    ]
    # AWS SQS: sqs.{region}.amazonaws.com:443 (D-04)
    sqs_tasks = [
        (f"sqs.{r}.amazonaws.com", 443, "HTTPS/AWS-SQS", None)
        for r in sqs_regions
    ]
    all_tasks = self_tasks + azure_tasks + sqs_tasks
    if not all_tasks:
        return results
    if logger:
        logger.stamp(
            f"Starting RabbitMQ scans: {len(all_tasks)} probes "
            f"(self={len(self_tasks)} azure={len(azure_tasks)} sqs={len(sqs_tasks)})"
        )
    with ThreadPoolExecutor(max_workers=min(len(all_tasks), motion_concurrency)) as ex:
        futs = {
            ex.submit(
                scan_one_rabbitmq, host, port, timeout,
                protocol_label=label, logger=logger, session_start=session_start,
                probe_mode=mode,
                **_spec_kwargs(host, port, spec, override_map),
            ): (host, port)
            for host, port, label, mode in all_tasks
        }
        for f in as_completed(futs):
            ep = f.result()
            if ep is not None:
                results.append(ep)

    _warn_api_errors(logger, results, "RabbitMQ/AMQP")
    _warn_not_assessed(logger, results, "RabbitMQ/AMQP")

    # RABBIT-03 / Phase 57 CR-05, CR-06: management API enrichment per self-hosted host
    # (best-effort, attaches to first AMQPS endpoint for that host)
    allow_cleartext = bool(security and getattr(security, "allow_cleartext_broker_probe", False))
    broker_credentials = broker_credentials or {}
    for host in hosts:
        if _norm_host(host) in spec:
            # D-22: a host only guessed from open ports is never sent a
            # credential or a management request, and no advisory names it.
            continue
        # Phase 193 review CR-03: documented "default" fallback — the
        # dashboard's single-slot credential UI files its entry under the
        # literal host key "default", which applies to any host lacking a
        # host-specific "host:port" entry.
        cred_obj = broker_credentials.get(f"{host}:15672") or broker_credentials.get("default")
        cred_dict = None
        if cred_obj is not None:
            cred_dict = {
                "user": getattr(cred_obj, "user", "") if not isinstance(cred_obj, dict) else cred_obj.get("user", ""),
                "pass_env": getattr(cred_obj, "pass_env", "") if not isinstance(cred_obj, dict) else cred_obj.get("pass_env", ""),
            }
        mgmt = _enrich_rabbitmq_mgmt(
            host, port=15672, logger=logger,
            credentials=cred_dict,
            allow_cleartext=allow_cleartext,
        )
        if mgmt:
            for ep in results:
                if ep.host == host and ep.protocol == "AMQPS":
                    setattr(ep, "_rabbit_mgmt_enrichment", mgmt)
                    break

        # Emit HIGH advisories for opt-in probes (D-10 / CR-05, CR-06)
        now_ts = (session_start or datetime.now(timezone.utc)).replace(tzinfo=None)
        if allow_cleartext:
            # Cleartext mgmt-api advisory: one per host when HTTP probe is attempted
            # (emitted regardless of whether urlopen succeeded or raised an exception)
            results.append(CryptoEndpoint(
                host=host, port=15672, protocol="ADVISORY",
                service_detail=ADVISORY_BROKER_CLEARTEXT,
                severity="HIGH", scan_error_category="config",
                scanned_at=now_ts,
            ))
        if cred_dict:
            # Credential-probe advisory: only when env-var password was actually set
            pass_env = cred_dict.get("pass_env", "")
            password = os.environ.get(str(pass_env), "") if pass_env else ""
            if password:
                results.append(CryptoEndpoint(
                    host=host, port=15672, protocol="ADVISORY",
                    service_detail=ADVISORY_BROKER_CREDENTIAL,
                    severity="HIGH", scan_error_category="config",
                    scanned_at=now_ts,
                ))
    if logger:
        logger.stamp(f"RabbitMQ scans complete: {len(results)} endpoints")
    return results


# ---------------------------------------------------------------------------
# Redis: plaintext detection constant
# ---------------------------------------------------------------------------

REDIS_INLINE_TIMEOUT = 2

# Phase 265 D-11 (broker half): every protocol label this module emits, by
# family. run_scan.py's resume filter imports these; every emitted broker label
# must be a member (tests/test_redis_fingerprint_265.py checks the union equals
# findings_evaluator.BROKER_PROTOCOLS). Names end in _LABELS, not _PROTOCOLS, so
# tests/test_protocol_label_completeness.py does not collect them a second time.
KAFKA_PROTOCOL_LABELS = frozenset({"KAFKA-TLS", "KAFKA-PLAIN"})
RABBIT_PROTOCOL_LABELS = frozenset({
    "AMQPS", "AMQP-PLAIN", "AMQPS/Azure-ServiceBus", "HTTPS/AWS-SQS",
})
REDIS_PROTOCOL_LABELS = frozenset({"REDIS-TLS", "REDIS-PLAIN"})


# ---------------------------------------------------------------------------
# Redis: plaintext PING detection (REDIS-02)
# ---------------------------------------------------------------------------

# Phase 265 D-13: the only replies a Redis server gives to an inline PING.
# +PONG (open), -NOAUTH (requirepass set) and -DENIED (protected mode).
# -NOPERM is deliberately excluded: the locked D-13 set is these three.
_REDIS_PING_REPLY_PREFIXES = (b"+PONG", b"-NOAUTH", b"-DENIED")


def is_redis_ping_reply(data: bytes) -> bool:
    """Phase 265 D-13. True only when ``data`` is a real Redis reply to PING.

    A prefix rule over ``_REDIS_PING_REPLY_PREFIXES`` (so ``b"+PONGX"`` also
    matches). A POP3 '+OK' greeting, any '-ERR' line and a '*' array reply are
    other line protocols, not plaintext Redis (Phase 257 D-36 precedent: a
    plaintext finding needs a well-formed reply from the protocol itself).
    -NOPERM is deliberately not in the locked set.
    """
    return bool(data) and data.startswith(_REDIS_PING_REPLY_PREFIXES)


def _redis_judge(sock: socket.socket, deadline: float) -> Optional[str]:
    """Phase 277 D-09: send an inline PING on an open socket and judge the reply.

    Returns "PONG", "NOAUTH" or "DENIED" when the server answered one of the
    three replies of ``_REDIS_PING_REPLY_PREFIXES``, else None. One PING is
    sent, no AUTH and no other command. At most 7 reply bytes are read (the
    length of ``+PONG\\r\\n``) by ``deadline``. Raises OSError; callers decide.
    """
    sock.settimeout(max(deadline - time.monotonic(), 0.001))
    sock.sendall(b"PING\r\n")
    data = _read_exact(sock, 7, deadline)
    if not is_redis_ping_reply(data):
        return None
    return redis_kind_from_reply(data)


def _detect_redis_plaintext(
    host: str, port: int, timeout: int = REDIS_INLINE_TIMEOUT,
) -> Optional[str]:
    """REDIS-02 / Phase 265 D-13 / Phase 277 D-04. Send PING; return the kind.

    Only +PONG / -NOAUTH / -DENIED count, and the answer is "PONG", "NOAUTH" or
    "DENIED" (the kind the server proved). Anything else, including -NOPERM and
    a connection error, is None. Nothing the server sent is kept beyond that.
    """
    deadline = time.monotonic() + timeout
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            return _redis_judge(sock, deadline)
    except (ConnectionRefusedError, OSError, socket.timeout):
        return None


# ---------------------------------------------------------------------------
# Redis: IP address detection helper for SNI suppression (REDIS-01)
# ---------------------------------------------------------------------------

def _is_ip_redis(host: str) -> bool:
    """Crude IPv4/IPv6 detection — SNI is suppressed for raw IP addresses (REDIS-01)."""
    import ipaddress
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


# ---------------------------------------------------------------------------
# Redis: raw ssl.SSLContext TLS probe (REDIS-01)
# ---------------------------------------------------------------------------

def _redis_tls_attempt(
    host: str, port: int, ctx: "ssl.SSLContext", deadline: float,
) -> CryptoEndpoint:
    """One TLS connection to a Redis port: the row, and what the PING answered."""
    server_hostname = host if not _is_ip_redis(host) else None
    with socket.create_connection((host, port), timeout=_left(deadline)) as sock:
        sock.settimeout(_left(deadline))
        with ctx.wrap_socket(sock, server_hostname=server_hostname) as ssock:
            ver = ssock.version()
            cip = ssock.cipher()                  # tuple (name, protocol, bits)
            der = ssock.getpeercert(binary_form=True)
            ep = CryptoEndpoint(host=host, port=port, protocol="REDIS-TLS")
            ep.tls_version = ver
            ep.cipher_suite = _stored_suite_name(cip[0]) if cip else None
            if der:
                cert = x509.load_der_x509_certificate(der, default_backend())
                alg, size = _pubkey_info(cert.public_key())
                alg = _relabel_rsa_pss(cert, alg)  # Phase 277 D-12
                ep.cert_pubkey_alg = alg
                ep.cert_pubkey_size = size
                ep.cert_subject = cert.subject.rfc4514_string()
                ep.cert_issuer = cert.issuer.rfc4514_string()
            # Phase 277 D-09/D-11: the same connection carries one PING. A judge
            # error (a client-certificate alert, a stalled peer) is "no answer",
            # never an exception, and never costs more than the deadline.
            try:
                ep._family_confirmed = _redis_judge(ssock, deadline) is not None
            except Exception:
                ep._family_confirmed = False
            return ep


def _probe_redis_tls(host: str, port: int, timeout: int = 5) -> Optional[CryptoEndpoint]:
    """REDIS-01. Raw ssl.SSLContext probe — sslyze CANNOT speak Redis (no app-layer banner).

    Phase 277 D-34: when the default client context fails with an SSLError that
    is not a timeout (a server that offers only RSA key exchange, as the lab's
    redis-tls does), ONE more connection is made with the permissive context
    inside the same deadline, sending only the PING. If both fail the row keeps
    the FIRST attempt's error text.
    """
    deadline = time.monotonic() + timeout
    first_error: Optional[BaseException] = None
    for ctx_factory in (_default_client_context, _permissive_client_context):
        try:
            return _redis_tls_attempt(host, port, ctx_factory(), deadline)
        except ConnectionRefusedError:
            if first_error is None:
                return None
            break
        except Exception as e:
            if first_error is None:
                first_error = e
                if _may_retry_permissive(e, deadline):
                    continue
            break
    ep = CryptoEndpoint(host=host, port=port, protocol="REDIS-TLS")
    ep.scan_error = safe_str(first_error)
    return ep


# ---------------------------------------------------------------------------
# Redis: redis-py CONFIG GET enrichment (REDIS-03 / D-08)
# ---------------------------------------------------------------------------

def _enrich_redis_config(host: str, port: int, logger=None, *, allow_cleartext: bool = False) -> dict:
    """REDIS-03 / D-08 / Phase 57 CR-06. redis-py CONFIG GET tls-*.

    Default: ssl_cert_reqs="required" (enforces TLS chain verification).
    allow_cleartext=True: ssl_cert_reqs set to none (opt-in for degraded environments).
    NOAUTH/NOPERM degrade silently to {}.
    """
    if not REDIS_AVAILABLE:
        return {}
    ssl_cert_reqs = "none" if allow_cleartext else "required"  # CR-06: TLS-required default
    try:
        r = redis_lib.Redis(
            host=host, port=port, ssl=True, ssl_cert_reqs=ssl_cert_reqs,
            socket_timeout=5, socket_connect_timeout=5,
        )
        tls_config = r.config_get("tls-*")
        r.close()
        return tls_config or {}
    except redis_lib.exceptions.AuthenticationError as e:
        if logger:
            logger.debug(f"redis enrichment NOAUTH for {host}:{port}: {e}")
        return {}
    except redis_lib.exceptions.NoPermissionError as e:
        if logger:
            logger.debug(f"redis enrichment NOPERM for {host}:{port}: {e}")
        return {}
    except Exception as e:
        if logger:
            logger.debug(f"redis enrichment failed for {host}:{port}: {e}")
        return {}


# ---------------------------------------------------------------------------
# Redis: shared REDIS-PLAIN row constructor (Phase 265 D-15a)
# ---------------------------------------------------------------------------

def build_redis_plain_endpoint(
    host: str, port: int, session_start: Optional[datetime] = None,
    *, reply_kind: Optional[str] = None,
) -> CryptoEndpoint:
    """Phase 265 D-15a. The one place a REDIS-PLAIN row is built.

    Used by ``scan_one_redis`` and by run_scan.py for a fingerprint-born Redis
    row, so both paths write identical protocol / service_detail / scanned_at.

    Phase 277 D-04: ``reply_kind`` ("PONG", "NOAUTH" or "DENIED") is stored as
    ``REDIS-PLAIN:{port}:{KIND}``. Any other value (including a patched ``True``)
    writes the kind-less form, which reads as "reply not recorded".
    """
    ep = CryptoEndpoint(host=host, port=port, protocol="REDIS-PLAIN")
    ep.service_detail = redis_plain_detail(port, reply_kind)
    ep.scanned_at = (session_start or datetime.now(timezone.utc)).replace(tzinfo=None)
    return ep


# ---------------------------------------------------------------------------
# Redis: per-host orchestrator (REDIS-01..03)
# ---------------------------------------------------------------------------

def scan_one_redis(
    host: str,
    port: int,
    timeout: int,
    logger: Optional[Logger] = None,
    session_start: Optional[datetime] = None,
    *,
    allow_cleartext: bool = False,
    probe_mode: Optional[str] = None,
    speculative: bool = False,
) -> Optional[CryptoEndpoint]:
    """Probe a single Redis host:port. Port 6379 -> plaintext detection; 6380 -> raw ssl probe.

    Phase 190 / TRIAGE-06: `probe_mode` (keyword-only, default None) decouples the
    plaintext-vs-TLS decision from the literal port number, mirroring
    `scan_one_kafka`/`scan_one_rabbitmq`. `probe_mode=None` preserves the legacy
    `port == 6379` dispatch byte-for-byte; `"plaintext"`/`"tls"` selects directly.

    Phase 277 D-21 / D-31: ``speculative`` marks a host added only because a port
    was open. Its TLS row, an error row included, is kept only when the PING was
    answered; otherwise one verbose log line and no row (6380 included).
    """
    if probe_mode is None:
        is_plaintext = (port == 6379)
    elif probe_mode == "plaintext":
        is_plaintext = True
    elif probe_mode == "tls":
        is_plaintext = False
    else:
        raise ValueError(f"scan_one_redis: unrecognized probe_mode={probe_mode!r}")

    if is_plaintext:
        reply_kind = _detect_redis_plaintext(host, port)
        if reply_kind:
            return build_redis_plain_endpoint(
                host, port, session_start, reply_kind=reply_kind)
        return None

    ep = _probe_redis_tls(host, port, timeout)
    if ep is None:
        return None
    if speculative and getattr(ep, "_family_confirmed", None) is not True:
        _log_speculative_drop(logger, host, port, "Redis")
        return None
    if probe_mode == "tls" and ep.scan_error and not ep.tls_version:
        # Phase 190 CR-01: probe_mode="tls" is only ever set for speculative
        # override-port probes (the same flat host->ports map is handed to all
        # three drivers, so most override ports belong to a foreign family).
        # A non-refused failure there (TLS handshake against a plaintext
        # listener, timeout, RST) must "find nothing" — persisting the
        # error row would pollute results with a spurious REDIS-TLS endpoint
        # per override port AND mark the (host, port) reached, suppressing
        # build_unreached_target_advisories' T-190-03 advisory. The legacy
        # default-port path (probe_mode=None, port 6380) keeps its error
        # reporting: an operator-relevant Redis TLS failure there is signal.
        return None
    ep.service_detail = f"REDIS-TLS:{port}"
    ep.scanned_at = (session_start or datetime.now(timezone.utc)).replace(tzinfo=None)

    # REDIS-03 optional enrichment. Phase 277 D-24: only after the port answered
    # a Redis PING; a Kafka or AMQP port is not handed a Redis client.
    if getattr(ep, "_family_confirmed", None) is True:
        enrichment = _enrich_redis_config(host, port, logger, allow_cleartext=allow_cleartext)
        if enrichment:
            setattr(ep, "_redis_config_enrichment", enrichment)
    return ep


def _redis_suite_check(
    ep: Optional[CryptoEndpoint], host: str, port: int, timeout: int, logger: Optional[Logger] = None,
) -> None:
    """Phase 277 review D-37: record the suite verdict of a Redis TLS port nobody else enumerates.

    Runs the same sslyze enumeration the Kafka and RabbitMQ drivers run, once, and
    copies its ``tls_suite_check`` verdict onto ``ep`` together with the weak suite
    names that made it ``weak`` (Phase 278 D-38: a weak verdict never travels
    without its names, and a withdrawn or failed verdict clears both). Only for a
    row whose PING was answered (never a guessed host that stayed silent, never
    before the greeting). The stored version, suite and certificate stay the
    handshake's, so no score moves; a failed or partial enumeration leaves the
    verdict NULL, which closure reads as "not shown fixed". Never raises.
    """
    if ep is None or ep.protocol != "REDIS-TLS" or not ep.tls_version:
        return
    if getattr(ep, "_family_confirmed", None) is not True:
        return
    outcome = SslyzeOutcome()
    try:
        enumerated = _scan_one_sslyze_broker(host, port, timeout, logger, outcome=outcome)
    except Exception:
        enumerated = None
    if enumerated is None and outcome.reason in (FALLBACK_NO_SSLYZE_SLOT, FALLBACK_TIMED_OUT):
        # Phase 278 D-64: the suites were not enumerated, and the row says so. The handshake's version, suite and
        # certificate stand and no scan_error is added, so the row scores as it did before.
        ep.sslyze_fallback = outcome.reason
    verdict = getattr(enumerated, "tls_suite_check", None)
    names = getattr(enumerated, "tls_weak_suites", None)
    if verdict == BROKER_SUITE_CLEAN:
        # D-41: the handshake's version must be one the enumeration saw accepted
        # (ssl names TLS 1.0 "TLSv1", sslyze "TLSv1.0").
        seen = {"TLSv1" if v == "TLSv1.0" else v for v in getattr(enumerated, "_accepted_versions", ())}
        if ep.tls_version not in seen:
            verdict = None
    if verdict not in (BROKER_SUITE_CLEAN, BROKER_SUITE_WEAK):
        verdict = None
    ep.tls_suite_check = verdict
    ep.tls_weak_suites = names if verdict == BROKER_SUITE_WEAK else None


def _scan_one_redis_target(
    host: str, port: int, mode: Optional[str], timeout: int, logger, session_start,
    *, check_suites: bool, **kw,
) -> Optional[CryptoEndpoint]:
    """``scan_one_redis`` plus, when ``check_suites``, the D-37 suite verdict."""
    ep = scan_one_redis(host, port, timeout, logger, session_start, probe_mode=mode, **kw)
    if check_suites:
        _redis_suite_check(ep, host, port, timeout, logger)
    return ep


# ---------------------------------------------------------------------------
# Redis: top-level driver (REDIS-01..03)
# ---------------------------------------------------------------------------

REDIS_DEFAULT_PORTS: Tuple[int, ...] = (6379, 6380)


def redis_probe_pairs(
    hosts: List[str],
    port_overrides: Optional[Dict[str, List[int]]] = None,
) -> Set[Tuple[str, int]]:
    """Phase 265 review WR-01: the (host, port) pairs ``scan_redis_targets``
    probes in plaintext mode before ``skip_pairs`` is applied.

    A fingerprint-born REDIS-PLAIN row on one of these pairs stands in for the
    clean REDIS-PLAIN row the broker stage would have written itself, so the
    probe-health evidence choice in ``run_scan`` treats it like a broker-born
    row. TLS-mode pairs (6380, and the TLS leg of an override port) are left
    out: a plaintext Redis there produced a REDIS-TLS row with a scan_error,
    which never carried the health evidence (iteration-3 WR-01).
    """
    pairs = {(h, 6379) for h in hosts}
    override_map = port_overrides or {}
    for h in hosts:
        for p in override_map.get(h, []):
            if p in REDIS_DEFAULT_PORTS:
                continue
            pairs.add((h, p))
    return pairs


def scan_redis_targets(
    hosts: List[str],
    timeout: int = 5,
    logger: Optional[Logger] = None,
    session_start: Optional[datetime] = None,
    *,
    security=None,
    motion_concurrency: int = 50,
    port_overrides: Optional[Dict[str, List[int]]] = None,
    skip_pairs: Optional[Set[Tuple[str, int]]] = None,
    speculative_hosts: Optional[List[str]] = None,
) -> List[CryptoEndpoint]:
    """REDIS-01..03. Probe Redis hosts on 6379 (plaintext) and 6380 (TLS) in parallel.

    Phase 190 / TRIAGE-06 / RQ-1: `port_overrides` (shared flat `host -> [ports]` map,
    same map handed to all three drivers) is ADDITIVE to the 6379/6380 defaults. Each
    override port not already a default is probed in both plaintext and TLS modes.
    `port_overrides=None`/`{}` reproduces today's exact task list.

    Phase 265 D-15a: `skip_pairs` (keyword-only) is a set of (host, port) pairs
    that are not probed in any mode, e.g. ports the fingerprint stage already
    recorded as REDIS-PLAIN. `skip_pairs=None` leaves the task list unchanged.

    Phase 277 D-21 / D-31: `speculative_hosts` names hosts added only because a
    port was open (DETECT-15); see `scan_one_redis`. `None` keeps every host as before.
    """
    spec = _speculative_set(speculative_hosts)
    allow_cleartext = bool(security and getattr(security, "allow_cleartext_broker_probe", False))
    results: List[CryptoEndpoint] = []
    ports = list(REDIS_DEFAULT_PORTS)
    tasks: List[Tuple[str, int, Optional[str]]] = [(h, p, None) for h in hosts for p in ports]
    override_map = port_overrides or {}
    for h in hosts:
        for p in override_map.get(h, []):
            if p in ports:
                if p == 6379:
                    # Phase 277 D-23: see scan_kafka_targets for 9092.
                    tasks.append((h, p, "tls"))
                continue
            tasks.append((h, p, "plaintext"))
            tasks.append((h, p, "tls"))
    if skip_pairs:
        before = len(tasks)
        tasks = [t for t in tasks if (t[0], t[1]) not in skip_pairs]
        if logger and before != len(tasks):
            logger.debug(f"Redis scans: skipped {before - len(tasks)} probes already recorded")
    if not tasks:
        return results
    if logger:
        logger.stamp(
            f"Starting Redis scans: {len(tasks)} probes ({len(hosts)} hosts x {len(ports)} default ports + overrides)"
        )
    with ThreadPoolExecutor(max_workers=min(len(tasks), motion_concurrency)) as ex:
        futs = {
            ex.submit(
                _scan_one_redis_target, h, p, mode, timeout, logger, session_start,
                allow_cleartext=allow_cleartext,
                # Phase 277 review D-37: a default TLS port nobody listed is asked by
                # this driver alone; a listed one is enumerated by the sslyze drivers.
                check_suites=(mode is None and p != 6379 and p not in override_map.get(h, [])),
                **_spec_kwargs(h, p, spec, override_map),
            ): (h, p)
            for h, p, mode in tasks
        }
        for f in as_completed(futs):
            ep = f.result()
            if ep is not None:
                results.append(ep)
    if logger:
        logger.stamp(f"Redis scans complete: {len(results)} endpoints")
    return results
