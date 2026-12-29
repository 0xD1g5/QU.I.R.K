"""Loopback TLS stand-ins for the broker, certificate and key tests (Phase 277-01).

``TlsPeer`` is a context manager that listens on 127.0.0.1 (ephemeral port) and
speaks TLS. After the handshake it answers only its own family's greeting and
closes on anything else, the way a real Redis, Kafka or AMQP server does when it
receives a foreign protocol's bytes:

- ``redis``  : answers an inline ``PING`` with ``redis_reply`` (default ``+PONG``).
- ``kafka``  : answers a Kafka ApiVersions request by echoing the correlation id.
- ``amqp``   : answers the AMQP 0-9-1 header with a Connection.Start method frame.
- ``silent`` : completes the handshake, reads, and never answers.

Options cover what the Phase 277 tests need: TLS version limits, the server's
cipher string (so the non-forward-secret suites the lab's redis-tls service offers
can be reproduced), a client certificate requirement, a fixed non-broker answer
(an HTTP 400 line, as ordinary HTTPS gives), and a peer that accepts TCP and never
answers the handshake.

What each connection received after the handshake is recorded in ``received`` so a
test can assert what was sent and that no credential was.

The server key is an RSA key made with ``cryptography`` in a temporary directory
(or in ``workdir``) and discarded at close; a test may pass ``certfile`` and
``keyfile`` instead. No key or certificate is committed by this module.

``make_rsa_pss_cert`` makes an RSA-PSS key and certificate with the openssl
command line, for handshake tests; see ``OPENSSL`` and ``requires_openssl``.

Every socket has a timeout, every thread is a daemon, and closing the peer joins
them and leaves no listener behind.
"""
from __future__ import annotations

import datetime
import shutil
import socket
import ssl
import struct
import tempfile
import threading
import time
from pathlib import Path

import pytest

from tests.cli_helpers import run_fork_safe

FAMILIES = ("redis", "kafka", "amqp", "silent")

AMQP_HEADER = b"AMQP\x00\x00\x09\x01"
HTTP_400 = b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"

OPENSSL = shutil.which("openssl")
requires_openssl = pytest.mark.skipif(OPENSSL is None, reason="openssl not on PATH")

_CONN_TIMEOUT = 3.0


def _make_server_cert(workdir: Path) -> tuple[str, str]:
    """RSA 2048 self-signed certificate for 127.0.0.1 / localhost; key stays in workdir."""
    import ipaddress

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=30))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
            ),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    cert_path = workdir / "peer-cert.pem"
    key_path = workdir / "peer-key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return str(cert_path), str(key_path)


def make_rsa_pss_cert(workdir: Path, bits: int = 2048, name: str = "pss") -> tuple[str, str]:
    """RSA-PSS (id-RSASSA-PSS) key and self-signed certificate via the openssl CLI.

    Returns ``(certfile, keyfile)`` inside ``workdir``. Skips the calling test when
    openssl is missing or cannot make the key (same rule as test_lab_cert_generation).
    """
    if OPENSSL is None:
        pytest.skip("openssl not on PATH")
    cert = Path(workdir) / f"{name}-{bits}.pem"
    key = Path(workdir) / f"{name}-{bits}.key"
    proc = run_fork_safe(
        [
            OPENSSL, "req", "-x509", "-newkey", "rsa-pss",
            "-pkeyopt", f"rsa_keygen_bits:{bits}",
            "-keyout", str(key), "-nodes", "-out", str(cert),
            "-days", "30", "-subj", "/CN=localhost",
            "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
        ],
        timeout=60,
    )
    if proc.returncode != 0 or not cert.exists():
        pytest.skip(f"this openssl cannot make an rsa-pss key: {proc.stderr[-200:]}")
    return str(cert), str(key)


def _read_n(conn: socket.socket, n: int, deadline: float) -> bytes:
    buf = b""
    while len(buf) < n:
        left = deadline - time.monotonic()
        if left <= 0:
            break
        conn.settimeout(left)
        chunk = conn.recv(n - len(buf))
        if not chunk:
            break
        buf += chunk
    return buf


class TlsPeer:
    """TLS server on 127.0.0.1 for one broker family. Use as a context manager."""

    def __init__(
        self,
        family: str = "redis",
        *,
        redis_reply: bytes = b"+PONG\r\n",
        min_version: ssl.TLSVersion | None = None,
        max_version: ssl.TLSVersion | None = None,
        ciphers: str | None = None,
        require_client_cert: bool = False,
        fixed_answer: bytes | None = None,
        hang_handshake: bool = False,
        certfile: str | None = None,
        keyfile: str | None = None,
        workdir: Path | None = None,
        port: int = 0,
    ):
        if family not in FAMILIES:
            raise ValueError(f"unknown family {family!r}; expected one of {FAMILIES}")
        self.family = family
        self.redis_reply = redis_reply
        self.fixed_answer = fixed_answer
        self.hang_handshake = hang_handshake
        self._tmp = None
        if certfile is None or keyfile is None:
            if workdir is None:
                self._tmp = tempfile.TemporaryDirectory(prefix="tlspeer-")
                workdir = Path(self._tmp.name)
            certfile, keyfile = _make_server_cert(Path(workdir))
        self.certfile = certfile
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(certfile, keyfile)
        if min_version is not None:
            ctx.minimum_version = min_version
        if max_version is not None:
            ctx.maximum_version = max_version
        if ciphers is not None:
            ctx.set_ciphers(ciphers)
        if require_client_cert:
            ctx.verify_mode = ssl.CERT_REQUIRED
            ctx.load_verify_locations(certfile)
        self._ctx = ctx

        self._lock = threading.Lock()
        self.accepted = 0          # TCP connections accepted
        self.handshakes = 0        # TLS handshakes completed
        self.handshake_failures = 0
        self.received: list[bytes] = []   # application bytes per connection, in order
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", port))
        self._sock.listen(16)
        self._sock.settimeout(0.2)
        self.host = "127.0.0.1"
        self.port = self._sock.getsockname()[1]
        self._acceptor = threading.Thread(target=self._accept_loop, daemon=True)
        self._acceptor.start()

    # -- context manager -------------------------------------------------
    def __enter__(self) -> "TlsPeer":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        self._stop.set()
        try:
            self._sock.close()
        except OSError:
            pass
        self._acceptor.join(timeout=5)
        for t in list(self._threads):
            t.join(timeout=5)
        leaked = [t for t in [self._acceptor, *self._threads] if t.is_alive()]
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None
        assert not leaked, "TlsPeer thread leaked"

    # -- server ----------------------------------------------------------
    def _accept_loop(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            with self._lock:
                self.accepted += 1
            t = threading.Thread(target=self._serve_one, args=(conn,), daemon=True)
            with self._lock:
                self._threads.append(t)
            t.start()

    def _serve_one(self, conn: socket.socket) -> None:
        try:
            conn.settimeout(_CONN_TIMEOUT)
            if self.hang_handshake:
                self._hold(conn)
                return
            try:
                conn = self._ctx.wrap_socket(conn, server_side=True)
            except (ssl.SSLError, OSError):
                with self._lock:
                    self.handshake_failures += 1
                return
            with self._lock:
                self.handshakes += 1
            data = self._converse(conn)
            with self._lock:
                self.received.append(data)
        except (OSError, struct.error):
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _hold(self, conn) -> None:
        """Read and never answer, until the client closes, the peer stops or the cap ends."""
        end = time.monotonic() + _CONN_TIMEOUT
        while not self._stop.is_set() and time.monotonic() < end:
            try:
                conn.settimeout(0.2)
                if conn.recv(256) == b"":
                    return
            except socket.timeout:
                continue
            except (ssl.SSLError, OSError):
                return

    def _converse(self, conn: socket.socket) -> bytes:
        """Return the application bytes read; reply only to this family's greeting."""
        # A short greeting (a PING sent to an AMQP peer) leaves a real server waiting
        # for more bytes, so the wait is bounded below the usual 2 s client timeout.
        deadline = time.monotonic() + 1.0
        got = b""
        try:
            if self.fixed_answer is not None:
                conn.settimeout(1.0)
                got = conn.recv(512)
                conn.sendall(self.fixed_answer)
                return got
            if self.family == "redis":
                conn.settimeout(1.0)
                got = conn.recv(512)
                if got.startswith(b"PING"):
                    conn.sendall(self.redis_reply)
            elif self.family == "kafka":
                head = _read_n(conn, 4, deadline)
                got = head
                if len(head) == 4:
                    (size,) = struct.unpack(">i", head)
                    if 8 <= size <= 4096:
                        body = _read_n(conn, size, deadline)
                        got += body
                        api_key, _ver, corr = struct.unpack(">hhi", body[:8])
                        if api_key == 18:
                            payload = struct.pack(">i", corr) + b"\x00\x00\x00\x00\x00\x00"
                            conn.sendall(struct.pack(">i", len(payload)) + payload)
            elif self.family == "amqp":
                got = _read_n(conn, 8, deadline)
                if got == AMQP_HEADER:
                    # Connection.Start: class 10, method 10, version 0-9, empty tables.
                    payload = struct.pack(">HHBB", 10, 10, 0, 9) + b"\x00" * 4 + struct.pack(">I", 5) + b"PLAIN"
                    payload += struct.pack(">I", 5) + b"en_US"
                    conn.sendall(struct.pack(">BHI", 1, 0, len(payload)) + payload + b"\xce")
            else:  # silent
                self._hold(conn)
        except (OSError, struct.error):
            pass
        return got
