"""Phase 248 plan 02 (SENSOR-08, D-04c, D-13): full-column push round trip.

Every pushed ``CryptoEndpoint`` column is set to a sentinel, pushed through the
sensor serializer, ingested by the console and read back from the persisted DB
row and from the ``_assemble_union`` row. Assertions read DB rows, never the
envelope dict: stopping at ``PushEnvelope`` is a vacuous pass (see
test_sensor_spki_roundtrip.py). The column set is derived from the model at run
time so a new column is covered automatically. VERBATIM columns carry a
backslash and a non-ASCII character (D-12). Type-guard tests (D-13) pin that
wrong-typed finding values decode to None and never raise at ingest.
"""
from __future__ import annotations
from quirk.cli.console_cmd import SKIP_PUSH_CHECK_FOR_TESTS

import hashlib
import json
import secrets
import uuid
from argparse import Namespace
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import Boolean, DateTime, Integer

from quirk.cli.console_cmd import _cmd_import_results, _ingest_envelope
from quirk.cli.sensor_cmd import (
    _build_compressed_payload,
    _build_envelope,
    _endpoint_to_dict,
    _sign,
)
from quirk.db import get_session, init_db
from quirk.merge.scan import _assemble_union
from quirk.models import CryptoEndpoint, Sensor, SensorToken

try:
    from quirk.sensor_wire import ENVELOPE_AUTHORITATIVE, PUSHED_COLUMNS, VERBATIM_COLUMNS
except ImportError:  # pre-fix tree (RED evidence run): derive from the model
    _ASSIGNED = {"id", "push_payload_id", "scan_run_id"}
    PUSHED_COLUMNS = tuple(
        c for c in CryptoEndpoint.__table__.columns if c.name not in _ASSIGNED
    )
    ENVELOPE_AUTHORITATIVE = frozenset({"sensor_id", "segment"})
    VERBATIM_COLUMNS = frozenset(
        {c.name for c in PUSHED_COLUMNS if c.name.endswith("_json")}
        | {"cert_subject", "cert_issuer", "service_detail"}
    )

DATA_COLUMNS = [c for c in PUSHED_COLUMNS if c.name not in ENVELOPE_AUTHORITATIVE]

PROTOCOLS = [
    "TLS", "SSH", "KAFKA-TLS", "SMTP-STARTTLS", "CONTAINER", "SOURCE", "JWT",
    "CLOUD", "KERBEROS", "SAML", "DNSSEC", "SMIME", "CODESIGN", "ADCS", "GCS",
    "DAT", "EMAIL", "BROKER", "CLOSED",
]

_JSON_SENTINEL = '{"path": "C:\\\\x", "name": "Z\u00fcrich"}'
_DN_SENTINEL = "CN=Acme\\, Z\u00fcrich"


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def _sentinels(protocol: str, chain_verified: bool = True) -> dict:
    base = _now()
    out: dict = {}
    for i, col in enumerate(DATA_COLUMNS):
        t = col.type
        if col.name == "protocol":
            out[col.name] = protocol
        elif col.name == "host":
            out[col.name] = f"{protocol.lower()}.sentinel.example"
        elif col.name == "chain_verified":
            out[col.name] = chain_verified
        elif isinstance(t, DateTime):
            out[col.name] = base - timedelta(days=i + 1)
        elif isinstance(t, Boolean):
            out[col.name] = True
        elif isinstance(t, Integer):
            out[col.name] = 1000 + i
        elif col.name in VERBATIM_COLUMNS:
            if col.name.endswith("_json"):
                out[col.name] = _JSON_SENTINEL
            elif col.name == "service_detail":
                out[col.name] = "adcs|base=CN=Acme\\, Z\u00fcrich"
            else:
                out[col.name] = _DN_SENTINEL + f" {col.name}"
        else:
            out[col.name] = f"sentinel-{col.name}-{i}"
    return out


def _seed_sensor(db_path: str, sensor_id: str, segment: str = "dmz") -> None:
    with get_session(db_path) as session:
        session.add(
            Sensor(
                sensor_id=sensor_id, segment=segment, enrolled_at=_now(),
                expected_cadence_minutes=60,
            )
        )
        # Enrolled the way production enroll does: with a token row.
        session.add(
            SensorToken(
                sensor_id=sensor_id,
                token_hash=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
                created_at=_now(),
            )
        )
        session.commit()


def _setup(tmp_path, monkeypatch, name: str):
    db_path = str(tmp_path / f"{name}.db")
    init_db(db_path)
    sensor_id = str(uuid.uuid4())
    _seed_sensor(db_path, sensor_id)
    monkeypatch.setattr("quirk.dashboard.api.deps._default_db_path", lambda: db_path)
    return db_path, sensor_id


def _make_envelope(sensor_id: str, findings: list) -> dict:
    return {
        "payload_id": str(uuid.uuid4()),
        "pushed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_version": "1.1.0",
        "sensor_version": "5.30.1",
        "sensor_id": sensor_id,
        "segment": "dmz",
        "findings": findings,
    }


def _query_endpoint(db_path: str, host: str) -> CryptoEndpoint:
    with get_session(db_path) as session:
        row = session.query(CryptoEndpoint).filter_by(host=host).one()
        session.expunge(row)
        return row


def _assert_all_columns(row, sentinels: dict, where: str) -> None:
    for name, expected in sentinels.items():
        assert getattr(row, name) == expected, (
            f"{where}: column {name!r} read {getattr(row, name)!r}, expected {expected!r}"
        )


@pytest.mark.parametrize("chain_verified", [True, False])
@pytest.mark.parametrize("protocol", PROTOCOLS)
def test_every_column_round_trips_for_each_protocol(
    tmp_path, monkeypatch, protocol, chain_verified
) -> None:
    db_path, sensor_id = _setup(tmp_path, monkeypatch, "rt")
    sent = _sentinels(protocol, chain_verified)
    ep = CryptoEndpoint(**sent)
    findings = json.loads(json.dumps([_endpoint_to_dict(ep)]))
    _ingest_envelope(
        _make_envelope(sensor_id, findings), config_path="", skip_replay_window=True, push_body=SKIP_PUSH_CHECK_FOR_TESTS
    )

    row = _query_endpoint(db_path, sent["host"])
    _assert_all_columns(row, sent, "console DB row")
    assert row.sensor_id == sensor_id
    assert row.segment == "dmz"

    with get_session(db_path) as session:
        union = [u for u in _assemble_union(session) if u.host == sent["host"]]
    assert len(union) == 1
    _assert_all_columns(union[0], sent, "_assemble_union row")
    assert union[0].sensor_id == sensor_id
    assert union[0].segment == "dmz"


def test_air_gap_full_column_round_trip(tmp_path, monkeypatch) -> None:
    db_path, sensor_id = _setup(tmp_path, monkeypatch, "airgap")
    sent = _sentinels("TLS")
    ep = CryptoEndpoint(**sent)
    cfg = {"sensor_version": "5.30.1", "sensor_id": sensor_id, "segment": "dmz"}
    envelope = _build_envelope(cfg, [ep])
    body = _build_compressed_payload(envelope)
    header = json.dumps({"hmac-sha256": _sign(body, b"\x01" * 32)}).encode("ascii") + b"\n"
    qpush = tmp_path / "x.qpush"
    qpush.write_bytes(header + body)

    _cmd_import_results(Namespace(file=str(qpush), config=""))

    row = _query_endpoint(db_path, sent["host"])
    _assert_all_columns(row, sent, "air-gap console DB row")
    with get_session(db_path) as session:
        union = [u for u in _assemble_union(session) if u.host == sent["host"]]
    assert len(union) == 1
    _assert_all_columns(union[0], sent, "air-gap _assemble_union row")


def _ingest_with(tmp_path, monkeypatch, name: str, **overrides):
    db_path, sensor_id = _setup(tmp_path, monkeypatch, name)
    ep = CryptoEndpoint(
        host="guard.example", port=443, protocol="TLS", scanned_at=_now(),
        tls_version="TLSv1.3", cert_pubkey_alg="EC",
    )
    finding = json.loads(json.dumps(_endpoint_to_dict(ep)))
    finding.update(overrides)
    _ingest_envelope(
        _make_envelope(sensor_id, [finding]), config_path="", skip_replay_window=True, push_body=SKIP_PUSH_CHECK_FOR_TESTS
    )
    row = _query_endpoint(db_path, "guard.example")
    # The rest of the row still stores.
    assert row.tls_version == "TLSv1.3"
    assert row.cert_pubkey_alg == "EC"
    return row


def test_type_guard_chain_verified_string(tmp_path, monkeypatch) -> None:
    assert _ingest_with(tmp_path, monkeypatch, "g1", chain_verified="yes").chain_verified is None


def test_type_guard_text_column_dict(tmp_path, monkeypatch) -> None:
    row = _ingest_with(tmp_path, monkeypatch, "g2", tls_supported_versions={"a": 1})
    assert row.tls_supported_versions is None


def test_type_guard_port_string(tmp_path, monkeypatch) -> None:
    assert _ingest_with(tmp_path, monkeypatch, "g3", port="443").port == 0


def test_type_guard_json_column_list(tmp_path, monkeypatch) -> None:
    assert _ingest_with(tmp_path, monkeypatch, "g4", ssh_audit_json=["x"]).ssh_audit_json is None


def test_type_guard_scanned_at_not_iso(tmp_path, monkeypatch) -> None:
    assert _ingest_with(tmp_path, monkeypatch, "g5", scanned_at="not-a-date").scanned_at is None


def test_type_guard_integer_bool(tmp_path, monkeypatch) -> None:
    assert _ingest_with(tmp_path, monkeypatch, "g6", cert_pubkey_size=True).cert_pubkey_size is None
