"""Phase 278 D-64 follow-up: a broker port whose sslyze run was not made or not finished is a visible row, not a silence.

``_scan_one_sslyze_broker`` returns None for "no worker was free" and for "the run did not finish in time". Kafka,
RabbitMQ and the Redis copy path then dropped the port without a trace, and the timeout was filed under
``no_connectivity``, which reads as a closed port. Now:

- each has its own reason (``no_sslyze_slot``, ``sslyze_timeout``); neither is ``no_connectivity``;
- Kafka and RabbitMQ write a not-assessed row when the port listens (a speculative port only after its own greeting),
  in the style of the api-error row: ``sslyze_fallback`` set, a truthful ``scan_error`` and category, no version, no verdict;
- the row scores exactly like the api-error row (out of the scan-error count and the coverage, subtracted from the
  Data in Motion gate), never counts as plaintext, never closes a finding, and has no Data in Motion finding;
- Redis keeps its row and records that the suites were not enumerated;
- one warning per driver call names the host:port values.
"""
from __future__ import annotations

import threading
from datetime import datetime
from types import SimpleNamespace

import pytest

import quirk.scanner.broker_scanner as bs
from quirk.dashboard.api.routes.scan import _derive_motion_findings
from quirk.intelligence.evidence import build_evidence_summary
from quirk.scanner.sslyze_compat import FALLBACK_NO_CONNECTIVITY
from tests.broker_tls_helpers import TlsPeer

pytestmark = pytest.mark.skipif(not bs.SSLYZE_AVAILABLE, reason="sslyze not installed")

HOST = "127.0.0.1"
TIMED_OUT = "sslyze_timeout"
NO_SLOT = "no_sslyze_slot"


class _HangingScanner:
    release = threading.Event()

    def __init__(self, **kwargs):
        pass

    def queue_scans(self, requests):
        pass

    def get_results(self):
        type(self).release.wait(30)
        return iter([])


@pytest.fixture
def hanging(monkeypatch):
    monkeypatch.setattr(bs, "BROKER_SSLYZE_DEADLINE_SECONDS", 1.0)
    monkeypatch.setattr(bs, "SslyzeScanner", _HangingScanner)
    monkeypatch.setattr(bs, "_BROKER_HOST_CAP", bs.PerHostCap(3))
    _HangingScanner.release.clear()
    yield
    _HangingScanner.release.set()


@pytest.fixture
def no_slot(monkeypatch):
    slots = threading.BoundedSemaphore(1)
    slots.acquire()  # every worker is taken
    monkeypatch.setattr(bs, "_BROKER_SSLYZE_SLOTS", slots)
    monkeypatch.setattr(bs, "BROKER_SSLYZE_DEADLINE_SECONDS", 0.5)  # the wait for a slot is 1 s
    monkeypatch.setattr(bs, "_BROKER_HOST_CAP", bs.PerHostCap(3))


CASES = [("kafka", "kafka", "KAFKA-TLS"), ("amqp", "amqp", "AMQPS")]


def _scan(kind, port, **kw):
    if kind == "kafka":
        return bs.scan_one_kafka(HOST, port, 2, probe_mode="tls", **kw)
    return bs.scan_one_rabbitmq(HOST, port, 2, protocol_label="AMQPS", probe_mode="tls", **kw)


def _assert_not_assessed(row, protocol, reason):
    assert row is not None
    assert row.protocol == protocol
    assert row.sslyze_fallback == reason and row.sslyze_fallback != FALLBACK_NO_CONNECTIVITY
    assert row.scan_error and "not enumerated" in row.scan_error
    assert row.scan_error_category == "scanner_error"
    assert not row.tls_version and not row.cipher_suite
    assert row.tls_suite_check is None and row.tls_weak_suites is None


# ----------------------------------------------------------------------------- the reasons
def test_a_run_that_does_not_finish_has_its_own_reason_not_no_connectivity(hanging):
    out = SimpleNamespace(reason=None, exc_type=None)
    assert bs._scan_one_sslyze_broker(HOST, 9, 2, None, outcome=out) is None
    assert out.reason == TIMED_OUT and out.reason != FALLBACK_NO_CONNECTIVITY


# ----------------------------------------------------------------------------- Kafka and RabbitMQ rows
@pytest.mark.parametrize("kind,family,protocol", CASES)
@pytest.mark.parametrize("fixture,reason", [("hanging", TIMED_OUT), ("no_slot", NO_SLOT)])
def test_a_listening_port_without_an_sslyze_run_is_a_not_assessed_row(request, kind, family, protocol, fixture, reason):
    request.getfixturevalue(fixture)
    with TlsPeer(family) as peer:
        row = _scan(kind, peer.port)
    _assert_not_assessed(row, protocol, reason)


@pytest.mark.parametrize("kind,family,protocol", CASES)
def test_a_closed_port_stays_silent(hanging, kind, family, protocol):
    with TlsPeer(family) as peer:
        port = peer.port
    assert _scan(kind, port) is None


@pytest.mark.parametrize("kind,family,protocol", CASES)
def test_a_speculative_port_gets_the_row_only_after_its_own_greeting(hanging, kind, family, protocol):
    with TlsPeer("silent") as peer:
        assert _scan(kind, peer.port, speculative=True) is None  # listening, but no greeting of this family
    with TlsPeer(family) as peer:
        row = _scan(kind, peer.port, speculative=True)
    _assert_not_assessed(row, protocol, TIMED_OUT)
    assert row._family_confirmed is True


# ----------------------------------------------------------------------------- scoring: the same as the api-error row
def _rows(kind="kafka"):
    ts = datetime(2026, 12, 28)
    api = bs._sslyze_api_error_row("b.test", 9093, "KAFKA-TLS", "AttributeError", ts)
    new = []
    for reason in (TIMED_OUT, NO_SLOT):
        row = bs._sslyze_not_assessed_row("b.test", 9093, "KAFKA-TLS", reason, ts)
        new.append(row)
    return api, new


def _strip(evidence):
    """Evidence of one row with only the counters that must agree."""
    keys = ("scan_error", "assessable_endpoint_count", "assessed_crypto_count", "motion_broker_scan_error_count",
            "motion_email_plaintext_count", "probe_error_count")
    return {k: evidence.get(k) for k in keys}


def test_the_row_scores_like_the_api_error_row_and_is_never_plaintext():
    api, new = _rows()
    base = _strip(build_evidence_summary([api], []))
    for row in new:
        assert _strip(build_evidence_summary([row], [])) == base, row.sslyze_fallback
    assert base["motion_broker_scan_error_count"] == 1  # subtracted from the Data in Motion gate
    assert base["scan_error"]["count"] == 0  # not a scan error charge: nobody observed the port


def test_the_row_has_no_data_in_motion_finding_like_the_api_error_row():
    api, new = _rows()
    assert _derive_motion_findings([api]) == []
    for row in new:
        assert _derive_motion_findings([row]) == []


def test_the_row_carries_a_scan_error_so_it_never_closes_a_finding():
    # closure.py: any scan_error row at a host:port blocks the close of every finding there
    _, new = _rows()
    assert all(r.scan_error for r in new)


# ----------------------------------------------------------------------------- Redis
def test_redis_says_the_suites_were_not_enumerated_and_keeps_its_row(hanging):
    ep = bs.CryptoEndpoint(host=HOST, port=6380, protocol="REDIS-TLS", tls_version="TLSv1.3",
                           cipher_suite="TLS_AES_256_GCM_SHA384")
    ep._family_confirmed = True
    with TlsPeer("redis") as peer:
        bs._redis_suite_check(ep, HOST, peer.port, 2, None)
    assert ep.tls_suite_check is None and ep.tls_weak_suites is None
    assert ep.sslyze_fallback == TIMED_OUT
    assert ep.tls_version == "TLSv1.3" and ep.scan_error is None  # the row it had, no new charge
    plain = bs.CryptoEndpoint(host=HOST, port=6380, protocol="REDIS-TLS", tls_version="TLSv1.3",
                              cipher_suite="TLS_AES_256_GCM_SHA384")
    assert _strip(build_evidence_summary([ep], [])) == _strip(build_evidence_summary([plain], []))


# ----------------------------------------------------------------------------- the warning
def test_one_warning_names_the_affected_ports():
    log = SimpleNamespace(msgs=[], warning=lambda m: log.msgs.append(m))
    _, new = _rows()
    new[1].port = 9094
    ok = bs.CryptoEndpoint(host="c.test", port=9093, protocol="KAFKA-TLS", tls_version="TLSv1.3")
    bs._warn_not_assessed(log, [*new, ok], "Kafka")
    assert len(log.msgs) == 1
    assert "b.test:9093" in log.msgs[0] and "b.test:9094" in log.msgs[0] and "c.test" not in log.msgs[0]
    log.msgs.clear()
    bs._warn_not_assessed(log, [ok], "Kafka")
    assert log.msgs == []
