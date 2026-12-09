"""quirk.notify.payload — Outbound payload whitelist + DriftSummary content model.

Phase 101 ISEC-03 / NOTIFY-01.

This module provides the two primitives that all notification channels and
downstream integration phases MUST consume:

1. DriftSummary — Shared content model, built once from a TrendReport and
   consumed by all channel formatters (mirrors v5.2 ExecContent / build_exec_content).
   Formatters receive this instance and format its fields — they do NOT re-derive
   content from raw TrendReport inputs.

2. to_integration_payload() — Canonical outbound field whitelist that exposes
   ONLY drift-level aggregate fields.  Downstream phases (103 SIEM, 104 Jira,
   105 ServiceNow) MUST call to_integration_payload() before building any
   outbound payload.  Topology fields (host, port, protocol) and
   new_findings_sample / resolved_findings_sample are EXCLUDED (ISEC-03).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from quirk.intelligence.trends import TrendReport
from quirk.severity_bands import band_for_score


# ---------------------------------------------------------------------------
# DriftSummary — one structured object consumed by all channel formatters
# ---------------------------------------------------------------------------


@dataclass
class DriftSummary:
    """Shared content model consumed by all channel formatters (NOTIFY-01).

    Mirrors v5.2 ExecContent: built once by build_drift_summary(), channel
    formatters receive this instance and format its fields — they do not
    re-derive content from raw TrendReport inputs.

    score_band: "CRITICAL" | "HIGH" | "MEDIUM" | "LOW" | "GOOD" | "NOT_ASSESSED"
    dashboard_url: None when dashboard_base_url is not configured.
    """

    current_score: Optional[int]
    previous_score: Optional[int]
    score_delta: Optional[int]
    # 188 review WR-03: "NOT_ASSESSED" when current_score is None (first scan,
    # or a completed scan that assessed zero domains) — never a fabricated
    # worst-case "CRITICAL" for a scan that measured nothing.
    score_band: str           # "CRITICAL" | "HIGH" | "MEDIUM" | "LOW" | "GOOD" | "NOT_ASSESSED"
    new_high: int
    new_medium: int
    new_low: int
    scan_id: str              # ISO timestamp from current_session_ts
    dashboard_url: Optional[str]
    # Phase 237 D-16: integer only (ISEC-03); last so positional callers still work.
    scan_errors_new_count: int = 0
    # 258 review WR-05: set when the delta compares two scans scored under
    # different calibrations; the Slack and email text print it verbatim.
    calibration_change_note: Optional[str] = None
    # 258 review-2 WR-02: set only across a calibration change: the delta with
    # both scans scored under the current calibration (the one the score
    # trigger tests). Slack and email print it under the change note.
    like_for_like_score_delta: Optional[float] = None


LIKE_FOR_LIKE_LINE = (
    "Like-for-like delta (both scans under the current calibration): {delta}"
)


def like_for_like_line(summary: "DriftSummary") -> Optional[str]:
    """WR-02: the like-for-like delta line, or None when there is none."""
    delta = getattr(summary, "like_for_like_score_delta", None)
    if delta is None or not getattr(summary, "calibration_change_note", None):
        return None
    if isinstance(delta, float) and not delta.is_integer():
        text = f"{delta:+.1f}"
    else:
        text = f"{int(delta):+d}"
    return LIKE_FOR_LIKE_LINE.format(delta=text)


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


# Phase 188 SCORE-07 / RQ-2 — vocabulary map from quirk.severity_bands'
# single-producer BAND_ORDER band names to this module's external notify
# severity vocabulary. This is a presentation-layer rename, not a threshold:
# the numeric boundaries below now come exclusively from
# quirk.severity_bands.BAND_THRESHOLDS via band_for_score(). Do not add a
# numeric literal here — that would recreate the third independently-drifted
# producer this fold closes (see CLAUDE.md's "requirement closed for one
# surface only" precedent, memory/BACK-33).
_BAND_TO_NOTIFY_SEVERITY: Dict[str, str] = {
    "EXCELLENT": "GOOD",
    "GOOD": "LOW",
    "MODERATE": "MEDIUM",
    "FAIR": "HIGH",
    "POOR": "CRITICAL",
}


def _score_to_band(score: Optional[int]) -> str:
    """Map a readiness score (0-100) to a severity band string.

    Boundaries derive from quirk.severity_bands.BAND_THRESHOLDS via
    band_for_score() — this module is no longer an independent producer of
    band thresholds (Phase 188 SCORE-07 / RQ-2 fold). Only the external
    notify vocabulary (CRITICAL/HIGH/MEDIUM/LOW/GOOD) is preserved here,
    via _BAND_TO_NOTIFY_SEVERITY, since renaming it would break existing
    notify consumers and is out of scope for this fold.

    188 review WR-03: None returns "NOT_ASSESSED", NOT "CRITICAL". Phase 188
    (SCORE-06) changed the meaning of a None score — it is no longer only
    "first scan, no previous data" but also "completed scan that assessed
    zero domains" (NOT_ASSESSED). Dispatching a fabricated worst-case
    CRITICAL for a scan that measured nothing contradicts the honest-absence
    principle every other Phase 188 surface adopted, so both None meanings
    now map to the honest neutral band "NOT_ASSESSED" (a deliberate
    behavior change from the pre-188 worst-case default, pinned by
    tests/test_notify_payload_whitelist.py).
    """
    if score is None:
        return "NOT_ASSESSED"
    band = band_for_score(score)
    return _BAND_TO_NOTIFY_SEVERITY[band]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def build_drift_summary(
    report: TrendReport,
    dashboard_base_url: Optional[str] = None,
    scan_id: str = "",
) -> DriftSummary:
    """Build the canonical DriftSummary from a TrendReport.

    Call once per dispatch cycle.  All channel formatters consume the returned
    DriftSummary — they do not call this function or touch TrendReport directly.

    Args:
        report: The computed TrendReport for the current scan session.
        dashboard_base_url: Optional base URL for the QUIRK dashboard.  When
            set, dashboard_url will be derived pointing to the trends view for
            this scan.  When unset, dashboard_url is None.
        scan_id: ISO timestamp string identifying the current scan session
            (typically report.current_session_ts.isoformat()).

    Returns:
        A DriftSummary instance ready for consumption by channel formatters.
    """
    score_band = _score_to_band(report.current_score)

    dashboard_url: Optional[str] = None
    if dashboard_base_url:
        # Strip trailing slash, append the trends route
        base = dashboard_base_url.rstrip("/")
        dashboard_url = f"{base}/trends"

    return DriftSummary(
        current_score=report.current_score,
        previous_score=report.previous_score,
        score_delta=report.score_delta,
        score_band=score_band,
        new_high=report.new_high,
        new_medium=report.new_medium,
        new_low=report.new_low,
        scan_id=scan_id,
        dashboard_url=dashboard_url,
        scan_errors_new_count=report.scan_errors_new_count,
        calibration_change_note=getattr(report, "calibration_change_note", None),
        like_for_like_score_delta=(
            getattr(report, "like_for_like_score_delta", None)
            if getattr(report, "calibration_changed", False) else None
        ),
    )


# ---------------------------------------------------------------------------
# HardwareLifecycleSummary — sibling content model (HWLC-14)
# ---------------------------------------------------------------------------


@dataclass
class HardwareLifecycleSummary:
    """Shared content model for hardware lifecycle drift notifications (HWLC-14).

    Sibling of DriftSummary — NOT a widening of it. HardwareDriftEvent's
    transition shape (host/port/event_type/old_value/new_value/detected_at)
    does not fit DriftSummary's score-delta shape, so a dedicated model is
    used instead (CONTEXT.md discretion note).

    dashboard_url: None when dashboard_base_url is not configured.
    """

    event_count: int
    events: List[dict] = field(default_factory=list)
    dashboard_url: Optional[str] = None


def build_hardware_lifecycle_summary(
    events,
    *,
    dashboard_base_url: Optional[str] = None,
) -> HardwareLifecycleSummary:
    """Build the canonical HardwareLifecycleSummary from HardwareDriftEvent rows.

    Sources fields from HardwareDriftEvent (NOT TrendReport/DriftSummary,
    whose score-delta shape does not apply here). Never dumps the ORM object —
    each event is reduced to an explicit dict of exactly the whitelisted keys.

    Args:
        events: Iterable of HardwareDriftEvent rows (or duck-typed equivalents).
        dashboard_base_url: Optional base URL for the QUIRK dashboard.

    Returns:
        A HardwareLifecycleSummary instance. An empty `events` iterable yields
        event_count == 0 and an empty events list — never raises.
    """
    event_dicts: List[dict] = []
    for e in events:
        detected_at = getattr(e, "detected_at", None)
        event_dicts.append(
            {
                "host": getattr(e, "host", None),
                "port": getattr(e, "port", None),
                "event_type": getattr(e, "event_type", None),
                "old_value": getattr(e, "old_value", None),
                "new_value": getattr(e, "new_value", None),
                "detected_at": detected_at.isoformat() if detected_at else None,
            }
        )

    dashboard_url: Optional[str] = None
    if dashboard_base_url:
        base = dashboard_base_url.rstrip("/")
        dashboard_url = f"{base}/hardware"

    return HardwareLifecycleSummary(
        event_count=len(event_dicts),
        events=event_dicts,
        dashboard_url=dashboard_url,
    )


def to_hardware_lifecycle_payload(summary: HardwareLifecycleSummary) -> dict:
    """Return a safe outbound dict containing ONLY whitelisted hardware-lifecycle fields.

    ISEC-03 ENFORCEMENT (T-161-01): exhaustive outbound key whitelist, mirroring
    to_integration_payload()'s style. Whitelisted top-level keys:
      event_type ("hardware_lifecycle" literal), event_count, events, dashboard_url

    EXCLUDED: HardwareDriftEvent.id and every other column (confirmed_at,
    is_partial_scan, etc.) — deliberately excluded as internal identifiers,
    never surfaced in outbound delivery payloads.
    """
    return {
        "event_type": "hardware_lifecycle",
        "event_count": summary.event_count,
        "events": summary.events,
        "dashboard_url": summary.dashboard_url,
        # EXCLUDED: HardwareDriftEvent.id and all other ORM columns — internal identifiers (ISEC-03)
    }


def to_integration_payload(report: TrendReport) -> dict:
    """Return a safe outbound dict containing ONLY whitelisted aggregate fields.

    ISEC-03 ENFORCEMENT: This is the single canonical outbound-field whitelist.
    Downstream phases (103 SIEM, 104 Jira, 105 ServiceNow) MUST call this
    function before building any outbound payload.  The returned dict contains
    NO topology fields (host, port, protocol) and NO new_findings_sample /
    resolved_findings_sample content.

    Whitelisted fields (drift-level aggregates only):
      current_score, previous_score, score_delta
      new_high, new_medium, new_low
      resolved_high, resolved_medium, resolved_low
      scan_errors_new_count
      current_session_ts (ISO string or None)
      previous_session_ts (ISO string or None)
      calibration_changed (bool), like_for_like_score_delta (258 review-2
        WR-02 / IN-06: a webhook consumer can tell a delta that crosses two
        calibrations from a like-for-like one; aggregates, no topology)

    EXCLUDED (ISEC-03 topology exclusion):
      new_findings_sample[].host / .port / .protocol — infra topology detail
      resolved_findings_sample — same concern
      scan_errors_resolved_count — internal operational metric, not drift signal
    """
    return {
        "current_score": report.current_score,
        "previous_score": report.previous_score,
        "score_delta": report.score_delta,
        "new_high": report.new_high,
        "new_medium": report.new_medium,
        "new_low": report.new_low,
        "resolved_high": report.resolved_high,
        "resolved_medium": report.resolved_medium,
        "resolved_low": report.resolved_low,
        "scan_errors_new_count": report.scan_errors_new_count,
        "current_session_ts": (
            report.current_session_ts.isoformat()
            if report.current_session_ts is not None
            else None
        ),
        "previous_session_ts": (
            report.previous_session_ts.isoformat()
            if report.previous_session_ts is not None
            else None
        ),
        "calibration_changed": bool(getattr(report, "calibration_changed", False)),
        # 258 review-3 IN-02: the same rule as DriftSummary (Slack/email): the
        # re-scored delta only across a calibration change, else None.
        "like_for_like_score_delta": (
            getattr(report, "like_for_like_score_delta", None)
            if getattr(report, "calibration_changed", False) else None
        ),
        # EXCLUDED: new_findings_sample[].host/port/protocol — infra topology (ISEC-03)
        # EXCLUDED: resolved_findings_sample — same topology-disclosure concern
    }
