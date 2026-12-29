"""Phase 231 QRAMM-18/19 (D-02, D-02a, D-07, D-09): assessed-state predicate.

``quirk.qramm.assessment_state`` is the one Python definition of "assessed"
per dimension: a dimension is assessed when at least one of its questions has
an answer. It is never a score test, because SCOREFIX-02 injects 0.0 for
unanswered practices (D-07). The dashboard's TS dialect is pinned to the same
contract by tests/test_qramm_assessment_parity.py.
"""
from __future__ import annotations

from quirk.qramm.questions import QRAMM_QUESTIONS

_DIMS = ("CVI", "SGRM", "DPE", "ITR")


def _qns(dimension: str) -> list:
    """Question numbers for a dimension, from the catalog (no range maths)."""
    return sorted(
        q["question_number"] for q in QRAMM_QUESTIONS
        if q["dimension"] == dimension
    )


def test_answered_by_dimension_empty() -> None:
    from quirk.qramm.assessment_state import answered_by_dimension

    assert answered_by_dimension([]) == {
        "CVI": 0, "SGRM": 0, "DPE": 0, "ITR": 0,
    }


def test_answered_by_dimension_counts_via_catalog() -> None:
    from quirk.qramm.assessment_state import answered_by_dimension

    cvi = _qns("CVI")
    sgrm = _qns("SGRM")
    got = answered_by_dimension([cvi[0], sgrm[0], sgrm[1]])
    assert got == {"CVI": 1, "SGRM": 2, "DPE": 0, "ITR": 0}


def test_answered_by_dimension_ignores_unknown_and_dedupes() -> None:
    from quirk.qramm.assessment_state import answered_by_dimension

    known = {q["question_number"] for q in QRAMM_QUESTIONS}
    unknown = max(known) + 1
    assert unknown not in known
    sgrm = _qns("SGRM")
    got = answered_by_dimension([sgrm[0], sgrm[0], unknown, 0, -3])
    assert got == {"CVI": 0, "SGRM": 1, "DPE": 0, "ITR": 0}


def test_is_dimension_assessed() -> None:
    from quirk.qramm.assessment_state import is_dimension_assessed

    assert is_dimension_assessed(0) is False
    assert is_dimension_assessed(1) is True
    assert is_dimension_assessed(30) is True


def test_row_coverage_status_cvi() -> None:
    from quirk.qramm.assessment_state import row_coverage_status

    # D-02a: an unanswered CVI is "Not assessed", not covered-at-zero.
    assert row_coverage_status("CVI", 0) == "pending"
    assert row_coverage_status("CVI", 1) == "covered"


def test_row_coverage_status_manual_dimensions() -> None:
    from quirk.qramm.assessment_state import row_coverage_status

    for dim in ("SGRM", "DPE", "ITR"):
        assert row_coverage_status(dim, 0) == "pending", dim
        assert row_coverage_status(dim, 1) == "self-assessed", dim
        assert row_coverage_status(dim, 30) == "self-assessed", dim


def test_question_dimension_map_is_catalog_copy() -> None:
    from quirk.qramm.assessment_state import question_dimension_map

    m = question_dimension_map()
    assert m == {q["question_number"]: q["dimension"] for q in QRAMM_QUESTIONS}
    assert len(m) == 120
    assert set(m.values()) == set(_DIMS)
    # A copy: mutating it must not change the module's map.
    m[1] = "XXX"
    assert question_dimension_map()[1] != "XXX"


def test_no_engine_imports_in_assessment_state() -> None:
    import quirk.qramm.assessment_state as mod
    with open(mod.__file__, encoding="utf-8") as fh:
        src = fh.read()
    import_lines = [
        ln for ln in src.splitlines()
        if ln.lstrip().startswith("import ") or ln.lstrip().startswith("from ")
    ]
    import_code = "\n".join(import_lines)
    for forbidden in ("risk_engine", "quirk.engine", "quirk.scanner",
                      "quirk.intelligence", "quirk.dashboard"):
        assert forbidden not in import_code, (
            f"assessment_state.py must not import {forbidden}"
        )


# ---------- Phase 257 SCORE-21 (D-26): answer values, not only counts ----------


def _maps(cvi=None, sgrm=None, dpe=None, itr=None) -> dict:
    return {
        "CVI": dict(cvi or {}), "SGRM": dict(sgrm or {}),
        "DPE": dict(dpe or {}), "ITR": dict(itr or {}),
    }


def test_answer_maps_by_dimension_keys_by_string_question_number() -> None:
    from quirk.qramm.assessment_state import answer_maps_by_dimension

    cvi = _qns("CVI")
    sgrm = _qns("SGRM")
    known = {q["question_number"] for q in QRAMM_QUESTIONS}
    got = answer_maps_by_dimension(
        [(cvi[0], 3), (sgrm[0], 2), (sgrm[1], 4), (max(known) + 1, 1)]
    )
    assert got == _maps(
        cvi={str(cvi[0]): 3}, sgrm={str(sgrm[0]): 2, str(sgrm[1]): 4}
    )


def test_score_answer_maps_absent_is_none_and_malformed_values_never_equal() -> None:
    from quirk.qramm.assessment_state import score_answer_maps

    assert score_answer_maps(None) is None
    assert score_answer_maps({"answered_by_dimension": {"CVI": 1}}) is None
    assert score_answer_maps({"answers_by_dimension": None}) is None
    assert score_answer_maps({"answers_by_dimension": [1, 2]}) is None
    got = score_answer_maps({"answers_by_dimension": {
        "CVI": {"1": 3.0, "2": 3, "3": "3", "4": 2.5, "5": True},
        "SGRM": "not a map",
    }})
    # 3.0 is an integer value (JSON/JS cannot tell it from 3); "3", 2.5 and
    # True are kept as None (never equal to a live value); a non-map or
    # missing dimension reads as {}.
    assert got == _maps(cvi={"1": 3, "2": 3, "3": None, "4": None, "5": None})


def test_malformed_extra_persisted_key_reads_stale() -> None:
    """Parity with the TS twin's strict comparison: a malformed value on a
    question with NO live answer still makes the dimension stale (it would
    compare equal if it were dropped)."""
    from quirk.qramm.assessment_state import (
        row_coverage_status,
        score_answer_maps,
    )

    scored = score_answer_maps(
        {"answers_by_dimension": {"SGRM": {"31": 2, "99": "x"}}}
    )
    assert scored is not None
    assert row_coverage_status(
        "SGRM", 1, 1, scored_answers=scored["SGRM"],
        live_answers={"31": 2},
    ) == "stale"


def test_row_coverage_status_value_change_is_stale() -> None:
    from quirk.qramm.assessment_state import row_coverage_status

    live = {"31": 3, "32": 2}
    scored = {"31": 2, "32": 2}
    # Same count, one value changed: stale (D-26).
    assert row_coverage_status(
        "SGRM", 2, 2, scored_answers=scored, live_answers=live
    ) == "stale"
    assert row_coverage_status(
        "CVI", 2, 2, scored_answers=scored, live_answers=live
    ) == "stale"
    # Same values: unchanged precedence.
    assert row_coverage_status(
        "SGRM", 2, 2, scored_answers=dict(live), live_answers=live
    ) == "self-assessed"
    assert row_coverage_status(
        "CVI", 2, 2, scored_answers=dict(live), live_answers=live
    ) == "covered"
    # No persisted map (score saved before 257): the count fallback.
    assert row_coverage_status(
        "SGRM", 2, 2, scored_answers=None, live_answers=live
    ) == "self-assessed"
    # Pending first: zero live answers never reads stale.
    assert row_coverage_status(
        "ITR", 0, 0, scored_answers={"91": 4}, live_answers={}
    ) == "pending"


def test_is_score_stale_compares_answer_values() -> None:
    from quirk.qramm.assessment_state import is_score_stale

    counts = {"CVI": 0, "SGRM": 2, "DPE": 0, "ITR": 0}
    live = _maps(sgrm={"31": 3, "32": 2})
    assert is_score_stale(
        counts, dict(counts), scored_answers=_maps(sgrm={"31": 2, "32": 2}),
        live_answers=live,
    ) is True
    assert is_score_stale(
        counts, dict(counts), scored_answers=_maps(sgrm={"31": 3, "32": 2}),
        live_answers=live,
    ) is False
    # Absent persisted map: the count fallback (same counts -> current).
    assert is_score_stale(
        counts, dict(counts), scored_answers=None, live_answers=live
    ) is False
    # A difference in a dimension with no live answers never makes it stale.
    assert is_score_stale(
        counts, dict(counts),
        scored_answers=_maps(sgrm={"31": 3, "32": 2}, itr={"91": 4}),
        live_answers=live,
    ) is False


def test_non_integer_persisted_value_never_upgrades_to_current() -> None:
    """T-257-07: a malformed persisted value can only make a dimension stale."""
    from quirk.qramm.assessment_state import (
        is_score_stale,
        row_coverage_status,
        score_answer_maps,
    )

    live = _maps(sgrm={"31": 2, "32": 2})
    counts = {"CVI": 0, "SGRM": 2, "DPE": 0, "ITR": 0}
    for bad in ("2", 2.5, True, None, [2], {"v": 2}):
        scored = score_answer_maps(
            {"answers_by_dimension": {"SGRM": {"31": bad, "32": 2}}}
        )
        assert scored is not None
        assert row_coverage_status(
            "SGRM", 2, 2, scored_answers=scored["SGRM"],
            live_answers=live["SGRM"],
        ) == "stale", bad
        assert is_score_stale(
            counts, dict(counts), scored_answers=scored, live_answers=live
        ) is True, bad


def test_assessment_state_docstrings_state_value_comparison() -> None:
    import quirk.qramm.assessment_state as mod
    from pathlib import Path

    src = Path(mod.__file__).read_text(encoding="utf-8")
    assert "counts, not values" not in src
    assert "COUNTS, not values" not in src
    assert "D-26" in src


# ---------- Phase 279 plan 07 (D-10, D-11): state per practice area ----------


def _area_qns(area: str) -> list:
    """Question numbers of one practice area, from the catalog (no range maths)."""
    return sorted(
        q["question_number"] for q in QRAMM_QUESTIONS
        if q["practice_area"] == area
    )


def test_practice_areas_come_from_the_catalog() -> None:
    from quirk.qramm.assessment_state import practice_areas

    assert practice_areas() == (
        "1.1", "1.2", "1.3", "2.1", "2.2", "2.3",
        "3.1", "3.2", "3.3", "4.1", "4.2", "4.3",
    )
    assert set(practice_areas()) == {q["practice_area"] for q in QRAMM_QUESTIONS}


def test_answered_by_area_counts_via_catalog() -> None:
    from quirk.qramm.assessment_state import answered_by_area

    empty = answered_by_area([])
    assert set(empty) == set(
        ("1.1", "1.2", "1.3", "2.1", "2.2", "2.3",
         "3.1", "3.2", "3.3", "4.1", "4.2", "4.3")
    )
    assert set(empty.values()) == {0}
    got = answered_by_area(
        [_area_qns("2.1")[0], _area_qns("2.1")[1], _area_qns("2.1")[0], _area_qns("4.3")[0], 0, 9999]
    )
    assert got["2.1"] == 2
    assert got["4.3"] == 1
    assert sum(got.values()) == 3


def test_answered_by_area_from_maps_reads_the_live_answer_values() -> None:
    from quirk.qramm.assessment_state import answered_by_area_from_maps

    maps = {
        "CVI": {str(_area_qns("1.2")[0]): 3},
        "SGRM": {str(q): 2 for q in _area_qns("2.2")},
        "DPE": {},
        "ITR": {},
    }
    got = answered_by_area_from_maps(maps)
    assert got["1.2"] == 1
    assert got["2.2"] == 10
    assert got["1.1"] == got["2.1"] == 0
    assert answered_by_area_from_maps(None) == answered_by_area_from_maps({})


def test_row_coverage_status_unanswered_area_is_pending_whatever_the_dimension() -> None:
    from quirk.qramm.assessment_state import row_coverage_status

    # Dimension has answers: an area with none is pending, one with some keeps the state.
    assert row_coverage_status("SGRM", 30, area_answered=0) == "pending"
    assert row_coverage_status("SGRM", 30, area_answered=3) == "self-assessed"
    assert row_coverage_status("CVI", 3, area_answered=0) == "pending"
    assert row_coverage_status("CVI", 3, area_answered=3) == "covered"
    # area_answered None is the dimension rule, unchanged.
    assert row_coverage_status("SGRM", 30) == "self-assessed"


def test_row_coverage_status_pending_is_decided_before_stale() -> None:
    from quirk.qramm.assessment_state import row_coverage_status

    # Stale by count (score saved at 0 answers, 10 live), no legacy counts, a changed value:
    # every stale path still gives pending for an area with no answer ...
    assert row_coverage_status("ITR", 10, 0, area_answered=0) == "pending"
    assert row_coverage_status("ITR", 10, scored_answered=None, score_has_counts=False, area_answered=0) == "pending"
    assert row_coverage_status(
        "ITR", 10, 10, scored_answers={"91": 1}, live_answers={"91": 2}, area_answered=0
    ) == "pending"
    # ... and an area with an answer in the same dimension is stale.
    assert row_coverage_status("ITR", 10, 0, area_answered=10) == "stale"


# ---------- Phase 279 plan 08 (D-22, D-25): why a dimension score is 0 ----------


def _score_with_answers(answers: list) -> dict:
    """Seed ``answers`` into a fresh session and return the real score response."""
    import uuid

    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db
    from quirk.models import Base

    engine = create_engine(
        f"sqlite:///file:test_qramm_{uuid.uuid4().hex}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    testing_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _override_get_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app, headers={"X-Quirk-Request": "1"})
    sid = client.post("/api/qramm/sessions", json={}).json()["session_id"]
    resp = client.post(f"/api/qramm/sessions/{sid}/answers", json={"answers": answers})
    assert resp.status_code == 200, resp.text
    resp = client.post(f"/api/qramm/sessions/{sid}/score")
    assert resp.status_code == 200, resp.text
    return resp.json()


def _qns_of_area(area: str) -> list:
    return sorted(q["question_number"] for q in QRAMM_QUESTIONS if q["practice_area"] == area)


def test_one_unanswered_area_sets_its_dimension_score_to_exactly_zero() -> None:
    """D-22: the sentence "set their dimension's score to 0" is true only if
    ONE unanswered area gives exactly 0.0 whatever the other areas hold, so
    check it with the real score route, for every area, with the best answers
    elsewhere. An answered area scores at least 1 (answers are 1-4), so an
    assessed dimension scores 0.0 only through an unanswered area."""
    from quirk.qramm.assessment_state import practice_areas

    dim_of_area = {q["practice_area"]: q["dimension"] for q in QRAMM_QUESTIONS}
    for missing in practice_areas():
        dim = dim_of_area[missing]
        answers = [
            {"question_number": qn, "answer_value": 4}
            for area in practice_areas()
            if area != missing and dim_of_area[area] == dim
            for qn in _qns_of_area(area)
        ]
        body = _score_with_answers(answers)
        assert body["dimensions"][dim]["score"] == 0.0, (missing, body["dimensions"][dim])
    # Control: with no area missing the same dimension is not 0.
    full = [{"question_number": qn, "answer_value": 1} for qn in _qns("CVI")]
    assert _score_with_answers(full)["dimensions"]["CVI"]["score"] == 1.0
