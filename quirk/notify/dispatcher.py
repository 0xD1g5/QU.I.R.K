"""quirk.notify.dispatcher — Notification fan-out orchestrator (Phase 101 NOTIFY-01/02/07).

This module is the integration seam that:
  1. Discovers the two most recent scan sessions from the DB.
  2. Computes a TrendReport via compute_trend_report(), which scores each
     session with that scan's recorded calibration through
     quirk.intelligence.calibration.resolve_scan_calibration (Phase 258 D-02),
     so the alert's score equals the headline. No merged-view notification
     path exists and none is added (258 D-05).
  3. Evaluates the conservative trigger (should_notify).
  4. Builds a DriftSummary ONCE and fans out to all enabled channels.
  5. Writes one IntegrationDelivery audit row per channel attempt.
  6. Isolates per-channel failures so one bad channel never blocks others
     or corrupts the scan record (NOTIFY-07).

CRITICAL CONSTRAINTS:
  - dispatch_notifications MUST NOT receive or use the scheduler DB path argument.
    The scheduler --config flag is a SQLite .db path — NOT a YAML config file.
    Config is loaded via load_notifications_config() which reads QUIRK_CONFIG_PATH.
  - Hardware lifecycle dispatch (249 D-13/A-04) prefers the scanning config
    file's own notifications: block and falls back to QUIRK_CONFIG_PATH; the
    scheduler path above stays environment-only.
  - error_summary is ALWAYS safe_str(exc) — never str(exc) or repr(exc) (ISEC-02).
  - The scheduler hook wraps the entire call in try/except so delivery failure
    NEVER aborts or corrupts the committed scan record (NOTIFY-07, T-101-10).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional, Tuple

from sqlalchemy.orm import Session

from quirk.intelligence.trends import (
    TrendReport,
    compute_trend_report,
    list_session_timestamps,
)
from quirk.models import IntegrationDelivery, ScheduledRun, ScheduledScan
from quirk.notify.config import (
    load_admin_notifications_config,
    load_notifications_config,
    NotifyCfg,
)
from quirk.notify.errors import DeliverySkipped
from quirk.notify.payload import (
    HardwareLifecycleSummary,
    build_drift_summary,
    build_hardware_lifecycle_summary,
    like_for_like_line,
    to_hardware_lifecycle_payload,
    to_integration_payload,
)
from quirk.util.safe_exc import safe_str

logger = logging.getLogger(__name__)

_REDACTED_SKIP_REASON = "skip reason withheld (credential-shaped)"


def _safe_skip_reason(exc: DeliverySkipped) -> str:
    """Return a DeliverySkipped reason that has passed safe_str's redactor.

    270 review WR-01: the reason is persisted in ``error_summary``, so it gets
    the same credential screen as a failure message. ``safe_str`` collapses a
    credential-shaped message to the class name; that case stores a fixed
    reason, never the original text.
    """
    screened = safe_str(exc)
    if screened == type(exc).__name__:
        return _REDACTED_SKIP_REASON
    return str(exc.reason)


# ---------------------------------------------------------------------------
# Pluggable channel send functions (monkeypatched in tests)
# ---------------------------------------------------------------------------

def _channel_send_slack(cfg, summary) -> None:
    """Call send_slack — indirected for test monkeypatching."""
    from quirk.notify.channels.slack import send_slack
    send_slack(cfg, summary)


def _channel_send_email(cfg, summary) -> None:
    """Call send_email — indirected for test monkeypatching.

    Dispatches subject/body formatting on the summary's content-model type
    (Rule 1 fix, HWLC-14): DriftSummary (drift/trend alerts) and
    HardwareLifecycleSummary (tier-crossing/EOL alerts, one-content-model
    pattern) format differently — reusing this single wrapper without a type
    branch would AttributeError on HardwareLifecycleSummary's missing
    score_delta/current_score/new_high fields.
    """
    from quirk.notify.channels.email import send_email

    if isinstance(summary, HardwareLifecycleSummary):
        subject = f"QUIRK Hardware Lifecycle Alert: {summary.event_count} event(s)"
        lines = ["QUIRK Hardware Lifecycle Alert"]
        for e in summary.events:
            lines.append(
                f"{e['host']}:{e['port']} {e['event_type']}: "
                f"{e['old_value']} -> {e['new_value']} (detected {e['detected_at']})"
            )
        body = "\n".join(lines) + "\n"
        if summary.dashboard_url:
            body += f"\nDashboard: {summary.dashboard_url}\n"
        send_email(cfg, subject=subject, body=body)
        return

    # Mirror the slack.py guard: score_delta is Optional[int] and may be None on first scan
    delta_str = (
        f"{summary.score_delta:+d}" if summary.score_delta is not None else "N/A"
    )
    scan_errors = summary.scan_errors_new_count
    if summary.new_high == 0 and scan_errors > 0:
        # D-21: outage-only alert names the outage, not new HIGH findings.
        subject = f"QUIRK Alert: {scan_errors} new scan error(s) — score {summary.current_score}"
    else:
        subject = f"QUIRK Alert: {summary.new_high} new HIGH finding(s) — score {summary.current_score}"
    body = (
        f"QUIRK Quantum-Readiness Alert\n"
        f"Score: {summary.current_score} (was {summary.previous_score}, "
        f"delta {delta_str})\n"
        f"New findings — HIGH: {summary.new_high}  MEDIUM: {summary.new_medium}  "
        f"LOW: {summary.new_low}\n"
    )
    if scan_errors > 0:
        body += (
            f"Scan errors: {scan_errors} new "
            f"(a connector or target stopped answering)\n"
        )
    # 258 review WR-05: a delta across two calibrations says so.
    change_note = getattr(summary, "calibration_change_note", None)
    if change_note:
        body += f"{change_note}\n"
    # 258 review-2 WR-02: the delta the score trigger tested.
    like_line = like_for_like_line(summary)
    if like_line:
        body += f"{like_line}\n"
    if summary.dashboard_url:
        body += f"\nDashboard: {summary.dashboard_url}\n"
    send_email(cfg, subject=subject, body=body)


def _channel_send_webhook(cfg, payload) -> None:
    """Call send_webhook — indirected for test monkeypatching."""
    from quirk.notify.channels.webhook import send_webhook
    send_webhook(cfg, payload)


# ---------------------------------------------------------------------------
# Session discovery
# ---------------------------------------------------------------------------


def _find_two_sessions(db: Session) -> Tuple[Optional[datetime], Optional[datetime]]:
    """Return (current_ts, previous_ts) from the two most recent scan runs.

    Thin wrapper over the shared list_session_timestamps() (Phase 229 D-10):
    sessions are identified by scan_run_id, not by a millisecond string key
    (FIND-12). NULL scanned_at rows excluded (D-13). Phase 237 D-08: running or
    interrupted scans are skipped (complete_only=True). Phase 270 D-08: sensor
    pushes are never a session here (scan runs only).
    """
    sessions = list_session_timestamps(
        db, limit=2, complete_only=True, scan_runs_only=True
    )
    current = sessions[0] if sessions else None
    previous = sessions[1] if len(sessions) > 1 else None
    return current, previous


# ---------------------------------------------------------------------------
# Trigger evaluation
# ---------------------------------------------------------------------------


def should_notify(report: TrendReport, threshold: int = 5) -> bool:
    """Evaluate the conservative notification trigger (NOTIFY-02).

    Fires when:
      - report.new_high > 0 (new HIGH or CRITICAL finding), OR
      - report.score_delta is not None AND score_delta < -threshold
        (score regression beyond the floor), OR
      - report.scan_errors_new_count > 0 AND report.previous_session_ts is not
        None (Phase 237 COUNT-07 / D-23: a connector or target stopped
        answering since the last scan). Requiring a previous session keeps a
        permanent condition (e.g. a Vault missing_credentials row) from alerting
        on the very first scan, when every current error would read as new.

    Note (D-20): new_high now also counts TLS findings, a documented behaviour
    change of Phase 237.

    Explicitly returns False when score_delta is None (Pitfall 4 — first scan
    with no previous session).  This prevents an alert storm on the very first
    scheduled scan.  A new HIGH finding on the first scan still triggers via
    the first condition.

    MEDIUM-only changes (new_high==0, score_delta within floor) return False.

    258 review-2 WR-02: when the two sessions were scored under different
    calibrations (``report.calibration_changed``), the score-delta trigger
    tests ``report.like_for_like_score_delta`` (the previous session re-scored
    under the current calibration), so a real drop still alerts and a
    calibration change alone does not. It never suppresses the trigger: with
    no like-for-like delta it falls back to ``score_delta``. The change is
    logged, and the alert text carries the change note.
    """
    if report.new_high > 0:
        return True
    delta = report.score_delta
    if getattr(report, "calibration_changed", False):
        like = getattr(report, "like_for_like_score_delta", None)
        if like is not None:
            delta = like
        # 258 review-3 IN-03: WARNING, so the default log level records it.
        logger.warning(
            "notify: the two sessions were scored under different calibrations "
            "(%s); score trigger tests the like-for-like delta %s (per-scan delta %s)",
            getattr(report, "calibration_change_note", None), like, report.score_delta,
        )
    if delta is not None and delta < -threshold:
        return True
    if report.scan_errors_new_count > 0 and report.previous_session_ts is not None:
        return True
    return False


# ---------------------------------------------------------------------------
# Main fan-out entry point
# ---------------------------------------------------------------------------


def _newest_session_is_incomplete(db: Session) -> bool:
    """True when the newest scan session overall is running or interrupted (D-22).

    Fail-soft: any error (a mock or broken db) reads as False so the guard can
    never suppress or crash the fan-out by itself.
    """
    try:
        from quirk.intelligence.scan_completion import incomplete_scan_run_ids
        from quirk.models import CryptoEndpoint

        row = (
            db.query(CryptoEndpoint.scan_run_id)
            .filter(CryptoEndpoint.scanned_at.isnot(None))
            .order_by(CryptoEndpoint.scanned_at.desc())
            .first()
        )
        if row is None or not row[0]:
            return False
        return row[0] in incomplete_scan_run_ids(db)
    except Exception as exc:  # noqa: BLE001
        import logging as _logging
        _logging.getLogger(__name__).debug("newest-session check failed: %s", exc)
        return False


def dispatch_notifications(
    run: ScheduledRun,
    schedule: ScheduledScan,
    db: Session,
) -> None:
    """Evaluate the trigger and fan out to all enabled notification channels.

    Called by the scheduler hook in _dispatch_schedule, immediately AFTER the
    final db.commit() and BEFORE return run.

    This function MUST NOT receive or use the scheduler DB path argument.  Notification config is
    taken from the admin layer in the ``db`` session when an admin row exists (Phase 250
    D-13), otherwise loaded via load_notifications_config() which reads the
    QUIRK_CONFIG_PATH env var.

    Args:
        run: The completed ScheduledRun (scan record already committed).
        schedule: The ScheduledScan that triggered this run.
        db: Active DB session — used to write IntegrationDelivery audit rows.

    Returns:
        None.  Delivery failures are logged; the function always returns normally.
    """
    # Phase 250 D-13: admin layer from the session first; else QUIRK_CONFIG_PATH
    # — never from the scheduler DB path argument.
    notify_cfg: Optional[NotifyCfg] = load_admin_notifications_config(db)
    if notify_cfg is None:
        notify_cfg = load_notifications_config()
    if notify_cfg is None:
        return  # Notifications not configured — exit cleanly

    # Phase 237 D-22: a failed or interrupted run must not re-send the previous
    # complete pair's alert (complete_only below would otherwise fall back to it).
    if getattr(run, "status", None) != "completed":
        return
    if _newest_session_is_incomplete(db):
        return

    # Discover the two most recent scan sessions
    current_ts, previous_ts = _find_two_sessions(db)
    if current_ts is None:
        return  # No scan data yet — nothing to report

    # Compute the trend report for this scan pair
    # Phase 236 D-11: score the drift report with the dashboard recipe so the Slack
    # score equals the /api/trends page it links to.  The deriver module is
    # FastAPI-free (D-10, proven by tests/test_finding_derivation_minimal_import.py)
    # but pulls pydantic via the dashboard schemas, so it is imported at call time:
    # tests/test_notify_session_identity.py::test_import_hygiene_no_fastapi_or_pydantic
    # keeps importing quirk.notify.dispatcher itself free of both.
    from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings

    report: TrendReport = compute_trend_report(
        current_ts, previous_ts, db, findings_deriver=derive_dashboard_scoring_findings
    )

    # Evaluate the conservative trigger (NOTIFY-02, T-101-12)
    threshold = abs(notify_cfg.trigger_score_floor)
    if not should_notify(report, threshold=threshold):
        return  # Trigger not met — no notification

    # Derive the canonical scan_id from the current session timestamp
    scan_id = current_ts.isoformat()

    # Bonus: populate run.scan_id when not already set (useful for audit queries).
    # Isolated try/except so a transient DB error never aborts the fan-out (DIST-02).
    if run.scan_id is None:
        try:
            run.scan_id = scan_id
            db.commit()
        except Exception as _scan_id_exc:
            import logging as _logging
            _logging.getLogger(__name__).warning(
                "dispatch_notifications: run.scan_id commit failed (non-fatal): %s",
                _scan_id_exc,
            )

    # Build the shared content model once — all channel formatters consume this
    dashboard_base_url: Optional[str] = None
    if notify_cfg.slack and notify_cfg.slack.dashboard_base_url:
        dashboard_base_url = notify_cfg.slack.dashboard_base_url

    summary = build_drift_summary(
        report,
        dashboard_base_url=dashboard_base_url,
        scan_id=scan_id,
    )
    payload = to_integration_payload(report)

    # Fan out to each enabled channel with per-channel failure isolation.
    # Each channel attempt produces one IntegrationDelivery row (status ok/failed/skipped).
    # All rows are collected first, then committed in a single db.commit() at the end
    # (WR-01): a per-channel db.commit() outside the try/except means a transient DB
    # error on one channel's commit propagates and skips subsequent channels entirely.
    # Collecting rows and committing once keeps the audit writes isolated from delivery.
    audit_rows = []

    if notify_cfg.slack is not None:
        row_slack = IntegrationDelivery(
            scan_id=scan_id,
            destination="slack",
            status="ok",
            attempted_at=datetime.now(timezone.utc).replace(tzinfo=None),
            error_summary=None,
        )
        try:
            _channel_send_slack(notify_cfg.slack, summary)
        except DeliverySkipped as exc:
            # NOTIFY-10: not sent, not failed; the channel already logged why.
            row_slack.status = "skipped"
            row_slack.error_summary = _safe_skip_reason(exc)
        except Exception as exc:
            row_slack.status = "failed"
            row_slack.error_summary = safe_str(exc)
            logger.warning(
                "Delivery failed (slack): %s",
                safe_str(exc),
            )
        audit_rows.append(row_slack)

    if notify_cfg.email is not None:
        # _channel_send_email builds subject/body from the shared DriftSummary
        # (one-content-model pattern) — pass summary, never a pre-built string.
        row_email = IntegrationDelivery(
            scan_id=scan_id,
            destination="email",
            status="ok",
            attempted_at=datetime.now(timezone.utc).replace(tzinfo=None),
            error_summary=None,
        )
        try:
            _channel_send_email(notify_cfg.email, summary)
        except Exception as exc:
            row_email.status = "failed"
            row_email.error_summary = safe_str(exc)
            logger.warning(
                "Delivery failed (email): %s",
                safe_str(exc),
            )
        audit_rows.append(row_email)

    if notify_cfg.webhook is not None:
        row_webhook = IntegrationDelivery(
            scan_id=scan_id,
            destination="webhook",
            status="ok",
            attempted_at=datetime.now(timezone.utc).replace(tzinfo=None),
            error_summary=None,
        )
        try:
            _channel_send_webhook(notify_cfg.webhook, payload)
        except Exception as exc:
            row_webhook.status = "failed"
            row_webhook.error_summary = safe_str(exc)
            logger.warning(
                "Delivery failed (webhook): %s",
                safe_str(exc),
            )
        audit_rows.append(row_webhook)

    # Commit all audit rows in a single transaction (WR-01).
    # A failure here is isolated — it does not affect the scan record (already committed).
    for row in audit_rows:
        db.add(row)
    try:
        db.commit()
    except Exception as exc:
        logger.warning("Audit row commit failed: %s", safe_str(exc))


# ---------------------------------------------------------------------------
# Hardware lifecycle dispatch entry point (HWLC-14) — sibling, not a widened
# dispatch_notifications() (D-03: the trigger path has no ScheduledRun/
# ScheduledScan counterpart to (run, schedule, db)).
# ---------------------------------------------------------------------------


def dispatch_hardware_lifecycle_notifications(
    events,
    db: Session,
    *,
    dashboard_base_url: Optional[str] = None,
    config_path: Optional[str] = None,
) -> None:
    """Evaluate the hardware-lifecycle trigger and fan out to email + webhook only.

    Called by the hardware_drift caller (plan 161-04) once new HardwareDriftEvent
    rows have been reconciled/written. This function MUST NOT be called from
    dispatch_notifications() or vice versa — no scheduler DB path plumbing here.

    Args:
        events: Iterable of HardwareDriftEvent rows (or duck-typed equivalents)
            produced by this scan/reconcile cycle.
        db: Active DB session — used to write IntegrationDelivery audit rows.
        dashboard_base_url: Optional base URL for the QUIRK dashboard.
        config_path: The scan's own config file (249 D-13/A-04). Its
            notifications: block wins when present (even with the key false);
            otherwise QUIRK_CONFIG_PATH is used.

    Returns:
        None. Delivery failures are logged; the function always returns normally.
    """
    # Import locally — hardware_drift is the caller of this module in plan
    # 161-04, so a module-level import here would be circular.
    from quirk.scanner.hardware_drift import tier_direction

    # Config gate first (mirrors dispatch_notifications lines 157-160).
    notify_cfg: Optional[NotifyCfg] = (
        load_notifications_config(config_path) if config_path else None
    )
    if notify_cfg is None:
        notify_cfg = load_notifications_config()
    if notify_cfg is None or not getattr(notify_cfg, "notify_on_hardware_lifecycle", False):
        return

    # Trigger filter (D-02): worsening tier crossings and any EOL state change.
    qualifying = []
    for e in events:
        event_type = getattr(e, "event_type", None)
        if event_type == "tier_crossing":
            direction = tier_direction(
                getattr(e, "old_value", None), getattr(e, "new_value", None)
            )
            if direction == "worsened":
                qualifying.append(e)
        elif event_type == "eol_state_change":
            qualifying.append(e)

    if not qualifying:
        return

    # Build the shared content model once (one-content-model pattern).
    summary = build_hardware_lifecycle_summary(
        qualifying, dashboard_base_url=dashboard_base_url
    )
    payload = to_hardware_lifecycle_payload(summary)

    # Composite audit identifier (D-05, no schema migration): IntegrationDelivery.scan_id
    # is reused as a composite string because a drift event is not a scan session.
    first = qualifying[0]
    scan_id = f"{first.host}:{first.port}:{first.event_type}:{first.id}"

    # Fan out to EMAIL and WEBHOOK ONLY (D-04) — slack/CEF/Jira/ServiceNow untouched.
    audit_rows = []

    if notify_cfg.email is not None:
        row_email = IntegrationDelivery(
            scan_id=scan_id,
            destination="email",
            status="ok",
            attempted_at=datetime.now(timezone.utc).replace(tzinfo=None),
            error_summary=None,
        )
        try:
            _channel_send_email(notify_cfg.email, summary)
        except Exception as exc:
            row_email.status = "failed"
            row_email.error_summary = safe_str(exc)
            logger.warning(
                "Delivery failed (email): %s",
                safe_str(exc),
            )
        audit_rows.append(row_email)

    if notify_cfg.webhook is not None:
        row_webhook = IntegrationDelivery(
            scan_id=scan_id,
            destination="webhook",
            status="ok",
            attempted_at=datetime.now(timezone.utc).replace(tzinfo=None),
            error_summary=None,
        )
        try:
            _channel_send_webhook(notify_cfg.webhook, payload)
        except Exception as exc:
            row_webhook.status = "failed"
            row_webhook.error_summary = safe_str(exc)
            logger.warning(
                "Delivery failed (webhook): %s",
                safe_str(exc),
            )
        audit_rows.append(row_webhook)

    for row in audit_rows:
        db.add(row)
    try:
        db.commit()
    except Exception as exc:
        logger.warning("Audit row commit failed: %s", safe_str(exc))
