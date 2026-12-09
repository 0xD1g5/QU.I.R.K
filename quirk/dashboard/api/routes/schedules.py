"""Schedules CRUD router — Phase 63 Plan 03 / SCHED-03.

Four endpoint families:
  GET    /api/schedules                list all schedules with next_run_at + last_run_status
                                        + last_run_failure_reason (200)
  POST   /api/schedules                create a schedule (201/400/409)
  PATCH  /api/schedules/{schedule_id}  toggle enabled flag (200/404)
  DELETE /api/schedules/{schedule_id}  delete schedule + runs (204/404)

Per CONTEXT.md D-04: first writable dashboard route — auth + CSRF at router level.
Per CONTEXT.md D-06: next_run_at computed on-the-fly via croniter, never stored.
Per RESEARCH.md Pitfall 1: all datetimes tz-naive UTC (datetime.now(timezone.utc).replace(tzinfo=None)).
  Phase 184.3 D-03b: the offset is now attached on the way out via stamp_utc_iso(), so naive-UTC
  storage and an offset-bearing wire format are not in contradiction — the offset is a
  serialization-boundary concern only.
Per RESEARCH.md Pitfall 3 / T-63-16: IntegrityError → fixed 409 message, never stringified.
SQLite FK cascade: explicit ScheduledRun delete before ScheduledScan delete.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import List, Optional

from croniter import croniter
from fastapi import APIRouter, Depends, HTTPException
from quirk.errors import format_error
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from quirk.dashboard.api._timestamp_utils import stamp_utc_iso
from quirk.dashboard.api.deps import get_db
from quirk.dashboard.api.middleware.auth import require_auth
from quirk.dashboard.api.middleware.csrf import require_csrf
from quirk.cli.schedule_cmd import CHECK_IN_TARGET_SENTINEL
from quirk.models import ScheduledRun, ScheduledScan
from quirk.otics_cadence import floor_advisory

router = APIRouter(dependencies=[Depends(require_auth), Depends(require_csrf)])
logger = logging.getLogger(__name__)


# ---------- Pydantic models (inline per D-11) ----------

class ScheduleCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255, pattern=r"^[A-Za-z0-9_\-\.]+$")
    cron_expr: str = Field(..., min_length=1, max_length=128)
    # Phase 162 HWLC-20 / D-02: a check-in re-probes the known fleet resolved
    # from the database, so it carries no target of its own. Optional here;
    # the handler substitutes the sentinel and rejects a missing target for a
    # normal profile scan.
    target: Optional[str] = Field(default=None, max_length=512)
    profile: Optional[str] = Field(default=None, max_length=64)
    check_in: bool = False


class ScheduleTogglePayload(BaseModel):
    enabled: bool


class ScheduleResponse(BaseModel):
    id: int
    name: str
    cron_expr: str
    target: str
    profile: Optional[str]
    check_in: bool = False          # Phase 162 HWLC-20: lightweight re-probe schedule
    enabled: bool
    last_run_at: Optional[str]      # ISO-8601 string
    next_run_at: Optional[str]      # ISO-8601 string, computed via croniter
    last_run_status: Optional[str]  # most recent ScheduledRun.status, or None
    # Phase 260-11 / SECG-07 / D-15: the latest run's failure_reason, only when
    # that run failed. Already safe_str-scrubbed and capped at write time (260-10).
    last_run_failure_reason: Optional[str] = None
    created_at: str
    advisories: List[str] = []


class ScheduleListResponse(BaseModel):
    schedules: List[ScheduleResponse]


# ---------- Helpers ----------

def _utcnow_naive() -> datetime:
    """Return current UTC datetime as tz-naive (Pitfall 1 — matches Plan 02 convention)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return stamp_utc_iso(dt)


def _compute_next_run(s: ScheduledScan) -> Optional[datetime]:
    """Compute next run time on-the-fly (D-06 — never stored as persistent column)."""
    if not s.enabled:
        return None
    base = s.last_run_at or _utcnow_naive()
    try:
        return croniter(s.cron_expr, base).get_next(datetime)
    except Exception:
        return None  # invalid cron — should not happen post-validation


def _latest_run(db: Session, schedule_id: int) -> Optional[ScheduledRun]:
    """The most recent ScheduledRun for a schedule (by dispatched_at), or None."""
    return (
        db.query(ScheduledRun)
        .filter(ScheduledRun.schedule_id == schedule_id)
        .order_by(ScheduledRun.dispatched_at.desc())
        .first()
    )


def _last_run_fields(
    db: Session, schedule_id: int
) -> tuple[Optional[str], Optional[str]]:
    """(last_run_status, last_run_failure_reason) from the one latest-run row.

    The reason is reported only when that latest run is ``failed``; an older
    failure's reason never leaks onto a later run (SECG-07 / D-15).
    """
    row = _latest_run(db, schedule_id)
    if row is None:
        return None, None
    reason = row.failure_reason if row.status == "failed" else None
    return row.status, (reason or None)


def _get_or_404(db: Session, schedule_id: int) -> ScheduledScan:
    row = db.get(ScheduledScan, schedule_id)
    if row is None:
        raise HTTPException(status_code=404, detail=format_error("SCHED-004"))
    return row


def _to_response(
    db: Session, s: ScheduledScan, *, advisories: Optional[List[str]] = None
) -> ScheduleResponse:
    last_status, last_reason = _last_run_fields(db, s.id)
    return ScheduleResponse(
        id=s.id,
        name=s.name,
        cron_expr=s.cron_expr,
        target=s.target,
        profile=s.profile,
        check_in=bool(getattr(s, "check_in", False)),
        enabled=bool(s.enabled),
        last_run_at=_iso(s.last_run_at),
        next_run_at=_iso(_compute_next_run(s)),
        last_run_status=last_status,
        last_run_failure_reason=last_reason,
        created_at=_iso(s.created_at) or "",
        advisories=advisories or [],
    )


def _enforce_trusted_target(target: str, db: Optional[Session] = None) -> None:
    """225.1 / D-08: refuse a schedule target outside the server's trusted_targets.

    An unreadable server config is a 503, never an empty (allow-all) list.
    """
    from quirk.util.server_config import load_server_security
    from quirk.util.target_trust import is_target_trusted, refusal_message

    sec = load_server_security(db=db)
    if sec.error:
        logger.error("Server security configuration could not be read: %s", sec.error)
        raise HTTPException(status_code=503, detail=format_error("DASHBOARD-014"))
    if not sec.trusted_targets:
        return
    result = is_target_trusted(target, sec.trusted_targets)
    if not result.ok:
        raise HTTPException(
            status_code=422,
            detail=refusal_message(result),
        )


# ---------- Endpoints ----------

@router.get("/schedules", response_model=ScheduleListResponse)
def list_schedules(db: Session = Depends(get_db)) -> ScheduleListResponse:
    """List all scheduled scans, ordered by id ascending."""
    rows = db.query(ScheduledScan).order_by(ScheduledScan.id.asc()).all()
    return ScheduleListResponse(schedules=[_to_response(db, s) for s in rows])


@router.post("/schedules", status_code=201, response_model=ScheduleResponse)
def create_schedule(
    payload: ScheduleCreateRequest,
    db: Session = Depends(get_db),
) -> ScheduleResponse:
    """Create a new scheduled scan. Returns 400 for invalid cron, 409 for duplicate name."""
    if not croniter.is_valid(payload.cron_expr):
        raise HTTPException(
            status_code=400,
            detail=format_error("SCHED-002"),
        )
    # Phase 162 HWLC-20 / D-02: same target rule as the CLI — the sentinel for a
    # check-in, a hard requirement for anything else.
    if payload.check_in:
        _target = payload.target or CHECK_IN_TARGET_SENTINEL
    else:
        if not (payload.target or "").strip():
            raise HTTPException(status_code=400, detail=format_error("SCHED-002"))
        _target = payload.target
        _enforce_trusted_target(_target, db)

    row = ScheduledScan(
        name=payload.name,
        cron_expr=payload.cron_expr,
        target=_target,
        profile=payload.profile,
        check_in=bool(payload.check_in),
        enabled=True,
        last_run_at=None,
        created_at=_utcnow_naive(),
    )
    db.add(row)
    try:
        db.flush()
        db.commit()
        db.refresh(row)
    except IntegrityError:
        db.rollback()
        # T-63-16 / LEAK-02: fixed message, never stringify the exception
        raise HTTPException(
            status_code=409,
            detail=format_error("SCHED-003"),
        )
    # D-26: write-time WARNS via an advisory on the response — never a 4xx reject.
    # Dispatch-time (scheduler_cmd.py::_materialize_scan_config) is the sole hard gate.
    advisory = floor_advisory(payload.cron_expr)
    return _to_response(db, row, advisories=[advisory] if advisory else [])


@router.patch("/schedules/{schedule_id}", response_model=ScheduleResponse)
def update_schedule(
    schedule_id: int,
    payload: ScheduleTogglePayload,
    db: Session = Depends(get_db),
) -> ScheduleResponse:
    """Toggle the enabled flag on a schedule."""
    row = _get_or_404(db, schedule_id)
    if payload.enabled and not getattr(row, "check_in", False):
        _enforce_trusted_target(row.target, db)
    row.enabled = payload.enabled
    db.commit()
    db.refresh(row)
    return _to_response(db, row)


@router.delete("/schedules/{schedule_id}", status_code=204)
def delete_schedule(
    schedule_id: int,
    db: Session = Depends(get_db),
) -> None:
    """Delete a schedule and all its run history. SQLite has no FK enforcement — explicit cascade."""
    row = _get_or_404(db, schedule_id)
    # Explicit cascade: delete runs first (SQLite FK enforcement is opt-in PRAGMA only)
    db.query(ScheduledRun).filter(
        ScheduledRun.schedule_id == schedule_id
    ).delete(synchronize_session=False)
    db.delete(row)
    db.commit()
    return None
