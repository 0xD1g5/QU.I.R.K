"""Phase 278-09b D-61: a mail port that is limiting connections is not an observation.

A Postfix port under a connection rate limit let sslyze's connectivity test through and then refused every probe.
sslyze reported the scan COMPLETED with nothing accepted, and the scanner stored a row with no version, no verdict,
no scan_error and no blocker. ``evidence.py`` counts such a row as "STARTTLS missing" (or "plaintext" on 465): a charge for
something nobody observed, with no finding.

Rule: when sslyze connected but no TLS version command (1.2, 1.3) ended conclusively and no suite was accepted,
``_scan_one_sslyze_email`` returns to the built-in check with the reason ``not_conclusive``, inside the port deadline.
A server that conclusively refuses 1.2 and 1.3 and speaks only 1.0/1.1 (D-40), one that accepted a suite in either
version, STARTTLS not offered and a normal server are unchanged. The built-in check records a refused greeting (an SMTP
4xx, an IMAP BYE, a POP3 -ERR) or a drop before the greeting as ``NOT_ANSWERED``, an unanswered probe like a timeout: it
charges nothing, raises nothing and closes nothing.
"""
from __future__ import annotations

import socket
import struct
import threading
import time
from datetime import datetime
from types import SimpleNamespace

import pytest

import quirk.scanner.email_scanner as es
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.intelligence.evidence import build_evidence_summary, is_unanswered_email_probe
from quirk.intelligence.scoring import compute_readiness_score
from quirk.models import CryptoEndpoint
from quirk.scanner.sslyze_compat import FALLBACK_NOT_CONCLUSIVE
from tests.email_tls_helpers import EmailPeer
from tests.test_email_suite_check_278 import (
    IMAP_ENUM,
    LEGACY_ONLY,
    MODES,
    POP3_ENUM,
    SMTP_ENUM,
    WEAK_RSA,
    _attempt,
    _legacy,
    _server_result,
    _step_one,
    _stub,
)

GREETING = {
    ("smtp", "421"): b"421 4.7.0 mail.test Error: too much mail from 127.0.0.1\r\n",
    ("imap", "bye"): b"* BYE too many connections from your address\r\n",
    ("pop3", "err"): b"-ERR [SYS/TEMP] too many connections\r\n",
}
RESET_MESSAGES = ["Server rejected the connection"]
TIMED_OUT = ["Connection to server timed out during the TLS handshake"]
ALERT = ["TLS alert: handshake failure"]


class ThrottledPeer(EmailPeer):
    """A mail server that serves its first ``limit_after`` connections and then refuses the rest.

    ``style``: ``greeting`` sends the family's refusal as the greeting, ``drop`` closes before any greeting.
    """

    def __init__(self, mode, *, limit_after=2, style="greeting", **kw):
        self.limit_after = limit_after
        self.style = style
        super().__init__(mode, **kw)

    def _starttls_dialogue(self, conn, rec):
        if rec["index"] > self.limit_after:
            if self.style == "greeting":
                key = {"smtp": ("smtp", "421"), "imap": ("imap", "bye"), "pop3": ("pop3", "err")}[self.mode]
                conn.sendall(GREETING[key])
            return False
        return super()._starttls_dialogue(conn, rec)


def scan(peer, mode, timeout=3):
    label, enum = MODES[mode]
    return es.scan_one_email(peer.host, peer.port, label, enum, timeout)


def _tls_row(host):
    return CryptoEndpoint(host=host, port=443, protocol="TLS", tls_version="TLSv1.3", cipher_suite="TLS_AES_256_GCM_SHA384",
                          tls_pfs_supported=True, scanned_at=datetime(2026, 12, 28), tls_supported_versions="TLSv1.3",
                          cert_pubkey_alg="EC", cert_pubkey_size=256, cert_sig_alg="sha256")


def _mail(port, label, **kw):
    return CryptoEndpoint(host="m.test", port=port, protocol=label, service_detail=f"{label}:{port}",
                          scanned_at=datetime(2026, 12, 28), **kw)


def _estate(extra=()):
    good = _mail(587, "SMTP-STARTTLS", tls_version="TLSv1.3", cipher_suite="TLS_AES_256_GCM_SHA384",
                 tls_pfs_supported=True, tls_suite_check="clean")
    rows = [_tls_row("a.test"), _tls_row("b.test"), good, *extra]
    findings = derive_report_findings(rows)
    evidence = build_evidence_summary(rows, findings)
    return compute_readiness_score(evidence, profile="balanced"), evidence, findings


def _as_row(ep, port, label):
    """The scanner's row, moved onto a fixed host:port so it can sit in a small estate."""
    fields = {c.name: getattr(ep, c.name) for c in CryptoEndpoint.__table__.columns if c.name != "id"}
    fields.update(host="m.test", port=port, protocol=label, service_detail=f"{label}:{port}",
                  scanned_at=datetime(2026, 12, 28))
    return CryptoEndpoint(**fields)


# ----------------------------------------------------------------------------- the hole, with real sslyze
@pytest.mark.parametrize("mode,style", [("smtp", "greeting"), ("smtp", "drop"), ("imap", "greeting"),
                                        ("imap", "drop"), ("pop3", "greeting"), ("pop3", "drop")])
def test_a_port_that_starts_limiting_after_the_first_connections_is_not_a_row_without_a_reason(mode, style):
    with ThrottledPeer(mode, style=style) as peer:
        ep = scan(peer, mode)
    # the fallback ran, because sslyze finished nothing conclusive, and it says so
    assert ep.sslyze_fallback == FALLBACK_NOT_CONCLUSIVE
    # the built-in check was refused its greeting too: an unanswered probe, never a scan_error or a bare row
    assert ep.tls_blocker_reason == "NOT_ANSWERED"
    assert ep.scan_error is None
    assert not ep.tls_version and ep.tls_suite_check is None
    assert is_unanswered_email_probe(ep)


@pytest.mark.parametrize("mode,style", [("smtp", "greeting"), ("smtp", "drop"), ("imap", "greeting"), ("pop3", "drop")])
def test_the_throttled_row_charges_nothing_raises_nothing_and_changes_no_score(mode, style):
    base_score, base_ev, base_findings = _estate()
    label, _ = MODES[mode]
    with ThrottledPeer(mode, style=style) as peer:
        ep = scan(peer, mode)
    port = {"smtp": 25, "imap": 143, "pop3": 110}[mode]
    score, ev, findings = _estate([_as_row(ep, port, label)])
    assert ev["motion_email_starttls_missing_count"] == 0
    assert ev["motion_email_plaintext_count"] == 0
    assert ev["scan_error"]["count"] == 0
    assert score["score"] == base_score["score"]
    assert [f["title"] for f in findings] == [f["title"] for f in base_findings]


def test_the_throttled_row_never_closes_a_finding(tmp_path):
    from tests.test_email_closure_not_tls_row_278 import HIGH, S1, S2, mail, ports, scan as closure_scan
    from quirk.db import init_db
    db = str(tmp_path / "q.db")
    init_db(db)
    closure_scan(db, S1, 0, [mail(25, weak=True)])
    assert ports(db, S1, HIGH, "open") == {25}
    with ThrottledPeer("smtp") as peer:
        ep = scan(peer, "smtp")
    row = _as_row(ep, 25, "SMTP-STARTTLS")
    closure_scan(db, S2, 1, [row])
    assert ports(db, S2, HIGH, "closed") == set()
    assert ports(db, S2, HIGH, "not_observed") == {25}


# ----------------------------------------------------------------------------- the rule, at the sslyze result level
def _failed_step_one(rejected):
    return _server_result(
        tls_1_2_cipher_suites=_attempt([], rejected),
        tls_1_3_cipher_suites=_attempt([], rejected),
        certificate_info=_attempt(status="ERROR"),
    )


@pytest.mark.parametrize("why,step", [
    ("timed out", _failed_step_one(TIMED_OUT)),
    ("reset with nothing accepted to confirm against", _failed_step_one(RESET_MESSAGES)),
    ("both commands errored", _server_result(tls_1_2_cipher_suites=_attempt(status="ERROR"),
                                             tls_1_3_cipher_suites=_attempt(status="ERROR"),
                                             certificate_info=_attempt(status="ERROR"))),
    ("no result attributes", _server_result()),
])
def test_nothing_concluded_and_nothing_accepted_returns_to_the_builtin_check(monkeypatch, why, step):
    stub = _stub(monkeypatch, step, _legacy())
    with EmailPeer("smtp") as peer:
        ep = es.scan_one_email(peer.host, peer.port, "SMTP-STARTTLS", SMTP_ENUM, 3)
    assert ep.sslyze_fallback == FALLBACK_NOT_CONCLUSIVE, why
    assert len(stub.requests) == 1, "no second step (TLS 1.0/1.1) on a port that concluded nothing"
    # the one built-in handshake saw the server: version and suite stored, no verdict
    assert ep.tls_version and ep.tls_suite_check is None
    assert ep.tls_blocker_reason is None and ep.scan_error is None


def test_a_server_that_conclusively_refuses_1_2_and_1_3_and_speaks_only_1_0_is_not_such_a_row(monkeypatch):
    """D-40: both commands ended with TLS alerts. No fallback; step two runs; the verdict and the empty version stay."""
    stub = _stub(monkeypatch, _failed_step_one(ALERT), _legacy(names10=[WEAK_RSA]))
    ep = es.scan_one_email("127.0.0.1", 25, "SMTP-STARTTLS", SMTP_ENUM, 3)
    assert ep.sslyze_fallback is None
    assert len(stub.requests) == 2
    assert ep.tls_suite_check == "weak" and ep.tls_weak_suites == WEAK_RSA
    assert not ep.tls_version


def test_the_real_legacy_only_server_is_unchanged():
    with EmailPeer("implicit", ciphers="AES128-SHA:@SECLEVEL=0", **LEGACY_ONLY) as peer:
        ep = es.scan_one_email(peer.host, peer.port, "SMTPS", None, 3)
    assert ep.sslyze_fallback is None
    assert ep.tls_suite_check == "weak" and not ep.tls_version


@pytest.mark.parametrize("which", ["1.2 accepted, 1.3 errored", "1.3 accepted, 1.2 errored"])
def test_a_suite_accepted_in_one_version_while_the_other_command_failed_is_kept(monkeypatch, which):
    if which.startswith("1.2"):
        step = _server_result(tls_1_2_cipher_suites=_attempt(["TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256"]),
                              tls_1_3_cipher_suites=_attempt(status="ERROR"), certificate_info=_attempt(status="ERROR"))
    else:
        step = _server_result(tls_1_2_cipher_suites=_attempt(status="ERROR"),
                              tls_1_3_cipher_suites=_attempt(["TLS_AES_256_GCM_SHA384"]),
                              certificate_info=_attempt(status="ERROR"))
    _stub(monkeypatch, step, _legacy())
    ep = es.scan_one_email("127.0.0.1", 25, "SMTP-STARTTLS", SMTP_ENUM, 3)
    assert ep.sslyze_fallback is None
    assert ep.tls_version in ("TLSv1.2", "TLSv1.3")
    assert ep.tls_suite_check is None  # one command did not finish: no verdict, as before


def test_a_suite_accepted_while_both_commands_stayed_unfinished_is_kept(monkeypatch):
    """TLS 1.2 accepted a suite but had timed-out probes, and TLS 1.3 errored: neither command finished, yet the
    port was observed (a version and a suite are stored today, with the verdict NULL). Not a row to replace."""
    step = _server_result(
        tls_1_2_cipher_suites=_attempt(["TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256"], TIMED_OUT),
        tls_1_3_cipher_suites=_attempt(status="ERROR"),
        certificate_info=_attempt(status="ERROR"),
    )
    _stub(monkeypatch, step, _legacy())
    ep = es.scan_one_email("127.0.0.1", 25, "SMTP-STARTTLS", SMTP_ENUM, 3)
    assert ep.sslyze_fallback is None
    assert (ep.tls_version, ep.tls_suite_check) == ("TLSv1.2", None)


def test_a_suite_accepted_beside_timed_out_probes_is_kept(monkeypatch):
    stub = _stub(monkeypatch, _step_one(rejected12=TIMED_OUT), _legacy())
    ep = es.scan_one_email("127.0.0.1", 25, "SMTP-STARTTLS", SMTP_ENUM, 3)
    assert ep.sslyze_fallback is None and ep.tls_version == "TLSv1.3"
    assert len(stub.requests) == 1


def test_starttls_not_offered_is_unchanged():
    with EmailPeer("smtp", offer_starttls=False) as peer:
        ep = scan(peer, "smtp")
    assert ep.tls_blocker_reason == "STARTTLS_NOT_OFFERED"
    assert ep.sslyze_fallback != FALLBACK_NOT_CONCLUSIVE


def test_a_normal_server_costs_no_extra_connection_and_records_no_fallback(monkeypatch):
    """No count is hard-coded (sslyze 6 needs about 413 connections for both steps, sslyze 7 about 33, D-63).
    The same server is scanned once with the confirmation switched off and the built-in check forbidden: that
    is a run with nothing extra in it. A normal server must cost exactly as many connections."""
    def forbidden(*a, **k):
        raise AssertionError("the built-in check must not run for a normal server")

    with monkeypatch.context() as m:
        m.setattr(es, "settle_doubts", lambda *a, **k: {})
        m.setattr(es, "_fallback_before_deadline", forbidden)
        with EmailPeer("smtp") as reference_peer:
            reference = scan(reference_peer, "smtp")
            reference_accepted = reference_peer.accepted
    assert reference.tls_suite_check == "clean"
    with EmailPeer("smtp") as peer:
        ep = scan(peer, "smtp")
        accepted = peer.accepted
        step_two_seen = peer.hellos("1.0") > 0 and peer.hellos("1.1") > 0
    assert ep.sslyze_fallback is None and ep.tls_suite_check == "clean"
    assert step_two_seen  # both steps ran
    assert accepted == reference_accepted, (accepted, reference_accepted)


# ----------------------------------------------------------------------------- inside the port deadline
def test_the_fallback_runs_inside_the_port_deadline(monkeypatch):
    """Step one concluded nothing and the built-in check then stalls: the port ends at the deadline, not later."""
    monkeypatch.setattr(es, "EMAIL_PORT_DEADLINE_SECONDS", 8.0)
    _stub(monkeypatch, _failed_step_one(TIMED_OUT), _legacy())

    def stall_connect(phase, hello, index):
        return phase == "connect"

    with EmailPeer("smtp", stall=stall_connect, stall_cap=40.0) as peer:
        t0 = time.monotonic()
        ep = es.scan_one_email(peer.host, peer.port, "SMTP-STARTTLS", SMTP_ENUM, 30)
        took = time.monotonic() - t0
    assert took < 8.0 + 5.0, took
    assert ep.sslyze_fallback == FALLBACK_NOT_CONCLUSIVE
    assert ep.tls_blocker_reason == "TIMEOUT"  # the fallback's own outcome stands
    assert is_unanswered_email_probe(ep)


def test_a_failed_fallback_keeps_its_own_blocker(monkeypatch):
    _stub(monkeypatch, _failed_step_one(TIMED_OUT), _legacy())
    with EmailPeer("smtp") as peer:
        port = peer.port
    ep = es.scan_one_email("127.0.0.1", port, "SMTP-STARTTLS", SMTP_ENUM, 2)  # nothing listens now
    assert ep.sslyze_fallback == FALLBACK_NOT_CONCLUSIVE
    assert ep.tls_blocker_reason == "CONNECTION_REFUSED"


# ----------------------------------------------------------------------------- what the built-in check records
def _serve_text(greeting, then=None):
    import socket
    import threading
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(8)
    stop = threading.Event()

    def run():
        srv.settimeout(0.2)
        while not stop.is_set():
            try:
                c, _ = srv.accept()
            except OSError:
                continue
            try:
                if greeting:
                    c.sendall(greeting)
                if then:
                    c.recv(256)
                    c.sendall(then)
            except OSError:
                pass
            finally:
                c.close()

    t = threading.Thread(target=run, daemon=True)
    t.start()

    def close():
        stop.set()
        t.join(3)
        srv.close()

    return srv.getsockname()[1], close


@pytest.mark.parametrize("label,greeting", [
    ("SMTP-STARTTLS", b"421 4.7.0 too many connections\r\n"),
    ("SMTP-STARTTLS", b"450 4.3.2 try again later\r\n"),
    ("SMTP-STARTTLS", b""),                                      # a drop before the banner
    ("IMAP-STARTTLS", b"* BYE too many connections\r\n"),
    ("IMAP-STARTTLS", b""),
    ("POP3-STARTTLS", b"-ERR too many connections\r\n"),
    ("POP3-STARTTLS", b""),
])
def test_the_builtin_check_records_a_refused_greeting_or_a_drop_as_not_answered(label, greeting):
    port, close = _serve_text(greeting)
    try:
        ep = es._scan_one_fallback_email("127.0.0.1", port, label, 2)
    finally:
        close()
    assert ep.tls_blocker_reason == "NOT_ANSWERED", (label, greeting, ep.scan_error)
    assert ep.scan_error is None and not ep.tls_version
    assert is_unanswered_email_probe(_as_row(ep, 25, label))


@pytest.mark.parametrize("label,greeting", [
    ("SMTP-STARTTLS", b"554 5.7.1 no SMTP service here\r\n"),   # a permanent refusal keeps its scan_error
])
def test_a_permanent_refusal_of_the_greeting_keeps_its_scan_error(label, greeting):
    port, close = _serve_text(greeting)
    try:
        ep = es._scan_one_fallback_email("127.0.0.1", port, label, 2)
    finally:
        close()
    assert ep.scan_error and ep.tls_blocker_reason is None


def test_a_transient_ehlo_reply_after_a_good_greeting_keeps_its_scan_error_phase_265_wr03():
    port, close = _serve_text(b"220 mail.test ESMTP\r\n", then=b"421 4.7.0 too many connections\r\n")
    try:
        ep = es._scan_one_fallback_email("127.0.0.1", port, "SMTP-STARTTLS", 2)
    finally:
        close()
    assert ep.scan_error and ep.tls_blocker_reason is None


# ----------------------------------------------------------------------------- a dropped built-in check
class _Dropper:
    """Accepts every connection, optionally sends ``say``, then ends it with a close or a TCP reset."""

    def __init__(self, reset, say=b""):
        self.srv = socket.create_server(("127.0.0.1", 0))
        self.port = self.srv.getsockname()[1]
        self.reset, self.say = reset, say
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while True:
            try:
                conn, _ = self.srv.accept()
            except OSError:
                return
            with conn:
                try:
                    if self.say:
                        conn.sendall(self.say)
                    conn.settimeout(0.3)
                    try:
                        conn.recv(4096)
                    except OSError:
                        pass
                    if self.reset:
                        conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                except OSError:
                    pass

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        try:
            socket.create_connection(("127.0.0.1", self.port), 1).close()
        except OSError:
            pass
        self.srv.close()


ALL_LABELS = [("SMTP-STARTTLS", 25), ("IMAP-STARTTLS", 143), ("POP3-STARTTLS", 110),
              ("SMTPS", 465), ("IMAPS", 993), ("POP3S", 995)]


@pytest.mark.parametrize("reset", [False, True], ids=["close", "reset"])
@pytest.mark.parametrize("label,port", ALL_LABELS)
def test_a_drop_after_an_inconclusive_sslyze_run_is_not_an_observation(monkeypatch, label, port, reset):
    """D-61 on every mail label: sslyze concluded nothing and the built-in check was dropped too."""
    _stub(monkeypatch, _failed_step_one(RESET_MESSAGES), _legacy())
    with _Dropper(reset) as peer:
        ep = es.scan_one_email("127.0.0.1", peer.port, label, None, 3)
    assert ep.sslyze_fallback == FALLBACK_NOT_CONCLUSIVE
    assert (ep.tls_blocker_reason, ep.scan_error) == ("NOT_ANSWERED", None)
    base, _, base_findings = _estate()
    score, ev, findings = _estate([_as_row(ep, port, label)])
    assert score["score"] == base["score"]
    assert ev["scan_error"]["count"] == ev["motion_email_plaintext_count"] == 0
    assert [f["title"] for f in findings] == [f["title"] for f in base_findings]


@pytest.mark.parametrize("label", ["SMTPS", "IMAPS", "POP3S"])
def test_a_drop_keeps_its_scan_error_when_sslyze_failed_for_another_reason(monkeypatch, label):
    """Phase 265 D-05 stays: only a run that connected and concluded nothing makes the drop a non-answer."""
    def no_connectivity(*a, outcome=None, **k):
        outcome.reason = "no_connectivity"
        return None
    monkeypatch.setattr(es, "_scan_one_sslyze_email", no_connectivity)
    with _Dropper(True) as peer:
        ep = es.scan_one_email("127.0.0.1", peer.port, label, None, 3)
    assert ep.scan_error and ep.tls_blocker_reason is None


def test_a_server_that_speaks_keeps_its_scan_error_after_an_inconclusive_run(monkeypatch):
    _stub(monkeypatch, _failed_step_one(RESET_MESSAGES), _legacy())
    with _Dropper(False, say=b"554 5.7.1 no service for you\r\n") as peer:
        ep = es.scan_one_email("127.0.0.1", peer.port, "SMTP-STARTTLS", SMTP_ENUM, 3)
    assert ep.sslyze_fallback == FALLBACK_NOT_CONCLUSIVE
    assert ep.scan_error and ep.tls_blocker_reason is None


def test_a_failed_confirmation_with_nothing_accepted_returns_to_the_builtin_check(monkeypatch):
    _stub(monkeypatch, _failed_step_one(RESET_MESSAGES), _legacy())
    monkeypatch.setattr(es, "per_command_from_readings", lambda *a: 1 / 0)
    with _Dropper(False) as peer:
        ep = es.scan_one_email("127.0.0.1", peer.port, "SMTPS", None, 3)
    assert ep.sslyze_fallback == FALLBACK_NOT_CONCLUSIVE and ep.tls_blocker_reason == "NOT_ANSWERED"


# ----------------------------------------------------------------------------- implicit TLS, with real sslyze
class ThrottledImplicitPeer(EmailPeer):
    """Implicit TLS: the first ``limit_after`` connections are served, every later one is ended before a handshake."""

    def __init__(self, *, limit_after=2, reset=False, **kw):
        self.limit_after, self.reset = limit_after, reset
        super().__init__("implicit", **kw)

    def _serve_one(self, conn, rec):
        if rec["index"] <= self.limit_after:
            return super()._serve_one(conn, rec)
        try:
            if self.reset:
                conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            conn.close()
        finally:
            with self._lock:
                self.live -= 1


@pytest.mark.parametrize("reset", [False, True], ids=["close", "reset"])
@pytest.mark.parametrize("label,port", [("SMTPS", 465), ("IMAPS", 993), ("POP3S", 995)])
def test_an_implicit_port_that_starts_limiting_is_not_an_observation(label, port, reset):
    """Every TLS 1.3 suite is unflagged, so a TLS 1.3 command whose probes were all dropped has no flagged suite in
    doubt and used to read as finished: "refuses TLS 1.3", and the row was charged as plaintext."""
    base, _, base_findings = _estate()
    with ThrottledImplicitPeer(reset=reset) as peer:
        ep = es.scan_one_email(peer.host, peer.port, label, None, 3)
    assert ep.sslyze_fallback == FALLBACK_NOT_CONCLUSIVE
    assert (ep.tls_blocker_reason, ep.scan_error, ep.tls_version) == ("NOT_ANSWERED", None, None)
    score, ev, findings = _estate([_as_row(ep, port, label)])
    assert ev["motion_email_plaintext_count"] == ev["scan_error"]["count"] == 0
    assert score["score"] == base["score"]
    assert [f["title"] for f in findings] == [f["title"] for f in base_findings]


def test_a_dropped_unflagged_suite_is_remembered_by_the_reading():
    from quirk.scanner.tls_suite_check import read_suite_command

    def reading(message, name="TLS_AES_256_GCM_SHA384"):
        rejected = SimpleNamespace(cipher_suite=SimpleNamespace(name=name, openssl_name=name), error_message=message)
        return read_suite_command(SimpleNamespace(status="done", result=SimpleNamespace(
            accepted_cipher_suites=[], rejected_cipher_suites=[rejected])), "done")

    dropped = reading("Server closed the connection during the TLS handshake")
    assert dropped.unconfirmed and not dropped.doubtful and not dropped.inconclusive
    assert not reading("TLS alert: handshake failure").unconfirmed


def test_one_command_refused_with_alerts_still_counts_as_an_observation(monkeypatch):
    """D-40 boundary: TLS 1.2 refused with alerts is an answer, also when the TLS 1.3 probes were dropped."""
    step = _server_result(tls_1_2_cipher_suites=_attempt([], ALERT), tls_1_3_cipher_suites=_attempt([], RESET_MESSAGES),
                          certificate_info=_attempt(status="ERROR"))
    _stub(monkeypatch, step, _legacy())
    ep = es.scan_one_email("127.0.0.1", 25, "SMTP-STARTTLS", SMTP_ENUM, 3)
    assert ep.sslyze_fallback is None


@pytest.mark.parametrize("found_in", ["tls_1_2_cipher_suites", "tls_1_3_cipher_suites"])
def test_a_weak_suite_found_by_the_confirmation_is_kept_when_every_probe_was_dropped(monkeypatch, found_in):
    """The confirmation's accepted suite is an observation, whatever the unflagged probes did."""
    monkeypatch.setattr(es, "_settle_in_time", lambda *a, **k: {found_in: (WEAK_RSA,)})
    completed = es.ScanCommandAttemptStatusEnum.COMPLETED

    def command():
        rejected = [
            SimpleNamespace(cipher_suite=SimpleNamespace(name=n, openssl_name=n),
                            error_message="Server closed the connection during the TLS handshake")
            for n in (WEAK_RSA, "TLS_AES_256_GCM_SHA384")
        ]
        return SimpleNamespace(status=completed, result=SimpleNamespace(
            accepted_cipher_suites=[], rejected_cipher_suites=rejected))

    step = _server_result(tls_1_2_cipher_suites=command(), tls_1_3_cipher_suites=command(),
                          certificate_info=_attempt(status="ERROR"))
    _stub(monkeypatch, step, _legacy())
    with _Dropper(False) as peer:
        ep = es.scan_one_email("127.0.0.1", peer.port, "SMTPS", None, 3)
    assert ep.sslyze_fallback is None
    assert (ep.tls_suite_check, ep.tls_weak_suites) == ("weak", WEAK_RSA)
