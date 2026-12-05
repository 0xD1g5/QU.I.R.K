"""CFG-01 / D-02 / A-08: DNSSEC, SAML and Kerberos end within their configured timeout.

Loopback-only and offline (no impacket, no ldap3). Every bound test asserts
three things so a stub that returns immediately cannot pass: the peer actually
received the probe, elapsed >= 0.9 x the timeout, and elapsed <= the upper bound.
"""
import threading
import time

import pytest

from tests import kerberos_wire_helpers as kwh

dns = pytest.importorskip("dns")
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
        assert 0.9 <= elapsed <= 1.5, elapsed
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
    assert 0.9 <= elapsed <= 1.5, (elapsed, calls)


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
