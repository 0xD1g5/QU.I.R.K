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


def test_ingest_future_scan_time_is_capped_at_receipt():
    """A sensor clock running ahead must not pin its push as "latest"."""
    factory = _memory_factory()
    sid = _sid()
    _seed(factory, sid)
    future = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=30)
    env = _envelope(sid, _wire(future), finding_times=(future,),
                    hosts=("a.example",))
    _ingest(factory, env)
    scanned_at, received_at, _ = _push(factory, env["payload_id"])
    assert scanned_at == received_at


def test_ingest_future_finding_times_are_capped_at_receipt():
    """Each endpoint row of a future-dated push is capped too, so the push
    cannot pose as the dashboard's latest scan."""
    from quirk.models import CryptoEndpoint

    factory = _memory_factory()
    sid = _sid()
    _seed(factory, sid)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    past = datetime(2026, 12, 1, 10, 0, 0)
    env = _envelope(sid, _wire(now + timedelta(days=30)),
                    finding_times=(now + timedelta(days=30), past),
                    hosts=("a.example", "b.example"))
    _ingest(factory, env)
    _, received_at, _ = _push(factory, env["payload_id"])
    db = factory()
    try:
        rows = {r.host: r.scanned_at for r in db.query(CryptoEndpoint).all()}
    finally:
        db.close()
    assert rows == {"a.example": received_at, "b.example": past}


def test_future_dated_push_does_not_outrank_a_later_real_scan():
    from quirk.merge.scan import latest_push_per_sensor

    factory = _memory_factory()
    sid = _sid()
    _seed(factory, sid)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    skewed = _envelope(sid, _wire(now + timedelta(days=30)),
                       finding_times=(now + timedelta(days=30),),
                       hosts=("a.example",))
    _ingest(factory, skewed)
    later = now + timedelta(seconds=5)
    real = _envelope(sid, _wire(later), finding_times=(later,),
                     hosts=("b.example",))
    _ingest(factory, real)
    db = factory()
    try:
        latest = latest_push_per_sensor(db)
    finally:
        db.close()
    assert latest[sid].payload_id == real["payload_id"]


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


# ---------------------------------------------------------------------------
# D-11 / D-12: "latest push" is the latest scan, on both transports
# ---------------------------------------------------------------------------


def _compress(envelope: dict) -> bytes:
    import zstandard

    raw = json.dumps(envelope, ensure_ascii=False).encode("utf-8")
    return zstandard.ZstdCompressor(level=3).compress(raw)


def _import_file(tmp_path, raw_token: str, envelope: dict) -> int:
    """Write a current-version .qpush for envelope and run import-results on it."""
    from tests.test_secg03_regression import _header, _import, _tag, _write

    body = _compress(envelope)
    return _import(_write(tmp_path, body, _header(body, _tag(raw_token, body))))


def _file_factory():
    from quirk.dashboard.api.deps import _default_db_path
    from quirk.db import init_db

    return sessionmaker(init_db(_default_db_path()))


def _union_hosts(factory, sensor_id: str) -> list:
    from quirk.merge.scan import _assemble_union

    db = factory()
    try:
        return sorted(e.host for e in _assemble_union(db) if e.sensor_id == sensor_id)
    finally:
        db.close()


def _without_skip_reporting(factory) -> list:
    from quirk.dashboard.api.routes.merge import _sensors_without_skip_reporting

    db = factory()
    try:
        return _sensors_without_skip_reporting(db)
    finally:
        db.close()


def test_airgap_reverse_order_import_newer_scan_wins(tmp_path):
    factory = _file_factory()
    sid = _sid()
    raw_token = _seed(factory, sid)
    older = datetime(2026, 12, 1, 10, 0, 0)
    newer = datetime(2026, 12, 1, 11, 0, 0)
    push_a = _envelope(sid, _wire(older), finding_times=(older,),
                       hosts=("host-a",), schema_version="1.1.0")
    push_b = _envelope(sid, _wire(newer), finding_times=(newer,),
                       hosts=("host-b",), schema_version="1.2.0")

    assert _import_file(tmp_path, raw_token, push_b) == 0
    assert _import_file(tmp_path, raw_token, push_a) == 0  # older scan, imported late

    assert _union_hosts(factory, sid) == ["host-b"]
    assert sid not in _without_skip_reporting(factory)  # reads push B's 1.2.0


def test_https_reverse_order_newer_scan_wins(monkeypatch):
    from tests.test_secg03_regression import _http, _post, _tag

    client, factory = _http(monkeypatch)
    sid = _sid()
    raw_token = _seed(factory, sid)
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    pushed = _wire(now)  # inside the HTTPS replay window for both pushes
    push_a = _envelope(sid, pushed, finding_times=(now - timedelta(hours=2),),
                       hosts=("host-a",), schema_version="1.1.0")
    push_b = _envelope(sid, pushed, finding_times=(now - timedelta(hours=1),),
                       hosts=("host-b",), schema_version="1.2.0")

    for env in (push_b, push_a):  # the newer scan arrives first
        body = _compress(env)
        resp = _post(client, raw_token, body, _tag(raw_token, body))
        assert resp.status_code == 200, resp.text

    assert _union_hosts(factory, sid) == ["host-b"]
    assert sid not in _without_skip_reporting(factory)


def test_zero_finding_older_push_imported_late_is_not_latest(tmp_path):
    factory = _file_factory()
    sid = _sid()
    raw_token = _seed(factory, sid)
    newer = datetime(2026, 12, 1, 11, 0, 0)
    push_b = _envelope(sid, _wire(newer), finding_times=(newer,), hosts=("host-b",))
    empty_a = _envelope(sid, "2026-12-01T10:00:00Z")  # confirmed-empty, older

    assert _import_file(tmp_path, raw_token, push_b) == 0
    assert _import_file(tmp_path, raw_token, empty_a) == 0

    assert _union_hosts(factory, sid) == ["host-b"]


def test_scan_time_tie_later_receipt_wins():
    factory = _memory_factory()
    sid = _sid()
    _seed(factory, sid)
    same = datetime(2026, 12, 1, 10, 0, 0)
    first = _envelope(sid, _wire(same), finding_times=(same,), hosts=("first",))
    second = _envelope(sid, _wire(same), finding_times=(same,), hosts=("second",))
    _ingest(factory, first)
    _ingest(factory, second)

    assert _union_hosts(factory, sid) == ["second"]


def test_legacy_null_scanned_at_orders_by_received_at():
    """Pre-264 rows carry no scan time: the last received push wins, as before,
    even when its row id is lower."""
    from quirk.models import CryptoEndpoint, SensorPush

    factory = _memory_factory()
    sid = _sid()
    _seed(factory, sid)
    late, early = datetime(2026, 12, 1, 12, 0, 0), datetime(2026, 12, 1, 11, 0, 0)
    db = factory()
    try:
        db.add(SensorPush(payload_id="p-late", sensor_id=sid, received_at=late))
        db.flush()
        db.add(SensorPush(payload_id="p-early", sensor_id=sid, received_at=early))
        db.flush()
        for host, pid, when in (("late", "p-late", late), ("early", "p-early", early)):
            db.add(CryptoEndpoint(host=host, port=443, sensor_id=sid, segment="seg-a",
                                  push_payload_id=pid, scanned_at=when))
        db.commit()
    finally:
        db.close()

    assert _union_hosts(factory, sid) == ["late"]


# ---------------------------------------------------------------------------
# D-11 source-scan gate: no receipt-time "latest push" ordering in quirk/
# ---------------------------------------------------------------------------


def _receipt_time_order_by_sites(source: str, filename: str) -> list:
    """Line numbers of order_by(...) calls naming SensorPush.received_at."""
    import ast

    sites = []
    for node in ast.walk(ast.parse(source, filename=filename)):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "order_by"):
            continue
        for arg in list(node.args) + [k.value for k in node.keywords]:
            for sub in ast.walk(arg):
                if (isinstance(sub, ast.Attribute) and sub.attr == "received_at"
                        and isinstance(sub.value, ast.Name)
                        and sub.value.id == "SensorPush"):
                    sites.append(sub.lineno)
    return sites


def test_source_scan_no_received_at_in_order_by():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent / "quirk"
    files = sorted(root.rglob("*.py"))
    assert len(files) > 100  # the scan really walked the package
    found = []
    for path in files:
        source = path.read_text(encoding="utf-8-sig")
        for line in _receipt_time_order_by_sites(source, str(path)):
            found.append(f"{path.relative_to(root.parent)}:{line}")
    assert found == [], (
        "latest-push selection must go through quirk.merge.scan."
        f"latest_push_per_sensor, not order_by(SensorPush.received_at): {found}"
    )


def test_source_scan_mutation_is_red():
    mutated = (
        "def latest(db):\n"
        "    return (db.query(SensorPush.sensor_id, SensorPush.payload_id)\n"
        "            .order_by(SensorPush.sensor_id, SensorPush.received_at)\n"
        "            .all())\n"
    )
    assert _receipt_time_order_by_sites(mutated, "<mutation>") == [3]
    desc_form = "q.order_by(SensorPush.received_at.desc())\n"
    assert _receipt_time_order_by_sites(desc_form, "<mutation>") == [1]
