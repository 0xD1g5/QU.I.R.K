"""Phase 278 plan 06 Task 4 (D-57): stalling hosts cannot take the sslyze workers of other hosts unnoticed.

Seven ports per host, one sslyze worker per port, and an abandoned worker lives until sslyze gives up by itself
(minutes). With 64 workers in the process about nine stalling hosts were enough to deny every other host an
sslyze run. Now a host keeps at most ``EMAIL_MAX_SSLYZE_PER_HOST`` workers (live or abandoned); a port that gets no
sslyze run for lack of a worker records its own reason (``no_sslyze_slot``), distinct from a stalled server
(``no_connectivity``), and one warning names the count and the ports. Threads and sockets stay bounded.

The peers are all on 127.0.0.1, so the "host" a port belongs to is chosen through ``es._cap_key`` (the test maps a
peer's port to a host label), exactly the hook production uses with the host name.
"""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

import quirk.scanner.email_scanner as es
from quirk.scanner.sslyze_compat import FALLBACK_NO_CONNECTIVITY
from tests.email_tls_helpers import EmailPeer

pytestmark = pytest.mark.skipif(not es.SSLYZE_AVAILABLE, reason="sslyze not installed")

NO_SLOT = "no_sslyze_slot"


def _stall_hello(phase, hello, index):
    return phase == "hello"


def _scan(port, timeout=2):
    return es.scan_one_email("127.0.0.1", port, "SMTPS", None, timeout)


@pytest.fixture
def short_deadline(monkeypatch):
    monkeypatch.setattr(es, "EMAIL_PORT_DEADLINE_SECONDS", 8.0)


def _hosts(monkeypatch, groups):
    """``groups`` maps a host label to its peers; the cap key of a port is its host label."""
    key = {p.port: label for label, peers in groups.items() for p in peers}
    monkeypatch.setattr(es, "_cap_key", lambda host, port: key.get(port, host), raising=False)
    return key


def test_ten_stalling_hosts_do_not_deny_a_healthy_host_scanned_after_them(monkeypatch, short_deadline):
    stalled = {f"stall-{h}": [EmailPeer("implicit", stall=_stall_hello, stall_cap=60.0) for _ in range(7)]
               for h in range(10)}
    healthy = {"healthy": [EmailPeer("implicit") for _ in range(3)]}
    try:
        _hosts(monkeypatch, {**stalled, **healthy})
        ports = [p.port for peers in stalled.values() for p in peers]
        with ThreadPoolExecutor(max_workers=len(ports)) as pool:
            list(pool.map(_scan, ports))  # all seventy stall for the whole deadline and are abandoned
        rows = [_scan(p.port) for p in healthy["healthy"]]
    finally:
        for peers in list(stalled.values()) + list(healthy.values()):
            for p in peers:
                p.close()
    assert [r.tls_suite_check for r in rows] == ["clean"] * 3, [(r.tls_suite_check, r.sslyze_fallback) for r in rows]
    assert all(r.sslyze_fallback is None for r in rows)


def test_a_host_holds_at_most_its_cap_however_many_of_its_ports_stall(monkeypatch, short_deadline):
    monkeypatch.setattr(es, "_SSLYZE_HOST_CAP", es._PerHostCap(3), raising=False)
    peers = [EmailPeer("implicit", stall=_stall_hello, stall_cap=60.0) for _ in range(7)]
    started = []
    real = es.SslyzeScanner

    class Counting(real):
        def get_results(self):
            started.append(1)  # one sslyze run really started
            return super().get_results()

    try:
        _hosts(monkeypatch, {"one-host": peers})
        monkeypatch.setattr(es, "SslyzeScanner", Counting)
        with ThreadPoolExecutor(max_workers=7) as pool:
            rows = list(pool.map(lambda p: _scan(p.port), peers))
    finally:
        for p in peers:
            p.close()
    assert len(started) <= 3, len(started)  # only three of the seven ports ever started an sslyze run
    reasons = sorted(r.sslyze_fallback for r in rows)
    assert reasons.count(NO_SLOT) >= 4, reasons  # the others say so, instead of "the server stalled"
    assert reasons.count(NO_SLOT) + reasons.count(FALLBACK_NO_CONNECTIVITY) == 7, reasons


def test_when_the_global_limit_is_reached_the_ports_without_a_worker_say_so_and_one_warning_names_them(monkeypatch, short_deadline):
    monkeypatch.setattr(es, "_SSLYZE_SLOTS", threading.BoundedSemaphore(4))
    monkeypatch.setattr(es, "_SSLYZE_HOST_CAP", es._PerHostCap(2), raising=False)
    # D-64: a port waits for a worker up to twice its deadline (16 s here). The stalled workers of this test
    # end by themselves within that, so the wait bound is cut to 2 s to keep them holding every slot.
    monkeypatch.setattr(es, "EMAIL_SLOT_WAIT_FACTOR", 0.25)
    groups = {f"stall-{h}": [EmailPeer("implicit", stall=_stall_hello, stall_cap=60.0) for _ in range(2)]
              for h in range(2)}
    late = {"late": [EmailPeer("implicit") for _ in range(2)]}
    try:
        _hosts(monkeypatch, {**groups, **late})
        ports = [p.port for peers in groups.values() for p in peers]
        with ThreadPoolExecutor(max_workers=len(ports)) as pool:
            list(pool.map(_scan, ports))
        rows = [_scan(p.port) for p in late["late"]]
    finally:
        for peers in list(groups.values()) + list(late.values()):
            for p in peers:
                p.close()
    assert [r.sslyze_fallback for r in rows] == [NO_SLOT, NO_SLOT]
    assert all(r.tls_suite_check is None for r in rows)  # never a verdict from a scan that did not run
    log = SimpleNamespace(msgs=[], warning=lambda m: log.msgs.append(m), v=lambda m: None, stamp=lambda m: None)
    es._report_no_slot(rows, log)
    assert len(log.msgs) == 1
    assert "2 " in log.msgs[0] and all(str(r.port) in log.msgs[0] for r in rows)
    assert "stalled" in log.msgs[0] or "stalling" in log.msgs[0]


def test_scan_email_targets_warns_once_and_only_for_the_slot_reason(monkeypatch):
    def fake(host, port, label, enum, timeout, logger, session_start):
        ep = es.CryptoEndpoint(host=host, port=port, protocol=label)
        ep.sslyze_fallback = NO_SLOT if port in (25, 465, 587) else FALLBACK_NO_CONNECTIVITY
        return ep

    monkeypatch.setattr(es, "scan_one_email", fake)
    log = SimpleNamespace(msgs=[], warning=lambda m: log.msgs.append(m), v=lambda m: None, stamp=lambda m: None)
    es.scan_email_targets(["a.example", "b.example"], 2, log)
    assert len(log.msgs) == 1
    assert "6 " in log.msgs[0]  # three ports on each of two hosts
    assert "a.example:25" in log.msgs[0] and "b.example:587" in log.msgs[0]


def test_a_task_that_waits_for_a_busy_host_slot_gets_it_when_a_sibling_finishes():
    cap = es._PerHostCap(1)
    first = cap.acquire("h", 1.0)
    got = []

    def second():
        ticket = cap.acquire("h", 5.0)
        got.append((time.monotonic(), ticket))

    t = threading.Thread(target=second, daemon=True)
    t0 = time.monotonic()
    t.start()
    time.sleep(0.3)
    assert not got  # a sibling is still running: wait, do not refuse
    cap.end("h", first)
    t.join(5)
    assert got and got[0][0] - t0 >= 0.3
    cap.end("h", got[0][1])
    assert cap.idle()  # nothing is kept for a host without workers


def test_a_host_whose_workers_were_abandoned_is_refused_at_once_not_after_the_deadline():
    cap = es._PerHostCap(2)
    tokens = []
    for _ in range(2):
        tokens.append(cap.acquire("h", 1.0))
        cap.abandon("h", tokens[-1])
    start = time.monotonic()
    with pytest.raises(es._SlotUnavailable):
        cap.acquire("h", 30.0)
    assert time.monotonic() - start < 2.0
    cap.end("h", tokens[0])  # an abandoned worker ends: the host may start one again
    again = cap.acquire("h", 1.0)
    cap.end("h", again)
    cap.end("h", tokens[1])
    assert cap.idle()
