"""276-04 KERB-07: a silent KDC, a reply without a realm, and an unbuildable request.

D-14: an IP target whose KDC sends nothing on TCP or UDP is ``kerberos-unreachable``
("the KDC did not answer", OUTCOME_UNREACHABLE); a KDC that replied without
naming a realm keeps the realm-unknown row and OUTCOME_ANSWERED.  D-15: the
placeholder probe makes one UDP attempt when TCP gave no reply.  D-25: one
monotonic deadline per target caps every leg.

CI-visible: no impacket import and no skip construct.  ``_build_request`` is
stubbed and, where a KRB_ERROR must be read, ``decoder`` is replaced by a fake,
so only QUIRK's own socket and ladder code runs.  Every peer is on loopback and
every "blackhole" address is simulated (nothing is sent off the machine).
Upper time bounds are the recorded ``KERBEROS_TARGET_TIMEOUT_MULTIPLIER`` x
timeout + 0.5 s; lower bounds only prove that the legs really ran.
"""
from __future__ import annotations

import json
import socket
import threading
import time
from types import SimpleNamespace

import pytest

import quirk.scanner.kerberos_scanner as ks
from quirk.scanner.target_outcome import (
    OUTCOME_ANSWERED,
    OUTCOME_INVALID_CONFIG,
    OUTCOME_UNREACHABLE,
    TargetOutcomes,
)
from tests import kerberos_wire_helpers as kwh

PH = ks.REALM_PROBE_PLACEHOLDER
LDAP_NO_NC = {"ldap_status": "skipped", "ldap_error": "x", "default_naming_context": ""}
LDAP_NC = {"ldap_status": "ok", "msDS-SupportedEncryptionTypes": None,
           "default_naming_context": "DC=quirk,DC=lab"}
BOUND_MARGIN = 0.5


def _upper(timeout):
    return ks.KERBEROS_TARGET_TIMEOUT_MULTIPLIER * timeout + BOUND_MARGIN


# --- helpers ----------------------------------------------------------------

def _stub_build(monkeypatch, *, fail=None):
    built = []

    def fake_build(principal, realm, canonicalize=False):
        built.append((principal, realm, canonicalize))
        if fail is not None:
            raise fail
        return None, b"x"

    monkeypatch.setattr(ks, "_build_request", fake_build)
    return built


def _arm(monkeypatch, kdc_port, *, ldap=LDAP_NO_NC, ldap_sleeps=False, build_fail=None):
    """No impacket, the KDC port redirected, LDAP stubbed and recorded."""
    monkeypatch.setattr(ks, "IMPACKET_AVAILABLE", True)
    monkeypatch.setattr(ks, "KDC_PORT", kdc_port)
    built = _stub_build(monkeypatch, fail=build_fail)
    ldap_calls = []

    def fake_ldap(host, timeout, logger=None, *, port=389):
        ldap_calls.append((host, timeout))
        if ldap_sleeps:
            time.sleep(timeout)
        return dict(ldap)

    monkeypatch.setattr(ks, "_probe_ldap_anon", fake_ldap)
    return built, ldap_calls


def _redirect_udp(monkeypatch, udp_port):
    """Send every raw UDP datagram of the scanner to ``udp_port`` (the
    ``udp_to_peer`` idea of test_scanner_timeout_bounds, one level lower)."""
    real = ks._kdc_udp_exchange
    timeouts = []

    def to_peer(host, port, message, timeout):
        timeouts.append(timeout)
        return real(host, udp_port, message, timeout)

    monkeypatch.setattr(ks, "_kdc_udp_exchange", to_peer)
    return timeouts


def _scan(target, timeout, budget=20, **kw):
    outcomes = TargetOutcomes([target])
    rows, exc, elapsed = kwh.run_with_watchdog(
        lambda: ks.scan_kerberos_targets([target], timeout=timeout, outcomes=outcomes, **kw),
        budget)
    assert exc is None, repr(exc)
    return rows, outcomes, elapsed


def _outcome(outcomes, target):
    assert len(outcomes.items[target]) == 1, "one target records one outcome"
    return outcomes.items[target][0][0]


class _FakeVal:
    def __init__(self, text):
        self._t = text

    def hasValue(self):
        return True

    def __str__(self):
        return self._t


class _FakeErr:
    """The slice of a decoded KRB_ERROR that QUIRK reads."""

    def __init__(self, code, realm=None, crealm=None):
        self.code, self.realm, self.crealm = code, realm, crealm

    def __getitem__(self, key):
        assert key == "error-code"
        return self.code

    def getComponentByName(self, name, instantiate=False):
        value = {"realm": self.realm, "crealm": self.crealm}[name]
        return None if value is None else _FakeVal(value)


def _fake_decoder(monkeypatch, table):
    """``decoder.decode`` that knows five-byte tags: a tag followed by nothing
    decodes to ``table[tag]``; bytes after the tag are the unparsed remainder;
    anything else raises, as pyasn1 does for bytes that are not a KRB_ERROR."""
    class _Decoder:
        @staticmethod
        def decode(data, asn1Spec=None):
            tag = bytes(data[:5])
            if tag in table:
                return table[tag], bytes(data[5:])
            raise ValueError("not a KRB_ERROR")

    monkeypatch.setattr(ks, "decoder", _Decoder, raising=False)
    monkeypatch.setattr(ks, "KRB_ERROR", lambda: None, raising=False)
    # ``_classify_kdc_reply`` reads these two codes; impacket is absent in CI.
    monkeypatch.setattr(ks, "constants", SimpleNamespace(
        ErrorCodes=SimpleNamespace(
            KDC_ERR_PREAUTH_REQUIRED=SimpleNamespace(value=25),
            KDC_ERR_C_PRINCIPAL_UNKNOWN=SimpleNamespace(value=6))), raising=False)


class _TcpHold:
    """Loopback TCP listener that accepts and never answers, on a fixed port."""

    def __init__(self, port):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", port))
        self.sock.listen(5)
        self.sock.settimeout(0.1)
        self.port = port
        self.accepted = 0
        self._held = []
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._serve, daemon=True)
        self._t.start()

    def _serve(self):
        while not self._stop.is_set():
            try:
                c, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            self.accepted += 1
            self._held.append(c)

    def close(self):
        self._stop.set()
        self._t.join(2)
        for c in self._held:
            c.close()
        self.sock.close()


def _tcp_and_udp_peers(udp_handler):
    """A silent TCP listener and a UDP peer on the SAME port number (the two
    protocols have separate port spaces), so one ``KDC_PORT`` reaches both."""
    for _ in range(50):
        udp = kwh.UdpPeer(udp_handler, require_no_tcp=False)
        try:
            tcp = _TcpHold(udp.port)
        except OSError:
            udp.close()
            continue
        return tcp, udp
    raise RuntimeError("no port number free for both TCP and UDP")  # pragma: no cover


class _Spy:
    """``socket.socket`` whose TCP connects take ``connect_delay`` seconds
    (never longer than the socket's own timeout, which then raises a timeout),
    with ``blackholes`` that never answer, and a faked name lookup.  Peers made
    before the spy is installed are unaffected."""

    def __init__(self, monkeypatch, *, connect_delay=0.0, blackholes=(), names=None,
                 stream_lookup_delay=0.0):
        real_socket = socket.socket
        real_gai = socket.getaddrinfo
        spy = self
        self.connects = []
        self.lookups = []

        class Tracked(real_socket):
            def connect(self, addr):
                if self.type == socket.SOCK_STREAM:
                    t = self.gettimeout()
                    spy.connects.append((addr[0], t))
                    if addr[0] in blackholes:
                        time.sleep(t if t is not None else 30)
                        raise socket.timeout("timed out")
                    if connect_delay:
                        if t is not None and connect_delay > t:
                            time.sleep(t)
                            raise socket.timeout("timed out")
                        time.sleep(connect_delay)
                return super().connect(addr)

        def gai(host, port, family=0, type=0, proto=0, flags=0):
            spy.lookups.append((host, type))
            if type == socket.SOCK_STREAM and stream_lookup_delay:
                time.sleep(stream_lookup_delay)
            if names and host in names:
                return names[host](port, type)
            return real_gai(host, port, family, type, proto, flags)

        monkeypatch.setattr(socket, "socket", Tracked)
        monkeypatch.setattr(socket, "getaddrinfo", gai)


# --- D-14: silence is not "no realm" -----------------------------------------

def test_silent_ip_kdc_is_unreachable(monkeypatch):
    """TCP refused and UDP silent: the KDC did not answer."""
    udp = kwh.UdpPeer(kwh.udp_silent)  # a port with no TCP listener
    try:
        built, ldap_calls = _arm(monkeypatch, udp.port)
        rows, outcomes, elapsed = _scan("127.0.0.1", 1)
    finally:
        udp.close()
    assert len(rows) == 1
    row = rows[0]
    assert (row.service_detail, row.cert_pubkey_alg) == ("kerberos-unreachable",
                                                         "kerberos-unreachable")
    assert row.scan_error_category == "exception"
    assert "did not answer" in row.scan_error
    assert "realm unknown" not in row.scan_error
    doc = json.loads(row.kerberos_scan_json)
    assert doc["realm"] is None
    assert doc["realm_discovery"][0] == ks._STEP_NO_REPLY
    assert PH not in row.kerberos_scan_json and PH not in row.scan_error
    assert _outcome(outcomes, "127.0.0.1") == OUTCOME_UNREACHABLE
    assert outcomes.items["127.0.0.1"][0][2] is True  # row_emitted
    assert len(udp.requests) == 1, "one datagram: the placeholder's UDP attempt"
    assert [realm for _p, realm, _c in built] == [PH], "nothing is probed under a guessed realm"
    assert len(ldap_calls) == 1, "the directory is still asked"
    assert elapsed <= _upper(1)


def test_tcp_silent_and_udp_silent_is_unreachable_within_the_bound(monkeypatch):
    """A listener that accepts and never answers, and a UDP peer that never
    answers (reached through the shared datagram helper)."""
    tcp = kwh.RawPeer(kwh.silent)
    udp = kwh.UdpPeer(kwh.udp_silent)
    try:
        _arm(monkeypatch, tcp.port)
        _redirect_udp(monkeypatch, udp.port)
        rows, outcomes, elapsed = _scan("127.0.0.1", 1)
    finally:
        tcp.close()
        udp.close()
    assert [r.service_detail for r in rows] == ["kerberos-unreachable"]
    assert "did not answer" in rows[0].scan_error
    assert _outcome(outcomes, "127.0.0.1") == OUTCOME_UNREACHABLE
    assert len(udp.requests) == 1
    assert elapsed <= _upper(1)


def test_tcp_garbage_is_a_reply_not_silence(monkeypatch):
    """A framed reply that is not a KRB_ERROR is a reply: realm unknown, ANSWERED,
    and no UDP datagram is sent."""
    udp = kwh.UdpPeer(kwh.udp_silent, require_no_tcp=False)
    tcp = kwh.RawPeer(kwh.framed(b"\x01\x02\x03garbage"))
    try:
        _arm(monkeypatch, tcp.port)
        _redirect_udp(monkeypatch, udp.port)
        rows, outcomes, _ = _scan("127.0.0.1", 1)
    finally:
        tcp.close()
        udp.close()
    assert len(rows) == 1
    assert rows[0].scan_error.startswith(ks._REALM_UNKNOWN_REASON)
    assert rows[0].scan_error_category == "exception"
    assert json.loads(rows[0].kerberos_scan_json)["realm_discovery"][0] != ks._STEP_NO_REPLY
    assert _outcome(outcomes, "127.0.0.1") == OUTCOME_ANSWERED
    assert udp.requests == []


def test_udp_garbage_after_refused_tcp_is_a_reply(monkeypatch):
    udp = kwh.UdpPeer(kwh.udp_reply(b"\x01\x02\x03garbage"))
    try:
        _arm(monkeypatch, udp.port)
        rows, outcomes, _ = _scan("127.0.0.1", 1)
    finally:
        udp.close()
    assert len(rows) == 1
    assert rows[0].scan_error.startswith(ks._REALM_UNKNOWN_REASON)
    assert _outcome(outcomes, "127.0.0.1") == OUTCOME_ANSWERED


def test_empty_udp_datagram_is_a_reply(monkeypatch):
    udp = kwh.UdpPeer(kwh.udp_empty)
    try:
        _arm(monkeypatch, udp.port)
        rows, outcomes, _ = _scan("127.0.0.1", 1)
    finally:
        udp.close()
    assert rows[0].scan_error.startswith(ks._REALM_UNKNOWN_REASON)
    assert _outcome(outcomes, "127.0.0.1") == OUTCOME_ANSWERED


# --- the placeholder probe: return shapes and the UDP leg (D-14, D-15) -------

def test_placeholder_probe_return_shapes(monkeypatch):
    _arm(monkeypatch, 1)
    port_peer = kwh.UdpPeer(kwh.udp_silent)  # TCP refused, UDP silent
    try:
        monkeypatch.setattr(ks, "KDC_PORT", port_peer.port)
        assert ks._probe_kdc_placeholder("127.0.0.1", 0.6, "Administrator") is None
    finally:
        port_peer.close()
    garbage = kwh.RawPeer(kwh.framed(b"\x01\x02\x03garbage"))
    try:
        monkeypatch.setattr(ks, "KDC_PORT", garbage.port)
        assert ks._probe_kdc_placeholder("127.0.0.1", 1, "Administrator") == (None, None, None)
    finally:
        garbage.close()


def test_placeholder_probe_build_failure_raises(monkeypatch):
    _stub_build(monkeypatch, fail=ks.KerberosRequestBuildError("cannot build"))
    with pytest.raises(ks.KerberosRequestBuildError):
        ks._probe_kdc_placeholder("127.0.0.1", 1, "Administrator")


def test_udp_only_kdc_by_ip_is_assessed(monkeypatch):
    """D-15 through the real placeholder UDP leg: TCP refused, the datagram
    answers KRB_ERROR 68 naming QUIRK.LAB, so the re-probe runs under it."""
    _fake_decoder(monkeypatch, {b"ERR68": _FakeErr(68, PH, "QUIRK.LAB")})
    udp = kwh.UdpPeer(kwh.udp_reply(b"ERR68"))
    try:
        built, ldap_calls = _arm(monkeypatch, udp.port)
        tcp_realms = []

        def refused_tcp(host, realm, timeout, **kw):
            tcp_realms.append(realm)
            raise ConnectionRefusedError("refused")

        monkeypatch.setattr(ks, "_probe_kdc", refused_tcp)
        # The re-probe's UDP leg is the real one; its datagram gets code 68
        # again, which is a KRB_ERROR other than 25/6: an honest krb-error row.
        rows, outcomes, _ = _scan("127.0.0.1", 1)
    finally:
        udp.close()
    assert tcp_realms == ["QUIRK.LAB"], "the realm the KDC named over UDP was probed"
    assert [realm for _p, realm, _c in built] == [PH, "QUIRK.LAB"]
    assert json.loads(rows[0].kerberos_scan_json)["realm"] == "QUIRK.LAB"
    assert _outcome(outcomes, "127.0.0.1") == OUTCOME_ANSWERED
    assert all(r.service_detail != "kerberos-unreachable" for r in rows)


def test_placeholder_probe_reads_a_krb_error_over_udp(monkeypatch):
    _fake_decoder(monkeypatch, {b"ERR68": _FakeErr(68, PH, "QUIRK.LAB")})
    udp = kwh.UdpPeer(kwh.udp_reply(b"ERR68"))
    try:
        _arm(monkeypatch, udp.port)
        assert ks._probe_kdc_placeholder("127.0.0.1", 1, "Administrator") == (68, PH, "QUIRK.LAB")
    finally:
        udp.close()


def test_krb_error_with_trailing_bytes_is_a_reply_without_a_realm(monkeypatch):
    _fake_decoder(monkeypatch, {b"ERR68": _FakeErr(68, PH, "QUIRK.LAB")})
    udp = kwh.UdpPeer(kwh.udp_reply(b"ERR68trailing"))
    try:
        _arm(monkeypatch, udp.port)
        assert ks._probe_kdc_placeholder("127.0.0.1", 1, "Administrator") == (None, None, None)
    finally:
        udp.close()


def test_discovery_names_the_two_kinds_of_silence_differently(monkeypatch):
    _arm(monkeypatch, 1)
    monkeypatch.setattr(ks, "_probe_kdc_placeholder", lambda h, t, p: None)
    realm, _ldap, steps = ks._discover_realm_for_ip("10.0.0.1", 1, None, "Administrator")
    assert realm is None and steps[0] == ks._STEP_NO_REPLY
    monkeypatch.setattr(ks, "_probe_kdc_placeholder", lambda h, t, p: (None, None, None))
    realm, _ldap, steps = ks._discover_realm_for_ip("10.0.0.1", 1, None, "Administrator")
    assert realm is None and steps[0] != ks._STEP_NO_REPLY
    assert "not a Kerberos error" in steps[0] and "error None" not in steps[0]


def test_silent_kdc_with_a_directory_realm_is_still_probed(monkeypatch):
    """D-15: LDAP names QUIRK.LAB although the KDC was silent: probe it as today."""
    _arm(monkeypatch, 1, ldap=LDAP_NC)
    monkeypatch.setattr(ks, "_probe_kdc_placeholder", lambda h, t, p: None)
    probed = []

    def tcp(host, realm, timeout, **kw):
        probed.append(realm)
        return [18]

    monkeypatch.setattr(ks, "_probe_kdc", tcp)
    rows, outcomes, _ = _scan("10.0.0.1", 1)
    assert probed == ["QUIRK.LAB"]
    assert [r.service_detail for r in rows] == ["etype:18:aes256-cts-hmac-sha1-96:SAFE"]
    assert _outcome(outcomes, "10.0.0.1") == OUTCOME_ANSWERED


def test_unbuildable_request_is_not_probed_and_asks_nothing(monkeypatch):
    tcp = kwh.RawPeer(kwh.silent)
    try:
        built, ldap_calls = _arm(monkeypatch, tcp.port,
                                 build_fail=ks.KerberosRequestBuildError("cannot build AS-REQ"))
        rows, outcomes, _ = _scan("127.0.0.1", 1)
    finally:
        tcp.close()
    assert [(r.service_detail, r.scan_error_category) for r in rows] == [
        ("kerberos-unreachable", "invalid_input")]
    assert "cannot build AS-REQ" in rows[0].scan_error
    assert _outcome(outcomes, "127.0.0.1") == OUTCOME_INVALID_CONFIG
    assert ldap_calls == []


# --- the probe/row split (D-13 groundwork) ------------------------------------

def _krb_error(code, realm=None, crealm=None):
    return ks.KerberosError(error=code, packet=_FakeErr(code, realm, crealm))


def test_run_kdc_probe_returns_a_result_and_records_every_krb_error_reply(monkeypatch):
    monkeypatch.setattr(ks, "IMPACKET_AVAILABLE", True)
    monkeypatch.setattr(ks, "_probe_ldap_anon",
                        lambda *a, **k: pytest.fail("_run_kdc_probe must not call LDAP"))
    monkeypatch.setattr(ks, "_probe_kdc", lambda *a, **k: (_ for _ in ()).throw(_krb_error(7, "A.B", "C.D")))
    monkeypatch.setattr(ks, "_probe_kdc_udp",
                        lambda *a, **k: (_ for _ in ()).throw(_krb_error(68, "E.F", None)))
    result = ks._run_kdc_probe("10.0.0.1", "QUIRK.LAB", 1, None, "Administrator",
                               time.monotonic() + 4)
    assert result.kind == "krb_error"
    assert result.replies == [(7, "A.B", "C.D"), (68, "E.F", None)]
    assert result.etypes is None and result.udp_error is None
    assert isinstance(result.tcp_error, ks.KerberosError)


@pytest.mark.parametrize("raised, kind", [
    (OSError("refused"), "unreachable"),
    (ks.KerberosUnrecognisedReply("garbage"), "unrecognised_reply"),
    (ks.KerberosPreauthNoEtypes(), "preauth_no_etypes"),
    (ks.KerberosPrincipalUnknown("Administrator"), "principal_unknown"),
    (ks.KerberosRequestBuildError("build"), "not_built"),
    (ks.KerberosTransportError("mid-reply", True, "eof"), "unrecognised_reply"),
])
def test_run_kdc_probe_kinds(monkeypatch, raised, kind):
    def tcp(*a, **k):
        raise raised

    monkeypatch.setattr(ks, "_probe_kdc", tcp)
    monkeypatch.setattr(ks, "_probe_kdc_udp", lambda *a, **k: (_ for _ in ()).throw(OSError("udp")))
    result = ks._run_kdc_probe("10.0.0.1", "QUIRK.LAB", 1, None, "Administrator",
                               time.monotonic() + 4)
    assert result.kind == kind


def test_run_kdc_probe_skips_udp_when_the_deadline_is_spent(monkeypatch):
    def tcp(*a, **k):
        raise OSError("refused")

    monkeypatch.setattr(ks, "_probe_kdc", tcp)
    monkeypatch.setattr(ks, "_probe_kdc_udp",
                        lambda *a, **k: pytest.fail("no UDP datagram once the deadline has passed"))
    result = ks._run_kdc_probe("10.0.0.1", "QUIRK.LAB", 1, None, "Administrator",
                               time.monotonic() - 1)
    assert result.kind == "unreachable"
    assert isinstance(result.tcp_error, OSError) and result.udp_error is not None


def test_run_kdc_probe_hands_the_target_deadline_to_tcp(monkeypatch):
    seen = []

    def tcp(host, realm, timeout, **kw):
        seen.append(kw.get("target_deadline"))
        return [18]

    monkeypatch.setattr(ks, "_probe_kdc", tcp)
    deadline = time.monotonic() + 4
    result = ks._run_kdc_probe("10.0.0.1", "QUIRK.LAB", 1, None, "Administrator", deadline)
    assert result.kind == "etypes" and result.etypes == [18]
    assert len(seen) == 1 and seen[0] is not None and seen[0] <= deadline


# --- D-25: one deadline per target ---------------------------------------------

def _all_unreachable(rows):
    assert rows and all(r.service_detail == "kerberos-unreachable" for r in rows)


def test_five_legs_all_slow_stay_in_budget(monkeypatch):
    """Placeholder TCP and UDP, LDAP, re-probe TCP and UDP, every one silent or
    slow.  The LDAP leg sleeps its whole budget and names a realm."""
    timeout = 0.5
    tcp, udp = _tcp_and_udp_peers(kwh.udp_silent)
    try:
        _arm(monkeypatch, tcp.port, ldap=LDAP_NC, ldap_sleeps=True)
        rows, _outcomes, elapsed = _scan("127.0.0.1", timeout)
    finally:
        tcp.close()
        udp.close()
    _all_unreachable(rows)
    assert tcp.accepted == 2, "placeholder TCP and the re-probe TCP"
    assert len(udp.requests) == 2, "placeholder UDP and the re-probe UDP"
    assert 3 * timeout <= elapsed <= _upper(timeout), elapsed


def test_slow_connect_silent_reply_stays_in_budget(monkeypatch):
    """A connect that takes most of the timeout and then a silent reply, on
    every TCP leg, with slow LDAP and silent UDP."""
    timeout = 0.5
    tcp, udp = _tcp_and_udp_peers(kwh.udp_silent)
    try:
        _arm(monkeypatch, tcp.port, ldap=LDAP_NC, ldap_sleeps=True)
        udp_timeouts = _redirect_udp(monkeypatch, udp.port)
        _Spy(monkeypatch, connect_delay=0.8 * timeout)
        rows, _outcomes, elapsed = _scan("127.0.0.1", timeout)
    finally:
        tcp.close()
        udp.close()
    _all_unreachable(rows)
    assert elapsed <= _upper(timeout), elapsed
    # The slow TCP legs may not use the re-probe's UDP slice up: it still gets
    # (almost) a whole timeout, not the sliver a late TCP leg would leave.
    assert len(udp_timeouts) == 2, udp_timeouts
    assert udp_timeouts[1] >= 0.8 * timeout, udp_timeouts


def test_blackhole_first_addresses_stay_in_budget(monkeypatch):
    """A host name whose first five addresses never answer: every connect gets
    what is left of the target's TCP allowance, and the UDP leg is still tried."""
    timeout = 0.4
    host = "kdc.quirk.lab"
    udp = kwh.UdpPeer(kwh.udp_silent)
    holes = tuple(f"192.0.2.{i}" for i in range(1, 6))

    def names(port, type):
        if type == socket.SOCK_DGRAM:
            return [(socket.AF_INET, socket.SOCK_DGRAM, 17, "", ("127.0.0.1", port))]
        out = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (h, port)) for h in holes]
        out.append((socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port)))
        return out

    try:
        _built, ldap_calls = _arm(monkeypatch, udp.port, ldap=LDAP_NC)
        spy = _Spy(monkeypatch, blackholes=holes, names={host: names})
        rows, outcomes, elapsed = _scan(host, timeout)
    finally:
        udp.close()
    _all_unreachable(rows)
    assert len(udp.requests) == 1, "the UDP leg was still tried"
    assert elapsed <= _upper(timeout), elapsed
    assert len(spy.connects) < len(holes) + 1, "not every address was tried"
    assert all(t is not None and t <= timeout + 1e-6 for _a, t in spy.connects)
    assert _outcome(outcomes, host) == OUTCOME_UNREACHABLE
    # LDAP got only what was left of the 4 x timeout deadline.
    assert all(t <= timeout + 1e-6 for _h, t in ldap_calls)


def test_placeholder_slice_is_shared(monkeypatch):
    """TCP and UDP of the placeholder probe end inside ONE timeout."""
    timeout = 1.0
    tcp, udp = _tcp_and_udp_peers(kwh.udp_silent)
    try:
        _arm(monkeypatch, tcp.port)
        _Spy(monkeypatch, connect_delay=0.8 * timeout)
        t0 = time.monotonic()
        result = ks._probe_kdc_placeholder("127.0.0.1", timeout, "Administrator")
        elapsed = time.monotonic() - t0
        assert result is None
        assert elapsed <= timeout + 0.4, elapsed
        assert len(udp.requests) == 1, "the UDP attempt got the half the TCP leg left"
    finally:
        tcp.close()
        udp.close()


def test_placeholder_sends_no_datagram_once_the_slice_is_spent(monkeypatch):
    """A name lookup (which cannot be interrupted) eats the whole slice: TCP
    has no time and UDP is skipped, never granted a minimum past the slice."""
    timeout = 0.4
    udp = kwh.UdpPeer(kwh.udp_silent)
    try:
        _arm(monkeypatch, udp.port)
        _Spy(monkeypatch, stream_lookup_delay=timeout + 0.2)
        result = ks._probe_kdc_placeholder("127.0.0.1", timeout, "Administrator")
    finally:
        udp.close()
    assert result is None
    assert udp.requests == []


def test_every_decision_stays_inside_one_target_deadline_for_a_dead_name(monkeypatch):
    """No leg runs on after the deadline: with the deadline already passed the
    TCP exchange raises a timeout before any connect."""
    spy_calls = []
    real_socket = socket.socket

    class Boom(real_socket):
        def connect(self, addr):
            spy_calls.append(addr)
            return super().connect(addr)

    monkeypatch.setattr(socket, "socket", Boom)
    with pytest.raises(socket.timeout):
        ks._kdc_tcp_exchange("127.0.0.1", 1, b"x", 1, target_deadline=time.monotonic() - 1)
    assert spy_calls == []


def test_retry_without_a_peer_still_raises_oserror_with_a_target_deadline():
    with pytest.raises(OSError):
        ks._kdc_tcp_exchange("127.0.0.1", 1, b"x", 1, deadline=time.monotonic() + 1,
                             target_deadline=time.monotonic() + 1)


def test_multiplier_is_still_four():
    assert ks.KERBEROS_TARGET_TIMEOUT_MULTIPLIER == 4


def test_ldap_given_the_time_left_not_a_fresh_slice(monkeypatch):
    """The LDAP leg of an FQDN target gets min(timeout, time left)."""
    timeout = 1.0
    udp = kwh.UdpPeer(kwh.udp_silent)
    seen = []
    try:
        _arm(monkeypatch, udp.port)

        def tcp(host, realm, t, **kw):
            raise OSError("refused")

        def udp_leg(host, realm, t, **kw):
            raise OSError("silent")

        monkeypatch.setattr(ks, "_probe_kdc", tcp)
        monkeypatch.setattr(ks, "_probe_kdc_udp", udp_leg)
        monkeypatch.setattr(ks, "_probe_ldap_anon",
                            lambda host, t, logger=None, *, port=389:
                            seen.append(t) or dict(LDAP_NO_NC))
        # Pre-spend the deadline: the multiplier is read at call time.
        monkeypatch.setattr(ks, "KERBEROS_TARGET_TIMEOUT_MULTIPLIER", 0)
        rows, outcomes, _ = _scan("dc.quirk.lab", timeout)
    finally:
        udp.close()
    assert seen == [], "no time left: LDAP is reported skipped, not started"
    doc = json.loads(rows[0].kerberos_scan_json)
    assert doc["ldap_status"] == "skipped"
    assert _outcome(outcomes, "dc.quirk.lab") == OUTCOME_UNREACHABLE


# --- KERB-06 (276-08): the host's real realm, D-12 / D-13 / D-25 ----------------
#
# A host name's first realm is the last two labels.  When the KDC answers wrong
# realm / unknown principal (68, 6, 7) or names another valid realm, the SAME
# host is asked about further candidates, in this order: the realm in the
# reply, the placeholder probe's reply, the LDAP rootDSE, the host's parent
# domain.  Every leg here is a stand-in below ``_probe_kdc`` / ``_probe_kdc_udp``
# (the real ``_run_kdc_probe`` and the real scan loop run), so nothing needs
# impacket.

HOST = "dc.ad.corp.com"
FIRST = "CORP.COM"
CHILD = "AD.CORP.COM"
LDAP_CHILD = {"ldap_status": "ok", "msDS-SupportedEncryptionTypes": None,
              "default_naming_context": "DC=ad,DC=corp,DC=com"}


class _Chain:
    """Stand-ins for every network leg; the kdc legs answer per realm.

    ``kdc`` maps a realm to what ``_probe_kdc`` does for it: an exception is
    raised, a list is returned.  Unlisted realms are refused with a plain
    wrong-realm error naming nothing.  ``events`` is the order of every leg.
    """

    def __init__(self, monkeypatch, *, kdc=None, placeholder=None, ldap=LDAP_NO_NC,
                 udp=None):
        self.kdc = dict(kdc or {})
        self.udp = dict(udp or {})
        self.placeholder = placeholder
        self.ldap = ldap
        self.events = []
        self.kdc_calls = []
        self.kdc_timeouts = []
        self.udp_calls = []
        self.placeholder_calls = []
        self.placeholder_timeouts = []
        self.ldap_calls = []
        monkeypatch.setattr(ks, "IMPACKET_AVAILABLE", True)
        monkeypatch.setattr(ks, "_probe_kdc", self._tcp)
        monkeypatch.setattr(ks, "_probe_kdc_udp", self._udp)
        monkeypatch.setattr(ks, "_probe_kdc_placeholder", self._ph)
        monkeypatch.setattr(ks, "_probe_ldap_anon", self._ldap)

    @staticmethod
    def _act(spec):
        if isinstance(spec, BaseException):
            raise spec
        return list(spec)

    def _tcp(self, host, realm, timeout, port=None, principal=None, deadline=None,
             peer=None, target_deadline=None):
        self.events.append(("kdc", realm))
        self.kdc_calls.append((host, realm))
        self.kdc_timeouts.append(timeout)
        return self._act(self.kdc.get(realm, _krb_error(68)))

    def _udp(self, host, realm, timeout, principal=None, port=None):
        self.udp_calls.append((host, realm))
        return self._act(self.udp.get(realm, OSError("udp")))

    def _ph(self, host, timeout, principal):
        self.events.append(("placeholder",))
        self.placeholder_calls.append(host)
        self.placeholder_timeouts.append(timeout)
        if isinstance(self.placeholder, BaseException):
            raise self.placeholder
        return self.placeholder

    def _ldap(self, host, timeout, logger=None, *, port=389):
        self.events.append(("ldap",))
        self.ldap_calls.append((host, timeout))
        return dict(self.ldap)

    def scan(self, target=HOST, timeout=1):
        outcomes = TargetOutcomes([target])
        rows = ks.scan_kerberos_targets([target], timeout=timeout, outcomes=outcomes)
        return rows, outcomes

    @property
    def probed(self):
        return [r for _h, r in self.kdc_calls]


def _realms(rows):
    return [json.loads(r.kerberos_scan_json)["realm"] for r in rows if r.kerberos_scan_json]


def _tried(rows):
    doc = json.loads(rows[0].kerberos_scan_json)
    return [(e["realm"], e["source"], e["result"]) for e in doc.get("realms_tried", [])]


def _etypes_win(rows, realm):
    assert {r.service_detail for r in rows} == {"etype:18:aes256-cts-hmac-sha1-96:SAFE"}
    assert _realms(rows) == [realm]


def test_fqdn_reply_crealm_is_adopted(monkeypatch):
    """A 68 naming the realm in crealm: that realm is probed on the same host
    and reported alone; no placeholder probe, one LDAP leg."""
    legs = _Chain(monkeypatch, kdc={FIRST: _krb_error(68, FIRST, CHILD), CHILD: [18]})
    rows, outcomes = legs.scan()
    assert legs.kdc_calls == [(HOST, FIRST), (HOST, CHILD)]
    assert legs.placeholder_calls == []
    assert len(legs.ldap_calls) == 1
    _etypes_win(rows, CHILD)
    assert "realms_tried" not in json.loads(rows[0].kerberos_scan_json)
    assert _outcome(outcomes, HOST) == OUTCOME_ANSWERED


@pytest.mark.parametrize("code", [68, 7, 6, 24])
def test_fqdn_reply_realm_is_adopted(monkeypatch, code):
    """The realm only in the ``realm`` field, under each code."""
    if code == 6:
        first = ks.KerberosPrincipalUnknown("Administrator", 6, _FakeErr(6, CHILD, None))
    else:
        first = _krb_error(code, CHILD, None)
    legs = _Chain(monkeypatch, kdc={FIRST: first, CHILD: [18]})
    rows, _outcomes = legs.scan()
    assert legs.kdc_calls == [(HOST, FIRST), (HOST, CHILD)]
    assert legs.placeholder_calls == []
    _etypes_win(rows, CHILD)


def test_fqdn_reply_naming_another_realm_with_preauth_required(monkeypatch):
    """Code 25 naming another valid realm also starts the chain (any KRB_ERROR)."""
    first = ks.KerberosPreauthNoEtypes("Administrator", 25, _FakeErr(25, CHILD, None))
    legs = _Chain(monkeypatch, kdc={FIRST: first, CHILD: [18]})
    rows, _ = legs.scan()
    assert legs.probed == [FIRST, CHILD]
    _etypes_win(rows, CHILD)


def test_fqdn_placeholder_names_the_realm(monkeypatch):
    """Code 6 echoing the first realm: the placeholder probe names the real
    one.  Order: first try, placeholder, the named realm, then the one LDAP leg
    (it was not needed before the probe)."""
    first = ks.KerberosPrincipalUnknown("Administrator", 6, _FakeErr(6, FIRST, None))
    legs = _Chain(monkeypatch, kdc={FIRST: first, CHILD: [18]},
                  placeholder=(6, PH, CHILD))
    rows, _ = legs.scan()
    assert legs.events == [("kdc", FIRST), ("placeholder",), ("kdc", CHILD), ("ldap",)]
    assert legs.placeholder_calls == [HOST]
    _etypes_win(rows, CHILD)


def test_fqdn_rootdse_names_the_realm(monkeypatch):
    """The placeholder probe names nothing: the rootDSE does, and that one LDAP
    result is the one the winning row carries."""
    first = ks.KerberosPrincipalUnknown("Administrator", 6, _FakeErr(6, FIRST, None))
    legs = _Chain(monkeypatch, kdc={FIRST: first, CHILD: [18]},
                  placeholder=(6, PH, None), ldap=LDAP_CHILD)
    rows, _ = legs.scan()
    assert legs.events == [("kdc", FIRST), ("placeholder",), ("ldap",), ("kdc", CHILD)]
    assert len(legs.ldap_calls) == 1, "LDAP runs once per target"
    _etypes_win(rows, CHILD)
    doc = json.loads(rows[0].kerberos_scan_json)
    assert doc["ldap"]["default_naming_context"] == "DC=ad,DC=corp,DC=com"


def test_fqdn_parent_domain_guess(monkeypatch):
    """Nothing named a realm: the host's parent domain is a guess, adopted
    because its probe yields etypes."""
    first = ks.KerberosPrincipalUnknown("Administrator", 6, _FakeErr(6, FIRST, None))
    legs = _Chain(monkeypatch, kdc={FIRST: first, CHILD: [18]},
                  placeholder=(6, PH, None), ldap=LDAP_NO_NC)
    rows, _ = legs.scan()
    assert legs.events == [("kdc", FIRST), ("placeholder",), ("ldap",), ("kdc", CHILD)]
    assert len(legs.ldap_calls) == 1
    _etypes_win(rows, CHILD)


def test_candidate_order_reply_beats_placeholder_beats_rootdse_beats_parent(monkeypatch):
    """All four sources name different realms and every probe fails: they are
    tried in the D-12 order, once each."""
    first = _krb_error(68, FIRST, "K.CORP.COM")
    legs = _Chain(monkeypatch, kdc={FIRST: first},
                  placeholder=(68, PH, "P.CORP.COM"),
                  ldap={"ldap_status": "ok", "default_naming_context": "DC=l,DC=corp,DC=com"})
    rows, outcomes = legs.scan()
    assert legs.probed == [FIRST, "K.CORP.COM", "P.CORP.COM", "L.CORP.COM", CHILD]
    assert legs.events.index(("placeholder",)) > legs.events.index(("kdc", "K.CORP.COM"))
    assert len(legs.ldap_calls) == 1
    assert _tried(rows) == [
        (FIRST, "last-two-labels", "krb_error"),
        ("K.CORP.COM", "kdc-reply", "krb_error"),
        ("P.CORP.COM", "placeholder-reply", "krb_error"),
        ("L.CORP.COM", "ldap-rootdse", "krb_error"),
        (CHILD, "parent-domain-guess", "krb_error"),
    ]
    assert len(rows) == 1 and rows[0].service_detail == "kerberos-etypes-unavailable-krb-error"
    assert _realms(rows) == [FIRST], "the first probe's honest row stays"
    assert _outcome(outcomes, HOST) == OUTCOME_ANSWERED


def test_each_source_wins_when_the_earlier_ones_name_nothing(monkeypatch):
    """The realm that answers is the first row in the order, even when a later
    source names a different realm that would also answer."""
    first = _krb_error(68, FIRST, "K.CORP.COM")
    legs = _Chain(monkeypatch, kdc={FIRST: first, "K.CORP.COM": [18], "P.CORP.COM": [17],
                                    "L.CORP.COM": [23], CHILD: [20]},
                  placeholder=(68, PH, "P.CORP.COM"),
                  ldap={"ldap_status": "ok", "default_naming_context": "DC=l,DC=corp,DC=com"})
    rows, _ = legs.scan()
    assert legs.probed == [FIRST, "K.CORP.COM"], "later legs never run once a realm answers"
    assert legs.placeholder_calls == []
    _etypes_win(rows, "K.CORP.COM")


def test_placeholder_realm_wins_over_rootdse_and_parent(monkeypatch):
    first = ks.KerberosPrincipalUnknown("Administrator", 6, _FakeErr(6, FIRST, None))
    legs = _Chain(monkeypatch, kdc={FIRST: first, "P.CORP.COM": [18], "L.CORP.COM": [17],
                                    CHILD: [20]},
                  placeholder=(68, PH, "P.CORP.COM"),
                  ldap={"ldap_status": "ok", "default_naming_context": "DC=l,DC=corp,DC=com"})
    rows, _ = legs.scan()
    assert legs.probed == [FIRST, "P.CORP.COM"]
    assert legs.ldap_calls and len(legs.ldap_calls) == 1
    _etypes_win(rows, "P.CORP.COM")


def test_rootdse_realm_wins_over_the_parent_guess(monkeypatch):
    first = ks.KerberosPrincipalUnknown("Administrator", 6, _FakeErr(6, FIRST, None))
    legs = _Chain(monkeypatch, kdc={FIRST: first, "L.CORP.COM": [18], CHILD: [20]},
                  placeholder=None,
                  ldap={"ldap_status": "ok", "default_naming_context": "DC=l,DC=corp,DC=com"})
    rows, _ = legs.scan()
    assert legs.probed == [FIRST, "L.CORP.COM"]
    _etypes_win(rows, "L.CORP.COM")


@pytest.mark.parametrize("parent_answer", [[], _krb_error(24), OSError("refused"),
                                           ks.KerberosUnrecognisedReply("garbage")])
def test_parent_guess_without_etypes_is_not_adopted(monkeypatch, parent_answer):
    first = ks.KerberosPrincipalUnknown("Administrator", 6, _FakeErr(6, FIRST, None))
    legs = _Chain(monkeypatch, kdc={FIRST: first, CHILD: parent_answer})
    rows, outcomes = legs.scan()
    assert legs.probed == [FIRST, CHILD]
    assert len(rows) == 1
    assert rows[0].service_detail == "kerberos-etypes-unavailable-principal-unknown"
    assert _realms(rows) == [FIRST]
    assert [t[:2] for t in _tried(rows)] == [(FIRST, "last-two-labels"),
                                             (CHILD, "parent-domain-guess")]
    assert len(legs.ldap_calls) == 1
    assert _outcome(outcomes, HOST) == OUTCOME_ANSWERED


def test_other_sources_may_win_with_a_no_preauth_answer(monkeypatch):
    """An empty etype list from a placeholder-named realm is a real answer."""
    first = ks.KerberosPrincipalUnknown("Administrator", 6, _FakeErr(6, FIRST, None))
    legs = _Chain(monkeypatch, kdc={FIRST: first, CHILD: []}, placeholder=(68, PH, CHILD))
    rows, _ = legs.scan()
    assert [r.service_detail for r in rows] == ["kerberos-no-preauth"]
    assert _realms(rows) == [CHILD]


@pytest.mark.parametrize("named", ["corp.com", "Corp.Com.", " ", "a b.com", "10.0.0.1",
                                   "x" * 300, "ad.corp.com/evil", "ünï.corp.com"])
def test_a_reply_realm_equal_or_invalid_is_ignored(monkeypatch, named):
    """The tried realm in other case, and anything that is not a valid realm,
    start no probe; the chain falls through to the next source (here: nothing)."""
    first = _krb_error(68, named, named)
    legs = _Chain(monkeypatch, kdc={FIRST: first})
    legs.ldap = LDAP_NO_NC
    legs.scan(target="dc.corp.com")
    assert legs.probed == [FIRST]


def test_two_sources_naming_one_realm_probe_it_once(monkeypatch):
    first = _krb_error(68, FIRST, CHILD)
    legs = _Chain(monkeypatch, kdc={FIRST: first}, placeholder=(68, PH, CHILD),
                  ldap=LDAP_CHILD)
    rows, outcomes = legs.scan()
    assert legs.probed == [FIRST, CHILD]
    assert [t[:2] for t in _tried(rows)] == [(FIRST, "last-two-labels"), (CHILD, "kdc-reply")]
    assert len(rows) == 1 and len(legs.ldap_calls) == 1


@pytest.mark.parametrize("first", [
    OSError("refused"),
    ks.KerberosUnrecognisedReply("garbage"),
    _krb_error(24),
    ks.KerberosPreauthNoEtypes("Administrator", 25, _FakeErr(25, FIRST, None)),
    ks.KerberosRequestBuildError("build"),
    [18],
])
def test_no_discovery_when_the_reply_does_not_say_wrong_realm(monkeypatch, first):
    legs = _Chain(monkeypatch, kdc={FIRST: first})
    rows, outcomes = legs.scan()
    assert legs.probed == [FIRST]
    assert legs.placeholder_calls == []
    assert all("realms_tried" not in json.loads(r.kerberos_scan_json)
               for r in rows if r.kerberos_scan_json)
    assert len(legs.ldap_calls) == (0 if isinstance(first, ks.KerberosRequestBuildError) else 1)


def test_parent_equal_to_first_adds_no_probe(monkeypatch):
    first = ks.KerberosPrincipalUnknown("Administrator", 6, _FakeErr(6, "CORP.LOCAL", None))
    legs = _Chain(monkeypatch, kdc={"CORP.LOCAL": first}, placeholder=None)
    rows, _ = legs.scan(target="dc.corp.local")
    assert legs.probed == ["CORP.LOCAL"]
    # The discovery legs did run (code 6), so the row names the one realm tried.
    assert _tried(rows) == [("CORP.LOCAL", "last-two-labels", "principal_unknown")]
    assert len(legs.ldap_calls) == 1


def test_single_label_host_has_no_parent_guess(monkeypatch):
    first = ks.KerberosPrincipalUnknown("Administrator", 6, _FakeErr(6, "DC1", None))
    legs = _Chain(monkeypatch, kdc={"DC1": first})
    legs.scan(target="dc1")
    assert legs.probed == ["DC1"]


def test_two_label_host_has_no_parent_guess(monkeypatch):
    """``dc.corp`` leaves one label: not a realm guess (it would be a TLD)."""
    first = ks.KerberosPrincipalUnknown("Administrator", 6, _FakeErr(6, "DC.CORP", None))
    legs = _Chain(monkeypatch, kdc={"DC.CORP": first})
    legs.scan(target="dc.corp")
    assert legs.probed == ["DC.CORP"]


def test_ip_target_with_a_discovered_realm_starts_no_second_discovery(monkeypatch):
    legs = _Chain(monkeypatch, kdc={"QUIRK.LAB": _krb_error(68, "QUIRK.LAB", "OTHER.LAB")},
                  placeholder=(68, PH, "QUIRK.LAB"))
    rows, outcomes = legs.scan(target="10.0.0.5")
    assert legs.placeholder_calls == ["10.0.0.5"], "one placeholder probe, not two"
    assert legs.probed == ["QUIRK.LAB"]
    assert len(legs.ldap_calls) == 1
    assert "realms_tried" not in json.loads(rows[0].kerberos_scan_json)


def test_chain_probes_only_the_original_host(monkeypatch):
    first = _krb_error(68, FIRST, CHILD)
    legs = _Chain(monkeypatch, kdc={FIRST: first, CHILD: [18]})
    legs.scan(target="DC.AD.CORP.COM.")
    assert {h for h, _r in legs.kdc_calls} == {legs.kdc_calls[0][0]}


def test_a_build_error_for_a_later_realm_is_a_failed_candidate(monkeypatch):
    first = _krb_error(68, FIRST, CHILD)
    legs = _Chain(monkeypatch, kdc={FIRST: first, CHILD: ks.KerberosRequestBuildError("x")})
    rows, outcomes = legs.scan()
    assert len(rows) == 1 and _realms(rows) == [FIRST]
    assert _tried(rows)[-1] == (CHILD, "kdc-reply", "not_built")
    assert _outcome(outcomes, HOST) == OUTCOME_ANSWERED


def test_a_failing_placeholder_build_does_not_stop_the_chain(monkeypatch):
    first = ks.KerberosPrincipalUnknown("Administrator", 6, _FakeErr(6, FIRST, None))
    legs = _Chain(monkeypatch, kdc={FIRST: first, CHILD: [18]},
                  placeholder=ks.KerberosRequestBuildError("x"))
    rows, _ = legs.scan()
    _etypes_win(rows, CHILD)


# --- D-25: the chain stays inside the one deadline ------------------------------

def _chain_names():
    def names(port, type):
        if type == socket.SOCK_DGRAM:
            return [(socket.AF_INET, socket.SOCK_DGRAM, 17, "", ("127.0.0.1", port))]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]
    return names


def _real_legs_after_the_first(monkeypatch):
    """The first realm is answered by a stand-in (wrong realm naming CHILD);
    every other realm goes through the REAL ``_probe_kdc`` / ``_probe_kdc_udp``
    to the loopback peers, so connect, send and reply are all really bounded."""
    real_tcp, real_udp = ks._probe_kdc, ks._probe_kdc_udp

    def tcp(host, realm, timeout, **kw):
        if realm == FIRST:
            raise _krb_error(68, FIRST, CHILD)
        return real_tcp(host, realm, timeout, **kw)

    def udp(host, realm, timeout, **kw):
        if realm == FIRST:
            raise OSError("udp")
        return real_udp(host, realm, timeout, **kw)

    monkeypatch.setattr(ks, "_probe_kdc", tcp)
    monkeypatch.setattr(ks, "_probe_kdc_udp", udp)


def test_chain_candidate_with_slow_connect_and_no_reply_stays_in_budget(monkeypatch):
    timeout = 0.5
    tcp, udp = _tcp_and_udp_peers(kwh.udp_silent)
    try:
        _arm(monkeypatch, tcp.port, ldap=LDAP_NC, ldap_sleeps=True)
        _redirect_udp(monkeypatch, udp.port)
        _real_legs_after_the_first(monkeypatch)
        _Spy(monkeypatch, connect_delay=0.8 * timeout, names={HOST: _chain_names()})
        rows, outcomes, elapsed = _scan(HOST, timeout)
    finally:
        tcp.close()
        udp.close()
    assert elapsed <= _upper(timeout), elapsed
    assert elapsed >= timeout, "the candidate was really probed"
    assert tcp.accepted >= 1
    assert len(rows) == 1 and _realms(rows) == [FIRST]
    assert _outcome(outcomes, HOST) == OUTCOME_ANSWERED


def test_chain_candidate_with_a_blackhole_first_address_stays_in_budget(monkeypatch):
    timeout = 0.4
    udp = kwh.UdpPeer(kwh.udp_silent)
    holes = tuple(f"192.0.2.{i}" for i in range(1, 6))

    def names(port, type):
        if type == socket.SOCK_DGRAM:
            return [(socket.AF_INET, socket.SOCK_DGRAM, 17, "", ("127.0.0.1", port))]
        out = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (h, port)) for h in holes]
        out.append((socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port)))
        return out

    try:
        _arm(monkeypatch, udp.port, ldap=LDAP_NC, ldap_sleeps=True)
        _real_legs_after_the_first(monkeypatch)
        spy = _Spy(monkeypatch, blackholes=holes, names={HOST: names})
        rows, outcomes, elapsed = _scan(HOST, timeout)
    finally:
        udp.close()
    assert elapsed <= _upper(timeout), elapsed
    assert len(rows) == 1 and _realms(rows) == [FIRST]
    assert all(t is not None and t <= timeout + 1e-6 for _a, t in spy.connects)
    assert _outcome(outcomes, HOST) == OUTCOME_ANSWERED


class _Clock:
    """``time`` for the scanner with a monotonic clock the legs move."""

    def __init__(self, real):
        self._real = real
        self.now = 1000.0

    def monotonic(self):
        return self.now

    def __getattr__(self, name):
        return getattr(self._real, name)


def test_candidate_that_no_longer_fits_is_named_not_tried(monkeypatch):
    """The first realm's answer spends the budget (clock moved by the stand-in):
    the named candidate is not probed and says so; no leg is started late."""
    clock = _Clock(time)
    monkeypatch.setattr(ks, "time", clock)
    timeout = 1
    legs = _Chain(monkeypatch)

    def first_spends_budget(host, realm, t, **kw):
        legs.kdc_calls.append((host, realm))
        clock.now += 3.9  # of 4.0
        raise _krb_error(68, FIRST, CHILD)

    monkeypatch.setattr(ks, "_probe_kdc", first_spends_budget)
    rows, outcomes = legs.scan(timeout=timeout)
    assert legs.probed == [FIRST], "the candidate was not probed"
    assert legs.placeholder_calls == [], "no placeholder slice fits in 0.1 s"
    assert _tried(rows) == [(FIRST, "last-two-labels", "krb_error"),
                            (CHILD, "kdc-reply", "not-tried-deadline")]
    assert all(t <= 0.1 + 1e-6 for _h, t in legs.ldap_calls), legs.ldap_calls
    assert len(rows) == 1 and _outcome(outcomes, HOST) == OUTCOME_ANSWERED


def test_no_candidate_leg_gets_more_than_the_time_left(monkeypatch):
    clock = _Clock(time)
    monkeypatch.setattr(ks, "time", clock)
    timeout = 1
    legs = _Chain(monkeypatch, kdc={CHILD: [18]}, placeholder=None)
    seen = []

    def tcp(host, realm, t, **kw):
        left = 4.0 - (clock.now - 1000.0)
        seen.append((realm, t, left))
        legs.kdc_calls.append((host, realm))
        if realm == FIRST:
            clock.now += 3.2
            raise _krb_error(68, FIRST, CHILD)
        return [18]

    monkeypatch.setattr(ks, "_probe_kdc", tcp)
    rows, _ = legs.scan(timeout=timeout)
    assert [s[0] for s in seen] == [FIRST, CHILD]
    realm, t, left = seen[1]
    assert t <= left + 1e-6 and t <= timeout, seen
    _etypes_win(rows, CHILD)


def test_placeholder_step_gets_what_is_left_not_a_fresh_slice(monkeypatch):
    clock = _Clock(time)
    monkeypatch.setattr(ks, "time", clock)
    first = ks.KerberosPrincipalUnknown("Administrator", 6, _FakeErr(6, FIRST, None))
    legs = _Chain(monkeypatch, placeholder=None)

    def tcp(host, realm, t, **kw):
        legs.kdc_calls.append((host, realm))
        clock.now += 3.5
        raise first

    monkeypatch.setattr(ks, "_probe_kdc", tcp)
    rows, _ = legs.scan(timeout=1)
    assert legs.placeholder_timeouts == [pytest.approx(0.5)]
    assert all(t <= 0.5 + 1e-6 for _h, t in legs.ldap_calls)


def test_chain_never_adds_traffic_for_a_first_try_success(monkeypatch):
    legs = _Chain(monkeypatch, kdc={FIRST: [18]})
    rows, _ = legs.scan()
    assert legs.events == [("kdc", FIRST), ("ldap",)]
    assert "realms_tried" not in json.loads(rows[0].kerberos_scan_json)


@pytest.mark.parametrize("answer, detail", [
    (ks.KerberosPrincipalUnknown("Administrator", 6, _FakeErr(6, CHILD, None)),
     "kerberos-etypes-unavailable-principal-unknown"),
    (ks.KerberosPreauthNoEtypes("Administrator", 25, _FakeErr(25, CHILD, None)),
     "kerberos-etypes-unavailable-preauth-no-etype-info"),
])
def test_the_real_realms_own_answer_beats_the_wrong_realm_row(monkeypatch, answer, detail):
    """D-35: the KDC named its realm and answered there without etypes. The
    wrong-realm row would hide the real cause (the probe account)."""
    first = _krb_error(68, crealm=CHILD)
    legs = _Chain(monkeypatch, kdc={FIRST: first, CHILD: answer})
    rows, outcomes = legs.scan()
    assert len(rows) == 1
    doc = json.loads(rows[0].kerberos_scan_json)
    assert doc["realm"] == CHILD
    assert [t["realm"] for t in doc["realms_tried"]] == [FIRST, CHILD]
    assert rows[0].scan_error is None
    assert rows[0].service_detail == detail
    assert _outcome(outcomes, HOST) == OUTCOME_ANSWERED
    assert len(legs.ldap_calls) == 1


def test_a_guessed_realm_never_replaces_the_first_row(monkeypatch):
    """D-35 covers realms the host named, not the parent-domain guess: an MIT
    KDC answers code 6 for any realm it does not serve."""
    unknown = ks.KerberosPrincipalUnknown("Administrator", 6, _FakeErr(6, CHILD, None))
    legs = _Chain(monkeypatch, kdc={FIRST: _krb_error(68), CHILD: unknown})
    rows, _ = legs.scan()
    assert json.loads(rows[0].kerberos_scan_json)["realm"] == FIRST
