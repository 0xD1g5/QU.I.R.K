"""SCORE-26 (Phase 257 D-11 / D-34 / D-36): plaintext Kafka needs an ApiVersions reply.

``_detect_kafka_plaintext`` used to return True on any TCP connect, so a Redis,
AMQP or TLS port routed through the Kafka plaintext branch was reported as
"Plaintext Kafka listener detected" (a false HIGH). These tests run real local
socket servers on 127.0.0.1:0 and assert that only a server echoing the probe's
correlation id in a plausibly-sized Kafka response frame is detected.

Mutation proof: reverting the probe to a bare connect turns the Redis, AMQP,
random-bytes, silence, wrong-correlation and TLS cases red.
"""
from __future__ import annotations

import datetime
import os
import socket
import ssl
import struct
import threading

import pytest

from quirk.scanner.broker_scanner import AMQP_HEADER, _detect_kafka_plaintext


# ---------------------------------------------------------------------------
# Local server harness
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
                if self._ssl_context is not None:
                    try:
                        conn = self._ssl_context.wrap_socket(conn, server_side=True)
                    except (ssl.SSLError, OSError):
                        continue
                self._handler(conn, self._stop)
            except (OSError, struct.error):
                # Client hung up early or sent no frame; keep serving.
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


def _recv_frame(conn: socket.socket) -> bytes:
    """Read one length-prefixed request frame (best effort)."""
    buf = b""
    while len(buf) < 4:
        chunk = conn.recv(4 - len(buf))
        if not chunk:
            return buf
        buf += chunk
    (size,) = struct.unpack(">i", buf)
    body = b""
    while len(body) < size:
        chunk = conn.recv(size - len(body))
        if not chunk:
            break
        body += chunk
    return body


def _kafka_echo(conn, _stop):
    body = _recv_frame(conn)
    # Request header v1: api_key(2) api_version(2) correlation_id(4) ...
    (corr,) = struct.unpack(">i", body[4:8])
    payload = struct.pack(">i", corr) + b"\x00\x00\x00\x00\x00\x00"
    conn.sendall(struct.pack(">i", len(payload)) + payload)


def _kafka_wrong_corr(conn, _stop):
    body = _recv_frame(conn)
    (corr,) = struct.unpack(">i", body[4:8])
    payload = struct.pack(">i", corr ^ 0x1) + b"\x00\x00"
    conn.sendall(struct.pack(">i", len(payload)) + payload)


def _redis_err(conn, _stop):
    conn.recv(256)
    conn.sendall(b"-ERR unknown command\r\n")


def _amqp_header(conn, _stop):
    conn.recv(256)
    conn.sendall(AMQP_HEADER)


def _random_bytes(conn, _stop):
    conn.recv(256)
    conn.sendall(os.urandom(16))


def _silence(conn, stop):
    conn.recv(256)
    # Hold the connection open, sending nothing, until the client gives up.
    while not stop.is_set():
        try:
            if not conn.recv(256):
                return
        except socket.timeout:
            continue


def _immediate_close(conn, _stop):
    return


def _tls_echo_kafka_shaped(conn, _stop):
    # A TLS server never sees the plaintext frame as a ClientHello; the
    # handshake fails on the server side and nothing Kafka-shaped comes back.
    _kafka_echo(conn, _stop)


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
# Cases
# ---------------------------------------------------------------------------

def test_kafka_correlation_echo_is_detected(serve):
    port = serve(_kafka_echo)
    assert _detect_kafka_plaintext("127.0.0.1", port, timeout=1) is True


def test_redis_err_reply_is_not_kafka(serve):
    port = serve(_redis_err)
    assert _detect_kafka_plaintext("127.0.0.1", port, timeout=1) is False


def test_amqp_header_reply_is_not_kafka(serve):
    port = serve(_amqp_header)
    assert _detect_kafka_plaintext("127.0.0.1", port, timeout=1) is False


def test_random_bytes_reply_is_not_kafka(serve):
    port = serve(_random_bytes)
    assert _detect_kafka_plaintext("127.0.0.1", port, timeout=1) is False


def test_wrong_correlation_id_is_not_kafka(serve):
    port = serve(_kafka_wrong_corr)
    assert _detect_kafka_plaintext("127.0.0.1", port, timeout=1) is False


def test_silence_until_timeout_is_not_kafka(serve):
    port = serve(_silence)
    assert _detect_kafka_plaintext("127.0.0.1", port, timeout=1) is False


def test_immediate_close_is_not_kafka(serve):
    port = serve(_immediate_close)
    assert _detect_kafka_plaintext("127.0.0.1", port, timeout=1) is False


def test_tls_server_is_not_kafka(serve, tmp_path):
    port = serve(_tls_echo_kafka_shaped, ssl_context=_self_signed_context(tmp_path))
    assert _detect_kafka_plaintext("127.0.0.1", port, timeout=1) is False


def test_connection_refused_is_not_kafka():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()  # nothing listens on the port now
    assert _detect_kafka_plaintext("127.0.0.1", port, timeout=1) is False


def test_oversized_size_prefix_is_not_kafka(serve):
    """A correlation echo behind an implausible (>= 1 MiB) size is rejected."""
    def _huge(conn, _stop):
        body = _recv_frame(conn)
        (corr,) = struct.unpack(">i", body[4:8])
        conn.sendall(struct.pack(">ii", 1 << 20, corr))

    port = serve(_huge)
    assert _detect_kafka_plaintext("127.0.0.1", port, timeout=1) is False


def test_short_split_reply_is_still_read(serve):
    """recv may return short reads; the probe loops until 8 bytes."""
    import time

    def _split(conn, _stop):
        body = _recv_frame(conn)
        (corr,) = struct.unpack(">i", body[4:8])
        frame = struct.pack(">ii", 6, corr) + b"\x00\x00"
        for b in frame:
            conn.sendall(bytes([b]))
            time.sleep(0.01)

    port = serve(_split)
    assert _detect_kafka_plaintext("127.0.0.1", port, timeout=1) is True


def test_drip_feed_reply_is_bounded_by_one_overall_timeout(serve):
    """257 review WR-02: a peer that drips one byte just under the per-recv
    timeout must not stretch the probe past ``timeout``. With per-recv
    timeouts the 8-byte read below took ~8 x 0.4 s; with one deadline the
    probe gives up at ~0.5 s."""
    import time

    def _drip(conn, stop):
        body = _recv_frame(conn)
        (corr,) = struct.unpack(">i", body[4:8])
        for b in struct.pack(">ii", 6, corr):
            if stop.wait(0.4):
                return
            conn.sendall(bytes([b]))

    port = serve(_drip)
    start = time.monotonic()
    _detect_kafka_plaintext("127.0.0.1", port, timeout=0.5)
    elapsed = time.monotonic() - start
    assert elapsed < 0.5 + 0.5, f"probe took {elapsed:.2f}s for timeout=0.5"
