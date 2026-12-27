"""FIND-12 (Phase 229 D-08..D-11): sessions are identified by scan run.

The notifier used to key sessions on millisecond strftime strings, which split
one scan into several "sessions" and then failed the exact-scanned_at lookup, so
both sides loaded zero endpoints and the drift trigger never fired.
"""
from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timedelta

import pytest
from sqlalchemy.orm import sessionmaker

from quirk.db import init_db
from quirk.intelligence.trends import (
    _fetch_session_endpoints,
    compute_trend_report,
    list_session_timestamps,
)
from quirk.models import CryptoEndpoint
from quirk.notify.dispatcher import _find_two_sessions, should_notify


@pytest.fixture()
def db(tmp_path):
    engine = init_db(str(tmp_path / "notify_identity.db"))
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    engine.dispose()


def _ep(ts, run_id, host, severity="LOW"):
    return CryptoEndpoint(
        host=host, port=443, protocol="TLS", severity=severity,
        scanned_at=ts, scan_run_id=run_id,
    )


def _ep_deriver(endpoints):
    """237-01 re-seed: Trends now diffs DERIVED findings, not CryptoEndpoint.severity.
    These legacy fixtures encode a finding as an endpoint's severity, so this
    stub derives one finding per non-errored endpoint (title = its protocol) and
    carries ep.severity through. Real TLS derivation is covered by
    tests/test_trends_finding_delta.py."""
    return [
        {"host": ep.host, "port": ep.port, "protocol": ep.protocol,
         "title": f"{ep.protocol} finding", "severity": ep.severity}
        for ep in endpoints
        if ep.scan_error is None
    ]


DAY0 = datetime(2026, 10, 1, 12, 0, 0, 123456)
DAY1 = datetime(2026, 10, 2, 12, 0, 0, 654321)
DAY2 = datetime(2026, 10, 3, 12, 0, 0, 111111)


def test_probe_two_runs_microsecond_timestamps_fires(db):
    db.add(_ep(DAY0, "run-a", "a.example"))
    db.add(_ep(DAY1, "run-b", "b.example", "HIGH"))
    db.add(_ep(DAY1 + timedelta(milliseconds=3), "run-b", "c.example"))
    db.commit()

    current, previous = _find_two_sessions(db)
    assert current == DAY1
    assert previous == DAY0

    cur_eps = _fetch_session_endpoints(db, current)
    prev_eps = _fetch_session_endpoints(db, previous)
    assert len(cur_eps) == 2
    assert len(prev_eps) == 1
    assert {e.scan_run_id for e in cur_eps} != {e.scan_run_id for e in prev_eps}

    report = compute_trend_report(current, previous, db, findings_deriver=_ep_deriver)
    assert should_notify(report) is True


def test_three_runs_compare_two_newest_distinct(db):
    db.add(_ep(DAY0, "run-a", "a.example"))
    db.add(_ep(DAY1, "run-b", "b.example"))
    db.add(_ep(DAY2, "run-c", "c1.example"))
    db.add(_ep(DAY2 + timedelta(milliseconds=2), "run-c", "c2.example"))
    db.add(_ep(DAY2 + timedelta(milliseconds=9), "run-c", "c3.example"))
    db.commit()

    current, previous = _find_two_sessions(db)
    assert (current, previous) == (DAY2, DAY1)
    cur_runs = {e.scan_run_id for e in _fetch_session_endpoints(db, current)}
    prev_runs = {e.scan_run_id for e in _fetch_session_endpoints(db, previous)}
    assert cur_runs == {"run-c"}
    assert prev_runs == {"run-b"}


def test_legacy_null_run_rows_in_distinct_ms_stay_distinct(db):
    db.add(_ep(datetime(2026, 5, 10, 12, 0, 0, 100000), None, "x.example"))
    db.add(_ep(datetime(2026, 5, 10, 12, 0, 0, 200000), None, "y.example"))
    db.commit()
    current, previous = _find_two_sessions(db)
    assert current is not None and previous is not None
    assert current != previous


def test_legacy_sessions_fetch_disjoint_endpoint_sets(db):
    """229-REVIEW WR-04: rows at .000500 and .001200 sit in adjacent millisecond
    buckets. Each legacy session must fetch only its own bucket; a window of
    [target_ts, target_ts + 1ms) put `b` in both sessions."""
    base = datetime(2026, 5, 10, 12, 0, 0)
    db.add(_ep(base + timedelta(microseconds=500), None, "a.example"))
    db.add(_ep(base + timedelta(microseconds=1200), None, "b.example"))
    db.add(_ep(base + timedelta(microseconds=1900), None, "c.example"))
    db.commit()
    sessions = list_session_timestamps(db)
    assert len(sessions) == 2
    fetched = [sorted(e.host for e in _fetch_session_endpoints(db, ts)) for ts in sessions]
    assert fetched == [["b.example", "c.example"], ["a.example"]]


def test_legacy_null_run_rows_fetch_their_own_endpoints(db):
    """WR-06: the distinct-ms legacy case also has to load the right rows."""
    db.add(_ep(datetime(2026, 5, 10, 12, 0, 0, 100000), None, "x.example"))
    db.add(_ep(datetime(2026, 5, 10, 12, 0, 0, 200000), None, "y.example"))
    db.commit()
    current, previous = _find_two_sessions(db)
    assert [e.host for e in _fetch_session_endpoints(db, current)] == ["y.example"]
    assert [e.host for e in _fetch_session_endpoints(db, previous)] == ["x.example"]


def test_import_hygiene_no_fastapi_or_pydantic():
    code = (
        "import sys, quirk.intelligence.trends, quirk.notify.dispatcher; "
        "bad = [m for m in ('fastapi', 'pydantic') if m in sys.modules]; "
        "assert not bad, bad; print('import cost OK')"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True, text=True, timeout=120, close_fds=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "import cost OK" in result.stdout


# ---------------------------------------------------------------------------
# Phase 270 NOTIFY-11 (D-08/D-09): sensor pushes are never a notifier session
# ---------------------------------------------------------------------------


def _sensor_ep(ts, host="sensor.example", sensor_id="sensor-1", payload="p" * 64):
    return CryptoEndpoint(
        host=host, port=443, protocol="TLS", severity="LOW", scanned_at=ts,
        scan_run_id=None, sensor_id=sensor_id, push_payload_id=payload,
    )


def _two_runs(db):
    db.add(_ep(DAY0, "runA", "a.example"))
    db.add(_ep(DAY1, "runB", "b.example"))
    db.commit()


def test_sensor_push_between_scan_runs_is_not_a_session(db):
    _two_runs(db)
    db.add(_sensor_ep(DAY0 + timedelta(hours=12)))
    db.commit()
    assert _find_two_sessions(db) == (DAY1, DAY0)


def test_sensor_push_after_newest_scan_run_is_not_current(db):
    _two_runs(db)
    db.add(_sensor_ep(DAY2))
    db.commit()
    assert _find_two_sessions(db) == (DAY1, DAY0)


def test_empty_string_sensor_id_counts_as_sensor_origin(db):
    _two_runs(db)
    db.add(_sensor_ep(DAY2, sensor_id="", payload=None))
    db.commit()
    assert _find_two_sessions(db) == (DAY1, DAY0)


def test_legacy_null_run_local_rows_still_a_session_for_notifier(db):
    db.add(_ep(DAY0, None, "old.example"))
    db.add(_ep(DAY1, "runB", "b.example"))
    db.commit()
    assert list_session_timestamps(db, limit=10, scan_runs_only=True) == [DAY1, DAY0]
    assert _find_two_sessions(db) == (DAY1, DAY0)


def test_scan_runs_only_default_false_keeps_sensor_sessions(db):
    _two_runs(db)
    s_ts = DAY0 + timedelta(hours=12)
    db.add(_sensor_ep(s_ts))
    db.commit()
    assert s_ts in list_session_timestamps(db, limit=10)
    assert s_ts not in list_session_timestamps(db, limit=10, scan_runs_only=True)
