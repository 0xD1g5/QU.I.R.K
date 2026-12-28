"""Phase 278 review fixes: shared row labels, bounded spec text, alias-safe loading,
the sensor wire, server variables and Swagger 2 detection.

Every memory-related case uses small levels and asserts a quick refusal, so a regression
fails fast and cannot exhaust memory.
"""
from __future__ import annotations

import time

import pytest

from quirk.util.openapi_rows import host_without_port, source_label


class _Row:
    def __init__(self, host, port, protocol="OPENAPI", scan_error=None):
        self.host, self.port, self.protocol, self.scan_error = host, port, protocol, scan_error


@pytest.mark.parametrize("host,port,expected", [
    ("zuser:zpw9@api.example.com:8080", 443, "api.example.com:8080"),
    ("zuser:zpw9@api.example.com", 443, "api.example.com:443"),
    ("api.example.com", 8080, "api.example.com:8080"),
    ("api.example.com:8080", 80, "api.example.com:8080"),
    ("::1", 8080, "[::1]:8080"),
    ("[::1]:9000", 80, "[::1]:9000"),
    ("u:p@[2001:db8::1]:9000", 80, "[2001:db8::1]:9000"),
    ("unknown", 80, "unknown:80"),
])
def test_source_label_of_an_openapi_row_has_one_port_and_no_userinfo(host, port, expected):
    assert source_label(_Row(host, port)) == expected


def test_source_label_of_other_rows_is_the_plain_host_and_port():
    assert source_label(_Row("h.example", 443, "TLS")) == "h.example:443"
    assert source_label(_Row("u:p@h.example", 443, "SSH")) == "u:p@h.example:443"
    assert source_label(_Row("::1", 22, "SSH")) == "::1:22"


@pytest.mark.parametrize("host,port,expected", [
    ("zuser:zpw9@api.example.com:8080", 443, "api.example.com"),
    ("api.example.com:8080", 80, "api.example.com"),
    ("api.example.com", 8080, "api.example.com"),
    ("::1", 8080, "::1"),
    ("[::1]:9000", 80, "::1"),
])
def test_host_without_port_of_an_openapi_row(host, port, expected):
    assert host_without_port(_Row(host, port)) == expected


def test_host_without_port_of_other_rows_and_error_rows_is_unchanged_text():
    assert host_without_port(_Row("h.example", 443, "TLS")) == "h.example"
    assert host_without_port(_Row("a:b", 443, "SSH")) == "a:b"
    assert host_without_port(_Row("specs/api.yaml", 0, scan_error="x")) == "specs/api.yaml"


def test_compare_lists_one_unchanged_spec_under_one_host_name(tmp_path):
    """A spec stored by an older version (host:port) and by the current one (host, port) is one host."""
    from datetime import datetime

    pytest.importorskip("fastapi")
    from quirk.db import get_session, init_db
    from quirk.models import CryptoEndpoint
    from tests.test_openapi_surfaces_278 import _client

    ts_a, ts_b = datetime(2026, 12, 1, 9, 0, 0), datetime(2026, 12, 2, 9, 0, 0)
    db_path = str(tmp_path / "cmp.db")
    init_db(db_path)
    with get_session(db_path) as db:
        db.add(CryptoEndpoint(host="api.example.com:8080", port=80, protocol="OPENAPI",
                              service_detail="plaintext_server", severity="HIGH",
                              scan_run_id=ts_a.isoformat(), scanned_at=ts_a))
        db.add(CryptoEndpoint(host="api.example.com", port=8080, protocol="OPENAPI",
                              service_detail="plaintext_server", severity="HIGH",
                              scan_run_id=ts_b.isoformat(), scanned_at=ts_b))
    client, engine = _client(db_path)
    try:
        body = client.get("/api/compare", params={"a": ts_b.isoformat(), "b": ts_a.isoformat()}).json()
    finally:
        engine.dispose()
    assert body["endpoints_only_in_a"] == [] and body["endpoints_only_in_b"] == [], body


# ---------------------------------------------------------------------------
# Spec text that reaches a column is bounded and storable
# ---------------------------------------------------------------------------

import json

import yaml

from quirk.scanner import openapi_scanner as osc


def _persist(rows, tmp_path):
    from quirk.db import get_session, init_db

    db_path = str(tmp_path / "rows.db")
    init_db(db_path)
    with get_session(db_path) as db:
        for row in rows:
            db.add(row)


SURR = "\ud83d\ude00"


def test_a_bearer_format_with_an_escaped_emoji_is_stored(tmp_path):
    spec = yaml.safe_load(json.dumps({
        "openapi": "3.0.3", "info": {"title": "t", "version": "1"}, "paths": {},
        "components": {"securitySchemes": {"b": {"type": "http", "scheme": "bearer",
                                                   "bearerFormat": "JWT " + SURR}}},
    }))
    assert "\ud83d" in spec["components"]["securitySchemes"]["b"]["bearerFormat"]
    rows = osc.extract_crypto_posture(spec)
    _persist(rows, tmp_path)  # a lone surrogate cannot be written to the database
    assert rows[0].cert_pubkey_alg.startswith("JWT")


def test_spec_text_with_lone_surrogates_in_every_field_is_stored(tmp_path):
    spec = yaml.safe_load(json.dumps({
        "openapi": "3.0.3", "info": {"title": "t" + SURR, "version": "1"},
        "servers": [{"url": "http://h" + SURR + ".example/v1"},
                    {"url": "http://{v}.example", "variables": {"v": {"default": "a" + SURR}}},
                    {"url": "http://ok.example:8080/" + SURR}],
        "paths": {"/p" + SURR: {"get": {}}},
        "components": {"securitySchemes": {"s" + SURR: {"type": "http", "scheme": "bearer",
                                                          "bearerFormat": SURR * 3}}},
    }))
    rows = osc.extract_crypto_posture(spec)
    assert rows
    _persist(rows, tmp_path)
    for row in rows:
        for col in row.__table__.columns:
            value = getattr(row, col.name)
            if isinstance(value, str):
                value.encode("utf-8")


def test_a_swagger2_spec_with_surrogates_is_stored(tmp_path):
    spec = yaml.safe_load(json.dumps({
        "swagger": "2.0", "host": "h" + SURR + ".example", "schemes": ["http"],
        "paths": {"/p": {"get": {}}},
    }))
    rows = osc.extract_crypto_posture(spec)
    _persist(rows, tmp_path)


def test_a_bearer_format_is_cut_to_the_column_length_and_non_text_is_ignored():
    def alg(value):
        spec = {"openapi": "3.0.3", "paths": {}, "components": {"securitySchemes": {
            "b": {"type": "http", "scheme": "bearer", "bearerFormat": value}}}}
        return osc.extract_crypto_posture(spec)[0].cert_pubkey_alg

    assert alg("J" * 2_000_000) == "J" * 64
    assert alg("JWT") == "JWT"
    assert alg(["JWT"]) is None and alg({"a": 1}) is None and alg(12) is None and alg("") is None


def test_the_operations_note_survives_the_sensor_wire_unchanged():
    from quirk import sensor_wire as w
    from quirk.models import CryptoEndpoint
    from quirk.util.openapi_rows import operations_note, read_openapi_rows

    note = operations_note(2, ['GET /a"b', "GET /users/{id:\\d+}"])
    row = CryptoEndpoint(host="a.example", port=443, protocol="OPENAPI",
                         service_detail="unauthenticated_operations", severity="MEDIUM", tls_enum_notes=note)
    wire = w.encode_endpoint(row)
    assert wire["tls_enum_notes"] == note
    back = CryptoEndpoint(**w.decode_finding(wire))
    back.id = 1
    (fact,) = read_openapi_rows([back]).operations
    assert fact.total == 2 and fact.operations == ('GET /a"b', "GET /users/{id:\\d+}")
