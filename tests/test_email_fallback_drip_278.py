"""Phase 278 plan 06 Task 4 (D-57 review): an abandoned fallback ends, and returns its slot, at the deadline.

smtplib, imaplib and poplib apply their timeout per recv, so a peer that drips a byte (or an endless "250-" line)
resets it each time and held the worker and its ``_FALLBACK_SLOTS`` slot almost for ever. When the caller leaves at
the deadline the connection of the fallback is now shut down (through a dup of its socket, which also reaches the
connection after ``wrap_socket`` detached the original), so the worker ends within seconds, in every phase.
The caller's row stays TIMEOUT: a shutdown we caused is not an observation about the server.
"""
from __future__ import annotations

import os
import socket
import threading
import time
from types import SimpleNamespace

import pytest

import quirk.scanner.email_scanner as es
from tests.email_tls_helpers import EmailPeer

WAIT = 2.0
SETTLE = 8.0  # generous: the worker must end within this of the deadline


class DripServer:
    """A server that answers slowly, one byte at a time, so no per-recv timeout ever fires.

    ``phase``: greeting (drips the greeting line), ehlo (normal greeting, endless multi-line EHLO reply),
    handshake (STARTTLS accepted, then an endless TLS record), imap / pop3 (greeting dripped),
    implicit (an endless TLS record at once).
    """

    def __init__(self, phase: str):
        self.phase = phase
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.stop = threading.Event()
        self.threads = []
        self.accepted = 0
        t = threading.Thread(target=self._accept, daemon=True)
        t.start()
        self.threads.append(t)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self.stop.set()
        for t in self.threads:
            t.join(3)
        self.sock.close()

    def _accept(self):
        while not self.stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            self.accepted += 1
            t = threading.Thread(target=self._serve, args=(conn,), daemon=True)
            t.start()
            self.threads.append(t)

    def _drip(self, conn, first=b"", filler=b"x") -> bool:
        """Send ``first`` then one filler byte every 50 ms until the client goes away or the server stops."""
        try:
            if first:
                conn.sendall(first)
            while not self.stop.is_set():
                conn.sendall(filler)
                time.sleep(0.05)
        except OSError:
            return False
        return True

    def _read_line(self, conn):
        buf = b""
        conn.settimeout(5)
        while not buf.endswith(b"\n"):
            chunk = conn.recv(1)
            if not chunk:
                return b""
            buf += chunk
        return buf

    def _serve(self, conn):
        try:
            p = self.phase
            if p in ("greeting", "imap", "pop3"):
                self._drip(conn, first={"greeting": b"220 ", "imap": b"* OK ", "pop3": b"+OK "}[p])
            elif p == "implicit":
                self._drip(conn, first=_NEVER_ENDING_SERVER_HELLO, filler=b"\x00")
            elif p == "ehlo":
                conn.sendall(b"220 mail ESMTP\r\n")
                self._read_line(conn)
                self._drip(conn, first=b"250-mail\r\n", filler=b"250-more\r\n")
            elif p == "handshake":
                conn.sendall(b"220 mail ESMTP\r\n")
                self._read_line(conn)
                conn.sendall(b"250-mail\r\n250 STARTTLS\r\n")
                self._read_line(conn)
                conn.sendall(b"220 go ahead\r\n")
                # A server answers a ClientHello, it does not send before one: bytes sent together with the
                # "220" line would be swallowed by smtplib's read buffer and the handshake would fail at once.
                conn.recv(1)
                self._drip(conn, first=_NEVER_ENDING_SERVER_HELLO, filler=b"\x00")
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass


# A TLS record of 4095 bytes holding a ServerHello of 4080 bytes: the client waits for the rest while the
# server drips zero bytes, so nothing ever fails and no recv ever times out.
_NEVER_ENDING_SERVER_HELLO = b"\x16\x03\x03\x0f\xff" + b"\x02\x00\x0f\xf0\x03\x03"

CASES = {
    "greeting": ("SMTP-STARTTLS", "greeting"),
    "ehlo-multiline": ("SMTP-STARTTLS", "ehlo"),
    "tls-handshake": ("SMTP-STARTTLS", "handshake"),
    "imap": ("IMAP-STARTTLS", "imap"),
    "pop3": ("POP3-STARTTLS", "pop3"),
    "implicit-tls": ("SMTPS", "implicit"),
}


def _closed_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _fds() -> int:
    return len(os.listdir("/dev/fd"))


def _workers() -> int:
    return sum(1 for t in threading.enumerate() if t.name == "quirk-email-fallback")


@pytest.fixture
def slots(monkeypatch):
    sem = threading.BoundedSemaphore(2)
    monkeypatch.setattr(es, "_FALLBACK_SLOTS", sem)
    monkeypatch.setattr(es, "_FALLBACK_HOST_CAP", es._PerHostCap(8))
    return sem


@pytest.mark.parametrize("case", sorted(CASES))
def test_a_dripping_peer_cannot_hold_the_fallback_worker_or_its_slot_past_the_deadline(case, slots):
    label, phase = CASES[case]
    with DripServer(phase) as peer:
        # warm up the process-wide descriptors (name resolution opens a few that stay open)
        es._fallback_before_deadline("127.0.0.1", peer.port, label, 60, None, 1.0)
        end = time.monotonic() + SETTLE
        while time.monotonic() < end and _workers():
            time.sleep(0.05)
        time.sleep(0.5)
        before = _fds()
        t0 = time.monotonic()
        row = es._fallback_before_deadline("127.0.0.1", peer.port, label, 60, None, WAIT)
        left = time.monotonic() - t0
        assert row.tls_blocker_reason == "TIMEOUT" and not row.scan_error, (row.tls_blocker_reason, row.scan_error)
        assert left < WAIT + 3.0, left
        assert peer.accepted == 2  # the warm-up and this one
        end = time.monotonic() + SETTLE
        while time.monotonic() < end and (_workers() or _fds() > before):
            time.sleep(0.05)
        assert _workers() == 0, "the fallback worker is still alive"
        assert _fds() <= before, (_fds(), before)  # no socket and no dup left
        assert slots.acquire(timeout=0.1) and slots.acquire(timeout=0.1)  # both slots are back
        slots.release()
        slots.release()


def test_many_dripping_hosts_do_not_deny_a_healthy_host_its_fallback(slots):
    drips = [DripServer(CASES[c][1]) for c in ("greeting", "ehlo-multiline")]
    try:
        threads = [
            threading.Thread(
                target=es._fallback_before_deadline,
                args=("127.0.0.1", d.port, CASES[c][0], 60, None, WAIT), daemon=True)
            for d, c in zip(drips, ("greeting", "ehlo-multiline"))
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(WAIT + 5)  # both slots are taken, then the deadline passes
        with EmailPeer("implicit") as healthy:
            end = time.monotonic() + SETTLE
            row = None
            while time.monotonic() < end:
                row = es._fallback_before_deadline("127.0.0.1", healthy.port, "SMTPS", 5, None, 3.0)
                if row.tls_blocker_reason != es.NOT_ASSESSED:
                    break
    finally:
        for d in drips:
            d.close()
    assert row.tls_blocker_reason is None and row.tls_version, (row.tls_blocker_reason, row.tls_version)


def test_a_shutdown_before_the_socket_exists_ends_the_worker_as_soon_as_it_is_created():
    hold = es._FallbackHold()
    hold.abandon()
    a, b = socket.socketpair()
    try:
        with pytest.raises(OSError):
            hold.register(a)
    finally:
        a.close()
        b.close()
    hold.release()


def test_a_hold_with_no_abandonment_leaves_the_connection_and_closes_its_dups():
    hold = es._FallbackHold()
    a, b = socket.socketpair()
    before = _fds()
    hold.register(a)
    assert _fds() == before + 1
    hold.release()
    assert _fds() == before
    a.sendall(b"ok")
    assert b.recv(2) == b"ok"  # the connection was never shut down
    a.close()
    b.close()


# ---------------------------------------------------------------- the warning selects its groups independently
def _row(port, blocker, reason):
    ep = es.CryptoEndpoint(host="m.example", port=port, protocol="SMTPS")
    ep.tls_blocker_reason, ep.sslyze_fallback = blocker, reason
    return ep


def test_a_port_whose_sslyze_run_timed_out_and_then_found_no_fallback_slot_is_named():
    rows = [_row(465, es.NOT_ASSESSED, "no_connectivity"), _row(25, None, "no_sslyze_slot"), _row(587, "TIMEOUT", "no_connectivity")]
    log = SimpleNamespace(msgs=[], warning=lambda m: log.msgs.append(m))
    es._report_no_slot(rows, log)
    assert len(log.msgs) == 1
    msg = log.msgs[0]
    assert "m.example:465" in msg and "m.example:25" in msg and "587" not in msg
    assert "no probe at all" not in msg  # sslyze did run and connect for the port that timed out


def test_only_the_fallback_slots_exhausted_with_an_sslyze_timeout_gives_a_warning_naming_the_port(monkeypatch):
    monkeypatch.setattr(es, "EMAIL_PORT_DEADLINE_SECONDS", 8.0)
    sem = threading.BoundedSemaphore(1)
    sem.acquire()
    monkeypatch.setattr(es, "_FALLBACK_SLOTS", sem)
    with EmailPeer("implicit", stall=lambda ph, h, i: ph == "hello" and h is not None and h["ciphers"] <= 2,
                   stall_cap=30.0) as peer:
        row = es.scan_one_email("127.0.0.1", peer.port, "SMTPS", None, 30)
    assert row.sslyze_fallback == "no_connectivity" and row.tls_blocker_reason == es.NOT_ASSESSED
    log = SimpleNamespace(msgs=[], warning=lambda m: log.msgs.append(m))
    es._report_no_slot([row], log)
    assert len(log.msgs) == 1 and f"127.0.0.1:{peer.port}" in log.msgs[0]
