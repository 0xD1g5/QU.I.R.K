"""Phase 258 CAL-03 D-06 / A-04: merged evidence equals local evidence, skips included.

One scan's rows (two TLS endpoints plus a coverage-skip ADVISORY row for the
db connector) are scored locally, the way the local headline scores them
(build_evidence_summary over the scan's rows + compute_readiness_score), and
then pushed through the real sensor -> console path
(_read_scan_endpoints -> _build_envelope -> JSON -> _ingest_envelope ->
merge_scan). The merged side must agree on score, domains assessed, scan_error
count and probe_error count, carry the skip row in its union, list it in
/api/merge/latest ``coverage_skips``, and keep it out of ``endpoint_count``.

Distinct-key discipline (258-07 lesson): the two sensors have different ids,
segments and schema versions, and the skip row's host differs from every
sensor id and segment, so no lookup can pass by two keys happening to be equal.
"""
from __future__ import annotations
from quirk.cli.console_cmd import SKIP_PUSH_CHECK_FOR_TESTS

import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.scoring import compute_readiness_score
from quirk.models import CryptoEndpoint, MergeRun, Sensor

SKIP_HOST = "db_scanner"
SKIP_CATEGORY = "targets_unreachable"


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def _scan_rows(now: datetime) -> list[dict]:
    """One local scan: two TLS endpoints and a coverage-skip ADVISORY row."""
    return [
        dict(
            host="api.example", port=443, protocol="TLS", tls_version="TLSv1.2",
            cipher_suite="TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256",
            cert_pubkey_alg="RSA", cert_pubkey_size=2048,
            cert_sig_alg="sha256WithRSAEncryption", scanned_at=now,
        ),
        dict(
            host="legacy.example", port=8443, protocol="TLS", tls_version="TLSv1.0",
            cipher_suite="TLS_RSA_WITH_AES_128_CBC_SHA",
            cert_pubkey_alg="RSA", cert_pubkey_size=1024,
            cert_sig_alg="sha1WithRSAEncryption", scanned_at=now,
        ),
        dict(
            host=SKIP_HOST, port=0, protocol="ADVISORY",
            scan_error="1 of 1 targets skipped: connection refused",
            scan_error_category=SKIP_CATEGORY, scanned_at=None,
        ),
    ]


def _write_sensor_scan_db(path: str, now: datetime) -> None:
    from quirk.db import get_session, init_db

    init_db(path)
    with get_session(path) as s:
        for kw in _scan_rows(now):
            s.add(CryptoEndpoint(**kw))


def _score(rows, deriver):
    ev = build_evidence_summary(rows, deriver(rows))
    res = compute_readiness_score(ev, profile="balanced")
    return {
        "score": res["score"],
        "domains_assessed": res["domains_assessed"],
        "scan_error": ev["scan_error"]["count"],
        "probe_error": ev["probe_error"]["count"],
    }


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
    return TestClient(app, headers={"X-Quirk-Request": "1"})


@pytest.fixture
def world(tmp_path, monkeypatch):
    """Console DB with two enrolled sensors; S1 pushes the scan as a real 1.2.0
    envelope, S2's latest push is a 1.1.0 envelope with one TLS row."""
    from quirk.cli.console_cmd import _ingest_envelope
    from quirk.cli.sensor_cmd import _build_envelope, _read_scan_endpoints
    from quirk.db import get_session, init_db
    from quirk.merge.scan import _assemble_union, merge_scan

    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)
    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(tmp_path / "absent.yaml"))

    now = _now()
    sensor_db = str(tmp_path / "sensor-scan.db")
    _write_sensor_scan_db(sensor_db, now)

    console_db = str(tmp_path / "console.db")
    init_db(console_db)
    s1, s2 = "sensor-one-" + uuid.uuid4().hex[:8], "sensor-two-" + uuid.uuid4().hex[:8]
    with get_session(console_db) as s:
        s.add(Sensor(sensor_id=s1, segment="dmz-east", enrolled_at=now,
                     expected_cadence_minutes=60))
        s.add(Sensor(sensor_id=s2, segment="core-west", enrolled_at=now,
                     expected_cadence_minutes=60))
    monkeypatch.setattr("quirk.dashboard.api.deps._default_db_path", lambda: console_db)

    # S2: an older 1.2.0 push, then its LATEST push is 1.1.0 (an older sensor
    # build). Latest decides: S2 must read "not reported".
    for version in ("1.2.0", "1.1.0"):
        env = {
            "payload_id": str(uuid.uuid4()),
            "pushed_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "schema_version": version,
            "sensor_version": "5.30.1",
            "sensor_id": s2,
            "segment": "core-west",
            "findings": [{
                "host": "core.example", "port": 443, "protocol": "TLS",
                "tls_version": "TLSv1.3", "cipher_suite": "TLS_AES_256_GCM_SHA384",
                "scanned_at": now.strftime("%Y-%m-%dT%H:%M:%S"),
            }],
        }
        _ingest_envelope(env, config_path="", skip_replay_window=True, push_body=SKIP_PUSH_CHECK_FOR_TESTS)

    # S1: an older 1.1.0 push first, then the real 1.2.0 push of the scan.
    _ingest_envelope({
        "payload_id": str(uuid.uuid4()),
        "pushed_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_version": "1.1.0", "sensor_version": "5.30.1",
        "sensor_id": s1, "segment": "dmz-east", "findings": [],
    }, config_path="", skip_replay_window=True, push_body=SKIP_PUSH_CHECK_FOR_TESTS)
    envelope = _build_envelope(
        {"sensor_id": s1, "segment": "dmz-east", "sensor_version": "5.32.0"},
        _read_scan_endpoints(sensor_db),
    )
    _ingest_envelope(json.loads(json.dumps(envelope)), config_path="",
                     skip_replay_window=True, push_body=SKIP_PUSH_CHECK_FOR_TESTS)

    with get_session(console_db) as s:
        result = merge_scan(s)
        run_count = s.query(MergeRun).order_by(MergeRun.id.desc()).first().endpoint_count
    with get_session(console_db) as s:
        union = _assemble_union(s)
        for ep in union:
            s.expunge(ep)
    return dict(
        now=now, console_db=console_db, s1=s1, s2=s2, result=result,
        run_count=run_count, union=union, envelope=envelope,
    )


def test_merged_evidence_equals_local_evidence_with_skip_row(world):
    from quirk.engine.findings_evaluator import derive_report_findings

    local_rows = [CryptoEndpoint(**kw) for kw in _scan_rows(world["now"])]
    local = _score(local_rows, derive_report_findings)
    # Guard against a vacuous parity: the skip row must move probe_error and
    # nothing else, otherwise "equal" would not prove the row arrived.
    without_skip = _score(local_rows[:2], derive_report_findings)
    assert local["probe_error"] == without_skip["probe_error"] + 1
    assert local["score"] == without_skip["score"]  # SCORE-15

    s1_rows = [ep for ep in world["union"] if ep.sensor_id == world["s1"]]
    merged = _score(s1_rows, derive_report_findings)
    assert merged == local
    assert world["envelope"]["schema_version"] == "1.2.0"


def test_skip_row_in_union_and_out_of_endpoint_count(world):
    skips = [ep for ep in world["union"] if ep.protocol == "ADVISORY"]
    assert [(ep.host, ep.sensor_id, ep.segment, ep.scan_error_category) for ep in skips] == [
        (SKIP_HOST, world["s1"], "dmz-east", SKIP_CATEGORY),
    ]
    # S1: two TLS rows; S2: one TLS row from its latest push. The sentinel is not one.
    assert len(world["union"]) == 4
    assert world["result"]["endpoint_count"] == 3
    assert world["run_count"] == 3


def test_merged_view_lists_skips_and_unreporting_sensors(world):
    body = _client(world["console_db"]).get("/api/merge/latest").json()["merge"]
    assert body["coverage_skips"] == [{
        "sensor_id": world["s1"], "segment": "dmz-east",
        "host": SKIP_HOST, "category": SKIP_CATEGORY,
    }]
    assert body["sensors_without_skip_reporting"] == [world["s2"]]
    assert body["endpoint_count"] == 3


def test_push_without_schema_version_reads_not_reported(world):
    """A push with no schema_version (NULL) is still accepted and reads as not
    reporting skips; the sensor's later 1.2.0 push would clear it."""
    from quirk.cli.console_cmd import _ingest_envelope

    _ingest_envelope({
        "payload_id": str(uuid.uuid4()),
        "pushed_at": world["now"].strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sensor_version": "5.30.1",
        "sensor_id": world["s1"], "segment": "dmz-east", "findings": [],
    }, config_path="", skip_replay_window=True, push_body=SKIP_PUSH_CHECK_FOR_TESTS)
    body = _client(world["console_db"]).get("/api/merge/latest").json()["merge"]
    assert body["sensors_without_skip_reporting"] == sorted([world["s1"], world["s2"]])
    # S1's latest push is empty now, so its skip row left the union too.
    assert body["coverage_skips"] == []


def test_cbom_unchanged_by_skip_rows(world):
    from quirk.cbom.builder import build_cbom

    def components(rows):
        comps = build_cbom(rows).components
        assert len(comps) > 0
        return sorted((str(c.bom_ref), c.name) for c in comps)

    with_skip = world["union"]
    without_skip = [ep for ep in with_skip if ep.protocol != "ADVISORY"]
    assert len(with_skip) == len(without_skip) + 1
    assert components(with_skip) == components(without_skip)
