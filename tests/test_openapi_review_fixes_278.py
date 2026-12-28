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
