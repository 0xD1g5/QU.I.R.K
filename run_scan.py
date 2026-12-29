import argparse
import copy
import json
import math
import multiprocessing
import os
import shutil
import sys
import time
from datetime import datetime, timezone
from collections import Counter
from typing import List, Tuple, Dict, Any, Optional

# Windows consoles default to the cp1252 codec, which cannot encode the Unicode
# glyphs QUIRK emits (e.g. the "→" arrow in --help, score gauges, roadmap output).
# Reconfigure stdout/stderr to UTF-8 on Windows so the frozen sensor binary and
# the CLI render correctly instead of raising UnicodeEncodeError. No-op on
# POSIX, where stdout is already UTF-8.
if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):  # stream replaced or not a TextIOWrapper
            pass

from quirk.config import load_config, _parse_host_port
from quirk.config_redaction import credential_is_set  # Phase 192 / OBS-01 / D-05
from quirk.util.safe_exc import safe_str
from quirk.util.broker_detail import (  # Phase 277 DETECT-17
    BROKER_TLS_LABEL_BY_FAMILY, DEFAULT_PORT_FAMILY, broker_tls_detail,
)
from quirk.util.scanner_binaries import SCANNER_BINARIES  # Phase 235.1 D-05
from quirk.scanner.sslyze_compat import FALLBACK_API_ERROR, FALLBACK_ERROR, FALLBACK_UNAVAILABLE  # Phase 246 review WR-01; 247 D-19
from quirk.scanner.target_outcome import (  # Phase 235.3 D-05
    OUTCOME_ANSWERED,
    OUTCOME_AUTH_FAILED,
    OUTCOME_INVALID_CONFIG,
    OUTCOME_MISSING_CREDENTIALS,
    OUTCOME_REFUSED,
    OUTCOME_SCANNER_ERROR,
    OUTCOME_TO_SKIP_REASON,
    OUTCOME_UNEXPECTED_RESPONSE,
    OUTCOME_UNREACHABLE,
    PER_TARGET_ERROR_CATEGORY,
    ADVISORY_COUNTED_BY_TARGET_ROWS,
    SKIP_REASON_TO_ADVISORY_CATEGORY,
    TargetOutcome,
    TargetOutcomeContractError,
    TargetOutcomes,
    is_advisory_only_error_row,
    outcome_for_cloud_exception,
    redact_target,
)
from quirk.util.jwt_alg import BEARER_ALG_ABSENT_MARKER  # Phase 230 DETECT-05
from quirk.interactive import interactive_config
from quirk.db import init_db, get_session
from quirk.models import (
    CryptoEndpoint,
    ScanPhaseRecord,
    SCAN_PHASE_STATUS_RAN,
    SCAN_PHASE_STATUS_SKIPPED,
    SCAN_PHASE_SKIP_REASONS,
)
from quirk.models_util import latest_successful_hardware_devices  # Phase 159 HWLC-13

from quirk.logging_util import Logger
from quirk.scanner.target_expander import (
    expand_targets,
    _chunked,
    _expand_and_dedup_hosts,
    _MAX_HOSTS_PER_CIDR,
    build_exclude_matcher,
)
from quirk.scanner.fingerprint import fingerprint_service
from quirk.scanner.tls_scanner import scan_tls_targets
from quirk.scanner.ssh_scanner import scan_ssh_targets
from quirk.scanner.hardware_scanner import (  # Phase 127 HWCOMPAT-01
    fingerprint_hardware,
    apply_eol_date,  # Phase 155-05/CR-01: SNMP-only bulk path also needs eol_date populated
    check_in_fingerprint_devices,  # Phase 159 HWLC-13
)
from quirk.scanner.hardware_drift import (  # Phase 158 HWLC-15
    purge_stale_hardware_history,
    persist_and_reconcile,
)
from quirk.scanner.jwt_scanner import ADVISORY_JWKS_VERIFY_DISABLED, scan_jwt_targets
from quirk.scanner.container_scanner import scan_container_targets
from quirk.scanner.source_scanner import SourceTargetsRefused, scan_source_targets
from quirk.scanner.aws_connector import scan_aws_targets
from quirk.scanner.azure_connector import scan_azure_targets
from quirk.scanner.gcp_connector import scan_gcp_targets
from quirk.scanner.dnssec_scanner import scan_dnssec_targets
from quirk.scanner.email_scanner import EMAIL_PROTOCOL_LABELS, scan_email_targets
from quirk.scanner.broker_scanner import (
    scan_kafka_targets, scan_rabbitmq_targets, scan_redis_targets,
    build_unreached_target_advisories,
    build_redis_plain_endpoint,
    redis_probe_pairs,
    _norm_host as _norm_broker_host,
    KAFKA_PROTOCOL_LABELS, RABBIT_PROTOCOL_LABELS, REDIS_PROTOCOL_LABELS,
)

from quirk.discovery.nmap_provider import (
    run_nmap_discovery,
    run_nmap_liveness_check,
    discovery_timeout_for_batch,    # Phase 146 DISC-05
    discovery_timing_template_for_batch,  # Phase 146 DISC-05
)
from quirk.discovery.nmap_parser import to_targets as nmap_to_targets

from quirk.assessment.operator_context import attach_context
from quirk.engine.findings_evaluator import (
    BROKER_TLS_PROTOCOLS,
    derive_report_findings,
)
from quirk.scanner.tls_suite_check import union_weak_names  # Phase 278 D-38
from quirk.util.weak_crypto import (  # 256 review R2 CR-01 / R3 WR-01
    is_undersized_ecdsa, is_undersized_rsa, is_weak_signature_hash, is_weak_tls_suite,
)
from quirk.reports.writer import write_reports
from quirk.reports.content_model import ReportCongruenceError  # D-06: fail-closed report halt

from quirk.engine.profiles import apply_profile
from quirk.engine.cache import scope_hash, load_cache, save_cache, targets_to_serial, serial_to_targets, open_ports_to_serial, serial_to_open_ports, liveness_to_serial, serial_to_liveness, hosts_to_serial, serial_to_hosts
from quirk.engine.rate_limiter import TokenBucket

from quirk import __version__
from quirk.cli.banner import print_banner
from quirk.errors import format_error
from quirk.util.targets import apply_targets_file_override  # D-03
from quirk.util.optional_extra import is_extra_available, nmap_ports_for_scope  # D-08/D-09
from quirk.cli.job_progress import (  # Phase 65 — best-effort job progress updates
    update_job_stage,
    mark_job_completed,
    mark_job_failed,
    mark_job_scan_run_id,    # Phase 237 D-15
    write_scan_checkpoint,   # Phase 67 RESUME-01
    update_batch_progress,   # Phase 146 DISC-04
)

# Phase 163 D-06: deliberately distinct from args.cache_ttl_hours (default 24h) —
# a scan resumed a day later must not silently fall back to full re-probing.
# Bounds cache-file accumulation; correctness comes from scan_run_id-scoped keys.
_RESUME_BATCH_CACHE_TTL_HOURS = 720


def apply_security_cli_overrides(cfg, args) -> None:
    """Phase 57 / D-04: CLI flags can only flip cfg.security.* False -> True.

    An absent CLI flag (default=False) MUST NOT override a True value already
    loaded from YAML. This is an opt-in-only pattern: CLI flags escalate
    permissions, never revoke them.
    """
    if getattr(args, "allow_internal_targets", False):
        cfg.security.allow_internal_targets = True
    if getattr(args, "allow_cleartext_broker_probe", False):
        cfg.security.allow_cleartext_broker_probe = True
    if getattr(args, "allow_insecure_jwks", False):
        cfg.security.allow_insecure_jwks = True


def _error_category(desc: str) -> str:
    if not desc:
        return "UNKNOWN"
    if ":" in desc:
        return desc.split(":", 1)[0].strip()
    return "UNCLASSIFIED"


def _build_nmap_target_list(cfg) -> List[str]:
    targets: List[str] = []
    targets.extend(cfg.targets.cidrs or [])
    targets.extend(cfg.targets.fqdns or [])
    targets.extend(cfg.targets.include_ips or [])
    return [t for t in targets if t]


def _filter_excludes(targets: List[Tuple[str, int]], exclude_ips: List[str]) -> List[Tuple[str, int]]:
    if not exclude_ips:
        return targets
    is_excluded = build_exclude_matcher(exclude_ips)  # Phase 249 A-03: CIDR + hostname
    return [(h, p) for (h, p) in targets if not is_excluded(h)]


def _get_scan_int(cfg, attr: str, fallback: int) -> int:
    v = getattr(cfg.scan, attr, None)
    if v is None:
        return fallback
    try:
        return int(v)
    except Exception:
        return fallback


# Phase 173 D-02 (SCOPE-02): sentinel identifying a phase that did NOT really run
# (a disabled connector / no-targets guard fired before any scan I/O happened).
# Contract: when a `_run_X_phase()` inner function returns this sentinel, its
# `timings_sec` key is ABSENT, not present-and-zero. Compared by IDENTITY
# (`is _PHASE_SKIPPED`) — never by truthiness — because a phase that legitimately
# ran and found zero results returns `[]` / `([], [], [])`, which is falsy but
# must still keep its timing key. Truthiness cannot distinguish "skipped" from
# "ran, found nothing"; identity can.
_PHASE_SKIPPED = object()


class _PhaseRecorder:
    """Phase 192 OBS-01: in-memory per-scan recorder for `scan_phase_records`.

    `_wrapped_phase()` calls one of this class's three `record_*` methods
    for EVERY phase it wraps (D-10: absence of a row is never a signal). A
    guard clause inside an individual `_run_X_phase()` may additionally call
    `skip(reason, detail)` immediately before `return _PHASE_SKIPPED` to
    classify WHY a phase was skipped; `record_skipped()` consumes and clears
    that pending classification. If no `skip()` call was made, the row is
    still written — honestly unclassified (`reason=None`,
    `detail="Skip reason not classified"`) — rather than fabricating a
    reason (Plan 04/05 classify the remaining guard clauses).
    """

    def __init__(self):
        self._rows: list = []
        self._pending_reason: Optional[str] = None
        self._pending_detail: str = ""

    def skip(self, reason: str, detail: str = ""):
        if reason not in SCAN_PHASE_SKIP_REASONS:
            raise ValueError(
                f"Unknown scan phase skip reason: {reason!r} "
                f"(must be one of {sorted(SCAN_PHASE_SKIP_REASONS)})"
            )
        self._pending_reason = reason
        self._pending_detail = detail
        return _PHASE_SKIPPED

    def record_ran(self, phase_name: str, duration_sec: Optional[float]) -> None:
        # Review WR-04: reset any stale pending classification from a skip()
        # call whose sentinel never reached record_skipped() — otherwise it
        # would mislabel the NEXT unclassified skipped phase (mirrors the
        # defensive reset in record_failed).
        self._pending_reason = None
        self._pending_detail = ""
        self._rows.append({
            "phase_name": phase_name,
            "status": SCAN_PHASE_STATUS_RAN,
            "reason": None,
            "detail": "",
            "duration_sec": duration_sec,
        })

    def record_skipped(self, phase_name: str) -> None:
        reason = self._pending_reason
        detail = self._pending_detail if reason is not None else "Skip reason not classified"
        self._pending_reason = None
        self._pending_detail = ""
        self._rows.append({
            "phase_name": phase_name,
            "status": SCAN_PHASE_STATUS_SKIPPED,
            "reason": reason,
            "detail": detail,
            "duration_sec": None,
        })

    def record_resumed(self, phase_name: str) -> None:
        """Review WR-07: honest row for a phase whose stage was checkpoint-
        completed in a PRIOR run and therefore not re-executed in this resumed
        run. Without it, the resumed run's flush would yield `recorded: true`
        coverage with entire stages absent — exactly the "absence of a row as
        a signal" outcome D-10 forbids. Uses the honest unclassified shape
        (reason=None) with an explicit resume detail. Flush never overwrites
        a real prior-run row with this backfill (see _flush_scan_phase_records).
        """
        self._rows.append({
            "phase_name": phase_name,
            "status": SCAN_PHASE_STATUS_SKIPPED,
            "reason": None,
            "detail": "completed in prior run (resumed)",
            "duration_sec": None,
            "_resume_backfill": True,
        })

    def record_failed(self, phase_name: str, detail: str) -> None:
        # Reset any stale pending classification from a prior skip() call
        # that never reached record_skipped() (defensive; should not happen).
        self._pending_reason = None
        self._pending_detail = ""
        self._rows.append({
            "phase_name": phase_name,
            "status": SCAN_PHASE_STATUS_SKIPPED,
            "reason": "failed",
            "detail": detail,
            "duration_sec": None,
        })

    def rows(self) -> list:
        return list(self._rows)


def _record_resumed_stage_phases(run_stats, phase_names) -> None:
    """Review WR-07: called at each `_stage_completed(...)` resume gate with
    the recorder phase names that live inside that stage's else-branch, so the
    resumed run's coverage table stays complete rather than silently omitting
    every checkpoint-skipped phase."""
    recorder = run_stats.get("phase_records")
    if recorder is None:
        return
    for name in phase_names:
        recorder.record_resumed(name)


def _phase_timer(run_stats: Dict[str, Any], name: str):
    class _T:
        def __enter__(self_t):
            self_t.start = time.perf_counter()
            self_t.skipped = False
            return self_t
        def mark_skipped(self_t):
            # Phase 173 D-02: tell __exit__ not to write a phantom timing key
            # for a phase that never did real work.
            self_t.skipped = True
        def __exit__(self_t, exc_type, exc, tb):
            if self_t.skipped:
                return
            dur = time.perf_counter() - self_t.start
            run_stats["timings_sec"][name] = round(dur, 3)
    return _T()


def _wrapped_phase(run_stats, phase_name, scanner_label, fn, error_endpoints, logger):
    """Phase 41 / D-14: run a scanner phase under BaseException protection.

    Returns the scanner's return value, or [] when a non-fatal exception is
    captured. Re-raises only KeyboardInterrupt and SystemExit so the user can
    abort cleanly. All other exceptions (BaseException subclasses) are turned
    into a CryptoEndpoint row with scan_error_category='exception' so the rest
    of the scan can continue and the failure is visible in the report / DB.

    Phase 173 D-02 (SCOPE-02): if `fn()` returns `_PHASE_SKIPPED` (identity
    check, never truthiness), the phase did no real work — its `timings_sec`
    key is omitted rather than written as a phantom nonzero duration — and the
    sentinel is translated to `[]` before returning to the caller so no
    downstream consumer ever observes it.
    """
    recorder = run_stats.get("phase_records")
    try:
        with _phase_timer(run_stats, phase_name) as _timer:
            result = fn()
            _was_skipped = result is _PHASE_SKIPPED
            if _was_skipped:
                _timer.mark_skipped()
        # Phase 192 OBS-01: record AFTER the timer block exits so
        # run_stats["timings_sec"][phase_name] is already populated for the
        # ran case. Status derives from the SAME identity check above —
        # never re-inferred from timings_sec (Pitfall 3).
        if recorder is not None:
            if _was_skipped:
                recorder.record_skipped(phase_name)
            else:
                recorder.record_ran(
                    phase_name, run_stats["timings_sec"].get(phase_name)
                )
        if _was_skipped:
            return []
        return result
    except (KeyboardInterrupt, SystemExit):
        # D-14: never swallow user-abort or interpreter-exit signals.
        raise
    except BaseException as exc:  # noqa: BLE001 — D-14 wrapper by design
        try:
            logger.error(f"{phase_name}: unhandled exception: {exc!r}")
        except Exception:
            # Logger contract is best-effort; do not let logger failure mask the original error.
            pass
        if recorder is not None:
            # Phase 192 review CR-02 / T-192-03: `detail` is persisted,
            # API-served, and report-rendered — never raw repr(exc), which can
            # embed DSNs / userinfo URLs / auth payloads. safe_str() collapses
            # credential-shaped messages to the exception class name.
            recorder.record_failed(phase_name, safe_str(exc))
        error_endpoints.append(CryptoEndpoint(
            host=scanner_label,
            port=0,
            protocol="ERROR",
            scan_error=safe_str(exc) or exc.__class__.__name__,
            scan_error_category="exception",
        ))
        return []


def _emit_missing_extra_advisory(
    scanner_name: str, extra_group: str, error_endpoints, message: Optional[str] = None,
) -> None:
    """Phase 41 / D-12 — Phase 68 UX-02: emit QRK-INSTALL-001 stderr advisory + record CryptoEndpoint row.

    Invoked when an optional-extra-gated scanner is enabled but its underlying
    package is not installed. Emits format_error("INSTALL-001") to stderr and
    appends a CryptoEndpoint with scan_error_category='missing_extra' so
    trends.py can exclude it from regression counts (D-15). *message*
    replaces the default "optional extra [<group>] not installed" text when
    the missing package is not an optional extra (a broken core install).
    """
    print(format_error("INSTALL-001"), file=sys.stderr)
    error_endpoints.append(CryptoEndpoint(
        host=scanner_name,
        port=0,
        protocol="ADVISORY",
        scan_error=message or f"optional extra [{extra_group}] not installed",
        scan_error_category="missing_extra",
    ))


def _module_available(name: str) -> bool:
    """find_spec without importing; a missing parent package counts as absent."""
    import importlib.util
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _fuzz_extra_missing() -> bool:
    """242-06 / D-17: True when schemathesis (the [api] extra) is not importable."""
    return not _module_available("schemathesis")


def _missing_extra_skip(
    cfg, recorder, scanner_label: str, module: str, extra_group: str,
    detail: str, error_endpoints, message: Optional[str] = None,
):
    """Phase 235.3 review B-CR-01/B-CR-02/A-WR-03: the one missing-extra
    skip shape for connector closures.

    The missing extra is counted exactly once: when probe_missing_extras
    already emitted a row covering *module* (an enabled REGISTRY entry), no
    second row is added; otherwise this emits the single advisory. Returns
    recorder.skip("missing-extra", detail).
    """
    _missing_extra_note(cfg, scanner_label, module, extra_group, error_endpoints, message)
    return recorder.skip("missing-extra", detail)


def _missing_extra_note(
    cfg, scanner_label: str, module: str, extra_group: str, error_endpoints,
    message: Optional[str] = None,
) -> None:
    """Counted-once missing-extra signal for a leg that is skipped while the
    phase itself goes on (see `_missing_extra_skip`)."""
    from quirk.util.optional_extra import probe_reports_module
    if not probe_reports_module(cfg, module):
        _emit_missing_extra_advisory(scanner_label, extra_group, error_endpoints, message)


def _emit_missing_binary_advisory(scanner_name: str, binary: str, error_code: str, error_endpoints) -> None:
    """Phase 235.1 D-06: stderr advisory + ADVISORY CryptoEndpoint for a missing scanner binary.

    Mirrors `_emit_missing_extra_advisory`. The row carries `scan_error`, so
    `evidence.scan_error_count` counts it (D-07). semgrep/syft are system
    binaries, not pip extras, hence the distinct `missing_binary` category.
    """
    print(format_error(error_code), file=sys.stderr)
    error_endpoints.append(CryptoEndpoint(
        host=scanner_name,
        port=0,
        protocol="ADVISORY",
        scan_error=f"{binary} is not installed (QRK-{error_code})",
        scan_error_category="missing_binary",
    ))


def _missing_binary_detail(binary: str, error_endpoints) -> Optional[str]:
    """Phase 235.1 D-05: importable missing-binary gate shared by the source and
    container phase closures (tests exercise this real helper, not a copy).

    Returns None when `binary` is on PATH. Otherwise emits the advisory and
    returns the skip detail "<binary> is not installed (QRK-<code>)".
    """
    spec = SCANNER_BINARIES[binary]
    if shutil.which(binary) is not None:
        return None
    _emit_missing_binary_advisory(
        spec.scanner_label, binary, spec.error_code, error_endpoints
    )
    return f"{binary} is not installed (QRK-{spec.error_code})"


def _emit_coverage_skip_advisory(
    scanner_label: str, reason: str, detail: str, error_endpoints,
    *, counted_by_rows: int = 0,
) -> None:
    """Phase 235.3 D-07: one counted ADVISORY row for a connector phase that saw nothing.

    Mirrors `_emit_missing_binary_advisory`'s row shape. Deliberately prints no
    format_error code: no QRK code applies and a new one would trip the
    docs/error-codes.md generator gate.

    Phase 247 SCORE-13: ``counted_by_rows`` (> 0) persists how many of this
    advisory's failures are already carried by a forwarded counted per-target
    row, so evidence and Trends count each failure once.
    """
    error_endpoints.append(CryptoEndpoint(
        host=scanner_label,
        port=0,
        protocol="ADVISORY",
        scan_error=detail,
        scan_error_category=SKIP_REASON_TO_ADVISORY_CATEGORY[reason],
        service_detail=(
            f"{ADVISORY_COUNTED_BY_TARGET_ROWS}={counted_by_rows}"
            if counted_by_rows > 0 else None
        ),
    ))


def _source_refused_skip(exc, error_endpoints, recorder):
    """Phase 247 D-20 (SCORE-14): every source target was refused as invalid config.

    Forwards the refusal rows, emits one advisory-only ``invalid_input`` row that
    names each refused target, and records a named ``invalid-config`` skip, so a
    URL or bad path in ``source_targets`` is never a counted failure.
    """
    rows = list(getattr(exc, "rows", None) or [])
    error_endpoints.extend(rows)
    n = len(rows)
    shown = ", ".join(str(getattr(r, "host", "")) for r in rows[:5])
    if n > 5:
        shown += f", and {n - 5} more"
    detail = f"{n} of {n} targets {_COVERAGE_PHRASE['invalid-config']}: {shown}"
    _emit_coverage_skip_advisory("source_scanner", "invalid-config", detail, error_endpoints)
    return recorder.skip("invalid-config", detail)


def _per_target_error_row(scanner_label: str, outcome: TargetOutcome) -> CryptoEndpoint:
    """Phase 235.3 D-03/P-14: a real scan-error row for one target that did not answer."""
    # Phase 247 D-14: a config refusal row names the refused entry in its text.
    named = (
        f"{outcome.target} " if outcome.kind == OUTCOME_INVALID_CONFIG else ""
    )
    return CryptoEndpoint(
        host=outcome.target,
        port=0,
        protocol="ERROR",
        scan_error=f"{scanner_label}: {named}{outcome.kind}: {outcome.detail}",
        scan_error_category=(
            "invalid_input"  # Phase 247 D-20: advisory-only, never counted
            if outcome.kind == OUTCOME_INVALID_CONFIG
            else PER_TARGET_ERROR_CATEGORY
        ),
    )


_COVERAGE_PHRASE = {
    "internal-target-refused": "were refused by the internal-target guard",
    "auth-failed": "failed authentication",
    "missing-credentials": "had no usable credentials",
    "failed": "did not answer",
    # Phase 238 D-10: the server answered, but not with the expected document.
    "unexpected-response": "answered with something other than the expected document",
    # Phase 246 code review WR-04: QUIRK's own probe library failed; says
    # nothing about whether the target answered.
    "scanner-error": "could not be assessed (scanner error)",
    # Phase 247 D-11: refused before any probe.
    "invalid-config": "were refused as invalid configuration (never probed)",
}
_COVERAGE_PRIORITY = (
    OUTCOME_MISSING_CREDENTIALS,
    OUTCOME_AUTH_FAILED,
    OUTCOME_REFUSED,
    OUTCOME_UNEXPECTED_RESPONSE,  # Phase 238 D-09: after refused, before unreachable
    OUTCOME_SCANNER_ERROR,  # Phase 246 review WR-04: before unreachable
    OUTCOME_UNREACHABLE,
    # Phase 247 D-20: LAST, unlike _FAILURE_PRIORITY (per target a config fact
    # outranks a network fact, D-11). Across targets a real outage plus one bad
    # entry must still read as the outage, not as a config problem.
    OUTCOME_INVALID_CONFIG,
)


def _broker_evidence_row(broker_eps):
    """Phase 246 code review WR-01: the row that carries broker_scan_json.

    broker_scan_json is the broker family's probe-health evidence field
    (scope_signature._FAMILY_SPEC), so it goes on the first row without a
    scan_error. Returns None when every row is an error row (e.g. all D-20
    sslyze API-error rows), so the family reads unhealthy, not healthy.

    Review iteration 2 WR-03: only rows whose protocol is in the broker
    family's probe-health set (_FAMILY_SPEC["broker"].protocols) qualify.
    Cleartext/credential ADVISORY rows, Azure Service Bus and AWS SQS rows
    carry no scan_error but are never inspected by the health check, so
    evidence placed on one of them made a healthy broker read unhealthy.
    (Phase 277 D-30: AMQPS rows are inspected now, but still come last.)
    """
    from quirk.intelligence.scope_signature import _FAMILY_SPEC

    health_protocols = _FAMILY_SPEC["broker"].protocols
    clean = [
        e for e in broker_eps
        if not getattr(e, "scan_error", None)
        and getattr(e, "protocol", None) in health_protocols
    ]
    # Phase 277 D-30: AMQPS joined the family set so its rows classify (a row
    # whose protocol no family names makes its whole host:port refuse to close).
    # The evidence still goes to any other clean row first, so a scan with an
    # AMQPS row beside a healthy Kafka/Redis row places it exactly as before; an
    # AMQPS row carries it only when no other broker row is clean, so a scan
    # whose only broker is a RabbitMQ TLS port still reads healthy.
    return next(
        (e for e in clean if getattr(e, "protocol", None) != "AMQPS"),
        clean[0] if clean else None,
    )


def _restore_broker_email_rows(resumed):
    """Phase 265 D-11/D-12: split resumed rows into the broker_email stage lists.

    Returns ``(email, kafka, rabbit, redis)``. Each list is filtered on the
    label set its scanner exports (``EMAIL_PROTOCOL_LABELS`` and the three
    broker ``*_PROTOCOL_LABELS``), never on a hand-written copy. Broker ADVISORY
    rows (``service_detail`` starting ``BROKER/``: cleartext management API,
    credential probe, unreached target) go into the rabbit list, which is where
    the live broker stage carries them. The email stage's ADVISORY row of
    category ``email_hosts_not_probed`` (Phase 265 D-09) goes into the email
    list, which is where the live email stage carries it, so a resumed report
    keeps the "Email scanner did not probe some target hosts" notice. The
    broker stage's own notice (Phase 277 D-02, category ``broker_hosts_not_probed``)
    goes into the rabbit list, where the live broker stage carries it.

    Before Phase 265 the resume branch compared against labels the scanners
    never emit ("SMTP", "EMAIL", "KAFKA", "REDIS", bare "AMQP"): it kept 1 of 6
    email labels, no Kafka or Redis row, dropped AMQP-PLAIN, and never restored
    the BROKER/ advisories, so a resumed report silently lost those findings.
    """
    email, kafka, rabbit, redis = [], [], [], []
    for e in resumed or ():
        proto = getattr(e, "protocol", None) or ""
        if proto in EMAIL_PROTOCOL_LABELS:
            email.append(e)
        elif proto in KAFKA_PROTOCOL_LABELS:
            kafka.append(e)
        elif proto in RABBIT_PROTOCOL_LABELS:
            rabbit.append(e)
        elif proto in REDIS_PROTOCOL_LABELS:
            redis.append(e)
        elif proto == "ADVISORY" and (
            getattr(e, "service_detail", None) or ""
        ).startswith("BROKER/"):
            rabbit.append(e)
        elif proto == "ADVISORY" and (
            getattr(e, "scan_error_category", None) == EMAIL_HOSTS_NOT_PROBED_CATEGORY
        ):
            email.append(e)
        elif proto == "ADVISORY" and (
            getattr(e, "scan_error_category", None) == BROKER_HOSTS_NOT_PROBED_CATEGORY
        ):
            # Phase 277 D-02: the broker notice rides in the rabbit list live
            # (see _run_broker_phase), so a resumed report keeps it, once.
            rabbit.append(e)
    return email, kafka, rabbit, redis


# Phase 265 D-09: advisory-only scan_error_category (265-03 added it to
# target_outcome.ADVISORY_ONLY_ERROR_CATEGORIES and builds the INFO notice in
# findings_evaluator.scan_error_findings).
EMAIL_HOSTS_NOT_PROBED_CATEGORY = "email_hosts_not_probed"
_EMAIL_NOT_PROBED_MAX_LISTED = 10


def _confirmed_open_ports_from_resumed(resumed) -> Dict[str, set]:
    """Phase 141 Plan 08 (D-04): rebuild confirmed_open_ports on resume.

    Any resumed endpoint whose protocol is not "CLOSED" was confirmed open by
    the original port/service scan (this captures a resumed-open 502/UNKNOWN
    endpoint as well as SSH/TLS/HTTP ports). Extracted in Phase 265 (D-10) so
    the email-host derivation's resume variant is tested against the same
    logic ``main()`` runs.
    """
    confirmed: Dict[str, set] = {}
    for e in resumed or ():
        if getattr(e, "protocol", "") != "CLOSED":
            _host = getattr(e, "host", "")
            _port = int(getattr(e, "port", 0) or 0)
            confirmed.setdefault(_host, set()).add(_port)
    return confirmed


def _derive_email_hosts(tls_targets, confirmed_open_ports, targets):
    """Phase 265 D-08: the hosts the email scanner probes.

    Returns ``(email_hosts, not_probed_hosts)``. ``email_hosts`` is the
    TLS-candidate hosts in ``tls_targets`` order, then every other host of
    ``targets`` (in target order) that the fingerprint stage found open on any
    port (SSH, HTTP, UNKNOWN, REDIS, ...). A mail server whose SMTP banner
    fingerprints as UNKNOWN is therefore probed. A host with no open scanned
    port is not added: the scan has no evidence it is live.
    ``not_probed_hosts`` is every target host (first-seen order) left out.

    ``targets`` is the post-liveness (host, port) list the fingerprint stage
    consumed, so liveness-skipped hosts keep their own disclosure and are not
    reported twice. No config key (no dashboard Settings parity owed).
    """
    open_ports = confirmed_open_ports or {}
    email_hosts = list(dict.fromkeys(h for h, _ in (tls_targets or ())))
    seen = set(email_hosts)
    target_hosts = list(dict.fromkeys(h for h, _ in (targets or ())))
    for host in target_hosts:
        if host not in seen and open_ports.get(host):
            email_hosts.append(host)
            seen.add(host)
    not_probed = [h for h in target_hosts if h not in seen]
    return email_hosts, not_probed


def _listed_hosts(hosts) -> str:
    """Names for a notice: at most ``_EMAIL_NOT_PROBED_MAX_LISTED``, then "and N more"."""
    hosts = list(hosts)
    shown = ", ".join(hosts[:_EMAIL_NOT_PROBED_MAX_LISTED])
    extra = len(hosts) - _EMAIL_NOT_PROBED_MAX_LISTED
    if extra > 0:
        shown = f"{shown} and {extra} more"
    return shown


def _email_not_probed_text(not_probed_hosts) -> str:
    """Phase 265 D-09 / UI-SPEC: the operator-facing notice sentence."""
    hosts = list(not_probed_hosts)
    shown = _listed_hosts(hosts)
    return (
        f"{len(hosts)} target host(s) were not probed for mail: {shown}. "
        "None of their scanned ports answered, so the email scanner had no "
        "evidence they are live. To probe a mail-only host, add its mail ports "
        "25, 465, 587, 143, 993, 110 and 995 to scan.ports_tls."
    )


def _build_email_not_probed_advisory(not_probed_hosts) -> Optional[CryptoEndpoint]:
    """Phase 265 D-09: one ADVISORY row naming the unprobed target hosts.

    Follows the ``liveness-prepass`` precedent (pseudo-host, port 0). The
    category is advisory-only, so the row adds no probe_error and moves no
    confidence; 265-03 turns it into one INFO coverage_gap finding on the
    report and the dashboard. These hosts are "not probed", never safe or
    clean. Returns None when every target host was probed.
    """
    hosts = list(not_probed_hosts or ())
    if not hosts:
        return None
    return CryptoEndpoint(
        host="email-scanner",
        port=0,
        protocol="ADVISORY",
        scan_error=_email_not_probed_text(hosts),
        scan_error_category=EMAIL_HOSTS_NOT_PROBED_CATEGORY,
    )


# Phase 277 D-02 (DETECT-15): the broker stage's own "not probed" notice. Same
# shape and the same ten-name limit as the email notice; added to
# target_outcome.ADVISORY_ONLY_ERROR_CATEGORIES so it is a notice, not an error.
BROKER_HOSTS_NOT_PROBED_CATEGORY = "broker_hosts_not_probed"


def _derive_broker_hosts(broker_hosts, confirmed_open_ports, targets, responded_no_open=()):
    """Phase 277 D-01 (DETECT-15): the broker host list, plus the hosts it adds.

    ``broker_hosts`` is what ``_build_broker_scan_inputs`` returned: the
    TLS-candidate hosts, the fingerprint-born Redis hosts and every
    ``connectors.broker_targets`` host. It is kept as it is, first and
    unchanged. Every other host of ``targets`` (the post-liveness, post-exclude
    list the fingerprint stage consumed, so the operator's own targets only)
    that the fingerprint stage found open on any port is appended, in target
    order, without duplicates.

    Returns ``(hosts, speculative_hosts, not_probed_hosts)``. ``speculative_hosts``
    is exactly the added hosts: nobody named them as brokers, so the drivers
    send them no credential and keep only a TLS row whose own family answered
    (D-22, D-31). ``not_probed_hosts`` is every other target host (first-seen
    order): no open port was found on it, and a host in ``broker_hosts`` is
    never in it, ``broker_targets`` hosts included. Hosts are compared lower
    case with IPv6 brackets off.

    D-32: ``responded_no_open`` are the hosts the nmap liveness check saw
    answer that have no open port among the scanned ports (they are not in
    ``targets``, which holds open ports only); they join ``not_probed_hosts``
    after the target hosts, unless the broker host list already has them.
    """
    hosts = list(broker_hosts or ())
    known = {_norm_broker_host(h) for h in hosts}
    open_ports = confirmed_open_ports or {}
    speculative: List[str] = []
    not_probed: List[str] = []
    seen = set()
    for host in dict.fromkeys(h for h, _ in (targets or ())):
        key = _norm_broker_host(host)
        if key in known or key in seen:
            continue
        seen.add(key)
        if open_ports.get(host):
            hosts.append(host)
            speculative.append(host)
        else:
            not_probed.append(host)
    for host in responded_no_open or ():
        key = _norm_broker_host(host)
        if key in known or key in seen:
            continue
        seen.add(key)
        not_probed.append(host)
    return hosts, speculative, not_probed


def _broker_not_probed_text(not_probed_hosts, path: str = "ran") -> str:
    """Phase 277 D-02 / review D-40: the operator-facing broker notice text.

    The ONE text behind the printed line, the stored phase detail, the report
    finding and the dashboard finding. It says only what holds on its ``path``:

    * ``"ran"``: the broker phase ran; no open port was found on the hosts among
      the ports this scan checked, so none was contacted. Naming a host in
      ``connectors.broker_targets`` probes it.
    * ``"early"``: the scan ended before the broker phase because no host had an
      open port, so ``connectors.broker_targets`` was not probed either, a named
      host included; naming a host would change nothing.
    * ``"resumed"``: the open-port list of the interrupted run was not kept, so
      the true statement is that none is on record, not that none was found.
    """
    hosts = list(not_probed_hosts)
    head = f"{len(hosts)} target host(s) were not probed for message brokers: {_listed_hosts(hosts)}. "
    if path == "early":
        return (
            head
            + "The scan ended before the broker check because no host had an open "
            "port among the ports it checked, so connectors.broker_targets was not "
            "probed either. Add the broker's port to the scanned ports "
            "(scan.ports_tls), then re-scan."
        )
    if path == "resumed":
        return (
            head
            + "No open port is on record for them in this resumed scan, so the "
            "broker scanner did not contact them. To probe a broker-only host, name "
            "it in connectors.broker_targets (host, or host:port for a non-default "
            "port), or re-run the scan from the start."
        )
    return (
        head
        + "No open port was found on them among the ports this scan checked, so "
        "the broker scanner did not contact them. "
        "To probe a broker-only host, name it in connectors.broker_targets "
        "(host, or host:port for a non-default port)."
    )


def _build_broker_not_probed_advisory(not_probed_hosts, path: str = "ran") -> Optional[CryptoEndpoint]:
    """Phase 277 D-02: one ADVISORY row naming the target hosts the broker stage left out.

    Pseudo-host ``broker-scanner``, port 0, like the email notice. Advisory-only
    category: no probe_error, no confidence, no score. Returns None when
    nothing was left out. These hosts are "not probed", never safe or clean.
    ``path`` selects the wording (see ``_broker_not_probed_text``).
    """
    hosts = list(not_probed_hosts or ())
    if not hosts:
        return None
    return CryptoEndpoint(
        host="broker-scanner",
        port=0,
        protocol="ADVISORY",
        scan_error=_broker_not_probed_text(hosts, path),
        scan_error_category=BROKER_HOSTS_NOT_PROBED_CATEGORY,
    )


def _redis_plain_pairs(rows):
    """Phase 265 D-15a: the (host, port) set of REDIS-PLAIN rows.

    Built from the fingerprint stage's rows (live or restored on resume) and
    passed to ``scan_redis_targets(skip_pairs=...)`` so the broker stage never
    writes a second row for a Redis listener the fingerprint stage recorded.
    """
    pairs = set()
    for e in rows or ():
        if getattr(e, "protocol", None) == "REDIS-PLAIN":
            pairs.add((getattr(e, "host", None), int(getattr(e, "port", 0) or 0)))
    return pairs


def _broker_seed_targets(tls_targets, rows):
    """Phase 265 review WR-02: the (host, port) seed for the broker host union.

    Before D-15a a plaintext Redis port fingerprinted TLS/TIMEOUT and put its
    host into ``tls_targets``, so the broker stage probed that host's default
    ports (REDIS-TLS 6380, Kafka, AMQP). D-15a rightly stops treating the
    Redis port as a TLS candidate; this keeps the pre-phase host set by
    appending the fingerprint-born REDIS-PLAIN pairs after ``tls_targets``.
    ``skip_pairs`` still stops a second row for the Redis port itself.
    """
    seed = list(tls_targets)
    for e in rows or ():
        if getattr(e, "protocol", None) == "REDIS-PLAIN":
            seed.append((getattr(e, "host", None), int(getattr(e, "port", 0) or 0)))
    return seed


def _dedupe_redis_plain_rows(rows):
    """Phase 265 D-15a: keep exactly one REDIS-PLAIN row per (host, port).

    Modelled on ``_dedupe_broker_api_error_rows``. A resumed scan whose
    inventory and broker_email stages are both complete restores a
    fingerprint-born REDIS-PLAIN row through both filters (it is the same DB
    row). The kept row is the one carrying ``broker_scan_json`` (the broker
    family's probe-health evidence), else the first; it stays at its own
    position. Every other row, and the order, is untouched. Idempotent.
    """
    rows = list(rows or ())
    winners = {}
    for ep in rows:
        if getattr(ep, "protocol", None) != "REDIS-PLAIN":
            continue
        key = (getattr(ep, "host", None), int(getattr(ep, "port", 0) or 0))
        cur = winners.get(key)
        if cur is None or (
            not getattr(cur, "broker_scan_json", None)
            and getattr(ep, "broker_scan_json", None)
        ):
            winners[key] = ep
    out = []
    emitted = set()
    for ep in rows:
        if getattr(ep, "protocol", None) == "REDIS-PLAIN":
            key = (getattr(ep, "host", None), int(getattr(ep, "port", 0) or 0))
            if winners[key] is not ep or key in emitted:
                continue
            emitted.add(key)
        out.append(ep)
    return out


def _attach_broker_scan_json(
    kafka_endpoints, rabbit_endpoints, redis_endpoints, session_start,
    fingerprint_redis=(), redis_probe_pairs=frozenset(),
):
    """broker_scan_json aggregation (Phase 33 / D-12, D-14). Returns the row
    that now carries it, or None.

    Phase 246 code review WR-01: broker_scan_json is the broker family's
    probe-health evidence field, so it goes on the first row without a
    scan_error (``_broker_evidence_row``). When every row is an error row
    (e.g. a broken sslyze), nothing carries it and the family reads
    unhealthy instead of healthy.

    Phase 265 D-15a (RESEARCH Pitfall 8): ``fingerprint_redis`` are the
    fingerprint-born REDIS-PLAIN rows. The broker stage skips their pairs, so
    without them as candidates a Redis that exists only on a non-default port
    is "seen" by the broker family but carries no evidence and reads
    unhealthy. They are listed in the payload's "redis" list.

    Which fingerprint rows may carry the evidence (review WR-01, iterations 1
    to 3): ``redis_probe_pairs`` is the broker stage's pre-skip plaintext-mode
    Redis task set (``broker_scanner.redis_probe_pairs``). A fingerprint row
    on one of those pairs (e.g. 6379 on a broker host) is a plaintext probe
    the broker stage delegated through ``skip_pairs``, so it counts exactly
    like the clean broker-born row it replaces. Any other fingerprint row
    (e.g. 16379 with no override, or 6380, which the broker stage TLS-probes
    and which never yielded a clean row for a plaintext Redis) is a fallback
    only when the broker stage produced no health-family row at all, so an
    all-error broker stage stays unhealthy.
    """
    broker_ids = {id(e) for e in redis_endpoints}
    fp_rows = [e for e in (fingerprint_redis or ()) if id(e) not in broker_ids]
    all_broker_eps = kafka_endpoints + rabbit_endpoints + redis_endpoints
    if not (all_broker_eps or fp_rows):
        return None

    def _ep_dict(ep):
        return {
            "host": getattr(ep, "host", None),
            "port": getattr(ep, "port", None),
            "protocol": getattr(ep, "protocol", None),
            "tls_version": getattr(ep, "tls_version", None),
            "cipher_suite": getattr(ep, "cipher_suite", None),
            "cert_pubkey_alg": getattr(ep, "cert_pubkey_alg", None),
            "cert_subject": getattr(ep, "cert_subject", None),
            "scan_error": getattr(ep, "scan_error", None),
            "sslyze_fallback": getattr(ep, "sslyze_fallback", None),
        }
    azure_eps = [e for e in rabbit_endpoints if getattr(e, "protocol", "") == "AMQPS/Azure-ServiceBus"]
    sqs_eps   = [e for e in rabbit_endpoints if getattr(e, "protocol", "") == "HTTPS/AWS-SQS"]
    rabbit_self = [e for e in rabbit_endpoints if e not in azure_eps and e not in sqs_eps]
    payload = {
        "kafka":            [_ep_dict(e) for e in kafka_endpoints],
        "rabbitmq":         [_ep_dict(e) for e in rabbit_self],
        "redis":            [_ep_dict(e) for e in list(redis_endpoints) + fp_rows],
        "azure_servicebus": [_ep_dict(e) for e in azure_eps],
        "aws_sqs":          [_ep_dict(e) for e in sqs_eps],
        "session_start":    session_start.isoformat() if session_start else None,
    }
    # Phase 265 review WR-01 (iterations 1 and 2): a fingerprint row on a pair
    # the broker stage delegated through skip_pairs counts like a broker-born
    # row. Any other fingerprint row is a fallback only when the broker stage
    # produced no health-family rows of its own, so it never overrides an
    # all-error broker result (e.g. a broken sslyze), which has to leave the
    # family unhealthy (Phase 246 WR-01).
    from quirk.intelligence.scope_signature import family_for_protocol

    probe_pairs = redis_probe_pairs or frozenset()
    delegated = [
        e for e in fp_rows
        if (getattr(e, "host", None), int(getattr(e, "port", 0) or 0)) in probe_pairs
    ]
    delegated_ids = {id(e) for e in delegated}
    extra = [e for e in fp_rows if id(e) not in delegated_ids]
    evidence_ep = _broker_evidence_row(all_broker_eps + delegated)
    if evidence_ep is None and not any(
        family_for_protocol(getattr(e, "protocol", None)) == "broker"
        for e in all_broker_eps
    ):
        evidence_ep = _broker_evidence_row(extra)
    if evidence_ep is not None:
        setattr(evidence_ep, "broker_scan_json", json.dumps(payload, default=str))
    return evidence_ep


def _classify_connector_outcomes(scanner_label, outcomes, rows, error_endpoints, recorder):
    """Phase 235.3 D-03/D-05/D-07: turn per-target outcomes into `ran` or a named `skipped`.

    At least one target answered -> the phase ran: return *rows* unchanged
    (zero rows is fine, answered-with-nothing stays ran) after appending one
    target_unanswered ERROR row per non-answering target without an in-band row.
    No target answered -> append one ADVISORY row and return
    recorder.skip(reason, detail). Fail-closed: an expected target with no
    recorded outcome counts as not answered. In-band rows are never deleted
    (P-08); reason priority is P-06.
    """
    resolved = outcomes.resolved()
    if not resolved:
        # Review B-CR-02: nothing was eligible to answer, which is not a
        # network failure. Closures pre-gate this; never invent "failed".
        error_endpoints.extend(
            r for r in (rows or []) if getattr(r, "scan_error", None)
        )
        return recorder.skip("no-eligible-targets", "no targets were eligible to scan")
    failures = [o for o in resolved if o.kind != OUTCOME_ANSWERED]
    if any(o.kind == OUTCOME_ANSWERED for o in resolved):
        for o in failures:
            if not o.row_emitted:
                error_endpoints.append(_per_target_error_row(scanner_label, o))
        return rows
    kinds = {o.kind for o in failures}
    kind = next((k for k in _COVERAGE_PRIORITY if k in kinds), OUTCOME_UNREACHABLE)
    reason = OUTCOME_TO_SKIP_REASON[kind]
    names = ", ".join(
        f"{o.target} ({o.kind}: {o.detail})" if o.detail else f"{o.target} ({o.kind})"
        for o in failures[:5]
    )
    if len(failures) > 5:
        names += f", and {len(failures) - 5} more"
    # Review B-WR-02: count only the targets with the chosen kind; the rest
    # are named separately so the phrase never overstates its count.
    n_kind = sum(1 for o in failures if o.kind == kind)
    # Phase 247 D-14/D-20: config refusals were never probed, so when the chosen
    # kind is a real failure they leave the "of N" denominator (trends reads N
    # via failed_target_count) and are named by their own advisory-only row.
    n_config = sum(1 for o in failures if o.kind == OUTCOME_INVALID_CONFIG)
    if kind == OUTCOME_INVALID_CONFIG:
        n_total, n_other = len(resolved), len(failures) - n_kind
    else:
        n_total = sum(1 for o in resolved if o.kind != OUTCOME_INVALID_CONFIG)
        n_other = len(failures) - n_config - n_kind
    detail = f"{n_kind} of {n_total} targets {_COVERAGE_PHRASE[reason]}"
    if n_other > 0:
        detail += f" ({n_other} more did not answer for other reasons)"
    if n_config and kind != OUTCOME_INVALID_CONFIG:
        detail += (
            f" (plus {n_config} "
            f"{'entry' if n_config == 1 else 'entries'} "
            "refused as invalid configuration)"
        )
    detail += f": {names}"
    if kind != OUTCOME_INVALID_CONFIG:
        for o in failures:
            if o.kind == OUTCOME_INVALID_CONFIG and not o.row_emitted:
                error_endpoints.append(_per_target_error_row(scanner_label, o))
    if reason == "internal-target-refused":
        detail += (
            "; security.allow_internal_targets is false - it is server policy, "
            "set it in the server's config.yaml"
        )
    # P-08: a skipped phase's return value is discarded by _wrapped_phase, so
    # its in-band error rows (connection-error, no-ADC, inaccessible, ...) must
    # be forwarded or the skip would delete evidence the scanner emitted.
    forwarded = [r for r in (rows or []) if getattr(r, "scan_error", None)]
    # Phase 247 SCORE-13 (D-17/D-23): k = failures matched one-to-one (by
    # host:port label) by a forwarded counted row. Config refusals were never
    # probed and are excluded. Labels that cannot be matched (db, k8s, cloud,
    # vault) leave k at 0: fail toward counting, the documented "up to 2N".
    available = [r for r in forwarded if not is_advisory_only_error_row(r)]
    k = 0
    for o in failures:
        if o.kind == OUTCOME_INVALID_CONFIG or not o.row_emitted:
            continue
        for i, r in enumerate(available):
            if redact_target(f"{r.host}:{r.port}") == o.target:
                del available[i]
                k += 1
                break
    _emit_coverage_skip_advisory(
        scanner_label, reason, detail, error_endpoints, counted_by_rows=k,
    )
    error_endpoints.extend(forwarded)
    return recorder.skip(reason, detail)


# 256 review iteration 2 CR-01: ordering used to keep the WEAKEST observation
# when D-20 layer 2 collapses one endpoint's broker TLS rows. Lower is weaker;
# an unrecognised label sorts after every known one (it never hides a legacy
# version seen by another driver).
_BROKER_TLS_VERSION_RANK = {
    "SSLV2": 0, "SSLV3": 1, "TLSV1": 2, "TLSV1.0": 2, "TLSV1.1": 3,
    "TLSV1.2": 4, "TLSV1.3": 5,
}
_BROKER_CERT_FIELDS = (
    "cert_pubkey_alg", "cert_pubkey_size", "cert_sig_alg", "cert_subject",
    "cert_issuer", "cert_sans", "cert_not_after",
)


def _merge_broker_tls_rows(rows):
    """Write the weakest evidence among ``rows`` onto ``rows[0]`` (in place).

    The fields are every one the broker evaluator, the Data-in-Motion page and
    the evidence counters read from a successful broker TLS row:
    ``tls_version`` (lowest), ``cipher_suite`` (a suite the shared weak-suite
    predicate flags, else any; Phase 278 D-35), the weak ``tls_suite_check``
    verdict with the union of the weak suite names (D-38), the
    derived ``tls_weak_ciphers_present`` (any) / ``tls_pfs_supported`` (all),
    and the certificate fields (one whole certificate, the weakest observed:
    an undersized key, then self-signed, then weak signature hash; an empty
    field is filled only from a row with the same SPKI fingerprint). Every
    choice is a function of the set of rows, never of which driver came first,
    so the kept row is the same whatever the driver order.
    """
    kept = rows[0]

    def _s(v):
        return str(v or "")

    versions = [_s(getattr(e, "tls_version", None)) for e in rows]
    kept.tls_version = min(
        (v for v in versions if v),
        key=lambda v: (_BROKER_TLS_VERSION_RANK.get(v.upper(), 9), v),
    )

    ciphers = [_s(getattr(e, "cipher_suite", None)) for e in rows]
    # Phase 278 D-35: one predicate (it used to be two: the narrower finding rule,
    # then the counter rule). The choice changes only for two different weak suites
    # the narrow rule ranked apart; a flagged suite still beats an unflagged one.
    best = min(ciphers, key=lambda c: (not is_weak_tls_suite(c), not c, c))
    kept.cipher_suite = best or None

    weak = [getattr(e, "tls_weak_ciphers_present", None) for e in rows]
    if any(w is True for w in weak):
        kept.tls_weak_ciphers_present = True
    elif any(w is False for w in weak):
        kept.tls_weak_ciphers_present = False
    pfs = [getattr(e, "tls_pfs_supported", None) for e in rows]
    if any(v is False for v in pfs):
        kept.tls_pfs_supported = False
    elif any(v is True for v in pfs):
        kept.tls_pfs_supported = True

    # Phase 277 review D-36: the suite verdict is a function of the set too. Any
    # flagged suite wins (an enumerated one, or the one a row stored), else "clean"
    # when any row of the group was completely enumerated, else unknown.
    # Phase 278 D-38: a weak verdict travels with its names: the union of every row's
    # names plus each stored suite the predicate flags (never an unflagged one).
    checks = [getattr(e, "tls_suite_check", None) for e in rows]
    if "weak" in checks or any(is_weak_tls_suite(c) for c in ciphers):
        kept.tls_suite_check = "weak"
        kept.tls_weak_suites = union_weak_names(
            [getattr(e, "tls_weak_suites", None) for e in rows], ciphers,
        )
    else:
        kept.tls_suite_check = "clean" if "clean" in checks else None
        kept.tls_weak_suites = None

    # 256 review iteration 3 WR-01: keep ONE whole certificate, the weakest
    # by a per-algorithm rule (an undersized key per the shared predicates,
    # then self-signed, then a weak signature hash), never raw bits across
    # algorithms. Ties: algorithm, then the smaller key, then fewest empty
    # fields, then every field as text (so the earlier expiry wins), so the
    # pick is independent of driver order. A missing field is filled only
    # from a row that recorded the same SPKI fingerprint (the same
    # certificate); without one nothing is borrowed across rows.
    def _cert_key(e):
        alg = getattr(e, "cert_pubkey_alg", None)
        size = getattr(e, "cert_pubkey_size", None)
        subj = _s(getattr(e, "cert_subject", None)).strip()
        iss = _s(getattr(e, "cert_issuer", None)).strip()
        sig = _s(getattr(e, "cert_sig_alg", None))
        undersized = is_undersized_rsa(alg, size) or is_undersized_ecdsa(alg, size)
        empty = sum(1 for f in _BROKER_CERT_FIELDS if not getattr(e, f, None))
        bits = (size if isinstance(size, int) and not isinstance(size, bool)
                and size > 0 else 1 << 30)
        return (not undersized, not (subj and subj == iss),
                not is_weak_signature_hash(sig), _s(alg).upper(), bits, empty,
                tuple(_s(getattr(e, f, None)) for f in _BROKER_CERT_FIELDS))

    with_cert = [e for e in rows if any(getattr(e, f, None) for f in _BROKER_CERT_FIELDS)]
    if with_cert:
        chosen = min(with_cert, key=_cert_key)
        fp = getattr(chosen, "cert_spki_fingerprint", None)
        same = sorted((e for e in with_cert if e is not chosen and fp
                       and getattr(e, "cert_spki_fingerprint", None) == fp),
                      key=_cert_key)
        for field in _BROKER_CERT_FIELDS + ("cert_spki_fingerprint",):
            value = next((getattr(e, field, None) for e in [chosen] + same
                          if getattr(e, field, None)), None)
            if value is not None or hasattr(kept, field):
                setattr(kept, field, value)


_BROKER_LABEL_FAMILY = {v: f for f, v in BROKER_TLS_LABEL_BY_FAMILY.items()}
# The TLS labels the three drivers write for a port they probed (cloud labels excluded).
_BROKER_DRIVER_TLS_LABELS = frozenset(BROKER_TLS_LABEL_BY_FAMILY.values())


def _decide_broker_label(rows):
    """Phase 277 DETECT-17 (D-09, D-10, D-23): name one (host, port) after its own greeting.

    ``rows`` are the successful broker TLS rows of one endpoint in driver order
    (Kafka, RabbitMQ, Redis). Returns them with the row that carries the label
    first; that row may be relabelled or marked in place. In this order:

    1. a row whose own family answered its greeting (``_family_confirmed`` True)
       names the endpoint; when two answer, the one owning the port by default,
       else the first in driver order;
    2. else the family that owns the port by default, when its row is there;
    3. else, when the port has a default owner whose row is missing, a row is
       relabelled with the owner's label;
    4. else (an unlisted-default port nobody answered) today's first row stays
       and its ``service_detail`` gets the ``:UNCONFIRMED`` marker.

    A group with no row that was asked (``_family_confirmed`` None everywhere:
    cloud labels, stubbed rows, rows from before this change) is returned as it
    came, so those rows read exactly as they did.
    """
    if not any(getattr(e, "_family_confirmed", None) is not None for e in rows):
        return rows
    port = int(getattr(rows[0], "port", 0) or 0)
    owner = DEFAULT_PORT_FAMILY.get(port)

    def _fam(e):
        return _BROKER_LABEL_FAMILY.get(getattr(e, "protocol", None))

    def _first(group):
        return [group[0]] + [e for e in rows if e is not group[0]]

    answered = [e for e in rows if getattr(e, "_family_confirmed", None) is True and _fam(e)]
    if answered:
        win = next((e for e in answered if _fam(e) == owner), answered[0])
        return [win] + [e for e in rows if e is not win]
    owned = [e for e in rows if owner and _fam(e) == owner]
    if owned:
        return _first(owned)
    win = rows[0]
    if owner:
        label = BROKER_TLS_LABEL_BY_FAMILY[owner]
        win.protocol = label
        win.service_detail = broker_tls_detail(label, port)
    elif _fam(win):
        win.service_detail = broker_tls_detail(win.protocol, port, unconfirmed=True)
    return [win] + [e for e in rows if e is not win]


def _mark_partial_broker_measurement(rows, sslyze_ids, listed):
    """Phase 277: mark a broker TLS endpoint whose cipher suites were not enumerated.

    sslyze (the Kafka and RabbitMQ drivers) lists every suite a port accepts; the
    Redis driver sees the one it negotiated. All three ask a ``listed`` port, so a
    listed port with only a Redis row had its enumeration fail without a row, and a
    row whose cipher commands did not all finish is no better. ``sslyze_fallback``
    on the kept row says so, as on TLS and email rows: closure does not accept it as
    a re-check (a strong suite here says nothing about the weak one enumerated
    before) and Compare does not compare its suite with an enumerated one. A port
    only the Redis driver asks (6379, 6380 by default) is measured the same way in
    every scan and is not marked.
    """
    flags = [getattr(e, "_enumerated", None) for e in rows]
    handshake_only = listed and not any(id(e) in sslyze_ids for e in rows)
    if True not in flags and (False in flags or handshake_only):
        rows[0].sslyze_fallback = FALLBACK_ERROR


def _carry_weak_verdict(kept, dropped_rows):
    """Phase 278 D-47: hand a ``weak`` verdict and its names from rows about to be dropped onto ``kept``.

    A server that speaks only TLS 1.0 or 1.1 has verdict ``weak`` and names but no
    ``tls_version``, so the version-less rows are dropped beside (or in favour of) another row of
    the same host:port. Only ``weak`` is carried, never ``clean`` (a version-less row says
    nothing about the suites the kept row's handshake negotiated); the stored version, suite and
    certificate of ``kept`` do not change. Deliberately NOT ``_merge_broker_tls_rows``, which
    reads the version of every row.
    """
    weak_rows = [e for e in dropped_rows if getattr(e, "tls_suite_check", None) == "weak"]
    if not weak_rows:
        return
    kept.tls_suite_check = "weak"
    kept.tls_weak_suites = union_weak_names(
        [getattr(kept, "tls_weak_suites", None)] + [getattr(e, "tls_weak_suites", None) for e in weak_rows]
    )


def _dedupe_broker_api_error_rows(k, r, rd, port_overrides=None):
    """Phase 247 review CR-01: one sslyze api-error row per (host, port).

    The three broker drivers share one ``port_overrides`` map, so an explicit
    ``host:9093`` is probed by Kafka (TLS default) AND by RabbitMQ (AMQPS
    override). With sslyze broken both emit an api-error row for the same
    target, which would count one failure twice in probe_error and Trends.
    Keeps the first such row (Kafka, then RabbitMQ, then Redis order) and every
    other row untouched. Idempotent.

    Phase 256 D-20 layer 2: the same shared-override overlap also yields one
    SUCCESSFUL broker TLS row per driver for one (host, port). Keep the first
    such row (Kafka, then RabbitMQ, then Redis order) and drop later ones, so
    the endpoint is one row in the CBOM, inventory, evidence counters and the
    Data-in-Motion page. The rows are not always identical (the Kafka/RabbitMQ
    rows store sslyze's first accepted suite at the highest version, the Redis
    row the negotiated one), so the kept row takes the weakest evidence of the
    set (``_merge_broker_tls_rows``, 256 review iteration 2 CR-01; the
    certificate is one whole observed certificate). Plaintext rows and
    distinct ports are untouched. An api-error row and a successful row at
    one (host, port) are NOT collapsed: both are kept, as before this change
    (256 review iteration 3 IN-03).

    ``port_overrides`` is the drivers' shared ``host -> [ports]`` map; pass it on
    the first call, while every driver's rows are still there
    (``_mark_partial_broker_measurement``).
    """
    seen = set()
    groups = {}
    sslyze_ids = {id(e) for e in list(k) + list(r)}

    def _is_ok_tls(ep):
        return (
            getattr(ep, "protocol", None) in BROKER_TLS_PROTOCOLS
            and getattr(ep, "tls_version", None)
            and not getattr(ep, "scan_error", None)
        )

    for ep in list(k) + list(r) + list(rd):
        if _is_ok_tls(ep):
            groups.setdefault((ep.host, ep.port), []).append(ep)
    dropped = set()
    kept_by_key = {}
    for key, rows in groups.items():
        # Phase 277 D-09/D-23: the label is decided per (host, port), also for
        # a group of one, and the row that carries it goes first.
        rows = _decide_broker_label(rows)
        kept_by_key[key] = rows[0]
        _mark_partial_broker_measurement(
            rows, sslyze_ids,
            rows[0].port in (port_overrides or {}).get(rows[0].host, ()),
        )
        if len(rows) > 1:
            _merge_broker_tls_rows(rows)
            dropped.update(id(e) for e in rows[1:])

    # Phase 277 review WR-01 / D-39: a row that completed with neither a version nor
    # an error (sslyze finished, but the stored row judges only TLS 1.2 and 1.3, so a
    # TLS 1.0/1.1-only server leaves it empty) never stands beside a successful TLS
    # row of the same host:port. When no driver got a version, the one row that
    # names the endpoint stays (the same choice as for successful rows).
    bare: dict = {}
    for ep in list(k) + list(r) + list(rd):
        if (
            getattr(ep, "protocol", None) in _BROKER_DRIVER_TLS_LABELS
            and not getattr(ep, "tls_version", None)
            and not getattr(ep, "scan_error", None)
        ):
            bare.setdefault((ep.host, ep.port), []).append(ep)
    for key, rows in bare.items():
        # Phase 278 D-47: a dropped version-less row hands its weak verdict and
        # names to the row that stays.
        if key in groups:
            dropped.update(id(e) for e in rows)
            _carry_weak_verdict(kept_by_key[key], rows)
            continue
        ordered = _decide_broker_label(rows)
        dropped.update(id(e) for e in ordered[1:])
        _carry_weak_verdict(ordered[0], ordered[1:])

    def _keep(eps):
        out = []
        for ep in eps:
            if (
                getattr(ep, "sslyze_fallback", None) == FALLBACK_API_ERROR
                and not getattr(ep, "tls_version", None)
            ):
                key = (ep.host, ep.port)
                if key in seen:
                    continue
                seen.add(key)
            elif id(ep) in dropped:
                continue
            out.append(ep)
        return out

    return _keep(k), _keep(r), _keep(rd)


def _classify_broker_outcomes(
    explicit_reachable_pairs, k, r, rd, unreached, error_endpoints, recorder,
):
    """Phase 247 D-23: classify the broker's explicit (host, port) targets.

    Silent explicit pairs keep row_emitted=True: their
    build_unreached_target_advisories row is passed in ``unreached`` and handed
    to the classifier with the driver rows, so it is forwarded exactly once on
    a skip and matched by host:port for the count-once marker (SCORE-13).
    Returns the classifier's result (``_PHASE_SKIPPED`` or the rows).
    """
    # Review CR-01: collapse duplicate api-error rows (Kafka + AMQPS on one
    # port) so the forwarded rows carry one counted row per target.
    k, r, rd = _dedupe_broker_api_error_rows(k, r, rd)
    # Review B-WR-01: config-only ADVISORY rows (cleartext /
    # credential-probe) are emitted whether or not the broker
    # responded, so they are not evidence that it answered.
    _reached = {
        (ep.host, ep.port)
        for ep in (k + r + rd)
        if ep.protocol != "ADVISORY"
        and (not ep.scan_error or ep.tls_version or ep.cipher_suite)
    }
    # Phase 246 code review WR-01: a D-20 sslyze API-error row
    # means sslyze broke, not that the broker was silent, so it is
    # not "did not respond to any probe".
    _api_error = {
        (ep.host, ep.port)
        for ep in (k + r + rd)
        if getattr(ep, "sslyze_fallback", None) == FALLBACK_API_ERROR
    }
    _outcomes = TargetOutcomes(
        [f"{h}:{p}" for h, p in explicit_reachable_pairs]
    )
    for _h, _p in explicit_reachable_pairs:
        if (_h, _p) in _reached:
            _outcomes.answered(f"{_h}:{_p}")
        elif (_h, _p) in _api_error:
            # Review iteration 2 WR-04: scanner_error, not
            # unexpected_response; nothing shows the broker
            # answered (sslyze can raise before connecting).
            _outcomes.record(
                f"{_h}:{_p}", OUTCOME_SCANNER_ERROR,
                "TLS not assessed: sslyze API error "
                "(reinstall quirk-scanner)", row_emitted=True,
            )
        else:
            _outcomes.record(
                f"{_h}:{_p}", OUTCOME_UNREACHABLE,
                "did not respond to any probe", row_emitted=True,
            )
    _explicit = {(h, p) for h, p in explicit_reachable_pairs}
    if any(key not in _explicit for key in _reached):
        _outcomes.record("derived-hosts", OUTCOME_ANSWERED, extra=True)
    # Review B-CR-03: pass the drivers' rows so the classifier's
    # P-08 forwarding keeps their in-band error rows on skip; a
    # full failure must never score fewer errors than a partial.
    _classified = _classify_connector_outcomes(
        "broker_scanner", _outcomes, k + r + rd + unreached,
        error_endpoints, recorder,
    )
    if _classified is _PHASE_SKIPPED:
        # Phase 247 D-23: the unreached-target advisories were
        # passed to the classifier, which forwards them (they carry
        # a scan_error) exactly once and matches them by host:port.
        # The config advisories carry no scan_error, so the
        # classifier does not forward them; keep the findings.
        error_endpoints.extend(
            ep for ep in (k + r + rd)
            if ep.protocol == "ADVISORY" and not ep.scan_error
        )
    return _classified


def _sslyze_absent(mod) -> bool:
    """Phase 247 D-06/D-19: True only when sslyze is genuinely absent.

    sslyze is a core dependency. Installed-but-broken (import reason
    api_error) runs the phase and the scanner records the failure per target
    (TLS/email: fallback marker with no probe error, D-07; broker:
    scanner_error row, D-06), never missing_extra (the silent 5.29.x class).
    A renamed flag fails toward today's behaviour (available / not absent).
    """
    return (not getattr(mod, "SSLYZE_AVAILABLE", True)) and (
        getattr(mod, "_SSLYZE_IMPORT_REASON", FALLBACK_UNAVAILABLE)
        == FALLBACK_UNAVAILABLE
    )


def _broker_missing_detail() -> str:
    """Name only the broker dependencies that are actually missing.

    sslyze is a core dependency (broken install -> reinstall quirk-scanner);
    kafka-python and redis are real optional extras (INSTALL-08, D-13).
    """
    from quirk.scanner import broker_scanner as _broker_mod
    parts = []
    if _sslyze_absent(_broker_mod):
        parts.append("sslyze failed to import (a core dependency; reinstall quirk-scanner)")
    if not getattr(_broker_mod, "KAFKA_AVAILABLE", True):
        parts.append("kafka-python not installed (extras: kafka)")
    if not getattr(_broker_mod, "REDIS_AVAILABLE", True):
        parts.append("redis not installed (extras: broker)")
    return "; ".join(parts)


def _broker_missing_extra(enable_broker: bool, error_endpoints) -> bool:
    """Phase 173 D-03 / WR-02: broker's missing-extra gate, extracted to a
    standalone importable predicate so tests can exercise the real gate
    instead of a hand-mirrored copy of it.

    Consults all three of broker's optional-extra availability flags
    (SSLYZE_AVAILABLE / KAFKA_AVAILABLE / REDIS_AVAILABLE) — any one being
    False means broker cannot do its full job (Phase 247 D-19: the sslyze leg
    fires only for a genuinely absent sslyze, not an installed-but-broken one). getattr(..., True) degrades to
    "available" if a flag is ever renamed, so a rename fails open (no false
    advisory) rather than crashing. Emits exactly one advisory row per call
    even when multiple flags are missing simultaneously (Phase 173 D-03
    decision record). Returns True (skip the phase) when disabled or when any
    dependency is missing; False when the phase should run.
    """
    if not enable_broker:
        return True
    from quirk.scanner import broker_scanner as _broker_mod
    if not (not _sslyze_absent(_broker_mod)
            and getattr(_broker_mod, "KAFKA_AVAILABLE", True)
            and getattr(_broker_mod, "REDIS_AVAILABLE", True)):
        _emit_missing_extra_advisory(
            "broker_scanner", "motion", error_endpoints,
            message=_broker_missing_detail(),
        )
        return True
    return False


def _build_broker_scan_inputs(
    tls_targets, broker_targets_raw: "List[str]",
) -> "Tuple[List[str], Dict[str, List[int]], List[Tuple[str, int]]]":
    """Phase 190 / TRIAGE-06 / RQ-1: standalone importable helper, extracted from
    `_run_broker_phase` so tests can exercise the real host-union / port-override
    construction instead of a hand-mirrored copy of it (same pattern as
    `_broker_missing_extra`).

    Unions `tls_targets`-derived hosts with `connectors.broker_targets` hosts
    (order-stable, deduped via `dict.fromkeys`) so a host declared ONLY in
    `broker_targets` (contributing no `tls_targets` entry) still reaches the
    drivers — additive, not exclusive (RQ-1, locked). Builds the shared flat
    `host -> [ports]` override map from the parsed pairs that carry a port —
    the SAME map is handed to all three drivers (RESEARCH Pitfall 1).

    Re-parses each `broker_targets` entry via `_parse_host_port`. The field was
    already validated fail-fast at config load time (190-01), so this re-parse
    cannot raise here — it exists to convert strings back into (host, port)
    pairs at scan-consumption time. Parsed pairs are deduplicated (order-stable,
    Phase 190 WR-01) so a copy-pasted duplicate config entry cannot produce
    duplicate probes or duplicate `BROKER/target-unreached` advisory rows.

    Returns `(broker_hosts, port_overrides, explicit_reachable_pairs)` where
    `explicit_reachable_pairs` is the subset of parsed pairs that carried an
    explicit port (bare-host entries have no specific port to confirm
    reachable, so they are excluded — feeds `build_unreached_target_advisories`).
    `broker_targets_raw=[]` reproduces today's exact `broker_hosts` list and an
    empty override map / empty explicit-pairs list.
    """
    explicit_pairs = list(dict.fromkeys(
        _parse_host_port(entry, field_name="connectors.broker_targets")
        for entry in broker_targets_raw
    ))
    broker_hosts = list(dict.fromkeys(
        [h for h, _ in tls_targets] + [h for h, _ in explicit_pairs]
    ))
    port_overrides: Dict[str, List[int]] = {}
    for host, port in explicit_pairs:
        if port is not None:
            port_overrides.setdefault(host, []).append(port)
    explicit_reachable_pairs = [(h, p) for h, p in explicit_pairs if p is not None]
    return broker_hosts, port_overrides, explicit_reachable_pairs


def _broker_credential_is_set(cred) -> bool:
    """Phase 192 / OBS-01 Task 2: resolves a `BrokerCredential.pass_env`
    indirection to a set/not-set boolean via the shared
    `quirk.config_redaction.credential_is_set()` helper — `pass_env` holds the
    NAME of an environment variable, never the secret itself (Phase 57 D-05),
    so presence must be decided from `os.environ.get(pass_env)`, not from the
    config field's own truthiness.

    No guard consumes this today — Task 2 found broker probing has a
    supported, result-producing anonymous path
    (`quirk/scanner/broker_scanner.py:400`, D-05) — but Plan 06's config panel
    needs the identical resolution to render a "set / not set" badge for
    per-host broker credentials, so it is exposed here as a standalone,
    importable predicate rather than left as inline logic a future plan would
    have to re-derive.
    """
    if cred is None:
        return False
    pass_env = (
        cred.get("pass_env", "") if isinstance(cred, dict) else getattr(cred, "pass_env", "")
    )
    if not pass_env:
        return False
    return credential_is_set("connectors", "broker_credentials", os.environ.get(pass_env))


def _smime_missing_extra(enable_smime: bool, error_endpoints) -> bool:
    """Phase 173 D-03 / WR-02: smime's missing-extra gate, extracted to a
    standalone importable predicate (see `_broker_missing_extra` docstring
    for the rationale). smime borrows ldap3 from the adcs/identity extras
    group (pyproject.toml has no dedicated [smime] group), so the advisory
    names extra_group="adcs". Returns True (skip) when disabled or ldap3 is
    unavailable; False when the phase should run.
    """
    if not enable_smime:
        return True
    from quirk.scanner import smime_scanner as _smime_mod
    if not getattr(_smime_mod, "LDAP3_AVAILABLE", True):
        _emit_missing_extra_advisory("smime_scanner", "adcs", error_endpoints)
        return True
    return False


def _adcs_missing_extra(enable_adcs: bool, error_endpoints) -> bool:
    """Phase 173 D-03 / WR-02: adcs's missing-extra gate, extracted to a
    standalone importable predicate (see `_broker_missing_extra` docstring
    for the rationale). adcs's ldap3 dependency ships under the [adcs]
    extras group. Returns True (skip) when disabled or ldap3 is unavailable;
    False when the phase should run.
    """
    if not enable_adcs:
        return True
    from quirk.scanner import adcs_scanner as _adcs_mod
    if not getattr(_adcs_mod, "LDAP3_AVAILABLE", True):
        _emit_missing_extra_advisory("adcs_scanner", "adcs", error_endpoints)
        return True
    return False


def _is_resumed_jwt_row(e) -> bool:
    """Resume filter for the api stage's JWT bucket (225.1 SECH-05).

    Keeps JWT rows plus the JWKS verify-disabled ADVISORY row so the
    config_advisory finding survives a resumed scan.
    """
    proto = getattr(e, "protocol", "")
    if proto == "JWT":
        return True
    return (
        proto == "ADVISORY"
        and getattr(e, "service_detail", "") == ADVISORY_JWKS_VERIFY_DISABLED
    )


def _bearer_token_endpoints(cred_ctx, cfg) -> list:
    """Build the BEARER_TOKEN endpoint for an operator bearer credential.

    Phase 94 TOKEN-02 + Phase 230 DETECT-05 (D-15a). Passive: the JWT header is
    decoded UNVERIFIED for its declared algorithm only; the raw token never
    reaches a CryptoEndpoint, the DB, or the CBOM. A declared alg is stored raw
    (``none`` stays ``none``); a JWT with no alg is stored as
    ``cert_pubkey_alg=None`` plus a service_detail marker. Opaque -> no endpoint.
    """
    if cred_ctx is None or getattr(cred_ctx, "scheme", None) != "bearer":
        return []
    state, alg = cred_ctx.bearer_alg_state()
    if state == "opaque":
        return []
    host = (cfg.targets.fqdns[0] if getattr(cfg, "targets", None)
            and getattr(cfg.targets, "fqdns", None) else "authenticated-scan")
    detail = "declared_algorithm (unverified)"
    if state == "missing":
        detail += ": " + BEARER_ALG_ABSENT_MARKER
    return [CryptoEndpoint(
        host=host,
        port=443,
        protocol="BEARER_TOKEN",
        cert_pubkey_alg=alg,
        service_detail=detail,
        severity="INFO",
    )]


def _is_privileged() -> Optional[bool]:
    """Phase 145 / D-02: detect raw-socket (root/CAP_NET_RAW) privilege once per scan.

    Returns True when running as euid 0 (root), False when euid is non-zero,
    and None when privilege cannot be determined at all (os.geteuid does not
    exist on this platform — e.g. the Windows sensor build). Callers MUST
    treat None the same as "not privileged": we never silently assume
    best-case privileged behavior when it cannot be verified.
    """
    geteuid = getattr(os, "geteuid", None)
    if geteuid is None:
        return None
    return geteuid() == 0


def _emit_liveness_fallback_advisory(error_endpoints, logger) -> None:
    """Phase 145 / D-01: disclose a SYN->connect liveness pre-pass downgrade.

    Called when raw-socket privilege is not confirmed (False or undeterminable).
    Without CAP_NET_RAW/root, nmap's `-sn -PS<ports>` liveness probe silently
    falls back from a SYN probe to a slower TCP connect probe. Results remain
    valid, but this is disclosed via a logger message plus a persisted
    CryptoEndpoint advisory row (T-145-05: repudiation — never console-only).

    Fires once per scan; the caller is responsible for once-per-scan gating
    (matches `_emit_missing_extra_advisory`'s contract — calling this twice
    appends two rows).
    """
    logger.info(
        "liveness pre-pass may have silently degraded from a SYN probe to a "
        "TCP connect probe (no raw-socket privileges detected) — results "
        "remain valid but the pre-pass will run slower than intended"
    )
    error_endpoints.append(CryptoEndpoint(
        host="liveness-prepass",
        port=0,
        protocol="ADVISORY",
        scan_error="liveness pre-pass SYN probe may have degraded to TCP connect (no raw-socket privileges)",
        scan_error_category="privilege_fallback",
    ))


def _stamp_scan_session(endpoints: list, scan_run_id: Optional[str]) -> None:
    """RVW-003: stamp each endpoint with the run's stored session key.

    `scan_run_id` is the run's ``started_utc`` — the same value ScanJob and
    ScanCheckpoint carry, and preserved across ``--resume-scan-id`` so a resumed
    scan's rows join its original session rather than forming a new one.

    Also converts an aware ``scanned_at`` to naive UTC (Phase 278 D-59), and
    backfills ``scanned_at`` when a scanner left it unset: NULL-timestamp
    rows are filtered out of Scan History and Trends entirely, so an endpoint
    that reaches persistence without one is invisible on every read surface.
    """
    if not endpoints:
        return
    fallback_ts = datetime.now(timezone.utc).replace(tzinfo=None)
    for ep in endpoints:
        if scan_run_id and getattr(ep, "scan_run_id", None) is None:
            ep.scan_run_id = scan_run_id
        scanned_at = getattr(ep, "scanned_at", None)
        if scanned_at is None:
            ep.scanned_at = fallback_ts
        elif getattr(scanned_at, "tzinfo", None) is not None:
            # Phase 278 D-59: the stored and compared form is naive UTC. An aware
            # time is converted (not stripped) so a non-UTC offset keeps its instant.
            ep.scanned_at = scanned_at.astimezone(timezone.utc).replace(tzinfo=None)


def _flush_stage_endpoints(
    db_path: str, endpoints: list, scan_run_id: Optional[str] = None
) -> None:
    """Phase 67 RESUME-01: flush a stage's CryptoEndpoint rows to SQLite immediately.

    Called after each scanner stage so a crash between stages leaves results
    for completed stages persisted. Silent no-op on failure — the scan's
    bulk persist at the end is the safety net.

    RVW-001: the PK of each merged row is written back onto the caller's object.
    ``session.merge()`` returns a *new* persistent instance and never assigns the
    PK to the object passed in, so without this write-back the endpoints stay
    transient and the final ``db_persist`` merge INSERTs a second row for every
    endpoint — doubling the inventory on the client deliverable. ``get_session``
    sets ``expire_on_commit=False``, so ``merged.id`` is readable after commit.
    """
    if not endpoints or not db_path:
        return
    _stamp_scan_session(endpoints, scan_run_id)
    try:
        with get_session(db_path) as session:
            merged_pairs = [(ep, session.merge(ep)) for ep in endpoints]
            session.commit()
            for ep, merged in merged_pairs:
                if getattr(ep, "id", None) is None:
                    ep.id = merged.id
    except Exception:
        pass


def _flush_scan_phase_records(db_path, recorder, scan_run_id) -> None:
    """Phase 192 OBS-01: best-effort flush of `_PhaseRecorder.rows()` to `scan_phase_records`.

    Mirrors `_flush_stage_endpoints`'s shape exactly: early-return on any
    falsy input, single `get_session` block, `except Exception: pass` — a DB
    hiccup here must never abort a scan (T-192-09). The table's PK is a
    plain autoincrement `id`, not `(scan_run_id, phase_name)`, so a bare
    `session.merge()` on a fresh ORM instance would always INSERT and raise
    on the composite UniqueConstraint on a re-flush; instead each row is
    looked up by `(scan_run_id, phase_name)` first and updated in place if
    found, upserting against the real unique key.
    """
    if not db_path or not recorder or not scan_run_id:
        return
    rows = recorder.rows()
    if not rows:
        return
    try:
        with get_session(db_path) as session:
            recorded_at = datetime.now(timezone.utc)
            for row in rows:
                existing = session.query(ScanPhaseRecord).filter_by(
                    scan_run_id=scan_run_id, phase_name=row["phase_name"],
                ).one_or_none()
                if row.get("_resume_backfill") and existing is not None:
                    # Review WR-07: a resume-backfill marker must never
                    # overwrite a real row the prior run already flushed for
                    # this (scan_run_id, phase_name).
                    continue
                if existing is not None:
                    existing.status = row["status"]
                    existing.reason = row["reason"]
                    existing.detail = row["detail"]
                    existing.duration_sec = row["duration_sec"]
                    existing.recorded_at = recorded_at
                else:
                    session.add(ScanPhaseRecord(
                        scan_run_id=scan_run_id,
                        phase_name=row["phase_name"],
                        status=row["status"],
                        reason=row["reason"],
                        detail=row["detail"],
                        duration_sec=row["duration_sec"],
                        recorded_at=recorded_at,
                    ))
            session.commit()
    except Exception:
        pass


def _broker_gate_skip(recorder, enable_broker, missing_extra):
    """Phase 277 D-35: the broker phase's two gates, shared by the phase itself
    and by the early end of a scan (no host has an open port), so both give the
    same reason and the same text. Returns the skip sentinel, or None when
    the phase may run."""
    if not enable_broker:
        return recorder.skip("disabled-by-config", "enable_broker is false")
    if missing_extra:
        return recorder.skip("missing-extra", _broker_missing_detail())
    return None


def _record_nothing_open_end(cfg, recorder, db_path, scan_run_id, responded_hosts, logger):
    """Phase 277 D-32 / D-35 (DETECT-15): a scan that ends early because no host
    has an open port still tells the operator what the broker phase did.

    The broker phase is not run, so it is recorded as skipped, with the usual
    reason when it is disabled or its extra is missing. When it is enabled
    and could have run, the reason is ``no-eligible-targets`` and the detail is
    the "not probed" notice naming every host that answered the discovery
    sweep (also one listed in ``connectors.broker_targets``: nothing was
    probed), printed as well; when no host answered at all the detail says so
    and names nobody. No CryptoEndpoint is written: merge and QRAMM take the
    newest rows without a completeness check and the job page counts rows, so
    an empty scan must not look like a scan. ``_flush_scan_phase_records``
    upserts on (scan_run_id, phase), so a resumed scan leaves one row.
    """
    if recorder is None:
        return None
    scratch: List[CryptoEndpoint] = []  # the missing-extra advisory is not stored here
    missing = _broker_missing_extra(cfg.connectors.enable_broker, scratch)
    notice = None
    if _broker_gate_skip(recorder, cfg.connectors.enable_broker, missing) is None:
        hosts = list(dict.fromkeys(responded_hosts or ()))
        notice = _build_broker_not_probed_advisory(hosts, "early")
        if notice is None:
            recorder.skip(
                "no-eligible-targets",
                "no responding host was recorded for this scan, so there was no "
                "target host to probe for message brokers",
            )
        else:
            logger.warning(notice.scan_error)
            recorder.skip("no-eligible-targets", notice.scan_error)
    recorder.record_skipped("broker_scanning")
    _flush_scan_phase_records(db_path, recorder, scan_run_id)
    return notice


def build_ot_supplemental_endpoints(
    targets: List[Tuple[str, int]],
    ssh_targets: List[Tuple[str, int]],
    confirmed_open_ports: Dict[str, set],
    cfg,
) -> List[CryptoEndpoint]:
    """Phase 141 Plan 11 (OTICS-01/02 outer-gate fix): build the supplemental
    OT/ICS-only host set that must reach ``fingerprint_hardware()`` even when
    ``ssh_targets`` is empty.

    ``_run_ssh_phase()``'s ``if not ssh_targets: return []`` guard means a
    host with zero SSH-classified endpoints — the realistic pure-Modbus/
    BACnet OT device — never reached the hardware-fingerprint call at all,
    regardless of 141-08's inner Modbus gate or `--enable-modbus`/
    `--enable-bacnet`. This helper computes the host set that needs a
    supplemental pass OUTSIDE that guard: hosts with confirmed-open port 502
    when `enable_modbus` is set (D-04 real evidence), plus every scanned
    host when `enable_bacnet` is set (D-04's flag-only UDP exception) —
    MINUS hosts already covered by an SSH endpoint, to avoid double-probing
    a host that will already be fingerprinted via the SSH-driven path.

    Returns synthesized ``CryptoEndpoint(host=h, port=0, service_detail="")``
    objects — port=0 signals "no SSH endpoint," and Step 1 self-skips on the
    empty banner.
    """
    _connectors = getattr(cfg, "connectors", None) if cfg is not None else None
    enable_modbus = getattr(_connectors, "enable_modbus", False)
    enable_bacnet = getattr(_connectors, "enable_bacnet", False)
    if not enable_modbus and not enable_bacnet:
        return []

    ssh_hosts = {h for h, _ in ssh_targets}
    ot_hosts: set = set()
    if enable_modbus:
        ot_hosts |= {
            h for h, ports in (confirmed_open_ports or {}).items() if 502 in ports
        }
    if enable_bacnet:
        # BACnet's D-04 exception is flag-only (no confirmed-port evidence
        # available/required for a UDP broadcast protocol) — every scanned
        # host is a legitimate candidate.
        ot_hosts |= {h for h, _ in targets}

    ot_only_hosts = ot_hosts - ssh_hosts  # never double-probe (Pitfall 2)

    return [
        CryptoEndpoint(host=h, port=0, service_detail="")
        for h in sorted(ot_only_hosts)
    ]


# Phase 158 D-158-B: relocated to quirk.scanner.hardware_drift.
# purge_stale_hardware_history() so persist_and_reconcile() can call it
# without importing this heavyweight root-level module. Alias kept so
# tests/test_hardware_retention_purge.py's 5 call sites through
# run_scan._purge_stale_hardware_history keep working with zero edits.
_purge_stale_hardware_history = purge_stale_hardware_history


def _purge_stale_drift_events(session, cfg, logger=None) -> int:
    """Hard-delete ``hardware_drift_events`` rows older than the configured
    calendar-cutoff retention window (Phase 157 HWLC-16 / D-02, D-03).

    This function is STRUCTURALLY DISTINCT from ``_purge_stale_hardware_history``
    above and must NOT mirror its shape. Two divergences are load-bearing:

    (a) There is deliberately NO parameter for this scan's freshly
        fingerprinted device batch, and no early-exit guard tied to it — the
        drift-event purge runs every scan regardless of whether any fresh
        devices were fingerprinted this run.
    (b) There is deliberately NO per-(host, port) scoping loop — this is a
        single table-wide filter/delete over the entire ``hardware_drift_events``
        table, not a delete scoped to the current scan's devices.

    Mirroring the neighboring ``_purge_stale_hardware_history`` precedent here
    would reproduce the exact inversion bug PITFALLS.md Pitfall 3 and
    157-RESEARCH.md Pitfall 1 warn about: an event-log table that only purges
    entries for devices touched by THIS scan would let idle devices' drift
    history accumulate forever while active devices' history gets purged —
    the opposite of correct retention semantics. See ROADMAP success
    criterion #1 and ``test_purge_is_not_scoped_to_batch_host_port`` for the
    regression coverage of this exact failure mode.

    Mandatory safety guard (copied verbatim in shape from
    ``_purge_stale_hardware_history``): a non-int, zero, or negative
    retention value would otherwise compute a cutoff of "now" (or later) and
    hard-delete the operator's entire drift-event history. Skipping the
    purge entirely is the only safe failure mode for a destructive
    operation, so any coercion failure or a non-positive result logs a
    warning and returns 0 WITHOUT deleting anything.

    Does not commit — the caller owns the transaction.

    Returns the total number of deleted rows (0 if skipped or nothing to do).
    """
    from datetime import timedelta
    from quirk.models import HardwareDriftEvent

    retention_raw = getattr(
        getattr(cfg, "scan", None), "hardware_drift_event_retention_days", 365
    )
    try:
        retention_days = int(retention_raw)
    except (TypeError, ValueError):
        if logger:
            logger.warning(
                f"Drift-event retention purge skipped: invalid "
                f"hardware_drift_event_retention_days value {safe_str(retention_raw)!r} "
                f"(must be a positive integer)"
            )
        return 0
    if retention_days <= 0:
        if logger:
            logger.warning(
                f"Drift-event retention purge skipped: non-positive "
                f"hardware_drift_event_retention_days value {safe_str(retention_raw)!r}"
            )
        return 0

    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=retention_days)

    return (
        session.query(HardwareDriftEvent)
        .filter(HardwareDriftEvent.detected_at < cutoff)
        .delete(synchronize_session=False)
    )


def run_ot_supplemental_and_persist(
    *,
    targets: List[Tuple[str, int]],
    ssh_targets: List[Tuple[str, int]],
    confirmed_open_ports: Dict[str, set],
    cfg,
    hw_batch: list,
    run_stats: dict,
    error_endpoints: list,
    logger,
    db_path,
) -> list:
    """Phase 147 DRAIN-01: hoisted OT/ICS supplemental fingerprint pass +
    hardware-device persist, called ONCE outside the ssh-stage if/else so a
    ``--resume-scan-id`` continuation (ssh stage already checkpointed
    complete) still fingerprints OT-only (Modbus/BACnet, no-SSH) hosts.

    141-11 wired this pass into ``main()``'s fresh-run ``else`` branch only —
    a resume continuation took the ``if`` branch and silently skipped it.
    This helper is the single call site for both paths; it does NOT write
    the ssh-stage checkpoint (that stays the fresh-run-branch-only
    responsibility of the caller, to avoid resetting endpoint_count/
    partial_failure using only the OT-only subset).

    Runs under ``_wrapped_phase`` BaseException protection (Phase 41 D-14).
    Extends ``hw_batch`` in place and also returns the fingerprinted device
    list. Persist is advisory-only and try/except-guarded — a DB write
    failure here must never abort the scan.
    """
    def _ot_supplemental_fn():
        _recorder = run_stats.get("phase_records")
        hw_timeout = getattr(
            getattr(getattr(cfg, "scan", None), "timeouts", None), "default_seconds", 3
        )
        ot_eps = build_ot_supplemental_endpoints(
            targets, ssh_targets, confirmed_open_ports, cfg,
        )
        if not ot_eps:
            if _recorder is not None:
                return _recorder.skip(
                    "no-eligible-targets", "no OT/ICS-eligible hosts to supplement",
                )
            return []
        _ot_devs = fingerprint_hardware(
            ot_eps, timeout=hw_timeout, logger=logger, cfg=cfg,
            confirmed_open_ports=confirmed_open_ports, ot_only=True,
        )
        from quirk.scanner.hardware_tier import assign_tier
        for _dev in _ot_devs:
            _dev.remediation_tier = assign_tier(_dev)
        hw_batch.extend(_ot_devs)
        return _ot_devs

    ot_devices = _wrapped_phase(
        run_stats, "ot_ics_supplemental", "hardware_scanner",
        _ot_supplemental_fn, error_endpoints, logger,
    )

    if hw_batch and db_path:
        try:
            with get_session(db_path) as _hw_sess:
                # Phase 158 HWLC-15: purge + add + commit + per-(host,port)
                # reconcile are all delegated to the shared
                # persist_and_reconcile() helper (D-158-A/D-158-B) — no
                # inline purge/commit/reconcile block here anymore.
                _purged, _ = persist_and_reconcile(_hw_sess, hw_batch, cfg, logger,
                    scan_run_id=(run_stats or {}).get("started_utc"),
                )
            logger.info(f"Hardware fingerprint: {len(hw_batch)} device(s) recorded")
            if _purged:
                logger.info(f"Hardware history retention: {_purged} stale device row(s) purged")
        except Exception as _hw_err:
            logger.warning(
                f"Hardware fingerprint DB write failed (advisory-only, non-fatal): "
                f"{safe_str(_hw_err)}"
            )
    if hw_batch:
        _print_hardware_summary(hw_batch, logger)  # Phase 128 D-07

    # Phase 157 HWLC-16: table-wide drift-event retention sweep. Deliberately
    # its own session/block, gated on `db_path` only (NOT on `hw_batch`) —
    # a scan that fingerprinted zero fresh devices must still sweep stale
    # drift-event rows. A separate block (rather than widening the
    # `if hw_batch and db_path:` block above) avoids changing that block's
    # existing hw_batch-non-empty-assuming behavior (add() loop, reconcile
    # loop, _purged logging).
    if db_path:
        try:
            with get_session(db_path) as _drift_sess:
                _purged_events = _purge_stale_drift_events(_drift_sess, cfg, logger)
                _drift_sess.commit()
            if _purged_events:
                logger.info(f"Drift-event retention: {_purged_events} stale drift event(s) purged")
        except Exception as _drift_err:
            logger.warning(
                f"Drift-event retention purge failed (advisory-only, non-fatal): "
                f"{safe_str(_drift_err)}"
            )

    return ot_devices


def run_snmp_sweep_and_persist(
    *,
    cfg,
    tls_endpoints,
    ssh_endpoints,
    pqc_endpoints,
    hw_batch: list,
    run_stats: dict,
    error_endpoints: list,
    logger,
    db_path,
) -> None:
    """Phase 252-05 SNMP-07: the bulk SNMP sweep, extracted from ``main()``.

    Runs under ``_wrapped_phase`` as ``snmp_scanning`` and records ``skipped``
    ``disabled-by-config`` / ``missing-extra`` / ``no-eligible-targets`` or
    ``ran`` (including when every host was silent).

    A host that answered with none of sysDescr / sysName / sysObjectID creates
    no ``hardware_devices`` row (D-05). A host that already has rows in
    ``hw_batch`` has EVERY row updated, filling only fields still empty and
    never overriding a banner/HTTP-derived vendor or model (D-06); a host with
    ANY row already carrying a Step 3 ``snmp_version`` is not re-probed,
    and such a row is never overwritten (A-07); instead its Step 3 result is
    copied, with no new packet, onto the host's rows that have none, under
    the same fill-only-empty rules (252 review WR-07). Updated and new rows
    are persisted by ONE
    ``persist_and_reconcile`` call (A-08) and every one passes
    ``apply_eol_date`` then ``assign_tier`` (D-08). The community comes from
    ``resolve_snmp_community`` and is never logged (T-140-03, D-04).
    """
    _snmp_new_batch: list = []
    _snmp_updated: list = []
    _probed_count = [0]

    def _snmp_fn():
        _recorder = run_stats.get("phase_records")
        if not getattr(cfg.connectors, "enable_snmp", False):
            logger.debug("SNMP probe disabled; skipping (enable_snmp=False)")
            if _recorder is not None:
                return _recorder.skip("disabled-by-config", "enable_snmp is false")
            return []
        # Read at call time: CI has no pysnmp, tests monkeypatch this flag.
        from quirk.scanner import snmp_scanner as _snmp
        if not _snmp._PYSNMP_AVAILABLE:
            if _recorder is not None:
                return _missing_extra_skip(
                    cfg, _recorder, "snmp_scanner", "pysnmp", "hw",
                    "pysnmp not installed (extras: hw)", error_endpoints,
                )
            return []
        from quirk.scanner.snmp_scanner import (
            SNMP_MODE_NONE,
            SNMP_MODE_V2C,
            SNMP_MODE_V3_FAILED,
            SNMP_MODE_V3_PROTOCOL_MISMATCH,
            parse_sysdescr as _parse_snmp_sysdescr,
            resolve_snmp_community,
            snmp_answered as _snmp_answered,
            v3_success_outcome,
        )
        from quirk.scanner.hardware_tier import assign_tier
        from quirk.scanner.hardware_scanner import (
            apply_matrix_pqc_status,
            fill_firmware_from_text,
        )

        def _apply_snmp(_row, _res, _answered, fill_only_empty=False):
            """Record one SNMP outcome on an existing row (D-06). Fills only
            empty fields; never overrides a banner/HTTP vendor or model."""
            if _answered:
                for _col in ("snmp_sysdescr", "snmp_sysname", "snmp_sysobjectid"):
                    if _res.get(_col) is not None and not (
                        fill_only_empty and getattr(_row, _col, None) is not None
                    ):
                        setattr(_row, _col, _res.get(_col))
                _row.snmp_vendor = _res.get("vendor", "Unknown")
                _row.snmp_version = _res.get("snmp_version")
                _row.snmp_auth_protocol = _res.get("snmp_auth_protocol")
                _row.snmp_priv_protocol = _res.get("snmp_priv_protocol")
                # Phase 154 D-07, as for a new row: an SNMP answer is a real
                # observation, so consumers that read only successful rows
                # (dashboard, drift, check-in) see it.
                _row.probe_status = "success"
                _pv = _res.get("vendor", "Unknown")
                _vendor_filled = False
                if _pv and _pv != "Unknown" and (
                    getattr(_row, "vendor", None) in (None, "", "Unknown")
                ):
                    _row.vendor = _pv
                    _vendor_filled = True
                # D-06: an SNMP model only joins its own vendor, never a
                # banner/HTTP vendor from another catalog entry.
                if _res.get("model") and not getattr(_row, "model", None) and (
                    _vendor_filled or getattr(_row, "vendor", None) == _pv
                ):
                    _row.model = _res.get("model")
                # Phase 259 D-07 / D-01: the catalog PQC status fingerprinting
                # gives (only an unknown status, only the row's own vendor),
                # fill-if-empty, and the sysDescr firmware reading, which
                # replaces an HTTP/banner reading this run stored (WR-02:
                # sysDescr > HTTP > SSH banner).
                try:
                    apply_matrix_pqc_status(_row, _res.get("snmp_sysdescr") or "")
                    fill_firmware_from_text(
                        _row, _res.get("snmp_sysdescr"), source="sysdescr"
                    )
                except AttributeError:
                    # ORM columns not yet migrated — skip assignment
                    pass
            else:
                _row.snmp_version = _res.get("snmp_version")
            apply_eol_date(_row)
            _row.remediation_tier = assign_tier(_row)
            _snmp_updated.append(_row)

        # D-04: unique hosts from all scanned endpoints
        _unique_hosts: list = []
        _seen: set = set()
        for _ep in list(tls_endpoints) + list(ssh_endpoints) + list(pqc_endpoints):
            _h = getattr(_ep, "host", "")
            if _h and _h not in _seen:
                _seen.add(_h)
                _unique_hosts.append(_h)

        # Every row per host (D-06), and A-07: skip hosts Step 3 already
        # probed. ONE row with a Step 3 snmp_version is enough: re-probing
        # would send a second round of SNMP and could replace that answer.
        _rows_by_host: dict = {}
        for _dev in hw_batch:
            _rows_by_host.setdefault(getattr(_dev, "host", ""), []).append(_dev)
        _hosts = [
            h for h in _unique_hosts
            if not any(
                getattr(r, "snmp_version", None) is not None
                for r in _rows_by_host.get(h, [])
            )
        ]

        # WR-07 (A-07 "results apply to every row of a host"): a skipped host
        # still gets its Step 3 outcome on its other rows. No packet is sent.
        _snmp_cols = ("snmp_sysdescr", "snmp_sysname", "snmp_sysobjectid")
        for _h in _unique_hosts:
            if _h in _hosts:
                continue
            _host_rows = _rows_by_host.get(_h, [])
            _probed_rows = [
                r for r in _host_rows if getattr(r, "snmp_version", None) is not None
            ]
            _targets = [
                r for r in _host_rows if getattr(r, "snmp_version", None) is None
            ]
            if not _probed_rows or not _targets:
                continue
            _src = next(
                (r for r in _probed_rows
                 if _snmp_answered({c: getattr(r, c, None) for c in _snmp_cols})),
                _probed_rows[0],
            )
            _src_res = {c: getattr(_src, c, None) for c in _snmp_cols}
            _src_parsed = _parse_snmp_sysdescr(_src_res["snmp_sysdescr"])
            _src_res.update({
                "vendor": getattr(_src, "snmp_vendor", None)
                or _src_parsed.get("vendor", "Unknown"),
                "model": _src_parsed.get("model"),
                "snmp_version": _src.snmp_version,
                "snmp_auth_protocol": getattr(_src, "snmp_auth_protocol", None),
                "snmp_priv_protocol": getattr(_src, "snmp_priv_protocol", None),
            })
            _src_answered = _snmp_answered(_src_res)
            for _row in _targets:
                _apply_snmp(_row, _src_res, _src_answered, fill_only_empty=True)

        if not _hosts:
            if _recorder is not None:
                return _recorder.skip(
                    "no-eligible-targets", "no TLS, SSH or PQC host to sweep",
                )
            return []

        hw_timeout = getattr(
            getattr(getattr(cfg, "scan", None), "timeouts", None), "default_seconds", 3
        )
        # D-03: one shared resolver; the value only ever feeds probe calls.
        _community = resolve_snmp_community(cfg.connectors)
        # Phase 139 SNMPV3-02: per-host v3 credentials ("default" applies to
        # every host lacking a host-specific entry, Phase 193 CR-03).
        _v3_creds = getattr(cfg.connectors, "snmp_v3_credentials", None) or {}
        _has_default_v3 = "default" in _v3_creds
        _v3_hosts = [h for h in _hosts if h in _v3_creds or _has_default_v3]
        _v2c_hosts = [h for h in _hosts if h not in _v3_hosts]

        _results: list = []
        for _v3_host in _v3_hosts:
            _cred = _v3_creds.get(_v3_host) or _v3_creds.get("default")
            try:
                _v3_result = _snmp.probe_snmp_target(
                    _v3_host, version="v3", v3_credential=_cred, timeout=hw_timeout
                )
            except Exception as _v3_probe_err:
                logger.debug(
                    f"SNMPv3 probe {_v3_host} raised (advisory): {safe_str(_v3_probe_err)}"
                )
                _v3_result = {}

            _auth_proto = None
            _priv_proto = None
            if _v3_result.get("snmp_version_used") == "v3":
                # D-10/D-11: label by the level actually used, auth/priv
                # protocols only for the keys that level carries.
                _version_label, _auth_proto, _priv_proto = v3_success_outcome(
                    _v3_result.get("snmp_security_level"), _cred
                )
                _final_result = _v3_result
            elif _v3_result.get("snmp_v3_failure_kind") == "protocol-mismatch":
                _version_label = SNMP_MODE_V3_PROTOCOL_MISMATCH
                _final_result = _snmp.probe_snmp_target(
                    _v3_host, community=_community, timeout=hw_timeout
                )
            else:
                _version_label = SNMP_MODE_V3_FAILED
                _final_result = _snmp.probe_snmp_target(
                    _v3_host, community=_community, timeout=hw_timeout
                )

            _raw_descr = _final_result.get("snmp_sysdescr")
            _parsed_v3 = _parse_snmp_sysdescr(_raw_descr)
            _results.append({
                "host": _v3_host,
                "snmp_sysdescr": _raw_descr,
                "snmp_sysname": _final_result.get("snmp_sysname"),
                "snmp_sysobjectid": _final_result.get("snmp_sysobjectid"),
                "vendor": _parsed_v3.get("vendor", "Unknown"),
                "model": _parsed_v3.get("model"),
                "snmp_version": _version_label,
                "snmp_auth_protocol": _auth_proto,
                "snmp_priv_protocol": _priv_proto,
            })

        if _v2c_hosts:
            _v2c_results = _snmp.scan_snmp_targets(
                _v2c_hosts, community=_community, timeout=hw_timeout, logger=logger,
            )
            for _v2c_res in _v2c_results:
                _v2c_res["snmp_version"] = (
                    SNMP_MODE_V2C if _snmp_answered(_v2c_res) else SNMP_MODE_NONE
                )
                _v2c_res["snmp_auth_protocol"] = None
                _v2c_res["snmp_priv_protocol"] = None
            _results.extend(_v2c_results)

        _probed_count[0] = len(_results)
        from quirk.models import HardwareDevice as _HWDevice
        for _res in _results:
            _host = _res.get("host", "")
            _answered = _snmp_answered(_res)
            _existing = _rows_by_host.get(_host) or []
            if _existing:
                # Every row here has snmp_version None: a host with a Step 3
                # row never reaches _results (A-07 filter above).
                for _row in _existing:
                    _apply_snmp(_row, _res, _answered)
            elif _answered:
                # SNMP-only hit: create new HardwareDevice row
                _snmp_dev = _HWDevice(
                    host=_host,
                    port=161,
                    vendor=_res.get("vendor", "Unknown"),
                    model=_res.get("model"),
                    pqc_status="unknown",
                    confidence="medium",
                    fingerprint_method="snmp",
                    scanned_at=datetime.now(timezone.utc).replace(tzinfo=None),
                    raw_banner=_res.get("snmp_sysdescr"),
                    snmp_sysdescr=_res.get("snmp_sysdescr"),
                    snmp_sysname=_res.get("snmp_sysname"),
                    snmp_sysobjectid=_res.get("snmp_sysobjectid"),
                    snmp_vendor=_res.get("vendor", "Unknown"),
                    snmp_version=_res.get("snmp_version"),
                    snmp_auth_protocol=_res.get("snmp_auth_protocol"),
                    snmp_priv_protocol=_res.get("snmp_priv_protocol"),
                    # Phase 154 D-07: an SNMP response was obtained, so this
                    # is a real observation.
                    probe_status="success",
                )
                # Phase 155-05/CR-01 + 252 D-08: this path builds its own row
                # outside fingerprint_one()'s waterfall, so it must populate
                # eol_date and then derive the tier itself.
                # Phase 259 D-07 / D-01: same catalog PQC status and firmware
                # reading as fingerprint Step 3, before the tier is derived.
                try:
                    apply_matrix_pqc_status(_snmp_dev, _res.get("snmp_sysdescr") or "")
                    fill_firmware_from_text(
                        _snmp_dev, _res.get("snmp_sysdescr"), source="sysdescr"
                    )
                except AttributeError:
                    # ORM columns not yet migrated — skip assignment
                    pass
                apply_eol_date(_snmp_dev)
                _snmp_dev.remediation_tier = assign_tier(_snmp_dev)
                _snmp_new_batch.append(_snmp_dev)
            # else: silent host with no prior row -> nothing stored (D-05)
        return _results

    _wrapped_phase(
        run_stats, "snmp_scanning", "snmp_scanner",
        _snmp_fn, error_endpoints, logger,
    )

    if (_snmp_new_batch or _snmp_updated) and db_path:
        try:
            with get_session(db_path) as _snmp_sess:
                # A-08: ONE call; updated rows are re-attached by session.add()
                # so their in-place changes are UPDATEd.
                persist_and_reconcile(_snmp_sess, _snmp_new_batch + _snmp_updated, cfg, logger,
                    scan_run_id=(run_stats or {}).get("started_utc"),
                )
        except Exception as _snmp_db_err:
            logger.warning(
                f"SNMP fingerprint DB write failed (advisory-only, non-fatal): "
                f"{safe_str(_snmp_db_err)}"
            )

    if _probed_count[0]:
        logger.info(f"SNMP fingerprint: {_probed_count[0]} host(s) probed")


def _print_hardware_summary(devices: list, log) -> None:
    """Print advisory-only hardware tier summary to logger (Phase 128 D-07).

    Format::

        [Hardware Advisory — not scored]
          Devices: N | Tier 1: X | Tier 2: Y | Tier 3: Z | N/A: W
          (see full report for details)

    Called after the HardwareDevice DB persist block in run_scan. No-op when
    ``devices`` is empty. Hardware findings are advisory-only and do not affect
    the readiness score (D-01/D-06 HWCOMPAT-SCORE-LOCK).
    """
    if not devices:
        return
    tier_counts: dict = {}
    for dev in devices:
        t = getattr(dev, "remediation_tier", "N/A") or "N/A"
        tier_counts[t] = tier_counts.get(t, 0) + 1
    log.info(
        "[Hardware Advisory — not scored]\n"
        "  Devices: %d | Tier 1: %d | Tier 2: %d | Tier 3: %d | N/A: %d\n"
        "  (see full report for details)",
        len(devices),
        tier_counts.get("Tier 1", 0),
        tier_counts.get("Tier 2", 0),
        tier_counts.get("Tier 3", 0),
        tier_counts.get("Tier N/A", 0),
    )


def run_check_in(cfg, args, logger) -> int:
    """Phase 159 HWLC-13 / D-159-F: lightweight check-in re-probe of the
    already-known hardware fleet, wired as a short-circuit in ``main()``.

    Resolves the known-device fleet via
    ``latest_successful_hardware_devices()``, re-probes it through
    ``check_in_fingerprint_devices()`` (identifying probe family only, no
    discovery), persists through the unmodified Phase 158
    ``persist_and_reconcile()`` chokepoint, and prints a CLI summary.

    Never invokes the readiness-scoring engine, the report writer, the
    discovery module, or any non-hardware scanner module — a check-in is
    advisory-only and structurally distinct from a scored scan.

    Returns 0 always; a check-in must never traceback (advisory-only, wraps
    the persist/probe steps in try/except per the codebase's ``safe_str``
    convention).
    """
    run_id = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")  # D-159-G
    logger.info(f"[Check-in {run_id}] Starting check-in re-probe of known hardware devices")

    with get_session(cfg.output.db_path) as sess:
        known = latest_successful_hardware_devices(sess)

        if not known:
            logger.info("No known devices to check in on - run a full scan first.")
            return 0

        try:
            hw_timeout = getattr(
                getattr(getattr(cfg, "scan", None), "timeouts", None), "default_seconds", 3
            )
            devices = check_in_fingerprint_devices(
                known, cfg=cfg, timeout=hw_timeout, logger=logger,
            )
            _purged, drift_events = persist_and_reconcile(
                sess, devices, cfg, logger, scan_run_id=run_id
            )
            if _purged:
                logger.info(f"Hardware history retention: {_purged} stale device row(s) purged")
            _print_check_in_summary(devices, drift_events, logger)
        except Exception as _check_in_err:
            logger.warning(
                f"Check-in re-probe failed (advisory-only, non-fatal): "
                f"{safe_str(_check_in_err)}"
            )

    return 0


def _print_check_in_summary(devices: list, drift_events: list, log) -> None:
    """Print advisory-only check-in summary to logger (Phase 159 D-159-H).

    Format::

        [Check-in re-probe - partial scan, not scored]
          Scope: fleet-wide - re-probes every known device from all scans, not one scan's devices.
          Devices re-probed: N | Success: X | Failed: Y | Drift events: Z
          Not scored - run a full scan for an updated readiness score.

    No-op when ``devices`` is empty. Mirrors ``_print_hardware_summary()``'s
    logger-based, no-return shape.
    """
    if not devices:
        return
    success = sum(1 for d in devices if getattr(d, "probe_status", None) == "success")
    # Phase 159 WR-02: derive failed as the complement of success rather than
    # matching a literal "failed" string, so the two counts always reconcile
    # to len(devices) even if a future probe_status value other than the two
    # known enum members ever slips through.
    failed = len(devices) - success
    log.info(
        "[Check-in re-probe - partial scan, not scored]\n"
        "  Scope: fleet-wide - re-probes every known device from all scans, not one scan's devices.\n"
        "  Devices re-probed: %d | Success: %d | Failed: %d | Drift events: %d\n"
        "  Not scored - run a full scan for an updated readiness score.",
        len(devices),
        success,
        failed,
        len(drift_events),
    )


def _collect_stage_partial_failures(
    run_stats: dict,
    stage: str,
    error_endpoints: list,
    previous_error_count: int,
) -> list:
    """Phase 67 RESUME-02: build partial_failures entries from new error_endpoints.

    Compares error_endpoints length before vs after a stage to find new errors.
    Returns the list of new partial_failure dicts (also appended to run_stats).
    """
    new_errors = error_endpoints[previous_error_count:]
    stage_failures = []
    for ep in new_errors:
        stage_failures.append({
            "stage": stage,
            "scanner": getattr(ep, "host", "unknown"),
            "error_category": getattr(ep, "scan_error_category", None) or "exception",
            "error_message": getattr(ep, "scan_error", "") or "",
            "endpoint_count": 0,
        })
    run_stats.setdefault("partial_failures", []).extend(stage_failures)
    return stage_failures


def _source_row_partial_failures(stage: str, endpoints: list) -> list:
    """235.1 review WR-01: partial_failures entries for in-band SOURCE error rows.

    scan_source_targets returns a failed target as a SOURCE row carrying
    scan_error (it never reaches error_endpoints), so
    _collect_stage_partial_failures cannot see it. Same entry shape; the
    scanner is the generic label "source_scanner", never the repo path.
    """
    return [
        {
            "stage": stage,
            "scanner": "source_scanner",
            "error_category": getattr(ep, "scan_error_category", None) or "exception",
            "error_message": getattr(ep, "scan_error", "") or "",
            "endpoint_count": 0,
        }
        for ep in endpoints
        if getattr(ep, "scan_error", None)
    ]


def _resolve_db_path(args) -> str | None:
    """Resolve db_path for pre-scan commands (list-resumable, db migrate).

    Phase 67 RESUME-01, Phase 244 D-01/D-04. Order: an explicit ``db_path``;
    then ``output.db_path`` from ``--config``; then the dashboard's own
    resolver (``QUIRK_DB_PATH``, ``./quirk-output/quirk.db``, a single legacy
    DB). A ``--config`` that cannot be loaded raises its load error instead
    of falling back to a default database, and several legacy DBs raise
    ``ValueError``. Callers turn both into a one-line error.
    """
    if getattr(args, "db_path", None):
        return args.db_path
    config_path = getattr(args, "config", None)
    if config_path:
        from quirk.config import load_config
        cfg = load_config(config_path)
        return cfg.output.db_path
    # Shared with the dashboard (never copied): quirk/dashboard/api/deps.py.
    from quirk.dashboard.api.deps import _default_db_path
    return _default_db_path()


def _db_resolution_error(exc: BaseException, args) -> str:
    """Phase 244 D-04: one-line message for a failed db path resolution."""
    config_path = getattr(args, "config", None)
    if config_path and not getattr(args, "db_path", None):
        return (
            f"error: could not load --config {config_path}: "
            f"{type(exc).__name__}: {exc}"
        )
    return f"error: {exc}"


def _derive_target_summary(hosts: list, max_shown: int = 2) -> str:
    """Phase 171 RESUME-06 (D-02, locked): format a Target column summary
    from a scan_run_id's CryptoEndpoint.host values.

    De-duplicates ``hosts`` preserving first-seen order, shows the first
    ``max_shown`` unique hosts, and appends a "(+N more)" suffix when more
    exist. Returns an honest placeholder — never a fabricated target — when
    ``hosts`` is empty (a scan_run_id with no endpoint rows, e.g. it failed
    before any stage wrote rows, has nothing to derive from).
    """
    unique = list(dict.fromkeys(hosts))
    if not unique:
        return "(no target recorded)"
    shown = ", ".join(unique[:max_shown])
    remaining = len(unique) - max_shown
    if remaining > 0:
        shown += f" (+{remaining} more)"
    return shown


def _resolve_target_for_row(db, run_id: str, job_row) -> str:
    """Phase 171 RESUME-06 (D-02, locked): resolve the Target column.

    PRIMARY: if a ScanJob row exists for this scan_run_id (a --job-id
    dashboard-dispatched run), its literal target string is more faithful to
    user intent than any derived summary — return it unchanged.

    FALLBACK: --targets-file and plain CLI runs never create a ScanJob row.
    Derive a summary from the CryptoEndpoint rows already persisted for this
    scan_run_id (RVW-003's stored session key), in scan-chronological order.
    """
    if job_row is not None:
        return job_row.target
    from quirk.models import CryptoEndpoint as _CE_target

    rows = (
        db.query(_CE_target.host)
        .filter(_CE_target.scan_run_id == run_id)
        .order_by(_CE_target.id.asc())
        .all()
    )
    hosts = [r[0] for r in rows]
    return _derive_target_summary(hosts)


def _fuzz_budget_exceeds_ceiling(budget: int) -> bool:
    """Phase 172 D-02: True if *budget* exceeds the single source-of-truth
    ``MAX_FUZZ_BUDGET`` ceiling (``quirk.scanner.rest_fuzzer.MAX_FUZZ_BUDGET``).

    Reject, never clamp -- the caller is responsible for exiting non-zero.
    """
    from quirk.scanner.rest_fuzzer import MAX_FUZZ_BUDGET

    return budget > MAX_FUZZ_BUDGET


def _fuzz_budget_below_floor(budget: int) -> bool:
    """Phase 266 D-12: True if *budget* is below the floor of 1.

    A budget of 0 or less sends no requests, so the fuzz phase would report
    nothing and read as a clean API. Reject, never clamp; the caller exits 2
    with FUZZ-003.
    """
    return budget < 1


def _stdin_is_tty() -> bool:
    """True only when stdin exists and is a terminal (251 review WR-06).

    CPython sets ``sys.stdin`` to None when fd 0 is closed (``quirk <&-``),
    under pythonw and in windowed frozen builds; a replaced stream may lack
    ``isatty`` or raise on a closed file. All of those count as no terminal.
    """
    stream = sys.stdin
    if stream is None:
        return False
    try:
        return bool(stream.isatty())
    except (AttributeError, ValueError, OSError):
        return False


def _fuzz_requires_interactive_refusal(is_tty: bool | None = None) -> bool:
    """Phase 172 D-01: True if ``--fuzz`` must be refused because stdin is not
    a TTY.

    Mirrors ``quirk.scanner.rest_fuzzer.confirm_fuzz_gate``'s own
    ``is_tty: bool | None = None`` injectable-override signature so this
    predicate is unit-testable without a real pty.
    """
    if is_tty is None:
        is_tty = _stdin_is_tty()
    return not is_tty


_BARE_TTY_PREAMBLE = (
    "No command given, so starting the dashboard. "
    "For the guided terminal setup, run: quirk wizard"
)
_BARE_NON_TTY_USAGE = (
    "usage: quirk [command] [options]\n"
    "\n"
    "No command given and no terminal attached, so nothing was run.\n"
    "\n"
    "  quirk serve               start the web dashboard\n"
    "  quirk wizard              guided scan setup in the terminal (needs a terminal)\n"
    "  quirk --config FILE       run a scan from a config file\n"
    "  quirk --help              list every command and option"
)
# 251 review WR-08: options but no --config, and no terminal for the wizard.
_FLAGS_NON_TTY_USAGE = _BARE_NON_TTY_USAGE.replace(
    "No command given and no terminal attached, so nothing was run.",
    "No --config given and no terminal attached, so nothing was run.",
)
_WIZARD_DESCRIPTION = "Guided scan setup in the terminal (what bare quirk used to run)"
_WIZARD_NON_TTY = (
    "quirk wizard needs a terminal. Use quirk --config FILE to run a scan "
    "without one."
)
_HELP_EPILOG = (
    "Run quirk with no arguments to open the dashboard. "
    "Use quirk wizard for the guided terminal setup."
)


def _bare_quirk_is_tty(is_tty: bool | None = None) -> bool:
    """Phase 251 D-08/D-10: True when stdin is a terminal (injectable for tests)."""
    if is_tty is None:
        is_tty = _stdin_is_tty()
    return bool(is_tty)


def _build_serve_parser() -> argparse.ArgumentParser:
    """The ``quirk serve`` argument parser (shared with bare ``quirk``)."""
    serve_parser = argparse.ArgumentParser(
        prog="quirk serve",
        description="Start the QU.I.R.K. web dashboard",
        allow_abbrev=False,
    )
    serve_parser.add_argument(
        "--port",
        type=int,
        default=8512,
        help="Port to serve on (default: 8512)",
    )
    serve_parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host to bind (default: 127.0.0.1)",
    )
    serve_parser.add_argument(
        "--no-open",
        action="store_true",
        default=False,
        help="Do not automatically open the browser",
    )
    serve_parser.add_argument(
        "--insecure",
        action="store_true",
        default=False,
        help=(
            "Allow binding a network-reachable interface with no API token "
            "configured (QUIRK_API_TOKEN or security.api_token). Off by default; "
            "without it the server refuses such a bind (exit code 2) so a public "
            "console cannot be left auth-disabled by accident. Use only on "
            "trusted, firewalled segments."
        ),
    )
    return serve_parser


def _run_serve(serve_args) -> None:
    """Print the banner and start the dashboard server."""
    print_banner(__version__, quiet=False)
    from quirk.dashboard.server import serve as _serve

    _serve(
        port=serve_args.port,
        host=serve_args.host,
        no_open=serve_args.no_open,
        insecure=serve_args.insecure,
    )


def _handle_list_resumable(args) -> None:
    """Phase 67 RESUME-01: print rich table of incomplete scan runs.

    A scan run is "resumable" if it has scan_checkpoints rows but does NOT
    have a 'reports' stage with status='completed'. Joins scan_jobs to
    recover the original target if available; when no ScanJob row exists
    (Phase 171 RESUME-06, D-02), falls back to a summary derived from that
    scan_run_id's CryptoEndpoint rows, or an honest placeholder if none exist.

    Output columns: Scan ID | Last Stage | Status | Age | Target
    Age > 72h: row highlighted yellow.
    Empty result: plain text 'No resumable scans found.'
    """
    from rich.table import Table
    from rich.console import Console
    from quirk.models import ScanCheckpoint, ScanJob
    from quirk.db import get_session, init_db
    from datetime import datetime, timezone

    try:
        db_path = getattr(args, "db_path", None) or _resolve_db_path(args)
    except Exception as exc:
        # Phase 244 D-03a: the resolver now raises on an unloadable --config
        # or several legacy DBs; report it instead of a traceback.
        # 244-REVIEW WR-06 (D-04): exit non-zero, like db migrate; the caller
        # exits 0 after a normal return, which read as success with no table.
        print(_db_resolution_error(exc, args), file=sys.stderr)
        sys.exit(2)
    if not db_path:
        print(format_error("INSTALL-003"), file=sys.stderr)
        sys.exit(2)

    try:
        init_db(db_path)
    except Exception:
        print(format_error("INSTALL-003"), file=sys.stderr)
        sys.exit(2)

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    STALE_HOURS = 72

    try:
        with get_session(db_path) as db:
            # Find scan_run_ids with checkpoints but no completed 'reports' stage
            all_run_ids = [r[0] for r in db.query(ScanCheckpoint.scan_run_id).distinct().all()]
            # scan_run_ids with a completed reports stage
            completed_ids = {
                r[0] for r in db.query(ScanCheckpoint.scan_run_id)
                .filter(ScanCheckpoint.stage == "reports", ScanCheckpoint.status == "completed")
                .all()
            }
            resumable_ids = [rid for rid in all_run_ids if rid not in completed_ids]

            if not resumable_ids:
                print("No resumable scans found.")
                return

            # Build table rows
            table = Table(title="Resumable Scans", show_header=True, header_style="bold")
            table.add_column("Scan ID", style="cyan", no_wrap=True)
            table.add_column("Last Stage", style="white")
            table.add_column("Status", style="white")
            table.add_column("Age", style="white")
            table.add_column("Target", style="dim")

            for run_id in sorted(resumable_ids, reverse=True):
                # Last checkpoint for this run
                last_cp = (
                    db.query(ScanCheckpoint)
                    .filter(ScanCheckpoint.scan_run_id == run_id)
                    .order_by(ScanCheckpoint.checkpoint_id.desc())
                    .first()
                )
                if last_cp is None:
                    continue

                # Age calculation
                completed_at = last_cp.completed_at  # tz-naive UTC
                if completed_at:
                    diff = now - completed_at
                    total_hours = int(diff.total_seconds() // 3600)
                    mins = int((diff.total_seconds() % 3600) // 60)
                    if total_hours >= 24:
                        age_str = f"{total_hours // 24}d {total_hours % 24}h"
                    else:
                        age_str = f"{total_hours}h {mins}m"
                else:
                    age_str = "unknown"
                    total_hours = 0

                # Target from scan_jobs (best-effort)
                job_row = (
                    db.query(ScanJob)
                    .filter(ScanJob.scan_run_id == run_id)
                    .first()
                )
                target_str = _resolve_target_for_row(db, run_id, job_row)

                row_style = "yellow" if total_hours >= STALE_HOURS else ""
                table.add_row(
                    run_id,
                    last_cp.stage,
                    last_cp.status,
                    age_str,
                    target_str,
                    style=row_style,
                )

            Console().print(table)

    except Exception as exc:
        print(f"[error] list-resumable failed: {exc}", file=sys.stderr)


def _stage_completed(completed_stages: set, stage: str) -> bool:
    """Phase 67 RESUME-01: True if this stage was completed in a prior run."""
    return stage in completed_stages


def _batch_stage_completed(completed_stages: set, prefix: str, batch_num: int) -> bool:
    """Phase 163 D-01: True if {prefix}:batch-{batch_num} was completed in a prior run."""
    return f"{prefix}:batch-{batch_num}" in completed_stages


def _resume_already_complete_message(completed_stages: set, reports_completed_at, scan_run_id: str) -> Optional[str]:
    """Phase 171 RESUME-05 (D-01, locked): resume short-circuit for a scan
    whose "reports" stage checkpoint is already completed.

    Returns None if "reports" is not in completed_stages (scan still in
    progress — normal resume proceeds unaffected). Otherwise returns the D-01
    message naming the scan and its finish time, so the caller can print it
    and exit 0 BEFORE any stage work (discovery/inventory/reports checkpoint
    writes) runs. `reports_completed_at` may be None (defensive only —
    ScanCheckpoint.completed_at is non-nullable, so a real "reports"/"completed"
    row always has a value); falls back to "unknown time" rather than raising.
    """
    if "reports" not in completed_stages:
        return None
    finished = reports_completed_at.isoformat() if reports_completed_at else "unknown time"
    return f"Scan {scan_run_id} is already complete (finished {finished}); nothing to resume."


def _process_gcs_storage_encryption(gcp_endpoints: list, logger=None) -> list:
    """Read gcs_scan_json from the GCS-SUMMARY sentinel produced by Phase 26 (STOR-03).

    STOR-03 invariant: this function makes ZERO new GCS API calls. Phase 26 already wrote
    per-bucket CryptoEndpoint rows into gcp_endpoints; this helper only consumes the
    sentinel's gcs_scan_json blob to confirm the data hand-off works. No new endpoints are
    created here — the per-bucket rows are already present.

    Returns [] always. Future phases may extend this to derive additional findings from the
    sentinel JSON without making new API calls.
    """
    import json as _json
    sentinel = next(
        (ep for ep in (gcp_endpoints or []) if getattr(ep, "cert_pubkey_alg", "") == "GCS-SUMMARY"),
        None,
    )
    if sentinel is None:
        return []
    raw = getattr(sentinel, "gcs_scan_json", None)
    if not raw:
        return []
    try:
        _json.loads(raw)  # validate JSON (informational; result not used)
    except (ValueError, TypeError):
        return []
    # STOR-03 satisfied: Phase 26's per-bucket rows already in gcp_endpoints; no API call here.
    return []


def main():
    # --- init subcommand: intercept before scan argparse ---
    import sys as _sys
    if len(_sys.argv) > 1 and _sys.argv[1] == "init":
        init_parser = argparse.ArgumentParser(
            prog="quirk init",
            description="Generate a starter config.yaml",
            allow_abbrev=False,
        )
        init_parser.add_argument(
            "--output",
            default="config.yaml",
            help="Output path for generated config.yaml (default: ./config.yaml)",
        )
        init_args = init_parser.parse_args(_sys.argv[2:])
        from quirk.cli.init_cmd import run_init
        run_init(init_args.output)
        return

    # --- serve subcommand: intercept before scan argparse to avoid conflicts ---
    if len(_sys.argv) > 1 and _sys.argv[1] == "serve":
        _run_serve(_build_serve_parser().parse_args(_sys.argv[2:]))
        return

    # --- bare `quirk` (Phase 251 D-08/D-10): dashboard on a TTY, usage otherwise ---
    if len(_sys.argv) == 1:
        if not _bare_quirk_is_tty():
            print(_BARE_NON_TTY_USAGE, file=_sys.stderr)
            _sys.exit(2)
        print(_BARE_TTY_PREAMBLE)
        import importlib.util as _ilu

        # 251 review IN-04: uvicorn alone is not the extra; fastapi missing
        # would otherwise fail later with an ASGI import error.
        if any(_ilu.find_spec(_mod) is None for _mod in ("uvicorn", "fastapi")):
            print(format_error("INSTALL-002"), file=_sys.stderr)
            print(
                "Or run quirk wizard for the guided terminal setup.",
                file=_sys.stderr,
            )
            _sys.exit(1)
        _run_serve(_build_serve_parser().parse_args([]))
        return

    # --- wizard subcommand (Phase 251 D-09): the guided terminal setup ---
    wizard_mode = False
    wizard_argv: list = []
    if len(_sys.argv) > 1 and _sys.argv[1] == "wizard":
        wizard_mode = True
        wizard_argv = list(_sys.argv[2:])

    # --- compliance subcommand: intercept before scan argparse (Phase 49 D-05) ---
    if len(_sys.argv) > 1 and _sys.argv[1] == "compliance":
        comp_parser = argparse.ArgumentParser(
            prog="quirk compliance",
            description="Inspect QUIRK's compliance mapping data (PCI-DSS / HIPAA / FIPS 140-3)",
            allow_abbrev=False,
        )
        comp_sub = comp_parser.add_subparsers(dest="action", required=True)
        status_parser = comp_sub.add_parser(
            "status",
            help="Print per-framework version, last_verified date, and source URL",
            allow_abbrev=False,
        )
        status_parser.add_argument(
            "--format",
            choices=["text", "json"],
            default="text",
            help="Output format (default: text)",
        )
        # --- Phase 81 CMVP-03/05: compliance cmvp refresh|status ---
        cmvp_parser = comp_sub.add_parser(
            "cmvp",
            help="Inspect / refresh CMVP attestation cache",
            allow_abbrev=False,
        )
        cmvp_sub = cmvp_parser.add_subparsers(dest="cmvp_action", required=True)
        cmvp_refresh = cmvp_sub.add_parser(
            "refresh",
            help="Refresh CMVP cache from NIST",
            allow_abbrev=False,
        )
        cmvp_refresh.add_argument(
            "--dry-run",
            action="store_true",
            help="Preview changes without writing the cache",
        )
        cmvp_status = cmvp_sub.add_parser(
            "status",
            help="Print CMVP cache freshness",
            allow_abbrev=False,
        )
        cmvp_status.add_argument(
            "--format", choices=["text", "json"], default="text"
        )
        comp_args = comp_parser.parse_args(_sys.argv[2:])
        if comp_args.action == "status":
            from quirk.compliance import status_report
            status_report(format=comp_args.format)
            return
        if comp_args.action == "cmvp":
            from quirk.cli.cmvp_cmd import run_cmvp
            run_cmvp(comp_args)
            return
        return

    # --- doctor subcommand: intercept before scan argparse (Phase 52 DOCS-05 / D-10, Phase 231 QRAMM-20) ---
    if len(_sys.argv) > 1 and _sys.argv[1] == "doctor":
        doctor_parser = argparse.ArgumentParser(
            prog="quirk doctor",
            description=(
                "Pre-engagement health check: Python, scanner binaries, "
                "compliance freshness, QRAMM module, database, config, "
                "network and dashboard checks"
            ),
            allow_abbrev=False,
        )
        # Parse BEFORE the lazy import so --help runs no check (T-231-03).
        doctor_parser.parse_args(_sys.argv[2:])
        from quirk.cli.doctor_cmd import run_doctor
        run_doctor()
        return

    # --- schedule subcommand: intercept before scan argparse (Phase 63 SCHED-01) ---
    if len(_sys.argv) > 1 and _sys.argv[1] == "schedule":
        from quirk.cli.schedule_cmd import run_schedule
        run_schedule(_sys.argv[2:])
        return

    # --- scheduler subcommand: intercept before scan argparse (Phase 63 SCHED-02) ---
    if len(_sys.argv) > 1 and _sys.argv[1] == "scheduler":
        from quirk.cli.scheduler_cmd import run_scheduler
        run_scheduler(_sys.argv[2:])
        return

    # --- qramm subcommand: intercept before scan argparse (Phase 55 QRAMM-07, Phase 231 QRAMM-20) ---
    if len(_sys.argv) > 1 and _sys.argv[1] == "qramm":
        qramm_parser = argparse.ArgumentParser(
            prog="quirk qramm",
            description="QRAMM assessment model utilities",
            allow_abbrev=False,
        )
        qramm_sub = qramm_parser.add_subparsers(dest="action", required=True)
        qramm_sub.add_parser(
            "status",
            help=(
                "Print the QRAMM model version, last_verified date and "
                "freshness (exit 1 when stale)"
            ),
            allow_abbrev=False,
        )
        qramm_args = qramm_parser.parse_args(_sys.argv[2:])
        if qramm_args.action == "status":
            from quirk.cli.qramm_cmd import run_qramm_status
            run_qramm_status()
        return

    # --- cve subcommand: intercept before scan argparse (Phase 142 CVE-02, Phase 231 QRAMM-20) ---
    if len(_sys.argv) > 1 and _sys.argv[1] == "cve":
        cve_parser = argparse.ArgumentParser(
            prog="quirk cve",
            description="Firmware CVE correlation catalog utilities",
            allow_abbrev=False,
        )
        cve_sub = cve_parser.add_subparsers(dest="action", required=True)
        cve_status = cve_sub.add_parser(
            "status",
            help=(
                "Print the CVE catalog's last_verified date and freshness "
                "(exit 1 when stale)"
            ),
            allow_abbrev=False,
        )
        cve_status.add_argument(
            "--format",
            choices=["text", "json"],
            default="text",
            help="Output format (default: text)",
        )
        cve_args = cve_parser.parse_args(_sys.argv[2:])
        if cve_args.action == "status":
            from quirk.cli.cve_cmd import run_cve_status
            run_cve_status(fmt=cve_args.format)
        return

    # --- analyze-token subcommand: intercept before scan argparse (Phase 94 TOKEN-01) ---
    if len(_sys.argv) > 1 and _sys.argv[1] == "analyze-token":
        from quirk.cli.analyze_token_cmd import run_analyze_token
        run_analyze_token(_sys.argv[2:])
        return

    # --- token subcommand: intercept before scan argparse (Phase 102 AUTH-01) ---
    if len(_sys.argv) > 1 and _sys.argv[1] == "token":
        from quirk.cli.token_cmd import run_token
        run_token(_sys.argv[2:])
        return

    # --- export subcommand: intercept before scan argparse (Phase 103 SIEM-01/02) ---
    if len(_sys.argv) > 1 and _sys.argv[1] == "export":
        from quirk.cli.export_cmd import run_export
        run_export(_sys.argv[2:])
        return

    # --- ticket subcommand: intercept before scan argparse (Phase 104 TICKET-01) ---
    if len(_sys.argv) > 1 and _sys.argv[1] == "ticket":
        from quirk.cli.ticket_cmd import run_ticket
        run_ticket(_sys.argv[2:])
        return

    # --- sensor subcommand: intercept before scan argparse (Phase 108 SENSOR-01/02/03/04) ---
    if len(_sys.argv) > 1 and _sys.argv[1] == "sensor":
        from quirk.cli.sensor_cmd import run_sensor
        run_sensor(_sys.argv[2:])
        return

    # --- console subcommand: intercept before scan argparse (Phase 108 SENSOR-04) ---
    if len(_sys.argv) > 1 and _sys.argv[1] == "console":
        from quirk.cli.console_cmd import run_console
        run_console(_sys.argv[2:])
        return

    # --- errors subcommand: intercept before scan argparse (Phase 68 UX-01) ---
    if len(_sys.argv) > 1 and _sys.argv[1] == "errors":
        from quirk.cli.errors_cmd import run_errors
        run_errors(_sys.argv[2:])
        return

    # --- report subcommand: intercept before scan argparse (Phase 200 / RPT-04) ---
    if len(_sys.argv) > 1 and _sys.argv[1] == "report":
        from quirk.cli.report_cmd import run_report
        run_report(_sys.argv[2:])
        return

    # --- db subcommand: intercept before scan argparse (Phase 85-01 LAUNCH-04) ---
    if len(_sys.argv) > 1 and _sys.argv[1] == "db":
        db_parser = argparse.ArgumentParser(
            prog="quirk db",
            description="Database maintenance subcommands",
            allow_abbrev=False,
        )
        db_sub = db_parser.add_subparsers(dest="action", required=True)
        migrate_parser = db_sub.add_parser(
            "migrate",
            help="Additive-only schema migration: brings an existing quirk.db current",
            description=(
                "Idempotent, additive-only schema migration. Reports each "
                "additive column as 'added' or 'already-present'. Never drops, "
                "renames, or retypes columns. Exits 0 on success."
            ),
            allow_abbrev=False,
        )
        migrate_parser.add_argument(
            "--db",
            dest="db_path",
            default=None,
            help=(
                "Path to quirk.db. Defaults to cfg.output.db_path from --config "
                "if provided, otherwise QUIRK_DB_PATH, otherwise "
                "./quirk-output/quirk.db (or a single legacy ./quirk.db / "
                "./output/quirk.db). A path that does not exist is refused."
            ),
        )
        migrate_parser.add_argument(
            "--config",
            default=None,
            help="Path to quirk.yaml (used to resolve --db default).",
        )
        migrate_parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report what would be added without writing.",
        )
        db_args = db_parser.parse_args(_sys.argv[2:])
        if db_args.action == "migrate":
            from quirk.db import get_engine, run_additive_migration

            # Phase 244 D-01/D-04: the dashboard's resolver; an unloadable
            # --config or several legacy DBs exit non-zero, never a fallback.
            try:
                db_path = _resolve_db_path(db_args)
            except Exception as exc:
                print(_db_resolution_error(exc, db_args), file=_sys.stderr)
                _sys.exit(2)
            # Phase 244 D-02/D-02a: migrate an existing database only; never
            # create a fresh empty one in the wrong place.
            if not os.path.exists(db_path):
                print(
                    f"error: no database at {db_path}; a database is created "
                    "by the first scan or by starting quirk serve. Pass --db "
                    "or set QUIRK_DB_PATH to migrate an existing one.",
                    file=_sys.stderr,
                )
                _sys.exit(2)
            engine = get_engine(db_path)
            # Phase 244 D-03: build the report BEFORE init_db, which adds
            # the same columns itself and would leave "0 added" behind.
            results = run_additive_migration(engine, dry_run=True)
            if not db_args.dry_run:
                # init_db is idempotent and only adds (never destroys).
                init_db(db_path)
                after = run_additive_migration(engine, dry_run=True)
                pending = [
                    f"{r.table}.{r.column}" for r in after
                    if r.status != "already-present"
                ]
                if pending:
                    print(
                        "error: migration left columns missing: "
                        + ", ".join(pending),
                        file=_sys.stderr,
                    )
                    _sys.exit(1)
            for r in results:
                print(f"{r.table}.{r.column}: {r.status}")
            added = sum(1 for r in results if r.status == "added")
            present = sum(1 for r in results if r.status == "already-present")
            footer = f"Summary: {added} added, {present} already-present, {len(results)} total"
            if db_args.dry_run:
                footer += " (dry-run; no changes written)"
            print(footer)
            return

    if wizard_mode:
        parser = argparse.ArgumentParser(
            prog="quirk wizard",
            description=_WIZARD_DESCRIPTION,
            allow_abbrev=False,
        )
    else:
        parser = argparse.ArgumentParser(
            description="QU.I.R.K. -- Quantum Infrastructure Readiness Kit",
            epilog=_HELP_EPILOG,
            allow_abbrev=False,
        )
    parser.add_argument("--version", action="version", version=f"QU.I.R.K. v{__version__}")
    parser.add_argument("--quiet", action="store_true", default=False, help="Suppress banner and decorative output")
    parser.add_argument("--config", help="Path to config.yaml (skip prompts)")
    parser.add_argument(
        "--targets-file",
        help=(
            "Path to a file of targets (one per line, '#' comments). "
            "Replaces targets.fqdns and targets.cidrs from the config (does not merge); "
            "targets.include_ips, targets.exclude_ips and connector target lists are kept."
        ),
    )  # D-03
    parser.add_argument("--verbose", action="store_true", help="Verbose output during scan")
    parser.add_argument("--progress", action="store_true", help="Show progress bars during scan")

    parser.add_argument("--discovery", choices=["builtin", "nmap"], default=None,
                        help="Discovery mode: builtin fingerprinting or nmap pre-scan")
    parser.add_argument("--nmap-path", default="nmap", help="Path to nmap executable (default: nmap)")
    parser.add_argument(
        "--nmap-timeout", type=int, default=1800,
        help=(
            "Deprecated, currently has no effect. Phase 146 DISC-05: nmap "
            "discovery always runs through the chunked batch loop, whose "
            "per-batch timeout budget is derived from batch size via "
            "discovery_timeout_for_batch() (min(300, 30 + 0.26 * batch_size) "
            "seconds); there is no remaining code path that reads this flag."
        ),
    )
    parser.add_argument("--nmap-extra-args", default="", help='Extra nmap args (quoted), e.g. "-sS" if admin')

    # v3.7: profiles + caching + safety
    parser.add_argument("--profile", choices=["quick", "standard", "deep"], default="standard", help="Scan profile")
    parser.add_argument("--score-profile",
        choices=["lenient", "balanced", "strict"],
        default=None,
        help=(
            "Scoring calibration profile (lenient|balanced|strict). Overrides the "
            "config's intelligence.profile, which defaults to balanced. Does NOT "
            "affect scan behavior."
        ),)
    parser.add_argument("--report-profile",
        dest="report_profile",
        default=None,
        help=(
            "Named REPORT branding/template profile to apply (see `quirk report profile "
            "list`). Distinct from --profile (the SCAN profile: quick/standard/deep) and "
            "--score-profile (the scoring calibration: lenient/balanced/strict) — this flag "
            "only fills unset report.branding.*/report.template_dir values and does NOT "
            "affect scan behavior or scoring."
        ),)
    parser.add_argument("--safe-mode", action="store_true", help="Reduce concurrency and increase timeouts")
    parser.add_argument("--rate-limit", type=float, default=0.0, help="Targets/sec limiter (0 = off)")
    parser.add_argument(
        "--check-in", action="store_true", dest="check_in",
        help=(
            "Lightweight check-in re-probe of already-known hardware devices "
            "only. Skips network discovery, all non-hardware scanner phases, "
            "scoring, and report generation. Phase 159 HWLC-13."
        ),
    )

    parser.add_argument("--cache", action="store_true", help="Enable cache for discovery/fingerprint (recommended)")
    parser.add_argument("--cache-ttl-hours", type=int, default=24, help="Cache TTL in hours")
    parser.add_argument(
        "--resume", action="store_true",
        help=(
            "Reuse the discovery and fingerprint cache if it is still valid; the "
            "cache is read only when --cache is also set."
        ),
    )
    parser.add_argument("--force-discovery", action="store_true", help="Ignore discovery cache and re-run")

    # Phase 67 RESUME-01: checkpoint resume flags
    parser.add_argument(
        "--resume-scan-id",
        default=None,
        metavar="SCAN_RUN_ID",
        help="Resume an interrupted scan from its last completed stage. "
             "Use --list-resumable to find valid SCAN_RUN_IDs.",
    )
    parser.add_argument(
        "--list-resumable",
        action="store_true",
        default=False,
        help="List interrupted scans that can be resumed with --resume-scan-id.",
    )

    # Phase 33 / D-01: cloud broker target flags (repeatable)
    parser.add_argument(
        "--azure-servicebus-namespace",
        action="append", default=[], dest="azure_servicebus_namespaces",
        help="Azure Service Bus namespace to probe (repeatable). Phase 33 / D-01.",
    )
    parser.add_argument(
        "--aws-sqs-region",
        action="append", default=[], dest="aws_sqs_regions",
        help="AWS SQS region to probe (repeatable). Phase 33 / D-01.",
    )

    # Phase 57 / D-04: security hardening opt-outs.
    # These flags can only flip cfg.security.* False -> True; an absent flag
    # never overrides a True value loaded from YAML.
    parser.add_argument(
        "--allow-internal-targets",
        action="store_true", default=False,
        help=(
            "Let the JWT/JWKS, OpenAPI spec URL, SAML metadata and REST-fuzzer "
            "fetches reach RFC1918 and loopback IPs. Link-local and cloud metadata "
            "addresses (such as 169.254.169.254 and fd00:ec2::254) are still "
            "refused. Broker probes never read this flag. Only the SAML scanner "
            "emits a HIGH advisory, one per internal target. Phase 57 / CR-04."
        ),
    )
    parser.add_argument(
        "--allow-cleartext-broker-probe",
        action="store_true", default=False,
        help=(
            "Permit broker management API probes over HTTP (no TLS) and Redis "
            "ssl_cert_reqs=none. Emits one HIGH advisory per RabbitMQ host "
            "scanned; Redis targets get none. Phase 57 / CR-06."
        ),
    )
    parser.add_argument(
        "--allow-insecure-jwks",
        action="store_true", default=False,
        help=(
            "Disable TLS certificate verification for JWKS fetches. Each JWKS URL "
            "fetched this way appears as one HIGH finding, counted in the findings "
            "totals but not in the readiness score. Phase 57 / CR-01."
        ),
    )
    parser.add_argument(
        "--job-id",
        default=None,
        help="Dashboard job ID for progress reporting (Phase 65). No-op if absent.",
    )
    parser.add_argument(
        "--db-path",
        default=None,
        help=(
            "SQLite path for dashboard job-progress writes (Phase 65). Progress is "
            "written only when --job-id is also set; nothing checks that the two "
            "are given together. When set, stage checkpoints for --resume-scan-id "
            "are written here instead of output.db_path, and --resume-scan-id reads "
            "them from here, so pass the same --db-path to resume. Per-batch "
            "discovery checkpoints are written only when it is set."
        ),
    )

    # Phase 93 / AUTH-01: authenticated scan flags.
    # SECURITY MODEL — never pass secrets directly on the command line (avoids argv/ps/history leakage).
    # Instead, pass a REFERENCE to the secret:
    #   Bare flag (no value):  triggers an interactive getpass prompt (recommended)
    #   ENVVAR_NAME:           reads the named env var and deletes it (prevents subprocess inheritance)
    #   @/path/to/file:        reads the first line of the file (path-traversal guard applied)
    #
    # Only one --auth-* flag may be active per run (first provided wins).
    _auth_group = parser.add_argument_group(
        "Authenticated scanning (Phase 93 / AUTH-01)",
        description=(
            "Attach credentials to JWT/API scanner requests. "
            "Always supply a REFERENCE (env var name / @file / bare flag for prompt) "
            "— never the secret value itself (avoids argv/ps/history leakage). "
            "Credentials are ephemeral: buffer is zeroed in a finally block covering "
            "the full scan body. Authenticated scans cannot be scheduled (QRK-SCHED-AUTH-001)."
        ),
    )
    _auth_group.add_argument(
        "--auth-bearer",
        dest="auth_bearer",
        nargs="?",
        const="PROMPT",
        default=None,
        metavar="REF",
        help=(
            "Bearer token for JWT/API scanner. "
            "Bare flag triggers getpass prompt; or supply ENVVAR_NAME or @/path/to/token."
        ),
    )
    _auth_group.add_argument(
        "--auth-api-key",
        dest="auth_api_key",
        nargs="?",
        const="PROMPT",
        default=None,
        metavar="REF",
        help=(
            "API key sent as X-Api-Key header. "
            "Bare flag triggers getpass prompt; or supply ENVVAR_NAME or @/path/to/key."
        ),
    )
    _auth_group.add_argument(
        "--auth-api-key-query",
        dest="auth_api_key_query",
        nargs="?",
        const="PROMPT",
        default=None,
        metavar="REF",
        help=(
            "API key appended to the JWKS/endpoint fetch URL as a query parameter "
            "(default param name: api_key). Never sent as a header (D-03). "
            "Bare flag triggers getpass prompt; or supply ENVVAR_NAME or @/path/to/key."
        ),
    )
    _auth_group.add_argument(
        "--auth-basic",
        dest="auth_basic",
        nargs="?",
        const="PROMPT",
        default=None,
        metavar="REF",
        help=(
            "HTTP Basic credentials as user:password (QUIRK base64-encodes them; do not pre-encode); "
            "a value with no colon is rejected. "
            "Bare flag triggers getpass prompt; or supply ENVVAR_NAME or @/path/to/creds."
        ),
    )

    # Phase 94 SPEC-01/02: OpenAPI spec source flag (local file path or scope-gated URL)
    parser.add_argument(
        "--openapi-spec",
        dest="openapi_spec",
        default=None,
        metavar="FILE_OR_URL",
        help=(
            "Path to a local OpenAPI/Swagger spec file, or an HTTP(S) URL within the "
            "configured scan targets (SPEC-02 scope gate enforced before any fetch). "
            "Emits OpenAPI CryptoEndpoint rows for security schemes, plaintext servers, "
            "and unauthenticated endpoints. Phase 94 SPEC-01/02/03."
        ),
    )
    # Phase 95 CSIGN-01: code-signing certificate inventory flag
    parser.add_argument(
        "--inventory-code-signing",
        dest="inventory_code_signing",
        action="store_true",
        default=False,
        help=(
            "Inventory code-signing certificates from LDAP userCertificate attributes "
            "and TLS endpoint EKU checks (CSIGN-01). Requires codesign_targets in "
            "connectors config for LDAP discovery."
        ),
    )

    # Phase 96 FUZZ-01/02/03/04: active REST crypto-posture fuzzing flags
    parser.add_argument(
        "--fuzz",
        dest="fuzz",
        action="store_true",
        default=False,
        help=(
            "Enable active REST crypto-posture fuzzing of the endpoints in the OpenAPI "
            "spec named by scan.openapi_spec_path, a local file or an in-scope URL "
            "(FUZZ-01); --openapi-spec overrides that config value, and with no spec "
            "the fuzz phase is skipped. Presents an interactive CONFIRM gate "
            "before any request is sent; hard-aborts in non-TTY/CI environments (FUZZ-03). "
            "Schemathesis [api] extra must be installed."
        ),
    )
    parser.add_argument(
        "--fuzz-jwt-alg-confusion",
        dest="fuzz_jwt_alg_confusion",
        action="store_true",
        default=False,
        help=(
            "Enable JWT RS256→HS256 alg-confusion probe during REST fuzzing (FUZZ-04). "
            "Requires --fuzz, and runs only when --auth-bearer supplies a token whose "
            "declared alg is RS256. Forges a HS256 token using the target's RS256 "
            "public key and reports CRITICAL if the server accepts the forged token "
            "and refuses a bad-signature control token."
        ),
    )
    parser.add_argument(
        "--fuzz-budget",
        dest="fuzz_budget",
        type=int,
        default=50,
        metavar="N",
        help=(
            "Maximum number of HTTP requests dispatched during REST fuzzing "
            "(FUZZ-02). Default: 50. Must be between 1 and 500; both limits are "
            "checked only when --fuzz is set."
        ),
    )

    # Phase 133 SNMP-01/D-04: opt-in SNMP hardware fingerprinting flag.
    # Requires 'quirk-scanner[hw]' extras (pysnmp). Off by default — no behavior change for
    # existing scans. Advisory import guard in snmp_scanner.py catches missing pysnmp.
    parser.add_argument(
        "--enable-snmp",
        dest="enable_snmp",
        action="store_true",
        default=False,
        help=(
            "Enable SNMP hardware fingerprinting (Phase 133 SNMP-01). "
            "Probes discovered hosts on UDP/161 using SNMP v2c to collect "
            "sysDescr/sysName/sysObjectID. Requires 'quirk-scanner[hw]' extras."
        ),
    )

    # Phase 141 OTICS-01/02/D-07: opt-in OT/ICS fingerprinting flags. These probe a
    # MATERIALLY DIFFERENT risk class than IT/network scanning — PLCs, RTUs, and building
    # controllers are industry-documented to crash or enter fail-safe states from even
    # benign read-only Modbus/BACnet queries. Off by default. Requires 'quirk-scanner[hw]' extras
    # (pymodbus / bacpypes3). Strongly recommend written authorization from the OT network
    # owner before enabling on production OT networks.
    parser.add_argument(
        "--enable-modbus",
        dest="enable_modbus",
        action="store_true",
        default=False,
        help=(
            "Enable Modbus/TCP fingerprinting (Phase 141 OTICS-01). WARNING: Modbus/TCP "
            "targets PLCs and RTUs — a materially different risk class than IT scanning; "
            "industry-documented incidents include PLC/RTU crashes from benign read-only "
            "queries. Recommend written authorization before enabling on production OT "
            "networks. Probes port 502 with a single read-only Read Device Identification "
            "request. Requires 'quirk-scanner[hw]' extras."
        ),
    )
    parser.add_argument(
        "--enable-bacnet",
        dest="enable_bacnet",
        action="store_true",
        default=False,
        help=(
            "Enable BACnet/IP fingerprinting (Phase 141 OTICS-02). WARNING: BACnet/IP "
            "targets building automation controllers — a materially different risk class "
            "than IT scanning; industry-documented incidents include controller crashes "
            "from benign read-only queries. Recommend written authorization before "
            "enabling on production OT networks. Sends a directed-unicast Who-Is over "
            "the standard BACnet/IP UDP port and, to a device that answers, two "
            "ReadProperty requests (model name and firmware revision). Requires "
            "'quirk-scanner[hw]' extras."
        ),
    )

    if wizard_mode:
        # -h/--help exits 0 inside parse_args, before the TTY check (A-07).
        args = parser.parse_args(wizard_argv)
        if wizard_argv:
            parser.error("quirk wizard takes no options; use quirk --config FILE")
        if not _bare_quirk_is_tty():
            print(_WIZARD_NON_TTY, file=_sys.stderr)
            _sys.exit(2)
    else:
        args = parser.parse_args()

    # Phase 67 RESUME-01: --list-resumable exits after printing table
    if args.list_resumable:
        _handle_list_resumable(args)
        sys.exit(0)

    # Phase 65: populate module-level job report dict so _run_main_with_job_guard
    # can write mark_job_failed on uncaught exceptions after argparse completes.
    if args.job_id and args.db_path:
        _job_report["job_id"] = args.job_id
        _job_report["db_path"] = args.db_path

    # Phase 164 / D-09: fail fast on a missing --targets-file before the banner
    # and interactive wizard, instead of walking the user through the whole
    # wizard and only then crashing. Cheap stat() only; full validation (and
    # TARGET-002) still happens at the apply_targets_file_override call site.
    targets_file = getattr(args, "targets_file", None)
    if targets_file:
        if not os.path.exists(targets_file):
            print(format_error("TARGET-001"), file=sys.stderr)
            sys.exit(2)
        # Phase 164 code review WR-01/WR-02: os.path.exists() is True for a
        # directory and says nothing about readability, so both cases used to
        # sail past this guard and reach open(), raising IsADirectoryError /
        # PermissionError -- siblings of FileNotFoundError under OSError, which
        # neither except clause at the call site caught. Result was the raw
        # traceback this phase exists to eliminate (FIRSTRUN-02).
        if not os.path.isfile(targets_file) or not os.access(targets_file, os.R_OK):
            print(format_error("TARGET-003"), file=sys.stderr)
            sys.exit(2)

    # Phase 172 D-01/D-02 (and Phase 266 D-12, FUZZ-003 budget floor): --fuzz
    # safety refusals fire at argument-validation time, before any config
    # load, banner, or scan phase machinery runs.
    # This is structural (order-independent) and closes both the
    # gate-fired-but-exit-0 path and the out-of-scope-spec-URL silent-skip
    # path -- an argparse-time refusal does not depend on _run_fuzz_phase's
    # internal early-return ordering. confirm_fuzz_gate() and _resolve_budget()
    # in quirk/scanner/rest_fuzzer.py are unmodified and remain a second,
    # independent defence-in-depth layer.
    if getattr(args, "fuzz", False):
        # Budget checks FIRST (fail-fast, TTY-independent, per D-02's ordering):
        # the FUZZ-003 floor (Phase 266 D-12), then the FUZZ-002 ceiling.
        fuzz_budget = getattr(args, "fuzz_budget", 50)
        if _fuzz_budget_below_floor(fuzz_budget):
            print(
                f"{format_error('FUZZ-003')} (requested: {fuzz_budget})",
                file=sys.stderr,
            )
            sys.exit(2)
        if _fuzz_budget_exceeds_ceiling(fuzz_budget):
            # Phase 172 code review WR-01: append the caller-supplied value so
            # the operator sees both the ceiling and what they actually asked
            # for, rather than rewording the UAT-172-02 pass criterion to fit
            # a message that omitted it.
            print(
                f"{format_error('FUZZ-002')} (requested: {fuzz_budget})",
                file=sys.stderr,
            )
            sys.exit(2)
        # Non-TTY check SECOND.
        if _fuzz_requires_interactive_refusal():
            print(format_error("FUZZ-001"), file=sys.stderr)
            sys.exit(2)

    quiet = getattr(args, "quiet", False)
    print_banner(__version__, quiet=quiet)

    logger = Logger(verbose=args.verbose, use_tqdm=bool(args.progress))

    run_stats: Dict[str, Any] = {
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "timings_sec": {},
        "profile": args.profile,
        "score_profile": args.score_profile or "balanced",
        "discovery_mode": args.discovery,
        "cache_enabled": bool(args.cache),
        "safe_mode": bool(args.safe_mode),
        "rate_limit": args.rate_limit,
        "phase_records": _PhaseRecorder(),
    }

    used_config_file = False
    scan_profile = args.profile
    if args.config:
        logger.info(f"🧾 Loading config from: {args.config}")
        try:
            cfg = load_config(args.config)
        except (ValueError, OSError) as exc:
            print(str(exc), file=_sys.stderr)
            _sys.exit(1)
        except Exception as exc:
            import yaml as _yaml_cfg

            if not isinstance(exc, _yaml_cfg.YAMLError):
                raise
            print(str(exc), file=_sys.stderr)
            _sys.exit(1)
        used_config_file = True
    else:
        # 251 review WR-08: without --config the scan settings come from the
        # interactive wizard, which needs a terminal. With no TTY (CI, cron,
        # quirk --quiet </dev/null) refuse with usage + exit 2 instead of
        # silently running on wizard defaults (D-10's hazard, for every path).
        if not _bare_quirk_is_tty():
            print(_FLAGS_NON_TTY_USAGE, file=_sys.stderr)
            _sys.exit(2)
        cfg, scan_profile = interactive_config()

    # Apply profile defaults (v3.7)
    apply_profile(cfg, scan_profile, safe_mode=args.safe_mode)

    # Phase 200 / RPT-04: apply a named REPORT profile (branding/template
    # settings), distinct from the scan profile above. CLI --report-profile
    # wins over a config-declared report.profile for WHICH profile loads; a
    # ValueError here (bad name, malformed/traversal-smuggling profile file)
    # must abort the run before any scanning, not mid-report.
    report_profile_name = args.report_profile or getattr(
        getattr(cfg, "report", None), "profile", None
    )
    if report_profile_name:
        import yaml as _yaml

        from quirk.report_profiles import apply_report_profile
        try:
            apply_report_profile(cfg, report_profile_name)
        except (ValueError, OSError, _yaml.YAMLError) as exc:
            # Phase 200 review WR-01: load_profile propagates yaml.YAMLError
            # (malformed profile file) and OSError (unreadable file) in
            # addition to the coded ValueError — all three must abort with a
            # clean coded stderr line, never a raw traceback. ValueError
            # already carries its own QRK-CONFIG-004 message.
            if isinstance(exc, ValueError):
                print(str(exc), file=_sys.stderr)
            else:
                print(
                    f"{format_error('CONFIG-004')} "
                    f"(field='report.profile', value={report_profile_name!r}) — {exc}",
                    file=_sys.stderr,
                )
            _sys.exit(1)

    # Phase 33 / D-01: cloud broker target plumbing — CLI extends config-supplied lists
    if getattr(args, "azure_servicebus_namespaces", None):
        cfg.connectors.broker_azure_namespaces = (
            list(cfg.connectors.broker_azure_namespaces or []) + list(args.azure_servicebus_namespaces)
        )
    if getattr(args, "aws_sqs_regions", None):
        cfg.connectors.broker_sqs_regions = (
            list(cfg.connectors.broker_sqs_regions or []) + list(args.aws_sqs_regions)
        )

    # Phase 47 / D-03: --targets-file REPLACES cfg.targets.fqdns + cidrs (does NOT merge)
    if getattr(args, "targets_file", None):
        try:
            apply_targets_file_override(cfg, args.targets_file)  # D-03
        except FileNotFoundError:
            # Reachable if the file disappears between the early D-09 stat()
            # guard and here, or a nested @-file it references is missing.
            print(format_error("TARGET-001"), file=sys.stderr)
            sys.exit(2)
        except OSError:
            # WR-01/WR-02: IsADirectoryError, PermissionError, and any other
            # OSError open() can raise. FileNotFoundError is a subclass and is
            # handled above, so it never reaches this clause. Reachable if the
            # path's type or permissions change between the early D-09 guard
            # and here, or via a nested @-file that is unreadable.
            print(format_error("TARGET-003"), file=sys.stderr)
            sys.exit(2)
        except ValueError:
            # quirk.util.targets.TargetFileError subclasses ValueError, so
            # @-file path-traversal / blocked-prefix / size-cap / line-cap
            # rejections are routed here too — coded exit-2 TARGET-002
            # instead of a traceback, without registering dedicated codes
            # (Phase 164 CONTEXT.md Deferred Ideas).
            print(format_error("TARGET-002"), file=sys.stderr)
            sys.exit(2)

    # Phase 57 / D-04: CLI flags override YAML security block per-run (opt-in only, never opt-out).
    apply_security_cli_overrides(cfg, args)

    # Phase 143 / TAIL-02 / D-04: single chokepoint gate — raises ValueError before any
    # scan execution begins if a target is outside security.trusted_targets (empty = allow-all).
    from quirk.util.target_trust import enforce_trusted_targets
    try:
        enforce_trusted_targets(cfg)
    except ValueError as exc:
        # A refusal is an operator-facing result, not a crash: print the one refusal
        # text and exit 2. SystemExit skips _run_main_with_job_guard's `except
        # Exception`, so a dashboard-launched job row is marked failed here.
        print(safe_str(exc), file=sys.stderr)
        if getattr(args, "job_id", None) and getattr(args, "db_path", None):
            mark_job_failed(args.db_path, args.job_id, safe_str(exc))
        sys.exit(2)

    # Phase 133 SNMP-01/D-04: --enable-snmp CLI flag overrides config.
    # getattr guard for backwards compatibility with older config.yaml files
    # that pre-date the enable_snmp field.
    if getattr(args, "enable_snmp", False):
        cfg.connectors.enable_snmp = True

    # Phase 141 OTICS-01/02: --enable-modbus / --enable-bacnet CLI flags override config,
    # mirroring --enable-snmp's getattr guard for backwards compatibility with older
    # config.yaml files that pre-date these fields.
    if getattr(args, "enable_modbus", False):
        cfg.connectors.enable_modbus = True
    if getattr(args, "enable_bacnet", False):
        cfg.connectors.enable_bacnet = True

    # Phase 47 / D-09: reflect --discovery flag onto cfg.connectors.enable_nmap for
    # --config / CLI mode. In interactive mode the wizard already set enable_nmap via
    # interactive_config(); overwriting here would silently discard the user's y/N answer.
    # Phase 250 / D-05: YAML connectors.enable_nmap is honoured when --discovery is
    # not passed; an explicit --discovery wins in both directions.
    if used_config_file:
        if args.discovery is None:
            args.discovery = "nmap" if getattr(cfg.connectors, "enable_nmap", False) else "builtin"
        else:
            setattr(cfg.connectors, "enable_nmap", args.discovery == "nmap")  # D-09
    elif args.discovery is None:
        args.discovery = "nmap" if getattr(cfg.connectors, "enable_nmap", False) else "builtin"
    run_stats["discovery_mode"] = args.discovery

    # Phase 250 / D-06: fold --inventory-code-signing into the config before
    # the scope fingerprint is computed, so it sees the family enabled.
    if getattr(args, "inventory_code_signing", False):
        cfg.connectors.enable_codesign = True

    # Score profile (calibration) — independent from scan profile
    if getattr(args, "score_profile", None):
        if getattr(cfg, "intelligence", None) is None:
            try:
                from quirk.config import IntelligenceCfg
                cfg.intelligence = IntelligenceCfg()  # type: ignore[attr-defined]
            except Exception:
                pass
        if getattr(cfg, "intelligence", None) is not None:
            cfg.intelligence.profile = args.score_profile  # type: ignore[attr-defined]

    # Phase 94 SPEC-01/02: --openapi-spec CLI flag overrides cfg.scan.openapi_spec_path
    if getattr(args, "openapi_spec", None):
        if hasattr(cfg, "scan") and cfg.scan is not None:
            cfg.scan.openapi_spec_path = args.openapi_spec

    # Phase 93 / AUTH-01: build CredentialContext after config load + security overrides.
    # Lazy import prevents circular deps (D-14: credentials.py has zero scanner imports).
    # cred_ctx is built when either enable_authenticated_mode is set in config OR when
    # at least one --auth-* CLI flag is present.
    _any_auth_flag = any([
        getattr(args, "auth_bearer", None) is not None,
        getattr(args, "auth_api_key", None) is not None,
        getattr(args, "auth_api_key_query", None) is not None,
        getattr(args, "auth_basic", None) is not None,
    ])
    cred_ctx = None
    if cfg.connectors.enable_authenticated_mode or _any_auth_flag:
        from quirk.auth.credentials import CredentialContext
        cred_ctx = CredentialContext.from_cli(
            bearer=getattr(args, "auth_bearer", None),
            api_key=getattr(args, "auth_api_key", None),
            api_key_query=getattr(args, "auth_api_key_query", None),
            basic=getattr(args, "auth_basic", None),
        )
    # Phase 93 / AUTH-01: store cred_ctx in module-level _job_report so
    # _run_main_with_job_guard's finally block can zero the buffer on BaseException paths.
    _job_report["cred_ctx"] = cred_ctx

    init_db(cfg.output.db_path)

    # Phase 159 HWLC-13 / D-159-F: check-in short-circuit. Must run AFTER
    # init_db (the Plan 01 is_partial_scan migration must be applied) and
    # BEFORE the scan_run_id/--resume-scan-id checkpoint logic below —
    # everything past this point (checkpoints, discovery, all non-hardware
    # scanner phases, compute_readiness_score, report generation) is
    # deliberately skipped for a check-in run.
    if getattr(args, "check_in", False):
        sys.exit(run_check_in(cfg, args, logger))

    # Phase 65: scan_run_id is the started_utc timestamp (unique per scan invocation).
    # Used by mark_job_completed to associate the completed ScanJob with this scan run.
    scan_run_id: Optional[str] = run_stats["started_utc"]

    # Phase 67 RESUME-01: resume from checkpoint if --resume-scan-id provided
    _resume_scan_id = getattr(args, "resume_scan_id", None)
    _completed_stages: set = set()
    _resumed_endpoints: list = []

    if _resume_scan_id:
        # T-67-04-01: validate ISO timestamp format before using as DB filter value.
        # fromisoformat() raises ValueError on invalid input; caught below → start fresh.
        try:
            from datetime import datetime as _dt_validate
            _dt_validate.fromisoformat(_resume_scan_id)
        except ValueError:
            logger.error(f"--resume-scan-id '{_resume_scan_id}' is not a valid ISO timestamp. Starting fresh scan.")
            _resume_scan_id = None

    # Phase 237 D-14: every scan writes checkpoints, to --db-path when it is
    # set and otherwise to output.db_path, the DB a plain CLI/scheduled scan
    # writes endpoints to. Job rows stay on args.db_path: they live only in
    # the dashboard DB.
    # 273 WR-04: resolved BEFORE the resume read, so --resume-scan-id reads
    # checkpoints from the DB they were written to, the same one
    # --list-resumable lists (it reads args.db_path first too).
    _ckpt_db = args.db_path or cfg.output.db_path

    if _resume_scan_id:
        scan_run_id = _resume_scan_id  # override: use the original scan's run_id
        run_stats["started_utc"] = scan_run_id  # keep consistent

        try:
            with get_session(_ckpt_db) as _db:
                from quirk.models import ScanCheckpoint as _SC, CryptoEndpoint as _CE
                from datetime import datetime as _dt, timezone as _tz, timedelta as _td

                # Load completed stages
                _cps = (
                    _db.query(_SC)
                    .filter(
                        _SC.scan_run_id == scan_run_id,
                        _SC.status.in_(["completed", "partial"]),
                    )
                    .all()
                )
                _completed_stages = {cp.stage for cp in _cps}

                # Phase 171 RESUME-05 (D-01, locked): short-circuit BEFORE the
                # stale-checkpoint warning, before loading _resumed_endpoints,
                # and before any stage logic runs. No new checkpoint rows are
                # written past this point when the scan is already complete.
                _reports_completed_at = next(
                    (cp.completed_at for cp in _cps if cp.stage == "reports" and cp.status == "completed"),
                    None,
                )
                _short_circuit_msg = _resume_already_complete_message(
                    _completed_stages, _reports_completed_at, scan_run_id
                )
                if _short_circuit_msg:
                    print(_short_circuit_msg)
                    sys.exit(0)

                # Stale checkpoint warning (72h threshold)
                if _cps:
                    _last_cp = max(_cps, key=lambda c: c.completed_at or _dt.min)
                    if _last_cp.completed_at:
                        _age = _dt.now(_tz.utc).replace(tzinfo=None) - _last_cp.completed_at
                        _age_hours = int(_age.total_seconds() // 3600)
                        if _age_hours > 72:
                            print(
                                f"[warn] scan checkpoint for {scan_run_id} is {_age_hours}h old"
                                " — verify targets are still valid before resuming.",
                                file=sys.stderr,
                            )

            # Load existing endpoints for this scan_run_id (best-effort; used to
            # populate stage endpoint lists when skipping completed stages).
            # 273 WR-04: endpoints are flushed to output.db_path
            # (_flush_stage_endpoints), so they are read there even when the
            # checkpoints above came from --db-path.
            with get_session(cfg.output.db_path) as _db:
                # CR-01: strip tz offset so the filter matches tz-naive scanned_at
                # values stored in SQLite (stored via .replace(tzinfo=None) at
                # persist time — tz-aware strings fail SQLite string comparison).
                _target_ts = _dt.fromisoformat(scan_run_id).replace(tzinfo=None)
                _resumed_endpoints = (
                    _db.query(_CE)
                    .filter(
                        _CE.scanned_at >= _target_ts,
                        _CE.scanned_at < _target_ts + _td(seconds=1),
                    )
                    .all()
                )
                logger.info(
                    f"Resuming scan {scan_run_id}: {len(_completed_stages)} stages complete, "
                    f"{len(_resumed_endpoints)} endpoints loaded"
                )
        except Exception as exc:
            logger.error(f"Failed to load resume state: {exc!r}. Starting fresh.")
            _completed_stages = set()
            _resumed_endpoints = []

    # Phase 237 D-15: stamp the run id on the dashboard job NOW (after the
    # resume override) so a running job can be joined to its checkpoints.
    if args.job_id and args.db_path:
        mark_job_scan_run_id(args.db_path, args.job_id, scan_run_id)

    limiter = TokenBucket(args.rate_limit, capacity=max(1.0, args.rate_limit)) if args.rate_limit and args.rate_limit > 0 else None

    # Phase 41 / D-12 + D-14: scanner-phase failure surface — both missing-extra
    # advisory rows (category='missing_extra') and BaseException-captured rows
    # (category='exception') flow through this list and merge into the main
    # endpoints list before risk_engine / db_persist / write_reports.
    # Phase 144 / RESEARCH.md Pitfall 1: relocated here (was previously
    # initialized after the discovery block) so discovery can reuse the same
    # _err_before_X / _collect_stage_partial_failures / write_scan_checkpoint
    # bookkeeping pattern every other stage already uses, instead of a
    # parallel ad-hoc mechanism.
    error_endpoints: List[CryptoEndpoint] = []

    # ==============================
    # Discovery targets
    # ==============================
    if args.job_id and args.db_path:
        update_job_stage(args.db_path, args.job_id, "discovery")
    targets: List[Tuple[str, int]] = []
    # Phase 277 D-32: hosts nmap found alive with no open port in the scanned
    # list (they are not in `targets`); named by the broker notice.
    _discovery_responded_no_open: List[str] = []

    if getattr(cfg.connectors, "enable_nmap", False):
        nmap_targets = _build_nmap_target_list(cfg)
        if not nmap_targets:
            logger.info("⚠️ No CIDRs/FQDNs/IPs provided for Nmap discovery. Add targets and re-run.")
            mark_job_completed(args.db_path, args.job_id, scan_run_id)
            return

        # D-08: check if nmap binary is available; fall back to CONSULTING_TLS_PORTS if not.
        nmap_binary_available = is_extra_available("nmap")
        # Phase 121: scope-aware nmap arg construction.
        # top1000 -> --top-ports 1000; all -> -p-; else -> existing -p <csv> path.
        nmap_port_scope = getattr(cfg.scan, "nmap_port_scope", None)
        if nmap_port_scope == "top1000":
            port_spec_override = "--top-ports 1000"
            ports_for_probe_guard = list(range(1000))   # synthetic for budget guard (Pitfall 3)
            ports_for_nmap: List[int] = []
        elif nmap_port_scope == "all":
            port_spec_override = "-p-"
            ports_for_probe_guard = list(range(65535))  # synthetic for budget guard (Pitfall 3)
            ports_for_nmap = []
        else:
            # D-11/D-12: one tested helper builds the list; "custom" scope sends
            # exactly the listed ports (Phase 249 A-06), 502 only with Modbus.
            port_spec_override = None
            ports_for_nmap = nmap_ports_for_scope(cfg, nmap_binary_available)
            ports_for_probe_guard = ports_for_nmap
        extra_args = args.nmap_extra_args.strip()

        # D-10/D-11/D-12: TTY-aware probe-budget guard (inserted Task 3)
        from quirk.util.targets import maybe_confirm_probe_budget
        if not maybe_confirm_probe_budget(
            targets=nmap_targets,
            ports=ports_for_probe_guard,
            threshold=10_000,  # D-12: threshold locked to 10,000 by roadmap success criterion #5; not configurable
            is_tty=sys.stdin.isatty(),  # stdin.isatty(): correct check for "can user provide input"
        ):
            logger.info("Aborted by user — projected probe count exceeded threshold.")
            mark_job_failed(args.db_path, args.job_id, "Scan aborted: projected probe count exceeded the 10,000 limit. Reduce scope and try again.")
            return

        d_key = f"discovery-{scope_hash(cfg, 'nmap', nmap_extra_args=extra_args, ports=ports_for_nmap)}"
        cached = load_cache(cfg.output.directory, d_key, args.cache_ttl_hours) if args.cache and args.resume and not args.force_discovery else None

        _err_before_discovery = len(error_endpoints)
        _discovery_batch_loop_ran = False
        with _phase_timer(run_stats, "discovery"):
            if cached:
                logger.stamp(f"♻️ Using cached discovery results ({d_key})")
                targets = serial_to_targets(cached.get("targets", []))
                _discovery_responded_no_open.extend(
                    serial_to_hosts(cached.get("responded_no_open")))
            elif not nmap_binary_available:
                # Phase 121: gate fallback on scope — wide scope (top1000/all) must
                # hard-fail with advisory; never silently downgrade to 6-port builtin.
                if nmap_port_scope in ("top1000", "all"):
                    advisory_msg = (
                        f"nmap is required for '{nmap_port_scope}' port scope but was not "
                        "found. Install nmap and ensure it is in PATH, or select "
                        "'Common TLS' scope instead."
                    )
                    mark_job_failed(args.db_path, args.job_id, advisory_msg)
                    return
                # D-08: nmap binary absent — advisory already emitted by probe_missing_extras;
                # fall back to builtin discovery using CONSULTING_TLS_PORTS.
                logger.info(
                    "⚠️ nmap binary not found — falling back to builtin discovery "
                    "(consulting-tls port list). Install nmap and ensure it is in PATH."
                )
                targets = expand_targets(cfg)
                targets = _filter_excludes(targets, cfg.targets.exclude_ips or [])
            else:
                # Phase 144 / D-01/D-03/D-06: strictly sequential per-batch nmap
                # discovery loop. `nmap_targets` (raw CIDR/FQDN/IP tokens) is
                # first expanded + deduplicated into a flat lazy host stream
                # (Pitfall 4 — nmap itself no longer sees un-expanded CIDRs
                # here), then sliced into <=_MAX_HOSTS_PER_CIDR-sized batches.
                # A batch that raises RuntimeError is recorded as an error
                # CryptoEndpoint and the loop continues (DISC-02) — it must
                # NOT abort subsequent batches (Pitfall 2).
                _discovery_batch_loop_ran = True
                all_open_ports: List = []
                batch_num = 0
                # Phase 146 / DISC-04, RESEARCH.md Open Questions 2/3: accept
                # one throwaway O(n) pre-count pass over a SEPARATE generator
                # (built from the same tokens) so the batch total is known
                # and correct from the very first progress write, rather than
                # showing "batch 1 of ?" in the dashboard. This double
                # iteration is O(n) over an in-memory expansion and is
                # negligible against the O(n) nmap subprocess cost that
                # follows; Phase 144 D-06's laziness is preserved because
                # neither pass materializes a list. The pre-count generator
                # is exhausted here and must never be reused — `host_iter`
                # below is a fresh generator.
                _discovery_total_hosts = sum(
                    1 for _ in _expand_and_dedup_hosts(nmap_targets, cfg.targets.exclude_ips or [])
                )
                _discovery_batch_total = math.ceil(_discovery_total_hosts / _MAX_HOSTS_PER_CIDR) or 1
                _discovery_hosts_checked = 0
                # Phase 145 / D-01/D-02/D-04/D-05: liveness_endpoints is a
                # SEPARATE accumulator from error_endpoints. This is
                # load-bearing: _collect_stage_partial_failures (below) turns
                # EVERY endpoint appended to error_endpoints during the stage
                # into a partial-failure entry, which would flip the discovery
                # ScanCheckpoint to "partial" for any scan containing a single
                # dead IP. Liveness skips are normal outcomes, not failures —
                # they are merged into error_endpoints only AFTER the
                # partial-failure snapshot is taken (see below).
                liveness_endpoints: List[CryptoEndpoint] = []
                # D-02: privilege determined exactly once per scan, only on
                # this branch (cache-hit / nmap-absent branches never run a
                # pre-pass and must never emit this advisory).
                _liveness_privileged = _is_privileged()
                if _liveness_privileged is not True:
                    # D-01: the None (undeterminable, e.g. Windows) case also
                    # discloses the degradation — never silently assume
                    # best-case privileged behavior when it cannot be verified.
                    _emit_liveness_fallback_advisory(liveness_endpoints, logger)
                host_iter = _expand_and_dedup_hosts(nmap_targets, cfg.targets.exclude_ips or [])
                for batch in _chunked(host_iter, _MAX_HOSTS_PER_CIDR):
                    batch_num += 1

                    # Phase 163 / DISC-08, D-01/D-02/D-06: resume-skip guard.
                    # A checkpoint alone is never sufficient to skip — this
                    # batch's cached results must also still be present and
                    # unexpired, or we fall through and re-probe normally.
                    _batch_stage = f"discovery:batch-{batch_num}"
                    _batch_cache_key = f"discovery-batch-{scan_run_id}-{batch_num}"
                    if _batch_stage_completed(_completed_stages, "discovery", batch_num):
                        _cached_batch = load_cache(
                            cfg.output.directory, _batch_cache_key, _RESUME_BATCH_CACHE_TTL_HOURS
                        )
                        if _cached_batch is not None:
                            # Phase 146's update_batch_progress call has exactly one
                            # lexical call site (tests/test_discovery_batch_progress.py
                            # AST lock) — not duplicated here; the skip path only
                            # updates the local counter and prints its own message.
                            all_open_ports.extend(serial_to_open_ports(_cached_batch.get("ports", [])))
                            _discovery_responded_no_open.extend(
                                serial_to_hosts(_cached_batch.get("responded_no_open")))
                            # Phase 163 UAT fix / T-163-01: without this the
                            # undetermined-host advisories recorded when this
                            # batch was first swept vanish, and the resumed
                            # scan under-reports its own coverage by a full
                            # batch. Pre-fix caches have no "liveness" key and
                            # degrade to the old (lossy) behaviour rather than
                            # raising.
                            liveness_endpoints.extend(
                                CryptoEndpoint(**_rec)
                                for _rec in serial_to_liveness(_cached_batch.get("liveness", []))
                            )
                            _discovery_hosts_checked += len(batch)
                            if not args.quiet:
                                print(
                                    f"Discovery: batch {batch_num}/{_discovery_batch_total} "
                                    "— skipped (completed on a prior run)"
                                )
                            continue

                    # Phase 163 Pitfall 3: resume assumes the target scope is
                    # unchanged since the original scan — changing CIDRs or
                    # exclude_ips between runs produces undefined batch
                    # alignment. This is a pre-existing, accepted limitation
                    # of the whole stage-level resume system, documented
                    # rather than solved.
                    _batch_swept_ok = True
                    batch_open_ports: List = []
                    # Phase 163 UAT fix: accumulate THIS batch's undetermined-host
                    # advisories separately so they can be cached alongside the
                    # ports and restored when a resumed run skips the batch.
                    _batch_liveness_serial: List = []
                    # Phase 277 D-32: hosts the liveness check saw answer. Stays
                    # empty when the check failed: nobody is known to have responded.
                    _batch_up_hosts: List[str] = []

                    # Phase 146 / D-05/D-06/D-07, RESEARCH.md Pitfall 2, Open
                    # Question 1: the formula's output REPLACES
                    # args.nmap_timeout entirely inside this loop — a tiny
                    # liveness-remainder batch must not sit on a 600s/1800s
                    # default (D-05). Per verified nmap behavior, the
                    # explicitly-specified `--max-retries 1`,
                    # `--host-timeout 10s`, `--max-parallelism 100` flags in
                    # `_default_nmap_args` override the -T template for those
                    # specific values regardless of argv order — a future
                    # editor must not reorder args assuming positional
                    # precedence.
                    _batch_timeout = discovery_timeout_for_batch(len(batch))
                    _batch_timing_template = discovery_timing_template_for_batch(len(batch))

                    # Phase 145 / DISC-03: cheap liveness pre-pass ahead of
                    # the expensive full port sweep. Fails open on error —
                    # a pre-pass failure must never cost sweep coverage.
                    try:
                        statuses = run_nmap_liveness_check(
                            targets=batch,
                            ports=ports_for_nmap if port_spec_override is None else [],
                            output_dir=cfg.output.directory,
                            logger=logger,
                            nmap_path=args.nmap_path,
                            timeout_seconds=_batch_timeout,
                            port_spec_override=port_spec_override,
                        )
                    except RuntimeError as exc:
                        logger.info(
                            f"liveness pre-pass for batch {batch_num} failed "
                            f"({exc!r}) — sweeping all hosts in batch"
                        )
                        sweep_targets = batch
                    else:
                        # RESEARCH.md A1: derive survivors by EXCLUDING known-down
                        # hosts (not by including known-up hosts) so a host nmap
                        # omitted entirely from the XML defaults to being swept
                        # instead of vanishing.
                        down_hosts = {s.host for s in statuses if not s.up}
                        sweep_targets = [h for h in batch if h not in down_hosts]
                        _batch_up_hosts = [s.host for s in statuses if s.up]
                        for h in batch:
                            if h in down_hosts:
                                _adv = {
                                    "host": h,
                                    "port": 0,
                                    "protocol": "ADVISORY",
                                    "scan_error": "liveness pre-pass: no response",
                                    "scan_error_category": "liveness_skip",
                                }
                                _batch_liveness_serial.append(_adv)
                                liveness_endpoints.append(CryptoEndpoint(**_adv))
                        logger.stamp(
                            f"liveness pre-pass batch {batch_num}: "
                            f"{len(sweep_targets)} responsive, {len(down_hosts)} skipped"
                        )

                    if sweep_targets:
                        # RESEARCH.md Pitfall 4: a fully-dead batch spawns no
                        # sweep subprocess at all.
                        try:
                            _batch_extra_args = list(extra_args.split()) if extra_args else []
                            _batch_extra_args.append(_batch_timing_template)
                            batch_open_ports = run_nmap_discovery(
                                targets=sweep_targets,
                                ports=ports_for_nmap if port_spec_override is None else [],
                                output_dir=cfg.output.directory,
                                logger=logger,
                                nmap_path=args.nmap_path,
                                extra_args=_batch_extra_args,
                                timeout_seconds=_batch_timeout,
                                port_spec_override=port_spec_override,  # Phase 121
                            )
                            all_open_ports.extend(batch_open_ports)
                        except RuntimeError as exc:
                            logger.error(f"discovery batch {batch_num} failed: {exc!r}")
                            error_endpoints.append(CryptoEndpoint(
                                host=f"discovery-batch-{batch_num}",
                                port=0,
                                protocol="ERROR",
                                scan_error=str(exc) or exc.__class__.__name__,
                                # Phase 146 CR-01: distinct from _wrapped_phase()'s generic
                                # "exception" category (20+ non-discovery call sites) so a
                                # TLS/SSH/etc. crash can never inflate "hosts undetermined".
                                scan_error_category="discovery_exception",
                            ))
                            _batch_swept_ok = False

                    # Phase 163 / DISC-08, D-02/D-03/D-05: per-batch checkpoint +
                    # cache write. Gate is args.db_path ALONE — deliberately not
                    # args.cache (D-02: batch payloads must persist independent
                    # of --cache so resume works without it) and not
                    # args.job_id (that gate belongs solely to
                    # update_batch_progress, which is dashboard-observational
                    # only). A failed sweep flips the sweep-ok flag above,
                    # so this write is skipped and resume re-attempts exactly
                    # the unfinished batches (D-03/DISC-02). Placement after
                    # the whole `if sweep_targets:` block (rather than only
                    # inside its try) delivers D-05: a fully-dead batch
                    # (liveness filtered every host, sweep never ran) leaves
                    # that flag True and batch_open_ports empty, so it
                    # still gets a completion checkpoint plus an empty-ports
                    # cache payload — without this a dead batch would re-run
                    # its liveness pre-pass on every resume.
                    # Phase 277 D-32: responded but nothing open, only for a batch
                    # whose sweep read its ports (a failed sweep names nobody).
                    _batch_responded_no_open: List[str] = []
                    if _batch_swept_ok and _batch_up_hosts:
                        _open_hosts = {h for h, _p in nmap_to_targets(batch_open_ports, tcp_only=True)}
                        _is_excluded = build_exclude_matcher(cfg.targets.exclude_ips or [])
                        _batch_responded_no_open = [
                            h for h in dict.fromkeys(_batch_up_hosts)
                            if h not in _open_hosts and not _is_excluded(h)
                        ]
                        _discovery_responded_no_open.extend(_batch_responded_no_open)
                    if args.db_path and _batch_swept_ok:
                        save_cache(
                            cfg.output.directory, _batch_cache_key,
                            {
                                "ports": open_ports_to_serial(batch_open_ports),
                                "liveness": liveness_to_serial(_batch_liveness_serial),
                                "responded_no_open": hosts_to_serial(_batch_responded_no_open),
                            },
                        )
                        write_scan_checkpoint(
                            args.db_path, scan_run_id, _batch_stage,
                            status="completed", endpoint_count=len(batch_open_ports),
                        )

                    # Phase 146 / DISC-04/DISC-05/DISC-06, D-02/D-03/D-13:
                    # per-batch bookkeeping runs on every path — normal,
                    # fully-dead batch, and failed batch. hosts_checked is
                    # the actual batch length (never batch_num times the max
                    # per-batch size), so
                    # the count stays exact on the final partial batch.
                    _discovery_hosts_checked += len(batch)
                    if args.db_path and args.job_id:
                        update_batch_progress(
                            args.db_path, args.job_id,
                            batch_num, _discovery_batch_total, _discovery_hosts_checked,
                        )
                    if not args.quiet:
                        print(
                            f"Discovery: batch {batch_num}/{_discovery_batch_total} "
                            f"({_discovery_hosts_checked:,} hosts checked)"
                        )
                open_ports = all_open_ports
                targets = nmap_to_targets(open_ports, tcp_only=True)
                targets = _filter_excludes(targets, cfg.targets.exclude_ips or [])
                if args.cache:
                    save_cache(cfg.output.directory, d_key, {"targets": targets_to_serial(targets), "ports": ports_for_nmap, "mode": "nmap", "responded_no_open": hosts_to_serial(_discovery_responded_no_open)})

        # Phase 144 / D-04: discovery-stage ScanCheckpoint, mirroring the
        # existing _tls_pf/_ssh_pf/etc. per-stage precedent exactly. Only
        # fires on the nmap batch-loop path (it has no per-batch failure
        # semantics on the cache-hit or nmap-unavailable-fallback
        # sub-branches — D-05 explicitly excludes the non-nmap expand_targets()
        # branch from this bookkeeping).
        if _discovery_batch_loop_ran:
            _discovery_pf = _collect_stage_partial_failures(run_stats, "discovery", error_endpoints, _err_before_discovery)
            if _ckpt_db:
                write_scan_checkpoint(_ckpt_db, scan_run_id, "discovery",
                    status="partial" if _discovery_pf else "completed",
                    endpoint_count=len(targets), partial_failure=bool(_discovery_pf),
                    error_summary=_discovery_pf or None)
            # Phase 145 / D-05: merge liveness_skip/privilege_fallback rows into
            # error_endpoints only AFTER the partial-failure snapshot above, so
            # normal liveness skips reach the DB/report as scan artifacts but
            # never mark discovery as partially failed.
            error_endpoints.extend(liveness_endpoints)

        if not targets:
            logger.info("⚠️ Nmap discovery found no open ports in scope. Nothing to scan.")
            # Phase 277 D-32/D-35: say what the broker phase did, as the phase
            # detail of this scan. No endpoint row is written on this path.
            _record_nothing_open_end(
                cfg, run_stats.get("phase_records"),
                args.db_path or cfg.output.db_path, scan_run_id,
                _discovery_responded_no_open, logger,
            )
            mark_job_completed(args.db_path, args.job_id, scan_run_id)
            return

        logger.stamp(f"Using Nmap-discovered targets only: {len(targets)} endpoint(s)")

    else:
        with _phase_timer(run_stats, "discovery"):
            targets = expand_targets(cfg)
        if not targets:
            logger.info("⚠️ No targets provided. Add CIDRs/FQDNs/IPs and re-run.")
            mark_job_completed(args.db_path, args.job_id, scan_run_id)
            return

    # ==============================
    # Fingerprinting (with cache)
    # ==============================
    # Phase 41 / D-08: read fingerprint timeout from canonical TimeoutsCfg sub-table.
    fp_timeout = getattr(cfg.scan.timeouts, "fingerprint_seconds", cfg.scan.timeout_seconds)
    fp_conc = _get_scan_int(cfg, "fingerprint_concurrency", cfg.scan.concurrency)

    fp_key = f"fingerprint-{scope_hash(cfg, args.discovery, nmap_extra_args=args.nmap_extra_args, ports=sorted(set([p for _, p in targets])))}"
    fp_cached = load_cache(cfg.output.directory, fp_key, args.cache_ttl_hours) if args.cache and args.resume else None

    inventory_endpoints: List[CryptoEndpoint] = []
    # Phase 45 / D-08: centralized optional-extra probe. For each enabled scanner
    # whose optional extra is unavailable, emit one ADVISORY CryptoEndpoint into
    # error_endpoints. Phase 41 inline calls at lines ~782 (email) and ~827 (broker)
    # are LEFT IN PLACE per D-11 — the registry intentionally omits motion to avoid
    # double-emitting for those two scanners. See .planning/phases/45-install-day-ux/.
    from quirk.util.optional_extra import probe_missing_extras
    probe_missing_extras(cfg, error_endpoints)

    # Phase 96 FUZZ-01: emit advisory when --fuzz is set but schemathesis [api] extra is absent.
    if getattr(args, "fuzz", False) and _fuzz_extra_missing():
        _emit_missing_extra_advisory("rest_fuzzer", "api", error_endpoints)

    tls_targets: List[Tuple[str, int]] = []
    ssh_targets: List[Tuple[str, int]] = []
    classified_details: Dict[Tuple[str, int], str] = {}
    # Phase 141 Plan 08 (OTICS-01/D-04): host -> set of TCP ports confirmed
    # open by the existing port/service scan. Reused (not re-probed) to gate
    # Modbus fingerprinting on a real "port 502 confirmed open for this host"
    # signal — forwarded to fingerprint_hardware below.
    confirmed_open_ports: Dict[str, set] = {}

    # Phase 67 RESUME-01: if inventory stage was completed in a prior run, restore
    # inventory_endpoints, tls_targets, and ssh_targets from the DB snapshot.
    if _stage_completed(_completed_stages, "inventory"):
        # Phase 265 D-15a: REDIS-PLAIN is a fingerprint-born inventory row.
        _inv_protocols = ("CLOSED", "HTTP", "UNKNOWN", "TCP", "UDP", "FINGERPRINT", "NMAP", "HOST",
                          "REDIS-PLAIN")
        inventory_endpoints = [
            e for e in _resumed_endpoints
            if getattr(e, "protocol", "") in _inv_protocols
        ]
        # Reconstruct tls_targets and ssh_targets from resumed endpoints (best-effort)
        tls_targets = [
            (getattr(e, "host", ""), int(getattr(e, "port", 0) or 0))
            for e in _resumed_endpoints
            if (getattr(e, "protocol", "") or "").startswith("TLS")
               or (getattr(e, "protocol", "") or "") == "HTTPS"
        ]
        ssh_targets = [
            (getattr(e, "host", ""), int(getattr(e, "port", 0) or 0))
            for e in _resumed_endpoints
            if getattr(e, "protocol", "") == "SSH"
        ]
        # Phase 141 Plan 08 (D-04): reconstruct confirmed_open_ports from the
        # resumed endpoints (any non-CLOSED row was confirmed open).
        confirmed_open_ports = _confirmed_open_ports_from_resumed(_resumed_endpoints)
        logger.info(
            f"Resuming: skipping inventory/fingerprint stage "
            f"({len(inventory_endpoints)} inventory, {len(tls_targets)} tls, {len(ssh_targets)} ssh from DB)"
        )
    else:
        def _fp_task(host: str, port: int) -> Dict[str, Any]:
            if limiter:
                limiter.acquire(1.0)
            fp = fingerprint_service(host, port, timeout=fp_timeout)
            return {"host": host, "port": port, "is_open": fp.is_open, "proto": fp.proto, "detail": fp.detail}

        with _phase_timer(run_stats, "fingerprinting") as _fp_timer:
            fp_results: List[Dict[str, Any]] = []
            if fp_cached:
                # Phase 229 D-22: a cached fingerprint is not a recheck; write
                # no timing key so the http probe family resolves to not_run.
                _fp_timer.mark_skipped()
                logger.stamp(f"♻️ Using cached fingerprint results ({fp_key})")
                fp_results = fp_cached.get("fingerprints", [])
            else:
                logger.stamp(f"Fingerprinting {len(targets)} targets... (workers={fp_conc}, timeout={fp_timeout}s)")

                from concurrent.futures import ThreadPoolExecutor, as_completed

                with ThreadPoolExecutor(max_workers=fp_conc) as ex:
                    futs = [ex.submit(_fp_task, h, p) for h, p in targets]
                    for f in as_completed(futs):
                        fp_results.append(f.result())

                if args.cache:
                    save_cache(cfg.output.directory, fp_key, {"fingerprints": fp_results, "timeout": fp_timeout, "workers": fp_conc})

        # Build endpoint inventory lists
        for r in fp_results:
            host = r["host"]
            port = int(r["port"])
            proto = r.get("proto")
            detail = r.get("detail")
            is_open = bool(r.get("is_open"))
            key = (host, port)
            classified_details[key] = detail or ""

            # Phase 141 Plan 08 (D-04): record confirmed-open evidence from
            # the same generic TCP-connect fingerprint stage that already
            # confirms SSH/TLS/HTTP ports — no new probe is introduced.
            if is_open:
                confirmed_open_ports.setdefault(host, set()).add(port)

            ep = CryptoEndpoint(
                host=host,
                port=port,
                scanned_at=datetime.now(timezone.utc).replace(tzinfo=None),
                sni_used=bool(cfg.scan.include_sni),
            )

            if not is_open:
                ep.protocol = "CLOSED"
                ep.service_detail = detail
                ep.scan_error = f"{proto}: {detail}"
                inventory_endpoints.append(ep)
                logger.v(f"⛔ CLOSED {host}:{port} ({detail})")
                continue

            if proto == "SSH":
                ssh_targets.append((host, port))
                logger.v(f"🔑 SSH {host}:{port} ({detail})")
                continue

            if proto == "HTTP":
                ep.protocol = "HTTP"
                ep.service_detail = detail
                ep.tls_version = detail
                inventory_endpoints.append(ep)
                logger.v(f"🌐 HTTP {host}:{port} ({detail})")
                continue

            if proto == "REDIS":
                # Phase 265 D-15a: a Redis PING reply (265-02) is plaintext
                # Redis, never a TLS candidate. Built by the broker scanner's
                # shared constructor, stamped like the HTTP row above, and kept
                # whether or not enable_broker is on (the core fingerprint
                # stage observed it). The port is already in
                # confirmed_open_ports via is_open.
                ep = build_redis_plain_endpoint(
                    host, port, session_start=ep.scanned_at, reply_kind=detail)
                inventory_endpoints.append(ep)
                logger.v(f"🧰 REDIS-PLAIN {host}:{port} ({detail})")
                continue

            if proto == "TLS":
                tls_targets.append((host, port))
                logger.v(f"🔐 TLS candidate {host}:{port}")
                continue

            ep.protocol = "UNKNOWN"
            ep.service_detail = detail
            ep.tls_version = detail
            inventory_endpoints.append(ep)
            logger.v(f"❓ UNKNOWN {host}:{port} ({detail})")

    run_stats["counts"] = {
        "targets_total": len(targets),
        "tls_candidates": len(tls_targets),
        "ssh_candidates": len(ssh_targets),
        "inventory_other": len(inventory_endpoints),
        "hosts_scanned": sorted({h for h, _ in targets}),
        "ports_scanned": sorted({p for _, p in targets}),
    }
    run_stats.setdefault("partial_failures", [])   # Phase 67 RESUME-02

    logger.stamp(f"TLS candidates: {len(tls_targets)} | SSH candidates: {len(ssh_targets)} | Other inventory: {len(inventory_endpoints)}")

    # Phase 67 RESUME-01: persist inventory before first scanner stage
    _flush_stage_endpoints(cfg.output.db_path, inventory_endpoints, scan_run_id)
    if _ckpt_db:
        write_scan_checkpoint(
            _ckpt_db, scan_run_id, "inventory", "completed",
            endpoint_count=len(inventory_endpoints),
        )

    # ==============================
    # TLS scan phase (phase-tuned)
    # ==============================
    _err_before_tls = len(error_endpoints)  # Phase 67 RESUME-02
    if args.job_id and args.db_path:
        update_job_stage(args.db_path, args.job_id, "tls")
    # Phase 41 / D-08: BACK-45 dissolved. The TLS scanner now reads
    # cfg.scan.timeouts.tls_seconds and cfg.scan.tls_concurrency directly — no
    # more cfg.scan mutate-and-restore pattern around the scan call.
    # Phase 41 / D-14: TLS phase runs under _wrapped_phase BaseException protection.
    # Phase 67 RESUME-01: skip if already completed in a prior run.
    if _stage_completed(_completed_stages, "tls"):
        tls_endpoints = [
            e for e in _resumed_endpoints
            if (getattr(e, "protocol", "") or "").startswith("TLS")
               or getattr(e, "protocol", "") in ("HTTPS",)
        ]
        logger.info(f"Resuming: skipping tls stage ({len(tls_endpoints)} endpoints from DB)")
        _record_resumed_stage_phases(run_stats, ("tls_scanning",))  # Review WR-07
    else:
        def _run_tls_phase():
            if not tls_targets:
                return []
            eps = scan_tls_targets(
                cfg,
                tls_targets,
                logger=logger,
                progress_cb=None,
            )
            for ep in eps:
                key = (getattr(ep, "host", ""), int(getattr(ep, "port", 0)))
                ep.service_detail = classified_details.get(key, "")
            return eps
        tls_endpoints = _wrapped_phase(
            run_stats, "tls_scanning", "tls_scanner",
            _run_tls_phase, error_endpoints, logger,
        ) or []
        _flush_stage_endpoints(cfg.output.db_path, tls_endpoints, scan_run_id)   # Phase 67 RESUME-01
        _tls_pf = _collect_stage_partial_failures(run_stats, "tls", error_endpoints, _err_before_tls)
        if _ckpt_db:
            write_scan_checkpoint(_ckpt_db, scan_run_id, "tls",
                status="partial" if _tls_pf else "completed",
                endpoint_count=len(tls_endpoints), partial_failure=bool(_tls_pf),
                error_summary=_tls_pf or None)

    # ==============================
    # SSH scan phase (phase-tuned)
    # ==============================
    _err_before_ssh = len(error_endpoints)  # Phase 67 RESUME-02
    if args.job_id and args.db_path:
        update_job_stage(args.db_path, args.job_id, "ssh")
    # Phase 41 / D-08: BACK-45 dissolved for SSH as well. The SSH scanner reads
    # cfg.scan.timeouts.ssh_seconds and cfg.scan.ssh_concurrency directly.
    # Phase 41 / D-14: SSH phase runs under _wrapped_phase BaseException protection.
    # Phase 67 RESUME-01: skip if already completed in a prior run.
    _hw_batch: list = []  # Phase 127 HWCOMPAT-01 / Phase 133 SNMP-01: hardware fingerprint accumulator
    if _stage_completed(_completed_stages, "ssh"):
        ssh_endpoints = [
            e for e in _resumed_endpoints
            if getattr(e, "protocol", "") == "SSH"
        ]
        logger.info(f"Resuming: skipping ssh stage ({len(ssh_endpoints)} endpoints from DB)")
        _record_resumed_stage_phases(run_stats, ("ssh_scanning",))  # Review WR-07
    else:

        def _run_ssh_phase():
            if not ssh_targets:
                return []
            eps = scan_ssh_targets(
                cfg,
                ssh_targets,
                logger=logger,
                progress_cb=None,
            )
            # Hardware fingerprint while banner is still in service_detail
            # (before classified_details overwrite — D-03)
            hw_timeout = getattr(getattr(cfg, "scan", None), "timeout_seconds", 3)
            _hw_batch.extend(fingerprint_hardware(
                eps, timeout=hw_timeout, logger=logger, cfg=cfg,
                confirmed_open_ports=confirmed_open_ports,
            ))
            # Phase 128 HWCOMPAT-04: assign remediation tier to each fingerprinted device
            from quirk.scanner.hardware_tier import assign_tier
            for _dev in _hw_batch:
                _dev.remediation_tier = assign_tier(_dev)
            for ep in eps:
                key = (getattr(ep, "host", ""), int(getattr(ep, "port", 0)))
                ep.service_detail = classified_details.get(key, "")
            return eps
        ssh_endpoints = _wrapped_phase(
            run_stats, "ssh_scanning", "ssh_scanner",
            _run_ssh_phase, error_endpoints, logger,
        ) or []
        _flush_stage_endpoints(cfg.output.db_path, ssh_endpoints, scan_run_id)   # Phase 67 RESUME-01

        # Fresh-run path: write the ssh checkpoint here (BEFORE the hoisted
        # hardware persist below — Phase 147 DRAIN-01 reordering note: the
        # persist is advisory-only and already try/except-wrapped, so this
        # ordering is safe and keeps the checkpoint write scoped to this
        # branch only, never re-written on resume).
        _ssh_pf = _collect_stage_partial_failures(run_stats, "ssh", error_endpoints, _err_before_ssh)
        if _ckpt_db:
            write_scan_checkpoint(_ckpt_db, scan_run_id, "ssh",
                status="partial" if _ssh_pf else "completed",
                endpoint_count=len(ssh_endpoints), partial_failure=bool(_ssh_pf),
                error_summary=_ssh_pf or None)

    # ==============================
    # OT/ICS supplemental hardware-fingerprint pass (Phase 141 Plan 11 /
    # Phase 147 DRAIN-01)
    # ==============================
    # Runs OUTSIDE the ssh-stage if/else above (on BOTH the resume and
    # fresh-run paths) — 141-11 only wired this into the fresh-run `else`
    # branch, so a `--resume-scan-id` continuation whose ssh stage was
    # already checkpointed complete silently skipped OT-only (Modbus/BACnet,
    # no-SSH) hosts. targets/ssh_targets/confirmed_open_ports are already
    # reconstructed on both paths above the ssh-stage if/else. ot_only=True
    # skips Steps 2/3 (HTTP mgmt/SNMP) for these bare fieldbus devices
    # (minimal footprint, D-04/D-05).
    run_ot_supplemental_and_persist(
        targets=targets,
        ssh_targets=ssh_targets,
        confirmed_open_ports=confirmed_open_ports,
        cfg=cfg,
        hw_batch=_hw_batch,
        run_stats=run_stats,
        error_endpoints=error_endpoints,
        logger=logger,
        db_path=cfg.output.db_path,
    )

    # ==============================
    # PQC-hybrid probe phase (Phase 90 PQC-02, D-01)
    # Runs as a dedicated phase — explicitly NOT inside _run_tls_phase.
    # sslyze's bundled OpenSSL cannot handshake against the hybrid endpoint;
    # a raw openssl s_client subprocess probe is the only viable path (D-01).
    # ==============================
    def _run_pqc_phase():
        from quirk.scanner.pqc_probe import probe_pqc_hybrid, host_supports_mlkem
        if not tls_targets:
            return []
        pqc_eps = []
        capability_ok = host_supports_mlkem()
        for _host, _port in tls_targets:
            result = probe_pqc_hybrid(_host, _port, timeout=8)
            if result["detected"]:
                # Genuine component path: TLS endpoint with the negotiated PQC group.
                # The service_detail sentinel "pqc-hybrid-detected" triggers D-05 counter
                # in build_evidence_summary; the negotiated group drives CBOM classification.
                ep = CryptoEndpoint(
                    host=_host,
                    port=int(_port),
                    protocol="TLS",
                    service_detail=f"pqc-hybrid-detected|group=X25519MLKEM768",
                    tls_version="TLSv1.3",
                    cipher_suite="X25519MLKEM768",
                )
                pqc_eps.append(ep)
                logger.info(
                    "PQC probe: X25519MLKEM768 detected on %s:%s (genuine component)",
                    _host, _port,
                )
            elif not capability_ok:
                # Advisory-fallback path: host OpenSSL lacks ML-KEM support (D-01 graceful
                # degradation).  Emit a scoped ADVISORY documenting the limitation.  Since
                # Phase 257 SCORE-19 (D-23) the sentinel on this ADVISORY row counts in
                # pqc_probe_inconclusive_count, not pqc_hybrid_endpoint_count: the
                # scanning host could not test the target, nothing post-quantum was
                # observed, so it earns neither the PQC agility credit nor relief from
                # the "no post-quantum key exchange observed" ceiling.
                ep = CryptoEndpoint(
                    host=_host,
                    port=int(_port),
                    protocol="ADVISORY",
                    scan_error=(
                        "PQC-hybrid detection requires host OpenSSL >= 3.5 / OQS-compiled "
                        "tooling (X25519MLKEM768 / NamedGroup 4588). "
                        "The target may be a PQC-hybrid server but confirmation is unavailable "
                        "on this host. Upgrade to OpenSSL >= 3.5 for genuine detection."
                    ),
                    scan_error_category="coverage_gap",
                    service_detail="pqc-hybrid-detected|advisory=openssl-too-old",
                )
                pqc_eps.append(ep)
                logger.info(
                    "PQC probe: advisory fallback for %s:%s (host OpenSSL lacks ML-KEM)",
                    _host, _port,
                )
        return pqc_eps

    pqc_endpoints = _wrapped_phase(
        run_stats, "pqc_probe", "pqc_probe",
        _run_pqc_phase, error_endpoints, logger,
    ) or []

    # ==============================
    # SNMP hardware fingerprint phase (Phase 133 SNMP-01; Phase 252-05 A-06)
    # Runs after all TLS + SSH + PQC phases so the host set is complete (D-07:
    # deliberately NOT reordered ahead of the SSH persistence). The body lives
    # in run_snmp_sweep_and_persist so it is unit-testable and records its own
    # `snmp_scanning` phase row in every branch.
    # ==============================
    run_snmp_sweep_and_persist(
        cfg=cfg,
        tls_endpoints=tls_endpoints,
        ssh_endpoints=ssh_endpoints,
        pqc_endpoints=pqc_endpoints,
        hw_batch=_hw_batch,
        run_stats=run_stats,
        error_endpoints=error_endpoints,
        logger=logger,
        db_path=cfg.output.db_path,
    )

    # ==============================
    # JWT scan phase
    # ==============================
    _err_before_api = len(error_endpoints)  # Phase 67 RESUME-02
    if args.job_id and args.db_path:
        update_job_stage(args.db_path, args.job_id, "api")
    # Phase 67 RESUME-01: skip api stage if already completed in a prior run.
    _api_protocols = ("JWT", "CONTAINER", "SOURCE", "ADVISORY", "OPENAPI")
    if _stage_completed(_completed_stages, "api"):
        jwt_endpoints = [e for e in _resumed_endpoints if _is_resumed_jwt_row(e)]
        container_endpoints = [e for e in _resumed_endpoints if getattr(e, "protocol", "") == "CONTAINER"]
        source_endpoints = [e for e in _resumed_endpoints if getattr(e, "protocol", "") == "SOURCE"]
        openapi_endpoints = [e for e in _resumed_endpoints if getattr(e, "protocol", "") == "OPENAPI"]
        # Phase 278 D-55: the fuzzer's rows were flushed with this stage; reload them too.
        fuzz_endpoints = [e for e in _resumed_endpoints if getattr(e, "protocol", "") == "REST_FUZZ"]
        logger.info(
            f"Resuming: skipping api stage "
            f"({len(jwt_endpoints)} jwt, {len(container_endpoints)} container, "
            f"{len(source_endpoints)} source, {len(openapi_endpoints)} openapi, "
            f"{len(fuzz_endpoints)} rest-fuzz from DB)"
        )
        _record_resumed_stage_phases(run_stats, (  # Review WR-07
            "jwt_scanning", "container_scanning", "source_scanning",
            "openapi_scanning", "fuzz_scanning",
        ))
    else:
        def _run_jwt_phase():
            _recorder = run_stats["phase_records"]
            if not cfg.connectors.enable_jwt:
                return _recorder.skip("disabled-by-config", "enable_jwt is false")
            if not cfg.connectors.jwt_targets:
                return _recorder.skip("no-eligible-targets", "connectors.jwt_targets is empty")
            _outcomes = TargetOutcomes(cfg.connectors.jwt_targets)
            _rows = scan_jwt_targets(
                cfg.connectors.jwt_targets,
                timeout=cfg.scan.timeouts.jwt_seconds,
                logger=logger,
                allow_insecure_jwks=cfg.security.allow_insecure_jwks,
                cred_ctx=cred_ctx,          # Phase 93 / AUTH-01: None when unauthenticated (D-14 closure capture)
                # The JWKS probe runs validate_external_url() on every candidate URL. Without
                # this the guard rejects RFC1918/loopback unconditionally, so the connector could
                # never scan an internal IdP — including the chaos lab's own documented `jwt`
                # profile at http://localhost:2000x. Threaded here to match how every other
                # internal-capable scanner consumes the same operator opt-in.
                allow_internal=cfg.security.allow_internal_targets,
                outcomes=_outcomes,
            )
            return _classify_connector_outcomes(
                "jwt_scanner", _outcomes, _rows, error_endpoints, _recorder,
            )
        jwt_endpoints = _wrapped_phase(
            run_stats, "jwt_scanning", "jwt_scanner",
            _run_jwt_phase, error_endpoints, logger,
        ) or []

        # ==============================
        # Container scan phase
        # ==============================
        def _run_container_phase():
            _recorder = run_stats["phase_records"]
            if not cfg.connectors.enable_container:
                return _recorder.skip("disabled-by-config", "enable_container is false")
            if not cfg.connectors.container_targets:
                return _recorder.skip("no-eligible-targets", "connectors.container_targets is empty")
            _missing = _missing_binary_detail("syft", error_endpoints)
            if _missing is not None:
                return _recorder.skip("missing-binary", _missing)
            _outcomes = TargetOutcomes(cfg.connectors.container_targets)
            _rows = scan_container_targets(
                cfg.connectors.container_targets,
                timeout=cfg.scan.timeouts.container_seconds,
                logger=logger,
                outcomes=_outcomes,
            )
            return _classify_connector_outcomes(
                "container_scanner", _outcomes, _rows, error_endpoints, _recorder,
            )
        container_endpoints = _wrapped_phase(
            run_stats, "container_scanning", "container_scanner",
            _run_container_phase, error_endpoints, logger,
        ) or []

        # ==============================
        # Source code scan phase
        # ==============================
        # 235.3 P-15: source_scanning is exempt — scan_source_targets raises when every target fails (235.1 SRCSCAN-03), so _wrapped_phase records it failed with a counted ERROR row, except an all-refused list (Phase 247 D-20): a named invalid-config skip; partial failures already emit one row per target
        def _run_source_phase():
            _recorder = run_stats["phase_records"]
            if not cfg.connectors.enable_source:
                return _recorder.skip("disabled-by-config", "enable_source is false")
            if not cfg.connectors.source_targets:
                return _recorder.skip("no-eligible-targets", "connectors.source_targets is empty")
            _missing = _missing_binary_detail("semgrep", error_endpoints)
            if _missing is not None:
                return _recorder.skip("missing-binary", _missing)
            try:
                return scan_source_targets(
                    cfg.connectors.source_targets,
                    timeout=cfg.scan.timeouts.source_seconds,
                    logger=logger,
                )
            except SourceTargetsRefused as _refused:
                return _source_refused_skip(_refused, error_endpoints, _recorder)
        source_endpoints = _wrapped_phase(
            run_stats, "source_scanning", "source_scanner",
            _run_source_phase, error_endpoints, logger,
        ) or []

        # ==============================
        # OpenAPI spec scan phase (Phase 94 SPEC-01/02/03)
        # ==============================
        # 266 D-09: the guarded spec dict the OpenAPI phase loaded, handed to
        # the fuzz phase so a URL spec is fetched once and fuzzed. Stays None
        # when no spec was loaded (no path, missing extra, refused, unreadable).
        _openapi_spec_cell = [None]

        def _run_openapi_phase():
            _recorder = run_stats["phase_records"]
            _spec_path = getattr(getattr(cfg, "scan", None), "openapi_spec_path", None)
            if not _spec_path:
                return _recorder.skip("no-eligible-targets", "scan.openapi_spec_path is not set")
            from quirk.scanner.openapi_scanner import (
                OPENAPI_AVAILABLE, load_openapi_spec, scan_openapi_spec, SpecParsingError,
            )
            if not OPENAPI_AVAILABLE:
                # Review B-CR-02: the degraded row carries no scan_error and no
                # outcome, so the phase would read "failed / did not answer".
                return _missing_extra_skip(
                    cfg, _recorder, "openapi_scanner", "openapi_spec_validator", "api",
                    "openapi-spec-validator not installed (extras: api)", error_endpoints,
                )
            _target_list = []
            if hasattr(cfg, "targets") and cfg.targets is not None:
                _target_list = list(getattr(cfg.targets, "fqdns", []) or [])
            _outcomes = TargetOutcomes([_spec_path])
            try:
                # 266 D-09: load once (scope, SSRF and $ref guards, outcome
                # recording), keep a copy for the fuzz phase, then extract
                # rows from the same dict without a second read or fetch.
                _spec_dict = load_openapi_spec(
                    _spec_path,
                    cfg_targets=_target_list,
                    allow_internal=cfg.security.allow_internal_targets,
                    outcomes=_outcomes,
                )
                _openapi_spec_cell[0] = copy.deepcopy(_spec_dict)
                _rows = scan_openapi_spec(
                    _spec_path,
                    cfg_targets=_target_list,
                    allow_internal=cfg.security.allow_internal_targets,
                    outcomes=_outcomes,
                    spec_dict=_spec_dict,
                )
            except SpecParsingError as exc:
                logger.error(f"OpenAPI spec parse error: {safe_str(exc)}")
                _rows = []
            return _classify_connector_outcomes(
                "openapi_scanner", _outcomes, _rows, error_endpoints, _recorder,
            )
        openapi_endpoints = _wrapped_phase(
            run_stats, "openapi_scanning", "openapi_scanner",
            _run_openapi_phase, error_endpoints, logger,
        ) or []

        # ==============================
        # REST fuzz scan phase (Phase 96 FUZZ-01/02/03/04)
        # ==============================
        # 235.3 P-03: fuzz_scanning is interactive-only (--fuzz, not a cfg.connectors flag); exempt from the D-03 ran-vs-skipped rule
        def _run_fuzz_phase():
            _recorder = run_stats["phase_records"]
            # Guard: --fuzz must be set and the OpenAPI phase must have loaded a
            # spec dict (266 D-09/D-10). The guard reads the dict, not the
            # posture rows: a spec with zero rows is still fuzzed (Pitfall 6).
            if not getattr(args, "fuzz", False):
                return _recorder.skip("disabled-by-config", "--fuzz not set")
            _spec_path = getattr(getattr(cfg, "scan", None), "openapi_spec_path", None)
            if not _spec_path:
                # Review IN-02: classified skip (was a bare `return []` that
                # recorded status "ran" with a duration for a no-op path).
                return _recorder.skip(
                    "no-eligible-targets", "scan.openapi_spec_path is not set",
                )
            # Derive base_url from the first configured FQDN (prefer https://)
            _fqdns = []
            if hasattr(cfg, "targets") and cfg.targets is not None:
                _fqdns = list(getattr(cfg.targets, "fqdns", []) or [])
            if _openapi_spec_cell[0] is None:
                # 266 D-10: honest skip (was a file-only re-read whose failure
                # on a URL spec returned a bare [] recorded as "ran").
                return _recorder.skip(
                    "no-eligible-targets", "OpenAPI spec was not loaded; nothing to fuzz",
                )
            _origin = (f"https://{_fqdns[0]}" if _fqdns else "https://localhost")
            # 277 FUZZ-12 (D-16/D-17/D-26): scheme, host and port stay the configured
            # target's; only a checked PATH is taken from the (untrusted) spec.
            from urllib.parse import urlsplit as _urlsplit
            from quirk.scanner.spec_base_path import spec_base_path as _spec_base_path
            _base_path, _base_path_note = _spec_base_path(
                _openapi_spec_cell[0], _urlsplit(_origin).hostname,
            )
            if _base_path_note:
                logger.warning("REST fuzz: %s", _base_path_note)
            _base_url = _origin + _base_path
            # 266 D-09: the OpenAPI phase's guarded dict, copied so the fuzzer
            # cannot mutate the phase's own copy.
            _spec_dict = copy.deepcopy(_openapi_spec_cell[0])
            from quirk.scanner.rest_fuzzer import run_fuzz_scan
            # Single gate call: run_fuzz_scan owns confirm_fuzz_gate internally.
            # The CLI passes prompt_fn=input and is_tty=sys.stdin.isatty() so the
            # user is prompted EXACTLY ONCE (T-96-09 / DOUBLE-PROMPT RESOLUTION).
            return run_fuzz_scan(
                spec_dict=_spec_dict,
                base_url=_base_url,
                cfg=cfg,
                cred_ctx=cred_ctx,
                budget=getattr(args, "fuzz_budget", 50),
                prompt_fn=input,
                is_tty=sys.stdin.isatty(),
                run_alg_confusion=getattr(args, "fuzz_jwt_alg_confusion", False),
                base_path_note=_base_path_note,
            )
        fuzz_endpoints = _wrapped_phase(
            run_stats, "fuzz_scanning", "rest_fuzzer",
            _run_fuzz_phase, error_endpoints, logger,
        ) or []

        _flush_stage_endpoints(cfg.output.db_path, jwt_endpoints + container_endpoints + source_endpoints + openapi_endpoints + fuzz_endpoints, scan_run_id)  # Phase 67 RESUME-01
        _api_pf = _collect_stage_partial_failures(run_stats, "api", error_endpoints, _err_before_api)
        # WR-01: failed source targets are in-band rows, not error_endpoints.
        _src_pf = _source_row_partial_failures("api", source_endpoints)
        run_stats.setdefault("partial_failures", []).extend(_src_pf)
        _api_pf = _api_pf + _src_pf
        if _ckpt_db:
            write_scan_checkpoint(_ckpt_db, scan_run_id, "api",
                status="partial" if _api_pf else "completed",
                endpoint_count=len(jwt_endpoints + container_endpoints + source_endpoints + openapi_endpoints + fuzz_endpoints),
                partial_failure=bool(_api_pf), error_summary=_api_pf or None)

    # ==============================
    # AWS cloud connector phase
    # ==============================
    _err_before_identity = len(error_endpoints)  # Phase 67 RESUME-02
    if args.job_id and args.db_path:
        update_job_stage(args.db_path, args.job_id, "identity")
    # ── Shared identity-scan session timestamp (ISSUE-3 fix) ──
    session_start = datetime.now(timezone.utc)
    # Phase 67 RESUME-01: skip identity stage if already completed in a prior run.
    _identity_protocols = ("AWS-KMS", "AZURE-KV", "GCP-KMS", "DB", "DNSSEC", "SAML", "KERBEROS")
    if _stage_completed(_completed_stages, "identity"):
        aws_endpoints = [e for e in _resumed_endpoints if getattr(e, "protocol", "") == "AWS-KMS"]
        azure_endpoints = [e for e in _resumed_endpoints if getattr(e, "protocol", "") == "AZURE-KV"]
        gcp_endpoints = [e for e in _resumed_endpoints if getattr(e, "protocol", "") == "GCP-KMS"]
        db_endpoints = [e for e in _resumed_endpoints if getattr(e, "protocol", "") == "DB"]
        logger.info(
            f"Resuming: skipping identity stage "
            f"({len(aws_endpoints)} aws, {len(azure_endpoints)} azure, "
            f"{len(gcp_endpoints)} gcp, {len(db_endpoints)} db from DB)"
        )
        _record_resumed_stage_phases(run_stats, (  # Review WR-07
            "aws_scanning", "azure_scanning", "gcp_scanning", "db_scanning",
        ))
    else:
        def _run_aws_phase():
            _recorder = run_stats["phase_records"]
            if not cfg.connectors.enable_aws:
                return _recorder.skip("disabled-by-config", "enable_aws is false")
            from quirk.scanner.aws_connector import BOTO3_AVAILABLE, aws_target_label
            if not BOTO3_AVAILABLE:
                return _recorder.skip("missing-extra", "boto3 failed to import (a core dependency; reinstall quirk-scanner)")
            if not cfg.connectors.aws_region:
                return _recorder.skip("no-eligible-targets", "connectors.aws_region is empty")
            _outcomes = TargetOutcomes(
                [aws_target_label("aws", cfg.connectors.aws_region, None)]
            )
            _rows = scan_aws_targets(
                region=cfg.connectors.aws_region,
                profile=cfg.connectors.aws_profile,
                logger=logger,
                outcomes=_outcomes,
            )
            return _classify_connector_outcomes(
                "aws_connector", _outcomes, _rows, error_endpoints, _recorder,
            )
        aws_endpoints = _wrapped_phase(
            run_stats, "aws_scanning", "aws_connector",
            _run_aws_phase, error_endpoints, logger,
        ) or []

        # ==============================
        # Azure cloud connector phase
        # ==============================
        def _run_azure_phase():
            _recorder = run_stats["phase_records"]
            if not cfg.connectors.enable_azure:
                return _recorder.skip("disabled-by-config", "enable_azure is false")
            from quirk.scanner.azure_connector import AZURE_AVAILABLE
            if not AZURE_AVAILABLE:
                return _recorder.skip("missing-extra", "azure SDK failed to import (a core dependency; reinstall quirk-scanner)")
            if not (cfg.connectors.azure_subscription_id or cfg.connectors.azure_keyvault_urls):
                return _recorder.skip(
                    "no-eligible-targets",
                    "connectors.azure_subscription_id and connectors.azure_keyvault_urls are both empty",
                )
            # Review A-WR-03: the App Gateway leg imports azure-mgmt-network
            # lazily and records nothing when it is absent, so the
            # subscription would read "did not answer". Gate that leg here.
            _sub_id = cfg.connectors.azure_subscription_id or ""
            if _sub_id and not _module_available("azure.mgmt.network"):
                _net_msg = (
                    "azure-mgmt-network not installed (a core dependency; "
                    "reinstall quirk-scanner)"
                )
                if not cfg.connectors.azure_keyvault_urls:
                    return _missing_extra_skip(
                        cfg, _recorder, "azure_connector", "azure.mgmt.network", "core",
                        _net_msg, error_endpoints, message=_net_msg,
                    )
                _missing_extra_note(
                    cfg, "azure_connector", "azure.mgmt.network", "core",
                    error_endpoints, message=_net_msg,
                )
                _sub_id = ""
            _expected = list(cfg.connectors.azure_keyvault_urls or [])
            if _sub_id:
                _expected.append(_sub_id)
            _outcomes = TargetOutcomes(_expected)
            _rows = scan_azure_targets(
                subscription_id=_sub_id,
                keyvault_urls=cfg.connectors.azure_keyvault_urls,
                logger=logger,
                outcomes=_outcomes,
            )
            return _classify_connector_outcomes(
                "azure_connector", _outcomes, _rows, error_endpoints, _recorder,
            )
        azure_endpoints = _wrapped_phase(
            run_stats, "azure_scanning", "azure_connector",
            _run_azure_phase, error_endpoints, logger,
        ) or []

        # ==============================
        # GCP cloud connector phase
        # ==============================
        def _run_gcp_phase():
            _recorder = run_stats["phase_records"]
            if not cfg.connectors.enable_gcp:
                return _recorder.skip("disabled-by-config", "enable_gcp is false")
            from quirk.scanner.gcp_connector import GCP_AVAILABLE, gcp_target_label
            if not GCP_AVAILABLE:
                return _recorder.skip("missing-extra", "google-api-python-client not installed (extras: cloud)")
            if not cfg.connectors.gcp_project_id:
                return _recorder.skip("no-eligible-targets", "connectors.gcp_project_id is empty")
            _outcomes = TargetOutcomes([gcp_target_label(cfg.connectors.gcp_project_id)])
            _rows = scan_gcp_targets(
                project_id=cfg.connectors.gcp_project_id or "",
                logger=logger,
                outcomes=_outcomes,
            )
            return _classify_connector_outcomes(
                "gcp_connector", _outcomes, _rows, error_endpoints, _recorder,
            )
        gcp_endpoints = _wrapped_phase(
            run_stats, "gcp_scanning", "gcp_connector",
            _run_gcp_phase, error_endpoints, logger,
        ) or []

        # ==============================
        # DB connector phase (PostgreSQL / MySQL) — Phase 27
        # ==============================
        def _run_db_phase():
            _recorder = run_stats["phase_records"]
            if not cfg.connectors.enable_db:
                return _recorder.skip("disabled-by-config", "enable_db is false")
            from quirk.scanner.db_connector import (
                scan_pg_targets, scan_mysql_targets,
                PSYCOPG2_AVAILABLE, PYMYSQL_AVAILABLE,
            )
            # 242-06 D-16b: targets are checked before drivers, so an enabled
            # engine with nothing configured never reads as a missing extra.
            if not (cfg.connectors.pg_targets or cfg.connectors.mysql_targets):
                return _recorder.skip(
                    "no-eligible-targets",
                    "connectors.pg_targets and connectors.mysql_targets are both empty",
                )
            # Phase 192 review CR-01: NO missing-credentials pre-gate here.
            # Both connectors deliberately support running with no config
            # credentials at all (quirk/scanner/db_connector.py Phase 72
            # D-20 / WR-07): password=None omits the kwarg so libpq reads
            # .pgpass / PGPASSWORD (pg) and pymysql reads its defaults
            # file / env (mysql), and user=None falls back to
            # "postgres" / "root". A config-field truthiness gate would
            # silently disable those documented auth paths, so the
            # connectors report their own auth failures instead.
            # 235.3 D-05: one sink over both lists; a driver that is not
            # installed never attempts its targets, so they are not expected.
            _expected = []
            if PSYCOPG2_AVAILABLE:
                _expected.extend(cfg.connectors.pg_targets or [])
            if PYMYSQL_AVAILABLE:
                _expected.extend(cfg.connectors.mysql_targets or [])
            if not _expected:
                # Review B-CR-02: every configured engine lacks its driver.
                _missing = []
                if cfg.connectors.pg_targets:
                    _missing.append("psycopg2 (connectors.pg_targets)")
                if cfg.connectors.mysql_targets:
                    _missing.append("PyMySQL (connectors.mysql_targets)")
                return _missing_extra_skip(
                    cfg, _recorder, "db_connector",
                    "psycopg2" if cfg.connectors.pg_targets else "pymysql", "db",
                    f"{' and '.join(_missing)} not installed (extras: db)",
                    error_endpoints,
                )
            _outcomes = TargetOutcomes(_expected)
            result = []
            if cfg.connectors.pg_targets:
                result.extend(scan_pg_targets(
                    targets=cfg.connectors.pg_targets,
                    user=cfg.connectors.pg_scanner_user,
                    database=cfg.connectors.pg_scanner_database,
                    password=(
                        cfg.connectors.pg_scanner_password
                        or os.environ.get("QUIRK_PG_SCANNER_PASSWORD", None)
                    ),
                    logger=logger,
                    session_start=session_start,
                    cfg=cfg,
                    outcomes=_outcomes,
                ))
            if cfg.connectors.mysql_targets:
                result.extend(scan_mysql_targets(
                    targets=cfg.connectors.mysql_targets,
                    user=cfg.connectors.mysql_scanner_user,
                    password=(
                        cfg.connectors.mysql_scanner_password
                        or os.environ.get("QUIRK_MYSQL_SCANNER_PASSWORD", None)
                    ),
                    logger=logger,
                    session_start=session_start,
                    cfg=cfg,
                    outcomes=_outcomes,
                ))
            return _classify_connector_outcomes(
                "db_connector", _outcomes, result, error_endpoints, _recorder,
            )
        db_endpoints = _wrapped_phase(
            run_stats, "db_scanning", "db_connector",
            _run_db_phase, error_endpoints, logger,
        ) or []

        # Phase 67 RESUME-01: flush identity stage endpoints before data_at_rest begins
        # identity = aws + azure + gcp + db (dnssec/saml/kerberos run after data_at_rest in this codebase)
        _identity_eps = aws_endpoints + azure_endpoints + gcp_endpoints + db_endpoints
        _flush_stage_endpoints(cfg.output.db_path, _identity_eps, scan_run_id)
        _identity_pf = _collect_stage_partial_failures(run_stats, "identity", error_endpoints, _err_before_identity)
        if _ckpt_db:
            write_scan_checkpoint(_ckpt_db, scan_run_id, "identity",
                status="partial" if _identity_pf else "completed",
                endpoint_count=len(_identity_eps), partial_failure=bool(_identity_pf),
                error_summary=_identity_pf or None)

    # ==============================
    # Data-at-rest stage (S3, Blob, K8S, GCS, DNSSEC, SAML, Kerberos, Vault)
    # ==============================
    _err_before_dar = len(error_endpoints)  # Phase 67 RESUME-02
    if args.job_id and args.db_path:
        update_job_stage(args.db_path, args.job_id, "data_at_rest")
    # Phase 67 RESUME-01: skip data_at_rest stage if already completed in a prior run.
    _dar_protocols = ("S3", "AZURE-BLOB", "K8S", "GCS", "VAULT", "DNSSEC", "SAML",
                     "KERBEROS", "SMIME", "ADCS", "CODE_SIGNING")  # Phase 95 CSIGN-01
    if _stage_completed(_completed_stages, "data_at_rest"):
        s3_endpoints = [e for e in _resumed_endpoints if getattr(e, "protocol", "") == "S3"]
        blob_endpoints = [e for e in _resumed_endpoints if getattr(e, "protocol", "") == "AZURE-BLOB"]
        k8s_endpoints = [e for e in _resumed_endpoints if getattr(e, "protocol", "") == "K8S"]
        gcs_storage_endpoints = [e for e in _resumed_endpoints if getattr(e, "protocol", "") == "GCS"]
        dnssec_endpoints = [e for e in _resumed_endpoints if getattr(e, "protocol", "") == "DNSSEC"]
        saml_endpoints = [e for e in _resumed_endpoints if getattr(e, "protocol", "") == "SAML"]
        kerberos_endpoints = [e for e in _resumed_endpoints if getattr(e, "protocol", "") == "KERBEROS"]
        smime_endpoints = [e for e in _resumed_endpoints if getattr(e, "protocol", "") == "SMIME"]
        adcs_endpoints = [e for e in _resumed_endpoints if getattr(e, "protocol", "") == "ADCS"]
        codesign_endpoints = [e for e in _resumed_endpoints if getattr(e, "protocol", "") == "CODE_SIGNING"]  # Phase 95 CSIGN-01
        vault_endpoints = [e for e in _resumed_endpoints if getattr(e, "protocol", "") == "VAULT"]
        logger.info(
            f"Resuming: skipping data_at_rest stage "
            f"({len(s3_endpoints)} s3, {len(blob_endpoints)} blob, {len(k8s_endpoints)} k8s, "
            f"{len(gcs_storage_endpoints)} gcs, {len(dnssec_endpoints)} dnssec, "
            f"{len(saml_endpoints)} saml, {len(kerberos_endpoints)} kerberos, "
            f"{len(smime_endpoints)} smime, {len(adcs_endpoints)} adcs, "
            f"{len(codesign_endpoints)} codesign, "
            f"{len(vault_endpoints)} vault from DB)"
        )
        _record_resumed_stage_phases(run_stats, (  # Review WR-07
            "s3_scanning", "blob_scanning", "k8s_scanning", "dnssec_scanning",
            "saml_scanning", "kerberos_scanning", "smime_scanning",
            "adcs_scanning", "codesign_scanning", "vault_scanning",
        ))
    else:
        # ==============================
        # S3 object storage encryption (Phase 28, STOR-01)
        # ==============================
        def _run_s3_phase():
            _recorder = run_stats["phase_records"]
            if not cfg.connectors.enable_s3:
                return _recorder.skip("disabled-by-config", "enable_s3 is false")
            from quirk.scanner.aws_connector import _scan_s3_encryption, BOTO3_AVAILABLE, aws_target_label
            if not BOTO3_AVAILABLE:
                logger.v("boto3 failed to import (a core dependency; reinstall quirk-scanner) — S3 scanning skipped")
                return _recorder.skip("missing-extra", "boto3 failed to import (a core dependency; reinstall quirk-scanner)")
            import boto3
            _s3_endpoint = cfg.connectors.aws_endpoint_url or None
            _outcomes = TargetOutcomes(
                [aws_target_label("s3", cfg.connectors.aws_region, _s3_endpoint)]
            )
            # Review B-WR-05: a bad aws_profile raises ProfileNotFound here;
            # classify it like scan_aws_targets does (missing-credentials)
            # instead of letting _wrapped_phase record "failed".
            try:
                s3_session = boto3.Session(
                    region_name=cfg.connectors.aws_region,
                    profile_name=cfg.connectors.aws_profile,
                )
            except Exception as exc:
                _outcomes.record(
                    _outcomes.sole_target(), *outcome_for_cloud_exception(exc),
                )
                return _classify_connector_outcomes(
                    "s3_connector", _outcomes, [], error_endpoints, _recorder,
                )
            eps = _scan_s3_encryption(
                session=s3_session,
                logger=logger,
                session_start=session_start,
                endpoint_url=_s3_endpoint,
                outcomes=_outcomes,
            )
            logger.info(f"S3 scan: {len(eps)} bucket endpoints")
            return _classify_connector_outcomes(
                "s3_connector", _outcomes, eps, error_endpoints, _recorder,
            )
        s3_endpoints = _wrapped_phase(
            run_stats, "s3_scanning", "s3_connector",
            _run_s3_phase, error_endpoints, logger,
        ) or []

        # ==============================
        # Azure Blob container encryption (Phase 28, STOR-02)
        # ==============================
        def _run_blob_phase():
            _recorder = run_stats["phase_records"]
            if not cfg.connectors.enable_blob:
                return _recorder.skip("disabled-by-config", "enable_blob is false")
            from quirk.scanner.azure_connector import _scan_blob_encryption, AZURE_AVAILABLE, DefaultAzureCredential
            if not AZURE_AVAILABLE:
                logger.v("azure SDK failed to import (a core dependency; reinstall quirk-scanner) — Azure Blob scanning skipped")
                return _recorder.skip("missing-extra", "azure SDK failed to import (a core dependency; reinstall quirk-scanner)")
            if not _module_available("azure.mgmt.storage"):
                # Review A-WR-03: _scan_blob_encryption returns [] and records
                # nothing without azure-mgmt-storage ("did not answer").
                return _missing_extra_skip(
                    cfg, _recorder, "azure_blob_connector", "azure.mgmt.storage", "cloud",
                    "azure-mgmt-storage not installed (extras: cloud)", error_endpoints,
                )
            if not (cfg.connectors.azure_subscription_id or "").strip():
                logger.v("azure_subscription_id not set — Azure Blob scanning skipped")
                return _recorder.skip(
                    "no-eligible-targets", "connectors.azure_subscription_id is empty",
                )
            _outcomes = TargetOutcomes([cfg.connectors.azure_subscription_id])
            eps = _scan_blob_encryption(
                credential=DefaultAzureCredential(),
                subscription_id=cfg.connectors.azure_subscription_id,
                logger=logger,
                session_start=session_start,
                outcomes=_outcomes,
            )
            logger.info(f"Azure Blob scan: {len(eps)} container endpoints")
            return _classify_connector_outcomes(
                "azure_blob_connector", _outcomes, eps, error_endpoints, _recorder,
            )
        blob_endpoints = _wrapped_phase(
            run_stats, "blob_scanning", "azure_blob_connector",
            _run_blob_phase, error_endpoints, logger,
        ) or []

        # ==============================
        # K8S secrets inspection (Phase 29, K8S-01 / K8S-02 / K8S-03)
        # ==============================
        def _run_k8s_phase():
            _recorder = run_stats["phase_records"]
            if not cfg.connectors.enable_k8s:
                return _recorder.skip("disabled-by-config", "enable_k8s is false")
            # Review WR-03: NO pre-flight K8S_AVAILABLE / k8s_provider guards
            # here. scan_k8s_targets owns the K8S-03 invariant ("NEVER returns
            # an empty list silently") — unknown/unset provider and missing
            # SDK each emit an inaccessible-finding CryptoEndpoint that feeds
            # findings, trends, and scoring evidence. A pre-flight skip would
            # silently delete those previously-emitted signals; the phase
            # honestly records "ran" because the connector did run and emit.
            from quirk.scanner.k8s_connector import (
                K8S_AVAILABLE, SUPPORTED_PROVIDERS, scan_k8s_targets,
            )
            # 235.3 D-05: single-target connector, so the scanner records
            # against outcomes.sole_target(). EKS is recorded below with
            # extra=True so sole_target() stays unambiguous.
            _k8s_label = (
                f"k8s:{(cfg.connectors.k8s_provider or '(unset)').lower()}:"
                f"{cfg.connectors.k8s_cluster_name or '-'}"
            )
            _outcomes = TargetOutcomes([_k8s_label])
            eps = scan_k8s_targets(
                provider=cfg.connectors.k8s_provider or "",
                cluster_name=cfg.connectors.k8s_cluster_name or "",
                namespace=cfg.connectors.k8s_namespace or "default",
                kubeconfig=cfg.connectors.k8s_kubeconfig or None,
                context=cfg.connectors.k8s_context or None,
                gcp_project_id=cfg.connectors.gcp_project_id or "",
                gke_clusters=cfg.connectors.gke_clusters or [],
                azure_subscription_id=cfg.connectors.azure_subscription_id or "",
                aks_clusters=cfg.connectors.aks_clusters or [],
                logger=logger,
                session_start=session_start,
                outcomes=_outcomes,
            )
            # EKS path uses boto3 (NOT kubernetes Python client). Run alongside
            # GKE/AKS/secret enumeration when k8s_provider == "eks".
            if (cfg.connectors.k8s_provider or "").lower() == "eks":
                try:
                    from quirk.scanner.aws_connector import (
                        BOTO3_AVAILABLE,
                        _scan_eks_encryption,
                    )
                    if BOTO3_AVAILABLE:
                        import boto3 as _boto3_eks
                        _eks_session = _boto3_eks.Session(
                            region_name=getattr(cfg.connectors, "aws_region", None) or None,
                            profile_name=getattr(cfg.connectors, "aws_profile", None) or None,
                        )
                        _eks_eps = _scan_eks_encryption(
                            _eks_session, logger, session_start=session_start,
                        )
                        eps.extend(_eks_eps)
                        if any(not getattr(e, "scan_error", None) for e in _eks_eps):
                            _outcomes.record(
                                f"eks:{cfg.connectors.k8s_cluster_name or '-'}",
                                OUTCOME_ANSWERED, extra=True,
                            )
                except TargetOutcomeContractError:
                    raise
                except Exception as exc:
                    logger.v(f"EKS encryption scan unavailable: {exc}")
                    # Review B-WR-05: classify (ProfileNotFound and
                    # NoCredentialsError are missing-credentials, not unreachable).
                    _outcomes.record(
                        f"eks:{cfg.connectors.k8s_cluster_name or '-'}",
                        *outcome_for_cloud_exception(exc), extra=True,
                    )
            logger.info(f"K8S scan: {len(eps)} cluster endpoints")
            if (cfg.connectors.k8s_provider or "").strip().lower() not in SUPPORTED_PROVIDERS:
                # Review B-WR-04: K8S-03 path A is a configuration gap, not
                # missing credentials. Keep its in-band inaccessible row.
                error_endpoints.extend(
                    e for e in eps if getattr(e, "scan_error", None)
                )
                return _recorder.skip(
                    "no-eligible-targets",
                    "connectors.k8s_provider is unset or unsupported "
                    "(supported: eks, gke, aks)",
                )
            # 235.3: a missing kubernetes SDK records no outcome (K8S-03 path B
            # emits its inaccessible row in-band). Read that as missing_extra,
            # not as a misleading "did not answer". Post-scan on purpose: the
            # WR-03 design above keeps K8S-03's in-band rows, so no pre-gate.
            # Review B-CR-01: kubernetes ships in [cloud], and
            # probe_missing_extras already counts it, so _missing_extra_*
            # adds no second row.
            if not K8S_AVAILABLE and not _outcomes.items.get(_k8s_label):
                if any(o.kind == OUTCOME_ANSWERED for o in _outcomes.resolved()):
                    # EKS answered via boto3: its rows are real evidence, so
                    # the phase ran. The path-B row stays in-band in eps.
                    _missing_extra_note(
                        cfg, "k8s_connector", "kubernetes", "cloud", error_endpoints,
                    )
                    return eps
                error_endpoints.extend(
                    e for e in eps if getattr(e, "scan_error", None)
                )
                return _missing_extra_skip(
                    cfg, _recorder, "k8s_connector", "kubernetes", "cloud",
                    "kubernetes SDK not installed (extras: cloud)", error_endpoints,
                )
            return _classify_connector_outcomes(
                "k8s_connector", _outcomes, eps, error_endpoints, _recorder,
            )
        k8s_endpoints = _wrapped_phase(
            run_stats, "k8s_scanning", "k8s_connector",
            _run_k8s_phase, error_endpoints, logger,
        ) or []

        # ==============================
        # GCS bucket encryption re-use (Phase 28, STOR-03 — zero API call invariant)
        # ==============================
        gcs_storage_endpoints = []
        with _phase_timer(run_stats, "gcs_storage_reuse"):
            gcs_storage_endpoints = _process_gcs_storage_encryption(gcp_endpoints, logger=logger)
            if gcs_storage_endpoints:
                logger.info(f"GCS storage re-use: {len(gcs_storage_endpoints)} derived endpoints")

        # ── DNSSEC scanning ─────────────────────────────────────
        def _run_dnssec_phase():
            _recorder = run_stats["phase_records"]
            if not cfg.connectors.enable_dnssec:
                return _recorder.skip("disabled-by-config", "enable_dnssec is false")
            if not cfg.connectors.dnssec_targets:
                return _recorder.skip("no-eligible-targets", "connectors.dnssec_targets is empty")
            _outcomes = TargetOutcomes(cfg.connectors.dnssec_targets)
            eps = scan_dnssec_targets(
                targets=cfg.connectors.dnssec_targets,
                timeout=cfg.scan.timeouts.dnssec_seconds,
                logger=logger,
                session_start=session_start,
                resolver=getattr(cfg.connectors, "dnssec_resolver", None),
                outcomes=_outcomes,
            )
            logger.info("DNSSEC scan: %d endpoints from %d targets",
                        len(eps), len(cfg.connectors.dnssec_targets))
            return _classify_connector_outcomes(
                "dnssec_scanner", _outcomes, eps, error_endpoints, _recorder,
            )
        dnssec_endpoints = _wrapped_phase(
            run_stats, "dnssec_scanning", "dnssec_scanner",
            _run_dnssec_phase, error_endpoints, logger,
        ) or []

        # ── SAML/OIDC scanning ────────────────────────────────────
        def _run_saml_phase():
            _recorder = run_stats["phase_records"]
            if not cfg.connectors.enable_saml:
                return _recorder.skip("disabled-by-config", "enable_saml is false")
            if not cfg.connectors.saml_targets:
                return _recorder.skip("no-eligible-targets", "connectors.saml_targets is empty")
            from quirk.scanner.saml_scanner import scan_saml_targets
            _outcomes = TargetOutcomes(cfg.connectors.saml_targets)
            eps = scan_saml_targets(
                targets=cfg.connectors.saml_targets,
                timeout=cfg.scan.timeouts.saml_seconds,
                logger=logger,
                session_start=session_start,
                allow_internal_targets=cfg.security.allow_internal_targets,
                outcomes=_outcomes,
            )
            logger.info("SAML scan: %d endpoints from %d targets",
                        len(eps), len(cfg.connectors.saml_targets))
            return _classify_connector_outcomes(
                "saml_scanner", _outcomes, eps, error_endpoints, _recorder,
            )
        saml_endpoints = _wrapped_phase(
            run_stats, "saml_scanning", "saml_scanner",
            _run_saml_phase, error_endpoints, logger,
        ) or []

        # ── Kerberos scanning ────────────────────────────────────
        def _run_kerberos_phase():
            _recorder = run_stats["phase_records"]
            if not cfg.connectors.enable_kerberos:
                return _recorder.skip("disabled-by-config", "enable_kerberos is false")
            if not cfg.connectors.kerberos_targets:
                return _recorder.skip("no-eligible-targets", "connectors.kerberos_targets is empty")
            from quirk.scanner.kerberos_scanner import scan_kerberos_targets, IMPACKET_AVAILABLE
            if not IMPACKET_AVAILABLE:
                # Review B-CR-02: the scanner returns [] and records nothing,
                # which would read "failed / did not answer".
                return _missing_extra_skip(
                    cfg, _recorder, "kerberos_scanner", "impacket", "identity",
                    "impacket not installed (extras: identity)", error_endpoints,
                )
            _outcomes = TargetOutcomes(cfg.connectors.kerberos_targets)
            eps = scan_kerberos_targets(
                targets=cfg.connectors.kerberos_targets,
                timeout=cfg.scan.timeouts.kerberos_seconds,
                principal=cfg.connectors.kerberos_probe_principal,
                logger=logger,
                session_start=session_start,
                outcomes=_outcomes,
            )
            logger.info("Kerberos scan: %d endpoints from %d targets",
                        len(eps), len(cfg.connectors.kerberos_targets))
            return _classify_connector_outcomes(
                "kerberos_scanner", _outcomes, eps, error_endpoints, _recorder,
            )
        kerberos_endpoints = _wrapped_phase(
            run_stats, "kerberos_scanning", "kerberos_scanner",
            _run_kerberos_phase, error_endpoints, logger,
        ) or []

        # ── S/MIME LDAP scanning (Phase 79 SMIME-01) ──────────────────
        # Phase 173 D-03: smime borrows ldap3 from the adcs/identity extras group
        # (pyproject.toml has no dedicated [smime] group). Probe availability up
        # front so an absent ldap3 emits the documented missing-extra signal
        # instead of the bare log.warning() inside smime_scanner.py.
        cfg_smime_skip = _smime_missing_extra(
            getattr(cfg.connectors, "enable_smime", False), error_endpoints,
        )

        def _run_smime_phase():
            _recorder = run_stats["phase_records"]
            if not getattr(cfg.connectors, "enable_smime", False):
                return _recorder.skip("disabled-by-config", "enable_smime is false")
            if cfg_smime_skip:
                return _recorder.skip("missing-extra", "ldap3 not installed (extras: adcs)")
            if not getattr(cfg.connectors, "smime_targets", None):
                return _recorder.skip("no-eligible-targets", "connectors.smime_targets is empty")
            from quirk.scanner.smime_scanner import scan_smime_targets
            _outcomes = TargetOutcomes(cfg.connectors.smime_targets)
            eps = scan_smime_targets(
                targets=cfg.connectors.smime_targets,
                timeout=getattr(cfg.connectors, "smime_timeout", 10),
                logger=logger,
                session_start=session_start,
                search_base=getattr(cfg.connectors, "smime_search_base", None),
                outcomes=_outcomes,
            )
            logger.info("SMIME scan: %d endpoints from %d targets",
                        len(eps), len(cfg.connectors.smime_targets))
            return _classify_connector_outcomes(
                "smime_scanner", _outcomes, eps, error_endpoints, _recorder,
            )
        smime_endpoints = _wrapped_phase(
            run_stats, "smime_scanning", "smime_scanner",
            _run_smime_phase, error_endpoints, logger,
        ) or []

        # ── AD CS LDAP scanning (Phase 80 ADCS-01) ────────────────────
        # Phase 173 D-03: adcs's ldap3 dependency ships under the [adcs] extras
        # group. Probe availability up front so an absent ldap3 emits the
        # documented missing-extra signal instead of the bare log.warning()
        # inside adcs_scanner.py.
        cfg_adcs_skip = _adcs_missing_extra(
            getattr(cfg.connectors, "enable_adcs", False), error_endpoints,
        )

        def _run_adcs_phase():
            _recorder = run_stats["phase_records"]
            if not getattr(cfg.connectors, "enable_adcs", False):
                return _recorder.skip("disabled-by-config", "enable_adcs is false")
            if cfg_adcs_skip:
                return _recorder.skip("missing-extra", "ldap3 not installed (extras: adcs)")
            if not getattr(cfg.connectors, "adcs_targets", None):
                return _recorder.skip("no-eligible-targets", "connectors.adcs_targets is empty")
            from quirk.scanner.adcs_scanner import scan_adcs_targets
            _insecure_pw = getattr(cfg.connectors, "adcs_allow_insecure_password", False)
            if not isinstance(_insecure_pw, bool):
                logger.warning(
                    "connectors.adcs_allow_insecure_password must be true or false "
                    "without quotes; it was ignored and stays off"
                )
            _outcomes = TargetOutcomes(cfg.connectors.adcs_targets)
            eps = scan_adcs_targets(
                targets=cfg.connectors.adcs_targets,
                timeout=getattr(cfg.connectors, "adcs_timeout", 10),
                logger=logger,
                session_start=session_start,
                search_base=getattr(cfg.connectors, "adcs_search_base", None),
                user=getattr(cfg.connectors, "adcs_user", None),
                password=(
                    getattr(cfg.connectors, "adcs_password", None)
                    or os.environ.get("QUIRK_ADCS_PASSWORD", None)
                ),
                ca_file=getattr(cfg.connectors, "adcs_ca_file", None),
                allow_insecure_password=_insecure_pw is True,
                outcomes=_outcomes,
            )
            logger.info("ADCS scan: %d endpoints from %d targets",
                        len(eps), len(cfg.connectors.adcs_targets))
            return _classify_connector_outcomes(
                "adcs_scanner", _outcomes, eps, error_endpoints, _recorder,
            )
        adcs_endpoints = _wrapped_phase(
            run_stats, "adcs_scanning", "adcs_scanner",
            _run_adcs_phase, error_endpoints, logger,
        ) or []

        # ── Code-signing certificate inventory (Phase 95 CSIGN-01) ───────────────
        # IMPORTANT: runs AFTER tls_endpoints is populated so the TLS EKU path
        # (scan_codesign_from_tls_endpoints) can operate on already-captured certs.
        def _run_codesign_phase():
            _recorder = run_stats["phase_records"]
            if not (getattr(args, "inventory_code_signing", False)
                    or bool(getattr(cfg.connectors, "enable_codesign", False))):
                return _recorder.skip(
                    "disabled-by-config",
                    "neither --inventory-code-signing nor connectors.enable_codesign is set",
                )
            from quirk.scanner.codesign_scanner import (
                LDAP3_AVAILABLE,
                scan_codesign_from_ldap,
                scan_codesign_from_tls_endpoints,
            )
            ldap_eps = []
            _outcomes = None
            _ldap_missing = None
            if getattr(cfg.connectors, "codesign_targets", None) and not LDAP3_AVAILABLE:
                # Review B-CR-02: without ldap3 the LDAP scanner returns [] and
                # records nothing; signal the missing extra instead of "failed".
                _ldap_missing = "ldap3 not installed (extras: adcs)"
                _missing_extra_note(
                    cfg, "codesign_scanner", "ldap3", "adcs", error_endpoints,
                )
            elif getattr(cfg.connectors, "codesign_targets", None):
                # 235.3 D-03: sink only for the LDAP path. The TLS-EKU path below
                # is in-process and exempt (P-03): it records no outcomes.
                _outcomes = TargetOutcomes(cfg.connectors.codesign_targets)
                ldap_eps = scan_codesign_from_ldap(
                    targets=cfg.connectors.codesign_targets,
                    timeout=getattr(cfg.connectors, "codesign_timeout", 10),
                    logger=logger,
                    session_start=session_start,
                    search_base=getattr(cfg.connectors, "codesign_search_base", None),
                    outcomes=_outcomes,
                )
                logger.info("CODE_SIGNING LDAP scan: %d endpoints from %d targets",
                            len(ldap_eps), len(cfg.connectors.codesign_targets))
            # In-process TLS EKU check — no new network I/O (CSIGN-01 TLS source)
            tls_eps = scan_codesign_from_tls_endpoints(
                tls_endpoints,
                session_start=session_start,
                logger=logger,
            )
            logger.info("CODE_SIGNING TLS-EKU check: %d CODE_SIGNING endpoints from %d TLS endpoints",
                        len(tls_eps), len(tls_endpoints))
            if _ldap_missing is not None and not tls_eps:
                return _recorder.skip("missing-extra", _ldap_missing)
            if _outcomes is None:
                return ldap_eps + tls_eps
            if tls_eps:
                # Review B-WR-03: in-process TLS-EKU results are real evidence,
                # so the phase ran (D-03). Count them as an answered leg so the
                # classifier takes its ran path: one target_unanswered row per
                # silent LDAP target, never a skip advisory for a ran phase.
                _outcomes.record("tls-eku", OUTCOME_ANSWERED, extra=True)
            _classified = _classify_connector_outcomes(
                "codesign_scanner", _outcomes, ldap_eps, error_endpoints, _recorder,
            )
            if _classified is _PHASE_SKIPPED:
                return _classified
            return _classified + tls_eps
        codesign_endpoints = _wrapped_phase(
            run_stats, "codesign_scanning", "codesign_scanner",
            _run_codesign_phase, error_endpoints, logger,
        ) or []

        # ── Vault scanning (Phase 30, VAULT-01/02/03) ─────────────────────────────
        def _run_vault_phase():
            _recorder = run_stats["phase_records"]
            if not cfg.connectors.enable_vault:
                return _recorder.skip("disabled-by-config", "enable_vault is false")
            from quirk.scanner.vault_connector import (
                scan_vault_targets,
                HVAC_AVAILABLE,
            )
            if not HVAC_AVAILABLE:
                logger.v("hvac not installed -- pip install 'quirk-scanner[cloud]' to enable Vault scanning")
                return _recorder.skip("missing-extra", "hvac not installed (extras: cloud)")
            if not (cfg.connectors.vault_addr or os.environ.get("VAULT_ADDR")):
                logger.v("vault_addr not set -- Vault scanning skipped")
                return _recorder.skip(
                    "no-eligible-targets",
                    "connectors.vault_addr / VAULT_ADDR is not set",
                )
            # Phase 192 / OBS-01: vault_token is genuinely required (Phase 72 D-22 /
            # WR-09 — no implicit env fallback inside vault_connector itself). Derive
            # presence from the same helper the pre-flight config panel uses so the
            # two surfaces can never disagree.
            if not credential_is_set(
                "connectors", "vault_token", cfg.connectors.vault_token,
            ):
                logger.v("vault_token not set -- Vault scanning skipped")
                # 235.3 P-01: count this skip in the score like every other
                # missing-credentials skip.
                _emit_coverage_skip_advisory(
                    "vault_connector", "missing-credentials",
                    "connectors.vault_token / VAULT_TOKEN not set", error_endpoints,
                )
                return _recorder.skip(
                    "missing-credentials",
                    "connectors.vault_token / VAULT_TOKEN not set",
                )
            # Phase 72 D-22 / WR-09: connector requires explicit token now (no implicit
            # env fallback inside vault_connector). Source the token here at the caller
            # boundary — config takes precedence; VAULT_TOKEN env is the operator override.
            _vault_token = cfg.connectors.vault_token or os.environ.get("VAULT_TOKEN", "")
            _vault_addr = (cfg.connectors.vault_addr
                           or os.environ.get("VAULT_ADDR", ""))
            _outcomes = TargetOutcomes([_vault_addr])
            eps = scan_vault_targets(
                vault_addr=_vault_addr,
                token=_vault_token,
                transit_mount=cfg.connectors.vault_transit_mount or "transit",
                tls_verify=cfg.connectors.vault_tls_verify,
                logger=logger,
                session_start=session_start,
                cfg=cfg,
                outcomes=_outcomes,
            )
            logger.info("Vault scan: %d endpoints", len(eps))
            return _classify_connector_outcomes(
                "vault_connector", _outcomes, eps, error_endpoints, _recorder,
            )
        vault_endpoints = _wrapped_phase(
            run_stats, "vault_scanning", "vault_connector",
            _run_vault_phase, error_endpoints, logger,
        ) or []

        # Phase 67 RESUME-01: flush data_at_rest stage endpoints before broker_email begins
        _dar_eps = s3_endpoints + blob_endpoints + k8s_endpoints + gcs_storage_endpoints + dnssec_endpoints + saml_endpoints + kerberos_endpoints + smime_endpoints + adcs_endpoints + vault_endpoints
        _flush_stage_endpoints(cfg.output.db_path, _dar_eps, scan_run_id)
        _dar_pf = _collect_stage_partial_failures(run_stats, "data_at_rest", error_endpoints, _err_before_dar)
        if _ckpt_db:
            write_scan_checkpoint(_ckpt_db, scan_run_id, "data_at_rest",
                status="partial" if _dar_pf else "completed",
                endpoint_count=len(_dar_eps), partial_failure=bool(_dar_pf),
                error_summary=_dar_pf or None)

    # ── Email + Broker stage (Phase 32 + 33) ─────────────────────
    _err_before_broker = len(error_endpoints)  # Phase 67 RESUME-02
    # Phase 67 RESUME-01: skip broker_email stage if already completed in a prior run.
    if _stage_completed(_completed_stages, "broker_email"):
        # Phase 265 D-11: filter on the scanners' own exported label sets.
        email_endpoints, kafka_endpoints, rabbit_endpoints, redis_endpoints = (
            _restore_broker_email_rows(_resumed_endpoints)
        )
        all_broker_eps = kafka_endpoints + rabbit_endpoints + redis_endpoints
        logger.info(
            f"Resuming: skipping broker_email stage "
            f"({len(email_endpoints)} email, {len(kafka_endpoints)} kafka, "
            f"{len(rabbit_endpoints)} rabbit, {len(redis_endpoints)} redis from DB)"
        )
        _record_resumed_stage_phases(run_stats, (  # Review WR-07
            "email_scanning", "broker_scanning",
        ))
    else:
        email_endpoints = []
        # Phase 41 / D-12: probe optional-extra availability and emit advisory if missing.
        if cfg.connectors.enable_email:
            from quirk.scanner import email_scanner as _email_mod
            if _sslyze_absent(_email_mod):
                _emit_missing_extra_advisory(
                    "email_scanner", "motion", error_endpoints,
                    message="sslyze failed to import (a core dependency; reinstall quirk-scanner)",
                )
                cfg_email_skip = True
            else:
                cfg_email_skip = False
        else:
            cfg_email_skip = True

        # Phase 67 / D-04: email phase now uses _wrapped_phase for uniform error capture.
        # cfg_email_skip and _emit_missing_extra_advisory() call above remain before the
        # _run_email_phase def — correct ordering preserved.
        # Phase 265 D-08: email hosts are the TLS-candidate hosts plus every other
        # target host with an open scanned port (_derive_email_hosts). D-09: target
        # hosts left out are disclosed by one ADVISORY row (email_hosts_not_probed).
        # That row travels in email_endpoints, never error_endpoints: an
        # error_endpoints row here would be counted by
        # _collect_stage_partial_failures and mark broker_email `partial`, and a
        # configuration limit is not a failed probe. It is kept in a holder so it
        # survives the skip sentinel when no host is eligible.
        _email_not_probed_rows: List[CryptoEndpoint] = []

        # 235.3 P-03: email_scanning probes speculative default ports; exempt from the D-03 ran-vs-skipped rule.
        def _run_email_phase():
            _recorder = run_stats["phase_records"]
            if not cfg.connectors.enable_email:
                return _recorder.skip("disabled-by-config", "enable_email is false")
            if cfg_email_skip:
                return _recorder.skip("missing-extra", "sslyze failed to import (a core dependency; reinstall quirk-scanner)")
            email_hosts, not_probed_hosts = _derive_email_hosts(
                tls_targets, confirmed_open_ports, targets,
            )
            _not_probed = _build_email_not_probed_advisory(not_probed_hosts)
            if _not_probed is not None:
                logger.warning(_not_probed.scan_error)
                _email_not_probed_rows.append(_not_probed)
            if not email_hosts:
                return _recorder.skip("no-eligible-targets", "no live hosts found by the port scan to probe for mail")
            eps = scan_email_targets(
                hosts=email_hosts,
                timeout=cfg.scan.timeouts.email_seconds,
                logger=logger,
                session_start=session_start,
                motion_concurrency=cfg.scan.motion_concurrency,
            )
            _n_eps = sum(1 for e in eps if getattr(e, "protocol", None) != "ADVISORY")
            logger.info(f"Email scan: {_n_eps} endpoints from {len(email_hosts)} hosts")
            return eps
        email_endpoints = (_wrapped_phase(
            run_stats, "email_scanning", "email_scanner",
            _run_email_phase, error_endpoints, logger,
        ) or []) + _email_not_probed_rows

        # ── Broker TLS scanning (Phase 33) ────────────────────────
        kafka_endpoints = []
        rabbit_endpoints = []
        redis_endpoints = []
        # Phase 41 / D-12; Phase 173 D-03: probe optional-extra availability — broker
        # depends on the [motion] extra (sslyze + kafka-python + redis). Any of the
        # three being absent means broker cannot do its full job, so ANY of
        # SSLYZE_AVAILABLE / KAFKA_AVAILABLE / REDIS_AVAILABLE being False emits the
        # canonical advisory and skips the phase rather than crashing on import.
        # getattr(..., True) degrades to "available" if a flag is ever renamed, so a
        # rename fails open (no false advisory) rather than crashing.
        # Phase 247 D-19: the sslyze leg fires only for a genuinely absent sslyze
        # (_sslyze_absent); a broken one runs the phase and records scanner_error rows.
        cfg_broker_skip = _broker_missing_extra(
            cfg.connectors.enable_broker, error_endpoints,
        )
        # Phase 265 review iteration 2 WR-01: the Redis (host, port) pairs the
        # broker stage would probe before skip_pairs, filled once its host
        # list is known; read by _attach_broker_scan_json below.
        _redis_task_pairs = set()
        # Phase 277 D-02: the broker notice. Kept in a holder so it survives the
        # skip sentinel; it joins the rabbit list only AFTER _attach_broker_scan_json,
        # so it is never a broker probe row or probe-health evidence.
        _broker_not_probed_rows: List[CryptoEndpoint] = []

        def _run_broker_phase():
            _recorder = run_stats["phase_records"]
            # The flag is read here, not only in the helper: the connector backstop
            # test derives each phase's enable flag from its own guard.
            if not cfg.connectors.enable_broker or cfg_broker_skip:
                return _broker_gate_skip(
                    _recorder, cfg.connectors.enable_broker, cfg_broker_skip)
            # Phase 190 / TRIAGE-06 / RQ-1: union tls_targets-derived hosts with
            # explicit connectors.broker_targets hosts, so a host declared ONLY in
            # broker_targets (contributing no tls_targets entry) still reaches the
            # drivers — additive, not exclusive.
            # Phase 265 review WR-02: fingerprint-born REDIS-PLAIN hosts join
            # the union, so a Redis-only host keeps its default-port probes.
            broker_hosts, port_overrides, explicit_reachable_pairs = _build_broker_scan_inputs(
                _broker_seed_targets(tls_targets, inventory_endpoints),
                cfg.connectors.broker_targets,
            )
            # Phase 277 D-01/D-02 (DETECT-15): every target host the fingerprint
            # stage found open on any port joins the list after today's hosts
            # (a broker-only host has no TLS port). Those added hosts are
            # speculative: no credential, a TLS row only on the family's own
            # greeting. Target hosts left out are named by one notice, kept
            # when the phase is skipped.
            broker_hosts, speculative_hosts, _not_probed_hosts = _derive_broker_hosts(
                broker_hosts, confirmed_open_ports, targets,
                _discovery_responded_no_open,
            )
            # Review D-40: on a resumed scan the open-port list of the interrupted run
            # is gone, so the notice says "on record", not "found".
            _not_probed = _build_broker_not_probed_advisory(
                _not_probed_hosts,
                "resumed" if _stage_completed(_completed_stages, "inventory") else "ran",
            )
            if _not_probed is not None:
                logger.warning(_not_probed.scan_error)
                _broker_not_probed_rows.append(_not_probed)
            if not broker_hosts:
                return _recorder.skip(
                    "no-eligible-targets",
                    "no target host with an open port, no TLS-scanned host and "
                    "connectors.broker_targets is empty",
                )
            _redis_task_pairs.update(redis_probe_pairs(broker_hosts, port_overrides))
            k = scan_kafka_targets(
                hosts=broker_hosts,
                timeout=cfg.scan.timeouts.broker_seconds,
                profile=scan_profile,
                logger=logger,
                session_start=session_start,
                motion_concurrency=cfg.scan.motion_concurrency,
                port_overrides=port_overrides,
                speculative_hosts=speculative_hosts,
            )
            r = scan_rabbitmq_targets(
                hosts=broker_hosts,
                azure_namespaces=cfg.connectors.broker_azure_namespaces,
                sqs_regions=cfg.connectors.broker_sqs_regions,
                timeout=cfg.scan.timeouts.broker_seconds,
                logger=logger,
                session_start=session_start,
                security=cfg.security,
                broker_credentials=cfg.broker_credentials,
                motion_concurrency=cfg.scan.motion_concurrency,
                port_overrides=port_overrides,
                speculative_hosts=speculative_hosts,
            )
            rd = scan_redis_targets(
                hosts=broker_hosts,
                timeout=cfg.scan.timeouts.broker_seconds,
                logger=logger,
                session_start=session_start,
                motion_concurrency=cfg.scan.motion_concurrency,
                port_overrides=port_overrides,
                # Phase 265 D-15a: pairs the fingerprint stage already
                # recorded as REDIS-PLAIN are not probed a second time.
                skip_pairs=_redis_plain_pairs(inventory_endpoints),
                speculative_hosts=speculative_hosts,
            )
            # Review CR-01: one api-error row per (host, port) across the
            # drivers, on the ran path as well as the skip path.
            k, r, rd = _dedupe_broker_api_error_rows(
                k, r, rd, port_overrides=port_overrides)
            # T-190-03: an explicitly named (host, port) target that produced no
            # endpoint anywhere gets an operator-visible advisory; speculative
            # default-port probes finding nothing stay silent (D-03) — these are
            # different signals and must not share one silence policy.
            unreached = build_unreached_target_advisories(
                explicit_reachable_pairs, k + r + rd, session_start,
            )
            # IN-01: log BEFORE folding advisories into r, so rabbit= reports
            # only real RabbitMQ endpoints and advisories are counted once.
            logger.info(
                f"Broker scan: kafka={len(k)} rabbit={len(r)} redis={len(rd)} "
                f"advisories={len(unreached)}"
            )
            # 235.3 P-03: D-03 applies only to explicit broker_targets pairs;
            # with none configured the phase keeps today's behaviour.
            if explicit_reachable_pairs:
                _classified = _classify_broker_outcomes(
                    explicit_reachable_pairs, k, r, rd, unreached,
                    error_endpoints, _recorder,
                )
                if _classified is _PHASE_SKIPPED:
                    return _classified
            r = r + unreached
            return (k, r, rd)
        _broker_result = _wrapped_phase(
            run_stats, "broker_scanning", "broker_scanner",
            _run_broker_phase, error_endpoints, logger,
        )
        if isinstance(_broker_result, tuple) and len(_broker_result) == 3:
            kafka_endpoints, rabbit_endpoints, redis_endpoints = _broker_result
        # else: BaseException captured — error_endpoints already records the failure.

        # broker_scan_json aggregation (Phase 33 / D-12, D-14; Phase 265 D-15a)
        all_broker_eps = kafka_endpoints + rabbit_endpoints + redis_endpoints
        # Phase 265 D-15a: fingerprint-born REDIS-PLAIN rows are evidence
        # candidates only when the broker stage actually ran.
        _fp_redis_rows = (
            [e for e in inventory_endpoints if getattr(e, "protocol", None) == "REDIS-PLAIN"]
            if isinstance(_broker_result, tuple) else []
        )
        _evidence_ep = _attach_broker_scan_json(
            kafka_endpoints, rabbit_endpoints, redis_endpoints, session_start,
            fingerprint_redis=_fp_redis_rows,
            redis_probe_pairs=frozenset(_redis_task_pairs),
        )

        rabbit_endpoints = rabbit_endpoints + _broker_not_probed_rows
        all_broker_eps = kafka_endpoints + rabbit_endpoints + redis_endpoints

        # Phase 67 RESUME-01: flush broker_email stage endpoints
        _broker_email_eps = email_endpoints + kafka_endpoints + rabbit_endpoints + redis_endpoints
        # Phase 265 D-15a: a fingerprint-born row chosen as the evidence row is
        # re-flushed so its DB row gains broker_scan_json (merge by id).
        if _evidence_ep is not None and any(_evidence_ep is e for e in _fp_redis_rows):
            _broker_email_eps = _broker_email_eps + [_evidence_ep]
        _flush_stage_endpoints(cfg.output.db_path, _broker_email_eps, scan_run_id)
        _broker_pf = _collect_stage_partial_failures(run_stats, "broker_email", error_endpoints, _err_before_broker)
        if _ckpt_db:
            write_scan_checkpoint(_ckpt_db, scan_run_id, "broker_email",
                status="partial" if _broker_pf else "completed",
                endpoint_count=len(_broker_email_eps), partial_failure=bool(_broker_pf),
                error_summary=_broker_pf or None)

    # Phase 94 / TOKEN-02: classify the operator-supplied bearer credential into the CBOM.
    # Passive — the JWT header is decoded UNVERIFIED for its declared algorithm only; the
    # raw token never reaches a CryptoEndpoint, the DB, or the CBOM (only the alg string).
    bearer_token_endpoints = _bearer_token_endpoints(cred_ctx, cfg)

    endpoints = (inventory_endpoints + tls_endpoints + ssh_endpoints
                 + pqc_endpoints                                    # Phase 90 PQC-02
                 + jwt_endpoints + container_endpoints + source_endpoints
                 + openapi_endpoints                                # Phase 94 SPEC-01
                 + fuzz_endpoints                                   # Phase 278 D-55
                 + bearer_token_endpoints                           # Phase 94 TOKEN-02
                 + aws_endpoints + azure_endpoints + gcp_endpoints
                 + db_endpoints
                 + s3_endpoints + blob_endpoints + gcs_storage_endpoints
                 + k8s_endpoints
                 + dnssec_endpoints + saml_endpoints + kerberos_endpoints
                 + smime_endpoints
                 + adcs_endpoints
                 + codesign_endpoints                              # Phase 95 CSIGN-01
                 + vault_endpoints
                 + email_endpoints
                 + kafka_endpoints + rabbit_endpoints + redis_endpoints
                 # Phase 41 / D-12 + D-14: missing-extra advisory rows and
                 # BaseException-captured rows flow into reports / DB persist.
                 + error_endpoints)
    # Phase 265 D-15a: one REDIS-PLAIN row per (host, port) on the live and
    # the resume path (a both-complete resume restores the fingerprint row
    # through the inventory and the broker filter).
    endpoints = _dedupe_redis_plain_rows(endpoints)

    # ==============================
    # Findings + persistence + reports
    # ==============================
    # Phase 278 D-36: the stored session key is on every row BEFORE findings are
    # derived, with or without a database path (_flush_stage_endpoints stamps only
    # when one is set), so the CLI dedupes an OPENAPI plaintext row against the
    # fuzzer's http_creds row of the same scan exactly as the dashboard does.
    _stamp_scan_session(endpoints, scan_run_id)

    with _phase_timer(run_stats, "risk_engine"):
        # Phase 228 D-25: one shared composer runs evaluate_endpoints plus the
        # email (Phase 32), broker (Phase 33), code-signing (Phase 99) and SAML
        # identity (Phase 210) evaluators, so report/merge/notify share one
        # definition of "the report's findings".
        findings = derive_report_findings(endpoints, cfg)

    with _phase_timer(run_stats, "db_persist"):
        # RVW-003: stamp the stored session key on every endpoint before the
        # final persist — covers rows produced by stages that never call
        # _flush_stage_endpoints (and backfills any missing scanned_at, which
        # would otherwise make the row invisible to Scan History and Trends).
        _stamp_scan_session(endpoints, scan_run_id)
        with get_session(cfg.output.db_path) as session:
            for ep in endpoints:
                # CR-03: use merge() instead of add() so that detached resumed
                # endpoints (which already have a PK from a prior flush) are
                # UPDATE'd rather than INSERT'd, avoiding IntegrityError on resume.
                session.merge(ep)
            session.commit()

    # Phase 179 Plan 03: write remediation items + constituent fingerprints
    # explicitly at scan time (never recomputed at read time — that IS the
    # defect this closes). Placed AFTER db_persist so endpoint rows and their
    # scan_run_id stamps already exist, and BEFORE reporting so any future
    # surface reads populated tables. Import is lazy so a partial install
    # cannot break run_scan.py at import time, matching write_reports'
    # collaborator-import style. Advisory bookkeeping: must never fail a scan.
    # 229-REVIEW CR-02: read by the closure_verify gate below.
    _remediation_counters: Dict[str, int] = {}
    with _phase_timer(run_stats, "remediation_persist") as _remediation_timer:
        if not scan_run_id or not cfg.output.db_path:
            # Phase 173 D-02: no phantom timings_sec key for a phase that did
            # no real work.
            _remediation_timer.mark_skipped()
        else:
            from quirk.intelligence.remediation_persist import persist_remediation_snapshot
            _remediation_counters = persist_remediation_snapshot(
                cfg.output.db_path, scan_run_id, endpoints, findings
            )
            logger.info(
                "remediation_persist: items=%d fingerprints=%d skipped=%d",
                _remediation_counters.get("items", 0),
                _remediation_counters.get("fingerprints", 0),
                _remediation_counters.get("skipped_findings", 0),
            )

    # Phase 179 Plan 04: persist the scan's scope signature — port scope,
    # profile, optional extras present, credential presence, sensor set, and
    # per-family probe health — at scan COMPLETION, so Phase 180 can refuse
    # closure across incomparable scans. Placed AFTER remediation_persist,
    # BEFORE reporting (tests/test_scan_scope_signature.py pins this call-site
    # ordering). A crashed scan writes no row at all: Phase 180 must treat a
    # missing signature as not-comparable, never comparable-by-default. Lazy
    # import mirrors remediation_persist's collaborator-import style.
    with _phase_timer(run_stats, "scope_signature") as _scope_sig_timer:
        if not scan_run_id or not cfg.output.db_path:
            _scope_sig_timer.mark_skipped()
        else:
            from quirk.intelligence.scope_signature import persist_scope_signature
            _scope_digest = persist_scope_signature(
                cfg.output.db_path, scan_run_id, cfg, endpoints, run_stats
            )
            logger.info("scope_signature: digest=%s", _scope_digest)

    # Phase 258 CAL-01 D-01 / A-04: record the calibration this scan is scored
    # under (profile + applied calibration_overrides, after --score-profile),
    # from calibration_from_cfg(cfg), the same normalisation the report writer
    # scores with. This is the one write point for CLI, dashboard job,
    # scheduled and sensor-local scans: all four execute run_scan.main(). It
    # sits next to the scope signature because both are per-scan facts written
    # at scan completion into cfg.output.db_path, before closure and reporting.
    # Advisory bookkeeping: a failure logs and leaves no row, which every read
    # surface discloses as "calibration not recorded" (D-03); it never fails
    # the scan.
    with _phase_timer(run_stats, "calibration_record") as _calibration_timer:
        if not scan_run_id or not cfg.output.db_path:
            _calibration_timer.mark_skipped()
        else:
            try:
                from quirk.intelligence.calibration import (
                    calibration_from_cfg,
                    record_scan_calibration,
                )
                _cal_profile, _cal_overrides = calibration_from_cfg(cfg)
                with get_session(cfg.output.db_path) as _cal_session:
                    record_scan_calibration(
                        _cal_session, scan_run_id, _cal_profile, _cal_overrides
                    )
                    _cal_session.commit()
                logger.info(
                    "calibration_record: profile=%s overrides=%s",
                    _cal_profile, "yes" if _cal_overrides else "none",
                )
            except Exception:  # noqa: BLE001 — must never fail a scan
                logger.exception(
                    "calibration_record: failed to record calibration for scan_run_id=%s",
                    scan_run_id,
                )

    # Phase 180 Plan 06 (CLOSE-01): compute two-sided closure for this scan
    # against its selected prior scan. Placed AFTER scope_signature because
    # closure READS the row that block just wrote (the scope signature is
    # written at scan COMPLETION, and closure needs both the current scan's
    # endpoints and its own just-persisted signature to establish
    # comparability) — and BEFORE reporting, so any future surface (Phase
    # 181) reads populated closure state. A missing or incomparable
    # signature makes the scan NOT-COMPARABLE and yields `not_observed`
    # counters, never an error (see quirk/intelligence/closure.py's
    # comparability ladder). This is advisory bookkeeping layered on
    # already-persisted scan data and must NEVER be able to fail a scan —
    # mirrors remediation_persist's and scope_signature's collaborator-import
    # and mark_skipped() style exactly. The read-time burndown aggregation
    # (see quirk/intelligence/burndown.py) is intentionally NOT called here
    # (D-38) — it has nothing to persist, and calling it during the scan
    # would compute a value nothing consumes until Phase 181 wires a
    # surface to it.
    # Phase 181 SURF-01: initialized here so write_reports() always receives
    # either the computed dict or None (closure phase skipped/failed) — never
    # an undefined name.
    _closure_counters = None
    with _phase_timer(run_stats, "closure_verify") as _closure_timer:
        if not scan_run_id or not cfg.output.db_path:
            # Phase 173 D-02: no phantom timings_sec key for a phase that did
            # no real work.
            _closure_timer.mark_skipped()
        elif _remediation_counters.get("failed"):
            # 229-REVIEW CR-02: the remediation snapshot failed, so this scan
            # has no fingerprint rows. Closure would read that as "every prior
            # finding is gone" and publish closures nobody observed.
            _closure_timer.mark_skipped()
            logger.warning(
                "closure_verify: skipped - remediation snapshot failed for scan_run_id=%s",
                scan_run_id,
            )
        else:
            try:
                from quirk.intelligence.closure import compute_closure
                _closure_counters = compute_closure(cfg.output.db_path, scan_run_id, aliases=cfg.remediation_aliases)
                logger.info(
                    "closure_verify: closed=%d resurfaced=%d reclosed=%d refused=%d",
                    _closure_counters.get("closed", 0),
                    _closure_counters.get("resurfaced", 0),
                    _closure_counters.get("reclosed", 0),
                    sum(
                        v
                        for k, v in _closure_counters.items()
                        if k.startswith("refused_")
                    ),
                )
            except Exception:  # noqa: BLE001 — must never fail a scan
                logger.exception("closure_verify: failed to compute closure for scan_run_id=%s", scan_run_id)

    proto_counts = Counter([getattr(e, "protocol", "UNKNOWN") for e in endpoints])
    err_counts = Counter([_error_category(getattr(e, "scan_error", "")) for e in endpoints if getattr(e, "scan_error", None)])

    logger.stamp("Scan Summary")
    for k, v in proto_counts.most_common():
        logger.info(f"  - {k}: {v}")
    if err_counts:
        logger.info("  - Error categories (top):")
        for k, v in err_counts.most_common(10):
            logger.info(f"      {k}: {v}")

    run_stats["ended_utc"] = datetime.now(timezone.utc).isoformat()
    run_stats["protocol_counts"] = dict(proto_counts)
    run_stats["error_categories"] = dict(err_counts)

    # Phase 192 OBS-01: flush the per-phase ran/skipped/failed rows BEFORE
    # write_reports() so a coverage-loading report reader can see them in the
    # same process run. Best-effort — never fails the scan (T-192-09). The
    # "reporting" phase itself is a report-generation stage, not a scanner
    # phase (D-11), so it is deliberately never passed to this flush.
    # Review WR-02: resolve the coverage DB path ONCE and thread the same
    # value into write_reports (via run_stats) so the flush and the report
    # pipeline's load_scan_coverage() always target the same database even
    # when --db-path differs from cfg.output.db_path.
    _coverage_db_path = args.db_path or cfg.output.db_path
    run_stats["coverage_db_path"] = _coverage_db_path
    _flush_scan_phase_records(
        _coverage_db_path,
        run_stats.get("phase_records"),
        scan_run_id,
    )

    if args.job_id and args.db_path:
        update_job_stage(args.db_path, args.job_id, "reports")
    # Phase 67 RESUME-01: if reports stage was completed in a prior run, re-run anyway
    # (reports are cheap and the user wants fresh output files).
    if _stage_completed(_completed_stages, "reports"):
        logger.info("Resuming: reports stage was completed — re-running to regenerate output files.")
    with _phase_timer(run_stats, "reporting"):
        try:
            # Phase 181 SURF-01: the already-computed closure result is
            # threaded through rather than having writer.py re-derive it — a
            # second derivation risks a second, divergent closure result,
            # the defect class this milestone has already corrected three
            # times (three normalizer copies, two alias tables,
            # _SLUG_PRIORITY).
            write_reports(cfg, endpoints, findings, run_stats=run_stats, error_endpoints=error_endpoints, closure_counters=_closure_counters)
        except ReportCongruenceError as exc:
            # D-06 fail-closed halt: the executive headline contradicts the findings
            # (e.g. a healthy band alongside a CRITICAL). Surface a clean, actionable
            # message and a non-zero exit instead of an opaque traceback.
            if args.job_id and args.db_path:
                mark_job_failed(args.db_path, args.job_id, f"ReportCongruenceError: {safe_str(exc)}")
            print(f"error: {exc}", file=sys.stderr)
            sys.exit(2)

    # Phase 67 RESUME-01: checkpoint after reports written
    if _ckpt_db:
        write_scan_checkpoint(_ckpt_db, scan_run_id, "reports", "completed",
            endpoint_count=len(endpoints))

    # Phase 65: mark scan job completed after all phases succeed.
    if args.job_id and args.db_path:
        mark_job_completed(args.db_path, args.job_id, scan_run_id)

    # Phase 93 / AUTH-01: zeroize credential buffer on normal exit path (best-effort).
    # The BaseException path is covered by _run_main_with_job_guard's finally block,
    # which reads _job_report["cred_ctx"] set below.
    if cred_ctx is not None:
        cred_ctx.close()
        _job_report["cred_ctx"] = None


# Phase 65: module-level dict allows the __main__ exception handler to
# write mark_job_failed without access to main()'s local `args`.
_job_report: Dict[str, Any] = {}


def _run_main_with_job_guard() -> None:
    """Phase 65: run main(); on exception write mark_job_failed if --job-id was set.
    Phase 93 / AUTH-01: finally block ensures credential buffer is zeroed on any
    BaseException path (KeyboardInterrupt, SystemExit, unhandled exceptions).
    """
    try:
        main()
    except Exception as exc:
        job_id = _job_report.get("job_id")
        db_path = _job_report.get("db_path")
        if job_id and db_path:
            # CR-04: scrub before persisting — a credential-bearing exception (e.g. an
            # httpx error carrying ?api_key=<secret>) must not be written to the job row.
            mark_job_failed(db_path, job_id, f"{type(exc).__name__}: {safe_str(exc)}")
        raise
    finally:
        # Phase 93 / AUTH-01: BaseException-safe zeroization.
        # main() already calls cred_ctx.close() on normal exit and sets
        # _job_report["cred_ctx"] = None; this finally handles interrupt/exception paths.
        # D-05: best-effort — Python GC may retain heap copies of the original str.
        _ctx = _job_report.get("cred_ctx")
        if _ctx is not None:
            try:
                _ctx.close()
            except Exception:
                pass
            _job_report["cred_ctx"] = None


if __name__ == "__main__":
    multiprocessing.freeze_support()
    _run_main_with_job_guard()
