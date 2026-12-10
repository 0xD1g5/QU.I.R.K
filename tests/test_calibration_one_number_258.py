"""Phase 258 ROADMAP success criterion 1: one scan has one score on every surface.

Criterion 1 (CAL-01, CAL-02, CAL-03): a scan run under a non-default profile
plus ``calibration_overrides`` shows the same score on the headline, Trends,
Compare, the merged view, and the notification. Before 258 each surface chose
its own calibration (newest intelligence file, ScanJob.calibration, balanced,
or nothing), so one scan could show several numbers.

Fixture: scan S is scored under strict + overrides O. Its calibration is
recorded through the real record path, the two calls ``run_scan.main`` makes
(``calibration_from_cfg(cfg)`` on a config loaded from YAML, then
``record_scan_calibration``). An older scan P is recorded balanced, so Trends
has a previous session. Key discipline (258-07 lesson): every scan_run_id here
differs from its endpoints' scanned_at, so a lookup keyed on the session
timestamp finds no calibration row and fails instead of passing by
coincidence.

The expected number is computed directly from S's rows (dashboard scoring
deriver + ``compute_readiness_score(strict, O)``) and is asserted different
from balanced and from strict-without-O (non-vacuity).

What each assertion maps to:

* ``/api/trends`` current score with S as the current session, and the score
  the scheduled-scan notification dispatcher evaluates (D-02, D-05). D-05: no
  merged-view notification path exists and this phase adds none, so the
  criterion's "notification" leg is the scheduled-scan path.
* After a NEWER balanced scan B and a newer intelligence file (lenient decoy)
  appear: ``/api/scan/latest?scan_id=S``, the ``/api/scans`` entry for S, the
  ``/api/compare`` side for S, and the ``/api/trends/timeline`` point for S
  (D-02, D-03: the scan's own record, never the newest file or scan).
* Merged view (D-04, D-06): the same rows, including a db coverage-skip
  ADVISORY row, are pushed by one sensor through the real envelope path and
  merged by ``quirk sensor merge`` with the console config set to strict + O.
  ``MergeRun.score`` and ``/api/merge/latest``'s overall score equal the same
  number; the skip row is listed in ``coverage_skips``, kept out of
  ``endpoint_count``, and scoring without it gives the same number.
"""
from __future__ import annotations
from quirk.cli.console_cmd import SKIP_PUSH_CHECK_FOR_TESTS

import argparse
import json
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
import yaml

from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.scoring import compute_readiness_score
from quirk.models import CryptoEndpoint, MergeRun, Sensor

O = {"identity_expired_ratio": 40.0, "agility_rsa_only_penalty": 20.0}

RUN_P = "2026-11-20T08:00:01.120000+00:00"
SCANNED_P = datetime(2026, 11, 20, 8, 6, 44, 310000)
RUN_S = "2026-12-01T09:58:03.412907+00:00"
SCANNED_S = datetime(2026, 12, 1, 10, 4, 17, 250000)
RUN_B = "2026-12-03T07:12:40.009113+00:00"
SCANNED_B = datetime(2026, 12, 3, 7, 19, 5, 600000)

SKIP_HOST = "db_scanner"

_MINIMAL_RAW = {
    "assessment": {
        "name": "test",
        "data_classification": "internal",
        "report_owner": "tester",
        "timezone": "UTC",
    },
    "scan": {"timeout_seconds": 5, "concurrency": 200, "ports_tls": [443]},
    "targets": {"fqdns": [], "cidrs": [], "include_ips": [], "exclude_ips": []},
    "output": {"directory": "/tmp/quirk-test", "db_path": "/tmp/quirk-test.db"},
}


def _config_raw(profile, overrides):
    raw = json.loads(json.dumps(_MINIMAL_RAW))
    intel = {"profile": profile}
    if overrides is not None:
        intel["calibration_overrides"] = overrides
    raw["intelligence"] = intel
    return raw


def _rows(scan_run_id, scanned_at, *, skip=False):
    """An expired RSA-only certificate (moves identity_ and agility_, both
    scaled by the profile and named in O), plus optionally a db coverage-skip
    ADVISORY sentinel row."""
    rows = [dict(
        host="dashboard.example.com", port=443, protocol="TLS", severity="INFO",
        scan_error=None, tls_blocker_reason=None, service_detail="",
        cert_pubkey_alg="RSA", cert_not_after=datetime(2026, 1, 1),
        cert_subject="CN=dashboard.example.com", cert_issuer="CN=Some CA",
        tls_version="TLSv1.3", cipher_suite="TLS_AES_256_GCM_SHA384",
        tls_supported_versions="TLSv1.3",
        scan_run_id=scan_run_id, scanned_at=scanned_at,
    )]
    if skip:
        rows.append(dict(
            host=SKIP_HOST, port=0, protocol="ADVISORY",
            scan_error="1 of 1 targets skipped: connection refused",
            scan_error_category="targets_unreachable",
            scan_run_id=scan_run_id, scanned_at=None,
        ))
    return rows


def _record(db, scan_run_id, profile, overrides):
    """run_scan.main's record path: config -> calibration_from_cfg -> row."""
    from quirk.config import config_from_dict
    from quirk.intelligence.calibration import calibration_from_cfg, record_scan_calibration

    cfg = config_from_dict(_config_raw(profile, overrides))
    cal_profile, cal_overrides = calibration_from_cfg(cfg)
    record_scan_calibration(db, scan_run_id, cal_profile, cal_overrides)


def _score(rows, profile, weights=None):
    ev = build_evidence_summary(rows, derive_dashboard_scoring_findings(rows))
    return compute_readiness_score(ev, profile=profile, weights=weights)["score"]


def _client(db_path):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db

    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app, headers={"X-Quirk-Request": "1"}), engine


@pytest.fixture
def world(tmp_path, monkeypatch):
    from quirk.db import get_session, init_db

    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)  # ./config.yaml cannot leak in
    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)
    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(tmp_path / "absent.yaml"))

    db_path = str(tmp_path / "console.db")
    init_db(db_path)
    with get_session(db_path) as db:
        for kw in _rows(RUN_P, SCANNED_P):
            db.add(CryptoEndpoint(**kw))
        for kw in _rows(RUN_S, SCANNED_S, skip=True):
            db.add(CryptoEndpoint(**kw))
        _record(db, RUN_P, "balanced", None)
        _record(db, RUN_S, "strict", O)

    # A newest intelligence file under a third profile: pre-258 surfaces read
    # it; none may now.
    decoy = tmp_path / "intelligence-decoy.json"
    decoy.write_text(json.dumps({"calibration": {"profile": "lenient"}}), encoding="utf-8")
    monkeypatch.setattr("quirk.validate._latest_intelligence", lambda _d: decoy)
    monkeypatch.setattr("quirk.dashboard.api.routes.scan._resolve_output_dir", lambda: tmp_path)

    client, engine = _client(db_path)
    s_rows = [CryptoEndpoint(**kw) for kw in _rows(RUN_S, SCANNED_S, skip=True)]
    expected = _score(s_rows, "strict", O)
    yield SimpleNamespace(
        tmp_path=tmp_path, db_path=db_path, client=client, s_rows=s_rows,
        expected=expected, monkeypatch=monkeypatch,
    )
    client.close()
    engine.dispose()


def _dispatcher_score(db_path, monkeypatch):
    from quirk.db import get_session
    from quirk.notify import dispatcher
    from quirk.notify.config import NotifyCfg

    monkeypatch.setattr(dispatcher, "load_admin_notifications_config", lambda db: NotifyCfg())
    seen = []

    def _capture(report, threshold=5):
        seen.append(report)
        return False  # stop before any channel or delivery row

    monkeypatch.setattr(dispatcher, "should_notify", _capture)
    with get_session(db_path) as db:
        dispatcher.dispatch_notifications(
            SimpleNamespace(status="completed", scan_id=None), None, db,
        )
    assert len(seen) == 1
    return seen[0].current_score


def test_fixture_is_not_vacuous(world):
    assert world.expected is not None
    assert world.expected != _score(world.s_rows, "balanced")
    assert world.expected != _score(world.s_rows, "strict")
    assert world.expected != _score(world.s_rows, "lenient")
    # Keys really differ: a timestamp-keyed calibration lookup cannot hit.
    for run, scanned in ((RUN_P, SCANNED_P), (RUN_S, SCANNED_S), (RUN_B, SCANNED_B)):
        assert scanned.isoformat() != run
    # The skip row does not move the number (SCORE-15), so the merged leg
    # below cannot pass by dropping it.
    no_skip = [ep for ep in world.s_rows if ep.protocol != "ADVISORY"]
    assert _score(no_skip, "strict", O) == world.expected


def test_one_scan_one_number_on_every_scan_surface(world):
    client, expected = world.client, world.expected
    got = {}

    # S is the current session: Trends and the scheduled notification.
    trends = client.get("/api/trends")
    assert trends.status_code == 200, trends.text
    got["/api/trends current"] = trends.json()["current_score"]
    got["scheduled notification"] = _dispatcher_score(world.db_path, world.monkeypatch)

    # A newer balanced scan B appears (the decoy intelligence file is newer
    # still). Every read of S must keep S's own number.
    from quirk.db import get_session

    with get_session(world.db_path) as db:
        for kw in _rows(RUN_B, SCANNED_B):
            db.add(CryptoEndpoint(**kw))
        _record(db, RUN_B, "balanced", None)

    latest = client.get("/api/scan/latest").json()["score"]
    assert latest["calibration_profile"] == "balanced"  # the newest is B, not S

    headline = client.get("/api/scan/latest", params={"scan_id": RUN_S})
    assert headline.status_code == 200, headline.text
    got["/api/scan/latest?scan_id=S"] = headline.json()["score"]["score"]

    rows = {r["scan_id"]: r for r in client.get("/api/scans").json()}
    got["/api/scans entry"] = rows[RUN_S]["score"]

    cmp = client.get("/api/compare", params={"a": RUN_B, "b": RUN_S})
    assert cmp.status_code == 200, cmp.text
    got["/api/compare side"] = cmp.json()["scan_b"]["score"]
    # The other side keeps B's own (balanced) number: never one profile for both.
    b_rows = [CryptoEndpoint(**kw) for kw in _rows(RUN_B, SCANNED_B)]
    assert cmp.json()["scan_a"]["score"] == _score(b_rows, "balanced")

    timeline = client.get("/api/trends/timeline")
    assert timeline.status_code == 200, timeline.text
    # Located by S's session timestamp (scanned_at), not by its calibration,
    # so a mis-calibrated point fails on the number below.
    points = [
        p for p in timeline.json()["sessions"]
        if datetime.fromisoformat(p["session_ts"]).replace(tzinfo=None) == SCANNED_S
    ]
    assert len(points) == 1, timeline.json()
    got["/api/trends/timeline point"] = points[0]["score"]

    assert got == {k: expected for k in got}, (expected, got)
    assert headline.json()["score"]["calibration_profile"] == "strict"
    assert headline.json()["score"]["calibration_recorded"] is True
    assert points[0]["calibration_profile"] == "strict"


@pytest.fixture
def merged(world):
    """The same rows pushed by one sensor, merged under the console's strict + O."""
    from quirk.cli.console_cmd import _ingest_envelope
    from quirk.cli.sensor_cmd import _build_envelope, _cmd_merge, _read_scan_endpoints
    from quirk.db import get_session, init_db

    tmp_path, mp = world.tmp_path, world.monkeypatch
    cfg = tmp_path / "console-config.yaml"
    cfg.write_text(yaml.safe_dump(_config_raw("strict", O)), encoding="utf-8")
    mp.setenv("QUIRK_CONFIG_PATH", str(cfg))

    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    sensor_db = str(tmp_path / "sensor-scan.db")
    init_db(sensor_db)
    with get_session(sensor_db) as s:
        for kw in _rows(RUN_S, SCANNED_S, skip=True):
            s.add(CryptoEndpoint(**kw))

    console_db = str(tmp_path / "merge-console.db")
    init_db(console_db)
    sensor_id = "sensor-" + uuid.uuid4().hex[:8]
    with get_session(console_db) as s:
        s.add(Sensor(sensor_id=sensor_id, segment="dmz-east", enrolled_at=now,
                     expected_cadence_minutes=60))
    mp.setattr("quirk.dashboard.api.deps._default_db_path", lambda: console_db)

    envelope = _build_envelope(
        {"sensor_id": sensor_id, "segment": "dmz-east", "sensor_version": "5.32.0"},
        _read_scan_endpoints(sensor_db),
    )
    _ingest_envelope(json.loads(json.dumps(envelope)), config_path="",
                     skip_replay_window=True, push_body=SKIP_PUSH_CHECK_FOR_TESTS)
    with pytest.raises(SystemExit) as exc:
        _cmd_merge(argparse.Namespace(db=console_db, stale_days=30))
    assert exc.value.code == 0

    with get_session(console_db) as s:
        run = s.query(MergeRun).order_by(MergeRun.merged_at.desc()).first()
        s.expunge(run)
    client, engine = _client(console_db)
    yield SimpleNamespace(run=run, client=client, sensor_id=sensor_id)
    client.close()
    engine.dispose()


def test_merged_view_shows_the_same_number(world, merged):
    expected = world.expected
    run = merged.run
    assert (run.calibration_profile, json.loads(run.calibration_overrides_json)) == ("strict", O)

    body = merged.client.get("/api/merge/latest").json()["merge"]
    got = {"MergeRun.score": run.score, "/api/merge/latest overall": body["score"]}
    assert got == {k: expected for k in got}, (expected, got)
    assert body["calibration_profile"] == "strict"
    assert body["calibration_recorded"] is True

    # The pushed coverage-skip row is listed, is not an endpoint, and (checked
    # in test_fixture_is_not_vacuous) does not change the number.
    hosts = [s.get("host") for s in body["coverage_skips"]]
    assert hosts == [SKIP_HOST], body["coverage_skips"]
    assert body["coverage_skips"][0]["sensor_id"] == merged.sensor_id
    assert run.endpoint_count == 1
