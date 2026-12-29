"""Phase 278 plan 06 (D-19, D-21, D-30, D-36, D-42, D-46): the email suite check against loopback peers.

Step one is today's request (certificate, TLS 1.2, TLS 1.3). Step two (TLS 1.0 and 1.1) runs only when
step one finished both commands and found nothing weak. The whole check of a port ends within
``EMAIL_PORT_DEADLINE_SECONDS``, a slow server never loses a field it stores today (D-46), and the
process exits while a peer stalls (D-42). The order of the steps is proven by what the peer received
(the version of each ClientHello), not by a call count.

Timing margins are generous on purpose: the deadline is a few seconds here and every assertion on
elapsed time allows many more, because CI is slower than a developer machine.
"""
from __future__ import annotations

import json
import ssl
import sys
import threading
import time
import warnings
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import quirk.scanner.email_scanner as es
from quirk.models import CryptoEndpoint
from tests.cli_helpers import run_fork_safe
from tests.email_tls_helpers import EmailPeer

pytestmark = pytest.mark.skipif(not es.SSLYZE_AVAILABLE, reason="sslyze not installed")

COLUMNS = [c.name for c in CryptoEndpoint.__table__.columns if c.name not in ("id", "scanned_at")]
WEAK_RSA = "TLS_RSA_WITH_AES_128_CBC_SHA"
with warnings.catch_warnings():
    warnings.simplefilter("ignore", DeprecationWarning)
    TLS10, TLS11 = ssl.TLSVersion.TLSv1, ssl.TLSVersion.TLSv1_1
TLS12 = ssl.TLSVersion.TLSv1_2
LEGACY_ONLY = {"min_version": TLS10, "max_version": TLS11}

SMTP_ENUM = es.EMAIL_PORTS[0][3]
IMAP_ENUM = es.EMAIL_PORTS[3][3]
POP3_ENUM = es.EMAIL_PORTS[5][3]
MODES = {
    "implicit": ("SMTPS", None),
    "smtp": ("SMTP-STARTTLS", SMTP_ENUM),
    "imap": ("IMAP-STARTTLS", IMAP_ENUM),
    "pop3": ("POP3-STARTTLS", POP3_ENUM),
}
MARGIN = 12.0  # seconds allowed beyond a deadline; the work itself takes well under one second


def scan(peer: EmailPeer, mode: str, timeout: int = 5) -> CryptoEndpoint:
    label, enum = MODES[mode]
    return es.scan_one_email(peer.host, peer.port, label, enum, timeout)


def row_of(ep: CryptoEndpoint) -> dict:
    return {c: getattr(ep, c, None) for c in COLUMNS if c not in ("tls_suite_check", "tls_weak_suites")}


@pytest.fixture
def short_deadline(monkeypatch):
    """A 8 second port deadline: step one is cut at 6 s (reserve = a quarter of the deadline here)."""
    monkeypatch.setattr(es, "EMAIL_PORT_DEADLINE_SECONDS", 8.0)
    return 8.0


# ---------------------------------------------------------------------------
# Step order, proven by what the peer received
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("mode", sorted(MODES))
def test_weak_first_step_gives_weak_and_the_peer_sees_no_tls10_or_tls11_hello(mode):
    with EmailPeer(mode, max_version=TLS12, ciphers="AES128-SHA") as peer:
        ep = scan(peer, mode)
        seen = peer.summary()
    assert ep.tls_suite_check == "weak"
    assert ep.tls_weak_suites == WEAK_RSA
    # D-21: the stored suite and version are those of step one, unchanged by the verdict
    assert (ep.tls_version, ep.cipher_suite) == ("TLSv1.2", WEAK_RSA)
    assert peer.hellos("1.0") == 0 and peer.hellos("1.1") == 0, seen
    assert seen["accepted"] < 230, seen  # step one alone: about 169 connections


@pytest.mark.parametrize("mode", sorted(MODES))
def test_clean_needs_step_two_and_the_peer_sees_tls10_and_tls11_hellos(mode, monkeypatch):
    """The number of connections is not a constant: sslyze 6 probes one suite per connection (about 413 for both
    steps), sslyze 7 offers batches (about 33). What matters is that step two happened and cost connections, so
    the same server is also scanned with step two switched off, and the real run must be the larger one (D-63)."""
    with monkeypatch.context() as m:
        m.setattr(es, "_enumerate_legacy_versions", lambda *a, **k: ({}, None))
        with EmailPeer(mode) as reference_peer:
            reference = scan(reference_peer, mode)
            step_one_only = reference_peer.accepted
            assert reference_peer.hellos("1.0") == 0 and reference_peer.hellos("1.1") == 0
    assert reference.tls_suite_check is None  # without step two there is no verdict
    with EmailPeer(mode) as peer:
        ep = scan(peer, mode)
        seen = peer.summary()
    assert ep.tls_suite_check == "clean"
    assert ep.tls_weak_suites is None
    assert ep.tls_version == "TLSv1.3"
    assert peer.hellos("1.0") > 0 and peer.hellos("1.1") > 0, seen
    assert seen["accepted"] > step_one_only, (seen, step_one_only)  # step two cost connections


def test_weak_suite_offered_only_on_tls10_and_tls11_is_found_in_step_two_with_no_version():
    """A server that speaks only TLS 1.0/1.1 stores no version (step one accepts nothing), step two
    finds the weak suite: verdict weak with names, tls_version empty (D-40)."""
    with EmailPeer("implicit", ciphers="AES128-SHA:@SECLEVEL=0", **LEGACY_ONLY) as peer:
        ep = scan(peer, "implicit")
    assert ep.tls_suite_check == "weak"
    assert ep.tls_weak_suites == WEAK_RSA
    assert not ep.tls_version and not ep.cipher_suite


def test_clean_verdict_for_a_server_with_only_sound_suites_on_tls10_and_tls11_has_no_version():
    with EmailPeer("implicit", ciphers="ECDHE-RSA-AES128-SHA:@SECLEVEL=0", **LEGACY_ONLY) as peer:
        ep = scan(peer, "implicit")
    assert ep.tls_suite_check == "clean"
    assert not ep.tls_version


@pytest.mark.parametrize("mode", ["smtp", "imap", "pop3"])
def test_starttls_dialogue_modes_give_the_verdicts_of_implicit_tls(mode):
    with EmailPeer(mode, max_version=TLS12, ciphers="AES128-SHA") as weak:
        got_weak = scan(weak, mode)
    with EmailPeer(mode) as strong:
        got_clean = scan(strong, mode)
    assert (got_weak.tls_suite_check, got_clean.tls_suite_check) == ("weak", "clean")
    assert got_weak.sslyze_fallback is None and got_clean.sslyze_fallback is None


def test_starttls_not_offered_gives_a_row_without_a_verdict_and_no_second_step():
    """The server answers in plaintext and never offers STARTTLS: NULL, assessed as before, and no TLS 1.0 hello."""
    with EmailPeer("smtp", offer_starttls=False) as peer:
        ep = scan(peer, "smtp", timeout=3)
        seen = peer.summary()
    assert ep.tls_suite_check is None and ep.tls_weak_suites is None
    assert ep.tls_blocker_reason == "STARTTLS_NOT_OFFERED"
    assert peer.hellos("1.0") == 0 and peer.hellos("1.1") == 0, seen


def test_refused_port_gives_null_and_no_second_step():
    with EmailPeer("implicit") as peer:
        port = peer.port
    ep = es.scan_one_email("127.0.0.1", port, "SMTPS", None, 2)
    assert ep.tls_suite_check is None and ep.tls_weak_suites is None
    assert ep.tls_blocker_reason == "CONNECTION_REFUSED"


# ---------------------------------------------------------------------------
# Stubs at the sslyze result level (where the local OpenSSL cannot serve what is needed)
# ---------------------------------------------------------------------------
def _attempt(names=None, rejected=(), status="COMPLETED"):
    ok = es.ScanCommandAttemptStatusEnum.COMPLETED if status == "COMPLETED" else es.ScanCommandAttemptStatusEnum.ERROR
    accepted = [SimpleNamespace(cipher_suite=SimpleNamespace(name=n)) for n in (names or [])]
    refused = [SimpleNamespace(error_message=m) for m in rejected]
    return SimpleNamespace(
        status=ok, result=SimpleNamespace(accepted_cipher_suites=accepted, rejected_cipher_suites=refused)
    )


def _server_result(**attempts):
    scan_result = SimpleNamespace(**attempts)
    return SimpleNamespace(scan_status=es.ServerScanStatusEnum.COMPLETED, scan_result=scan_result)


class _StubScanner:
    """Answers step one (certificate, 1.2, 1.3) and step two (1.0, 1.1) from two prepared results."""

    step_one = None
    step_two = None  # a result, an exception to raise, or None for 'no result'
    requests: list = []

    def __init__(self, **kwargs):
        self._request = None

    def queue_scans(self, requests):
        self._request = requests[0]
        type(self).requests.append(self._request)

    def get_results(self):
        legacy = es.ScanCommand.TLS_1_0_CIPHER_SUITES in self._request.scan_commands
        out = type(self).step_two if legacy else type(self).step_one
        if isinstance(out, BaseException):
            raise out
        return iter([] if out is None else [out])


def _stub(monkeypatch, step_one, step_two):
    stub = type("Stub", (_StubScanner,), {"step_one": step_one, "step_two": step_two, "requests": []})
    monkeypatch.setattr(es, "SslyzeScanner", stub)
    return stub


def _step_one(names12=("TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256",), names13=("TLS_AES_256_GCM_SHA384",), rejected12=()):
    return _server_result(
        tls_1_2_cipher_suites=_attempt(names12, rejected12),
        tls_1_3_cipher_suites=_attempt(names13),
        certificate_info=_attempt(status="ERROR"),
    )


def _legacy(names10=(), names11=()):
    return _server_result(tls_1_0_cipher_suites=_attempt(names10), tls_1_1_cipher_suites=_attempt(names11))


def _scan_stub():
    return es.scan_one_email("127.0.0.1", 25, "SMTP-STARTTLS", SMTP_ENUM, 5)


def test_clean_with_all_four_commands_finished_and_nothing_flagged(monkeypatch):
    stub = _stub(monkeypatch, _step_one(), _legacy())
    ep = _scan_stub()
    assert ep.tls_suite_check == "clean"
    assert len(stub.requests) == 2  # step one, then step two


def test_weak_suite_only_on_tls10_with_sound_tls12_and_tls13_is_weak_and_the_row_is_unchanged(monkeypatch):
    _stub(monkeypatch, _step_one(), _legacy(names10=[WEAK_RSA]))
    weak = _scan_stub()
    _stub(monkeypatch, _step_one(), _legacy())
    clean = _scan_stub()
    assert (weak.tls_suite_check, weak.tls_weak_suites) == ("weak", WEAK_RSA)
    assert row_of(weak) == row_of(clean)  # D-21: only the verdict differs
    assert weak.cipher_suite == "TLS_AES_256_GCM_SHA384" and weak.tls_version == "TLSv1.3"


def test_weak_first_step_does_not_ask_for_tls10_and_tls11(monkeypatch):
    stub = _stub(monkeypatch, _step_one(names12=[WEAK_RSA]), _legacy())
    ep = _scan_stub()
    assert ep.tls_suite_check == "weak" and ep.tls_weak_suites == WEAK_RSA
    assert len(stub.requests) == 1


def test_missing_legacy_results_are_not_read_as_completed(monkeypatch):
    """A MagicMock result answers any attribute: its TLS 1.0 and 1.1 'attempts' are not COMPLETED."""
    mocked = MagicMock()
    mocked.scan_status = es.ServerScanStatusEnum.COMPLETED
    _stub(monkeypatch, _step_one(), mocked)
    ep = _scan_stub()
    assert ep.tls_suite_check is None
    _stub(monkeypatch, _step_one(), _server_result())  # no legacy attribute at all
    assert _scan_stub().tls_suite_check is None
    _stub(monkeypatch, _step_one(), _server_result(tls_1_0_cipher_suites=_attempt([]), tls_1_1_cipher_suites=_attempt(status="ERROR")))
    assert _scan_stub().tls_suite_check is None  # one of the two did not complete


def test_stalled_second_step_raising_leaves_the_row_equal_with_verdict_null(monkeypatch):
    _stub(monkeypatch, _step_one(), _legacy())
    reference = _scan_stub()
    for failure in (None, RuntimeError("boom"), TimeoutError("late")):
        _stub(monkeypatch, _step_one(), failure)
        ep = _scan_stub()
        assert ep.tls_suite_check is None and ep.tls_weak_suites is None, failure
        assert row_of(ep) == row_of(reference), failure
        assert ep.sslyze_fallback is None  # D-46: the row of step one is kept, never replaced by a fallback row


def test_a_command_whose_probe_timed_out_is_not_a_finished_command(monkeypatch):
    """sslyze counts a timed-out handshake as a rejected suite and still reports COMPLETED."""
    timed_out = ["Connection to server timed out during the TLS handshake"]
    stub = _stub(monkeypatch, _step_one(rejected12=timed_out), _legacy())
    ep = _scan_stub()
    assert ep.tls_suite_check is None  # not clean: a weak suite may sit behind the stalled probes
    assert len(stub.requests) == 1  # and no second step
    # the stored fields keep what the accepted suites show, as before
    assert (ep.tls_version, ep.cipher_suite) == ("TLSv1.3", "TLS_AES_256_GCM_SHA384")


def test_a_weak_suite_seen_in_a_command_with_a_timed_out_probe_is_still_weak(monkeypatch):
    timed_out = ["Connection to server timed out during the TLS handshake"]
    stub = _stub(monkeypatch, _step_one(names12=[WEAK_RSA], rejected12=timed_out), _legacy())
    ep = _scan_stub()
    assert (ep.tls_suite_check, ep.tls_weak_suites) == ("weak", WEAK_RSA)
    assert len(stub.requests) == 1


# ---------------------------------------------------------------------------
# D-46: a slow server never loses a field it stores today
# ---------------------------------------------------------------------------
def _stall_probes(phase, hello, index):
    """Every sslyze per-suite probe (two suites or fewer) stalls; the connectivity test and a stdlib handshake pass."""
    return phase == "hello" and hello is not None and hello["ciphers"] <= 2


@pytest.mark.parametrize("mode", ["smtp", "implicit"])
def test_stalled_sslyze_that_answers_one_handshake_keeps_suite_and_certificate_with_verdict_null(mode, short_deadline):
    with EmailPeer(mode, stall=_stall_probes) as peer:
        t0 = time.monotonic()
        ep = scan(peer, mode, timeout=30)  # a per-connection timeout far beyond the deadline
        elapsed = time.monotonic() - t0
        seen = peer.summary()
    assert elapsed < short_deadline + MARGIN, elapsed
    assert elapsed >= short_deadline - 4.0 - 1.0, elapsed  # step one really ran into its cut at 6 s
    # the single handshake of the fallback gave version, suite and certificate (the fields of D-46) ...
    assert ep.tls_version and ep.cipher_suite
    assert ep.cert_subject and ep.cert_issuer and ep.cert_pubkey_alg and ep.cert_sig_alg
    assert not ep.scan_error and not ep.tls_blocker_reason
    # ... recorded as a fallback row, with no verdict and no names
    assert ep.sslyze_fallback == "no_connectivity"
    assert ep.tls_suite_check is None and ep.tls_weak_suites is None
    assert seen["stalled"] > 0 and peer.hellos("1.0") == 0, seen


def test_stalled_second_step_keeps_the_row_of_step_one_field_for_field(short_deadline):
    state = {"stall": False}

    def stall(phase, hello, index):
        return state["stall"] and phase == "hello" and hello is not None and hello["max"] in ("1.0", "1.1")

    with EmailPeer("smtp", stall=stall) as peer:
        reference = scan(peer, "smtp", timeout=30)
        state["stall"] = True
        t0 = time.monotonic()
        slow = scan(peer, "smtp", timeout=30)
        elapsed = time.monotonic() - t0
        seen = peer.summary()
    assert reference.tls_suite_check == "clean"
    assert slow.tls_suite_check is None and slow.tls_weak_suites is None
    assert row_of(slow) == row_of(reference)
    assert slow.sslyze_fallback is None
    assert elapsed < short_deadline + MARGIN, elapsed
    assert seen["stalled"] > 0 and peer.hellos("1.0") > 0, seen


def test_stalled_one_tls_command_gives_the_row_of_head_and_verdict_null(short_deadline):
    """A stall in the TLS 1.3 command: its probes time out (sslyze reads them as rejected). The version
    and suite are those of TLS 1.2, as before; the verdict is NULL (never clean) and no second step runs."""

    def stall(phase, hello, index):
        # Every TLS 1.3-only hello after the two of sslyze's connectivity test. sslyze 6 probes TLS 1.3 one
        # suite per hello and sslyze 7 in batches, so the size of the hello says nothing about which version
        # is being enumerated (D-63); its place in the sequence does.
        return phase == "hello" and hello is not None and hello["max"] == "1.3-only" and index > 2

    with EmailPeer("smtp", stall=stall) as peer:
        ep = scan(peer, "smtp", timeout=1)
        seen = peer.summary()
    assert ep.tls_version == "TLSv1.2" and ep.cipher_suite
    assert ep.cert_subject
    assert ep.tls_suite_check is None
    assert peer.hellos("1.0") == 0, seen


# ---------------------------------------------------------------------------
# D-42: one deadline for the whole check of a port
# ---------------------------------------------------------------------------
def _stall_before_greeting(phase, hello, index):
    return phase == "connect"


def _stall_after_greeting(phase, hello, index):
    return phase == "greeting"


def _stall_every_hello(phase, hello, index):
    return phase == "hello"


@pytest.mark.parametrize(
    "mode,stall",
    [
        ("smtp", _stall_before_greeting),
        ("smtp", _stall_after_greeting),
        ("smtp", _stall_every_hello),
        ("implicit", _stall_every_hello),
        ("imap", _stall_after_greeting),
        ("pop3", _stall_before_greeting),
    ],
    ids=["smtp-before-greeting", "smtp-after-greeting", "smtp-hello", "implicit-hello", "imap-after-greeting",
         "pop3-before-greeting"],
)
def test_deadline_bounds_the_whole_check_of_a_port_whatever_stalls(mode, stall, short_deadline):
    with EmailPeer(mode, stall=stall) as peer:
        t0 = time.monotonic()
        ep = scan(peer, mode, timeout=30)  # per-connection timeout far beyond the deadline
        elapsed = time.monotonic() - t0
    assert elapsed < short_deadline + MARGIN, elapsed
    # nothing answered, so there is nothing to keep: a timeout row, no verdict
    assert ep.tls_suite_check is None and ep.tls_weak_suites is None
    assert ep.tls_blocker_reason == "TIMEOUT" or ep.scan_error, (ep.tls_blocker_reason, ep.scan_error)
    assert ep.sslyze_fallback == "no_connectivity"


def test_deadline_is_measured_from_the_start_of_the_port_and_covers_the_fallback_too(short_deadline):
    """Step one is cut at deadline - reserve and the fallback gets the reserve: the total stays at the deadline."""
    with EmailPeer("implicit", stall=_stall_every_hello) as peer:
        t0 = time.monotonic()
        scan(peer, "implicit", timeout=30)
        elapsed = time.monotonic() - t0
    assert short_deadline - 1.0 <= elapsed < short_deadline + MARGIN, elapsed


def test_deadline_reserve_is_a_quarter_of_the_deadline_at_most(monkeypatch):
    assert es._fallback_reserve() == es.EMAIL_FALLBACK_RESERVE_SECONDS
    monkeypatch.setattr(es, "EMAIL_PORT_DEADLINE_SECONDS", 8.0)
    assert es._fallback_reserve() == 2.0
    monkeypatch.undo()
    # the shipped values: a normal server (about 413 connections, 100 ms link, 0.5 s each, two at a time)
    # needs about 104 s
    assert es.EMAIL_PORT_DEADLINE_SECONDS == 240.0 and es.EMAIL_FALLBACK_RESERVE_SECONDS == 20.0
    assert es.EMAIL_PORT_DEADLINE_SECONDS > 2 * (415 * 0.5 / 2)


def _seven_ports(peers, monkeypatch):
    table = []
    for peer, mode in peers:
        label, enum = MODES[mode]
        table.append((peer.port, label, label, enum))
    monkeypatch.setattr(es, "EMAIL_PORTS", table)


def _workers_alive(name: str = "quirk-email-sslyze") -> int:
    return sum(1 for t in threading.enumerate() if t.name == name)


def test_deadline_seven_ports_of_one_host_all_stalled_through_scan_email_targets(monkeypatch, short_deadline):
    modes = ["smtp", "implicit", "smtp", "imap", "implicit", "pop3", "implicit"]
    peers = [EmailPeer(m, stall=_stall_probes) for m in modes]
    try:
        _seven_ports(list(zip(peers, modes)), monkeypatch)
        t0 = time.monotonic()
        rows = es.scan_email_targets(["127.0.0.1"], 30)
        elapsed = time.monotonic() - t0
        alive_after = _workers_alive()
    finally:
        for p in peers:
            p.close()
    assert len(rows) == 7
    # all seven ports ran at the same time (a pool of seven), so seven deadlines cost one
    assert elapsed < short_deadline + MARGIN, elapsed
    for ep in rows:
        assert ep.tls_version and ep.cipher_suite and ep.cert_subject, ep.port  # D-46 on every port
        assert ep.tls_suite_check is None
    # D-57: one host keeps at most EMAIL_MAX_SSLYZE_PER_HOST sslyze workers; the stalled server is named for
    # the ports that ran sslyze, and the others say no worker was free (never "the server stalled")
    reasons = sorted(ep.sslyze_fallback for ep in rows)
    assert reasons.count("no_connectivity") == es.EMAIL_MAX_SSLYZE_PER_HOST, reasons
    assert reasons.count("no_sslyze_slot") == 7 - es.EMAIL_MAX_SSLYZE_PER_HOST, reasons
    # what was left behind: at most the host's share of sslyze workers (the slots bound it, next test)
    assert alive_after <= es.EMAIL_MAX_SSLYZE_PER_HOST
    assert _workers_alive("quirk-email-fallback") == 0  # a fallback handshake ends at once


def test_left_workers_are_bounded_by_slots_however_many_ports_stall(monkeypatch, short_deadline):
    """Six stalled ports, two slots: never more than two sslyze scans RUNNING at once (counted from the
    first call into sslyze to the end of its results); the others record no sslyze result inside their own
    deadline and still answer with one handshake."""
    monkeypatch.setattr(es, "_SSLYZE_SLOTS", threading.BoundedSemaphore(2))
    monkeypatch.setattr(es, "_FALLBACK_SLOTS", threading.BoundedSemaphore(6))
    real = es.SslyzeScanner
    lock = threading.Lock()
    running = {"now": 0, "peak": 0, "started": 0}

    class Counting:
        def __init__(self, **kwargs):
            self._real = real(**kwargs)

        def queue_scans(self, requests):
            self._real.queue_scans(requests)

        def get_results(self):
            with lock:
                running["now"] += 1
                running["started"] += 1
                running["peak"] = max(running["peak"], running["now"])
            try:
                yield from self._real.get_results()
            finally:
                with lock:
                    running["now"] -= 1

    monkeypatch.setattr(es, "SslyzeScanner", Counting)
    modes = ["implicit"] * 6
    peers = [EmailPeer(m, stall=_stall_probes) for m in modes]
    try:
        _seven_ports(list(zip(peers, modes)), monkeypatch)
        t0 = time.monotonic()
        rows = es.scan_email_targets(["127.0.0.1"], 30)
        elapsed = time.monotonic() - t0
    finally:
        for p in peers:
            p.close()
    assert len(rows) == 6
    assert running["peak"] <= 2, running  # never more sslyze scans than slots, whatever number of ports stall
    assert running["started"] == 2, running  # the four others found no free slot inside their deadline
    assert elapsed < short_deadline + MARGIN, elapsed
    assert all(ep.tls_version and ep.cipher_suite for ep in rows)
    # the two that ran name the stalled server; the four that found no free worker say so (D-57)
    reasons = sorted(ep.sslyze_fallback for ep in rows)
    assert reasons == ["no_connectivity"] * 2 + ["no_sslyze_slot"] * 4, reasons


def test_a_slot_is_returned_only_when_the_worker_really_ends():
    slots = threading.BoundedSemaphore(1)
    release = threading.Event()
    with pytest.raises(es._WorkerTimeout):
        es._run_in_daemon(lambda: release.wait(30), 0.3, slots)
    # the worker is still running and still holds the slot: a second one cannot start
    with pytest.raises(es._WorkerTimeout):
        es._run_in_daemon(lambda: 1, 0.2, slots)
    release.set()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            assert es._run_in_daemon(lambda: 7, 1.0, slots) == 7
            break
        except es._WorkerTimeout:
            time.sleep(0.05)
    else:
        pytest.fail("the slot was never returned")


def test_run_in_daemon_hands_the_workers_exception_to_the_caller():
    with pytest.raises(ConnectionRefusedError):
        es._run_in_daemon(lambda: (_ for _ in ()).throw(ConnectionRefusedError()), 2.0, threading.BoundedSemaphore(1))


# ---------------------------------------------------------------------------
# D-42: the process exits while a peer stalls
# ---------------------------------------------------------------------------
_CHILD = """
import json, sys, time, warnings
warnings.simplefilter("ignore")
import quirk.scanner.email_scanner as es
ports = json.loads(sys.argv[1])
es.EMAIL_PORT_DEADLINE_SECONDS = float(sys.argv[2])
es.EMAIL_PORTS = [(p, "SMTPS", "SMTPS", None) for p in ports]
t0 = time.monotonic()
rows = es.scan_email_targets(["127.0.0.1"], 60)
print(json.dumps({"seconds": time.monotonic() - t0, "n": len(rows),
                  "blockers": sorted(str(r.tls_blocker_reason) for r in rows)}))
sys.stdout.flush()
"""


def test_process_exits_with_code_0_while_peers_never_answer(tmp_path):
    script = tmp_path / "scan_a_silent_peer.py"
    script.write_text(_CHILD)
    peers = [EmailPeer("implicit", stall=_stall_every_hello, stall_cap=300) for _ in range(3)]
    try:
        t0 = time.monotonic()
        proc = run_fork_safe(
            [sys.executable, str(script), json.dumps([p.port for p in peers]), "6"], timeout=90,
        )
        wall = time.monotonic() - t0
        stalled = sum(p.summary()["stalled"] for p in peers)
    finally:
        for p in peers:
            p.close()
    assert proc.returncode == 0, (proc.returncode, proc.stderr[-500:])
    # the scan returned at its deadline (6 s) and the interpreter then left with daemon threads
    # still stuck in sslyze: the whole process took far less than the 60 s connection timeout
    assert wall < 6 + 30, wall
    last = json.loads(proc.stdout.strip().splitlines()[-1])
    assert last["n"] == 3 and last["seconds"] < 6 + MARGIN, last
    assert stalled > 0
