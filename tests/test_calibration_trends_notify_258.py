"""Phase 258 CAL-02 (D-02, D-03, D-05): Trends, the Trends timeline and the
scheduled-scan notification score each session with that session's own
recorded calibration.

Before 258 `compute_trend_report` and the `/api/trends/timeline` loop called
`compute_readiness_score(evidence)` with no calibration at all, so a scan run
under strict + overrides showed one score on the headline and another on
Trends and in the Slack/email/webhook drift alert.

Session rule (D-02): a session whose endpoints carry exactly one distinct
scan_run_id uses `resolve_scan_calibration(db, that id)`; zero or several
distinct ids (legacy timestamp sessions) score balanced with the D-03 note.

Key discipline (258-07 lesson): every keyed scan here has a scan_run_id that is
NOT its scanned_at. Calibration is looked up by the endpoints' scan_run_id; a
lookup keyed on the session timestamp would find no row and would fail these
tests instead of passing by coincidence.

Mutations (D-15), each must turn at least one test here red:
- M1: compute_trend_report ignores the resolver (scores balanced)
- M2: the timeline scores every session balanced
- M3: the previous session borrows the current session's calibration
"""
from __future__ import annotations

import subprocess
import sys
import uuid
from datetime import datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings
from quirk.intelligence.calibration import record_scan_calibration
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.scoring import compute_readiness_score
from quirk.intelligence.trends import compute_trend_report, list_session_timestamps
from quirk.models import Base, CryptoEndpoint

NOT_RECORDED_BALANCED = "Calibration not recorded for this scan; scored as balanced."

# strict + O differs from strict alone and from balanced (asserted below).
O_C = {"identity_expired_ratio": 40.0, "agility_rsa_only_penalty": 20.0}

# scan_run_id is the run's started_utc; scanned_at is when the row was written.
# They differ on purpose (258-07 lesson).
RUN_P = "2026-11-20T08:00:01.120000+00:00"
SCANNED_P = datetime(2026, 11, 20, 8, 6, 44, 310000)
RUN_C = "2026-12-01T09:58:03.412907+00:00"
SCANNED_C = datetime(2026, 12, 1, 10, 4, 17, 250000)
# Legacy session: no scan_run_id at all (pre-column rows).
SCANNED_L = datetime(2026, 11, 10, 7, 0, 0, 500000)


def _endpoint(scan_run_id, scanned_at, host="dashboard.example.com") -> CryptoEndpoint:
    """An expired RSA-only certificate: moves identity_ and agility_ weights,
    both multiplied by the calibration profile."""
    return CryptoEndpoint(
        host=host,
        port=443,
        protocol="TLS",
        severity="INFO",
        scan_error=None,
        tls_blocker_reason=None,
        service_detail="",
        cert_pubkey_alg="RSA",
        cert_not_after=datetime(2026, 1, 1),
        cert_subject=f"CN={host}",
        cert_issuer="CN=Some CA",
        tls_version="TLSv1.3",
        cipher_suite="TLS_AES_256_GCM_SHA384",
        tls_supported_versions="TLSv1.3",
        scan_run_id=scan_run_id,
        scanned_at=scanned_at,
    )


@pytest.fixture()
def Session():
    engine = create_engine(
        f"sqlite:///file:cal258t_{uuid.uuid4().hex}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = factory()
    db.add(_endpoint(None, SCANNED_L))
    db.add(_endpoint(RUN_P, SCANNED_P))
    db.add(_endpoint(RUN_C, SCANNED_C))
    # Previous session P is recorded balanced; current C is strict + O.
    record_scan_calibration(db, RUN_P, "balanced", None)
    record_scan_calibration(db, RUN_C, "strict", O_C)
    db.commit()
    db.close()
    yield factory
    engine.dispose()


def _evidence(Session, *, run_id=None, scanned_at=None) -> dict:
    db = Session()
    try:
        q = db.query(CryptoEndpoint)
        if run_id is not None:
            q = q.filter(CryptoEndpoint.scan_run_id == run_id)
        else:
            q = q.filter(CryptoEndpoint.scanned_at == scanned_at)
        eps = q.all()
        return build_evidence_summary(eps, derive_dashboard_scoring_findings(eps))
    finally:
        db.close()


def _score(ev, profile, weights=None):
    return compute_readiness_score(ev, profile=profile, weights=weights)["score"]


def _report(Session):
    db = Session()
    try:
        sessions = list_session_timestamps(db, limit=10, complete_only=True)
        return compute_trend_report(
            sessions[0], sessions[1], db,
            findings_deriver=derive_dashboard_scoring_findings,
        )
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Task 1: compute_trend_report and the scheduled notification
# ---------------------------------------------------------------------------


def test_fixture_is_not_vacuous(Session):
    ev = _evidence(Session, run_id=RUN_C)
    strict_o = _score(ev, "strict", O_C)
    assert strict_o != _score(ev, "strict")
    assert strict_o != _score(ev, "balanced")
    # The keys really differ, so a session-timestamp lookup cannot hit the row.
    db = Session()
    try:
        sessions = list_session_timestamps(db, limit=10, complete_only=True)
    finally:
        db.close()
    assert sessions[:2] == [SCANNED_C, SCANNED_P]
    assert SCANNED_C.isoformat() != RUN_C and SCANNED_P.isoformat() != RUN_P


def test_trend_report_scores_each_session_with_its_own_calibration(Session):
    report = _report(Session)
    ev_c = _evidence(Session, run_id=RUN_C)
    ev_p = _evidence(Session, run_id=RUN_P)
    assert report.current_score == _score(ev_c, "strict", O_C)
    assert report.previous_score == _score(ev_p, "balanced")
    # M3 guard: P scored under C's calibration would be a different number.
    assert report.previous_score != _score(ev_p, "strict", O_C)
    assert report.calibration_note is None


def test_legacy_session_scores_balanced_with_the_note(Session):
    db = Session()
    try:
        report = compute_trend_report(
            SCANNED_L, None, db, findings_deriver=derive_dashboard_scoring_findings,
        )
    finally:
        db.close()
    ev_l = _evidence(Session, scanned_at=SCANNED_L)
    assert report.current_score == _score(ev_l, "balanced")
    assert report.calibration_note == NOT_RECORDED_BALANCED


def test_session_calibration_rule(Session):
    from quirk.intelligence.trends import _session_calibration

    db = Session()
    try:
        c_eps = db.query(CryptoEndpoint).filter(CryptoEndpoint.scan_run_id == RUN_C).all()
        p_eps = db.query(CryptoEndpoint).filter(CryptoEndpoint.scan_run_id == RUN_P).all()
        l_eps = db.query(CryptoEndpoint).filter(CryptoEndpoint.scan_run_id.is_(None)).all()
        assert _session_calibration(db, c_eps) == ("strict", O_C, True)
        assert _session_calibration(db, p_eps) == ("balanced", None, True)
        # Two distinct run ids in one session: never pick one of them.
        assert _session_calibration(db, c_eps + p_eps) == ("balanced", None, False)
        assert _session_calibration(db, l_eps) == ("balanced", None, False)
        assert _session_calibration(db, []) == ("balanced", None, False)
    finally:
        db.close()


def test_scheduled_notification_evaluates_the_calibrated_score(Session, monkeypatch):
    from quirk.notify import dispatcher
    from quirk.notify.config import NotifyCfg

    monkeypatch.setattr(dispatcher, "load_admin_notifications_config", lambda db: NotifyCfg())
    seen = []

    def _capture(report, threshold=5):
        seen.append(report)
        return False  # stop before any channel or delivery row

    monkeypatch.setattr(dispatcher, "should_notify", _capture)
    db = Session()
    try:
        dispatcher.dispatch_notifications(
            SimpleNamespace(status="completed", scan_id=None), None, db,
        )
    finally:
        db.close()
    assert len(seen) == 1
    ev_c = _evidence(Session, run_id=RUN_C)
    ev_p = _evidence(Session, run_id=RUN_P)
    assert seen[0].current_score == _score(ev_c, "strict", O_C)
    assert seen[0].previous_score == _score(ev_p, "balanced")


def test_dispatcher_import_stays_free_of_fastapi_and_pydantic():
    code = (
        "import sys; import quirk.notify.dispatcher; "
        "bad = [m for m in ('fastapi', 'pydantic') if m in sys.modules]; "
        "print(','.join(bad))"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == ""


# ---------------------------------------------------------------------------
# Task 2: /api/trends and /api/trends/timeline
# ---------------------------------------------------------------------------


@pytest.fixture()
def client(Session):
    from fastapi.testclient import TestClient

    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db

    def _override_get_db():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    c = TestClient(app, headers={"X-Quirk-Request": "1"})
    yield c
    c.close()


def test_api_trends_returns_the_calibrated_current_score(Session, client):
    resp = client.get("/api/trends")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["current_score"] == _score(_evidence(Session, run_id=RUN_C), "strict", O_C)
    assert data["previous_score"] == _score(_evidence(Session, run_id=RUN_P), "balanced")
    assert data["calibration_note"] is None


def test_timeline_points_carry_each_sessions_calibration(Session, client):
    resp = client.get("/api/trends/timeline")
    assert resp.status_code == 200, resp.text
    points = resp.json()["sessions"]
    assert len(points) == 3
    cur, prev, legacy = points  # newest first
    assert cur["score"] == _score(_evidence(Session, run_id=RUN_C), "strict", O_C)
    assert cur["calibration_profile"] == "strict"
    assert cur["calibration_recorded"] is True
    assert cur["calibration_note"] is None
    assert prev["score"] == _score(_evidence(Session, run_id=RUN_P), "balanced")
    assert prev["calibration_recorded"] is True
    assert legacy["score"] == _score(_evidence(Session, scanned_at=SCANNED_L), "balanced")
    assert legacy["calibration_profile"] == "balanced"
    assert legacy["calibration_recorded"] is False
    assert legacy["calibration_note"] == NOT_RECORDED_BALANCED


def test_api_trends_carries_the_note_for_an_unrecorded_current_scan(Session, client):
    from quirk.models import ScanCalibration

    db = Session()
    try:
        db.query(ScanCalibration).filter(ScanCalibration.scan_run_id == RUN_C).delete()
        db.commit()
    finally:
        db.close()
    data = client.get("/api/trends").json()
    assert data["current_score"] == _score(_evidence(Session, run_id=RUN_C), "balanced")
    assert data["calibration_note"] == NOT_RECORDED_BALANCED


# ---------------------------------------------------------------------------
# 258 review WR-05: Trends names the calibration of both sessions, and a delta
# or a scheduled notification across two calibrations says so.
# ---------------------------------------------------------------------------

CHANGE_NOTE = (
    "Scored under different calibrations (balanced -> strict + overrides); "
    "the score delta is not a like-for-like posture change."
)


def test_trend_report_names_both_calibrations_and_the_change(Session):
    report = _report(Session)
    assert report.calibration_profile == "strict"
    assert report.calibration_recorded is True
    assert report.previous_calibration_profile == "balanced"
    assert report.calibration_changed is True
    assert report.calibration_change_note == CHANGE_NOTE


def test_same_calibration_on_both_sessions_is_not_flagged(Session):
    db = Session()
    try:
        record_scan_calibration(db, RUN_P, "strict", O_C)
        db.commit()
    finally:
        db.close()
    report = _report(Session)
    assert report.previous_calibration_profile == "strict"
    assert report.calibration_changed is False
    assert report.calibration_change_note is None


def test_single_session_report_carries_the_recorded_calibration(Session):
    db = Session()
    try:
        report = compute_trend_report(
            SCANNED_C, None, db, findings_deriver=derive_dashboard_scoring_findings,
        )
    finally:
        db.close()
    assert (report.calibration_profile, report.calibration_recorded) == ("strict", True)
    assert report.calibration_changed is False


def test_api_trends_carries_profile_recorded_and_the_change_note(Session, client):
    data = client.get("/api/trends").json()
    assert data["calibration_profile"] == "strict"
    assert data["calibration_recorded"] is True
    assert data["previous_calibration_profile"] == "balanced"
    assert data["calibration_changed"] is True
    assert data["calibration_change_note"] == CHANGE_NOTE


LIKE_FOR_LIKE_LINE = "Like-for-like delta (both scans under the current calibration): -12"


def _regression_report(**kw):
    from quirk.intelligence.trends import TrendReport

    base = dict(
        current_session_ts=SCANNED_C, previous_session_ts=SCANNED_P,
        current_score=60, previous_score=80, score_delta=-20,
        new_high=0, new_medium=0, new_low=0,
        resolved_high=0, resolved_medium=0, resolved_low=0,
        scan_errors_new_count=0, scan_errors_resolved_count=0,
    )
    base.update(kw)
    return TrendReport(**base)


def test_score_trigger_uses_the_like_for_like_delta_across_calibrations():
    """258 review-2 WR-02: across a calibration change the score trigger tests
    the like-for-like delta (previous re-scored under the current calibration),
    never the raw per-scan delta, and never suppresses."""
    from quirk.notify.dispatcher import should_notify

    assert should_notify(_regression_report(), threshold=5) is True
    # Calibration-only drop: the raw delta is -20, like-for-like is 0.
    cal_only = _regression_report(
        calibration_changed=True, calibration_change_note=CHANGE_NOTE,
        like_for_like_score_delta=0,
    )
    assert should_notify(cal_only, threshold=5) is False
    # A real drop the raw delta hides (+2 raw, -20 like-for-like) fires.
    real = _regression_report(
        score_delta=2, calibration_changed=True, calibration_change_note=CHANGE_NOTE,
        like_for_like_score_delta=-20,
    )
    assert should_notify(real, threshold=5) is True
    # No like-for-like delta available: the raw delta still decides (never
    # a silent suppression).
    assert should_notify(_regression_report(calibration_changed=True), threshold=5) is True
    # A new HIGH finding still fires.
    assert should_notify(
        _regression_report(calibration_changed=True, new_high=1, like_for_like_score_delta=0),
        threshold=5,
    ) is True


def _degrading_session_factory():
    """P: four TLS 1.3-only hosts, recorded balanced (as a scheduled scan
    stored before 258 resolves). C: the same hosts now also accept TLS 1.1,
    recorded lenient. The posture really dropped (no new HIGH finding), and
    the calibration changed too: lenient softens the raw delta to -2 while the
    like-for-like delta is -4."""
    engine = create_engine(
        f"sqlite:///file:cal258d_{uuid.uuid4().hex}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = factory()
    for i in range(4):
        for run, ts, versions in (
            (RUN_P, SCANNED_P, "TLSv1.3"),
            (RUN_C, SCANNED_C, "TLSv1.1,TLSv1.2,TLSv1.3"),
        ):
            ep = _endpoint(run, ts, host=f"h{i}.example.com")
            ep.cert_not_after = datetime(2030, 1, 1)
            ep.tls_supported_versions = versions
            db.add(ep)
    record_scan_calibration(db, RUN_P, "balanced", None)
    record_scan_calibration(db, RUN_C, "lenient", None)
    db.commit()
    db.close()
    return engine, factory


def test_real_drop_across_a_calibration_change_still_alerts(caplog):
    from quirk.notify.dispatcher import should_notify

    engine, factory = _degrading_session_factory()
    try:
        report = _report(factory)
        like_prev = _score(_evidence(factory, run_id=RUN_P), "lenient")
        assert report.calibration_changed is True
        assert report.new_high == 0 and report.scan_errors_new_count == 0
        assert report.like_for_like_score_delta == report.current_score - like_prev
        # The raw per-scan delta stays inside the threshold; the like-for-like
        # one does not. Pre-fix the trigger was suppressed outright.
        threshold = 3
        assert report.score_delta >= -threshold
        assert report.like_for_like_score_delta < -threshold
        # 258 review-3 IN-03: logged at WARNING, so a server at the default
        # WARNING level records the change the docs say it records.
        with caplog.at_level("WARNING", logger="quirk.notify.dispatcher"):
            assert should_notify(report, threshold=threshold) is True
        assert any(
            "different calibrations" in r.getMessage() and r.levelname == "WARNING"
            for r in caplog.records
        ), caplog.text
    finally:
        engine.dispose()


def test_calibration_only_change_does_not_alert_on_score(Session):
    from quirk.notify.dispatcher import should_notify

    report = _report(Session)
    assert report.calibration_changed is True
    # Same endpoint both sides: the raw delta is the calibration alone.
    assert report.score_delta != 0
    assert report.like_for_like_score_delta == 0
    assert should_notify(report, threshold=0) is False


def test_like_for_like_delta_equals_the_raw_delta_without_a_change(Session):
    db = Session()
    try:
        record_scan_calibration(db, RUN_P, "strict", O_C)
        db.commit()
    finally:
        db.close()
    report = _report(Session)
    assert report.calibration_changed is False
    assert report.like_for_like_score_delta == report.score_delta


def test_webhook_payload_flags_a_calibration_change():
    from quirk.notify.payload import to_integration_payload

    payload = to_integration_payload(_regression_report(
        score_delta=2, calibration_changed=True, like_for_like_score_delta=-20,
    ))
    assert payload["calibration_changed"] is True
    assert payload["like_for_like_score_delta"] == -20
    plain = to_integration_payload(_regression_report())
    assert plain["calibration_changed"] is False


def test_like_for_like_delta_is_emitted_under_one_rule_on_every_channel():
    """258 review-3 IN-02: Slack/email (DriftSummary) and the webhook carry
    like_for_like_score_delta under one rule: only across a calibration
    change. Without a change TrendReport sets it equal to score_delta, and the
    webhook used to copy it, so a consumer could not tell a re-scored delta
    from a plain one."""
    from quirk.notify.payload import build_drift_summary, to_integration_payload

    unchanged = _regression_report(like_for_like_score_delta=-20)
    changed = _regression_report(calibration_changed=True, like_for_like_score_delta=-7)
    assert to_integration_payload(unchanged)["like_for_like_score_delta"] is None
    assert build_drift_summary(unchanged, scan_id="x").like_for_like_score_delta is None
    assert to_integration_payload(changed)["like_for_like_score_delta"] == -7
    assert build_drift_summary(changed, scan_id="x").like_for_like_score_delta == -7


def test_notification_text_discloses_the_calibration_change():
    from quirk.notify.channels.slack import _format_slack_text
    from quirk.notify.payload import build_drift_summary

    report = _regression_report(
        new_high=1, calibration_changed=True, calibration_change_note=CHANGE_NOTE,
        like_for_like_score_delta=-12,
    )
    summary = build_drift_summary(report, scan_id="x")
    assert summary.calibration_change_note == CHANGE_NOTE
    assert CHANGE_NOTE in _format_slack_text(summary)
    assert LIKE_FOR_LIKE_LINE in _format_slack_text(summary)

    sent = {}
    import quirk.notify.channels.email as email_mod
    from quirk.notify import dispatcher

    orig = email_mod.send_email
    email_mod.send_email = lambda cfg, subject, body: sent.update(body=body)
    try:
        dispatcher._channel_send_email(None, summary)
    finally:
        email_mod.send_email = orig
    assert CHANGE_NOTE in sent["body"]
    assert LIKE_FOR_LIKE_LINE in sent["body"]
