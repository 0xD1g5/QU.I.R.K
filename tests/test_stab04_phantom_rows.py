"""STAB-04 regression tests, inverted by Phase 258 D-06 / A-04.

History: STAB-04 made _read_scan_endpoints drop ADVISORY sentinel rows whose
scan_error_category is a coverage-skip category, so a sensor's missing-extra or
skipped-connector rows never reached the console. Since SCORE-15 those rows move
neither the score nor any subscore, so dropping them only hid the skip: a merged
view showed a skipped surface as clean. Phase 258 D-06 pushes every row (envelope
schema_version 1.2.0); A-04 keeps them out of the merged endpoint_count instead.

These tests now assert the opposite of the original drop: the coverage-skip
ADVISORY rows ARE returned, alongside the normal rows (NULL-category rows
included, T-115-04), and the console stores the envelope's schema_version so an
older sensor reads "not reported" rather than "no skips".
"""
from __future__ import annotations
from quirk.cli.console_cmd import SKIP_PUSH_CHECK_FOR_TESTS

import pytest
from datetime import datetime, timezone


def test_read_scan_endpoints_includes_missing_extra_advisory(tmp_path):
    """258 D-06 (inverts STAB-04): _read_scan_endpoints returns the
    missing_extra ADVISORY sentinel so the console can show the skip, and still
    includes rows whose scan_error_category is NULL (normal finding rows).
    """
    from sqlalchemy.orm import sessionmaker

    from quirk.db import init_db
    from quirk.models import CryptoEndpoint
    from quirk.cli.sensor_cmd import _read_scan_endpoints

    db_path = str(tmp_path / "scan.db")
    engine = init_db(db_path)
    Session = sessionmaker(bind=engine)

    with Session() as db:
        # Advisory sentinel row (258 D-06: pushed)
        db.add(CryptoEndpoint(
            host="email_scanner",
            port=0,
            protocol="ADVISORY",
            scan_error_category="missing_extra",
            scanned_at=None,
        ))
        # Normal finding row with NULL scan_error_category (should be INCLUDED)
        db.add(CryptoEndpoint(
            host="10.0.0.1",
            port=443,
            protocol="tls",
            scan_error_category=None,
            scanned_at=datetime.now(timezone.utc).replace(tzinfo=None),
        ))
        db.commit()

    rows = _read_scan_endpoints(db_path)

    # Advisory row pushed (258 D-06)
    advisory_rows = [r for r in rows if r.scan_error_category == "missing_extra"]
    assert [(r.host, r.protocol) for r in advisory_rows] == [("email_scanner", "ADVISORY")], (
        "258 D-06: the missing_extra advisory must ride the push envelope"
    )

    # Normal row with NULL scan_error_category included (SQL 3VL: != does NOT match NULL)
    real_rows = [r for r in rows if r.host == "10.0.0.1"]
    assert len(real_rows) == 1, (
        "Normal finding row with NULL scan_error_category must be INCLUDED (IS NULL clause required)"
    )


def test_skip_rows_reach_merged_union_but_never_endpoint_count(tmp_path, monkeypatch):
    """258 D-06 / A-04 (replaces STAB-04 D-05 test_no_phantom_rows_in_merged_output):
    the advisory sentinels ride the push into the merged union, so the merged
    view can list them, but merge_scan's endpoint_count counts only the real
    endpoint. The sentinels are disclosure rows, not endpoints.
    """
    import json
    import uuid

    from sqlalchemy.orm import sessionmaker

    from quirk.cli.console_cmd import _ingest_envelope
    from quirk.cli.sensor_cmd import _build_envelope, _read_scan_endpoints
    from quirk.db import get_session, init_db
    from quirk.merge.scan import _assemble_union, merge_scan
    from quirk.models import CryptoEndpoint, MergeRun, Sensor

    db_path = str(tmp_path / "scan.db")
    engine = init_db(db_path)
    Session = sessionmaker(bind=engine)

    with Session() as db:
        # Two advisory sentinels (email_scanner and broker_scanner pattern)
        for scanner_name in ("email_scanner", "broker_scanner"):
            db.add(CryptoEndpoint(
                host=scanner_name,
                port=0,
                protocol="ADVISORY",
                scan_error="optional extra [motion] not installed",
                scan_error_category="missing_extra",
                scanned_at=None,
            ))
        # One real endpoint
        db.add(CryptoEndpoint(
            host="192.168.1.100",
            port=22,
            protocol="ssh",
            scan_error_category=None,
            scanned_at=datetime.now(timezone.utc).replace(tzinfo=None),
        ))
        db.commit()

    endpoints = _read_scan_endpoints(db_path)
    assert sorted(e.host for e in endpoints) == [
        "192.168.1.100", "broker_scanner", "email_scanner",
    ]

    console_db = str(tmp_path / "console.db")
    init_db(console_db)
    sensor_id = str(uuid.uuid4())
    with get_session(console_db) as session:
        session.add(Sensor(
            sensor_id=sensor_id, segment="dmz",
            enrolled_at=datetime.now(timezone.utc).replace(tzinfo=None),
            expected_cadence_minutes=60,
        ))
        session.commit()
    monkeypatch.setattr("quirk.dashboard.api.deps._default_db_path", lambda: console_db)

    envelope = _build_envelope(
        {"sensor_id": sensor_id, "segment": "dmz", "sensor_version": "5.32.0"},
        endpoints,
    )
    envelope = json.loads(json.dumps(envelope))
    _ingest_envelope(envelope, config_path="", skip_replay_window=True, push_body=SKIP_PUSH_CHECK_FOR_TESTS)

    with get_session(console_db) as session:
        union_hosts = sorted(u.host for u in _assemble_union(session))
    assert union_hosts == ["192.168.1.100", "broker_scanner", "email_scanner"]

    with get_session(console_db) as session:
        result = merge_scan(session)
        run = session.query(MergeRun).order_by(MergeRun.id.desc()).first()
        assert result["endpoint_count"] == 1
        assert run.endpoint_count == 1


def test_read_scan_endpoints_includes_missing_binary_advisory(tmp_path):
    """258 D-06 (inverts 235.1 D-06's filter): missing_binary advisory rows are
    pushed like missing_extra; real SOURCE rows and NULL-category rows stay."""
    from sqlalchemy.orm import sessionmaker

    from quirk.cli.sensor_cmd import _read_scan_endpoints
    from quirk.db import init_db
    from quirk.models import CryptoEndpoint

    db_path = str(tmp_path / "scan.db")
    engine = init_db(db_path)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with sessionmaker(bind=engine)() as db:
        db.add(CryptoEndpoint(
            host="source_scanner", port=0, protocol="ADVISORY",
            scan_error="semgrep is not installed (QRK-INSTALL-008)",
            scan_error_category="missing_binary", scanned_at=None,
        ))
        db.add(CryptoEndpoint(
            host="repo/app.py", port=0, protocol="SOURCE",
            scan_error_category=None, scanned_at=now,
        ))
        db.commit()

    hosts = {r.host for r in _read_scan_endpoints(db_path)}
    assert hosts == {"source_scanner", "repo/app.py"}


@pytest.mark.parametrize("category", sorted(
    __import__("quirk.scanner.target_outcome", fromlist=["x"]).COVERAGE_SKIP_ADVISORY_CATEGORIES
))
def test_read_scan_endpoints_includes_coverage_skip_advisory(tmp_path, category):
    """258 D-06 (inverts 235.3 D-07's filter): every coverage-skip advisory row
    enters the push envelope; NULL-category rows stay (T-115-04)."""
    from sqlalchemy.orm import sessionmaker

    from quirk.cli.sensor_cmd import _read_scan_endpoints
    from quirk.db import init_db
    from quirk.models import CryptoEndpoint

    db_path = str(tmp_path / "scan.db")
    engine = init_db(db_path)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with sessionmaker(bind=engine)() as db:
        db.add(CryptoEndpoint(
            host="jwt_scanner", port=0, protocol="ADVISORY",
            scan_error="1 of 1 targets skipped",
            scan_error_category=category, scanned_at=None,
        ))
        db.add(CryptoEndpoint(
            host="repo/app.py", port=0, protocol="SOURCE",
            scan_error_category=None, scanned_at=now,
        ))
        db.commit()

    hosts = {r.host for r in _read_scan_endpoints(db_path)}
    assert hosts == {"jwt_scanner", "repo/app.py"}


def test_read_scan_endpoints_pushes_coverage_skip_advisories(tmp_path):
    """258 D-06 (inverts Phase 247 D-21's drop): the ADVISORY sentinels carrying
    coverage-skip categories are pushed so a skipped surface reads as skipped,
    not clean, on the merged view. Per-target invalid_input / scanner_error rows
    and degraded REST_FUZZ missing_extra rows are pushed as before."""
    from sqlalchemy.orm import sessionmaker

    from quirk.cli.sensor_cmd import _read_scan_endpoints
    from quirk.db import init_db
    from quirk.models import CryptoEndpoint

    db_path = str(tmp_path / "scan.db")
    engine = init_db(db_path)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with sessionmaker(bind=engine)() as db:
        for host, cat in (
            ("source_scanner", "invalid_input"),
            ("broker_scanner", "scanner_error"),
            ("jwt_scanner", "missing_extra"),
        ):
            db.add(CryptoEndpoint(
                host=host, port=0, protocol="ADVISORY", scan_error="x",
                scan_error_category=cat, scanned_at=None,
            ))
        db.add(CryptoEndpoint(
            host="krbtgt@EXAMPLE", port=88, protocol="KERBEROS", scan_error="x",
            scan_error_category="invalid_input", scanned_at=now,
        ))
        db.add(CryptoEndpoint(
            host="kafka.example", port=9093, protocol="KAFKA-TLS", scan_error="x",
            scan_error_category="scanner_error", scanned_at=now,
        ))
        db.add(CryptoEndpoint(
            host="api.example", port=443, protocol="REST_FUZZ", scan_error="x",
            scan_error_category="missing_extra", scanned_at=now,
        ))
        db.add(CryptoEndpoint(
            host="10.0.0.1", port=443, protocol="tls",
            scan_error_category=None, scanned_at=now,
        ))
        db.commit()

    hosts = {r.host for r in _read_scan_endpoints(db_path)}
    assert hosts == {
        "source_scanner", "broker_scanner", "jwt_scanner",
        "krbtgt@EXAMPLE", "kafka.example", "api.example", "10.0.0.1",
    }


def _seed_console(tmp_path, monkeypatch):
    import uuid

    from quirk.db import get_session, init_db
    from quirk.models import Sensor

    db_path = str(tmp_path / "console.db")
    init_db(db_path)
    sensor_id = str(uuid.uuid4())
    with get_session(db_path) as session:
        session.add(Sensor(
            sensor_id=sensor_id, segment="dmz",
            enrolled_at=datetime.now(timezone.utc).replace(tzinfo=None),
            expected_cadence_minutes=60,
        ))
        session.commit()
    monkeypatch.setattr("quirk.dashboard.api.deps._default_db_path", lambda: db_path)
    return db_path, sensor_id


@pytest.mark.parametrize("version", ["1.2.0", "1.1.0", None])
def test_ingest_persists_envelope_schema_version(tmp_path, monkeypatch, version):
    """258 A-04: the console stores the envelope's schema_version on the
    SensorPush row; a 1.1.0 envelope and one without the key are still accepted
    (stored as-is / NULL), never rejected."""
    import uuid

    from quirk.cli.console_cmd import _ingest_envelope
    from quirk.db import get_session
    from quirk.models import SensorPush

    db_path, sensor_id = _seed_console(tmp_path, monkeypatch)
    payload_id = str(uuid.uuid4())
    envelope = {
        "payload_id": payload_id,
        "pushed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sensor_version": "5.30.1",
        "sensor_id": sensor_id,
        "segment": "dmz",
        "findings": [],
    }
    if version is not None:
        envelope["schema_version"] = version
    _ingest_envelope(envelope, config_path="", skip_replay_window=True, push_body=SKIP_PUSH_CHECK_FOR_TESTS)

    with get_session(db_path) as session:
        push = session.query(SensorPush).filter_by(payload_id=payload_id).one()
        assert push.schema_version == version
