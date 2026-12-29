"""Phase 277 review WR-01 (D-39): a broker TLS row with neither a version nor an error
never stands beside a successful TLS row of the same host:port.

A TLS 1.0/1.1-only Redis on a listed port: sslyze completes for the Kafka and RabbitMQ
drivers, but they request only the TLS 1.2 and 1.3 suites, so their rows have no
``tls_version``. The dedupe left them out of the group of successful rows, and the
operator saw ``KAFKA-TLS`` and ``AMQPS`` rows beside the right ``REDIS-TLS`` one.
Real drivers against a loopback TLS 1.0 peer, plus the rows alone for the case where
no driver got a version.
"""
from __future__ import annotations

import ssl

import pytest

import quirk.scanner.broker_scanner as bs
import run_scan
from quirk.models import CryptoEndpoint
from tests.broker_tls_helpers import TlsPeer

HOST = "10.0.0.5"


@pytest.fixture(autouse=True)
def _no_enrichment(monkeypatch):
    monkeypatch.setattr(bs, "_enrich_kafka_admin", lambda *a, **k: {})
    monkeypatch.setattr(bs, "_enrich_redis_config", lambda *a, **k: {})


def _drive(host, port):
    ov = {host: [port]}
    k = bs.scan_kafka_targets([host], 5, "standard", port_overrides=ov)
    r = bs.scan_rabbitmq_targets([host], None, None, 5, port_overrides=ov)
    rd = bs.scan_redis_targets([host], 5, port_overrides=ov)

    def own(rows):
        return [e for e in rows if e.port == port]

    return own(k), own(r), own(rd)


def test_a_tls10_only_redis_on_a_listed_port_is_one_row_named_redis():
    old = {"min_version": ssl.TLSVersion.TLSv1, "max_version": ssl.TLSVersion.TLSv1}
    with TlsPeer("redis", ciphers="ALL:@SECLEVEL=0", **old) as peer:
        k, r, rd = _drive(peer.host, peer.port)
        written = [e for e in k + r + rd]
        k2, r2, rd2 = run_scan._dedupe_broker_api_error_rows(
            k, r, rd, port_overrides={peer.host: [peer.port]})
    kept = k2 + r2 + rd2
    assert any(not e.tls_version and not e.scan_error for e in written), "the bare rows exist before the dedupe"
    assert [(e.protocol, e.tls_version, e.scan_error) for e in kept] == [("REDIS-TLS", "TLSv1", None)]


def _bare(label, port=9093, *, confirmed=None):
    ep = CryptoEndpoint(host=HOST, port=port, protocol=label, service_detail=f"{label}:{port}")
    if confirmed is not None:
        ep._family_confirmed = confirmed
    return ep


def _ok(label, port=9093, *, confirmed=None, version="TLSv1"):
    ep = _bare(label, port, confirmed=confirmed)
    ep.tls_version = version
    ep.cipher_suite = "TLS_RSA_WITH_AES_128_CBC_SHA"
    return ep


def test_bare_rows_beside_a_successful_row_are_dropped_whatever_the_driver_order():
    for order in ((0, 1, 2), (2, 1, 0), (1, 2, 0)):
        rows = [_bare("KAFKA-TLS", confirmed=False), _bare("AMQPS", confirmed=False),
                _ok("REDIS-TLS", confirmed=True)]
        k, r, rd = ([rows[order[0]]], [rows[order[1]]], [rows[order[2]]])
        out = run_scan._dedupe_broker_api_error_rows(k, r, rd)
        kept = [e for part in out for e in part]
        assert [e.protocol for e in kept] == ["REDIS-TLS"], order


def test_bare_rows_on_another_port_are_not_touched_by_a_success_elsewhere():
    k = [_bare("KAFKA-TLS", 9093, confirmed=False), _bare("KAFKA-TLS", 9094, confirmed=False)]
    rd = [_ok("REDIS-TLS", 9093, confirmed=True)]
    out = run_scan._dedupe_broker_api_error_rows(k, [], rd)
    assert sorted((e.port, e.protocol) for part in out for e in part) == [
        (9093, "REDIS-TLS"), (9094, "KAFKA-TLS")]


def test_no_driver_got_a_version_one_row_stays():
    rows = ([_bare("KAFKA-TLS", confirmed=False)], [_bare("AMQPS", confirmed=False)],
            [_bare("REDIS-TLS", confirmed=False)])
    out = run_scan._dedupe_broker_api_error_rows(*rows)
    kept = [e for part in out for e in part]
    assert len(kept) == 1
    assert not kept[0].tls_version and not kept[0].scan_error


def test_no_driver_got_a_version_the_one_that_answered_its_greeting_stays():
    rows = ([_bare("KAFKA-TLS", confirmed=False)], [_bare("AMQPS", confirmed=True)],
            [_bare("REDIS-TLS", confirmed=False)])
    out = run_scan._dedupe_broker_api_error_rows(*rows)
    assert [e.protocol for part in out for e in part] == ["AMQPS"]


def test_the_dedupe_is_idempotent_for_bare_rows():
    rows = ([_bare("KAFKA-TLS", confirmed=False)], [_bare("AMQPS", confirmed=False)], [_ok("REDIS-TLS", confirmed=True)])
    once = run_scan._dedupe_broker_api_error_rows(*rows)
    twice = run_scan._dedupe_broker_api_error_rows(*once)
    assert [[id(e) for e in p] for p in once] == [[id(e) for e in p] for p in twice]


def test_an_error_row_is_never_taken_for_a_bare_row():
    err = _bare("KAFKA-TLS", confirmed=False)
    err.scan_error = "sslyze API error: TypeError"
    err.sslyze_fallback = "api_error"
    ok = _ok("REDIS-TLS", confirmed=True)
    out = run_scan._dedupe_broker_api_error_rows([err], [], [ok])
    assert sorted(e.protocol for part in out for e in part) == ["KAFKA-TLS", "REDIS-TLS"]
