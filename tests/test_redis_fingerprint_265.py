"""DETECT-12 (Phase 265 D-13/D-14/D-15a/D-15b): plaintext Redis needs a real PING reply.

Redis waits for a newline that a TLS ClientHello rarely contains, so the
fingerprint stage used to call a Redis listener TLS/TIMEOUT and the report
raised "TLS handshake blocked assessment". Meanwhile ``_detect_redis_plaintext``
accepted any '+', '-' or '*' reply, so a POP3 greeting read as Redis.

These tests pin:
- D-13: ``is_redis_ping_reply`` accepts only +PONG, -NOAUTH and -DENIED.
- D-15a: one constructor builds every REDIS-PLAIN row; ``scan_redis_targets``
  honours a keyword-only ``skip_pairs`` set.
- D-11 (broker half): the exported broker protocol label sets.
- D-14 / D-15b: ``fingerprint_service`` sends one PING before calling an
  unanswered or non-TLS, non-HTTP port TLS/UNKNOWN, using real local socket
  servers on 127.0.0.1:0 (no Docker, no network).

Mutation proof: loosening ``is_redis_ping_reply`` back to the '+', '-', '*'
prefixes turns the POP3 '+OK' and '-ERR' predicate cases (and the POP3-like
fingerprint control) red.
"""
from __future__ import annotations

import datetime
import socket
import ssl
import threading
from unittest.mock import patch

import pytest

from quirk.scanner.broker_scanner import (
    KAFKA_PROTOCOL_LABELS,
    RABBIT_PROTOCOL_LABELS,
    REDIS_PROTOCOL_LABELS,
    _detect_redis_plaintext,
    build_redis_plain_endpoint,
    is_redis_ping_reply,
    scan_one_redis,
    scan_redis_targets,
)


# ---------------------------------------------------------------------------
# D-13: strict predicate
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("reply", [
    b"+PONG\r\n",
    b"-NOAUTH Authentication required.\r\n",
    b"-DENIED Redis is running in protected mode\r\n",
])
def test_is_redis_ping_reply_accepts_real_redis_replies(reply):
    assert is_redis_ping_reply(reply) is True


@pytest.mark.parametrize("reply", [
    b"",
    b"+OK POP3 ready\r\n",
    b"-ERR unknown command\r\n",
    b"*1\r\n$4\r\nPONG\r\n",
    b"-NOPERM this user has no permissions\r\n",
    b"HTTP/1.1 400 Bad Request\r\n",
])
def test_is_redis_ping_reply_rejects_other_replies(reply):
    assert is_redis_ping_reply(reply) is False


def test_is_redis_ping_reply_is_a_prefix_rule():
    """Documented: the rule is a prefix match, so b'+PONGX' also counts."""
    assert is_redis_ping_reply(b"+PONGX") is True


# ---------------------------------------------------------------------------
# D-15a: shared constructor and skip_pairs
# ---------------------------------------------------------------------------

def test_build_redis_plain_endpoint_fields():
    start = datetime.datetime(2026, 12, 22, 10, 0, tzinfo=datetime.timezone.utc)
    ep = build_redis_plain_endpoint("r.example.com", 7000, session_start=start)
    assert ep.protocol == "REDIS-PLAIN"
    assert ep.service_detail == "REDIS-PLAIN:7000"
    assert ep.host == "r.example.com" and ep.port == 7000
    assert ep.scanned_at == datetime.datetime(2026, 12, 22, 10, 0)
    assert ep.scanned_at.tzinfo is None


def test_build_redis_plain_endpoint_defaults_to_now_naive():
    ep = build_redis_plain_endpoint("h", 6379)
    assert ep.scanned_at is not None and ep.scanned_at.tzinfo is None


def test_scan_one_redis_uses_shared_constructor():
    sentinel = object()
    with patch("quirk.scanner.broker_scanner._detect_redis_plaintext", return_value=True), \
            patch("quirk.scanner.broker_scanner.build_redis_plain_endpoint",
                  return_value=sentinel) as ctor:
        out = scan_one_redis("h", 6379, timeout=1)
    assert out is sentinel
    ctor.assert_called_once()


def _record_probes(**kwargs):
    probed = []

    def fake(host, port, timeout, logger=None, session_start=None, *,
             allow_cleartext=False, probe_mode=None):
        probed.append((host, port, probe_mode))
        return None

    with patch("quirk.scanner.broker_scanner.scan_one_redis", side_effect=fake):
        scan_redis_targets(**kwargs)
    return probed


def test_scan_redis_targets_skip_pairs_drops_pair():
    probed = _record_probes(hosts=["h"], skip_pairs={("h", 6379)})
    pairs = {(h, p) for h, p, _ in probed}
    assert ("h", 6379) not in pairs
    assert ("h", 6380) in pairs


def test_scan_redis_targets_skip_pairs_drops_both_modes_of_override():
    probed = _record_probes(
        hosts=["h"], port_overrides={"h": [7000]}, skip_pairs={("h", 7000)},
    )
    assert all(p != 7000 for _, p, _ in probed)
    assert {p for _, p, _ in probed} == {6379, 6380}


def test_scan_redis_targets_skip_pairs_none_matches_today():
    base = _record_probes(hosts=["h", "g"], port_overrides={"h": [7000]})
    none = _record_probes(hosts=["h", "g"], port_overrides={"h": [7000]}, skip_pairs=None)
    assert sorted(base) == sorted(none)


# ---------------------------------------------------------------------------
# D-11 (broker half): label sets
# ---------------------------------------------------------------------------

def test_broker_label_sets_equal_evaluator_broker_protocols():
    from quirk.engine.findings_evaluator import BROKER_PROTOCOLS

    union = KAFKA_PROTOCOL_LABELS | RABBIT_PROTOCOL_LABELS | REDIS_PROTOCOL_LABELS
    assert len(union) == 8
    assert union == BROKER_PROTOCOLS
    assert KAFKA_PROTOCOL_LABELS == {"KAFKA-TLS", "KAFKA-PLAIN"}
    assert RABBIT_PROTOCOL_LABELS == {
        "AMQPS", "AMQP-PLAIN", "AMQPS/Azure-ServiceBus", "HTTPS/AWS-SQS",
    }
    assert REDIS_PROTOCOL_LABELS == {"REDIS-TLS", "REDIS-PLAIN"}


# ---------------------------------------------------------------------------
# Local server harness (modelled on tests/test_amqp_plaintext_probe_257.py)
# ---------------------------------------------------------------------------

class _Server:
    """One-connection-at-a-time TCP server on 127.0.0.1:0 running ``handler``."""

    def __init__(self, handler, ssl_context: ssl.SSLContext | None = None):
        self._handler = handler
        self._ssl_context = ssl_context
        self._stop = threading.Event()
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(8)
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
                if self._ssl_context is not None:
                    try:
                        conn = self._ssl_context.wrap_socket(conn, server_side=True)
                    except (ssl.SSLError, OSError):
                        continue
                self._handler(conn, self._stop)
            except OSError:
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

    def _start(handler, ssl_context=None) -> int:
        srv = _Server(handler, ssl_context)
        servers.append(srv)
        return srv.port

    yield _start
    for srv in servers:
        srv.close()


def _redis_line_server(ping_reply: bytes):
    """Redis-like: no banner, buffers until a newline, answers PING only."""
    def handler(conn, stop):
        buf = b""
        while not stop.is_set():
            chunk = conn.recv(4096)
            if not chunk:
                return
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                if line.strip().upper() == b"PING":
                    conn.sendall(ping_reply)
                else:
                    conn.sendall(b"-ERR unknown command\r\n")
    return handler


def _redis_err_server(conn, stop):
    """Redis-like that answers ANY non-PING chunk at once with -ERR (Pitfall 7)."""
    while not stop.is_set():
        chunk = conn.recv(4096)
        if not chunk:
            return
        if chunk.strip().upper() == b"PING":
            conn.sendall(b"+PONG\r\n")
        else:
            conn.sendall(b"-ERR unknown command\r\n")


def _pop3_server(conn, stop):
    conn.sendall(b"+OK POP3 server ready\r\n")
    while not stop.is_set():
        chunk = conn.recv(4096)
        if not chunk:
            return
        conn.sendall(b"-ERR unknown command\r\n")


def _silence(conn, stop):
    while not stop.is_set():
        try:
            chunk = conn.recv(4096)
        except socket.timeout:
            continue
        if not chunk:
            return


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


# ---------------------------------------------------------------------------
# D-13 over a real socket: _detect_redis_plaintext
# ---------------------------------------------------------------------------

def test_detect_redis_plaintext_real_pong(serve):
    port = serve(_redis_line_server(b"+PONG\r\n"))
    assert _detect_redis_plaintext("127.0.0.1", port, timeout=1) == "PONG"  # Phase 277: the kind


def test_detect_redis_plaintext_real_pop3_is_not_redis(serve):
    port = serve(_pop3_server)
    assert _detect_redis_plaintext("127.0.0.1", port, timeout=1) is None  # Phase 277: None, not False


# ---------------------------------------------------------------------------
# D-14 / D-15b: fingerprint_service PING probe
# ---------------------------------------------------------------------------

from quirk.scanner import fingerprint as fp_mod  # noqa: E402
from quirk.scanner.fingerprint import Fingerprint, fingerprint_service  # noqa: E402


@pytest.mark.parametrize("reply, kind", [
    (b"+PONG\r\n", "PONG"),
    (b"-NOAUTH Authentication required.\r\n", "NOAUTH"),
    (b"-DENIED Redis is running in protected mode\r\n", "DENIED"),
])
def test_fingerprint_silent_redis_is_redis(serve, reply, kind):
    """ClientHello without a newline times out; the PING probe finds Redis."""
    port = serve(_redis_line_server(reply))
    assert fingerprint_service("127.0.0.1", port, timeout=1) == Fingerprint(True, "REDIS", kind)


def test_fingerprint_err_answering_redis_is_redis(serve):
    """Redis answering the ClientHello with -ERR (NOT_TLS_ON_PORT branch, Pitfall 7)."""
    port = serve(_redis_err_server)
    assert fingerprint_service("127.0.0.1", port, timeout=1) == Fingerprint(True, "REDIS", "PONG")


def test_fingerprint_pop3_is_not_redis(serve):
    port = serve(_pop3_server)
    got = fingerprint_service("127.0.0.1", port, timeout=1)
    assert got.proto != "REDIS"
    assert got == Fingerprint(True, "UNKNOWN", "OPEN_NOT_TLS")


def test_fingerprint_silent_server_stays_tls_timeout(serve):
    port = serve(_silence)
    assert fingerprint_service("127.0.0.1", port, timeout=1) == Fingerprint(True, "TLS", "TIMEOUT")


def test_fingerprint_real_tls_stays_tls(serve, tmp_path):
    port = serve(_silence, ssl_context=_self_signed_context(tmp_path))
    got = fingerprint_service("127.0.0.1", port, timeout=1)
    assert got.proto == "TLS"
    assert got.detail.startswith("TLS")


class _FakeSock:
    def __init__(self, reply: bytes):
        self.reply = reply
        self.sent = b""
        self.closed = 0

    def sendall(self, data):
        self.sent += data

    def recv(self, n):
        assert n <= 64
        return self.reply[:n]

    def close(self):
        self.closed += 1

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def test_redis_ping_probe_closes_its_own_socket(monkeypatch):
    sock = _FakeSock(b"+PONG\r\n")
    monkeypatch.setattr(fp_mod, "_tcp_connect", lambda h, p, t: sock)
    assert fp_mod._redis_ping_probe("h", 1, 1) == "PONG"
    assert sock.sent == b"PING\r\n"
    assert sock.closed >= 1


def test_redis_ping_probe_no_match_returns_none(monkeypatch):
    sock = _FakeSock(b"+OK POP3 ready\r\n")
    monkeypatch.setattr(fp_mod, "_tcp_connect", lambda h, p, t: sock)
    assert fp_mod._redis_ping_probe("h", 1, 1) is None
    assert sock.closed >= 1


def test_redis_ping_probe_connect_error_returns_none(monkeypatch):
    def boom(h, p, t):
        raise OSError("refused")
    monkeypatch.setattr(fp_mod, "_tcp_connect", boom)
    assert fp_mod._redis_ping_probe("h", 1, 1) is None
