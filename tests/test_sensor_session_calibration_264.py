"""Phase 264 SENSOR-09 (D-01..D-05): each sensor session is scored with the
calibration of the FIRST MergeRun whose ``merged_at`` is on or after the
session's last sensor ``scanned_at``, never the newest run.

Before 264 every sensor session on History, Compare, the Trends timeline,
the trends report and the headline was re-scored with the newest MergeRun's
calibration, so changing the console calibration rewrote past scores
(ledger 261208-a05). The merged view (``/api/merge/latest``) keeps the
newest run (D-04).
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from quirk.intelligence.calibration import (
    resolve_merge_calibration,
    resolve_sensor_session_calibration,
)
from quirk.models import Base, MergeRun

O_R3 = {"agility_rsa_only_penalty": 30.0}


def _session():
    engine = create_engine(
        f"sqlite:///file:cal264_{uuid.uuid4().hex}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _merge(s, merged_at, profile=None, overrides=None):
    run = MergeRun(
        scan_id=merged_at.isoformat(), merged_at=merged_at, endpoint_count=1,
        sensor_count=1, calibration_profile=profile,
        calibration_overrides_json=(
            json.dumps(overrides, sort_keys=True) if overrides is not None else None
        ),
    )
    s.add(run)
    s.commit()
    return run


def _three_runs(s):
    _merge(s, datetime(2026, 12, 1, 11, 0), "strict")
    _merge(s, datetime(2026, 12, 5, 11, 0), "lenient")
    _merge(s, datetime(2026, 12, 9, 11, 0), "balanced", O_R3)


def _sensor_row(scanned_at, sensor_id="sensor-1", scan_run_id=None):
    return SimpleNamespace(
        sensor_id=sensor_id, scan_run_id=scan_run_id, scanned_at=scanned_at,
    )


# ---------------------------------------------------------------- resolver


def test_resolver_as_of_selects_first_eligible_run_not_newest():
    s = _session()
    _three_runs(s)
    assert resolve_merge_calibration(s, as_of=datetime(2026, 12, 3)) == (
        "lenient", None, True,
    )


def test_resolver_as_of_boundary_is_inclusive():
    s = _session()
    boundary = datetime(2026, 12, 5, 11, 0, 0, 123456)
    _merge(s, datetime(2026, 12, 1, 11, 0), "strict")
    _merge(s, boundary, "lenient")
    _merge(s, datetime(2026, 12, 9, 11, 0), "balanced", O_R3)
    assert resolve_merge_calibration(s, as_of=boundary) == ("lenient", None, True)


def test_resolver_as_of_equal_merged_at_goes_to_lower_id():
    s = _session()
    same = datetime(2026, 12, 5, 11, 0)
    first = _merge(s, same, "strict")
    second = _merge(s, same, "lenient")
    assert first.id < second.id
    assert resolve_merge_calibration(s, as_of=datetime(2026, 12, 4)) == (
        "strict", None, True,
    )


def test_resolver_as_of_null_first_run_never_moves_to_a_later_run():
    s = _session()
    _merge(s, datetime(2026, 12, 5, 11, 0), None)
    _merge(s, datetime(2026, 12, 9, 11, 0), "strict", O_R3)
    assert resolve_merge_calibration(s, as_of=datetime(2026, 12, 3)) == (
        "balanced", None, False,
    )


def test_resolver_as_of_after_newest_run_is_balanced_not_newest():
    s = _session()
    _three_runs(s)
    assert resolve_merge_calibration(s, as_of=datetime(2026, 12, 10)) == (
        "balanced", None, False,
    )


def test_resolver_without_as_of_keeps_newest_and_explicit_run():
    s = _session()
    _three_runs(s)
    assert resolve_merge_calibration(s) == ("balanced", O_R3, True)
    oldest = s.query(MergeRun).order_by(MergeRun.merged_at).first()
    assert resolve_merge_calibration(s, oldest) == ("strict", None, True)
    assert resolve_merge_calibration(s, merge_run=oldest) == ("strict", None, True)


# ---------------------------------------------------------------- session helper


def test_resolver_helper_takes_as_of_from_sensor_rows_only():
    s = _session()
    _three_runs(s)
    eps = [
        _sensor_row(datetime(2026, 12, 3, 10, 0)),
        # A local scan's rows in the same set: later, but not sensor-origin.
        _sensor_row(datetime(2026, 12, 8, 10, 0), sensor_id=None,
                    scan_run_id="2026-12-08T09:59:00+00:00"),
        # A row with both ids is a local row too (is_sensor_origin predicate).
        _sensor_row(datetime(2026, 12, 8, 10, 0), scan_run_id="r"),
    ]
    assert resolve_sensor_session_calibration(s, eps) == ("lenient", None, True)


def test_resolver_helper_uses_max_sensor_scanned_at():
    s = _session()
    _three_runs(s)
    eps = [
        _sensor_row(datetime(2026, 11, 30, 10, 0)),
        _sensor_row(datetime(2026, 12, 6, 10, 0), sensor_id="sensor-2"),
    ]
    # min would pick strict (12-01); max picks the 12-09 run.
    assert resolve_sensor_session_calibration(s, eps) == ("balanced", O_R3, True)


def test_resolver_helper_normalises_aware_datetime():
    s = _session()
    _three_runs(s)
    # 12-05 13:00 at +03:00 is 12-05 10:00 UTC: before the 12-05 11:00 run.
    aware = datetime(2026, 12, 5, 13, 0, tzinfo=timezone(timedelta(hours=3)))
    assert resolve_sensor_session_calibration(s, [_sensor_row(aware)]) == (
        "lenient", None, True,
    )


def test_resolver_helper_parses_iso_strings():
    s = _session()
    _three_runs(s)
    for raw in ("2026-12-05T10:00:00Z", "2026-12-05T10:00:00+00:00",
                "2026-12-05 10:00:00"):
        assert resolve_sensor_session_calibration(s, [_sensor_row(raw)]) == (
            "lenient", None, True,
        ), raw
    # An unparseable value is skipped, never raised.
    assert resolve_sensor_session_calibration(
        s, [_sensor_row("not-a-time"), _sensor_row(datetime(2026, 12, 2))],
    ) == ("lenient", None, True)


def test_resolver_helper_null_scanned_at_is_balanced():
    s = _session()
    _three_runs(s)
    assert resolve_sensor_session_calibration(s, [_sensor_row(None)]) == (
        "balanced", None, False,
    )


def test_resolver_helper_without_sensor_rows_is_balanced():
    s = _session()
    _three_runs(s)
    local = [_sensor_row(datetime(2026, 12, 3), sensor_id=None, scan_run_id="r")]
    assert resolve_sensor_session_calibration(s, local) == ("balanced", None, False)
    assert resolve_sensor_session_calibration(s, []) == ("balanced", None, False)


# ---------------------------------------------------------------- surfaces
#
# Each test session's sensor rows sit on ONE timestamp (RESEARCH Pitfall 1:
# History buckets by second, Trends by millisecond, ?scan_id= by the
# containing second), and the headline is called with params= (an f-string
# URL decodes "+00:00" to a space).

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from quirk.dashboard.api.app import create_app  # noqa: E402
from quirk.dashboard.api.deps import get_db  # noqa: E402
from quirk.dashboard.api.finding_derivation import (  # noqa: E402
    derive_dashboard_finding_items,
    derive_dashboard_scoring_findings,
)
from quirk.intelligence.evidence import build_evidence_summary  # noqa: E402
from quirk.intelligence.scoring import compute_readiness_score  # noqa: E402
from quirk.intelligence.trends import compute_trend_report  # noqa: E402
from quirk.models import CryptoEndpoint  # noqa: E402

NOT_RECORDED_BALANCED = "Calibration not recorded for this scan; scored as balanced."
O_MERGE = {"agility_rsa_only_penalty": 30.0}

# Strict merge, then lenient + O_MERGE merge (the newest). Session A was
# scanned before the strict merge, so the first merge at or after it is the
# strict one; the newest-run rule would give it lenient.
TS_SA = datetime(2026, 12, 3, 10, 0, 0)   # -> strict (first run at/after)
M_STRICT = datetime(2026, 12, 4, 11, 0, 0)
M_LENIENT = datetime(2026, 12, 5, 11, 0, 0)
TS_SB = datetime(2026, 12, 7, 10, 0, 0)   # after the newest run -> balanced
SA_KEY = TS_SA.isoformat(sep=" ")
SB_KEY = TS_SB.isoformat(sep=" ")


def _endpoint(scanned_at, sensor_id="sensor-1", scan_run_id=None, segment="s1",
              host="dashboard.example.com"):
    """An expired RSA-only certificate (moves identity_ and agility_ weights,
    both multiplied by the calibration profile), as in the 258 fixtures."""
    return CryptoEndpoint(
        host=host, port=443, protocol="TLS", severity="INFO", scan_error=None,
        tls_blocker_reason=None, service_detail="", cert_pubkey_alg="RSA",
        cert_not_after=datetime(2026, 1, 1), cert_subject=f"CN={host}",
        cert_issuer="CN=Some CA", tls_version="TLSv1.3",
        cipher_suite="TLS_AES_256_GCM_SHA384", tls_supported_versions="TLSv1.3",
        scan_run_id=scan_run_id, scanned_at=scanned_at, segment=segment,
        sensor_id=sensor_id,
    )


def _merge_run(merged_at, profile, overrides=None):
    return MergeRun(
        scan_id=merged_at.isoformat(), merged_at=merged_at, endpoint_count=1,
        sensor_count=1, calibration_profile=profile,
        calibration_overrides_json=(
            json.dumps(overrides, sort_keys=True) if overrides is not None else None
        ),
    )


def _make_client(rows):
    engine = create_engine(
        f"sqlite:///file:cal264s_{uuid.uuid4().hex}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = Session()
    for row in rows:
        db.add(row)
    db.commit()
    db.close()

    def _override_get_db():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app, headers={"X-Quirk-Request": "1"})
    return client, Session, engine


@pytest.fixture()
def two_runs_env(monkeypatch, tmp_path):
    """Strict run, then lenient + O_MERGE run; sensor session A before the
    strict run, sensor session B after the newest run."""
    monkeypatch.setattr(
        "quirk.dashboard.api.routes.scan._resolve_output_dir", lambda: tmp_path
    )
    client, Session, engine = _make_client([
        _merge_run(M_STRICT, "strict"),
        _merge_run(M_LENIENT, "lenient", O_MERGE),
        _endpoint(TS_SA, host="a.example.com"),
        _endpoint(TS_SB, host="b.example.com", sensor_id="sensor-2"),
    ])
    yield client, Session
    client.close()
    engine.dispose()


def _evidence_at(Session, ts) -> dict:
    db = Session()
    try:
        eps = db.query(CryptoEndpoint).filter(CryptoEndpoint.scanned_at == ts).all()
        findings = derive_dashboard_finding_items(eps)
        return build_evidence_summary(eps, [f.model_dump() for f in findings])
    finally:
        db.close()


def _score(ev, profile, weights=None):
    return compute_readiness_score(ev, profile=profile, weights=weights)["score"]


def _four_surfaces(client, key, other_key):
    rows = {r["scan_id"]: r for r in client.get("/api/scans").json()}
    head = client.get("/api/scan/latest", params={"scan_id": key})
    assert head.status_code == 200, head.text
    compare = client.get("/api/compare", params={"a": key, "b": other_key})
    assert compare.status_code == 200, compare.text
    points = client.get("/api/trends/timeline").json()["sessions"]
    day = key[:10]
    matching = [p for p in points if p["session_ts"].startswith(day)]
    assert len(matching) == 1, points
    return {
        "history": rows[key],
        "headline": head.json()["score"],
        "compare": compare.json()["scan_a"],
        "timeline": matching[0],
    }


def _assert_cal(got, score, profile, recorded, note):
    assert got["score"] == score
    assert got["calibration_profile"] == profile
    assert got["calibration_recorded"] is recorded
    assert got["calibration_note"] == note


def test_surfaces_score_an_older_session_with_the_merge_in_force(two_runs_env):
    client, Session = two_runs_env
    ev = _evidence_at(Session, TS_SA)
    strict = _score(ev, "strict")
    # Non-vacuity (Pitfall 4): the two runs' calibrations give different scores.
    assert strict != _score(ev, "lenient", O_MERGE)
    for name, got in _four_surfaces(client, SA_KEY, SB_KEY).items():
        assert got["score"] == strict, name
        _assert_cal(got, strict, "strict", True, None)


def test_surfaces_session_after_newest_merge_is_balanced_with_note(two_runs_env):
    client, Session = two_runs_env
    ev = _evidence_at(Session, TS_SB)
    balanced = _score(ev, "balanced")
    assert balanced != _score(ev, "lenient", O_MERGE)
    for name, got in _four_surfaces(client, SB_KEY, SA_KEY).items():
        assert got["score"] == balanced, name
        _assert_cal(got, balanced, "balanced", False, NOT_RECORDED_BALANCED)


def test_parity_headline_history_and_compare_give_one_number(two_runs_env):
    client, _Session = two_runs_env
    for key, other in ((SA_KEY, SB_KEY), (SB_KEY, SA_KEY)):
        s = _four_surfaces(client, key, other)
        assert s["headline"]["score"] == s["history"]["score"] == s["compare"]["score"]
        assert s["headline"]["calibration_note"] == s["history"]["calibration_note"]
        assert s["history"]["calibration_note"] == s["compare"]["calibration_note"]
    # Compare side B is scored with its own session's merge too.
    sb = client.get("/api/compare", params={"a": SA_KEY, "b": SB_KEY}).json()["scan_b"]
    assert (sb["calibration_profile"], sb["calibration_recorded"]) == ("balanced", False)


def test_trend_report_matches_the_timeline_point(two_runs_env):
    client, Session = two_runs_env
    point = _four_surfaces(client, SA_KEY, SB_KEY)["timeline"]
    db = Session()
    try:
        report = compute_trend_report(
            TS_SA, None, db, findings_deriver=derive_dashboard_scoring_findings,
        )
        newer = compute_trend_report(
            TS_SB, TS_SA, db, findings_deriver=derive_dashboard_scoring_findings,
        )
    finally:
        db.close()
    assert report.calibration_profile == "strict"
    assert report.calibration_recorded is True
    assert report.current_score == point["score"]
    # The notifier path: the previous session keeps its own merge's calibration.
    assert newer.previous_calibration_profile == "strict"
    assert newer.previous_score == point["score"]
    assert newer.calibration_profile == "balanced"
    assert newer.calibration_recorded is False


def test_merge_latest_still_newest_run(two_runs_env):
    client, _Session = two_runs_env
    resp = client.get("/api/merge/latest")
    assert resp.status_code == 200, resp.text
    data = resp.json()["merge"]
    assert data["scan_id"] == M_LENIENT.isoformat()
    assert data["calibration_profile"] == "lenient"
    assert data["calibration_recorded"] is True


def test_surfaces_null_first_run_is_balanced_not_the_later_run(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "quirk.dashboard.api.routes.scan._resolve_output_dir", lambda: tmp_path
    )
    client, Session, engine = _make_client([
        _merge_run(M_LENIENT, None),
        _merge_run(datetime(2026, 12, 9, 11, 0), "strict"),
        _endpoint(TS_SA),
    ])
    try:
        ev = _evidence_at(Session, TS_SA)
        balanced = _score(ev, "balanced")
        assert balanced != _score(ev, "strict")
        hist = {r["scan_id"]: r for r in client.get("/api/scans").json()}[SA_KEY]
        head = client.get("/api/scan/latest", params={"scan_id": SA_KEY}).json()["score"]
        for got in (hist, head):
            _assert_cal(got, balanced, "balanced", False, NOT_RECORDED_BALANCED)
    finally:
        client.close()
        engine.dispose()


def test_surfaces_latest_bracket_takes_as_of_from_sensor_rows_only(monkeypatch, tmp_path):
    """The latest headline's 5-minute bracket around a sensor push can hold a
    local scan's rows (258 review-2 WR-01). The bracket is only taken when the
    newest row is a sensor row, so the local rows are earlier. A merge ran
    between the local scan and the push: as_of taken from the local row would
    select it, the newest-run rule would select lenient; the sensor row's
    time selects the strict merge that ran after the push."""
    monkeypatch.setattr(
        "quirk.dashboard.api.routes.scan._resolve_output_dir", lambda: tmp_path
    )
    t_sensor = datetime(2026, 12, 3, 10, 0, 0)
    t_local = t_sensor - timedelta(minutes=2)
    local_id = "2026-12-03T09:57:30.000001+00:00"
    client, Session, engine = _make_client([
        _merge_run(t_sensor - timedelta(minutes=1), "lenient"),
        _merge_run(t_sensor + timedelta(minutes=1), "strict"),
        _merge_run(datetime(2026, 12, 5, 11, 0), "lenient", O_MERGE),
        _endpoint(t_sensor),
        _endpoint(t_local, sensor_id=None, scan_run_id=local_id,
                  host="local.example.com"),
    ])
    try:
        db = Session()
        try:
            eps = db.query(CryptoEndpoint).all()
            findings = derive_dashboard_finding_items(eps)
            mixed_ev = build_evidence_summary(eps, [f.model_dump() for f in findings])
        finally:
            db.close()
        strict = _score(mixed_ev, "strict")
        assert strict not in {
            _score(mixed_ev, "lenient"), _score(mixed_ev, "lenient", O_MERGE),
            _score(mixed_ev, "balanced"),
        }
        head = client.get("/api/scan/latest").json()["score"]
        _assert_cal(head, strict, "strict", True, None)
    finally:
        client.close()
        engine.dispose()
