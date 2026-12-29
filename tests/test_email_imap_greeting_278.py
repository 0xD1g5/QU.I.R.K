"""Phase 278-09b D-61 follow-up: NOT_ANSWERED only when no usable IMAP greeting arrived.

``imaplib.IMAP4._connect`` reads the greeting AND then the CAPABILITY response. A server that greets with
``* OK`` (or ``* PREAUTH``) and then answers CAPABILITY with BAD, NO, BYE or a close has spoken: its row keeps the
scan_error it had before cd5cd9bb. Only a BYE as the greeting, or a close before it, is NOT_ANSWERED.
Real loopback peers through the real library.
"""
from __future__ import annotations

import socket
import threading

import pytest

import quirk.scanner.email_scanner as es


def _serve(greeting: bytes, after: bytes | None):
    """Send ``greeting``; then, when ``after`` is not None, read one command and answer it with ``after``
    (``{tag}`` is replaced by the command's tag; ``b""`` answers nothing and closes)."""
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
                c.settimeout(2)
                if greeting:
                    c.sendall(greeting)
                if after is not None:
                    line = c.recv(256).decode("latin-1").split()
                    tag = line[0] if line else "A1"
                    if after:
                        c.sendall(after.replace(b"{tag}", tag.encode()))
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


def _row(greeting, after):
    port, close = _serve(greeting, after)
    try:
        return es._scan_one_fallback_email("127.0.0.1", port, "IMAP-STARTTLS", 2)
    finally:
        close()


@pytest.mark.parametrize("greeting,after", [
    (b"* OK ready\r\n", b"{tag} BAD command unknown\r\n"),
    (b"* OK ready\r\n", b"{tag} NO not now\r\n"),
    (b"* OK ready\r\n", b"* BYE going away\r\n{tag} OK done\r\n"),
    (b"* OK ready\r\n", b""),                       # a close on CAPABILITY
    (b"* PREAUTH ready\r\n", b""),                  # PREAUTH, then a close
], ids=["ok-bad", "ok-no", "ok-bye", "ok-close", "preauth-close"])
def test_a_server_that_greeted_and_then_failed_capability_keeps_its_scan_error(greeting, after):
    ep = _row(greeting, after)
    assert ep.scan_error, "the server spoke: a scan_error, as before cd5cd9bb"
    assert ep.tls_blocker_reason is None
    assert not ep.tls_version


@pytest.mark.parametrize("greeting", [b"* BYE too many connections\r\n", b""], ids=["bye-greeting", "close-before-greeting"])
def test_no_usable_greeting_is_still_not_answered(greeting):
    ep = _row(greeting, None)
    assert ep.tls_blocker_reason == "NOT_ANSWERED"
    assert ep.scan_error is None


def test_a_patched_imap_class_that_raises_is_not_reclassified(monkeypatch):
    """A test (or a caller) that replaces imaplib.IMAP4 with its own class gets its exception unchanged."""
    import imaplib

    class Own(imaplib.IMAP4):
        def __init__(self, *a, **k):
            raise imaplib.IMAP4.abort("own failure")

    monkeypatch.setattr(imaplib, "IMAP4", Own)
    ep = es._scan_one_fallback_email("127.0.0.1", 1, "IMAP-STARTTLS", 1)
    assert ep.tls_blocker_reason is None and ep.scan_error
