"""Phase 276 re-review fixes (276-REREVIEW.md): D-42 to D-46.

The real scanner, the real findings and the real ``compute_closure``; only the
network is a stand-in, or a DNS server on loopback.
"""
from __future__ import annotations

import json
import socket
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

import dns.flags
import dns.message
import dns.nameserver
import dns.query
import dns.rcode
import dns.rdatatype
import dns.resolver
import dns.rrset
import pytest

import quirk.scanner.adcs_scanner as adcs
from quirk.scanner import dnssec_scanner as ds
from quirk.scanner import kerberos_scanner as ks
from tests.dnssec_world_276 import DNSKEY_A, RESOLVER_IP, DnsWorld, FakeClock
from tests.test_kerberos_truth_276 import CHILD, FIRST, LDAP_CHILD, _Chain, _krb_error
from tests.test_review_fix_276 import (
    _CA_ENTRY, _TPL_ENTRY, _UNKNOWN, NSEC3, RSA, ZONE, _authoritative, _closure,
    _fail_after, _findings_for, _krb_closure, _lost_rows, _lost_text,
    _not_checked_rows, _scan, _zone_world,
)


# -- D-42: one resolver at a time ----------------------------------------------

class _Dns:
    """A loopback DNS server: dead, slow, or validating (SERVFAIL without CD)."""

    def __init__(self, *, delay=0.0, dead=False, validating=False, names=2):
        self.delay, self.dead, self.validating = delay, dead, validating
        self.names, self.queries, self.stop = names, 0, False
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.settimeout(0.1)
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        while not self.stop:
            try:
                wire, peer = self.sock.recvfrom(4096)
            except OSError:
                continue
            self.queries += 1
            if self.dead:
                continue
            time.sleep(self.delay)
            query = dns.message.from_wire(wire)
            reply = dns.message.make_response(query)
            q = query.question[0]
            name, rdtype = q.name.to_text(), dns.rdatatype.to_text(q.rdtype)
            if self.validating and "example" in name and not query.flags & dns.flags.CD:
                reply.set_rcode(dns.rcode.SERVFAIL)
            elif rdtype == "NS" and name in ("example.com.", "com."):
                reply.answer.append(dns.rrset.from_text(
                    q.name, 60, "IN", "NS", *[f"ns{i}.{name}" for i in range(self.names)]))
            elif rdtype == "A":
                net = "192.0.2.1" if "example" in name else "192.0.2.2"
                reply.answer.append(dns.rrset.from_text(q.name, 60, "IN", "A", net + name[2]))
            self.sock.sendto(reply.to_wire(), peer)

    def close(self):
        self.stop = True
        self.thread.join(2)
        self.sock.close()


def _loopback_scan(servers, timeout=10):
    outcomes = {}
    recorder = SimpleNamespace(
        record=lambda key, kind, detail="", **kw: outcomes.update({key: (kind, detail)}))

    def read_resolv_conf(self, f=None):
        self.nameservers = [
            dns.nameserver.Do53Nameserver("127.0.0.1", s.sock.getsockname()[1])
            for s in servers]

    start = time.monotonic()
    try:
        with patch.object(dns.resolver.Resolver, "read_resolv_conf", read_resolv_conf), \
                patch.object(dns.query, "udp_with_fallback", _authoritative):
            rows = ds.scan_dnssec_targets(["example.com"], timeout=timeout, outcomes=recorder)
        return rows, outcomes["example.com"], time.monotonic() - start
    finally:
        for s in servers:
            s.close()


@pytest.mark.parametrize("count,delay,names", [(2, 0.4, 4), (3, 0.3, 4), (3, 0.6, 2)])
def test_d42_slow_but_working_resolvers_still_find_the_zone(count, delay, names):
    rows, outcome, _ = _loopback_scan([_Dns(delay=delay, names=names) for _ in range(count)])
    assert outcome[0] == "answered", outcome
    assert any(r.service_detail.startswith("dnskey:") for r in rows)


@pytest.mark.parametrize("order", ["dead-first", "validating-first", "alone"])
def test_d42_a_broken_chain_is_seen_beside_a_dead_resolver(order):
    servers = [_Dns(validating=True)]
    if order != "alone":
        servers.insert(0 if order == "dead-first" else 1, _Dns(dead=True))
    rows, outcome, _ = _loopback_scan(servers)
    assert outcome[0] == "answered", outcome
    assert rows


def test_d42_a_dead_resolver_is_paid_for_once_per_zone():
    dead, good = _Dns(dead=True), _Dns(names=4)
    _rows, outcome, took = _loopback_scan([dead, good])
    assert outcome[0] == "answered", outcome
    # one lookup set for the zone and one for its parent, never one per name
    assert dead.queries <= 4, dead.queries
    assert took < 5.0, took


def _lookups(monkeypatch, servers, resolve):
    resolver = SimpleNamespace(nameservers=list(servers), flags=None)
    resolver.set_flags = lambda f: setattr(resolver, "flags", f)
    resolver.resolve = lambda name, rdtype, lifetime: resolve(
        resolver.nameservers[0], bool(resolver.flags), lifetime)
    monkeypatch.setattr(ds.dns.resolver, "Resolver", lambda: resolver)
    return ds._SystemLookups()


def test_d42_the_whole_lookup_stays_inside_its_time(monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(ds, "time", clock)
    asked = []

    def silent(server, _cd, lifetime):
        asked.append((server, lifetime))
        clock.now += lifetime
        raise dns.resolver.LifetimeTimeout(timeout=lifetime, errors=[(server, False, 53, "t", None)])

    system = _lookups(monkeypatch, ["a", "b", "c"], silent)
    with pytest.raises(dns.resolver.LifetimeTimeout) as err:
        system.lookup("z", "NS", 3.0)
    assert [s for s, _ in asked] == ["a", "b", "c"]
    assert clock.now == pytest.approx(1003.0)
    assert all(s in str(err.value) for s in "abc")     # every server is named


def test_d42_the_retry_with_checking_disabled_stays_inside_the_share(monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(ds, "time", clock)
    asked = []

    def refuse(server, cd, lifetime):
        asked.append((server, cd, round(lifetime, 3)))
        if cd:
            clock.now += lifetime
            raise dns.exception.Timeout()
        clock.now += 0.25
        raise dns.resolver.NoNameservers()

    system = _lookups(monkeypatch, ["a", "b"], refuse)
    with pytest.raises(dns.resolver.NoNameservers):     # the first error stands
        system.lookup("z", "NS", 2.0)
    assert asked == [("a", False, 1.0), ("a", True, 0.75), ("b", False, 1.0), ("b", True, 0.75)]


def test_d42_nxdomain_is_an_answer_and_no_other_server_is_asked(monkeypatch):
    asked = []

    def nx(server, _cd, _lifetime):
        asked.append(server)
        raise dns.resolver.NXDOMAIN()

    system = _lookups(monkeypatch, ["a", "b"], nx)
    with pytest.raises(dns.resolver.NXDOMAIN):
        system.lookup("z", "NS", 2.0)
    assert asked == ["a"]


# -- WR-05 of the re-review: the bookkeeping on both lookup paths ---------------

@pytest.fixture(params=["system", "custom"])
def path(request):
    return RESOLVER_IP if request.param == "custom" else None


def _gap(rows):
    flagged = _not_checked_rows(rows)
    assert len(flagged) == 1, [r.service_detail for r in rows]
    return flagged[0], json.loads(flagged[0].dnssec_scan_json)


def _refusing(world, prefix, rcode):
    """Answer the A lookup of names starting with *prefix* with *rcode*."""
    real_udp, real_resolve = world.udp, world.resolve

    def udp(request, where, port=53, timeout=None, **kw):
        q = request.question[0]
        if where == RESOLVER_IP and q.rdtype == dns.rdatatype.A and str(q.name).startswith(prefix):
            reply = dns.message.make_response(request)
            reply.set_rcode(rcode)
            return reply, False
        return real_udp(request, where, port=port, timeout=timeout, **kw)

    def resolve(qname, rdtype, lifetime=None, **kw):
        if str(qname).startswith(prefix) and rdtype == "A":
            raise (dns.resolver.NXDOMAIN() if rcode == dns.rcode.NXDOMAIN
                   else dns.resolver.NoNameservers())
        return real_resolve(qname, rdtype, lifetime, **kw)

    world.udp, world.resolve = udp, resolve
    return world


def test_silent_name_lookup_is_disclosed_on_both_paths(path):
    world = _zone_world("signed", dead_names=["ns1.z.example.com"])
    row, data = _gap(world.scan([ZONE], 10, resolver=path))
    assert data["ns_unresolved"] == ["ns1.z.example.com."]
    assert data["ns_not_asked"] == [] and data["ns_unanswered"] == []
    assert "ns1.z.example.com" in row.scan_error


@pytest.mark.parametrize("rcode", [dns.rcode.SERVFAIL, dns.rcode.REFUSED])
def test_refused_name_lookup_is_disclosed_on_both_paths(path, rcode):
    world = _refusing(_zone_world("signed"), "ns1.z.", rcode)
    _row, data = _gap(world.scan([ZONE], 10, resolver=path))
    assert data["ns_unresolved"] == ["ns1.z.example.com."]


def test_nxdomain_name_is_a_stable_state_on_both_paths(path):
    world = _refusing(_zone_world("signed"), "ns1.z.", dns.rcode.NXDOMAIN)
    rows = world.scan([ZONE], 10, resolver=path)
    assert not _not_checked_rows(rows)
    assert json.loads(rows[0].dnssec_scan_json)["ns_no_address"] == ["ns1.z.example.com."]


def test_name_without_ipv4_is_a_stable_state_on_both_paths(path):
    world = _refusing(_zone_world("signed"), "ns1.z.", dns.rcode.NOERROR)
    if path is None:
        real = world.resolve

        def no_answer(qname, rdtype, lifetime=None, **kw):
            try:
                return real(qname, rdtype, lifetime, **kw)
            except dns.resolver.NoNameservers:
                raise dns.resolver.NoAnswer()
        world.resolve = no_answer
    rows = world.scan([ZONE], 10, resolver=path)
    assert not _not_checked_rows(rows)
    assert json.loads(rows[0].dnssec_scan_json)["ns_no_address"] == ["ns1.z.example.com."]


def test_names_never_looked_up_are_disclosed_as_out_of_time_on_both_paths(path):
    clock = FakeClock()
    world = _zone_world("signed", clock=clock)
    real_a = world._lookup_a

    def slow(name, timeout):
        # the first name's answer arrives after its share: the budget is gone
        if str(name).startswith("ns0.z."):
            clock.now += 10 * ds._DNSKEY_STAGE_SHARE * ds._RESOLVE_SHARE_OF_STAGE + 0.1
        return real_a(name, timeout)

    world._lookup_a = slow
    row, data = _gap(world.scan([ZONE], 10, resolver=path))
    assert data["ns_unresolved"] == data["ns_not_asked"] == ["ns1.z.example.com."]
    assert "no time left to ask ns1.z.example.com" in row.scan_error


# -- D-45: the advice follows the cause -----------------------------------------

_SERVER = "Check that every nameserver of the zone answers"
_RESOLVER = "Check that the scanner's DNS resolver can look up"
_BUDGET = "raise scan.timeouts.dnssec_seconds"
_KEYS = "Correct the DNSKEY records"


def _advice(rows):
    report, dash = _findings_for(rows)
    assert len(report) == 1 and len(dash) == 1
    text = report[0]["recommendation"]
    assert dash[0].remediation == text
    return {a for a in (_SERVER, _RESOLVER, _BUDGET, _KEYS) if a in text}, report[0]["description"]


def test_d45_silent_server_advice():
    assert _advice(_scan("timeout"))[0] == {_SERVER}


def test_d45_failed_lookup_advice():
    assert _advice(_scan("signed", dead_names=["ns1.z.example.com"]))[0] == {_RESOLVER}


def test_d45_never_asked_server_advice_is_the_time_budget():
    world = _zone_world("signed")
    real_udp = world.udp

    def slow_first(request, where, port=53, timeout=None, **kw):
        response = real_udp(request, where, port=port, timeout=timeout, **kw)
        if where == "10.0.0.1" and request.question[0].rdtype == dns.rdatatype.DNSKEY:
            world.clock.now += 1000
        return response

    world.udp = slow_first
    rows = world.scan([ZONE], 10)
    _row, data = _gap(rows)
    assert data["ns_not_asked"] == ["10.0.0.2"]
    advice, text = _advice(rows)
    assert _BUDGET in advice and _SERVER not in advice
    assert "no time left to ask 10.0.0.2" in text


_SHORT_RSA = "257 3 5 AwEA"      # three bytes: no usable RSA key


def test_d45_unusable_key_beside_a_usable_one_is_disclosed_and_closes_nothing(tmp_path):
    def world(second_key):
        return _zone_world("signed", ips=("10.0.0.1",), extra={
            ("10.0.0.1", "DNSKEY"): [DNSKEY_A, second_key]}).scan([ZONE], 10)

    first, second = world(RSA), world(_SHORT_RSA)
    row, data = _gap(second)
    assert data["ns_bad_keys"] == ["10.0.0.1"] and data["ns_unanswered"] == []
    advice, text = _advice(second)
    assert advice == {_KEYS}
    assert "Not every DNSKEY record of this zone could be read" in text
    assert "were not heard" not in text
    assert "closed" not in _closure(tmp_path, first, second)


# -- D-43: a lost realm beside another realm's etypes ---------------------------

def _two_realm_rows(monkeypatch, lost_leg):
    """The rootDSE names OTHER.LAB; the parent-domain guess CHILD has AES only."""
    ldap = json.loads(json.dumps(LDAP_CHILD).replace("DC=ad,DC=corp,DC=com", "DC=other,DC=lab"))
    legs = _Chain(monkeypatch, kdc={FIRST: _UNKNOWN, "OTHER.LAB": lost_leg, CHILD: [18]}, ldap=ldap)
    rows, _ = legs.scan()
    assert "OTHER.LAB" in legs.probed
    return rows


def test_d43_a_lost_named_realm_is_one_extra_scan_error_row(monkeypatch):
    rows = _two_realm_rows(monkeypatch, OSError("dropped"))
    good = [r for r in rows if not r.scan_error]
    [lost] = [r for r in rows if r.scan_error]
    assert [r.service_detail.split(":")[:2] for r in good] == [["etype", "18"]]
    assert lost.service_detail == "kerberos-unreachable"
    assert lost.scan_error_category == "exception"
    assert lost.scan_error == (
        "Kerberos realm search cut short, realm not reached: OTHER.LAB (named by "
        "ldap-rootdse): no reply. The etypes of another realm on this host were "
        "assessed; those of the realm named here were not.")
    doc = json.loads(lost.kerberos_scan_json)
    assert doc["etypes"] == [] and doc["realms_tried"][-1] == {
        "realm": CHILD, "source": "parent-domain-guess", "result": "etypes"}


def test_d43_the_lost_realm_does_not_close_its_weak_etype(monkeypatch, tmp_path):
    first = _two_realm_rows(monkeypatch, [23, 18])
    assert any(r.service_detail.startswith("etype:23") for r in first)
    result = _krb_closure(tmp_path, first, _two_realm_rows(monkeypatch, OSError("dropped")))
    assert "closed" not in result, result


def test_d43_no_extra_row_when_every_named_realm_answered(monkeypatch):
    rows = _two_realm_rows(monkeypatch, _krb_error(68))
    assert all(r.scan_error is None for r in rows)


def test_hostile_realm_text_is_cleaned_and_bounded():
    text = ks._unreached_named_realms([{
        "realm": "EVIL\x1b[31m\n" + "A" * 5000, "source": "kdc-reply", "result": "unreachable"}])
    assert "\x1b" not in text and "\n" not in text
    assert len(text) < ks._MAX_REALM_LEN + 200


# -- D-44: a schema gap and a failed search are both reported -------------------

def _gap_scan(missing, ca, tpl):
    known = {a for a in (*adcs._TPL_READ, "cACertificate", "cn")} - {missing}
    with patch.object(adcs, "_schema_attribute_types", lambda conn: known):
        searches = iter([ca, tpl])
        conn = SimpleNamespace(
            server=SimpleNamespace(schema=None),
            result={"result": 0, "description": "x", "message": ""},
            extend=SimpleNamespace(standard=SimpleNamespace(
                paged_search=lambda **k: next(searches))),
            unbind=lambda: None)
        with patch.object(adcs, "_bind_and_query",
                          lambda *a, **k: (conn, "CN=Configuration,DC=x")):
            return adcs.scan_adcs_targets(["dc.x"])


def test_d44_template_schema_gap_is_named_when_the_search_then_fails():
    rows = _gap_scan("msPKI-Certificate-Name-Flag", [], _fail_after([_TPL_ENTRY]))
    assert len(_lost_rows(rows, "template-enumeration")) == 1
    [gap] = _lost_rows(rows, "template-attributes")
    assert "Checks lost: ESC1" in _lost_text(gap)


def test_d44_ca_schema_gap_never_claims_the_entries_were_assessed():
    rows = _gap_scan("cACertificate", _fail_after([_CA_ENTRY]), [])
    [failed] = _lost_rows(rows, "ca-enumeration")
    assert json.loads(failed.adcs_scan_json)["entries_read"] == 0
    assert "were assessed" not in _lost_text(failed)
    assert len(_lost_rows(rows, "ca-attributes")) == 1


def test_d44_a_search_that_returned_nothing_adds_no_schema_row():
    rows = _gap_scan("msPKI-Certificate-Name-Flag", [], _fail_after([]))
    assert not _lost_rows(rows, "template-attributes")


# -- D-46 ------------------------------------------------------------------------

def test_d46_partial_mismatch_speaks_only_for_servers_that_answered():
    from quirk.engine.findings_evaluator import derive_report_findings
    ips = ("10.0.0.1", "10.0.0.2", "10.0.0.3")
    world = _zone_world([RSA], ips=ips, extra={("10.0.0.3", "DNSKEY"): "timeout"})
    [f] = [f for f in derive_report_findings(world.scan([ZONE], 10))
           if f["title"] == "DNSSEC: DS MISMATCH"]
    assert "the other nameservers that answered but not those of 10.0.0.2" in f["description"]
    assert "10.0.0.3" not in f["description"]
    assert "signed by more than one DNS provider" in f["recommendation"]
