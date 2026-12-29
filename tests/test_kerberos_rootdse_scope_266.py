"""UAT-266-11: the rootDSE read is a BASE-scope search of the empty DN.

Ledger ``261222-kerberos-rootdse-read-subtree-scope``.  ``_read_naming_context``
searched base ``''`` with ldap3's default SUBTREE scope.  A real Samba AD DC
answers that with operationsError and no entry, so an IP-literal Kerberos
target got a realm-unknown row saying the directory exposed no realm, while a
BASE search of the same DC returned ``DC=quirk,DC=lab``.

The peer below is a loopback LDAP server driven by the real ldap3 client: it
decodes each request with ldap3's own RFC 4511 ASN.1 spec and answers like
Samba does, operationsError for any non-BASE search and the entry for a BASE
one.  No subprocess; ldap3 is installed in the Linux Full Suite (``[all]``).
"""
import functools
import json
import socket
import threading

import pytest
from pyasn1.codec.ber import decoder
from pyasn1.error import PyAsn1Error
import ldap3
from ldap3.protocol.rfc4511 import LDAPMessage

from quirk.scanner import kerberos_scanner as ks
from tests import kerberos_wire_helpers as kwh

ROOT_DN = "DC=quirk,DC=lab"
SUCCESS, OPERATIONS_ERROR = 0, 1
BASE_OBJECT = 0


def _tlv(tag: int, body: bytes) -> bytes:
    n = len(body)
    if n < 0x80:
        head = bytes([n])
    else:
        raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
        head = bytes([0x80 | len(raw)]) + raw
    return bytes([tag]) + head + body


def _octets(value: str) -> bytes:
    return _tlv(0x04, value.encode())


def _message(msg_id: int, op: bytes) -> bytes:
    # An ASN.1 INTEGER is signed: 128 needs a leading zero byte or it reads as -128.
    return _tlv(0x30, _tlv(0x02, msg_id.to_bytes(msg_id.bit_length() // 8 + 1, "big")) + op)


def _result(app_tag: int, code: int) -> bytes:
    return _tlv(app_tag, _tlv(0x0A, bytes([code])) + _octets("") + _octets(""))


def _entry(dn: str, attrs: dict) -> bytes:
    parts = b"".join(
        _tlv(0x30, _octets(k) + _tlv(0x31, b"".join(_octets(v) for v in vals)))
        for k, vals in attrs.items())
    return _tlv(0x64, _octets(dn) + _tlv(0x30, parts))


class SambaLikeLdapPeer:
    """Loopback LDAP peer that rejects every non-BASE search like Samba AD."""

    def __init__(self, enc_types="24"):
        self.enc_types = enc_types
        self.searches = []  # (base, scope) per search request
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.stop = threading.Event()
        self._t = threading.Thread(target=self._serve, daemon=True)
        self._t.start()

    def _serve(self):
        while not self.stop.is_set():
            try:
                c, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            try:
                c.settimeout(5)
                self._session(c)
            except OSError:
                pass
            finally:
                c.close()

    def _session(self, c):
        buf = b""
        while not self.stop.is_set():
            try:
                msg, rest = decoder.decode(buf, asn1Spec=LDAPMessage())
            except PyAsn1Error:
                chunk = c.recv(65535)
                if not chunk:
                    return
                buf += chunk
                continue
            buf = rest
            msg_id = int(msg["messageID"])
            op = msg["protocolOp"]
            name = op.getName()
            if name == "bindRequest":
                c.sendall(_message(msg_id, _result(0x61, SUCCESS)))
            elif name == "searchRequest":
                req = op["searchRequest"]
                base, scope = str(req["baseObject"]), int(req["scope"])
                self.searches.append((base, scope))
                if scope != BASE_OBJECT:
                    c.sendall(_message(msg_id, _result(0x65, OPERATIONS_ERROR)))
                    continue
                if base == "":
                    attrs = {"defaultNamingContext": [ROOT_DN]}
                else:
                    attrs = {"msDS-SupportedEncryptionTypes": [self.enc_types]}
                c.sendall(_message(msg_id, _entry(base, attrs))
                          + _message(msg_id, _result(0x65, SUCCESS)))
            else:  # unbindRequest, or anything else: end the session
                return

    def close(self):
        self.stop.set()
        self.sock.close()


def _probe(peer):
    result, exc, _elapsed = kwh.run_with_watchdog(
        lambda: ks._probe_ldap_anon("127.0.0.1", 3, port=peer.port), 10)
    assert exc is None, exc
    json.dumps(result)
    return result


@pytest.mark.parametrize("counter", [126, 127, 200, 255, 32767])
def test_the_peer_echoes_any_message_id(monkeypatch, counter):
    """ldap3 numbers messages with one counter per process, so the ids seen here
    depend on which tests ran before. The peer once sent 128 as -128."""
    monkeypatch.setattr(ldap3.Server, "_message_counter", counter)
    peer = SambaLikeLdapPeer()
    try:
        result = _probe(peer)
    finally:
        peer.close()
    assert result["ldap_status"] == "ok", result


def test_rootdse_read_uses_base_scope_against_a_samba_like_peer():
    peer = SambaLikeLdapPeer()
    try:
        result = _probe(peer)
    finally:
        peer.close()
    assert peer.searches, "the peer saw no search request"
    assert peer.searches[0] == ("", BASE_OBJECT), peer.searches
    assert result["ldap_status"] == "ok", result
    assert result["default_naming_context"] == ROOT_DN, result


@pytest.mark.parametrize("timeout", [2.7, 0.9])
def test_a_fractional_timeout_still_reads_the_rootdse(timeout):
    """276-04 D-25: the LDAP leg may get what is left of the target deadline, a
    fraction of a second included. ldap3 packs ``receive_timeout`` as a whole
    number, so an unrounded float raised struct.error and lost the leg."""
    peer = SambaLikeLdapPeer()
    try:
        result, exc, _elapsed = kwh.run_with_watchdog(
            lambda: ks._probe_ldap_anon("127.0.0.1", timeout, port=peer.port), 10)
    finally:
        peer.close()
    assert exc is None
    assert result["ldap_status"] == "ok", result
    assert result["default_naming_context"] == ROOT_DN


def test_domain_etype_read_also_uses_base_scope():
    peer = SambaLikeLdapPeer(enc_types="24")
    try:
        result = _probe(peer)
    finally:
        peer.close()
    assert peer.searches == [("", BASE_OBJECT), (ROOT_DN, BASE_OBJECT)], peer.searches
    assert result["msDS-SupportedEncryptionTypes"] == 24, result


def test_ip_literal_chain_takes_the_realm_from_the_rootdse(monkeypatch):
    """The D-17 chain: the KDC echo names nothing, the rootDSE gives QUIRK.LAB."""
    peer = SambaLikeLdapPeer()
    placeholder = ks.REALM_PROBE_PLACEHOLDER
    monkeypatch.setattr(ks, "_probe_kdc_placeholder",
                        lambda *a, **k: (6, placeholder, placeholder))
    monkeypatch.setattr(ks, "_probe_ldap_anon",
                        functools.partial(ks._probe_ldap_anon, port=peer.port))
    try:
        realm, ldap_result, steps = ks._discover_realm_for_ip(
            "127.0.0.1", 3, None, "Administrator")
    finally:
        peer.close()
    assert realm == "QUIRK.LAB", (realm, ldap_result, steps)
    assert steps[-1] == "LDAP rootDSE: realm named", steps
    assert ldap_result["default_naming_context"] == ROOT_DN
