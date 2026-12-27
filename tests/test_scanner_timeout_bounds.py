"""CFG-01 / D-02 / A-08: DNSSEC, SAML and Kerberos end within their configured timeout.

Loopback-only and offline (no impacket, no ldap3). Every bound test asserts
three things so a stub that returns immediately cannot pass: the peer actually
received the probe, elapsed >= 0.9 x the timeout, and elapsed <= the upper bound.
"""
import threading
import time

import pytest

from tests import kerberos_wire_helpers as kwh

import dns  # noqa: E402,F401  (dnspython is a core dependency)
import dns.message  # noqa: E402
import dns.rdata  # noqa: E402
import dns.rdataclass  # noqa: E402
import dns.rdatatype  # noqa: E402
import dns.exception  # noqa: E402
import dns.rrset  # noqa: E402

from quirk.scanner import dnssec_scanner  # noqa: E402
from quirk.scanner.dnssec_scanner import scan_dnssec_targets  # noqa: E402
from quirk.scanner.saml_scanner import scan_saml_targets  # noqa: E402


def _recording(seen):
    def handler(conn, stop):
        seen.append(1)
        kwh.silent(conn, stop)
    return handler


def test_dnssec_silent_resolver_bounded():
    peer = kwh.UdpPeer(kwh.udp_silent)
    try:
        _res, exc, elapsed = kwh.run_with_watchdog(
            lambda: scan_dnssec_targets(
                ["x.test"], timeout=1, resolver=f"127.0.0.1:{peer.port}"),
            10)
        assert exc is None
        assert len(peer.requests) >= 1, "resolver never received a query"
        # 276 D-08: a silent resolver ends at the name-resolution part of the
        # DNSKEY stage, earlier than the whole deadline. Upper bound unchanged.
        resolve_part = (dnssec_scanner._DNSKEY_STAGE_SHARE
                        * dnssec_scanner._RESOLVE_SHARE_OF_STAGE)
        assert 0.9 * resolve_part <= elapsed <= 1.5, elapsed
    finally:
        peer.close()


def test_dnssec_ns_fanout_stops_at_deadline(monkeypatch):
    calls = []

    def fake_udp(request, where, port=53, timeout=None, **kw):
        q = request.question[0]
        calls.append((q.rdtype, timeout))
        if q.rdtype == dns.rdatatype.NS:
            resp = dns.message.make_response(request)
            rrset = dns.rrset.from_text_list(
                q.name, 300, "IN", "NS", [f"ns{i}.x.test." for i in range(8)])
            resp.answer.append(rrset)
            return resp, False
        time.sleep(timeout)  # a silent server: consume the full slice given
        raise dns.exception.Timeout()

    monkeypatch.setattr(dnssec_scanner.dns.query, "udp_with_fallback", fake_udp)
    _res, exc, elapsed = kwh.run_with_watchdog(
        lambda: scan_dnssec_targets(["x.test"], timeout=1, resolver="127.0.0.1:5353"),
        10)
    assert exc is None
    assert any(rt == dns.rdatatype.A for rt, _ in calls), "no A query was issued"
    # 276 D-08: the fan-out ends by the DNSKEY stage share, not the whole
    # deadline. Upper bound unchanged.
    assert 0.9 * dnssec_scanner._DNSKEY_STAGE_SHARE <= elapsed <= 1.5, (elapsed, calls)


def test_saml_silent_peer_bounded():
    seen = []
    peer = kwh.RawPeer(_recording(seen))
    try:
        _res, exc, elapsed = kwh.run_with_watchdog(
            lambda: scan_saml_targets(
                [f"http://127.0.0.1:{peer.port}/md"], timeout=1,
                allow_internal_targets=True),
            10)
        assert exc is None
        assert seen, "peer never accepted a request"
        assert 0.9 <= elapsed <= 1.5, elapsed
    finally:
        peer.close()


def test_saml_redirect_chain_bounded():
    seen = []
    holder = {}

    def handler(conn, stop):
        seen.append(1)
        stop.wait(0.4)
        loc = f"http://127.0.0.1:{holder['peer'].port}/md"
        try:
            conn.sendall(
                f"HTTP/1.1 302 Found\r\nLocation: {loc}\r\n"
                "Content-Length: 0\r\nConnection: close\r\n\r\n".encode())
        except OSError:
            pass

    peer = kwh.RawPeer(handler)
    holder["peer"] = peer
    try:
        _res, exc, elapsed = kwh.run_with_watchdog(
            lambda: scan_saml_targets(
                [f"http://127.0.0.1:{peer.port}/md"], timeout=1,
                allow_internal_targets=True),
            10)
        assert exc is None
        assert seen, "peer never accepted a request"
        assert 0.9 <= elapsed <= 1.5, elapsed
    finally:
        peer.close()


def test_kerberos_multiplier_constant_is_four():
    from quirk.scanner import kerberos_scanner as ks

    assert ks.KERBEROS_TARGET_TIMEOUT_MULTIPLIER == 4


def test_kerberos_silent_kdc_within_recorded_bound(monkeypatch):
    """Silent TCP and UDP KDC peers: the per-target total stays inside 4 x timeout.

    No impacket: IMPACKET_AVAILABLE is forced and ``_build_request`` stubbed.
    The LDAP leg runs for real but is not exercised in CI (ldap3 is absent
    there); research assumption A3 stays unproven for that leg.
    """
    from quirk.scanner import kerberos_scanner as ks

    seen = []
    tcp_peer = kwh.RawPeer(_recording(seen))
    udp_peer = kwh.UdpPeer(kwh.udp_silent)
    real_udp = ks._probe_kdc_udp

    def udp_to_peer(*args, **kwargs):
        kwargs["port"] = udp_peer.port
        return real_udp(*args, **kwargs)

    monkeypatch.setattr(ks, "IMPACKET_AVAILABLE", True)
    monkeypatch.setattr(ks, "_build_request", lambda p, r: (None, b"x"))
    monkeypatch.setattr(ks, "KDC_PORT", tcp_peer.port)
    monkeypatch.setattr(ks, "_probe_kdc_udp", udp_to_peer)
    # 266-07 D-18: pin the IP target's realm; the placeholder-realm slice is
    # measured by 266-11's 4-slice budget test, not here.
    kwh.fixed_ip_realm(monkeypatch, ks)
    try:
        _res, exc, elapsed = kwh.run_with_watchdog(
            lambda: ks.scan_kerberos_targets(["127.0.0.1"], timeout=1), 15)
        assert exc is None
        assert seen, "TCP peer never accepted the probe"
        assert udp_peer.requests, "UDP fallback never reached the peer"
        upper = ks.KERBEROS_TARGET_TIMEOUT_MULTIPLIER * 1 + 0.5
        assert 0.9 <= elapsed <= upper, elapsed
    finally:
        tcp_peer.close()
        udp_peer.close()


def test_kerberos_ip_target_four_slice_worst_case_within_budget(monkeypatch):
    """266-11 (D-17/D-19, checker W1): the IP-literal worst case is 4 slices.

    Slice 1: the placeholder-realm AS-REQ meets a silent TCP peer.  Slice 2:
    the LDAP leg sleeps about the timeout and returns a naming context, so the
    realm is adopted from the directory.  Slice 3: the re-probe meets a second
    silent TCP peer.  Slice 4: the UDP fallback meets a silent UDP peer.
    Elapsed must be at least 3 x timeout (the 4-slice path really ran) and at
    most KERBEROS_TARGET_TIMEOUT_MULTIPLIER x timeout + 0.5.  Adding one slice
    on this path (a second LDAP call, a placeholder retry) turns it red.
    """
    from quirk.scanner import kerberos_scanner as ks

    timeout = 1
    seen_placeholder = []
    seen_reprobe = []
    placeholder_peer = kwh.RawPeer(_recording(seen_placeholder))
    reprobe_peer = kwh.RawPeer(_recording(seen_reprobe))
    udp_peer = kwh.UdpPeer(kwh.udp_silent)
    real_udp = ks._probe_kdc_udp
    ldap_calls = []

    def udp_to_peer(*args, **kwargs):
        kwargs["port"] = udp_peer.port
        return real_udp(*args, **kwargs)

    def slow_ldap(host, t, logger=None, **kwargs):
        ldap_calls.append(host)
        time.sleep(0.9 * t)
        # The placeholder slice is over: the re-probe goes to its own peer.
        ks.KDC_PORT = reprobe_peer.port
        return {"ldap_status": "ok", "ldap_error": None,
                "default_naming_context": "DC=quirk,DC=lab"}

    monkeypatch.setattr(ks, "IMPACKET_AVAILABLE", True)
    monkeypatch.setattr(ks, "_build_request",
                        lambda p, r, canonicalize=False: (None, b"x"))
    monkeypatch.setattr(ks, "KDC_PORT", placeholder_peer.port)
    monkeypatch.setattr(ks, "_probe_kdc_udp", udp_to_peer)
    monkeypatch.setattr(ks, "_probe_ldap_anon", slow_ldap)
    try:
        rows, exc, elapsed = kwh.run_with_watchdog(
            lambda: ks.scan_kerberos_targets(["127.0.0.1"], timeout=timeout), 15)
        assert exc is None
        assert seen_placeholder, "placeholder probe never reached its TCP peer"
        assert seen_reprobe, "re-probe never reached its TCP peer"
        assert udp_peer.requests, "UDP fallback never reached the peer"
        assert ldap_calls == ["127.0.0.1"], ldap_calls
        assert rows and all(r.service_detail == "kerberos-unreachable" for r in rows)
        upper = ks.KERBEROS_TARGET_TIMEOUT_MULTIPLIER * timeout + 0.5
        assert 3 * timeout <= elapsed <= upper, elapsed
    finally:
        placeholder_peer.close()
        reprobe_peer.close()
        udp_peer.close()
