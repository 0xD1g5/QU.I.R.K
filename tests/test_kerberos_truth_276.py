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
