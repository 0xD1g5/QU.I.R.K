"""Shared loopback JWKS server for Phase 230 DETECT-03/04 wire tests.

Do not import outside tests/.

The server records ``(path, headers)`` for every GET on ``server.seen`` and
answers each with a tiny JWKS document, so a test can assert exactly what a
real ``scan_jwt_endpoint`` fetch put on the wire (D-11).
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

_JWKS_BODY = json.dumps(
    {"keys": [{"kty": "RSA", "alg": "RS256", "kid": "t230", "n": "AQAB", "e": "AQAB"}]}
).encode("utf-8")


def make_jwks_server() -> HTTPServer:
    """Start a loopback JWKS server on an ephemeral port (daemon thread)."""

    class Handler(BaseHTTPRequestHandler):
        timeout = 5

        def do_GET(self) -> None:  # noqa: N802 (stdlib API)
            self.server.seen.append((self.path, dict(self.headers)))  # type: ignore[attr-defined]
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(_JWKS_BODY)))
            self.end_headers()
            self.wfile.write(_JWKS_BODY)

        def log_message(self, *args, **kwargs) -> None:  # silence
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.timeout = 5
    server.seen = []  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


@pytest.fixture
def jwks_server():
    server = make_jwks_server()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def make_discovery_server(jwks_uri: str) -> HTTPServer:
    """Loopback OIDC server whose discovery document names ``jwks_uri``.

    The two JWKS paths probed before discovery answer 404, so the scanner must
    follow ``jwks_uri`` (CR-01 two-origin wire test). Records ``(path, headers)``
    on ``server.seen`` exactly like ``make_jwks_server``.
    """
    body = json.dumps({"issuer": "t230", "jwks_uri": jwks_uri}).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        timeout = 5

        def do_GET(self) -> None:  # noqa: N802 (stdlib API)
            self.server.seen.append((self.path, dict(self.headers)))  # type: ignore[attr-defined]
            if self.path.split("?", 1)[0] != "/.well-known/openid-configuration":
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args, **kwargs) -> None:  # silence
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.timeout = 5
    server.seen = []  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


# ---------------------------------------------------------------------------
# Phase 266 D-05: loopback HTTPS server for the REST fuzzer credential wire tests
# ---------------------------------------------------------------------------

def _write_test_pki(directory: str) -> tuple[str, str, str]:
    """Write a throwaway CA and a leaf cert (IP 127.0.0.1 + DNS localhost SANs).

    Returns (ca_path, leaf_cert_path, leaf_key_path).
    """
    import datetime
    import ipaddress
    import os

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    now = datetime.datetime.now(datetime.timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "QUIRK test CA 266")])
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True, content_commitment=False, key_encipherment=False,
                data_encipherment=False, key_agreement=False, key_cert_sign=True,
                crl_sign=True, encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False
        )
        .sign(ca_key, hashes.SHA256())
    )
    leaf_key = ec.generate_private_key(ec.SECP256R1())
    leaf_cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")]))
        .issuer_name(ca_name)
        .public_key(leaf_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName([
                x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
                x509.DNSName("localhost"),
            ]),
            critical=False,
        )
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())
    )
    ca_path = os.path.join(directory, "ca.pem")
    cert_path = os.path.join(directory, "leaf.pem")
    key_path = os.path.join(directory, "leaf.key")
    with open(ca_path, "wb") as fh:
        fh.write(ca_cert.public_bytes(serialization.Encoding.PEM))
    with open(cert_path, "wb") as fh:
        fh.write(leaf_cert.public_bytes(serialization.Encoding.PEM))
    with open(key_path, "wb") as fh:
        fh.write(
            leaf_key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
    return ca_path, cert_path, key_path


def make_https_server(
    handler_factory=None,
    *,
    expect_credential=None,
    redirect_path: str | None = None,
    redirect_location: str = "https://elsewhere.invalid/",
):
    """Start a loopback HTTPS server on 127.0.0.1:0 (daemon thread).

    Returns ``(server, ca_path)``. The leaf certificate carries
    ``IPAddress(127.0.0.1)`` and ``DNSName(localhost)`` SANs and is signed by a
    throwaway CA written to ``server.tmpdir`` (pass ``ca_path`` as
    ``session.verify``). ``server.seen`` records ``(path, headers)`` per GET.

    Default handler: ``redirect_path`` (if set) answers 302 to
    ``redirect_location``; otherwise 200 when ``expect_credential(path, headers)``
    is true (or when no predicate is given) and 401 without it.
    ``handler_factory(default_cls)`` may return a replacement handler class.
    Shut down with ``shutdown()`` + ``server_close()``; remove ``server.tmpdir``.
    """
    import ssl
    import tempfile

    class Handler(BaseHTTPRequestHandler):
        timeout = 5

        def do_GET(self) -> None:  # noqa: N802 (stdlib API)
            headers = dict(self.headers)
            self.server.seen.append((self.path, headers))  # type: ignore[attr-defined]
            if redirect_path is not None and self.path.split("?", 1)[0] == redirect_path:
                self.send_response(302)
                self.send_header("Location", redirect_location)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            ok = expect_credential is None or expect_credential(self.path, headers)
            body = b"ok" if ok else b"unauthorized"
            self.send_response(200 if ok else 401)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args, **kwargs) -> None:  # silence
            return

    handler_cls = handler_factory(Handler) if handler_factory is not None else Handler
    tmpdir = tempfile.mkdtemp(prefix="quirk-266-https-")
    ca_path, cert_path, key_path = _write_test_pki(tmpdir)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert_path, key_path)

    server = HTTPServer(("127.0.0.1", 0), handler_cls)
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    server.timeout = 5
    server.seen = []  # type: ignore[attr-defined]
    server.tmpdir = tmpdir  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, ca_path
