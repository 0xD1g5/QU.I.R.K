"""quirk.merge.scan — Cross-sensor merge pipeline (Phase 110 MERGE-01/02/04/05).

merge_scan() assembles the union of every CryptoEndpoint row of each sensor's
latest push (FIND-13, Phase 229) plus NULL-sensor local rows, runs the canonical engine chain (build_evidence_summary →
compute_readiness_score → build_cbom) exactly ONCE over the full union (Option A),
computes a coverage_warning from Sensor push recency, and persists the merged
result as a MergeRun row — without rewriting the source endpoints' scanned_at.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from sqlalchemy import func
from sqlalchemy.orm import Session

from quirk.cbom.bridge import _detect_crypto_bridges, _confirm_upstream_mitigation  # Phase 129 HWCOMPAT-03 / Phase 140 BRIDGE-01
from quirk.cbom.builder import build_cbom
from quirk.cbom.writer import write_cbom_files

logger = logging.getLogger(__name__)
from quirk.intelligence.calibration import DEFAULT_PROFILE, VALID_PROFILES
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.scoring import compute_readiness_score
from quirk.models import CryptoEndpoint, MergeRun, Sensor, SensorPush

FindingsDeriver = Callable[[Sequence[Any]], List[Mapping[str, Any]]]


def _default_report_deriver(
    endpoints: Sequence[Any],
    tls_designated_ports: Optional[Sequence[int]] = None,
) -> List[Mapping[str, Any]]:
    """Report-composer default deriver (lazy import avoids an import cycle).

    Phase 266 D-15: ``tls_designated_ports`` is the console's
    ``scan.tls_designated_ports`` resolved by the merge entry point; None keeps
    the well-known ports only (library callers unchanged).
    """
    from types import SimpleNamespace

    from quirk.engine.findings_evaluator import derive_report_findings

    cfg = SimpleNamespace(scan=SimpleNamespace(
        tls_designated_ports=list(tls_designated_ports or [])))
    return derive_report_findings(endpoints, cfg)

# Redefined locally to avoid importing from the dashboard layer (D-06 seam).
# Phase 210 / D-11: this is DELIBERATELY no longer the same contract as
# quirk/dashboard/api/routes/scan.py's SESSION_BRACKET. That window is now a
# NULL-scan_run_id-only fallback (Phase 210 / XSURF-03 / D-09) — it no longer
# participates when a scan_run_id is available. This module's window has a
# different job: Part 2's NULL-sensor local-row union (below, ~:128-139)
# legitimately spans a single local scan's endpoints by sensor_id/time, not
# by scan_run_id, so a 5-minute window is still the right tool here. Do not
# re-couple the two values on the assumption they must match.
_SESSION_BRACKET = timedelta(minutes=5)

# Sensors not pushed in more than stale_days are omitted from the warning
# (assumed decommissioned / intentionally offline).
_DEFAULT_STALE_DAYS = 30


def _build_coverage_warning(
    sensors: List[Sensor],
    now: datetime,
    stale_days: int = _DEFAULT_STALE_DAYS,
) -> Optional[Dict[str, Any]]:
    """Compute coverage_warning from sensor push recency.

    Returns None when all enrolled sensors are current.
    Returns {"missing_sensors": [ids], "reason": str} when any enrolled,
    non-stale sensor is overdue (last_push_at is None or now > last_push_at + 2×cadence).

    A sensor enrolled but silent for > stale_days is excluded (assumed decommissioned).
    """
    stale_cutoff = timedelta(days=stale_days)
    overdue: List[str] = []

    for s in sensors:
        if s.last_push_at is None:
            # Never pushed — check enrollment age.  If enrolled long ago (past
            # stale_days) with no push ever, treat as decommissioned and exclude
            # rather than warning forever (WR-02).
            ref_ts = s.enrolled_at
            if ref_ts is not None:
                silent_duration = now - ref_ts
                if silent_duration > stale_cutoff:
                    continue  # decommissioned / forgotten enrollment — exclude
            overdue.append(s.sensor_id)
        else:
            # Exclude sensors silent for > stale_days (decommissioned / intentionally offline)
            silent_duration = now - s.last_push_at
            if silent_duration > stale_cutoff:
                continue
            # Overdue: now > last_push_at + 2 × expected cadence
            # Guard against NULL expected_cadence_minutes (WR-03)
            cadence_minutes = s.expected_cadence_minutes
            if cadence_minutes is None:
                cadence_minutes = 1440  # fallback to 24h (architecture §6)
            cadence = timedelta(minutes=cadence_minutes)
            if now > s.last_push_at + 2 * cadence:
                overdue.append(s.sensor_id)

    if not overdue:
        return None

    return {
        "missing_sensors": overdue,
        "reason": (
            f"{len(overdue)} enrolled sensor(s) have not pushed within "
            f"2× their expected cadence: {', '.join(overdue)}"
        ),
    }


def latest_push_per_sensor(db: Session) -> Dict[str, Any]:
    """Phase 264 SENSOR-11 D-11: each sensor's latest push, by scan time.

    The one "latest push" selection. Key, greatest wins:
    (coalesce(scanned_at, received_at), received_at, id). So the push with the
    latest scan wins even when it was ingested first (an older air-gap file
    imported late, or a late HTTPS push); a scan-time tie goes to the later
    receipt; pre-264 rows (scanned_at NULL) order by receipt time as before.
    Compared in Python so no ordering depends on SQLite text comparison.
    Returns {sensor_id: row} where row has sensor_id, payload_id,
    schema_version, scanned_at, received_at and id. Read-only.
    """
    best: Dict[str, Any] = {}
    best_key: Dict[str, tuple] = {}
    for row in db.query(
        SensorPush.sensor_id,
        SensorPush.payload_id,
        SensorPush.schema_version,
        SensorPush.scanned_at,
        SensorPush.received_at,
        SensorPush.id,
    ).all():
        key = (row.scanned_at or row.received_at, row.received_at, row.id)
        if row.sensor_id not in best_key or key > best_key[row.sensor_id]:
            best_key[row.sensor_id] = key
            best[row.sensor_id] = row
    return best


def _assemble_union(
    db: Session,
) -> List[CryptoEndpoint]:
    """Assemble the union of:
    1. Every row of each sensor's latest push (FIND-13, D-13): the push chosen
       by latest_push_per_sensor (latest scan time; receipt time breaks ties
       and orders pre-264 rows) names a payload_id, and rows are selected on
       sensor_id AND push_payload_id. A sensor with no tagged rows (legacy,
       pre-Phase-229 ingest) falls back to rows within _SESSION_BRACKET of its
       max scanned_at. A latest push with zero endpoints yields zero rows.
    2. NULL-sensor local rows within _SESSION_BRACKET of the latest local scanned_at.

    Order is deterministic: sensors sorted, rows by CryptoEndpoint.id, local rows
    after (CD-05). Source rows are returned read-only (MERGE-05).
    """
    union: List[CryptoEndpoint] = []

    # --- Part 1: Latest push per enrolled sensor ----------------------------
    latest: Dict[str, str] = {
        sid: row.payload_id for sid, row in latest_push_per_sensor(db).items()
    }

    tagged_sensors = {
        r[0]
        for r in db.query(CryptoEndpoint.sensor_id)
        .filter(
            CryptoEndpoint.sensor_id.isnot(None),
            CryptoEndpoint.push_payload_id.isnot(None),
        )
        .distinct()
        .all()
    }
    all_sensors = sorted(
        r[0]
        for r in db.query(CryptoEndpoint.sensor_id)
        .filter(CryptoEndpoint.sensor_id.isnot(None))
        .distinct()
        .all()
    )
    for sid in all_sensors:
        if sid in tagged_sensors:
            pid = latest.get(sid)
            if pid is None:
                continue
            rows = (
                db.query(CryptoEndpoint)
                .filter(
                    CryptoEndpoint.sensor_id == sid,
                    CryptoEndpoint.push_payload_id == pid,
                )
                .order_by(CryptoEndpoint.id)
                .all()
            )
        else:
            max_ts = (
                db.query(func.max(CryptoEndpoint.scanned_at))
                .filter(CryptoEndpoint.sensor_id == sid)
                .scalar()
            )
            if max_ts is None:
                # 229-REVIEW WR-01: every row of this legacy sensor has a NULL
                # scanned_at (nullable column; _parse_dt yields None for a
                # missing/invalid stamp). No bracket can be built, and the old
                # max-scanned_at join contributed nothing either - skip it
                # rather than raise TypeError (a 500 on /api/merge/latest).
                continue
            rows = (
                db.query(CryptoEndpoint)
                .filter(
                    CryptoEndpoint.sensor_id == sid,
                    CryptoEndpoint.scanned_at >= max_ts - _SESSION_BRACKET,
                    CryptoEndpoint.scanned_at <= max_ts,
                )
                .order_by(CryptoEndpoint.id)
                .all()
            )
        union.extend(rows)

    # --- Part 2: NULL-sensor local rows (SESSION_BRACKET window) ------------
    latest_local_ts = (
        db.query(func.max(CryptoEndpoint.scanned_at))
        .filter(CryptoEndpoint.sensor_id.is_(None))
        .scalar()
    )
    if latest_local_ts is not None:
        local_eps: List[CryptoEndpoint] = (
            db.query(CryptoEndpoint)
            .filter(
                CryptoEndpoint.sensor_id.is_(None),
                CryptoEndpoint.scanned_at >= latest_local_ts - _SESSION_BRACKET,
                CryptoEndpoint.scanned_at <= latest_local_ts,
            )
            .order_by(CryptoEndpoint.id)
            .all()
        )
        union.extend(local_eps)

    return union


def merge_scan(
    db: Session,
    *,
    now: Optional[datetime] = None,
    stale_days: int = _DEFAULT_STALE_DAYS,
    profile: str = "balanced",
    weights: Optional[Dict[str, float]] = None,
    output_dir: Optional[str] = None,
    findings_deriver: Optional[FindingsDeriver] = None,
    calibration_recorded: bool = False,
    tls_designated_ports: Optional[list] = None,
) -> Dict[str, Any]:
    """Run the cross-sensor merge pipeline and return a result dict.

    Steps:
    1. Assemble the union (latest-per-sensor + NULL-sensor local window).
    2. Compute coverage_warning from Sensor.last_push_at recency.
    3. Option A: ONE call to build_evidence_summary(union) → compute_readiness_score(evidence).
    4. build_cbom(union) → write_cbom_files() for the CBOM artifacts on disk.
    5. Guard empty union: return a coverage_warning noting no data rather than a clean 100.
    6. Persist a MergeRun row (scan_id, merged_at, endpoint_count, sensor_count, score,
       coverage_warning_json). Source CryptoEndpoint.scanned_at is NEVER rewritten.

    Args:
        db: SQLAlchemy session (caller manages lifecycle via get_session or similar).
            The caller (or get_session context manager) is responsible for commit.
        now: Injectable reference time (defaults to datetime.now(timezone.utc) naive)
            for testing.
        stale_days: Sensors silent for longer than this are excluded from coverage checks.
        profile: Scoring profile — "strict" | "balanced" | "lenient" (Phase 258
            D-04: callers pass the console's configured intelligence.profile,
            resolved by load_console_calibration() at merge time).
        weights: Optional intelligence.calibration_overrides dict for
            compute_readiness_score. profile and weights are recorded on the
            MergeRun row (calibration_profile / calibration_overrides_json) so
            /api/merge/latest rescoring uses the same calibration (D-04).
        calibration_recorded: 258 review WR-03. False when ``profile`` /
            ``weights`` are a fallback (no readable console config, see
            load_console_calibration's ``from_config``): the MergeRun records
            NULL calibration columns, so resolve_merge_calibration reports it
            as not recorded (D-03). 258 review-2 IN-01: it defaults to False
            (a caller that omits it records nothing), and when False the merge
            is scored balanced without overrides, the same calibration
            /api/merge/latest rescores an unrecorded run with.
        output_dir: Directory for CBOM artifact output.  When None, CBOM artifacts
            are not written and cbom_json_path / cbom_xml_path will be None in the
            result dict.
        findings_deriver: Optional callable mapping the union rows to findings
            for scoring; defaults to the report composer (Phase 228 D-09/D-10).

    Returns:
        Dict with keys: scan_id, score, rating, subscores, drivers, coverage_warning,
        endpoint_count, sensor_count, cbom_json_path, cbom_xml_path.
    """
    if now is None:
        now = datetime.now(timezone.utc).replace(tzinfo=None)

    # Phase 258 D-04: one calibration for the whole merged view, recorded on
    # the MergeRun row (both the normal and the empty-union row) in the same
    # normalised form compute_readiness_score scores with.
    cal_profile = str(profile or DEFAULT_PROFILE).strip().lower()
    if cal_profile not in VALID_PROFILES:
        cal_profile = DEFAULT_PROFILE
    cal_overrides_json = (
        json.dumps(dict(weights), sort_keys=True) if weights else None
    )
    # 258 review WR-03: a fallback calibration is never recorded as if the
    # console had configured it. review-2 IN-01: an unrecorded merge is scored
    # balanced without overrides, so MergeRun.score equals the number
    # /api/merge/latest computes for it (resolve_merge_calibration -> balanced).
    if not calibration_recorded:
        cal_profile, weights, cal_overrides_json = DEFAULT_PROFILE, None, None
    rec_profile = cal_profile if calibration_recorded else None
    rec_overrides_json = cal_overrides_json if calibration_recorded else None

    # 1. Assemble union (READ ONLY — never mutate scanned_at)
    union = _assemble_union(db)

    # 2. Coverage warning from enrolled sensor push recency
    sensors = db.query(Sensor).all()
    coverage_warning = _build_coverage_warning(sensors, now, stale_days=stale_days)

    # 3. Guard empty union (T-110-03 / Pitfall 4): do not silently score 100
    if not union:
        if coverage_warning is None:
            coverage_warning = {
                "missing_sensors": [],
                "reason": "No endpoints found — no sensors enrolled and no local scan data.",
            }
        scan_id = now.isoformat(sep=" ")
        # Persist empty merge result — commit is caller's responsibility (WR-04)
        merge_row = MergeRun(
            scan_id=scan_id,
            merged_at=now,
            endpoint_count=0,
            sensor_count=len(sensors),
            score=None,
            coverage_warning_json=json.dumps(coverage_warning),
            calibration_profile=rec_profile,
            calibration_overrides_json=rec_overrides_json,
        )
        db.add(merge_row)
        db.flush()
        return {
            "scan_id": scan_id,
            "score": None,
            "rating": None,
            "subscores": {},
            "drivers": [],
            "coverage_warning": coverage_warning,
            "endpoint_count": 0,
            "sensor_count": len(sensors),
            "cbom_json_path": None,
            "cbom_xml_path": None,
        }

    # 4. Option A: ONE call over the FULL UNION (MERGE-02 — never average per-segment)
    # Phase 228 (XSURF-07, D-10/D-11): findings are derived over the union, not per sensor; the rating is printed by `quirk sensor merge`, so a findings-less score was never safe.
    # Phase 199 / TRIAGE-10: this WRITE path still persists scoring.py's int
    # into MergeRun.score (unchanged, correct) — only the READ transport
    # (MergeLatestData.score/per_segment_scores) was widened to
    # Optional[float]; no code here changed.
    # Phase 266 D-15: the default deriver uses the console's designated TLS
    # ports passed by the entry point (None -> well-known ports only).
    derive = findings_deriver or (
        lambda eps: _default_report_deriver(eps, tls_designated_ports)
    )
    evidence = build_evidence_summary(union, derive(union))
    score_result = compute_readiness_score(evidence, profile=cal_profile, weights=weights)

    # 5. Build CBOM over the full union and write artifacts (CR-01)
    # Phase 129 HWCOMPAT-03/05: load HardwareDevice rows for bridge detection + CBOM Pass 4.
    # Phase 262 D-06: scoped to this merge's own union (the push_payload_ids of
    # its sensor rows plus the scan_run_ids of its local rows); legacy NULL rows
    # are excluded (D-04). The per-device dict, including the cve_* keys, comes
    # from the shared fastapi-free projection (D-09). Convert to dicts INSIDE
    # this scope to avoid DetachedInstanceError (Pitfall 6 in RESEARCH.md).
    hw_devices_for_cbom: list[dict] = []
    try:
        from quirk.models_util import scan_hardware_devices
        from quirk.scanner.hardware_projection import project_hardware_device

        _run_ids = {ep.scan_run_id for ep in union if getattr(ep, "scan_run_id", None)}
        _push_ids = {ep.push_payload_id for ep in union if getattr(ep, "push_payload_id", None)}
        for _d in scan_hardware_devices(
            db, scan_run_ids=_run_ids, push_payload_ids=_push_ids
        ):
            hw_devices_for_cbom.append(project_hardware_device(_d))
    except Exception as _hw_exc:
        logger.warning(
            "hw_devices load for CBOM skipped (non-fatal): %s",
            type(_hw_exc).__name__,
            exc_info=True,
        )
    bom = build_cbom(
        union,
        hw_devices=_confirm_upstream_mitigation(_detect_crypto_bridges(hw_devices_for_cbom)),
    )
    cbom_json_path: Optional[str] = None
    cbom_xml_path: Optional[str] = None
    if output_dir is not None:
        stamp = now.strftime("%Y%m%dT%H%M%S")
        cbom_json_path, cbom_xml_path = write_cbom_files(bom, output_dir, stamp)

    # 6. Persist merge result as a MergeRun row (source scanned_at NOT mutated)
    # Commit is the caller's responsibility (WR-04); flush ensures the row is
    # visible within the same session without committing mid-unit-of-work.
    scan_id = now.isoformat(sep=" ")
    cw_json = json.dumps(coverage_warning) if coverage_warning is not None else None

    # Phase 258 A-04: ADVISORY sentinel rows (port 0, coverage skips pushed
    # by 1.2.0 sensors) are disclosure rows, not endpoints, so they never
    # count toward the merged endpoint_count.
    endpoint_count = sum(
        1 for ep in union if (getattr(ep, "protocol", None) or "") != "ADVISORY"
    )

    merge_row = MergeRun(
        scan_id=scan_id,
        merged_at=now,
        endpoint_count=endpoint_count,
        sensor_count=len(sensors),
        score=int(score_result["score"]) if score_result.get("score") is not None else None,
        coverage_warning_json=cw_json,
        calibration_profile=rec_profile,
        calibration_overrides_json=rec_overrides_json,
    )
    db.add(merge_row)
    db.flush()

    return {
        "scan_id": scan_id,
        "score": score_result.get("score"),
        "rating": score_result.get("rating"),
        "subscores": score_result.get("subscores", {}),
        "drivers": score_result.get("drivers", []),
        "coverage_warning": coverage_warning,
        "endpoint_count": endpoint_count,
        "sensor_count": len(sensors),
        "cbom_json_path": cbom_json_path,
        "cbom_xml_path": cbom_xml_path,
    }
