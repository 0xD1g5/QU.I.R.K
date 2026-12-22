"""Phase 264 SENSOR-11 (D-10..D-12): the latest sensor push is the latest scan.

An accepted push records when its scan happened (``SensorPush.scanned_at``),
and "the latest push" for a sensor is chosen by that scan time, so an older
air-gap ``.qpush`` imported late (or a late HTTPS push) never replaces a newer
one in the merge. Receipt time breaks ties and orders pre-264 rows, which have
no scan time.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import sessionmaker

from tests.conftest import make_isolated_memory_engine


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _sid() -> str:
    return str(uuid.uuid4())


def _seed(session_factory, sensor_id: str) -> str:
    """Enroll sensor_id with one token, as production enrol does; return the raw token."""
    from quirk.models import Sensor, SensorToken

    raw_token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    db = session_factory()
    try:
        db.add(Sensor(
            sensor_id=sensor_id,
            segment="seg-a",
            engagement=None,
            enrolled_at=now,
            last_push_at=None,
            expected_cadence_minutes=1440,
            sensor_version="5.4.0",
        ))
        db.add(SensorToken(
            sensor_id=sensor_id,
            token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
            created_at=now,
            revoked_at=None,
        ))
        db.commit()
    finally:
        db.close()
    return raw_token


def _wire(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _envelope(sensor_id: str, pushed_at: str, finding_times=(), hosts=(),
              schema_version: str = "1.2.0") -> dict:
    """A push envelope; one TLS finding per (host, scan time) pair."""
    findings = []
    for host, when in zip(hosts, finding_times):
        finding = {"host": host, "port": 443, "tls_version": "TLSv1.2"}
        if when is not None:
            finding["scanned_at"] = _wire(when)
        findings.append(finding)
    return {
        "payload_id": str(uuid.uuid4()),
        "pushed_at": pushed_at,
        "schema_version": schema_version,
        "sensor_version": "5.4.0",
        "sensor_id": sensor_id,
        "segment": "seg-a",
        "findings": findings,
    }


def _memory_factory():
    return sessionmaker(make_isolated_memory_engine(), autoflush=False,
                        autocommit=False, expire_on_commit=False)


def _ingest(factory, envelope: dict) -> None:
    """Ingest through the shared path both transports use, push check skipped."""
    from quirk.cli.console_cmd import SKIP_PUSH_CHECK_FOR_TESTS, _ingest_envelope

    db = factory()
    try:
        _ingest_envelope(envelope, "config.yaml", skip_replay_window=True, db=db,
                         push_body=SKIP_PUSH_CHECK_FOR_TESTS)
        db.commit()
    finally:
        db.close()


def _push(factory, payload_id: str):
    from quirk.models import Sensor, SensorPush

    db = factory()
    try:
        row = db.query(SensorPush).filter(SensorPush.payload_id == payload_id).one()
        sensor = db.query(Sensor).filter(Sensor.sensor_id == row.sensor_id).one()
        return row.scanned_at, row.received_at, sensor.last_push_at
    finally:
        db.close()


# ---------------------------------------------------------------------------
# D-10: scan time recorded at ingest
# ---------------------------------------------------------------------------


def test_ingest_sets_scanned_at_to_max_finding_time():
    factory = _memory_factory()
    sid = _sid()
    _seed(factory, sid)
    t0 = datetime(2026, 12, 1, 10, 0, 0)
    env = _envelope(sid, "2026-12-01T12:00:00Z",
                    finding_times=(t0, t0 + timedelta(minutes=5)),
                    hosts=("a.example", "b.example"))
    before = datetime.now(timezone.utc).replace(tzinfo=None)
    _ingest(factory, env)
    scanned_at, received_at, last_push_at = _push(factory, env["payload_id"])
    assert scanned_at == datetime(2026, 12, 1, 10, 5, 0)
    # D-11: receipt time and last_push_at stay the ingest time.
    assert received_at >= before
    assert last_push_at == received_at


def test_ingest_zero_findings_uses_pushed_at():
    factory = _memory_factory()
    sid = _sid()
    _seed(factory, sid)
    env = _envelope(sid, "2026-12-01T09:30:00Z")
    before = datetime.now(timezone.utc).replace(tzinfo=None)
    _ingest(factory, env)
    scanned_at, received_at, last_push_at = _push(factory, env["payload_id"])
    assert scanned_at == datetime(2026, 12, 1, 9, 30, 0)
    assert received_at >= before
    assert last_push_at == received_at


def test_ingest_no_times_leaves_null():
    factory = _memory_factory()
    sid = _sid()
    _seed(factory, sid)
    env = _envelope(sid, "not-a-time", finding_times=(None,), hosts=("a.example",))
    before = datetime.now(timezone.utc).replace(tzinfo=None)
    _ingest(factory, env)  # accepted, not refused
    scanned_at, received_at, last_push_at = _push(factory, env["payload_id"])
    assert scanned_at is None
    assert received_at >= before
    assert last_push_at == received_at
