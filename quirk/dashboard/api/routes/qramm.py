"""QRAMM CRUD router — Phase 51 QRAMM-02.

Five endpoint families:
  POST   /api/qramm/sessions                       create session (201)
  GET    /api/qramm/sessions/{session_id}          read session (200/404)
  POST   /api/qramm/sessions/{session_id}/answers  bulk upsert answers (200/404)
  POST   /api/qramm/sessions/{session_id}/score    compute & persist score (200/404)
  DELETE /api/qramm/sessions/{session_id}          delete session + answers (204/404)

Per CONTEXT.md D-11: Pydantic models live inline (consistent with scan.py).
Per CONTEXT.md D-10: score endpoint persists computed score to score_json.
Per RESEARCH.md Pitfall 2: SQLite FK cascade is NOT enforced — DELETE
endpoint explicitly removes QRAMMAnswer rows first.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from quirk.errors import format_error

from fastapi import APIRouter, Depends, HTTPException, Query
from quirk.dashboard.api.middleware.auth import require_auth
from quirk.dashboard.api.middleware.csrf import require_csrf
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from quirk.dashboard.api._timestamp_utils import stamp_utc_iso
from quirk.dashboard.api.deps import get_db
from quirk.models import QRAMMAnswer, QRAMMProfile, QRAMMSession
from quirk.qramm.compliance_map import (
    FRAMEWORK_KEYS,
    PRACTICE_AREA_TO_DIMENSION,
    QRAMM_COMPLIANCE_WEIGHTS,
    SCANNER_COVERAGE,
    RowCoverageStatus,
)
from quirk.qramm.assessment_state import (
    DIMENSIONS,
    answer_maps_by_dimension,
    answered_by_area_from_maps,
    answered_by_dimension,
    is_dimension_assessed,
    is_score_stale,
    overall_state,
    row_coverage_status,
    score_answer_maps,
    score_answered_counts,
)
from quirk.qramm.evidence_bridge import populate_cvi_suggestions
from quirk.qramm.model_meta import QRAMM_MODEL
from quirk.qramm.questions import QRAMM_QUESTIONS, get_question
from quirk.qramm.scoring import (
    compute_dimension_score,
    compute_overall_score,
    compute_practice_score,
)
from quirk.util.safe_exc import safe_str

router = APIRouter(dependencies=[Depends(require_auth), Depends(require_csrf)])
logger = logging.getLogger(__name__)


# ---------- Phase 77 D-19 (api-cli-core/IN-04): QRAMM multiplier clamp constants ----------
# RESEARCH C-2 location adjudication: these constants live HERE in routes/qramm.py,
# NOT in quirk/qramm/scoring.py (CONTEXT D-19 misread the source).
# Lineage:
#   Phase 54 introduced the profile multiplier ([0.8, 1.5] clamp band).
#   Phase 75-02 D-06 (WR-06) confirmed [0.8, 1.5] server-side validation
#                  + WR-09 ordered clamp-before-round for boundary safety.
# Closes api-cli-core/IN-04.
MULTIPLIER_MIN: float = 0.8
MULTIPLIER_MAX: float = 1.5
MULTIPLIER_LOW_STEP: float = 0.10
MULTIPLIER_HIGH_STEP: float = 0.20

# SCOREFIX-02 (D-02): full expected practice set per dimension, derived once at
# import time so the score endpoint can inject 0.0 for unanswered practices.
_EXPECTED_PRACTICES_PER_DIM: Dict[str, set] = {"CVI": set(), "SGRM": set(), "DPE": set(), "ITR": set()}
for _q in QRAMM_QUESTIONS:
    if _q["dimension"] in _EXPECTED_PRACTICES_PER_DIM:
        _EXPECTED_PRACTICES_PER_DIM[_q["dimension"]].add(_q["practice_area"])


# ---------- Pydantic models (inline per D-11) ----------

class CreateSessionRequest(BaseModel):
    org_name: Optional[str] = Field(default=None, max_length=255)
    model_version: Optional[str] = Field(default=None, max_length=32)


class CreateSessionResponse(BaseModel):
    session_id: int
    org_name: Optional[str]
    created_at: Optional[str]
    status: str
    model_version: str


class SessionRead(BaseModel):
    session_id: int
    org_name: Optional[str]
    created_at: Optional[str]
    updated_at: Optional[str]
    status: Optional[str]
    model_version: Optional[str]
    score: Optional[Dict[str, Any]] = None
    answers_count: int
    # Phase 234 D-15: True when answers changed after the score was saved
    # (live answered counts differ from those persisted with the score), or
    # the score predates persisted counts (D-25). Surfaces show
    # "Stale — recalculate" instead of the saved values.
    score_stale: bool = False
    # Phase 234 D-25 / D-27: None (unscored) | "current" | "recalculate" (a
    # score saved before Phase 234, whose overall still averaged a
    # Not-assessed dimension in as 0) | "stale" (answers changed after the
    # score was saved). Only "current" is ever shown as a maturity level.
    score_overall_state: Optional[str] = None


class AnswerItem(BaseModel):
    question_number: int = Field(ge=1, le=120)
    answer_value: int = Field(ge=1, le=4)


class SaveAnswersRequest(BaseModel):
    answers: List[AnswerItem] = Field(max_length=120)


class SaveAnswersResponse(BaseModel):
    session_id: int
    saved_count: int
    total_answered: int


class ScoreRequest(BaseModel):
    # Range matches the spec and _compute_multiplier clamp (RESEARCH A4: 0.8–1.5).
    profile_multiplier: Optional[float] = Field(
        default=None,
        description="Profile risk multiplier. Valid range: [0.8, 1.5]. "
                    "Values outside this range return HTTP 400 (QRK-DASHBOARD-010).",
    )


class QrammScoreResponse(BaseModel):
    """Public QRAMM scoring response (Phase 77 D-16 / api-cli-core/IN-01).

    Narrows the prior ``Dict[str, Any]`` return on
    POST /qramm/sessions/{session_id}/score to an explicit Pydantic model.
    Full TypedDict migration for the remaining ``Dict[str, Any]`` sites in this
    module is deferred to v5.0 per CONTEXT Deferred Ideas (Discretion D-16).

    Field shape mirrors the response dict built at the score_session return
    site exactly — no field renames, no removals.

    Phase 234 D-14 / D-15 (SCORE-10) adds four fields: ``answered_by_dimension``
    (per-dimension answered counts, persisted with the score so a later
    answer marks it stale), ``assessed_dimensions``, ``dimensions_assessed``
    and ``dimensions_total`` ("N of 4 assessed"). ``overall`` is the mean
    over assessed dimensions only and is None only when no dimension is
    assessed, which this route cannot reach (it returns 422 with no answers).

    Phase 257 D-26 (SCORE-21) adds ``answers_by_dimension``
    ({dimension: {str(question_number): answer_value}}), persisted with the
    score through ``model_dump`` so a later change of one answer's value
    (same count) marks the score stale. It defaults to {} for a caller that
    builds the model without it; the read paths never build this model from
    stored JSON (they read the dict through ``score_answer_maps``).
    """
    session_id: int
    overall: Optional[float]
    maturity: str
    # ``dimensions`` is a 4-key mapping (CVI/SGRM/DPE/ITR) where each value is
    # a per-dimension breakdown {score, weighted, practices}. Schema-narrowing
    # the inner shape is deferred to v5.0 alongside the rest of the Dict[str,
    # Any] sites.
    dimensions: Dict[str, Any]
    profile_multiplier: float
    answered_by_dimension: Dict[str, int]
    answers_by_dimension: Dict[str, Dict[str, int]] = Field(default_factory=dict)
    assessed_dimensions: List[str]
    dimensions_assessed: int
    dimensions_total: int


# ---------- Phase 54 Plan 01: new Pydantic models ----------

class SessionSummary(BaseModel):
    session_id: int
    org_name: Optional[str]
    created_at: Optional[str]
    status: Optional[str]
    answers_count: int


class CreateProfileRequest(BaseModel):
    session_id: int
    industry: str
    org_size: str
    geographic_scope: str
    data_sensitivity: str
    regulatory_obligations: List[str]


class CreateProfileResponse(BaseModel):
    profile_id: int
    session_id: int
    multiplier: float


class DraftAnswerRequest(BaseModel):
    session_id: int
    question_number: int = Field(ge=1, le=120)
    answer_value: Optional[int] = Field(default=None, ge=1, le=4)
    evidence_note: Optional[str] = Field(default=None, max_length=2000)


class AnswerRead(BaseModel):
    question_number: int
    answer_value: Optional[int]
    suggested_answer: Optional[int]
    confirmed_at: Optional[str]
    evidence_note: Optional[str]


# ---------- Phase 55 Plan 01: compliance map model ----------

class ComplianceMapRow(BaseModel):
    practice_number: str            # e.g. "1.1-NIST_PQC" — practice_area + framework joined
    practice_area: str              # e.g. "1.1"
    dimension: str                  # "CVI" | "SGRM" | "DPE" | "ITR"
    framework: str                  # one of FRAMEWORK_KEYS
    static_weight: float            # 0.0 .. 1.0
    relevance_score: Optional[float]
    scanner_informed: bool
    # Phase 74-03 D-10 (WR-11): coverage status for this row's dimension.
    # 'covered' | 'partial' | 'self-assessed' | 'pending' | 'n/a' | 'stale'
    # (Phase 234 D-15: score predates the live answers; relevance None).
    # 'pending'/'n/a' rows are excluded from the rollup; 'partial'
    # contributes at half-weight. Phase 231 D-02/D-03: 'self-assessed' is an
    # answered manual dimension (SGRM/DPE/ITR) scored at full weight with no
    # scanner ceiling; any dimension with zero answered questions is
    # 'pending' (D-02a). Derived per session (quirk.qramm.assessment_state).
    coverage_status: Optional[RowCoverageStatus] = None


# ---------- Phase 54 Plan 01: multiplier helper ----------

_INDUSTRY_BASE = {
    "financial_services": 1.20,
    "healthcare":         1.15,
    "government":         1.20,
    "technology":         1.05,
    "retail":             0.95,
    "energy":             1.10,
    "other":              1.00,
}
_SENSITIVITY_DELTA = {
    "public":              -MULTIPLIER_LOW_STEP,
    "internal":             0.00,
    "confidential":         MULTIPLIER_LOW_STEP,
    "restricted_secret":    MULTIPLIER_HIGH_STEP,
    "restricted":           MULTIPLIER_HIGH_STEP,  # alias
}


def _compute_multiplier(industry: str, data_sensitivity: str) -> float:
    """Compute profile risk multiplier from industry + data sensitivity (Phase 54 RESEARCH A4).

    Phase 75-02 D-07 (WR-09): clamp BEFORE round (boundary safety). Round-then-clamp
    can let a raw value at the boundary escape the declared band (e.g. 1.505 rounds
    to 1.51 which clamps back to 1.5, but 0.794 rounds to 0.79 which clamps to 0.80
    — the order must be clamp-first so the final rounded value is always within
    [0.8, 1.5] regardless of input arithmetic precision).
    """
    base = _INDUSTRY_BASE.get(industry, 1.00)
    delta = _SENSITIVITY_DELTA.get(data_sensitivity, 0.0)
    value = base + delta
    # Clamp to spec range [MULTIPLIER_MIN, MULTIPLIER_MAX] BEFORE rounding (Phase 75-02 D-07)
    clamped = max(MULTIPLIER_MIN, min(MULTIPLIER_MAX, value))
    return round(clamped, 2)


# ---------- Helpers ----------

def _now_iso() -> datetime:
    return datetime.now(timezone.utc)


def _iso_str(dt: Optional[datetime]) -> Optional[str]:
    return stamp_utc_iso(dt)


def _get_session_or_404(db: Session, session_id: int) -> QRAMMSession:
    session = db.get(QRAMMSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=format_error("DASHBOARD-009"))
    return session


# ---------- Endpoints ----------

@router.post("/qramm/sessions", status_code=201, response_model=CreateSessionResponse)
def create_session(
    payload: CreateSessionRequest,
    db: Session = Depends(get_db),
) -> CreateSessionResponse:
    now = _now_iso()
    model_version = payload.model_version or QRAMM_MODEL["qramm_version"]
    session = QRAMMSession(
        org_name=payload.org_name,
        created_at=now,
        updated_at=now,
        model_version=model_version,
        status="draft",
    )
    db.add(session)
    db.flush()  # Phase 53: get session.id without committing yet

    # Phase 53 (QRAMM-12): pre-create 30 blank CVI QRAMMAnswer rows so the bridge
    # can bulk-update them, and so the UI can render all 30 questions even when
    # the bridge skips silently (D-02).
    for q in QRAMM_QUESTIONS:
        if q["dimension"] != "CVI":
            continue
        db.add(QRAMMAnswer(
            session_id=session.id,
            question_number=q["question_number"],
            dimension=q["dimension"],
            practice_area=q["practice_area"],
            answer_value=None,
            suggested_answer=None,
        ))
    db.commit()
    db.refresh(session)

    # Phase 53 (QRAMM-12): synchronous evidence bridge — derives suggested_answer
    # for the 30 CVI rows from the SESSION_BRACKET scan cohort. Skips silently
    # (D-02) when no scan data exists. Errors are logged but do NOT prevent the
    # 201 response; the session is valid and caller always receives a session_id.
    try:
        populate_cvi_suggestions(session.id, db, session_created_at=session.created_at)
    except Exception:  # noqa: BLE001
        logger.exception(
            "evidence_bridge: failed to populate CVI suggestions for session %s; "
            "session created successfully with blank suggestions",
            session.id,
        )

    return CreateSessionResponse(
        session_id=session.id,
        org_name=session.org_name,
        created_at=_iso_str(session.created_at),
        status=session.status or "draft",
        model_version=session.model_version or model_version,
    )


@router.get("/qramm/sessions/{session_id}", response_model=SessionRead)
def read_session(session_id: int, db: Session = Depends(get_db)) -> SessionRead:
    session = _get_session_or_404(db, session_id)
    answers_count = (
        db.query(QRAMMAnswer)
        .filter(QRAMMAnswer.session_id == session_id, QRAMMAnswer.answer_value.isnot(None))
        .count()
    )
    score: Optional[Dict[str, Any]] = None
    if session.score_json:
        try:
            score = json.loads(session.score_json)
        except (json.JSONDecodeError, TypeError, ValueError) as e:
            raise HTTPException(
                status_code=422,
                detail=f"Session JSON corrupt: {safe_str(e)}",
            )
    # Phase 234 D-15 / D-25: compare live answered counts (catalog-mapped,
    # 231 D-09) with the counts persisted alongside the score; Phase 257
    # D-26: then the live answer values with the values persisted with it.
    score_stale = False
    if score is not None:
        scored_answered = score_answered_counts(score)
        live_counts, live_answers = _live_answer_state(db, session_id)
        score_stale = is_score_stale(
            live_counts,
            scored_answered,
            score_has_counts=scored_answered is not None,
            scored_answers=score_answer_maps(score),
            live_answers=live_answers,
        )
    return SessionRead(
        session_id=session.id,
        org_name=session.org_name,
        created_at=_iso_str(session.created_at),
        updated_at=_iso_str(session.updated_at),
        status=session.status,
        model_version=session.model_version,
        score=score,
        answers_count=answers_count,
        score_stale=score_stale,
        score_overall_state=overall_state(score, stale=score_stale),
    )


@router.post("/qramm/sessions/{session_id}/answers", response_model=SaveAnswersResponse)
def save_answers(
    session_id: int,
    payload: SaveAnswersRequest,
    db: Session = Depends(get_db),
) -> SaveAnswersResponse:
    session = _get_session_or_404(db, session_id)
    saved = 0
    for item in payload.answers:
        meta = get_question(item.question_number)
        existing = (
            db.query(QRAMMAnswer)
            .filter(
                QRAMMAnswer.session_id == session_id,
                QRAMMAnswer.question_number == item.question_number,
            )
            .one_or_none()
        )
        if existing is None:
            db.add(
                QRAMMAnswer(
                    session_id=session_id,
                    question_number=item.question_number,
                    dimension=meta["dimension"],
                    practice_area=meta["practice_area"],
                    answer_value=item.answer_value,
                )
            )
        else:
            existing.answer_value = item.answer_value
            existing.dimension = meta["dimension"]
            existing.practice_area = meta["practice_area"]
            # Phase 53 D-09 (QRAMM-13/14): auto-confirm a suggested answer when
            # the human writes answer_value. Badge state (QRAMM-14) is implicit
            # in (suggested_answer IS NOT NULL AND answer_value IS NULL).
            if existing.suggested_answer is not None and item.answer_value is not None:
                existing.confirmed_at = _now_iso()
        saved += 1
    session.updated_at = _now_iso()
    db.commit()
    total_answered = (
        db.query(QRAMMAnswer)
        .filter(QRAMMAnswer.session_id == session_id, QRAMMAnswer.answer_value.isnot(None))
        .count()
    )
    return SaveAnswersResponse(
        session_id=session_id,
        saved_count=saved,
        total_answered=total_answered,
    )


@router.post("/qramm/sessions/{session_id}/score", response_model=QrammScoreResponse)
def score_session(
    session_id: int,
    payload: Optional[ScoreRequest] = None,
    db: Session = Depends(get_db),
) -> QrammScoreResponse:
    # Phase 75-02 D-06 (WR-06): validate multiplier server-side BEFORE any DB access.
    # Range stays [0.8, 1.5] per Phase 54 spec + RESEARCH C-2 + user override
    # (NOT widened to [0.0, 4.0]). isinstance + bool guard is defense in depth —
    # Pydantic enforces float at parse, this catches any path that bypasses it.
    multiplier = (payload.profile_multiplier if payload and payload.profile_multiplier is not None else 1.0)
    if payload is not None and payload.profile_multiplier is not None:
        if (
            isinstance(multiplier, bool)
            or not isinstance(multiplier, (int, float))
            or not (MULTIPLIER_MIN <= multiplier <= MULTIPLIER_MAX)
        ):
            raise HTTPException(
                status_code=400,
                detail=(
                    f'{format_error("DASHBOARD-010")} '
                    f"multiplier must be numeric in [{MULTIPLIER_MIN}, {MULTIPLIER_MAX}]"
                ),
            )
    session = _get_session_or_404(db, session_id)

    # Group answers by (dimension, practice_area)
    rows = (
        db.query(QRAMMAnswer)
        .filter(QRAMMAnswer.session_id == session_id, QRAMMAnswer.answer_value.isnot(None))
        .all()
    )
    if not rows:
        raise HTTPException(
            status_code=422,
            detail=format_error("DASHBOARD-011"),
        )
    practice_buckets: Dict[str, List[int]] = {}
    practice_to_dim: Dict[str, str] = {}
    for r in rows:
        practice_buckets.setdefault(r.practice_area, []).append(int(r.answer_value))
        practice_to_dim[r.practice_area] = r.dimension

    # Compute practice scores
    practice_scores: Dict[str, float] = {
        pa: compute_practice_score(vals) for pa, vals in practice_buckets.items()
    }

    # Group practice scores by dimension; apply weakest-link min()
    dim_to_practices: Dict[str, Dict[str, float]] = {"CVI": {}, "SGRM": {}, "DPE": {}, "ITR": {}}
    for pa, score in practice_scores.items():
        dim = practice_to_dim.get(pa)
        if dim in dim_to_practices:
            dim_to_practices[dim][pa] = score

    # SCOREFIX-02 (D-02): inject 0.0 for every expected practice not in the
    # answered set so compute_dimension_score receives the full practice dict.
    # A partially-answered dimension can never score above its worst-case gap.
    for dim, expected in _EXPECTED_PRACTICES_PER_DIM.items():
        for pa in expected:
            if pa not in dim_to_practices[dim]:
                dim_to_practices[dim][pa] = 0.0

    dimension_scores: Dict[str, float] = {}
    for dim, pmap in dim_to_practices.items():
        dimension_scores[dim] = compute_dimension_score(list(pmap.values())) if pmap else 0.0

    # Phase 234 D-14: the assessed set comes from the answered question
    # numbers mapped through the catalog (231 D-09), never from a score test
    # (SCOREFIX-02's 0.0 is a placeholder). The counts are persisted with the
    # score so a later answer marks it stale (D-15).
    answered = answered_by_dimension([r.question_number for r in rows])
    # Phase 257 D-26: the answer values the score is computed from, persisted
    # beside the counts so a same-count value change also marks it stale.
    answers_map = answer_maps_by_dimension(
        (r.question_number, int(r.answer_value)) for r in rows
    )
    assessed = [d for d in DIMENSIONS if is_dimension_assessed(answered[d])]

    # Overall via scoring.compute_overall_score (applies multiplier + maturity)
    overall_block = compute_overall_score(
        dimension_scores, multiplier=multiplier, assessed=assessed
    )

    # Build per-dimension breakdown response
    dim_breakdown: Dict[str, Any] = {}
    for dim in ("CVI", "SGRM", "DPE", "ITR"):
        dim_breakdown[dim] = {
            "score": round(dimension_scores.get(dim, 0.0), 4),
            "weighted": overall_block["dimensions"][dim],
            "practices": dim_to_practices.get(dim, {}),
        }

    response = QrammScoreResponse(
        session_id=session_id,
        overall=overall_block["overall"],
        maturity=overall_block["maturity"],
        dimensions=dim_breakdown,
        profile_multiplier=float(multiplier),
        answered_by_dimension=answered,
        answers_by_dimension=answers_map,
        assessed_dimensions=list(overall_block["assessed_dimensions"]),
        dimensions_assessed=int(overall_block["dimensions_assessed"]),
        dimensions_total=int(overall_block["dimensions_total"]),
    )

    # Persist (Phase 77 D-16: serialize the typed model for round-trip stability
    # with read_session, which expects the same key set under session.score_json).
    session.score_json = json.dumps(response.model_dump(), default=str)
    session.status = "scored"
    session.updated_at = _now_iso()
    db.commit()
    return response


@router.delete("/qramm/sessions/{session_id}", status_code=204)
def delete_session(session_id: int, db: Session = Depends(get_db)) -> None:
    session = _get_session_or_404(db, session_id)
    # Phase 70 BLOCK-07/D-04: FK-safe ordering.
    session.profile_id = None
    db.flush()
    db.query(QRAMMProfile).filter(QRAMMProfile.session_id == session_id).delete()
    db.query(QRAMMAnswer).filter(QRAMMAnswer.session_id == session_id).delete()
    db.delete(session)
    db.commit()
    return None


# ---------- Phase 54 Plan 04: question catalog endpoint ----------

class QuestionItem(BaseModel):
    question_number: int
    dimension: str
    practice_area: str
    text: str
    maturity_labels: List[str]


@router.get("/qramm/questions", response_model=List[QuestionItem])
def list_questions() -> List[QuestionItem]:
    """Return the full 120-question QRAMM catalog (versioned constant from quirk.qramm.questions).

    D-10 / RESEARCH C-5: use ``.get()`` defaults on the real ``QuestionItem``
    fields so future schema drift in ``QRAMM_QUESTIONS`` degrades to 200 with
    default values instead of raising ``ValidationError`` → 500.
    """
    return [
        QuestionItem(
            question_number=q.get("question_number", 0),
            dimension=q.get("dimension", ""),
            practice_area=q.get("practice_area", ""),
            text=q.get("text", ""),
            maturity_labels=q.get("maturity_labels", []),
        )
        for q in QRAMM_QUESTIONS
    ]


# ---------- Phase 54 Plan 01: 4 new endpoints ----------

@router.get("/qramm/sessions", response_model=List[SessionSummary])
def list_sessions(db: Session = Depends(get_db), limit: int = Query(default=50, ge=1, le=200)) -> List[SessionSummary]:
    """Gap 1 — D-03: list assessment sessions, most-recent first (default limit 50).

    Uses a single GROUP BY subquery to count answered questions per session,
    replacing the previous N+1 per-session COUNT loop.
    """
    answered_sq = (
        db.query(
            QRAMMAnswer.session_id,
            func.count(QRAMMAnswer.id).label("cnt"),
        )
        .filter(QRAMMAnswer.answer_value.isnot(None))
        .group_by(QRAMMAnswer.session_id)
        .subquery()
    )
    rows = (
        db.query(QRAMMSession, func.coalesce(answered_sq.c.cnt, 0).label("answers_count"))
        .outerjoin(answered_sq, QRAMMSession.id == answered_sq.c.session_id)
        .order_by(QRAMMSession.created_at.desc(), QRAMMSession.id.desc())
        .limit(limit)
        .all()
    )
    return [
        SessionSummary(
            session_id=s.id,
            org_name=s.org_name,
            created_at=_iso_str(s.created_at),
            status=s.status,
            answers_count=count,
        )
        for s, count in rows
    ]


@router.post("/qramm/profiles", status_code=201, response_model=CreateProfileResponse)
def create_profile(
    payload: CreateProfileRequest,
    db: Session = Depends(get_db),
) -> CreateProfileResponse:
    """Gap 2 — QRAMM-09: upsert org profile, compute multiplier, link to session.

    Uses upsert semantics: if a profile row for this session already exists it
    is updated in-place rather than creating a second orphaned row.
    """
    session = _get_session_or_404(db, payload.session_id)
    multiplier = _compute_multiplier(payload.industry, payload.data_sensitivity)
    existing = (
        db.query(QRAMMProfile)
        .filter(QRAMMProfile.session_id == payload.session_id)
        .one_or_none()
    )
    if existing:
        existing.industry = payload.industry
        existing.org_size = payload.org_size
        existing.geographic_scope = payload.geographic_scope
        existing.data_sensitivity = payload.data_sensitivity
        existing.regulatory_obligations = json.dumps(payload.regulatory_obligations)
        existing.multiplier = multiplier
        db.commit()
        db.refresh(existing)
        return CreateProfileResponse(
            profile_id=existing.id,
            session_id=payload.session_id,
            multiplier=multiplier,
        )
    profile = QRAMMProfile(
        session_id=payload.session_id,
        industry=payload.industry,
        org_size=payload.org_size,
        geographic_scope=payload.geographic_scope,
        data_sensitivity=payload.data_sensitivity,
        regulatory_obligations=json.dumps(payload.regulatory_obligations),
        multiplier=multiplier,
        created_at=_now_iso(),
    )
    db.add(profile)
    db.flush()
    session.profile_id = profile.id
    db.commit()
    db.refresh(profile)
    return CreateProfileResponse(
        profile_id=profile.id,
        session_id=payload.session_id,
        multiplier=multiplier,
    )


@router.post("/qramm/assessment/draft", response_model=Dict[str, Any])
def draft_answer(
    payload: DraftAnswerRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Gap 3 — QRAMM-10: debounced single-answer upsert with auto-confirm on suggested."""
    _get_session_or_404(db, payload.session_id)
    meta = get_question(payload.question_number)
    existing = (
        db.query(QRAMMAnswer)
        .filter(
            QRAMMAnswer.session_id == payload.session_id,
            QRAMMAnswer.question_number == payload.question_number,
        )
        .one_or_none()
    )
    if existing is None:
        row = QRAMMAnswer(
            session_id=payload.session_id,
            question_number=payload.question_number,
            dimension=meta["dimension"],
            practice_area=meta["practice_area"],
            answer_value=payload.answer_value,
            evidence_note=payload.evidence_note,
        )
        db.add(row)
    else:
        if payload.answer_value is not None:
            existing.answer_value = payload.answer_value
        if payload.evidence_note is not None:
            existing.evidence_note = payload.evidence_note
        # D-04/D-05: set confirmed_at when consultant overrides a suggested answer
        if existing.suggested_answer is not None and payload.answer_value is not None:
            existing.confirmed_at = _now_iso()
    db.commit()
    return {"saved": True}


@router.get("/qramm/sessions/{session_id}/answers", response_model=List[AnswerRead])
def read_answers(session_id: int, db: Session = Depends(get_db)) -> List[AnswerRead]:
    """Gap 4 — QRAMM-10: return all answer rows for a session with suggested/confirmed state."""
    _get_session_or_404(db, session_id)
    rows = (
        db.query(QRAMMAnswer)
        .filter(QRAMMAnswer.session_id == session_id)
        .all()
    )
    return [
        AnswerRead(
            question_number=r.question_number,
            answer_value=r.answer_value,
            suggested_answer=r.suggested_answer,
            confirmed_at=_iso_str(r.confirmed_at),
            evidence_note=r.evidence_note,
        )
        for r in rows
    ]


# ---------- Phase 55 Plan 01: compliance map endpoint ----------

@router.get(
    "/qramm/sessions/{session_id}/compliance-map",
    response_model=List[ComplianceMapRow],
)
def get_compliance_map(
    session_id: int,
    db: Session = Depends(get_db),
) -> List[ComplianceMapRow]:
    """Phase 55 QRAMM-15: per-practice × per-framework relevance scores.

    Returns 96 rows (12 practice areas × 8 frameworks). When the session has
    no score_json, every row carries relevance_score=None (HTTP 200 — never
    404/409 per Phase 55 D-03). Each row's coverage_status is derived per
    session from the answered questions (Phase 231 D-02); see
    build_compliance_rows for the relevance formulas.
    """
    session = _get_session_or_404(db, session_id)

    score_data: Optional[Dict[str, Any]] = None
    if session.score_json:
        try:
            score_data = json.loads(session.score_json)
        except (TypeError, ValueError):
            score_data = None

    # Phase 231 D-02: one query of the session's answered questions, mapped
    # to dimensions through the QRAMM_QUESTIONS catalog (D-09); Phase 257
    # D-26: the same query carries the live answer values.
    answered, live_answers = _live_answer_state(db, session_id)
    return build_compliance_rows(score_data, answered, live_answers)


def _live_answer_state(
    db: Session, session_id: int,
) -> Tuple[Dict[str, int], Dict[str, Dict[str, int]]]:
    """Live per-dimension answered counts and answer values (one query).

    Counts per 231 D-09 (catalog-mapped); values per Phase 257 D-26
    ({dimension: {str(question_number): answer_value}}).
    """
    pairs = [
        (qn, int(value))
        for (qn, value) in db.query(
            QRAMMAnswer.question_number, QRAMMAnswer.answer_value
        ).filter(
            QRAMMAnswer.session_id == session_id,
            QRAMMAnswer.answer_value.isnot(None),
        )
    ]
    return (
        answered_by_dimension([qn for qn, _ in pairs]),
        answer_maps_by_dimension(pairs),
    )


def build_compliance_rows(
    score_data: Optional[Dict[str, Any]],
    answered: Dict[str, int],
    live_answers: Optional[Dict[str, Dict[str, int]]] = None,
) -> List[ComplianceMapRow]:
    """Pure row builder behind GET /compliance-map (Phase 231).

    ``answered`` is the per-dimension answered-question count. Phase 279 D-10,
    D-11: a row is one PRACTICE AREA and its state is told per area. An area
    with no answered question in ``live_answers`` is 'pending' (Not assessed)
    with a null relevance although its dimension has answers, and that is
    decided before staleness; an area with at least one answer keeps its
    dimension's status as below. A direct caller that passes no
    ``live_answers`` cannot tell which area is unanswered and keeps the
    dimension rule; GET /compliance-map always passes them (a test asserts
    that), so this fallback is not the live path. No score changes: an
    unanswered area still counts as 0 in its dimension (D-22). Per row:
    - no dimension score (unscored session) -> relevance_score None;
    - 'pending' / 'n/a' (zero answered, D-02a) -> None (Phase 74-03 D-10);
    - 'self-assessed' -> static_weight × (score / 4.0), full weight, no
      SCANNER_COVERAGE cap and no half-weight (Phase 231 D-03);
    - 'covered' / 'partial' -> static_weight × (score / 4.0), capped at
      SCANNER_COVERAGE[dimension] × static_weight (Phase 55 D-07), halved
      for 'partial' (Phase 74-03 D-10a).
    - 'stale' (Phase 234 D-15 / D-25) -> None: the live answered count
      differs from the count persisted with the score, or the score has no
      persisted counts (legacy). Never self-assessed, never in the rollup.
      Phase 257 D-26: also stale when the score carries persisted answer
      values (``answers_by_dimension``) and this dimension's differ from
      ``live_answers`` (same count, a changed value). A score without them
      (saved before 257) keeps the count comparison. ``live_answers`` None
      (a direct caller that loaded no answer values) skips the value step,
      which is the same count-only fallback.
    scanner_informed stays SCANNER_COVERAGE[dimension] > 0.0 (D-04).

    An unscored session (``score_data`` None) has no score to be stale, so
    it keeps the live-answer statuses. Stale is derived server-side from the
    live answer rows: a persisted score_json can only make a dimension
    stale, never upgrade it (T-234-02).
    """
    scored_counts: Optional[Dict[str, int]] = None
    score_has_counts = True
    if score_data is not None:
        scored_counts = score_answered_counts(score_data)
        score_has_counts = scored_counts is not None
    scored_maps: Optional[Dict[str, Dict[str, Optional[int]]]] = None
    if score_data is not None and live_answers is not None:
        scored_maps = score_answer_maps(score_data)
    # Phase 279 D-10: answered questions per practice area, from the live answer
    # values through the question catalog. None = dimension rule only.
    area_counts: Optional[Dict[str, int]] = (
        answered_by_area_from_maps(live_answers) if live_answers is not None else None
    )
    rows: List[ComplianceMapRow] = []
    # Sort practice areas for stable ordering across responses.
    for practice_area in sorted(QRAMM_COMPLIANCE_WEIGHTS.keys()):
        dimension = PRACTICE_AREA_TO_DIMENSION[practice_area]
        ceiling = SCANNER_COVERAGE.get(dimension, 0.0)
        scanner_informed = ceiling > 0.0
        # Phase 231 D-02: per-session status from the answered count.
        # Phase 234 D-15 / D-25: stale when the persisted count differs or is
        # absent (a count missing for one dimension is treated as legacy for
        # that dimension, so a partial blob cannot vouch for it).
        scored_answered: Optional[int] = None
        dim_has_count = score_has_counts
        if scored_counts is not None:
            scored_answered = scored_counts.get(dimension)
            dim_has_count = scored_answered is not None
        coverage_status = row_coverage_status(
            dimension,
            answered.get(dimension, 0),
            scored_answered,
            score_has_counts=dim_has_count,
            scored_answers=(
                scored_maps[dimension] if scored_maps is not None else None
            ),
            live_answers=(live_answers or {}).get(dimension, {}),
            area_answered=(
                area_counts.get(practice_area, 0) if area_counts is not None else None
            ),
        )

        # Read raw dimension score (0.0–4.0 scale) — see Phase 55
        # RESEARCH Pitfall 2: read ["score"], NOT ["weighted"].
        dim_score: Optional[float] = None
        if score_data is not None:
            try:
                dim_score = float(
                    score_data["dimensions"][dimension]["score"]
                )
            except (KeyError, TypeError, ValueError):
                dim_score = None

        for framework in FRAMEWORK_KEYS:
            static_weight = float(
                QRAMM_COMPLIANCE_WEIGHTS[practice_area][framework]
            )
            if dim_score is None:
                relevance_score: Optional[float] = None
            elif coverage_status in ("pending", "n/a", "stale"):
                # Phase 74-03 D-10: pending / n/a rows excluded from rollup.
                # Phase 234 D-15: stale rows likewise carry no relevance.
                relevance_score = None
            elif coverage_status == "self-assessed":
                # Phase 231 D-03: full weight, no scanner ceiling.
                relevance_score = static_weight * (dim_score / 4.0)
            else:
                # Normalize dim_score from 0.0–4.0 to 0.0–1.0 before
                # multiplying by weight, so output stays in 0.0–1.0 range.
                normalized = dim_score / 4.0
                raw = static_weight * normalized
                cap = ceiling * static_weight
                relevance_score = min(raw, cap)
                # Phase 74-03 D-10a: 'partial' contributes at half-weight.
                if coverage_status == "partial":
                    relevance_score = relevance_score * 0.5

            rows.append(
                ComplianceMapRow(
                    practice_number=f"{practice_area}-{framework}",
                    practice_area=practice_area,
                    dimension=dimension,
                    framework=framework,
                    static_weight=static_weight,
                    relevance_score=relevance_score,
                    scanner_informed=scanner_informed,
                    coverage_status=coverage_status,
                )
            )

    return rows
