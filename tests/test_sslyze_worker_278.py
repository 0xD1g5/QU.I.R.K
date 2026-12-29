"""Phase 278 D-64 (review part A, A-WR-01 and A-WR-02): the clock of a mail port, and the bounded worker of the broker.

A-WR-01: one healthy host answers on seven mail ports and has three sslyze workers. The deadline of a port used to
start when its task started, so the four ports that waited for a worker spent their time waiting and then found
too little left: a weak suite the base commit found was lost, and the warning blamed "stalling hosts" although
nothing stalled. Now the deadline of a port starts when its per-host worker slot is granted. The wait for a slot has
its own bound (twice the deadline) and its own truthful warning.

A-WR-02: the broker's sslyze run had no deadline and no worker, so one odd reply could block a scan for ever
(sslyze 6: the connectivity tester thread dies on an unexpected record and ``get_results()`` waits for it without
end). It now runs on the same kind of bounded daemon worker as mail, with its own slots, which are returned the
moment the worker ends, on every path.

The sslyze scanner is a stub that takes a fixed time, so the time arithmetic is exact and the tests do not depend on
the sslyze version.
"""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest

import quirk.scanner.broker_scanner as bs
import quirk.scanner.email_scanner as es
from tests.email_tls_helpers import EmailPeer
from tests.test_email_suite_check_278 import WEAK_RSA, _legacy, _step_one

pytestmark = pytest.mark.skipif(not (es.SSLYZE_AVAILABLE and bs.SSLYZE_AVAILABLE), reason="sslyze not installed")


# ---------------------------------------------------------------- the worker, no sslyze
def test_the_run_time_of_a_worker_can_start_when_its_slot_is_granted():
    slots = threading.BoundedSemaphore(1)
    slots.acquire()
    threading.Timer(1.0, slots.release).start()  # the slot frees after one second
    started = time.monotonic()
    # 1 s of waiting for the slot, then 1.5 s of work with 2 s allowed from the grant: fits. Counted from the
    # start (the old rule: 2 s in all) it would not.
    got = es._run_in_daemon(
        lambda: (time.sleep(1.5), "done")[1], 0.0, slots, acquire_wait=3.0, after_grant=lambda: 2.0
    )
    assert got == "done"
    assert time.monotonic() - started >= 2.4


def test_a_wait_for_a_slot_that_runs_out_is_told_apart_from_a_host_whose_workers_all_stalled():
    cap = es._PerHostCap(1)
    ticket = cap.acquire("h", 1.0)
    with pytest.raises(es._SlotWaitExpired):
        cap.acquire("h", 0.2)
    cap.abandon("h", ticket)
    with pytest.raises(es._SlotsAbandoned):
        cap.acquire("h", 5.0)  # at once: they are abandoned, waiting is pointless
    assert issubclass(es._SlotWaitExpired, es._SlotUnavailable) and issubclass(es._SlotsAbandoned, es._SlotUnavailable)


# ---------------------------------------------------------------- the port clock, through scan_one_email
class _SlowStub:
    """Step one takes ``seconds``; step two answers at once."""

    seconds = 0.0
    step_one = None
    step_two = None

    def __init__(self, **kwargs):
        self._request = None

    def queue_scans(self, requests):
        self._request = requests[0]

    def get_results(self):
        legacy = es.ScanCommand.TLS_1_0_CIPHER_SUITES in self._request.scan_commands
        if not legacy:
            time.sleep(type(self).seconds)
        return iter([type(self).step_two if legacy else type(self).step_one])


def _slow(monkeypatch, seconds, weak=False):
    one = _step_one(names12=[WEAK_RSA]) if weak else _step_one()
    stub = type("SlowStub", (_SlowStub,), {"seconds": seconds, "step_one": one, "step_two": _legacy()})
    monkeypatch.setattr(es, "SslyzeScanner", stub)


def test_a_port_that_waited_for_a_worker_still_gets_its_whole_deadline(monkeypatch):
    """Cap of one worker, two ports of one host, 4 s of sslyze each, a deadline of 8 s (reserve 2 s). The second
    port gets its worker at about 4 s. Counted from the start, step one would have 8 - 2 - 4 = 2 s: too little.
    Both ports accept a weak suite in step one (it needs no step two), so each must end with the finding."""
    monkeypatch.setattr(es, "EMAIL_PORT_DEADLINE_SECONDS", 8.0)
    monkeypatch.setattr(es, "_SSLYZE_HOST_CAP", es._PerHostCap(1))
    _slow(monkeypatch, 4.0, weak=True)
    with EmailPeer("implicit") as a, EmailPeer("implicit") as b:
        rows = {}
        threads = [
            threading.Thread(target=lambda p=p: rows.__setitem__(p.port, es.scan_one_email("127.0.0.1", p.port, "SMTPS", None, 3)))
            for p in (a, b)
        ]
        [t.start() for t in threads]
        [t.join(60) for t in threads]
    assert len(rows) == 2
    for port, row in rows.items():
        assert row.sslyze_fallback is None, (port, row.sslyze_fallback)
        assert row.tls_suite_check == "weak" and row.tls_weak_suites == WEAK_RSA, (port, row.tls_suite_check)


def test_the_wait_for_a_worker_is_bounded_and_its_warning_does_not_blame_a_stalling_host(monkeypatch):
    """Five ports of one host, one worker, each run takes 1.2 s, a deadline of 2 s: the wait is bounded at 4 s,
    so at least one port never gets a worker. Nothing stalled, and the warning must not say it did."""
    monkeypatch.setattr(es, "EMAIL_PORT_DEADLINE_SECONDS", 2.0)
    monkeypatch.setattr(es, "_SSLYZE_HOST_CAP", es._PerHostCap(1))
    _slow(monkeypatch, 1.2)
    peers = [EmailPeer("implicit") for _ in range(5)]
    rows = []
    try:
        threads = [
            threading.Thread(target=lambda p=p: rows.append(es.scan_one_email("127.0.0.1", p.port, "SMTPS", None, 3)))
            for p in peers
        ]
        started = time.monotonic()
        [t.start() for t in threads]
        [t.join(60) for t in threads]
        elapsed = time.monotonic() - started
    finally:
        for p in peers:
            p.close()
    assert len(rows) == 5
    missed = [r for r in rows if r.sslyze_fallback == "no_sslyze_slot"]
    assert missed, [r.sslyze_fallback for r in rows]
    assert elapsed < 4.0 + 2.0 + 6.0, elapsed  # the wait bound (4 s), the fallback, and slack
    log = SimpleNamespace(msgs=[], warning=lambda m: log.msgs.append(m), v=lambda m: None, stamp=lambda m: None)
    es._report_no_slot(rows, log)
    assert len(log.msgs) == 1
    text = log.msgs[0].lower()
    assert "waited" in text
    assert "stalling" not in text and "stalled" not in text, text


# ---------------------------------------------------------------- the broker's bounded worker
class _HangingScanner:
    """get_results never returns, as sslyze 6 does when its connectivity tester thread died."""

    release = threading.Event()

    def __init__(self, **kwargs):
        pass

    def queue_scans(self, requests):
        pass

    def get_results(self):
        type(self).release.wait(60)
        return iter([])


def test_a_hanging_sslyze_run_cannot_block_a_broker_scan(monkeypatch):
    monkeypatch.setattr(bs, "BROKER_SSLYZE_DEADLINE_SECONDS", 1.5, raising=False)
    monkeypatch.setattr(bs, "SslyzeScanner", _HangingScanner)
    _HangingScanner.release.clear()
    box = {}

    def run():
        out = SimpleNamespace(reason=None, exc_type=None)
        box["ep"] = bs._scan_one_sslyze_broker("127.0.0.1", 9093, 2, None, outcome=out)
        box["out"] = out

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(15)
    try:
        assert not t.is_alive(), "the broker scan is still blocked by a sslyze run that never returns"
        assert box["ep"] is None and box["out"].reason == "no_connectivity"
    finally:
        _HangingScanner.release.set()


def test_the_broker_slot_is_returned_when_the_worker_ends_on_every_path(monkeypatch):
    slots = threading.BoundedSemaphore(3)
    monkeypatch.setattr(bs, "_BROKER_SSLYZE_SLOTS", slots, raising=False)
    monkeypatch.setattr(bs, "BROKER_SSLYZE_DEADLINE_SECONDS", 1.0, raising=False)
    monkeypatch.setattr(bs, "SslyzeScanner", _HangingScanner)
    _HangingScanner.release.clear()
    out = SimpleNamespace(reason=None, exc_type=None)
    assert bs._scan_one_sslyze_broker("127.0.0.1", 9093, 2, None, outcome=out) is None
    assert slots._value == 2  # the abandoned worker still holds its slot: it is still running
    _HangingScanner.release.set()
    deadline = time.monotonic() + 10
    while slots._value != 3 and time.monotonic() < deadline:
        time.sleep(0.05)
    assert slots._value == 3  # it ended, the slot is back

    class Boom(_HangingScanner):
        def get_results(self):
            raise RuntimeError("boom")

    monkeypatch.setattr(bs, "SslyzeScanner", Boom)
    out = SimpleNamespace(reason=None, exc_type=None)
    assert bs._scan_one_sslyze_broker("127.0.0.1", 9093, 2, None, outcome=out) is None
    assert out.reason in ("error", "api_error")
    assert slots._value == 3  # an exception in the worker returns the slot too
