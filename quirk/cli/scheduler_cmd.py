"""quirk scheduler — Phase 63 SCHED-02: long-running 60s dispatch loop."""
from __future__ import annotations

import argparse
import ipaddress
import logging
import os
import re
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import yaml
from croniter import croniter
from sqlalchemy.orm import Session

from quirk.cli._db_path import resolve_cli_db_path, resolve_cli_db_path_or_raise
from quirk.config import load_config
from quirk.db import get_session, init_db
from quirk.models import ScheduledScan, ScheduledRun
from quirk.util.safe_exc import safe_str
from quirk.util.yaml_strict import DuplicateKeyError, safe_load_strict
from quirk.otics_cadence import (
    otics_enabled_in_config,
    recurring_otics_opted_in,
    strip_otics_keys,
    suppression_log_line,
    violates_otics_floor,
)

# ---------------------------------------------------------------------------
# Datetime convention (Pitfall 1): ALL datetimes are stored and compared as
# timezone-naive UTC throughout this module.  Use _utcnow_naive() everywhere;
# NEVER mix tz-aware and tz-naive datetimes.
# ---------------------------------------------------------------------------

_stop_flag = False

#: 260 R2-WR-01: dispatch failures whose recording also failed (for example a
#: locked database), keyed by schedule id -> list of ``_PendingFailure`` in
#: dispatch order (R3-IN-01: a new failure never replaces an older one; at most
#: ``_PENDING_FAILURE_CAP`` per schedule). Each check retries the writes first,
#: and the schedule is not dispatched again before its next scheduled time
#: after its latest waiting dispatch.
_PENDING_FAILURE_RECORDS: dict = {}
_PENDING_FAILURE_CAP = 16


def _handle_signal(signum, frame) -> None:
    global _stop_flag
    _stop_flag = True


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _utcnow_naive() -> datetime:
    """Return the current UTC time as a timezone-naive datetime (Pitfall 1)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


#: Phase 260 SECG-07 (D-15/D-17): a stored failure reason is a fixed key plus
#: safe_str text, capped so an exception message cannot grow the row unbounded.
_FAILURE_REASON_MAX = 500


def _failure_reason(key: str, exc: Optional[BaseException] = None,
                    detail: Optional[str] = None) -> str:
    """Return ``"<key>: <text>"`` for ``ScheduledRun.failure_reason``.

    Keys: scan-config-unreadable, db-path-ambiguous, no-target, config-005,
    server-config-unreadable, launch-failed, scan-exit-<rc>, interrupted,
    dispatch-error.  Exception text always goes through ``safe_str`` (never raw
    ``str(exc)``), because the reason is shown to dashboard users.
    """
    text = safe_str(exc) if exc is not None else detail
    reason = f"{key}: {text}" if text else key
    return reason[:_FAILURE_REASON_MAX]


class ScheduleDispatchError(Exception):
    """A dispatch failure that carries its failure-reason key (Phase 260 D-17)."""

    def __init__(self, key: str, exc: BaseException, *,
                 run_id: Optional[int] = None,
                 scan_status: Optional[str] = None,
                 scan_reason: Optional[str] = None,
                 output_path: Optional[str] = None):
        super().__init__(f"{key}: {type(exc).__name__}")
        self.key = key
        self.exc = exc
        # 260 WR-01: set when the run row was already committed as "running",
        # so the boundary updates that row instead of adding a second one.
        # scan_status/scan_reason are the scan's own outcome, when it had one.
        self.run_id = run_id
        self.scan_status = scan_status
        self.scan_reason = scan_reason
        self.output_path = output_path  # R2-IN-01


def _resolve_db_path(config_arg: Optional[str]) -> str:
    """Resolve DB path: --config arg > deps._default_db_path().

    The default is QUIRK_DB_PATH, else the single existing legacy DB, else the
    canonical ./quirk-output/quirk.db; several DBs exit 2 (PKG-07).
    """
    return resolve_cli_db_path(config_arg)


def _compute_next_run(schedule: ScheduledScan) -> datetime:
    """Compute the next run time from last_run_at (or immediately if never run).

    Uses croniter with a timezone-naive base datetime — returns a timezone-naive datetime (D-06).

    When last_run_at is None (schedule has never run), use a base 1 minute before now
    so croniter.get_next() returns a time that is <= now, making the schedule immediately
    eligible for dispatch on the first iteration.
    """
    if schedule.last_run_at is not None:
        base = schedule.last_run_at
    else:
        # Never run — treat as due immediately by computing next run from 2 minutes ago
        # so croniter.get_next() returns a time guaranteed to be <= now.
        base = _utcnow_naive() - timedelta(minutes=2)
    return croniter(schedule.cron_expr, base).get_next(datetime)


# ---------------------------------------------------------------------------
# Startup recovery (Pitfall 4 / T-63-10)
# ---------------------------------------------------------------------------

_STALE_THRESHOLD = timedelta(hours=2)
_SAFE_NAME_RE = re.compile(r"^[a-zA-Z0-9_\-]{1,128}$")


def _recover_stale_runs(db: Session) -> int:
    """Mark stale pending/running rows as failed/INTERRUPTED on scheduler startup.

    Any scheduled_runs row with status in ('pending', 'running') whose dispatched_at
    is older than _STALE_THRESHOLD (2 hours) is assumed to belong to a prior crashed
    scheduler process and is marked failed to avoid perpetual "running" state in the
    dashboard (Pitfall 4).
    """
    cutoff = _utcnow_naive() - _STALE_THRESHOLD
    stale = (
        db.query(ScheduledRun)
        .filter(
            ScheduledRun.status.in_(("pending", "running")),
            ScheduledRun.dispatched_at < cutoff,
        )
        .all()
    )
    for run in stale:
        run.status = "failed"
        run.scan_output_path = "INTERRUPTED"
        run.failure_reason = _failure_reason(
            "interrupted", detail="the scheduler stopped before the run finished"
        )
        run.completed_at = _utcnow_naive()
    db.commit()
    return len(stale)


# ---------------------------------------------------------------------------
# Config materialisation for config-less schedules (STAB-03 / Phase 115)
# ---------------------------------------------------------------------------

#: Minimal YAML dict skeleton that satisfies config_from_dict / load_config.
#: All required top-level sections are present; scanner connectors and
#: concurrency are set to safe, inert defaults so run_scan can load the
#: file without error even when the schedule has no external config.
_MINIMAL_SCAN_CONFIG: dict = {
    "assessment": {
        "name": "scheduled-scan",
        "data_classification": "internal",
        "report_owner": "quirk-scheduler",
        "timezone": "UTC",
    },
    "scan": {
        "concurrency": 10,
        "ports_tls": [443, 8443],
    },
    "targets": {
        "fqdns": [],
        "cidrs": [],
        "include_ips": [],
        "exclude_ips": [],
    },
    "connectors": {},
    "output": {
        "directory": "output",
        "db_path": "quirk.db",
    },
}


def _classify_target(target: str) -> str:
    """Return the TargetsCfg key that `target` belongs to.

    Returns one of: "include_ips", "cidrs", "fqdns".
    Uses the ipaddress module for IP / CIDR detection (no regex guessing).
    """
    # Strip surrounding whitespace so " 127.0.0.1 " still parses correctly.
    t = target.strip()
    if "/" in t:
        try:
            ipaddress.ip_network(t, strict=False)
            return "cidrs"
        except ValueError:
            pass
    try:
        ipaddress.ip_address(t)
        return "include_ips"
    except ValueError:
        pass
    return "fqdns"


class ServerConfigUnreadable(Exception):
    """The server config exists but cannot be read; a recurring run must not guess."""


def _materialize_scan_config(
    schedule: ScheduledScan,
    scan_config_path: Optional[str],
    output_dir: Path,
    *,
    db_path: Optional[str] = None,
    db: Optional[Session] = None,
) -> str:
    """Build (or augment) a scan config YAML that includes schedule.target.

    - If `scan_config_path` is provided, load it via yaml.safe_load and merge
      schedule.target into the appropriate targets sub-key (append, never clobber).
    - Otherwise start from the minimal inert skeleton _MINIMAL_SCAN_CONFIG.
    - Always set output.directory to str(output_dir) so artifacts land under the
      scheduled output tree (SENSOR-05 anchoring).
    - Write the merged dict to output_dir/scan-config.generated.yaml and return
      its absolute path as a str.

    Security: schedule.target goes into a YAML *value* (never a shell arg) and
    output_dir is derived from sanitized safe_name + timestamp inside the output
    tree (T-63-07 / STAB-03 threat note).
    """
    import copy

    if scan_config_path is not None:
        with open(scan_config_path, "r", encoding="utf-8") as fh:
            base: dict = safe_load_strict(fh) or {}
    else:
        base = copy.deepcopy(_MINIMAL_SCAN_CONFIG)
        # PKG-07 / D-18: scan results land in the scheduler's DB, not a second
        # ./quirk.db.  Set on the copy only; an explicit scan config keeps its own.
        if db_path:
            base.setdefault("output", {})["db_path"] = db_path
        # 225.1 / D-08: carry the server's consent settings into the generated
        # config so run_scan's gate enforces them for the recurring run.
        from quirk.util.server_config import load_server_security

        # Phase 250 D-13/D-15: admin-aware when a session is available, and
        # still fail-closed on an unreadable server config.
        sec = load_server_security(db=db)
        if sec.error:
            raise ServerConfigUnreadable(sec.error)
        if sec.trusted_targets or sec.allow_internal_targets:
            security = base.setdefault("security", {})
            if sec.trusted_targets:
                security["trusted_targets"] = list(sec.trusted_targets)
            if sec.allow_internal_targets:
                security["allow_internal_targets"] = True
        if db is not None:
            # The same server block a dashboard job gets (one shared merge).
            from quirk.util.server_settings import (
                apply_server_block,
                resolve_server_settings,
                server_job_block,
            )

            resolved = resolve_server_settings(db)
            if resolved.error:
                raise ServerConfigUnreadable(resolved.error)
            apply_server_block(base, server_job_block(resolved))

    # Ensure required top-level sections exist (defensive merge for partial configs)
    for key, default in _MINIMAL_SCAN_CONFIG.items():
        if key not in base:
            base[key] = copy.deepcopy(default)

    # Inject schedule.target into the correct targets sub-key (merge, not replace)
    target = (schedule.target or "").strip()
    if target:
        targets_section = base.setdefault("targets", {})
        bucket = _classify_target(target)
        existing = targets_section.get(bucket) or []
        if not isinstance(existing, list):
            existing = [str(existing)]
        if target not in existing:
            existing = list(existing) + [target]
        targets_section[bucket] = existing

    # HWLC-12 / D-16 / D-21 / D-26: dispatch-time hard gate — the only chokepoint
    # every recurring run passes through. Strip-and-continue, never fail the run.
    if otics_enabled_in_config(base):
        reason: Optional[str] = None
        if not recurring_otics_opted_in(base):
            reason = "opt-in not enabled"
        elif violates_otics_floor(schedule.cron_expr):
            reason = "cadence floor"
        if reason is not None:
            removed = strip_otics_keys(base)
            if removed:
                logging.getLogger(__name__).warning(
                    suppression_log_line(schedule.name, schedule.cron_expr, removed, reason)
                )

    # 225.1 / D-08: recurring runs never use authenticated mode (credentials are
    # ephemeral). Strip-and-log in case the file changed since startup.
    _connectors = base.get("connectors")
    if isinstance(_connectors, dict) and _connectors.get("enable_authenticated_mode"):
        _connectors["enable_authenticated_mode"] = False
        logging.getLogger(__name__).warning(
            "Scheduled scan %s: connectors.enable_authenticated_mode stripped "
            "(authenticated mode is not allowed for recurring scans)",
            schedule.name,
        )

    # Anchor output.directory to the scheduled output dir (SENSOR-05 Fix 1)
    base.setdefault("output", {})["directory"] = str(output_dir)

    generated_path = output_dir / "scan-config.generated.yaml"
    with open(generated_path, "w", encoding="utf-8") as fh:
        yaml.safe_dump(base, fh, default_flow_style=False, allow_unicode=True)

    return str(generated_path)


# ---------------------------------------------------------------------------
# Dispatch one due schedule
# ---------------------------------------------------------------------------


def build_scan_argv(schedule, generated_config: str) -> list[str]:
    """Build the argv `_dispatch_schedule` will exec for ``schedule``.

    Pure and module-level so the dispatched command can be asserted directly.
    It previously lived inline inside ``_dispatch_schedule``, reachable only
    through a subprocess call, which is why SCHED-02 — a `--profile` value
    `run_scan` rejects outright — survived three months undetected.

    T-63-07: list-form for Popen; no shell=True, no metacharacter expansion.
    Pitfall 5: ``sys.executable -m run_scan``, never "quirk", which may not be
    on PATH.

    Target and output directory are conveyed via the generated ``--config``.
    Do NOT add ``--target`` or ``--output`` — run_scan.py accepts neither
    (STAB-03).

    Two shapes:

    * **check-in schedule** (Phase 162 HWLC-20 / D-03) — ``--check-in`` and NO
      ``--profile``. ``run_check_in()`` short-circuits ``main()`` before any
      profile is read, so emitting one would be a flag with no effect, and a
      dispatched command that does not say what will actually happen is exactly
      how SCHED-02 stayed invisible.
    * **profile scan** — ``--profile`` falling back to run_scan's own
      ``"standard"`` default. The fallback must be a SCAN profile: this read
      ``schedule.profile or "balanced"``, but "balanced" is a *score* profile
      (``--score-profile lenient|balanced|strict``) and ``run_scan --profile``
      accepts only quick|standard|deep. ``quirk schedule add`` defaults
      ``--profile`` to None, so every CLI-created schedule without an explicit
      profile dispatched a command argparse rejected, and the run was recorded
      "failed" with no reason. Dashboard-created schedules were unaffected:
      their schema declares ``Literal["quick", "standard", "deep"] = "standard"``.
    """
    cmd = [sys.executable, "-m", "run_scan", "--config", generated_config]
    if bool(getattr(schedule, "check_in", False)):
        cmd += ["--check-in"]
    else:
        cmd += ["--profile", getattr(schedule, "profile", None) or "standard"]
    return cmd


def _dispatch_schedule(
    schedule: ScheduledScan,
    db: Session,
    config_path: str,
    scan_config_path: Optional[str] = None,
) -> ScheduledRun:
    """Create a scheduled_runs row and invoke the scan subprocess.

    Status transitions: pending → running → completed/failed.
    Uses sys.executable + -m run_scan to avoid PATH issues (Pitfall 5 / T-63-07).

    scan_config_path: optional path to a base config.yaml for the scan subprocess.
    When provided it is used as the starting point for the generated config and
    output.directory is anchored to cfg.output.directory (SENSOR-05 Fix 1).
    When absent, a minimal inert config is generated from schedule.target so that
    config-less schedules still run (STAB-03 gap-closure, Phase 115).

    A schedule is only rejected (marked failed, no Popen) when both
    scan_config_path is None AND schedule.target is empty/falsy — there is
    genuinely nothing to scan.
    """
    now = _utcnow_naive()
    run = ScheduledRun(
        schedule_id=schedule.id,
        dispatched_at=now,
        status="pending",
        scan_output_path=None,
        scan_id=None,
    )
    db.add(run)
    db.flush()  # obtain run.id without closing session

    # STAB-03 gap-closure: fail fast only when there is genuinely nothing to scan.
    # A schedule with a non-empty target can always produce a generated config, so
    # we only bail here when both the explicit config and the target column are absent.
    if scan_config_path is None and not (schedule.target or "").strip():
        run.status = "failed"
        run.failure_reason = _failure_reason(
            "no-target", detail="the schedule has no target and the daemon has no --scan-config"
        )
        run.completed_at = _utcnow_naive()
        # 260 WR-03 (A-04): fail once per scheduled occurrence, not every tick.
        schedule.last_run_at = now
        db.commit()
        import logging as _logging
        _logging.getLogger(__name__).error(
            "Schedule %r has no config file and no target — marking failed",
            schedule.name,
        )
        return run

    # Sanitize schedule.name before using it as a path component.
    # A name like '../../../etc/cron.d' would escape the output tree via Path().
    # Accept only alphanumerics, underscores, and hyphens (max 128 chars);
    # fall back to "unnamed" so mkdir never traverses outside output/scheduled/.
    safe_name = schedule.name if _SAFE_NAME_RE.match(schedule.name) else "unnamed"

    # Determine output base: prefer cfg.output.directory from an explicit scan_config;
    # fall back to QUIRK_OUTPUT_DIR env var or "output" directory (SENSOR-05 Fix 1).
    if scan_config_path is not None:
        try:
            cfg = load_config(scan_config_path)
        except (ValueError, DuplicateKeyError) as exc:
            if "CONFIG-005" not in str(exc) and not isinstance(exc, DuplicateKeyError):
                raise ScheduleDispatchError("scan-config-unreadable", exc) from exc
            run.status = "failed"
            run.failure_reason = _failure_reason("config-005", exc)
            run.completed_at = _utcnow_naive()
            db.commit()
            logging.getLogger(__name__).error(
                "Schedule %r scan config refused: %s", schedule.name, exc
            )
            return run
        except Exception as exc:  # noqa: BLE001 - e.g. KeyError on a partial config
            raise ScheduleDispatchError("scan-config-unreadable", exc) from exc
        output_base = Path(cfg.output.directory)
    else:
        output_base = Path(os.environ.get("QUIRK_OUTPUT_DIR", "output"))

    output_dir = output_base / "scheduled" / safe_name / now.strftime("%Y%m%d-%H%M%S")
    output_dir.mkdir(parents=True, exist_ok=True)

    # Generate (or augment) a scan config that includes schedule.target.
    # The generated file is passed as --config to run_scan so target + output
    # directory are both conveyed without widening run_scan.py's arg surface
    # with --target or --output (STAB-03 invariant).
    # 260 D-17: the raising resolver, so an ambiguous DB layout fails this run
    # instead of exiting the daemon (startup _resolve_db_path still exits 2).
    try:
        _scan_db = (
            config_path
            if config_path and config_path != ":memory:"
            else resolve_cli_db_path_or_raise(None)
        )
    except ValueError as exc:
        raise ScheduleDispatchError("db-path-ambiguous", exc) from exc
    try:
        generated_config = _materialize_scan_config(
            schedule, scan_config_path, output_dir, db_path=_scan_db, db=db
        )
    except ServerConfigUnreadable as _exc:
        run.status = "failed"
        run.failure_reason = _failure_reason("server-config-unreadable", _exc)
        run.completed_at = _utcnow_naive()
        # 260 WR-03 (A-04): fail once per scheduled occurrence, not every tick.
        schedule.last_run_at = now
        db.commit()
        logging.getLogger(__name__).error(
            "Scheduled scan %s skipped: server configuration could not be read (%s)",
            schedule.name, _exc,
        )
        return run

    cmd = build_scan_argv(schedule, generated_config)

    run.status = "running"
    db.commit()
    running_run_id = run.id

    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        _stdout, _stderr = proc.communicate()
        run.status = "completed" if proc.returncode == 0 else "failed"
        if proc.returncode != 0:
            run.failure_reason = _failure_reason(f"scan-exit-{proc.returncode}")
        else:
            # 260 IN-02: clear any reason another process wrote meanwhile.
            run.failure_reason = None
    except Exception as _exc:
        run.status = "failed"
        run.failure_reason = _failure_reason("launch-failed", _exc)
        import logging as _logging
        from quirk.util.safe_exc import safe_str as _safe_str
        _logging.getLogger(__name__).error(
            "Subprocess launch failed for schedule %r: %s",
            schedule.name, _safe_str(_exc),
        )

    # 260 WR-01: the row is already committed as "running". If writing the
    # outcome fails, hand the boundary the row id and the scan's own outcome so
    # it updates this row; it must not add a second row or turn a scan that
    # exited 0 into a failure.
    scan_status, scan_reason = run.status, run.failure_reason
    try:
        run.completed_at = _utcnow_naive()
        # 251 review WR-05: store the resolved path. The dashboard server reads it
        # from its own working directory, which can differ from this daemon's.
        run.scan_output_path = str(output_dir.resolve())
        schedule.last_run_at = now
        db.commit()
    except Exception as exc:  # noqa: BLE001 - re-raised to the D-17 boundary
        try:
            output_path = str(output_dir.resolve())
        except Exception:  # noqa: BLE001 - keep the unresolved path
            output_path = str(output_dir)
        raise ScheduleDispatchError(
            "dispatch-error", exc, run_id=running_run_id,
            scan_status=scan_status, scan_reason=scan_reason,
            output_path=output_path,
        ) from exc

    _run_after_scan_hooks(run, schedule, db)
    return run


def _run_after_scan_hooks(run: ScheduledRun, schedule: ScheduledScan, db: Session) -> None:
    """Notification and SIEM hooks for a finished scan; never raise."""
    # Phase 101 NOTIFY-01: dispatch notifications for this completed run.
    # Deferred import avoids circular-import between scheduler_cmd and dispatcher.
    # Full try/except: notification failure must NEVER propagate or corrupt the
    # scan record — the run row is already committed above (NOTIFY-07, T-101-10).
    try:
        from quirk.notify.dispatcher import dispatch_notifications
        dispatch_notifications(run=run, schedule=schedule, db=db)
    except Exception as exc:  # noqa: BLE001
        import logging as _logging
        from quirk.util.safe_exc import safe_str as _safe_str
        _logging.getLogger(__name__).warning(
            "Notification dispatch error (scan record unaffected): %s",
            _safe_str(exc),
        )

    # Phase 103 SIEM-01: after-scan SIEM export (when export_after_scan: true in [siem] config).
    # Same deferred-import + try/except isolation: SIEM failure must NEVER propagate.
    try:
        from quirk.siem.dispatcher import export_after_scan_hook
        export_after_scan_hook(run=run, schedule=schedule, db=db)
    except Exception as exc:  # noqa: BLE001
        import logging as _logging
        from quirk.util.safe_exc import safe_str as _safe_str
        _logging.getLogger(__name__).warning(
            "SIEM export error (scan record unaffected): %s",
            _safe_str(exc),
        )


# ---------------------------------------------------------------------------
# Single iteration: find and dispatch all due schedules
# ---------------------------------------------------------------------------


def _check_and_dispatch_due(
    db: Session,
    config_path: str,
    scan_config_path: Optional[str] = None,
) -> int:
    """Query enabled schedules, compute next_run_at, dispatch any that are past due.

    Returns the count of schedules dispatched this iteration.
    """
    dispatched = 0
    now = _utcnow_naive()
    _retry_pending_failure_records(db)
    # noqa: E712 — SQLAlchemy requires == True, not `is True`
    schedules = (
        db.query(ScheduledScan).filter(ScheduledScan.enabled == True).all()  # noqa: E712
    )
    for s in schedules:
        try:
            next_run = _compute_next_run(s)
        except Exception as _exc:
            import logging as _logging
            from quirk.util.safe_exc import safe_str as _safe_str
            _logging.getLogger(__name__).error(
                "Schedule %r has invalid cron_expr %r — skipping this iteration: %s",
                s.name, s.cron_expr, _safe_str(_exc),
            )
            continue
        pending = _PENDING_FAILURE_RECORDS.get(s.id)
        if pending:
            # R2-WR-01: its last dispatch is not recorded yet; A-04 still holds.
            next_run = croniter(s.cron_expr, pending[-1].now).get_next(datetime)
        if next_run <= now:
            # 260 D-17 (SECG-07): one bad schedule must not stop the daemon.
            # Exception only: SystemExit / KeyboardInterrupt still stop it.
            sid, sname = s.id, s.name
            try:
                _dispatch_schedule(s, db, config_path, scan_config_path=scan_config_path)
            except Exception as exc:  # noqa: BLE001
                _record_dispatch_failure(db, sid, sname, now, exc)
            dispatched += 1
    return dispatched


class _PendingFailure:
    """What ``_write_dispatch_failure`` needs, and nothing else (R3-IN-02).

    No exception object is kept, so the dispatch frames (and the captured scan
    output they hold) are freed while the record waits to be written.
    """

    def __init__(self, sid: int, sname: str, now: datetime, exc: BaseException):
        self.sid, self.sname, self.now = sid, sname, now
        if isinstance(exc, ScheduleDispatchError):
            self.reason = _failure_reason(exc.key, exc.exc)
        else:
            self.reason = _failure_reason("dispatch-error", exc)
        self.run_id = getattr(exc, "run_id", None)
        self.scan_status = getattr(exc, "scan_status", None)
        self.scan_reason = getattr(exc, "scan_reason", None)
        self.output_path = getattr(exc, "output_path", None)


def _record_dispatch_failure(
    db: Session, sid: int, sname: str, now: datetime, exc: Exception
) -> None:
    """Record a failed run for a dispatch that raised (260 D-17, A-04).

    260 WR-02: if recording itself fails (the same locked or full DB that made
    the dispatch fail), log it and return so the daemon keeps running.
    Exception only: SystemExit / KeyboardInterrupt still stop the daemon.
    """
    record = None
    try:
        record = _PendingFailure(sid, sname, now, exc)
        _write_dispatch_failure(db, record)
    except Exception as rec_exc:  # noqa: BLE001
        _safe_rollback(db)
        # R2-WR-01: keep it in memory; the next check retries the write and
        # the schedule waits for its next scheduled time meanwhile.
        if record is not None:
            waiting = _PENDING_FAILURE_RECORDS.setdefault(sid, [])
            waiting.append(record)
            if len(waiting) > _PENDING_FAILURE_CAP:
                dropped = waiting.pop(0)
                logging.getLogger(__name__).error(
                    "Schedule %r: too many failures waiting to be recorded; dropped "
                    "the oldest (dispatched %s): %s", sname, dropped.now, dropped.reason,
                )
        logging.getLogger(__name__).error(
            "Schedule %r failed and the failure could not be recorded yet "
            "(retried at the next check): %s",
            sname, safe_str(rec_exc),
        )
        # A-04, best effort: advance the schedule on its own.
        try:
            schedule = db.get(ScheduledScan, sid)
            if schedule is not None:
                schedule.last_run_at = now
                db.commit()
        except Exception:  # noqa: BLE001
            _safe_rollback(db)


def _safe_rollback(db: Session) -> None:
    try:
        db.rollback()
    except Exception:  # noqa: BLE001
        pass


def _retry_pending_failure_records(db: Session) -> None:
    """R2-WR-01: write any dispatch failure an earlier check could not record."""
    for sid, waiting in list(_PENDING_FAILURE_RECORDS.items()):
        while waiting:
            record = waiting[0]
            try:
                _write_dispatch_failure(db, record)
            except Exception as exc:  # noqa: BLE001
                _safe_rollback(db)
                logging.getLogger(__name__).error(
                    "Schedule %r failure still could not be recorded: %s",
                    record.sname, safe_str(exc),
                )
                break
            waiting.pop(0)
        if not waiting:
            _PENDING_FAILURE_RECORDS.pop(sid, None)


def _write_dispatch_failure(db: Session, record: _PendingFailure) -> None:
    db.rollback()  # discards the flushed pending row and any half-written state
    sid, sname, now, reason = record.sid, record.sname, record.now, record.reason
    exc = record  # carries run_id / scan_status / scan_reason / output_path
    schedule = db.get(ScheduledScan, sid)
    if schedule is None:
        # The schedule (and its runs) was deleted while it was dispatching.
        logging.getLogger(__name__).error(
            "Schedule %r dispatch failed and the schedule no longer exists: %s",
            sname, reason,
        )
        return
    run_id = getattr(exc, "run_id", None)
    run = db.get(ScheduledRun, run_id) if run_id is not None else None
    if run is None:
        db.add(ScheduledRun(
            schedule_id=sid,
            dispatched_at=now,
            completed_at=_utcnow_naive(),
            status="failed",
            failure_reason=reason,
        ))
        outcome = "recorded as a failed run"
    else:
        # 260 WR-01: the run was committed as "running" before the failure.
        # Finish that row. A scan that exited 0 stays completed.
        run.completed_at = _utcnow_naive()
        if getattr(exc, "output_path", None):
            run.scan_output_path = exc.output_path  # R2-IN-01
        if getattr(exc, "scan_status", None) == "completed":
            run.status = "completed"
            run.failure_reason = None
            outcome = "the scan completed; its run row is marked completed"
        else:
            run.status = "failed"
            run.failure_reason = getattr(exc, "scan_reason", None) or reason
            outcome = "recorded as a failed run"
    # A-04: advance the schedule so it fails once per scheduled occurrence,
    # not once per 60 s tick.
    schedule.last_run_at = now
    db.commit()
    if run is not None and getattr(exc, "scan_status", None) == "completed":
        logging.getLogger(__name__).warning(
            "Schedule %r: the scan completed, but saving its result failed first (%s); "
            "its run row is now marked completed", sname, reason,
        )
    else:
        logging.getLogger(__name__).error(
            "Schedule %r dispatch failed, %s: %s", sname, outcome, reason
        )
    if run is not None and getattr(exc, "scan_status", None) is not None:
        # R2-IN-01: the scan ran, so its notification and SIEM hooks still fire.
        _run_after_scan_hooks(run, schedule, db)


# ---------------------------------------------------------------------------
# Public entrypoint
# ---------------------------------------------------------------------------


def _warn_scan_config_unloadable(exc: BaseException) -> None:
    """260 D-16: a partial --scan-config warns at startup; the daemon still starts
    and each due schedule records the failure as a failed run."""
    logging.getLogger(__name__).warning(
        "--scan-config could not be loaded (%s); each due schedule will "
        "record a failed run until it is fixed",
        safe_str(exc),
    )


def run_scheduler(argv: list[str]) -> None:
    """Main entrypoint called from run_scan.py interception block.

    argv = sys.argv[2:] — supports subcommand `run`, flags `--config <path>` and
    `--once` (single iteration then exit, used in tests and verification).

    Signal handlers (SIGINT / SIGTERM) set _stop_flag so the 1-second sub-sleep
    loop exits gracefully within 60 seconds of receiving a signal (D-05 / Pattern 7).
    """
    parser = argparse.ArgumentParser(
        prog="quirk scheduler",
        description="Run the dispatch loop that starts the scans quirk schedule has made due",
    )
    sub = parser.add_subparsers(dest="action", required=True)

    p_run = sub.add_parser("run", help="Start the scheduler dispatch loop")
    p_run.add_argument("--config", default=None, help="Database path or :memory: (default: QUIRK_DB_PATH, else ./quirk-output/quirk.db)")
    p_run.add_argument(
        "--scan-config",
        default=None,
        dest="scan_config",
        help="Path to config.yaml for scan subprocess (anchors output to cfg.output.directory)",
    )
    p_run.add_argument(
        "--once",
        action="store_true",
        help="Run a single iteration then exit (for tests and smoke checks).",
    )

    args = parser.parse_args(argv)
    db_path = _resolve_db_path(args.config)
    scan_config_path = args.scan_config

    # 225.1 / D-08: the gate must check the config recurring runs load.
    from quirk.cli.schedule_cmd import (
        _config_has_authenticated_mode,
        _duplicate_key_message,
    )
    from quirk.errors import format_error

    if scan_config_path:
        # 249 D-10: the CONFIG-005 preflight runs BEFORE the auth gate so a
        # duplicate key is named, never reported as SCHED-AUTH-001. Any other
        # failure is ignored here: the gate below keeps its fail-closed behaviour.
        try:
            load_config(scan_config_path)
        except DuplicateKeyError as exc:
            print(_duplicate_key_message(exc), file=sys.stderr)
            sys.exit(1)
        except ValueError as exc:
            if "CONFIG-005" in str(exc):
                print(str(exc), file=sys.stderr)
                sys.exit(1)
            _warn_scan_config_unloadable(exc)
        except Exception as exc:  # noqa: BLE001 - unparseable files fail closed below
            _warn_scan_config_unloadable(exc)
        try:
            _authenticated = _config_has_authenticated_mode(scan_config_path)
        except DuplicateKeyError as exc:
            print(_duplicate_key_message(exc), file=sys.stderr)
            sys.exit(1)
        if _authenticated:
            print(format_error("SCHED-AUTH-001"), file=sys.stderr)
            sys.exit(2)

    # Ensure tables exist before first session (idempotent)
    init_db(db_path)

    # Install signal handlers (Pattern 7 — must run in main thread)
    signal.signal(signal.SIGINT, _handle_signal)
    if sys.platform != "win32":
        signal.signal(signal.SIGTERM, _handle_signal)

    # Startup recovery: mark stale runs from a prior crashed scheduler as failed
    with get_session(db_path) as db:
        _recover_stale_runs(db)

    if args.once:
        # Test / smoke-check mode: dispatch due schedules once and return
        with get_session(db_path) as db:
            _check_and_dispatch_due(db, db_path, scan_config_path=scan_config_path)
        return

    # Long-running loop (D-05): sleep in 1-second increments for SIGINT responsiveness
    global _stop_flag
    while not _stop_flag:
        # 260 WR-02: a DB error in one tick (e.g. a locked database) is logged
        # and the next tick runs. Exception only, never BaseException.
        try:
            with get_session(db_path) as db:
                # R3-IN-01: stale-run recovery at every check, not only at
                # start-up, so a run left "running" is finished without a restart.
                try:
                    _recover_stale_runs(db)
                except Exception as rec_exc:  # noqa: BLE001
                    _safe_rollback(db)
                    logging.getLogger(__name__).error(
                        "Stale-run recovery failed; retrying at the next check: %s",
                        safe_str(rec_exc),
                    )
                _check_and_dispatch_due(db, db_path, scan_config_path=scan_config_path)
        except Exception as exc:  # noqa: BLE001
            logging.getLogger(__name__).error(
                "Scheduler tick failed; retrying at the next check: %s", safe_str(exc)
            )
        # 60 × 1-second sleep — allows _stop_flag to be checked each second
        for _ in range(60):
            if _stop_flag:
                break
            time.sleep(1)
