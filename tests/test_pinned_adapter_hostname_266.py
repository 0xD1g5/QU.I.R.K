"""Phase 266-02 (FUZZ-05 reachability): PinnedIPAdapter verifies the real hostname.

The SSRF pin (``quirk/util/pinned_adapter.py``) rewrites the request netloc to
the validated IP so the connect never re-resolves the name. Before 266-02 that
rewrite also made urllib3 verify the certificate against, and send SNI for,
the pinned IP, so every pinned HTTPS request to a server whose certificate
carries only a DNS SAN failed ``CERTIFICATE_VERIFY_FAILED``.

These tests run a loopback HTTPS server whose leaf certificate carries ONLY
``DNSName("quirk-pin.test")`` and prove, through a real TLS handshake:

* the request verifies against the original hostname and reaches the server;
* a certificate for a different hostname still fails verification;
* the TCP connection goes to the pinned IP and the name is never resolved;
* ``verify=False`` callers still connect (no new verification) and send SNI;
* the server receives SNI and a ``Host`` header for the original name.
"""
from __future__ import annotations

import datetime
import os
import shutil
import socket
import ssl
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
import requests

from quirk.util.pinned_adapter import PinnedIPAdapter

_NAME = "quirk-pin.test"
_OTHER = "other-name.test"


def _write_dns_only_pki(directory: str) -> tuple[str, str, str]:
    """Throwaway CA + leaf whose only SAN is DNSName(quirk-pin.test)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    now = datetime.datetime.now(datetime.timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "QUIRK test CA 266-02")])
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
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, _NAME)]))
        .issuer_name(ca_name)
        .public_key(leaf_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(_NAME)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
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


class _Handler(BaseHTTPRequestHandler):
    timeout = 5

    def do_GET(self) -> None:  # noqa: N802 (stdlib API)
        self.server.seen.append(  # type: ignore[attr-defined]
            {"path": self.path, "host": self.headers.get("Host"),
             "local": self.connection.getsockname()[0]}
        )
        body = b"unauthorized"
        self.send_response(401)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args, **kwargs) -> None:  # silence
        return


@pytest.fixture
def dns_only_server():
    tmpdir = tempfile.mkdtemp(prefix="quirk-266-02-")
    ca_path, cert_path, key_path = _write_dns_only_pki(tmpdir)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert_path, key_path)
    sni_seen: list = []

    def _sni(_sslobj, name, _ctx):
        sni_seen.append(name)

    ctx.sni_callback = _sni
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    server.timeout = 5
    server.seen = []  # type: ignore[attr-defined]
    server.sni_seen = sni_seen  # type: ignore[attr-defined]
    server.ca_path = ca_path  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(tmpdir, ignore_errors=True)


@pytest.fixture
def no_name_resolution(monkeypatch):
    """Record every getaddrinfo host; refuse the two test names outright."""
    looked_up: list = []
    real = socket.getaddrinfo

    def _guard(host, *args, **kwargs):
        looked_up.append(host)
        if host in (_NAME, _OTHER):
            raise socket.gaierror(socket.EAI_NONAME, f"refused by test: {host}")
        return real(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", _guard)
    return looked_up


def _pinned_session(url: str, verify) -> requests.Session:
    session = requests.Session()
    session.verify = verify
    session.trust_env = False  # no proxy env may route the probe elsewhere
    session.mount(url, PinnedIPAdapter("127.0.0.1"))
    return session


def test_dns_san_certificate_verifies_through_the_pin(dns_only_server, no_name_resolution):
    port = dns_only_server.server_address[1]
    url = f"https://{_NAME}:{port}/"
    session = _pinned_session(url, dns_only_server.ca_path)
    resp = session.get(url, timeout=5)
    assert resp.status_code == 401
    assert dns_only_server.seen and dns_only_server.seen[-1]["path"] == "/"


def test_wrong_hostname_certificate_still_fails(dns_only_server, no_name_resolution):
    port = dns_only_server.server_address[1]
    url = f"https://{_OTHER}:{port}/"
    session = _pinned_session(url, dns_only_server.ca_path)
    with pytest.raises(requests.exceptions.SSLError) as excinfo:
        session.get(url, timeout=5)
    # The verification failure is about the ORIGINAL name, not the pinned IP.
    assert _OTHER in str(excinfo.value)
    assert dns_only_server.seen == []


def test_connection_goes_to_pinned_ip_without_resolving_the_name(
    dns_only_server, no_name_resolution
):
    port = dns_only_server.server_address[1]
    url = f"https://{_NAME}:{port}/"
    session = _pinned_session(url, dns_only_server.ca_path)
    resp = session.get(url, timeout=5)
    assert resp.status_code == 401
    assert _NAME not in no_name_resolution
    assert dns_only_server.seen[-1]["local"] == "127.0.0.1"


def test_verify_false_connects_and_sends_original_sni(dns_only_server, no_name_resolution):
    port = dns_only_server.server_address[1]
    url = f"https://{_OTHER}:{port}/"
    session = _pinned_session(url, False)
    resp = session.get(url, timeout=5)
    assert resp.status_code == 401
    assert dns_only_server.sni_seen[-1] == _OTHER


def test_sni_names_the_original_host(dns_only_server, no_name_resolution):
    port = dns_only_server.server_address[1]
    url = f"https://{_NAME}:{port}/"
    session = _pinned_session(url, dns_only_server.ca_path)
    session.get(url, timeout=5)
    assert dns_only_server.sni_seen[-1] == _NAME


def test_host_header_names_the_original_host(dns_only_server, no_name_resolution):
    port = dns_only_server.server_address[1]
    url = f"https://{_NAME}:{port}/"
    session = _pinned_session(url, False)  # measure the header independent of TLS verify
    session.get(url, timeout=5)
    assert dns_only_server.seen[-1]["host"] == f"{_NAME}:{port}"


def test_caller_supplied_host_header_is_not_overwritten(dns_only_server, no_name_resolution):
    port = dns_only_server.server_address[1]
    url = f"https://{_NAME}:{port}/"
    session = _pinned_session(url, False)
    session.get(url, timeout=5, headers={"Host": "explicit.example"})
    assert dns_only_server.seen[-1]["host"] == "explicit.example"


def test_injected_host_header_does_not_outlive_the_send(dns_only_server, no_name_resolution):
    """A redirect re-prepares from resp.request; an injected Host must not ride along."""
    port = dns_only_server.server_address[1]
    url = f"https://{_NAME}:{port}/"
    session = _pinned_session(url, False)
    resp = session.get(url, timeout=5)
    assert dns_only_server.seen[-1]["host"] == f"{_NAME}:{port}"
    assert "Host" not in resp.request.headers
