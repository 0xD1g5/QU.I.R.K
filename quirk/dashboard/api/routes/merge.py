"""GET /api/merge/latest — Phase 111 DASH-03: merged scan result with per-segment scores.

Returns the latest MergeRun row plus per-segment scores recomputed on read (Option A).
Read-only — no db.add/flush/commit anywhere in this module (Trap T6).

Security contract:
- Router-level Depends(require_auth) — no per-handler bypass possible (T-111-01).
- coverage_warning_json deserialization wrapped in try/except (T-111-03 / Trap T8).
- No SQL string interpolation — _assemble_union uses ORM only.
- No db writes (T-111-04 / Trap T6).
"""
from __future__ import annotations

import json
import logging
from collections import defaultdict
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from quirk.dashboard.api.deps import get_db
from quirk.dashboard.api.middleware.auth import require_auth
from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings
from quirk.dashboard.api.schemas import (
    MergeCoverageSkip,
    MergeLatestData,
    MergeLatestResponse,
)
from quirk.intelligence.calibration import calibration_note, resolve_merge_calibration
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.scoring import compute_readiness_score
from quirk.merge.scan import _assemble_union
from quirk.models import CryptoEndpoint, MergeRun, SensorPush
from quirk.scanner.target_outcome import COVERAGE_SKIP_ADVISORY_CATEGORIES

logger = logging.getLogger(__name__)

# Phase 258 A-04: the first push envelope version that carries coverage-skip
# ADVISORY rows (D-06). A sensor whose latest push is older reports "not
# reported", never "no skips".
_SKIP_REPORTING_MIN_SCHEMA = (1, 2, 0)


def _schema_tuple(version: Optional[str]) -> Optional[tuple]:
    """'1.2.0' -> (1, 2, 0); None or unparseable -> None (treated as older)."""
    if not isinstance(version, str):
        return None
    try:
        return tuple(int(part) for part in version.strip().split("."))
    except ValueError:
        return None


def _coverage_skips(endpoints: List[CryptoEndpoint]) -> List[MergeCoverageSkip]:
    """Phase 258 D-06: one entry per coverage-skip ADVISORY row in the union."""
    return [
        MergeCoverageSkip(
            sensor_id=ep.sensor_id,
            segment=ep.segment,
            host=ep.host,
            category=ep.scan_error_category,
        )
        for ep in endpoints
        if ep.protocol == "ADVISORY"
        and ep.scan_error_category in COVERAGE_SKIP_ADVISORY_CATEGORIES
    ]


def _sensors_without_skip_reporting(db: Session) -> List[str]:
    """Phase 258 A-04: sensors whose latest push (max received_at, tie max id,
    the same "latest" _assemble_union uses) has schema_version NULL or below
    1.2.0. Read-only."""
    latest: Dict[str, Optional[str]] = {}
    for sid, version in (
        db.query(SensorPush.sensor_id, SensorPush.schema_version)
        .order_by(SensorPush.sensor_id, SensorPush.received_at, SensorPush.id)
        .all()
    ):
        latest[sid] = version  # last wins
    out = []
    for sid, version in latest.items():
        parsed = _schema_tuple(version)
        if parsed is None or parsed < _SKIP_REPORTING_MIN_SCHEMA:
            out.append(sid)
    return sorted(out)

# ---------------------------------------------------------------------------
# Router — router-level auth (M2M read endpoint — T-111-01)
# ---------------------------------------------------------------------------
router = APIRouter(dependencies=[Depends(require_auth)])


# ---------------------------------------------------------------------------
# GET /api/merge/latest
# ---------------------------------------------------------------------------

@router.get("/merge/latest")
def get_merge_latest(db: Session = Depends(get_db)) -> dict:
    """GET /api/merge/latest — return latest MergeRun + per-segment Option-A scores.

    Graceful no-merge: returns {"merge": null} when no merge_run row exists.
    Per-segment recompute groups endpoints by ep.segment (NOT ep.sensor_id) — Trap T5.
    Read-only — never calls db.add/flush/commit — Trap T6.
    """
    # ------------------------------------------------------------------
    # Fetch latest MergeRun row (most recent by merged_at)
    # ------------------------------------------------------------------
    latest_run: MergeRun | None = (
        db.query(MergeRun).order_by(MergeRun.merged_at.desc()).first()
    )
    if latest_run is None:
        # 199 review WR-01: mode="json" so UTCDateTime's when_used="json"
        # serializer runs (python-mode model_dump() would bypass the SCORE-03
        # UTC-offset stamping contract).
        return MergeLatestResponse(merge=None).model_dump(mode="json")

    # ------------------------------------------------------------------
    # Parse coverage_warning_json (Trap T8: malformed JSON → None, no 500)
    # ------------------------------------------------------------------
    coverage_warning = None
    if latest_run.coverage_warning_json is not None:
        try:
            coverage_warning = json.loads(latest_run.coverage_warning_json)
        except (ValueError, TypeError):
            logger.debug(
                "merge/latest: failed to parse coverage_warning_json for scan_id=%s",
                latest_run.scan_id,
            )

    # ------------------------------------------------------------------
    # Assemble endpoint union for per-segment recompute (read-only — T6)
    # ------------------------------------------------------------------
    endpoints: List[CryptoEndpoint] = _assemble_union(db)

    # ------------------------------------------------------------------
    # Phase 258 D-04 / D-02: ONE calibration for the whole merged view —
    # the one recorded on this MergeRun at merge time — used for the overall
    # score and every per-segment score. Never per-sensor profiles, never the
    # console config as it is now. NULL columns (pre-258 run) or malformed
    # overrides -> fallback + the D-03 note (resolver contract, T-258-19).
    # ------------------------------------------------------------------
    cal_profile, cal_weights, cal_recorded = resolve_merge_calibration(db, latest_run)

    # ------------------------------------------------------------------
    # Per-segment recompute: group by ep.segment, NOT ep.sensor_id — Trap T5
    # One Option-A score per distinct non-null segment.
    # ------------------------------------------------------------------
    segment_eps: Dict[str, List[CryptoEndpoint]] = defaultdict(list)
    for ep in endpoints:
        if ep.segment is not None:
            segment_eps[ep.segment].append(ep)

    per_segment_scores: Dict[str, Optional[float]] = {}
    for seg, eps in segment_eps.items():
        try:
            # Phase 228 D-08/D-10: findings derived over this segment's subset.
            evidence = build_evidence_summary(eps, derive_dashboard_scoring_findings(eps))
            result = compute_readiness_score(
                evidence, profile=cal_profile, weights=cal_weights,
            )
            per_segment_scores[seg] = result.get("score")
        except Exception as exc:
            logger.warning(
                "merge/latest: per-segment score failed for seg=%r: %s",
                seg,
                exc,
            )
            # Phase 199 / TRIAGE-10: a scoring failure is an unassessed
            # segment, not a segment that scored zero — None, never 0.
            per_segment_scores[seg] = None

    # ------------------------------------------------------------------
    # Recompute overall score from the SAME live union so overall and
    # per-segment gauges are always derived from one consistent dataset
    # (WR-04 / IN-02 consistency fix).  latest_run.score is the
    # point-in-time snapshot written at merge time — we keep it available
    # on the model but the displayed score comes from the live union.
    # ------------------------------------------------------------------
    live_score: Optional[float] = latest_run.score
    if endpoints:
        try:
            # Phase 228 D-08/D-10: findings derived over the whole union.
            overall_evidence = build_evidence_summary(
                endpoints, derive_dashboard_scoring_findings(endpoints)
            )
            overall_result = compute_readiness_score(
                overall_evidence, profile=cal_profile, weights=cal_weights,
            )
            live_score = overall_result.get("score")
        except Exception as exc:
            logger.warning(
                "merge/latest: overall score recompute failed, falling back to merge-time snapshot: %s",
                exc,
            )

    # ------------------------------------------------------------------
    # Build response
    # ------------------------------------------------------------------
    merge_data = MergeLatestData(
        scan_id=latest_run.scan_id,
        merged_at=latest_run.merged_at,
        score=live_score,
        endpoint_count=latest_run.endpoint_count or 0,
        sensor_count=latest_run.sensor_count or 0,
        coverage_warning=coverage_warning,
        per_segment_scores=per_segment_scores,
        calibration_profile=cal_profile,
        calibration_recorded=cal_recorded,
        calibration_note=calibration_note(cal_profile, cal_recorded),
        # Phase 258 D-06 / A-04: what the merged view did not cover.
        coverage_skips=_coverage_skips(endpoints),
        sensors_without_skip_reporting=_sensors_without_skip_reporting(db),
    )
    # 199 review WR-01: mode="json" so merged_at is serialized through the
    # UTCDateTime PlainSerializer (when_used="json") and carries its +00:00
    # offset — python-mode model_dump() left a naive datetime that FastAPI's
    # jsonable_encoder emitted WITHOUT the offset (SCORE-03 defect class).
    return MergeLatestResponse(merge=merge_data).model_dump(mode="json")
