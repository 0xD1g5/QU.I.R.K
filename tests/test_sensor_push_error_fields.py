"""Phase 248 plan 01 (SENSOR-07 / SENSOR-08): N1 error fields survive the push.

Why this guard exists: until 5.30.0 the sensor push wire was two hand-written
projections (``sensor_cmd._endpoint_to_dict`` and ``console_cmd._ingest_envelope``)
that carried 17 of ~52 ``CryptoEndpoint`` columns. ``scan_error``,
``scan_error_category``, ``service_detail`` and ``sslyze_fallback`` were dropped,
so an error-only KAFKA-TLS row arrived on the console as an ordinary assessable
row: ``assessable_endpoint_count`` 2 and ``probe_error`` ``{0, 0.0}`` where the
sensor itself computed 1 and ``{1, 0.5}``.

Every assertion here reads a persisted DB row or an ``_assemble_union`` row,
never the envelope dict (D-02): stopping at ``PushEnvelope`` is a vacuous pass
(see test_sensor_spki_roundtrip.py).
"""
from __future__ import annotations
from quirk.cli.console_cmd import SKIP_PUSH_CHECK_FOR_TESTS

import json
import uuid
from datetime import datetime, timezone

from quirk.cli.console_cmd import _ingest_envelope
from quirk.cli.sensor_cmd import _build_envelope, _endpoint_to_dict
from quirk.db import get_session, init_db
from quirk.intelligence.evidence import build_evidence_summary
from quirk.merge.scan import _assemble_union, _default_report_deriver
from quirk.models import CryptoEndpoint, Sensor

SERVICE_DETAIL = "adcs-unreachable|base=CN=Acme\\, Inc."  # contains a backslash (D-12)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def _seed_sensor(db_path: str, sensor_id: str, segment: str = "dmz") -> None:
    with get_session(db_path) as session:
        session.add(
            Sensor(
                sensor_id=sensor_id,
                segment=segment,
                enrolled_at=_now(),
                expected_cadence_minutes=60,
            )
        )
        session.commit()


def _make_envelope(sensor_id: str, findings: list, segment: str = "dmz") -> dict:
    return {
        "payload_id": str(uuid.uuid4()),
        "pushed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_version": "1.1.0",
        "sensor_version": "5.30.1",
        "sensor_id": sensor_id,
        "segment": segment,
        "findings": findings,
    }


def _query_endpoint(db_path: str, host: str, port: int) -> CryptoEndpoint:
    with get_session(db_path) as session:
        row = session.query(CryptoEndpoint).filter_by(host=host, port=port).one()
        session.expunge(row)
        return row


def _setup(tmp_path, monkeypatch, name: str):
    db_path = str(tmp_path / f"{name}.db")
    init_db(db_path)
    sensor_id = str(uuid.uuid4())
    _seed_sensor(db_path, sensor_id)
    monkeypatch.setattr("quirk.dashboard.api.deps._default_db_path", lambda: db_path)
    return db_path, sensor_id


def _fleet_rows() -> list[CryptoEndpoint]:
    now = _now()
    return [
        CryptoEndpoint(
            host="good.example", port=443, protocol="TLS", scanned_at=now,
            tls_version="TLSv1.3", cipher_suite="TLS_AES_256_GCM_SHA384",
            cert_pubkey_alg="EC", cert_pubkey_size=256,
        ),
        CryptoEndpoint(
            host="kafka.example", port=9093, protocol="KAFKA-TLS", scanned_at=now,
            scan_error="sslyze ServerScanResult raised",
            scan_error_category="scanner_error", sslyze_fallback="api_error",
        ),
    ]


def _push(sensor_id: str, eps: list[CryptoEndpoint]) -> None:
    findings = json.loads(json.dumps([_endpoint_to_dict(e) for e in eps]))
    _ingest_envelope(_make_envelope(sensor_id, findings), config_path="",
                     skip_replay_window=True, push_body=SKIP_PUSH_CHECK_FOR_TESTS)


def test_error_fields_round_trip_to_console_db(tmp_path, monkeypatch) -> None:
    db_path, sensor_id = _setup(tmp_path, monkeypatch, "n1_roundtrip")
    ep = CryptoEndpoint(
        host="n1.example", port=9093, protocol="KAFKA-TLS", scanned_at=_now(),
        scan_error="sslyze raised", scan_error_category="scanner_error",
        service_detail=SERVICE_DETAIL, sslyze_fallback="api_error",
    )
    _push(sensor_id, [ep])

    row = _query_endpoint(db_path, "n1.example", 9093)
    assert row.scan_error == "sslyze raised"
    assert row.scan_error_category == "scanner_error"
    assert row.service_detail == SERVICE_DETAIL
    assert row.sslyze_fallback == "api_error"

    with get_session(db_path) as session:
        union = [u for u in _assemble_union(session) if u.host == "n1.example"]
    assert len(union) == 1
    assert union[0].scan_error_category == "scanner_error"
    assert union[0].service_detail == SERVICE_DETAIL
    assert union[0].sslyze_fallback == "api_error"
    assert union[0].scan_error == "sslyze raised"


def test_fleet_counts_error_only_row_as_error(tmp_path, monkeypatch) -> None:
    db_path, sensor_id = _setup(tmp_path, monkeypatch, "n1_fleet")
    local = _fleet_rows()
    sensor_ev = build_evidence_summary(local, _default_report_deriver(local))
    _push(sensor_id, _fleet_rows())
    with get_session(db_path) as session:
        union = _assemble_union(session)
        console_ev = build_evidence_summary(union, _default_report_deriver(union))

    assert console_ev["assessable_endpoint_count"] == sensor_ev["assessable_endpoint_count"]
    assert console_ev["assessable_endpoint_count"] == 1
    assert console_ev["probe_error"] == sensor_ev["probe_error"]
    assert console_ev["probe_error"] == {"count": 1, "rate": 0.5}


def test_old_sensor_without_new_keys_still_ingests(tmp_path, monkeypatch) -> None:
    db_path, sensor_id = _setup(tmp_path, monkeypatch, "n1_old")
    legacy = {
        "host": "old.example", "port": 443, "protocol": "TLS",
        "scanned_at": "2026-01-01T00:00:00Z", "tls_version": "TLSv1.2",
        "cipher_suite": "ECDHE-RSA-AES128-GCM-SHA256", "cert_subject": "CN=old",
        "cert_issuer": "CN=ca", "cert_sans": "old.example",
        "cert_sig_alg": "sha256WithRSAEncryption", "cert_pubkey_alg": "RSA",
        "cert_pubkey_size": 2048, "cert_spki_fingerprint": None,
        "cert_not_before": None, "cert_not_after": None,
        "sensor_id": sensor_id, "segment": "dmz",
    }
    env = _make_envelope(sensor_id, [legacy])
    env["schema_version"] = "1.0.0"
    _ingest_envelope(env, config_path="", skip_replay_window=True, push_body=SKIP_PUSH_CHECK_FOR_TESTS)

    row = _query_endpoint(db_path, "old.example", 443)
    assert row.scan_error is None
    assert row.scan_error_category is None
    assert row.service_detail is None
    assert row.sslyze_fallback is None
    assert row.sni_used is False


def test_forged_console_assigned_keys_ignored(tmp_path, monkeypatch) -> None:
    db_path, sensor_id = _setup(tmp_path, monkeypatch, "n1_forged")
    ep = CryptoEndpoint(host="forge.example", port=443, protocol="TLS", scanned_at=_now())
    finding = json.loads(json.dumps(_endpoint_to_dict(ep)))
    finding.update({"scan_run_id": "forged", "id": 999999, "push_payload_id": "forged"})
    env = _make_envelope(sensor_id, [finding])
    _ingest_envelope(env, config_path="", skip_replay_window=True, push_body=SKIP_PUSH_CHECK_FOR_TESTS)

    row = _query_endpoint(db_path, "forge.example", 443)
    assert row.scan_run_id is None
    assert row.id != 999999
    assert row.push_payload_id == env["payload_id"]


def test_envelope_schema_version_is_1_2_0() -> None:
    """Phase 258 A-04: 1.1.0 (Phase 248, error fields) -> 1.2.0 (coverage-skip
    ADVISORY rows are pushed, D-06). Older envelopes are still accepted."""
    cfg = {"sensor_version": "5.30.1", "sensor_id": "s", "segment": "dmz"}
    assert _build_envelope(cfg, [])["schema_version"] == "1.2.0"
