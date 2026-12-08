"""Phase 231 D-09 parity gate (pytest half).

The vitest half is
src/dashboard/src/components/qramm/__tests__/qramm-assessment-parity.test.tsx;
both read the same contract fixture,
src/dashboard/src/lib/__fixtures__/qramm-assessment-contract.json, so either
side drifting turns CI red. Hand-authored test input, not a generator
artifact: it is NOT a generator-drift gate.

This half drives the real API through TestClient: it seeds the fixture's
answers, scores the session, and asserts GET /compliance-map returns exactly
the fixture's rows and per-dimension states (QRAMM-19, D-01..D-04, D-02a,
D-08). It also proves the persisted score is reachable through
GET /api/qramm/sessions/{id}, the server half of the print-page fix (D-20).

Scenario: 3 CVI questions answered (scanner-measured), all 30 SGRM
(self-assessed), 5 DPE (self-assessed although partially answered, D-08),
no ITR (not assessed).

Phase 234 SCORE-10 extends the contract with three cases, all read from the
same fixture so the vitest half (plan 234-04) asserts the same values:
- the scenario's overall is the mean over ASSESSED dimensions only (D-14):
  ITR has no answers, so it is excluded instead of averaged in as 0;
- ``stale_case`` (D-15): answers saved after the score make that dimension
  ``stale`` (relevance null), never ``self-assessed`` (todo 261025, WR-01);
- ``legacy_score_json`` (D-25): a score_json saved before Phase 234 has no
  ``answered_by_dimension``, so every live-answered dimension reads ``stale``
  and the overall reads ``recalculate``; zero-answer dimensions stay
  ``pending``.

Phase 257 SCORE-21 (D-26 / D-27) adds ``changed_value_case`` (same counts,
one answer value changed -> that dimension ``stale``, overall ``stale``),
``legacy_counts_only_case`` (a score without ``answers_by_dimension`` keeps
the count comparison) and ``non_integer_answer_values_case``.
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Dict, Tuple

import pytest

from quirk.qramm.assessment_state import question_dimension_map

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTRACT_PATH = (
    REPO_ROOT / "src" / "dashboard" / "src" / "lib" / "__fixtures__"
    / "qramm-assessment-contract.json"
)

_DIMS = ("CVI", "SGRM", "DPE", "ITR")

# Row coverage_status -> display state. Mirrors the UI-SPEC vocabulary table
# (231-UI-SPEC.md, "Assessment-State Vocabulary").
_STATUS_TO_STATE: Dict[str, str] = {
    "covered": "scanner-measured",
    "partial": "scanner-measured",
    "self-assessed": "self-assessed",
    "pending": "not-assessed",
    "n/a": "not-assessed",
    # Phase 234 D-15: the score predates the live answers (never self-assessed).
    "stale": "stale",
}


def _contract() -> dict:
    return json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))


def _make_qramm_client():
    """Build a TestClient with isolated UUID-named in-memory SQLite DB.

    Copied verbatim from tests/test_qramm_router.py (no cross-file private
    helper imports).
    """
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db
    from quirk.models import Base

    db_name = f"test_qramm_{uuid.uuid4().hex}"
    engine = create_engine(
        f"sqlite:///file:{db_name}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    return TestClient(app, headers={"X-Quirk-Request": "1"}), TestingSession


def _seed_contract_session(contract: dict) -> Tuple[object, int]:
    client, sid, _, _ = _seed_and_score(contract["answers"])
    return client, sid


def _seed_and_score(answers: list) -> Tuple[object, int, object, dict]:
    """Seed ``answers`` into a fresh session and score it.

    Returns (client, session_id, TestingSession factory, score response).
    """
    client, testing_session = _make_qramm_client()
    sid = client.post("/api/qramm/sessions", json={}).json()["session_id"]
    resp = client.post(
        f"/api/qramm/sessions/{sid}/answers",
        json={"answers": answers},
    )
    assert resp.status_code == 200, resp.text
    resp = client.post(f"/api/qramm/sessions/{sid}/score")
    assert resp.status_code == 200, resp.text
    return client, sid, testing_session, resp.json()


def _dimension_statuses(rows: list) -> Dict[str, str]:
    """One coverage_status per dimension (the state is a dimension property)."""
    statuses: Dict[str, set] = {d: set() for d in _DIMS}
    for r in rows:
        statuses[r["dimension"]].add(r["coverage_status"])
    for dim in _DIMS:
        assert len(statuses[dim]) == 1, (dim, statuses[dim])
    return {d: next(iter(statuses[d])) for d in _DIMS}


def _assert_rows_equal(got: list, want: list) -> None:
    assert len(got) == len(want) == 96
    for g, w in zip(got, want):
        assert set(g.keys()) == set(w.keys()), w["practice_number"]
        for key in w:
            if key == "relevance_score":
                if w[key] is None:
                    assert g[key] is None, w["practice_number"]
                else:
                    assert g[key] is not None, w["practice_number"]
                    assert g[key] == pytest.approx(w[key], abs=1e-9), (
                        w["practice_number"]
                    )
            else:
                assert g[key] == w[key], (w["practice_number"], key)


def test_contract_catalog_matches_question_catalog() -> None:
    contract = _contract()
    got = {int(k): v for k, v in contract["question_dimensions"].items()}
    assert got == question_dimension_map()
    # Every answered question in the contract maps through that catalog.
    for a in contract["answers"]:
        assert a["question_number"] in got


def test_endpoint_rows_match_contract() -> None:
    contract = _contract()
    client, sid = _seed_contract_session(contract)
    resp = client.get(f"/api/qramm/sessions/{sid}/compliance-map")
    assert resp.status_code == 200, resp.text
    _assert_rows_equal(resp.json(), contract["rows"])


def test_endpoint_dimension_states_match_contract() -> None:
    contract = _contract()
    client, sid = _seed_contract_session(contract)
    rows = client.get(f"/api/qramm/sessions/{sid}/compliance-map").json()
    statuses: Dict[str, set] = {d: set() for d in _DIMS}
    for r in rows:
        statuses[r["dimension"]].add(r["coverage_status"])
    # One status per dimension: the state is a dimension property.
    for dim in _DIMS:
        assert len(statuses[dim]) == 1, (dim, statuses[dim])
    got_status = {d: next(iter(statuses[d])) for d in _DIMS}
    assert got_status == contract["expected_coverage_status"]
    got_state = {d: _STATUS_TO_STATE[s] for d, s in got_status.items()}
    assert got_state == contract["expected_dimension_state"]
    assert contract["expected_dimension_state"] == {
        "CVI": "scanner-measured",
        "SGRM": "self-assessed",
        "DPE": "self-assessed",
        "ITR": "not-assessed",
    }


def test_contract_self_assessed_rows_follow_d03_formula() -> None:
    """Independent of the endpoint, so the fixture is not just a recording."""
    contract = _contract()
    states = contract["expected_dimension_state"]
    checked = 0
    for r in contract["rows"]:
        state = states[r["dimension"]]
        if state == "self-assessed":
            dim_score = contract["score"][r["dimension"]]["score"]
            expected = r["static_weight"] * dim_score / 4.0
            assert r["relevance_score"] == pytest.approx(expected, abs=1e-9)
            assert r["scanner_informed"] is False
            assert r["coverage_status"] == "self-assessed"
            checked += 1
        elif state == "not-assessed":
            assert r["relevance_score"] is None
            assert r["coverage_status"] in ("pending", "n/a")
    assert checked == 2 * 3 * 8  # SGRM + DPE, 3 practice areas, 8 frameworks
    # The SGRM self-assessed rows carry real, non-zero scores.
    assert any(
        r["relevance_score"] for r in contract["rows"]
        if r["dimension"] == "SGRM"
    )


def test_session_endpoint_returns_persisted_score_dict() -> None:
    """D-20 server half: the print page reads the persisted score from
    GET /api/qramm/sessions/{id} (GET /score is a POST-only route)."""
    contract = _contract()
    client, sid = _seed_contract_session(contract)
    resp = client.get(f"/api/qramm/sessions/{sid}")
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("application/json")
    score = resp.json()["score"]
    assert isinstance(score, dict)
    for dim in _DIMS:
        want = contract["score"][dim]
        got = score["dimensions"][dim]
        assert got["score"] == pytest.approx(want["score"], abs=1e-9), dim
        assert got["weighted"] == pytest.approx(want["weighted"], abs=1e-9), dim


# ---------- Phase 234 SCORE-10 (D-14 / D-15 / D-25) ----------


def test_endpoint_overall_matches_contract() -> None:
    """D-14: POST /score averages only the assessed dimensions.

    ITR has zero answers in the scenario, so it is excluded from the mean
    rather than counted as 0 (which gave 0.5 before Phase 234).
    """
    contract = _contract()
    client, sid, _, body = _seed_and_score(contract["answers"])
    assert body["overall"] == pytest.approx(
        contract["expected_overall"], abs=1e-4
    )
    assert body["maturity"] == contract["expected_maturity"]
    assert body["assessed_dimensions"] == contract["expected_assessed_dimensions"]
    assert body["dimensions_assessed"] == contract["expected_dimensions_assessed"]
    assert body["dimensions_total"] == contract["expected_dimensions_total"]
    assert body["answered_by_dimension"] == (
        contract["expected_answered_by_dimension"]
    )
    # A score saved by this phase carries its counts: current, not stale.
    session = client.get(f"/api/qramm/sessions/{sid}").json()
    assert session["score"]["answered_by_dimension"] == (
        contract["expected_answered_by_dimension"]
    )
    assert session["score_overall_state"] == contract["expected_overall_state"]
    assert session["score_stale"] is contract["expected_score_stale"]


def test_stale_case_rows_and_session_flag_match_contract() -> None:
    """D-15 (todo 261025, WR-01): answers saved after the score read stale."""
    case = _contract()["stale_case"]
    client, sid, _, _ = _seed_and_score(case["answers_before_score"])
    resp = client.post(
        f"/api/qramm/sessions/{sid}/answers",
        json={"answers": case["answers_after_score"]},
    )
    assert resp.status_code == 200, resp.text

    rows = client.get(f"/api/qramm/sessions/{sid}/compliance-map").json()
    got_status = _dimension_statuses(rows)
    assert got_status == case["expected_coverage_status"]
    got_state = {d: _STATUS_TO_STATE[s] for d, s in got_status.items()}
    assert got_state == case["expected_dimension_state"]
    for r in rows:
        if got_status[r["dimension"]] == "stale":
            assert r["relevance_score"] is None, r["practice_number"]

    session = client.get(f"/api/qramm/sessions/{sid}").json()
    assert session["score_stale"] is case["expected_score_stale"]
    assert session["score_overall_state"] == case["expected_overall_state"]


def test_legacy_score_json_rows_and_overall_read_recalculate() -> None:
    """D-25: a score_json without answered_by_dimension (saved before
    Phase 234) never yields self-assessed or a maturity level."""
    from quirk.models import QRAMMSession

    case = _contract()["legacy_score_json"]
    client, sid, testing_session, _ = _seed_and_score(case["answers"])

    db = testing_session()
    try:
        session = db.query(QRAMMSession).filter(QRAMMSession.id == sid).one()
        score = json.loads(session.score_json)
        for key in case["removed_score_keys"]:
            score.pop(key, None)
        session.score_json = json.dumps(score)
        db.commit()
    finally:
        db.close()

    rows = client.get(f"/api/qramm/sessions/{sid}/compliance-map").json()
    assert len(rows) == 96
    for r in rows:
        want = case["expected_coverage_status"][r["dimension"]]
        assert r["coverage_status"] == want, (r["practice_number"], want)
        assert r["coverage_status"] != "self-assessed", r["practice_number"]
        assert r["relevance_score"] is None, r["practice_number"]
    got_state = {
        d: _STATUS_TO_STATE[s] for d, s in _dimension_statuses(rows).items()
    }
    assert got_state == case["expected_dimension_state"]

    session_body = client.get(f"/api/qramm/sessions/{sid}").json()
    assert session_body["score_stale"] is case["expected_score_stale"]
    assert session_body["score_overall_state"] == (
        case["expected_overall_state"]
    )


# ---------- Phase 234 code review D-31 (WR-05) ----------


def test_overall_maturity_mapping_matches_contract() -> None:
    """D-31 (WR-05): the overall maturity label comes from ONE mapping,
    shared with the TS twin through the contract fixture. CSNP's levels start
    at Basic = 1.0, so a mean below 1.0 (the common SCOREFIX-02 case, e.g.
    the scenario's 0.6667) reads "Below Basic", never "Basic"."""
    from quirk.qramm.scoring import OVERALL_MATURITY_LEVELS, _maturity_label

    contract = _contract()
    assert [
        {"min": floor, "label": label} for floor, label in OVERALL_MATURITY_LEVELS
    ] == contract["overall_maturity_levels"]
    for score, label in contract["overall_maturity_probes"]:
        assert _maturity_label(score) == label, score
    assert _maturity_label(None) == contract["overall_maturity_unscored_label"]
    assert _maturity_label(contract["expected_overall"]) == (
        contract["expected_maturity"]
    )


def test_non_integer_persisted_counts_read_stale_like_the_ts_twin() -> None:
    """D-31 (IN-04): a persisted count that is not an integer cannot vouch
    for live answers. Python used to coerce "30" -> 30 and 5.5 -> 5, so
    those values matched the live counts and read self-assessed, while the
    TS twin read them stale. 3.0 is an integer value that JSON and
    JavaScript cannot tell from 3, so it is accepted on both sides."""
    from quirk.models import QRAMMSession

    contract = _contract()
    case = contract["non_integer_counts_case"]
    client, sid, testing_session, _ = _seed_and_score(contract["answers"])

    db = testing_session()
    try:
        session = db.query(QRAMMSession).filter(QRAMMSession.id == sid).one()
        score = json.loads(session.score_json)
        score["answered_by_dimension"] = case["answered_by_dimension"]
        session.score_json = json.dumps(score)
        db.commit()
    finally:
        db.close()

    rows = client.get(f"/api/qramm/sessions/{sid}/compliance-map").json()
    got_status = _dimension_statuses(rows)
    assert got_status == case["expected_coverage_status"]
    got_state = {d: _STATUS_TO_STATE[s] for d, s in got_status.items()}
    assert got_state == case["expected_dimension_state"]
    session_body = client.get(f"/api/qramm/sessions/{sid}").json()
    assert session_body["score_stale"] is case["expected_score_stale"]
    assert session_body["score_overall_state"] == case["expected_overall_state"]


# ---------- Phase 257 SCORE-21 (D-26 / D-27) ----------


def _set_answers_and_read(client, sid: int, answers: list) -> Tuple[dict, dict]:
    """Save ``answers`` WITHOUT rescoring; return (dimension statuses, session)."""
    resp = client.post(
        f"/api/qramm/sessions/{sid}/answers", json={"answers": answers}
    )
    assert resp.status_code == 200, resp.text
    rows = client.get(f"/api/qramm/sessions/{sid}/compliance-map").json()
    assert len(rows) == 96
    statuses = _dimension_statuses(rows)
    for r in rows:
        if statuses[r["dimension"]] == "stale":
            assert r["relevance_score"] is None, r["practice_number"]
    return statuses, client.get(f"/api/qramm/sessions/{sid}").json()


def test_score_persists_answer_values_per_dimension() -> None:
    """D-26: score_session writes answers_by_dimension (a declared
    QrammScoreResponse field) into score_json, and the session read returns it."""
    case = _contract()["changed_value_case"]
    client, sid, _, body = _seed_and_score(case["answers_before_score"])
    assert body["answers_by_dimension"] == case["expected_answers_by_dimension"]
    session = client.get(f"/api/qramm/sessions/{sid}").json()
    assert session["score"]["answers_by_dimension"] == (
        case["expected_answers_by_dimension"]
    )
    assert session["score_stale"] is False
    assert session["score_overall_state"] == "current"


def test_changed_value_case_reads_stale_with_unchanged_counts() -> None:
    """D-27 / ROADMAP criterion 4 (todo 261027): one answer changes value, no
    count changes, so only the persisted answer values can notice it."""
    case = _contract()["changed_value_case"]
    client, sid, _, body = _seed_and_score(case["answers_before_score"])
    counts_before = body["answered_by_dimension"]

    got_status, session = _set_answers_and_read(
        client, sid, case["answers_after_score"]
    )
    # The counts really are unchanged: the count rule alone cannot see this.
    assert session["score"]["answered_by_dimension"] == counts_before
    assert got_status == case["expected_coverage_status"]
    got_state = {d: _STATUS_TO_STATE[s] for d, s in got_status.items()}
    assert got_state == case["expected_dimension_state"]
    assert session["score_stale"] is case["expected_score_stale"]
    assert session["score_overall_state"] == case["expected_overall_state"]


def test_legacy_counts_only_case_falls_back_to_the_count_rule() -> None:
    """D-26 fallback: a score saved before 257 (counts, no answer values)
    keeps the unchanged count comparison, so a same-count value change is
    not detected and the dimensions keep their current state."""
    from quirk.models import QRAMMSession

    case = _contract()["legacy_counts_only_case"]
    client, sid, testing_session, _ = _seed_and_score(case["answers"])
    db = testing_session()
    try:
        session = db.query(QRAMMSession).filter(QRAMMSession.id == sid).one()
        score = json.loads(session.score_json)
        for key in case["removed_score_keys"]:
            assert key in score, key
            score.pop(key)
        session.score_json = json.dumps(score)
        db.commit()
    finally:
        db.close()

    got_status, session_body = _set_answers_and_read(
        client, sid, case["answers_after_score"]
    )
    assert got_status == case["expected_coverage_status"]
    got_state = {d: _STATUS_TO_STATE[s] for d, s in got_status.items()}
    assert got_state == case["expected_dimension_state"]
    assert session_body["score_stale"] is case["expected_score_stale"]
    assert session_body["score_overall_state"] == case["expected_overall_state"]


def test_non_integer_persisted_answer_values_read_stale() -> None:
    """T-257-07 (T-234-02 rule): a crafted non-integer persisted answer value
    can only make its dimension stale, never current. 3.0 is accepted."""
    from quirk.models import QRAMMSession

    contract = _contract()
    case = contract["non_integer_answer_values_case"]
    client, sid, testing_session, _ = _seed_and_score(contract["answers"])
    db = testing_session()
    try:
        session = db.query(QRAMMSession).filter(QRAMMSession.id == sid).one()
        score = json.loads(session.score_json)
        score["answers_by_dimension"] = case["answers_by_dimension"]
        session.score_json = json.dumps(score)
        db.commit()
    finally:
        db.close()

    rows = client.get(f"/api/qramm/sessions/{sid}/compliance-map").json()
    got_status = _dimension_statuses(rows)
    assert got_status == case["expected_coverage_status"]
    got_state = {d: _STATUS_TO_STATE[s] for d, s in got_status.items()}
    assert got_state == case["expected_dimension_state"]
    session_body = client.get(f"/api/qramm/sessions/{sid}").json()
    assert session_body["score_stale"] is case["expected_score_stale"]
    assert session_body["score_overall_state"] == case["expected_overall_state"]
