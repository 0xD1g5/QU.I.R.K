"""GET /api/trends — trend report for the two most recent distinct scan sessions.

Returns HTTP 200 with score_delta=null and zeroed counts when fewer than two
distinct sessions exist (D-06). NULL scanned_at rows are excluded from session
grouping and endpoint fetches (D-13).

Sessions are grouped by scan_run_id via the shared
quirk.intelligence.trends.list_session_timestamps (legacy NULL-run rows fall
back to millisecond buckets, CR-05).

Phase 258 CAL-02 (D-02 / D-03): both routes score each session with that
session's recorded calibration through trends._session_calibration (the
resolver keyed on the session's scan_run_id), and disclose the D-03 note when
it was not recorded.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import List

from fastapi import APIRouter, Depends, Query
from quirk.dashboard.api.middleware.auth import require_auth
from sqlalchemy.orm import Session

from quirk.dashboard.api._timestamp_utils import stamp_utc_iso
from quirk.dashboard.api.deps import get_db
from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings
from quirk.dashboard.api.schemas import (
    FindingCounts,
    SampleFinding,
    SeverityTransitionResponse,
    TrendReportResponse,
    TrendSessionPoint,
    TrendTimelineResponse,
)
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.calibration import calibration_note
from quirk.intelligence.scoring import compute_readiness_score
from quirk.intelligence.trends import (
    _count_findings_by_bucket,
    _fetch_session_endpoints,
    _session_calibration,
    compute_trend_report,
    list_session_timestamps,
)
from quirk.util.safe_exc import safe_str

logger = logging.getLogger(__name__)

router = APIRouter(dependencies=[Depends(require_auth)])


def _list_session_timestamps(db: Session) -> List[datetime]:
    """Delegate to the shared lister; kept for existing importers (D-10)."""
    return list_session_timestamps(db, limit=10, complete_only=True)


@router.get("/trends", response_model=TrendReportResponse)
def get_trends(db: Session = Depends(get_db)) -> TrendReportResponse:
    """GET /api/trends — trend report for the two most recent distinct scan sessions.

    Returns HTTP 200 with score_delta=null and zeroed counts when fewer than two
    distinct sessions exist (D-06). NULL scanned_at rows excluded (D-13).
    """
    sessions = _list_session_timestamps(db)

    # 0-session case: empty DB — return default TrendReportResponse with all nulls/zeros
    if len(sessions) == 0:
        return TrendReportResponse()

    # 1-session case (D-06): single-session response, score_delta=None
    if len(sessions) == 1:
        report = compute_trend_report(
            current_ts=sessions[0],
            previous_ts=None,
            db=db,
            findings_deriver=derive_dashboard_scoring_findings,
        )
        return _to_response(report)

    # 2+ session case: compare two most recent distinct sessions
    report = compute_trend_report(
        current_ts=sessions[0],
        previous_ts=sessions[1],
        db=db,
        findings_deriver=derive_dashboard_scoring_findings,
    )
    return _to_response(report)


def _to_response(report) -> TrendReportResponse:
    """Convert TrendReport dataclass to TrendReportResponse Pydantic model."""
    return TrendReportResponse(
        current_session_ts=report.current_session_ts,
        previous_session_ts=report.previous_session_ts,
        current_score=report.current_score,
        previous_score=report.previous_score,
        score_delta=report.score_delta,
        new_high=report.new_high,
        new_medium=report.new_medium,
        new_low=report.new_low,
        resolved_high=report.resolved_high,
        resolved_medium=report.resolved_medium,
        resolved_low=report.resolved_low,
        scan_errors_new_count=report.scan_errors_new_count,
        scan_errors_resolved_count=report.scan_errors_resolved_count,
        new_findings_sample=[
            SampleFinding(
                host=s.host,
                port=s.port,
                protocol=s.protocol,
                severity=s.severity,
                title=s.title,
            )
            for s in report.new_findings_sample
        ],
        resolved_findings_sample=[
            SampleFinding(
                host=s.host,
                port=s.port,
                protocol=s.protocol,
                severity=s.severity,
                title=s.title,
            )
            for s in report.resolved_findings_sample
        ],
        severity_transitions=[
            SeverityTransitionResponse(
                host=t.host,
                port=t.port,
                protocol=t.protocol,
                previous_severity=t.previous_severity,
                current_severity=t.current_severity,
                title=t.title,
            )
            for t in report.severity_transitions
        ],
        new_total=report.new_total,
        resolved_total=report.resolved_total,
        calibration_note=report.calibration_note,
        calibration_profile=report.calibration_profile,
        calibration_recorded=report.calibration_recorded,
        previous_calibration_profile=report.previous_calibration_profile,
        previous_calibration_recorded=report.previous_calibration_recorded,
        calibration_changed=report.calibration_changed,
        calibration_change_note=report.calibration_change_note,
    )


@router.get("/trends/timeline", response_model=TrendTimelineResponse)
def get_trends_timeline(
    n: int = Query(default=30, ge=2, le=200),
    db: Session = Depends(get_db),
) -> TrendTimelineResponse:
    """Multi-scan timeline endpoint (TREND-01).

    Returns up to n most-recent sessions, newest-first. Each session
    carries the overall readiness score, all 6 subscores, and severity-
    bucketed finding counts. Auth is inherited from the router-level
    dependencies=[Depends(require_auth)] declaration — no per-route
    annotation needed (RESEARCH.md Pitfall 5).
    """
    sessions = list_session_timestamps(db, limit=n, complete_only=True)
    if not sessions:
        return TrendTimelineResponse(sessions=[], unscored_sessions=0)
    points: List[TrendSessionPoint] = []
    unscored = 0
    for ts in sessions:
        eps = _fetch_session_endpoints(db, ts)
        if not eps:
            continue
        # Phase 264 D-08 (SENSOR-10): one session that fails to score is not
        # plotted and is counted, rather than failing the whole timeline
        # (Phase 228 D-08/D-12 had no handler here).
        try:
            findings = derive_dashboard_scoring_findings(eps)
            evidence = build_evidence_summary(eps, findings)
            # Phase 258 D-02: this session's own calibration, never the newest one's.
            cal_profile, cal_weights, cal_recorded = _session_calibration(db, eps)
            score_dict = compute_readiness_score(
                evidence, profile=cal_profile, weights=cal_weights,
            )
            sub = score_dict["subscores"]
            # Phase 237 D-13: per-finding buckets of the same derived list the
            # score above was computed from, never the raw endpoint severity.
            counts = _count_findings_by_bucket(findings)
            point = TrendSessionPoint(
                session_ts=stamp_utc_iso(ts),
                # Phase 199 / TRIAGE-10: score_dict["score"] may be None (zero
                # domains assessed) or fractional (e.g. 71.4) — both pass
                # through unchanged. An unassessed session carries score=None
                # through TrendSessionPoint; the frontend renders the gap.
                score=score_dict["score"],
                subscores=sub,
                finding_counts=FindingCounts(
                    high=counts.get("high", 0),
                    medium=counts.get("medium", 0),
                    low=counts.get("low", 0),
                ),
                calibration_profile=cal_profile,
                calibration_recorded=cal_recorded,
                calibration_note=calibration_note(cal_profile, cal_recorded),
            )
        except Exception as exc:
            logger.warning(
                "trends timeline: scoring failed for session %s: %s",
                ts, safe_str(exc),
            )
            unscored += 1
            continue
        points.append(point)
    return TrendTimelineResponse(sessions=points, unscored_sessions=unscored)
