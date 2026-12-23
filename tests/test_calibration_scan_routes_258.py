"""Phase 258 CAL-01 / CAL-02 (D-02, D-03, A-03): every dashboard scan-route
score reads the calibration of the scan it is scoring.

Before 258 the headline (`/api/scan/latest`, including `?scan_id=<older>`),
the roadmap lifts and projection, and `lift_context_for_scan` all read the
profile from the NEWEST intelligence file on disk (and never the overrides),
so an older scan was scored under whatever profile the most recent CLI run
happened to use. `/api/scans` read only `ScanJob.calibration` (CLI scans fell
back to balanced with no disclosure) and `/api/compare` scored both sides
under balanced.

Fixture: scan A (older) recorded as strict + overrides O, scan B (newer)
recorded as balanced, and a decoy "newest intelligence file" saying lenient.
The decoy is injected by monkeypatching `quirk.validate._latest_intelligence`
so the pre-258 code path really does read it; after 258 it is never read.

Mutations (D-15), each must turn at least one test here red:
- M1: headline back to profile-only (drop `weights=` from the headline score)
- M2: history list reads ScanJob.calibration before the stored row
- M3: compare side B scored with side A's calibration
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from quirk.dashboard.api.app import create_app
from quirk.dashboard.api.deps import get_db
from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
from quirk.intelligence.calibration import record_scan_calibration
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.roadmap import build_phased_roadmap
from quirk.intelligence.score_lift import compute_item_lifts, compute_projected_score
from quirk.intelligence.scoring import compute_readiness_score
from quirk.models import Base, CryptoEndpoint, MergeRun, ScanJob

NOT_RECORDED_BALANCED = "Calibration not recorded for this scan; scored as balanced."

# Overrides chosen so strict + O differs from strict alone and from balanced
# (asserted below, so the tests cannot pass vacuously).
O_A = {"identity_expired_ratio": 40.0, "agility_rsa_only_penalty": 20.0}
O_MERGE = {"agility_rsa_only_penalty": 30.0}

# 258 review WR-06: run ids are shaped like production (the run's started_utc
# with "+00:00") and differ from every row's scanned_at (naive, later), so a
# lookup keyed on the headline's MAX(scanned_at) response id finds no
# scan_calibration row and fails these tests instead of passing by coincidence
# (the 258-07 closure lesson).
TS_A = datetime(2026, 12, 1, 10, 0, 7)
TS_B = datetime(2026, 12, 2, 10, 0, 0)
TS_C = datetime(2026, 11, 30, 10, 0, 0)
TS_J = datetime(2026, 11, 29, 10, 0, 0)
A = "2026-12-01T09:58:03.412907+00:00"
B = "2026-12-02T09:57:41.100200+00:00"
C = "2026-11-30T09:59:00.500000+00:00"
J = "2026-11-29T09:59:12.000001+00:00"


def _endpoint(scan_run_id, scanned_at: datetime, segment=None, sensor_id=None) -> CryptoEndpoint:
    """An expired RSA-only certificate: moves identity_ and agility_ weights,
    both multiplied by the calibration profile."""
    return CryptoEndpoint(
        host="dashboard.example.com",
        port=443,
        protocol="TLS",
        severity="INFO",
        scan_error=None,
        tls_blocker_reason=None,
        service_detail="",
        cert_pubkey_alg="RSA",
        cert_not_after=datetime(2026, 1, 1),
        cert_subject="CN=dashboard.example.com",
        cert_issuer="CN=Some CA",
        tls_version="TLSv1.3",
        cipher_suite="TLS_AES_256_GCM_SHA384",
        tls_supported_versions="TLSv1.3",
        scan_run_id=scan_run_id,
        scanned_at=scanned_at,
        segment=segment,
        sensor_id=sensor_id,
    )


@pytest.fixture()
def env(monkeypatch, tmp_path):
    engine = create_engine(
        f"sqlite:///file:cal258_{uuid.uuid4().hex}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    db = Session()
    db.add(_endpoint(A, TS_A))
    db.add(_endpoint(B, TS_B))
    db.add(_endpoint(C, TS_C))
    db.add(_endpoint(J, TS_J))
    record_scan_calibration(db, A, "strict", O_A)
    record_scan_calibration(db, B, "balanced", None)
    db.add(ScanJob(
        job_id=str(uuid.uuid4()), status="completed", target="job.example.com",
        profile="deep", calibration="lenient", scan_run_id=J,
    ))
    # Scan A also has a job whose calibration differs from its stored row:
    # the row must win (D-03 order), which is what M2 breaks.
    db.add(ScanJob(
        job_id=str(uuid.uuid4()), status="completed", target="a.example.com",
        profile="deep", calibration="balanced", scan_run_id=A,
    ))
    db.commit()
    db.close()

    # Decoy: a newer intelligence file under a third profile. Pre-258 the
    # headline and lift context read this; 258 must never read it.
    decoy = tmp_path / "intelligence-decoy.json"
    decoy.write_text(json.dumps({"calibration": {"profile": "lenient"}}), encoding="utf-8")
    monkeypatch.setattr("quirk.validate._latest_intelligence", lambda _d: decoy)
    monkeypatch.setattr(
        "quirk.dashboard.api.routes.scan._resolve_output_dir", lambda: tmp_path
    )

    def _override_get_db():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app, headers={"X-Quirk-Request": "1"})
    yield client, Session, decoy
    client.close()
    engine.dispose()


def _evidence(Session, scan_run_id: str) -> dict:
    db = Session()
    try:
        eps = db.query(CryptoEndpoint).filter(CryptoEndpoint.scan_run_id == scan_run_id).all()
        findings = derive_dashboard_finding_items(eps)
        return build_evidence_summary(eps, [f.model_dump() for f in findings])
    finally:
        db.close()


def _score(ev, profile, weights=None):
    return compute_readiness_score(ev, profile=profile, weights=weights)["score"]


# ---------------------------------------------------------------------------
# Task 1: headline, lifts, projection, lift context, segment
# ---------------------------------------------------------------------------


def test_fixture_is_not_vacuous(env):
    _client, Session, _decoy = env
    # WR-06: no run id equals its rows' scanned_at, in either rendering.
    for run_id, ts in ((A, TS_A), (B, TS_B), (C, TS_C), (J, TS_J)):
        assert run_id != ts.isoformat()
        assert run_id != ts.isoformat(sep=" ")
    ev = _evidence(Session, A)
    strict_o = _score(ev, "strict", O_A)
    assert strict_o != _score(ev, "strict")
    assert strict_o != _score(ev, "balanced")
    assert strict_o != _score(ev, "lenient")
    assert _score(ev, "lenient", O_MERGE) not in {strict_o, _score(ev, "balanced")}


def test_older_scan_headline_uses_its_own_calibration(env):
    client, Session, _decoy = env
    resp = client.get("/api/scan/latest", params={"scan_id": A})
    assert resp.status_code == 200, resp.text
    score = resp.json()["score"]
    ev = _evidence(Session, A)
    assert score["score"] == _score(ev, "strict", O_A)
    assert score["calibration_profile"] == "strict"
    assert score["calibration_recorded"] is True
    assert score["calibration_note"] is None


def test_older_scan_lifts_and_projection_use_its_own_calibration(env):
    client, Session, _decoy = env
    data = client.get("/api/scan/latest", params={"scan_id": A}).json()
    ev = _evidence(Session, A)
    raw = compute_readiness_score(ev, profile="strict", weights=O_A)
    items = build_phased_roadmap(ev, raw).get("items", [])
    expected = compute_item_lifts(ev, items, profile="strict", weights=O_A)
    # Non-vacuity: the overrides change at least one lift.
    assert expected != compute_item_lifts(ev, items, profile="strict")
    got = {n["slug"]: n["score_lift"] for n in data["roadmap"]["nodes"] if n.get("score_lift") is not None}
    assert got == expected
    assert data["projected_score"] == compute_projected_score(ev, items, profile="strict", weights=O_A)


def test_latest_scan_is_balanced_and_ignores_the_newest_intelligence_file(env):
    client, Session, decoy = env
    first = client.get("/api/scan/latest").json()["score"]
    assert first["score"] == _score(_evidence(Session, B), "balanced")
    assert first["calibration_profile"] == "balanced"
    assert first["calibration_recorded"] is True
    decoy.write_text(json.dumps({"calibration": {"profile": "strict"}}), encoding="utf-8")
    second = client.get("/api/scan/latest").json()["score"]
    assert second["score"] == first["score"]


def test_scan_with_no_row_and_no_job_scores_balanced_with_note(env):
    client, Session, _decoy = env
    score = client.get("/api/scan/latest", params={"scan_id": C}).json()["score"]
    assert score["score"] == _score(_evidence(Session, C), "balanced")
    assert score["calibration_profile"] == "balanced"
    assert score["calibration_recorded"] is False
    assert score["calibration_note"] == NOT_RECORDED_BALANCED


def test_job_scan_without_row_uses_job_calibration_with_note(env):
    client, Session, _decoy = env
    score = client.get("/api/scan/latest", params={"scan_id": J}).json()["score"]
    assert score["score"] == _score(_evidence(Session, J), "lenient")
    assert score["calibration_profile"] == "lenient"
    assert score["calibration_recorded"] is False
    assert score["calibration_note"] == "Calibration not recorded for this scan; scored as lenient."


def test_lift_context_for_scan_uses_the_scans_calibration(env):
    from quirk.dashboard.api.routes.scan import lift_context_for_scan

    _client, Session, _decoy = env
    ev = _evidence(Session, A)
    raw = compute_readiness_score(ev, profile="strict", weights=O_A)
    items = build_phased_roadmap(ev, raw).get("items", [])
    db = Session()
    try:
        got = lift_context_for_scan(db, A)
    finally:
        db.close()
    assert got == compute_item_lifts(ev, items, profile="strict", weights=O_A)
    assert got != compute_item_lifts(ev, items, profile="lenient")


def _seed_merge_runs(db):
    db.add(MergeRun(
        scan_id="2026-12-03T11:00:00", merged_at=datetime(2026, 12, 3, 11, 0, 0),
        endpoint_count=1, sensor_count=1, calibration_profile="lenient",
        calibration_overrides_json=json.dumps(O_MERGE, sort_keys=True),
    ))
    db.add(MergeRun(
        scan_id="2026-12-01T11:00:00", merged_at=datetime(2026, 12, 1, 11, 0, 0),
        endpoint_count=1, sensor_count=1, calibration_profile="strict",
        calibration_overrides_json=None,
    ))


TS_S = datetime(2026, 12, 3, 10, 0, 0, 250000)
S_KEY = TS_S.replace(microsecond=0).isoformat(sep=" ")


def _sensor_evidence(Session) -> dict:
    db = Session()
    try:
        eps = db.query(CryptoEndpoint).filter(CryptoEndpoint.sensor_id.isnot(None)).all()
        findings = derive_dashboard_finding_items(eps)
        return build_evidence_summary(eps, [f.model_dump() for f in findings])
    finally:
        db.close()


@pytest.fixture()
def sensor_env(env):
    """Pushed sensor rows (scan_run_id NULL by design, sensor_id set) are the
    newest session; two MergeRuns, the latest recorded lenient + O_MERGE.
    Phase 264 D-05: the sensor row is scanned before the lenient run, so the
    first MergeRun at or after the session's last scan is also the newest."""
    client, Session, decoy = env
    db = Session()
    db.add(_endpoint(None, TS_S, segment="s1", sensor_id="sensor-1"))
    _seed_merge_runs(db)
    db.commit()
    db.close()
    return client, Session, decoy


def _assert_merge_calibration(score_like, expected):
    assert score_like["score"] == expected
    assert score_like["calibration_profile"] == "lenient"
    assert score_like["calibration_recorded"] is True
    assert score_like["calibration_note"] is None


def test_segment_headline_uses_the_latest_merge_run_calibration(sensor_env):
    client, Session, _decoy = sensor_env
    resp = client.get("/api/scan/latest", params={"scan_id": S_KEY, "segment": "s1"})
    assert resp.status_code == 200, resp.text
    _assert_merge_calibration(
        resp.json()["score"], _score(_sensor_evidence(Session), "lenient", O_MERGE),
    )


# ---------------------------------------------------------------------------
# 258 review WR-04 / A-05: merged sensor rows get the recorded calibration of
# the first MergeRun at or after the session's last scan (here also the newest,
# Phase 264 D-05) on every surface, with or without ?segment=; rows from one
# local scan keep that scan's own calibration even under ?segment=.
# ---------------------------------------------------------------------------


def test_unsegmented_sensor_headline_uses_the_merge_run_calibration(sensor_env):
    client, Session, _decoy = sensor_env
    expected = _score(_sensor_evidence(Session), "lenient", O_MERGE)
    # Non-vacuity: the merge calibration moves this score off balanced.
    assert expected != _score(_sensor_evidence(Session), "balanced")
    latest = client.get("/api/scan/latest").json()["score"]
    by_id = client.get("/api/scan/latest", params={"scan_id": S_KEY}).json()["score"]
    seg = client.get("/api/scan/latest", params={"scan_id": S_KEY, "segment": "s1"}).json()["score"]
    for got in (latest, by_id, seg):
        _assert_merge_calibration(got, expected)


def test_sensor_session_has_one_number_on_history_trends_and_compare(sensor_env):
    client, Session, _decoy = sensor_env
    expected = _score(_sensor_evidence(Session), "lenient", O_MERGE)
    rows = {r["scan_id"]: r for r in client.get("/api/scans").json()}
    _assert_merge_calibration(rows[S_KEY], expected)
    compare = client.get("/api/compare", params={"a": S_KEY, "b": A}).json()["scan_a"]
    _assert_merge_calibration(compare, expected)
    points = client.get("/api/trends/timeline").json()["sessions"]
    sensor_points = [p for p in points if p["session_ts"].startswith("2026-12-03")]
    assert len(sensor_points) == 1, points
    _assert_merge_calibration(sensor_points[0], expected)


def test_local_scan_under_segment_keeps_its_own_calibration(sensor_env):
    client, Session, _decoy = sensor_env
    local_id = "2026-12-04T09:00:00.000001+00:00"
    db = Session()
    db.add(_endpoint(local_id, datetime(2026, 12, 4, 9, 0, 5), segment="s1"))
    record_scan_calibration(db, local_id, "strict", O_A)
    db.commit()
    db.close()
    resp = client.get("/api/scan/latest", params={"scan_id": local_id, "segment": "s1"})
    assert resp.status_code == 200, resp.text
    score = resp.json()["score"]
    assert score["score"] == _score(_evidence(Session, local_id), "strict", O_A)
    assert score["calibration_profile"] == "strict"
    assert score["calibration_recorded"] is True


# ---------------------------------------------------------------------------
# Task 2: history list and Compare
# ---------------------------------------------------------------------------


def test_history_scores_each_session_with_its_own_calibration(env):
    client, Session, _decoy = env
    resp = client.get("/api/scans")
    assert resp.status_code == 200, resp.text
    rows = {r["scan_id"]: r for r in resp.json()}

    a = rows[A]
    assert a["score"] == _score(_evidence(Session, A), "strict", O_A)
    assert a["calibration_profile"] == "strict"
    assert a["calibration_recorded"] is True
    assert a["calibration_note"] is None

    b = rows[B]
    assert b["score"] == _score(_evidence(Session, B), "balanced")
    assert b["calibration_recorded"] is True

    c = rows[C]
    assert c["score"] == _score(_evidence(Session, C), "balanced")
    assert c["calibration_profile"] == "balanced"
    assert c["calibration_recorded"] is False
    assert c["calibration_note"] == NOT_RECORDED_BALANCED

    j = rows[J]
    assert j["score"] == _score(_evidence(Session, J), "lenient")
    assert j["calibration_profile"] == "lenient"
    assert j["calibration_recorded"] is False
    assert j["calibration_note"] == "Calibration not recorded for this scan; scored as lenient."


def test_history_score_matches_headline_for_the_same_scan(env):
    client, _Session, _decoy = env
    rows = {r["scan_id"]: r for r in client.get("/api/scans").json()}
    for sid in (A, B, C, J):
        headline = client.get("/api/scan/latest", params={"scan_id": sid}).json()["score"]
        assert rows[sid]["score"] == headline["score"], sid
        assert rows[sid]["calibration_note"] == headline["calibration_note"], sid


def test_compare_scores_each_side_with_its_own_calibration(env):
    client, Session, _decoy = env
    resp = client.get("/api/compare", params={"a": A, "b": B})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    head_a = client.get("/api/scan/latest", params={"scan_id": A}).json()["score"]
    head_b = client.get("/api/scan/latest", params={"scan_id": B}).json()["score"]
    # Non-vacuity: the two sides' calibrations give different numbers here.
    assert head_a["score"] != head_b["score"]

    sa, sb = data["scan_a"], data["scan_b"]
    assert sa["score"] == head_a["score"]
    assert sb["score"] == head_b["score"]
    assert (sa["calibration_profile"], sa["calibration_recorded"], sa["calibration_note"]) == (
        "strict", True, None,
    )
    assert (sb["calibration_profile"], sb["calibration_recorded"], sb["calibration_note"]) == (
        "balanced", True, None,
    )


def test_compare_side_without_a_record_carries_the_note(env):
    client, Session, _decoy = env
    data = client.get("/api/compare", params={"a": A, "b": C}).json()
    sb = data["scan_b"]
    assert sb["score"] == _score(_evidence(Session, C), "balanced")
    assert sb["calibration_recorded"] is False
    assert sb["calibration_note"] == NOT_RECORDED_BALANCED


# ---------------------------------------------------------------------------
# 258 review WR-01: a legacy (NULL scan_run_id) history row resolves on the
# same key its headline, Compare and Trends use, never through a prefix-matched
# job, and never under another scan's stored row.
# ---------------------------------------------------------------------------


def test_legacy_history_row_never_borrows_a_prefix_matched_scans_calibration(env):
    client, Session, _decoy = env
    ts_legacy = datetime(2026, 11, 28, 10, 0, 0, 500000)
    # Another scan whose run id shares the legacy row's second: a prefix LIKE
    # on "2026-11-28T10:00:00" matches its job, and it has a stored strict row.
    other_run = "2026-11-28T10:00:00.123456+00:00"
    db = Session()
    db.add(_endpoint(None, ts_legacy))
    db.add(ScanJob(
        job_id=str(uuid.uuid4()), status="completed", target="other.example.com",
        profile="deep", calibration="strict", scan_run_id=other_run,
    ))
    record_scan_calibration(db, other_run, "strict", O_A)
    db.commit()
    db.close()

    rows = {r["scan_id"]: r for r in client.get("/api/scans").json()}
    legacy_key = ts_legacy.replace(microsecond=0).isoformat(sep=" ")
    row = rows[legacy_key]
    headline = client.get("/api/scan/latest", params={"scan_id": legacy_key}).json()["score"]
    compare = client.get("/api/compare", params={"a": A, "b": legacy_key}).json()["scan_b"]

    assert row["calibration_recorded"] is False
    assert row["calibration_profile"] == "balanced"
    assert row["calibration_note"] == NOT_RECORDED_BALANCED
    assert row["score"] == headline["score"] == compare["score"]
    assert row["calibration_note"] == headline["calibration_note"] == compare["calibration_note"]


# ---------------------------------------------------------------------------
# 258 review-2 WR-01 / A-05: the latest-headline window is SESSION_BRACKET
# wide and has no origin filter, so it can hold sensor rows AND a local scan
# that ran within 5 minutes. A scored set that includes sensor rows is a
# merged view and uses the calibration of the first MergeRun at or after the
# session's last scan (here also the newest), so the unsegmented
# headline, ?segment= and the History row never disagree on calibration.
# ---------------------------------------------------------------------------


L_MIXED = "2026-12-03T09:57:30.000001+00:00"
TS_L_MIXED = datetime(2026, 12, 3, 9, 58, 0)


def _all_evidence(Session, flt) -> dict:
    db = Session()
    try:
        eps = db.query(CryptoEndpoint).filter(*flt).all()
        findings = derive_dashboard_finding_items(eps)
        return build_evidence_summary(eps, [f.model_dump() for f in findings])
    finally:
        db.close()


def test_mixed_window_headline_segment_and_history_share_one_calibration(sensor_env):
    client, Session, _decoy = sensor_env
    db = Session()
    # A local strict scan that finished 2 minutes before the sensor push: it
    # falls inside the headline's 5-minute bracket around the sensor row.
    db.add(_endpoint(L_MIXED, TS_L_MIXED))
    record_scan_calibration(db, L_MIXED, "strict", O_A)
    db.commit()
    db.close()

    mixed_ev = _all_evidence(Session, (
        CryptoEndpoint.scanned_at >= TS_S - timedelta(minutes=5),
        CryptoEndpoint.scanned_at <= TS_S,
    ))
    sensor_ev = _sensor_evidence(Session)
    expected_mixed = _score(mixed_ev, "lenient", O_MERGE)
    expected_sensor = _score(sensor_ev, "lenient", O_MERGE)
    # Non-vacuity: the merge calibration moves the mixed score off the
    # balanced fallback the pre-fix headline used for a mixed set.
    assert expected_mixed != _score(mixed_ev, "balanced")

    unseg = client.get("/api/scan/latest").json()["score"]
    seg = client.get("/api/scan/latest", params={"segment": "s1"}).json()["score"]
    hist = {r["scan_id"]: r for r in client.get("/api/scans").json()}[S_KEY]

    _assert_merge_calibration(unseg, expected_mixed)
    _assert_merge_calibration(seg, expected_sensor)
    _assert_merge_calibration(hist, expected_sensor)
    assert seg["score"] == hist["score"]
    # The local scan's own surfaces keep its own calibration (D-02).
    local = client.get("/api/scan/latest", params={"scan_id": L_MIXED}).json()["score"]
    assert (local["calibration_profile"], local["calibration_recorded"]) == ("strict", True)
    assert local["score"] == _score(_evidence(Session, L_MIXED), "strict", O_A)
