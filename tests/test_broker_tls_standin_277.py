"""Phase 277-01: the loopback TLS stand-ins answer only their own family, and the
public RSA-PSS certificates really carry an id-RSASSA-PSS key (D-14 groundwork).

Loopback only, no real network. Keys are made at test time in tmp_path.
"""
from __future__ import annotations

import socket
import ssl
import struct
import time
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding

from tests.broker_tls_helpers import (
    AMQP_HEADER,
    HTTP_400,
    TlsPeer,
    make_rsa_pss_cert,
    requires_openssl,
)

PSS_DIR = Path(__file__).resolve().parent / "fixtures" / "rsa_pss_certs"

OID_RSASSA_PSS = "1.2.840.113549.1.1.10"
OID_RSA = "1.2.840.113549.1.1.1"

_KAFKA_FRAME = (lambda hdr: struct.pack(">i", len(hdr)) + hdr)(
    struct.pack(">hhih", 18, 0, 0x51524B31, 5) + b"quirk"
)
GREETINGS = {"redis": b"PING\r\n", "kafka": _KAFKA_FRAME, "amqp": AMQP_HEADER}

TLS12 = {"min_version": ssl.TLSVersion.TLSv1_2, "max_version": ssl.TLSVersion.TLSv1_2}
TLS13 = {"min_version": ssl.TLSVersion.TLSv1_3, "max_version": ssl.TLSVersion.TLSv1_3}


def _client_ctx() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _talk(port: int, greeting: bytes, *, ctx: ssl.SSLContext | None = None, wait: float = 2.0):
    """Handshake, send ``greeting``, read once. Returns (reply, version, cipher)."""
    ctx = ctx or _client_ctx()
    with socket.create_connection(("127.0.0.1", port), timeout=wait) as raw:
        with ctx.wrap_socket(raw) as tls:
            tls.settimeout(wait)
            version, cipher = tls.version(), tls.cipher()
            tls.sendall(greeting)
            try:
                reply = tls.recv(512)
            except (ssl.SSLError, ConnectionError, TimeoutError):
                reply = b""
            return reply, version, cipher


@pytest.mark.parametrize("version_opts,expected", [(TLS12, "TLSv1.2"), (TLS13, "TLSv1.3")], ids=["tls12", "tls13"])
@pytest.mark.parametrize("family", ["redis", "kafka", "amqp"])
@pytest.mark.parametrize("greeting_family", ["redis", "kafka", "amqp"])
def test_each_standin_answers_only_its_own_greeting(family, greeting_family, version_opts, expected):
    with TlsPeer(family, **version_opts) as peer:
        reply, version, _cipher = _talk(peer.port, GREETINGS[greeting_family])
    assert version == expected
    if family == greeting_family:
        assert reply, f"{family} peer must answer its own greeting"
        if family == "redis":
            assert reply == b"+PONG\r\n"
        elif family == "kafka":
            size, corr = struct.unpack(">ii", reply[:8])
            assert size >= 4 and corr == 0x51524B31
        else:
            assert reply[:3] == bytes([1, 0, 0]) and struct.unpack(">HH", reply[7:11]) == (10, 10)
    else:
        assert reply == b"", f"{family} peer answered a {greeting_family} greeting"


def test_redis_peer_can_answer_noauth():
    with TlsPeer("redis", redis_reply=b"-NOAUTH Authentication required.\r\n", **TLS13) as peer:
        reply, _v, _c = _talk(peer.port, GREETINGS["redis"])
    assert reply.startswith(b"-NOAUTH")


def test_received_bytes_are_recorded_per_connection():
    with TlsPeer("redis", **TLS13) as peer:
        _talk(peer.port, b"PING\r\n")
        _talk(peer.port, b"GET secret\r\n")
        # the server thread records after it replies; give it a moment
        deadline = time.monotonic() + 2
        while len(peer.received) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert sorted(peer.received) == sorted([b"PING\r\n", b"GET secret\r\n"])
        assert peer.accepted == 2 and peer.handshakes == 2


def test_silent_peer_completes_handshake_and_never_answers():
    with TlsPeer("silent", **TLS13) as peer:
        t0 = time.monotonic()
        ctx = _client_ctx()
        with socket.create_connection(("127.0.0.1", peer.port), timeout=2) as raw:
            with ctx.wrap_socket(raw) as tls:
                tls.settimeout(0.5)
                tls.sendall(GREETINGS["redis"])
                with pytest.raises(socket.timeout):
                    tls.recv(64)
        assert time.monotonic() - t0 < 2.5
        assert peer.handshakes == 1


@pytest.mark.parametrize("opts", [TLS12, TLS13], ids=["tls12", "tls13"])
def test_client_certificate_peer_refuses_a_client_without_one(opts):
    with TlsPeer("redis", require_client_cert=True, **opts) as peer:
        try:
            reply, _v, _c = _talk(peer.port, GREETINGS["redis"])
        except (ssl.SSLError, ConnectionError, OSError):
            reply = b""
        assert reply == b""
        deadline = time.monotonic() + 2
        while peer.handshake_failures < 1 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert peer.handshakes == 0
        assert peer.handshake_failures == 1


def test_fixed_answer_peer_returns_the_same_line_to_any_greeting():
    with TlsPeer("redis", fixed_answer=HTTP_400, **TLS13) as peer:
        for family in GREETINGS:
            reply, _v, _c = _talk(peer.port, GREETINGS[family])
            assert reply == HTTP_400


def test_hanging_handshake_peer_accepts_tcp_and_never_completes_tls():
    with TlsPeer("redis", hang_handshake=True) as peer:
        with pytest.raises((socket.timeout, ssl.SSLError, OSError)):
            _talk(peer.port, GREETINGS["redis"], wait=0.5)
        assert peer.accepted == 1
        assert peer.handshakes == 0


def test_non_forward_secret_suites_match_the_labs_redis_tls_service():
    """labs/redis-tls offers only AES128-SHA:AES256-SHA on TLS 1.2. Python's default
    client context offers no RSA key exchange suite, so it fails; a client that does
    offer them gets +PONG. Plan 05 depends on this being reproducible."""
    with TlsPeer("redis", ciphers="AES128-SHA:AES256-SHA:@SECLEVEL=0", **TLS12) as peer:
        with pytest.raises((ssl.SSLError, ConnectionError, OSError)):
            _talk(peer.port, GREETINGS["redis"])
        ctx = _client_ctx()
        ctx.set_ciphers("ALL:@SECLEVEL=0")
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        reply, version, cipher = _talk(peer.port, GREETINGS["redis"], ctx=ctx)
    assert reply == b"+PONG\r\n"
    assert version == "TLSv1.2"
    assert cipher[0] in ("AES128-SHA", "AES256-SHA")


def test_closing_the_peer_leaves_no_listener():
    peer = TlsPeer("redis", **TLS13)
    port = peer.port
    peer.close()
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=0.5).close()


def test_unknown_family_is_rejected():
    with pytest.raises(ValueError):
        TlsPeer("memcached")


def test_peer_can_serve_a_given_certificate(tmp_path):
    """The certificate path option: a peer serving an RSA-PSS key is reachable and
    presents that key."""
    cert, key = make_rsa_pss_cert(tmp_path, 2048)
    with TlsPeer("redis", certfile=cert, keyfile=key, **TLS13) as peer:
        ctx = _client_ctx()
        with socket.create_connection(("127.0.0.1", peer.port), timeout=2) as raw:
            with ctx.wrap_socket(raw) as tls:
                der = tls.getpeercert(binary_form=True)
    assert _spki_algorithm_oid(der) == OID_RSASSA_PSS


# --------------------------------------------------------------------------
# RSA-PSS certificate fixtures
# --------------------------------------------------------------------------

def _der(buf: bytes, pos: int) -> tuple[int, int, int]:
    """Return (tag, content_start, content_end) of the TLV at ``pos``."""
    tag = buf[pos]
    ln = buf[pos + 1]
    start = pos + 2
    if ln & 0x80:
        n = ln & 0x7F
        ln = int.from_bytes(buf[pos + 2:pos + 2 + n], "big")
        start = pos + 2 + n
    return tag, start, start + ln


def _oid_text(content: bytes) -> str:
    first = content[0]
    arcs = [first // 40, first % 40]
    val = 0
    for b in content[1:]:
        val = (val << 7) | (b & 0x7F)
        if not b & 0x80:
            arcs.append(val)
            val = 0
    return ".".join(str(a) for a in arcs)


def _spki_algorithm_oid(cert_der: bytes) -> str:
    """Algorithm OID of the certificate's SubjectPublicKeyInfo, read from the raw DER.

    cryptography re-serialises some keys, so the raw bytes are the honest source.
    """
    _t, cs, _ce = _der(cert_der, 0)            # Certificate
    _t, tbs, _tbe = _der(cert_der, cs)         # TBSCertificate
    pos = tbs
    tag, s, e = _der(cert_der, pos)
    if tag == 0xA0:                            # explicit [0] version
        pos = e
    # serial, signature, issuer, validity, subject
    for _ in range(5):
        _t, _s, e = _der(cert_der, pos)
        pos = e
    _t, spki_start, _e = _der(cert_der, pos)   # SubjectPublicKeyInfo
    _t, alg_start, _e = _der(cert_der, spki_start)   # AlgorithmIdentifier
    tag, oid_s, oid_e = _der(cert_der, alg_start)
    assert tag == 0x06
    return _oid_text(cert_der[oid_s:oid_e])


def _sig_algorithm_oid(cert: x509.Certificate) -> str:
    return cert.signature_algorithm_oid.dotted_string


FIXTURES = [
    ("rsa-pss-1024.pem", OID_RSASSA_PSS, 1024),
    ("rsa-pss-2048.pem", OID_RSASSA_PSS, 2048),
    ("rsa-pss-3072.pem", OID_RSASSA_PSS, 3072),
    ("rsa-pss-4096.pem", OID_RSASSA_PSS, 4096),
    ("rsa-key-pss-signature-2048.pem", OID_RSA, 2048),
]


@pytest.mark.parametrize("name,oid,bits", FIXTURES, ids=[f[0] for f in FIXTURES])
def test_public_pss_fixture_has_the_documented_key_oid_and_size(name, oid, bits):
    cert = x509.load_pem_x509_certificate((PSS_DIR / name).read_bytes())
    assert _spki_algorithm_oid(cert.public_bytes(Encoding.DER)) == oid
    assert cert.public_key().key_size == bits
    # every file is signed with RSASSA-PSS, including the plain RSA key's
    assert _sig_algorithm_oid(cert) == OID_RSASSA_PSS


def test_no_private_key_is_committed_beside_the_certificates():
    files = sorted(PSS_DIR.iterdir())
    assert {p.name for p in files} >= {f[0] for f in FIXTURES} | {"README.md"}
    for p in files:
        assert "PRIVATE KEY" not in p.read_text(errors="replace"), p.name
    assert not [p for p in files if p.suffix in (".key", ".der", ".p12", ".pfx")]


@requires_openssl
def test_generated_pss_certificate_matches_the_committed_kind(tmp_path):
    cert_path, key_path = make_rsa_pss_cert(tmp_path, 2048)
    cert = x509.load_pem_x509_certificate(Path(cert_path).read_bytes())
    assert _spki_algorithm_oid(cert.public_bytes(Encoding.DER)) == OID_RSASSA_PSS
    assert str(tmp_path) in key_path
