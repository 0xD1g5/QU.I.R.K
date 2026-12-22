"""DETECT-08 (Phase 265 D-01/D-03/D-04): a mail server that answers but does
not offer STARTTLS is an assessed ``STARTTLS_NOT_OFFERED`` row, not a scan error.

Before Phase 265 the stdlib STARTTLS fallback helpers called
``starttls()`` / ``stls()`` with no capability check, so a plaintext-only mail
server raised (``SMTPNotSupportedError``, an IMAP/POP3 protocol error) and the
row was stored with a ``scan_error``: a probe error that lowered confidence
instead of an assessed plaintext result.

These tests run real in-process SMTP, IMAP and POP3 servers on 127.0.0.1:0
(no Docker, no network) and drive ``_scan_one_fallback_email`` against them.
The decision is taken from the server's own capability list (EHLO features,
IMAP CAPABILITY, POP3 CAPA), never from exception text.

Controls: a server that offers STARTTLS still negotiates TLS, and a server
that offers STARTTLS and then refuses it (454) still records a scan_error
(offered-then-failed is out of scope and stays an error).

Mutation proof: deleting the three capability checks in
``quirk/scanner/email_scanner.py`` turns every not-offered case red (they fall
back to a scan_error); restoring them turns them green.
"""
from __future__ import annotations

import datetime
import socket
import ssl
import threading
from unittest.mock import MagicMock, patch

import pytest

from quirk.intelligence.evidence import build_evidence_summary
from quirk.scanner.email_scanner import (
    EMAIL_PORTS,
    EMAIL_PROTOCOL_LABELS,
    _scan_one_fallback_email,
    scan_email_targets,
    scan_one_email,
)
from quirk.models import CryptoEndpoint
from quirk.scanner.sslyze_compat import FALLBACK_API_ERROR


# ---------------------------------------------------------------------------
# Local server harness (style of tests/test_amqp_plaintext_probe_257.py)
# ---------------------------------------------------------------------------

class _Server:
    """One-connection-at-a-time TCP server on 127.0.0.1:0 running ``handler``."""

    def __init__(self, handler):
        self._handler = handler
        self._stop = threading.Event()
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(4)
        self._sock.settimeout(0.2)
        self.port = self._sock.getsockname()[1]
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except (socket.timeout, OSError):
                continue
            try:
                conn.settimeout(3)
                self._handler(conn)
            except OSError:
                # Client hung up early; keep serving.
                pass
            finally:
                try:
                    conn.close()
                except OSError:
                    pass

    def close(self) -> None:
        self._stop.set()
        self._sock.close()
        self._thread.join(timeout=5)
        assert not self._thread.is_alive(), "server thread leaked"


@pytest.fixture
def serve():
    servers: list[_Server] = []

    def _start(handler) -> int:
        srv = _Server(handler)
        servers.append(srv)
        return srv.port

    yield _start
    for srv in servers:
        srv.close()


def _self_signed_context(tmp_path) -> ssl.SSLContext:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    cert_path = tmp_path / "cert.pem"
    key_path = tmp_path / "key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(str(cert_path), str(key_path))
    return ctx


def _readline(conn) -> bytes:
    """Read one CRLF line byte by byte (never over-reads a TLS ClientHello)."""
    buf = b""
    while not buf.endswith(b"\n"):
        ch = conn.recv(1)
        if not ch:
            break
        buf += ch
    return buf


# ---------------------------------------------------------------------------
# Protocol handlers
# ---------------------------------------------------------------------------

def _smtp_handler(*, offer_starttls: bool, reject_ehlo: bool = False,
                  starttls_reply: bytes = b"220 Ready to start TLS\r\n",
                  tls_ctx: ssl.SSLContext | None = None,
                  ehlo_reply: bytes | None = None,
                  helo_reply: bytes = b"250 fake.example\r\n"):
    def handler(conn):
        conn.sendall(b"220 fake.example ESMTP ready\r\n")
        while True:
            line = _readline(conn)
            if not line:
                return
            cmd = line.strip().split(b" ")[0].upper()
            if cmd == b"EHLO":
                if ehlo_reply is not None:
                    conn.sendall(ehlo_reply)
                elif reject_ehlo:
                    conn.sendall(b"500 Command not recognised\r\n")
                elif offer_starttls:
                    conn.sendall(b"250-fake.example\r\n250-SIZE 1000\r\n250 STARTTLS\r\n")
                else:
                    conn.sendall(b"250-fake.example\r\n250 SIZE 1000\r\n")
            elif cmd == b"HELO":
                conn.sendall(helo_reply)
            elif cmd == b"STARTTLS":
                conn.sendall(starttls_reply)
                if starttls_reply.startswith(b"220") and tls_ctx is not None:
                    tls = tls_ctx.wrap_socket(conn, server_side=True)
                    while True:
                        tline = _readline(tls)
                        if not tline:
                            return
                        tcmd = tline.strip().split(b" ")[0].upper()
                        if tcmd == b"EHLO":
                            tls.sendall(b"250-fake.example\r\n250 SIZE 1000\r\n")
                        elif tcmd == b"QUIT":
                            tls.sendall(b"221 Bye\r\n")
                            return
                        else:
                            tls.sendall(b"500 ?\r\n")
            elif cmd == b"QUIT":
                conn.sendall(b"221 Bye\r\n")
                return
            else:
                conn.sendall(b"500 Command not recognised\r\n")
    return handler


def _imap_no_starttls_handler(conn):
    conn.sendall(b"* OK fake IMAP4rev1 ready\r\n")
    while True:
        line = _readline(conn)
        if not line:
            return
        parts = line.strip().split(b" ")
        tag = parts[0]
        cmd = parts[1].upper() if len(parts) > 1 else b""
        if cmd == b"CAPABILITY":
            conn.sendall(b"* CAPABILITY IMAP4rev1 AUTH=PLAIN\r\n" + tag + b" OK done\r\n")
        elif cmd == b"LOGOUT":
            conn.sendall(b"* BYE logging out\r\n" + tag + b" OK done\r\n")
            return
        else:
            conn.sendall(tag + b" BAD unknown\r\n")


def _pop3_handler(*, capa_err: bool):
    def handler(conn):
        conn.sendall(b"+OK fake POP3 ready\r\n")
        while True:
            line = _readline(conn)
            if not line:
                return
            cmd = line.strip().split(b" ")[0].upper()
            if cmd == b"CAPA":
                if capa_err:
                    conn.sendall(b"-ERR unknown command\r\n")
                else:
                    conn.sendall(b"+OK capability list\r\nUSER\r\nUIDL\r\n.\r\n")
            elif cmd == b"QUIT":
                conn.sendall(b"+OK bye\r\n")
                return
            else:
                conn.sendall(b"-ERR unknown command\r\n")
    return handler


def _assert_not_offered(ep) -> None:
    assert ep.tls_blocker_reason == "STARTTLS_NOT_OFFERED", (ep.tls_blocker_reason, ep.scan_error)
    assert ep.scan_error is None
    assert not ep.tls_version


def _assert_assessed_not_offered_evidence(ep) -> None:
    ev = build_evidence_summary([ep], [])
    assert ev["assessable_endpoint_count"] == 1
    assert ev["assessed_crypto_count"] == 1
    assert ev["probe_error"]["count"] == 0
    assert ev["motion_email_starttls_missing_count"] == 1


# ---------------------------------------------------------------------------
# D-01 / D-04 not-offered cases
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("relabel_port", [25, 587])
def test_smtp_ehlo_without_starttls_is_not_offered(serve, relabel_port):
    port = serve(_smtp_handler(offer_starttls=False))
    ep = _scan_one_fallback_email("127.0.0.1", port, "SMTP-STARTTLS", timeout=2)
    _assert_not_offered(ep)
    ep.port = relabel_port
    _assert_assessed_not_offered_evidence(ep)


def test_smtp_ehlo_rejected_helo_only_is_not_offered(serve):
    port = serve(_smtp_handler(offer_starttls=False, reject_ehlo=True))
    ep = _scan_one_fallback_email("127.0.0.1", port, "SMTP-STARTTLS", timeout=2)
    _assert_not_offered(ep)
    ep.port = 25
    _assert_assessed_not_offered_evidence(ep)


def test_imap_capability_without_starttls_is_not_offered(serve):
    port = serve(_imap_no_starttls_handler)
    ep = _scan_one_fallback_email("127.0.0.1", port, "IMAP-STARTTLS", timeout=2)
    _assert_not_offered(ep)
    ep.port = 143
    _assert_assessed_not_offered_evidence(ep)


def test_pop3_capa_without_stls_is_not_offered(serve):
    port = serve(_pop3_handler(capa_err=False))
    ep = _scan_one_fallback_email("127.0.0.1", port, "POP3-STARTTLS", timeout=2)
    _assert_not_offered(ep)
    ep.port = 110
    _assert_assessed_not_offered_evidence(ep)


def test_pop3_capa_err_is_not_offered(serve):
    port = serve(_pop3_handler(capa_err=True))
    ep = _scan_one_fallback_email("127.0.0.1", port, "POP3-STARTTLS", timeout=2)
    _assert_not_offered(ep)
    ep.port = 110
    _assert_assessed_not_offered_evidence(ep)


# ---------------------------------------------------------------------------
# Controls: offered STARTTLS still negotiates; offered-then-refused stays an error
# ---------------------------------------------------------------------------

def test_smtp_offering_starttls_still_negotiates_tls(serve, tmp_path):
    ctx = _self_signed_context(tmp_path)
    port = serve(_smtp_handler(offer_starttls=True, tls_ctx=ctx))
    ep = _scan_one_fallback_email("127.0.0.1", port, "SMTP-STARTTLS", timeout=2)
    assert ep.scan_error is None, ep.scan_error
    assert ep.tls_blocker_reason is None
    assert ep.tls_version and ep.tls_version.startswith("TLSv1")


def test_smtp_offered_then_refused_starttls_stays_scan_error(serve):
    port = serve(_smtp_handler(
        offer_starttls=True, starttls_reply=b"454 TLS not available\r\n",
    ))
    ep = _scan_one_fallback_email("127.0.0.1", port, "SMTP-STARTTLS", timeout=2)
    assert ep.scan_error, "offered-then-failed STARTTLS must stay a scan error"
    assert ep.tls_blocker_reason is None
    assert not ep.tls_version


@pytest.mark.parametrize("ehlo_reply", [
    b"421 4.7.0 too many connections, try again later\r\n",
    b"421 service shutting down\r\n",
    b"450 4.3.2 try again later\r\n",
])
def test_smtp_transient_ehlo_reply_stays_scan_error(serve, ehlo_reply):
    """Phase 265 review WR-03: smtplib's ehlo() does not raise on a non-250
    reply; it returns (code, msg) and leaves the feature list empty. A transient
    4xx (e.g. 421 from a busy MTA) is not D-01's HELO-only server and must not
    become an assessed STARTTLS_NOT_OFFERED HIGH: it stays a scan error.
    """
    port = serve(_smtp_handler(offer_starttls=True, ehlo_reply=ehlo_reply))
    ep = _scan_one_fallback_email("127.0.0.1", port, "SMTP-STARTTLS", timeout=2)
    assert ep.scan_error, "a transient EHLO reply must stay a scan error"
    assert ep.tls_blocker_reason != "STARTTLS_NOT_OFFERED"
    assert not ep.tls_version


def test_smtp_ehlo_and_helo_both_rejected_stays_scan_error(serve):
    """Phase 265 review WR-03: D-01's not-offered rule covers a server that
    rejects EHLO and accepts HELO. When HELO is rejected too, nothing confirms
    a HELO-only server, so the row stays a scan error."""
    port = serve(_smtp_handler(
        offer_starttls=False, reject_ehlo=True,
        helo_reply=b"554 5.7.1 go away\r\n",
    ))
    ep = _scan_one_fallback_email("127.0.0.1", port, "SMTP-STARTTLS", timeout=2)
    assert ep.scan_error, "an EHLO+HELO rejection must stay a scan error"
    assert ep.tls_blocker_reason != "STARTTLS_NOT_OFFERED"


# ---------------------------------------------------------------------------
# scan_one_email: the sslyze-None path reaches the same classification
# ---------------------------------------------------------------------------

def test_scan_one_email_sslyze_none_records_not_offered(serve):
    port = serve(_smtp_handler(offer_starttls=False))
    with patch("quirk.scanner.email_scanner._scan_one_sslyze_email", return_value=None):
        ep = scan_one_email("127.0.0.1", port, "SMTP-STARTTLS", None, 2)
    _assert_not_offered(ep)
    assert ep.sslyze_fallback
    assert ep.sslyze_fallback != FALLBACK_API_ERROR
    assert ep.service_detail == f"SMTP-STARTTLS:{port}"


# ---------------------------------------------------------------------------
# D-03: the scan log counts a STARTTLS_NOT_OFFERED row as assessed
# ---------------------------------------------------------------------------

def test_scan_log_counts_not_offered_row_as_assessed():
    rows = {
        25: CryptoEndpoint(host="m.example", port=25, protocol="SMTP-STARTTLS",
                           tls_blocker_reason="STARTTLS_NOT_OFFERED"),
        465: CryptoEndpoint(host="m.example", port=465, protocol="SMTPS",
                            tls_blocker_reason="CONNECTION_REFUSED"),
        587: CryptoEndpoint(host="m.example", port=587, protocol="SMTP-STARTTLS",
                            scan_error="boom"),
        143: CryptoEndpoint(host="m.example", port=143, protocol="IMAP-STARTTLS",
                            tls_version="TLSv1.3"),
    }

    def _fake(host, port, label, enum, timeout, logger, session_start):
        return rows.get(port, CryptoEndpoint(host=host, port=port, protocol=label,
                                             tls_blocker_reason="TIMEOUT"))

    logger = MagicMock()
    with patch("quirk.scanner.email_scanner.scan_one_email", side_effect=_fake):
        scan_email_targets(["m.example"], 2, logger=logger)
    msgs = [c.args[0] for c in logger.stamp.call_args_list]
    done = [m for m in msgs if m.startswith("Email scans complete")]
    assert done, msgs
    # TLS 1.3 row + STARTTLS_NOT_OFFERED row are assessed; refused, timeouts
    # and the scan_error row are not.
    assert "2/7" in done[0], done[0]


# ---------------------------------------------------------------------------
# D-11 (email half): the scanner exports its label set
# ---------------------------------------------------------------------------

def test_email_protocol_labels_export_matches_email_ports():
    assert EMAIL_PROTOCOL_LABELS == frozenset(row[1] for row in EMAIL_PORTS)
    assert len(EMAIL_PROTOCOL_LABELS) == 6
    assert isinstance(EMAIL_PROTOCOL_LABELS, frozenset)
