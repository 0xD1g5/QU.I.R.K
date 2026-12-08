"""SCORE-27 (Phase 257 A-03): plaintext AMQP needs a well-formed AMQP reply.

``_detect_amqp_plaintext`` used to return True on any non-empty reply to the
AMQP protocol header, so a TLS port (AMQPS 25671, Redis TLS 26380) answering
with a TLS alert got a false HIGH "Plaintext AMQP listener detected". These
tests run real local socket servers on 127.0.0.1:0 and assert that only a
Connection.Start method frame or an AMQP protocol-header reply is detected.

Mutation proof: restoring the ``len(data) > 0`` body turns the TLS, Redis,
Kafka-shaped, random-bytes and wrong-method cases red.
"""
from __future__ import annotations

import datetime
import os
import socket
import ssl
import struct
import threading

import pytest

from quirk.scanner.broker_scanner import AMQP_HEADER, _detect_amqp_plaintext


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



def _connection_start_frame() -> bytes:
    """A real-shaped AMQP 0-9-1 Connection.Start METHOD frame on channel 0."""
    payload = struct.pack(">HHBB", 10, 10, 0, 9) + struct.pack(">I", 0)  # empty server-properties table
    mechanisms = b"PLAIN AMQPLAIN"
    locales = b"en_US"
    payload += struct.pack(">I", len(mechanisms)) + mechanisms
    payload += struct.pack(">I", len(locales)) + locales
    return struct.pack(">BHI", 1, 0, len(payload)) + payload + b"\xce"


def _read_header(conn) -> bytes:
    buf = b""
    while len(buf) < 8:
        chunk = conn.recv(8 - len(buf))
        if not chunk:
            break
        buf += chunk
    return buf


def _amqp_broker(conn, _stop):
    if _read_header(conn) == AMQP_HEADER:
        conn.sendall(_connection_start_frame())


def _amqp_version_mismatch(conn, _stop):
    # 257 review WR-01: a version-mismatch reply names the version the broker
    # DOES support (here 0-10), never the 0-9-1 header the probe sent.
    _read_header(conn)
    conn.sendall(b"AMQP\x01\x01\x00\x0a")


def _echo(conn, _stop):
    """A TCP echo / reflecting service: sends back exactly what it received."""
    conn.sendall(_read_header(conn))


def _amqp10_header_reply(conn, _stop):
    _read_header(conn)
    conn.sendall(b"AMQP\x00\x01\x00\x00")


def _wrong_method(conn, _stop):
    _read_header(conn)
    payload = struct.pack(">HH", 10, 50) + b"\x00" * 8  # Connection.Close, not Start
    conn.sendall(struct.pack(">BHI", 1, 0, len(payload)) + payload + b"\xce")


def _heartbeat_frame(conn, _stop):
    _read_header(conn)
    conn.sendall(struct.pack(">BHI", 8, 0, 0) + b"\xce" + b"\x00" * 4)


def _redis_err(conn, _stop):
    _read_header(conn)
    conn.sendall(b"-ERR unknown command 'AMQP'\r\n")


def _kafka_shaped(conn, _stop):
    _read_header(conn)
    conn.sendall(struct.pack(">ii", 6, 0x414D5150) + b"\x00\x00\x00\x00")


def _random_bytes(conn, _stop):
    _read_header(conn)
    conn.sendall(os.urandom(16))


def _silence(conn, stop):
    _read_header(conn)
    while not stop.is_set():
        try:
            if not conn.recv(256):
                return
        except socket.timeout:
            continue


def _immediate_close(conn, _stop):
    return


def _tls_amqp(conn, _stop):
    _amqp_broker(conn, _stop)


def test_connection_start_frame_is_detected(serve):
    port = serve(_amqp_broker)
    assert _detect_amqp_plaintext("127.0.0.1", port, timeout=1) is True


def test_protocol_header_version_mismatch_reply_is_detected(serve):
    port = serve(_amqp_version_mismatch)
    assert _detect_amqp_plaintext("127.0.0.1", port, timeout=1) is True


def test_amqp10_protocol_header_reply_is_detected(serve):
    port = serve(_amqp10_header_reply)
    assert _detect_amqp_plaintext("127.0.0.1", port, timeout=1) is True


def test_echoed_probe_header_is_not_amqp(serve):
    """257 review WR-01: an echo service reflects ``AMQP\\x00\\x00\\x09\\x01``
    byte-for-byte. That is not a version offer, so it is not a listener."""
    port = serve(_echo)
    assert _detect_amqp_plaintext("127.0.0.1", port, timeout=1) is False


def test_tls_server_is_not_amqp(serve, tmp_path):
    port = serve(_tls_amqp, ssl_context=_self_signed_context(tmp_path))
    assert _detect_amqp_plaintext("127.0.0.1", port, timeout=1) is False


def test_tls_alert_record_is_not_amqp(serve):
    """What OpenSSL/Erlang TLS listeners (lab 25671, 26380) send to a non-TLS
    first record: a fatal alert record (protocol_version / unexpected_message)."""
    def _alert(conn, _stop):
        _read_header(conn)
        conn.sendall(b"\x15\x03\x03\x00\x02\x02\x46")

    port = serve(_alert)
    assert _detect_amqp_plaintext("127.0.0.1", port, timeout=1) is False


def test_redis_err_reply_is_not_amqp(serve):
    port = serve(_redis_err)
    assert _detect_amqp_plaintext("127.0.0.1", port, timeout=1) is False


def test_kafka_shaped_reply_is_not_amqp(serve):
    port = serve(_kafka_shaped)
    assert _detect_amqp_plaintext("127.0.0.1", port, timeout=1) is False


def test_random_bytes_reply_is_not_amqp(serve):
    port = serve(_random_bytes)
    assert _detect_amqp_plaintext("127.0.0.1", port, timeout=1) is False


def test_method_frame_other_than_connection_start_is_not_amqp(serve):
    port = serve(_wrong_method)
    assert _detect_amqp_plaintext("127.0.0.1", port, timeout=1) is False


def test_non_method_frame_is_not_amqp(serve):
    port = serve(_heartbeat_frame)
    assert _detect_amqp_plaintext("127.0.0.1", port, timeout=1) is False


def test_silence_until_timeout_is_not_amqp(serve):
    port = serve(_silence)
    assert _detect_amqp_plaintext("127.0.0.1", port, timeout=1) is False


def test_immediate_close_is_not_amqp(serve):
    port = serve(_immediate_close)
    assert _detect_amqp_plaintext("127.0.0.1", port, timeout=1) is False


def test_connection_refused_is_not_amqp():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    assert _detect_amqp_plaintext("127.0.0.1", port, timeout=1) is False


def test_split_connection_start_is_still_read(serve):
    """recv may return short reads; the probe loops until the frame prefix is in."""
    import time

    def _split(conn, _stop):
        _read_header(conn)
        for b in _connection_start_frame()[:16]:
            conn.sendall(bytes([b]))
            time.sleep(0.01)

    port = serve(_split)
    assert _detect_amqp_plaintext("127.0.0.1", port, timeout=1) is True


def test_drip_feed_reply_is_bounded_by_one_overall_timeout(serve):
    """257 review WR-02: a peer that drips a Connection.Start one byte just
    under the per-recv timeout must not stretch the probe past ``timeout``
    (8 + 3 reads used to allow ~11 x timeout)."""
    import time

    def _drip(conn, stop):
        _read_header(conn)
        for b in _connection_start_frame()[:11]:
            if stop.wait(0.4):
                return
            conn.sendall(bytes([b]))

    port = serve(_drip)
    start = time.monotonic()
    _detect_amqp_plaintext("127.0.0.1", port, timeout=0.5)
    elapsed = time.monotonic() - start
    assert elapsed < 0.5 + 0.5, f"probe took {elapsed:.2f}s for timeout=0.5"
