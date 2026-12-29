"""QRAMM assessed state — Phase 231 QRAMM-18 / QRAMM-19, per area Phase 279 QRAMM-23.

Pure module. The one Python definition of "assessed / self-assessed / not
assessed" per dimension (D-09), and per practice area for compliance-map
rows (Phase 279 D-10, D-11):

- A dimension is assessed when at least one of its questions has an answer
  (D-07, D-08). It is never a score test: SCOREFIX-02 injects 0.0 for
  unanswered practices, so a 0.0 score does not mean "not assessed".
- A dimension with zero answered questions is "pending" ("Not assessed") for
  all four dimensions, CVI included (D-02a).
- An assessed dimension keeps its scanner coverage status when the scanner
  covers it (CVI: "covered"); an assessed manual dimension (SGRM/DPE/ITR) is
  "self-assessed" (D-02).

Phase 279 D-10: a compliance-map ROW is told per practice area. An area with
no answered question is "pending" ("Not assessed") although its dimension has
answers, and that is decided before staleness; an area with at least one
answer keeps its dimension's status exactly as above. The dimension-level
predicate (``is_dimension_assessed``, ``answered_by_dimension``) is unchanged
and still drives the Scorecard, the stale flag and the overall. No score
changes: an unanswered area still counts as 0 in its dimension (D-22).

Questions are mapped to dimensions and practice areas through the QRAMM_QUESTIONS catalog (the
same catalog GET /api/qramm/questions serves and the dashboard's qnToDim
reads), not through the QRAMMAnswer.dimension column and not through
question-number range arithmetic, so both dialects count the same way.

The dashboard's TypeScript dialect is pinned to this one by the shared
contract fixture src/dashboard/src/lib/__fixtures__/qramm-assessment-contract.json
(tests/test_qramm_assessment_parity.py and the vitest parity test).

Per Phase 51 D-09: zero engine or scanner imports allowed.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, Mapping, Optional, Tuple

from quirk.qramm.compliance_map import (
    SCANNER_COVERAGE_STATUS,
    RowCoverageStatus,
)
from quirk.qramm.questions import QRAMM_QUESTIONS

DIMENSIONS: Tuple[str, ...] = ("CVI", "SGRM", "DPE", "ITR")

# question_number -> dimension, derived once at import from the catalog.
_QUESTION_DIMENSION: Dict[int, str] = {}
for _q in QRAMM_QUESTIONS:
    if _q["dimension"] in DIMENSIONS:
        _QUESTION_DIMENSION[int(_q["question_number"])] = _q["dimension"]


# question_number -> practice area ("1.1" ... "4.3"), derived once from the catalog.
_QUESTION_AREA: Dict[int, str] = {
    int(_q["question_number"]): str(_q["practice_area"])
    for _q in QRAMM_QUESTIONS
    if _q["dimension"] in DIMENSIONS
}

# Every practice area the catalog holds, in numeric order.
_PRACTICE_AREAS: Tuple[str, ...] = tuple(
    sorted(set(_QUESTION_AREA.values()), key=lambda a: tuple(int(x) for x in a.split(".")))
)


def practice_areas() -> Tuple[str, ...]:
    """The catalog's practice areas in numeric order (never range arithmetic)."""
    return _PRACTICE_AREAS


def question_dimension_map() -> Dict[int, str]:
    """Return a copy of the catalog's question_number -> dimension map."""
    return dict(_QUESTION_DIMENSION)


def answered_by_dimension(
    answered_question_numbers: Iterable[int],
) -> Dict[str, int]:
    """Count distinct answered questions per dimension.

    Keys are always the four dimensions. Duplicates count once; question
    numbers absent from the catalog are ignored.
    """
    counts: Dict[str, int] = {dim: 0 for dim in DIMENSIONS}
    for qn in set(answered_question_numbers):
        dim = _QUESTION_DIMENSION.get(qn)
        if dim is not None:
            counts[dim] += 1
    return counts


def answered_by_area(
    answered_question_numbers: Iterable[int],
) -> Dict[str, int]:
    """Count distinct answered questions per practice area (Phase 279 D-10).

    Keys are always the catalog's practice areas. Duplicates count once;
    question numbers absent from the catalog are ignored.
    """
    counts: Dict[str, int] = {area: 0 for area in _PRACTICE_AREAS}
    for qn in set(answered_question_numbers):
        area = _QUESTION_AREA.get(qn)
        if area is not None:
            counts[area] += 1
    return counts


def answered_by_area_from_maps(
    live_answers: Optional[Mapping[str, Mapping[str, Any]]],
) -> Dict[str, int]:
    """Answered counts per practice area from the live answer maps.

    ``live_answers`` is ``{dimension: {str(question_number): value}}`` as
    ``answer_maps_by_dimension`` builds it (None counts as no answers). A key
    that is not an integer question number is ignored.
    """
    numbers = []
    for per_dimension in (live_answers or {}).values():
        for key in per_dimension:
            try:
                numbers.append(int(key))
            except (TypeError, ValueError):
                continue
    return answered_by_area(numbers)


def answer_maps_by_dimension(
    answers: Iterable[Tuple[int, int]],
) -> Dict[str, Dict[str, int]]:
    """Answer values per dimension: {dimension: {str(question_number): value}}.

    Phase 257 D-26 (SCORE-21). ``answers`` is (question_number, answer_value)
    pairs for the ANSWERED questions. Keys are always the four dimensions
    (an unanswered dimension maps to {}); question numbers absent from the
    catalog are ignored. Question numbers are strings because the map is
    persisted in score_json, where JSON object keys are strings.
    """
    maps: Dict[str, Dict[str, int]] = {dim: {} for dim in DIMENSIONS}
    for qn, value in answers:
        dim = _QUESTION_DIMENSION.get(qn)
        if dim is not None:
            maps[dim][str(qn)] = int(value)
    return maps


def is_dimension_assessed(answered: int) -> bool:
    """The one "assessed" predicate: at least one answered question (D-07)."""
    return answered >= 1


def row_coverage_status(
    dimension: str,
    answered: int,
    scored_answered: Optional[int] = None,
    *,
    score_has_counts: bool = True,
    scored_answers: Optional[Mapping[str, Optional[int]]] = None,
    live_answers: Optional[Mapping[str, int]] = None,
    area_answered: Optional[int] = None,
) -> RowCoverageStatus:
    """Per-session coverage status for a compliance-map row (D-02, D-02a).

    Phase 279 D-10: the row is one PRACTICE AREA. ``area_answered`` is the
    answered count of that area; when given and zero the area is "pending"
    whatever its dimension holds. ``area_answered`` None is the dimension rule
    alone (a direct caller with no answer values cannot tell which area is
    unanswered); the compliance-map route always passes it.

    Precedence (Phase 234 D-15 / D-25):

    0. Phase 279: the area has no answered question -> "pending", before
       anything else, staleness included.
    1. Not assessed (zero live answers) -> "pending" for every dimension.
       Checked first: nothing was answered, so nothing can be mislabelled.
    2. ``score_has_counts`` False -> "stale" (D-25: the saved score predates
       persisted answered counts, so newer answers cannot be ruled out).
    3. ``scored_answered`` given and != ``answered`` -> "stale" (D-15: answers
       changed after the score was saved; todo 261025, WR-01).
    4. ``scored_answers`` given (this dimension's answer values persisted
       with the score) and != ``live_answers`` -> "stale" (Phase 257 D-26:
       an answer changed value without changing the count).
    5. Otherwise the scanner status when the scanner covers the dimension
       ("covered"/"partial"), "n/a" when the dimension is intentionally out
       of scope, else "self-assessed".

    A stale dimension is never "self-assessed" and never counts toward a
    maturity level. Phase 257 D-26 (SCORE-21) replaces 234's D-21 count-only
    rule: a score saved from Phase 257 on persists its answer values
    (``answers_by_dimension``), so re-answering an already-answered question
    with a different value reads stale. ``scored_answers`` None means the
    score predates 257 (no persisted values): the count comparison in step 3
    is the unchanged fallback, and a same-count value change is not detected
    for such a score until it is recalculated. Pass the maps from
    ``score_answer_maps`` (malformed persisted values are already None, so
    they compare unequal and can only make a dimension stale).
    """
    if area_answered is not None and not is_dimension_assessed(area_answered):
        return "pending"
    if not is_dimension_assessed(answered):
        return "pending"
    if not score_has_counts:
        return "stale"
    if scored_answered is not None and scored_answered != answered:
        return "stale"
    if scored_answers is not None and (
        dict(scored_answers) != dict(live_answers or {})
    ):
        return "stale"
    static = SCANNER_COVERAGE_STATUS.get(dimension)
    if static in ("covered", "partial"):
        return static
    if static == "n/a":
        return "n/a"
    return "self-assessed"


def score_answered_counts(
    score_data: Optional[Mapping[str, Any]],
) -> Optional[Dict[str, int]]:
    """The per-dimension answered counts persisted with a score, or None.

    None when the session is unscored or the score_json carries no
    dict-valued ``answered_by_dimension`` (a pre-Phase-234 legacy score,
    D-25). Values that are not integers are dropped rather than trusted: a
    persisted blob can only make a dimension stale, never upgrade it.

    Phase 234 review D-31 (IN-04): "not an integer" is judged exactly as the
    TS twin judges it (``typeof count === "number"`` and strict equality with
    the live count). A string ("30") or a fraction (30.9) is dropped, so the
    dimension reads stale; it used to be coerced with ``int()`` and could
    vouch for a live count of 30. A float with an integer value (30.0) is
    kept, because JSON and JavaScript cannot tell it from 30. Booleans are
    dropped (``True`` is an ``int`` in Python, not a count).
    """
    if not isinstance(score_data, Mapping):
        return None
    raw = score_data.get("answered_by_dimension")
    if not isinstance(raw, Mapping):
        return None
    counts: Dict[str, int] = {}
    for dim in DIMENSIONS:
        value = raw.get(dim)
        if isinstance(value, bool):
            continue
        if isinstance(value, int):
            counts[dim] = value
        elif isinstance(value, float) and value.is_integer():
            counts[dim] = int(value)
    return counts


def score_answer_maps(
    score_data: Optional[Mapping[str, Any]],
) -> Optional[Dict[str, Dict[str, Optional[int]]]]:
    """The per-dimension answer values persisted with a score, or None.

    Phase 257 D-26 (SCORE-21). None when the session is unscored or the
    score_json carries no dict-valued ``answers_by_dimension`` (a score saved
    before Phase 257): the caller then keeps the count comparison.

    Otherwise every one of the four dimensions is present. The persisted
    blob is untrusted (T-234-02, T-257-07), with exactly the rule
    ``score_answered_counts`` applies and the TS twin applies
    (``typeof value === "number"`` and strict equality): a value that is not
    an integer (a string, a fraction, a boolean, null) is kept as None, which
    never equals a live answer value, and a dimension whose entry is missing
    or not a map reads as {}. It is kept rather than dropped so that a
    malformed EXTRA key (a question with no live answer) also compares
    unequal, exactly as the TS twin's strict key-and-value comparison does.
    So a malformed blob can only make an answered dimension stale, never
    current. A float with an integer value (3.0) is kept as 3, because JSON
    and JavaScript cannot tell it from 3.
    """
    if not isinstance(score_data, Mapping):
        return None
    raw = score_data.get("answers_by_dimension")
    if not isinstance(raw, Mapping):
        return None
    maps: Dict[str, Dict[str, Optional[int]]] = {}
    for dim in DIMENSIONS:
        entry = raw.get(dim)
        values: Dict[str, Optional[int]] = {}
        if isinstance(entry, Mapping):
            for qn, value in entry.items():
                if isinstance(value, bool):
                    values[str(qn)] = None
                elif isinstance(value, int):
                    values[str(qn)] = value
                elif isinstance(value, float) and value.is_integer():
                    values[str(qn)] = int(value)
                else:
                    values[str(qn)] = None
        maps[dim] = values
    return maps


def overall_state(
    score_data: Optional[Mapping[str, Any]],
    *,
    stale: bool = False,
) -> Optional[str]:
    """State of a saved QRAMM overall (Phase 234 D-25, D-27).

    - None: the session is unscored (no score to describe).
    - "recalculate": the score carries no dict-valued
      ``answered_by_dimension``, i.e. it was saved before Phase 234, when the
      overall still averaged a Not-assessed dimension in as 0. Every surface
      shows "Recalculate to apply the updated overall", never a maturity
      level. Checked first: such a score cannot even rule out newer answers.
    - "stale" (Phase 234 review D-27, CR-01): a current-format score whose
      answers changed after it was saved (``stale`` is ``is_score_stale``'s
      result). Its overall no longer describes the answers, so every surface
      shows "Stale — recalculate", never a maturity level or "N of 4
      dimensions assessed".
    - "current": the score was saved with its answered counts (D-14 overall)
      and the live answers still match them.
    """
    if score_data is None:
        return None
    if not (isinstance(score_data, Mapping) and isinstance(
        score_data.get("answered_by_dimension"), Mapping
    )):
        return "recalculate"
    if stale:
        return "stale"
    return "current"


def is_score_stale(
    answered: Dict[str, int],
    scored_answered: Optional[Dict[str, int]],
    *,
    score_has_counts: bool = True,
    scored_answers: Optional[Mapping[str, Mapping[str, Optional[int]]]] = None,
    live_answers: Optional[Mapping[str, Mapping[str, int]]] = None,
) -> bool:
    """Session-level stale flag (Phase 234 D-15 / D-25, Phase 257 D-26).

    True when ``score_has_counts`` is False and any dimension is assessed
    live (D-25: a legacy score cannot rule out newer answers). Otherwise
    True when any live-assessed dimension's answered count differs from the
    count persisted with the score, or has no persisted count at all
    (Tampering, T-234-02). Same precedence as row_coverage_status:
    a dimension with zero live answers never makes the score stale.
    Phase 257 D-26: then True when any live-assessed dimension's persisted
    answer values (``scored_answers``, from ``score_answer_maps``) differ
    from its live answer values. ``scored_answers`` None (a score saved
    before 257) keeps the count comparison alone (see row_coverage_status).
    """
    live_assessed = [
        d for d in DIMENSIONS if is_dimension_assessed(answered.get(d, 0))
    ]
    if not score_has_counts:
        return bool(live_assessed)
    # A count missing for a live-assessed dimension reads stale (None != n):
    # a persisted blob can never vouch for answers it does not count.
    if scored_answered is not None and any(
        scored_answered.get(d) != answered.get(d, 0) for d in live_assessed
    ):
        return True
    if scored_answers is None:
        return False
    live = live_answers or {}
    return any(
        dict(scored_answers.get(d) or {}) != dict(live.get(d) or {})
        for d in live_assessed
    )
