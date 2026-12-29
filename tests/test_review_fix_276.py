"""Phase 276 code-review fixes (276-REVIEW.md): CR-01, CR-02, WR-01..WR-03, IN-01..IN-05.

One section per finding, each proved with the real scanner or the real
``compute_closure`` and stand-ins for the network only. Decisions: D-37 (DNSKEY
check hears every nameserver), D-38 (a Kerberos row with no etypes proves
nothing), D-39 (partial DS MISMATCH text), D-40 (partial AD CS search text).
"""
from __future__ import annotations

import base64
import copy
import json
import tempfile
from unittest.mock import patch

import dns.dnssec
import dns.resolver
import dns.rrset
import pytest

from quirk.config import config_from_dict
from quirk.db import get_session, init_db
from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.intelligence.closure import compute_closure
from quirk.intelligence.scope_signature import persist_scope_signature
from quirk.models import RemediationItemFingerprint as Fingerprint
from tests import test_closure_verification as closure_tests
from tests.dnssec_world_276 import DNSKEY_A, DnsWorld, FakeClock
from tests.test_scan_scope_signature import _MINIMAL_RAW

RSA = "257 3 5 " + base64.b64encode(
    b"\x03\x01\x00\x01" + bytes(range(1, 129))).decode()
ZONE = "z.example.com"
NSEC3 = {"authority_nsec": "NSEC3"}


def _tag(key: str) -> int:
    return dns.dnssec.key_id(dns.rrset.from_text("z.", 1, "IN", "DNSKEY", key)[0])


def _zone_world(second, *, extra=None, ips=("10.0.0.1", "10.0.0.2"), clock=None,
                zone=ZONE, parent="example.com", **kw):
    replies = {
        ("10.0.0.1", "DNSKEY"): "signed",
        ("10.0.0.2", "DNSKEY"): second,
        ("10.0.9.1", "DS"): [f"{_tag(DNSKEY_A)} 13 2 " + "ab" * 32],
    }
    for ip in ips:
        replies[(ip, "A")] = NSEC3
    replies.update(extra or {})
    return DnsWorld({zone: list(ips), parent: ["10.0.9.1"]}, replies,
                    clock=clock or FakeClock(), **kw)


def _scan(second, **kw):
    return _zone_world(second, **kw).scan([kw.get("zone", ZONE)], 10)


def _not_checked_rows(rows):
    return [r for r in rows if r.service_detail == "dnssec-not-checked"]


# -- CR-01 ---------------------------------------------------------------------

_RAW = copy.deepcopy(_MINIMAL_RAW)
_RAW["connectors"] = {"enable_dnssec": True, "dnssec_targets": [ZONE]}


def _persist(db, scan_id, rows, raw=_RAW, family="dnssec_scanning"):
    with get_session(db) as s:
        for r in rows:
            r.scan_run_id = scan_id
            s.add(r)
        s.commit()
        for r in rows:
            s.refresh(r)
        s.expunge_all()
    findings = derive_report_findings(rows)
    closure_tests.persist_remediation_snapshot(db, scan_id, rows, findings)
    assert persist_scope_signature(
        db, scan_id, config_from_dict(raw), rows,
        {"timings_sec": {family: 1.0, "tls_scanning": 1.0, "fingerprinting": 1.0}})
    return findings


def _closure(tmp_path, first, second, **kw):
    db = str(tmp_path / "q.db")
    init_db(db)
    _persist(db, "s1", first, **kw)
    _persist(db, "s2", second, **kw)
    return {k: v for k, v in compute_closure(db, "s2").items() if v}


def test_cr01_silent_server_does_not_close_weak_key_findings(tmp_path):
    first = _scan([RSA])
    assert {r.cert_pubkey_alg for r in first} >= {"RSASHA1", "DS-MISMATCH"}
    result = _closure(tmp_path, first, _scan("timeout"))
    assert "closed" not in result, result
    assert result.get("refused_probe", 0) >= 2, result


def test_cr01_all_servers_answering_still_closes_a_fixed_finding(tmp_path):
    result = _closure(tmp_path, _scan([RSA]), _scan("signed"))
    assert result.get("closed") == 2, result


_MALFORMED = ["257 3 13 AAAA"]
_UNANSWERED = {
    "silent": "timeout",
    "servfail": "servfail",
    "non-authoritative": "lame",
    "malformed": _MALFORMED,
}


@pytest.mark.parametrize("kind", sorted(_UNANSWERED))
def test_cr01_each_unanswered_state_is_disclosed_on_a_signed_zone(kind):
    rows = _scan(_UNANSWERED[kind])
    flagged = _not_checked_rows(rows)
    assert len(flagged) == 1, [r.service_detail for r in rows]
    assert flagged[0].scan_error and "DNSKEY" in flagged[0].scan_error
    assert "10.0.0.2" in flagged[0].scan_error
    assert "10.0.0.1" not in flagged[0].scan_error
    data = json.loads(flagged[0].dnssec_scan_json)
    assert [n["check"] for n in data["not_checked"] if n["check"] == "DNSKEY"] == ["DNSKEY"]
    assert data["ns_unanswered"] == ["10.0.0.2"]
    # every key row carries the same JSON, so the disclosure survives any one row
    assert all(json.loads(r.dnssec_scan_json)["ns_unanswered"] == ["10.0.0.2"]
               for r in rows)


def test_cr01_disclosed_on_an_unsigned_zone():
    world = _zone_world("timeout", extra={("10.0.0.1", "DNSKEY"): "empty"})
    rows = world.scan([ZONE], 10)
    assert [r.service_detail for r in rows if r.cert_pubkey_alg == "NONE"] == ["unsigned-zone"]
    flagged = _not_checked_rows(rows)
    assert len(flagged) == 1 and "10.0.0.2" in flagged[0].scan_error


def test_cr01_server_never_asked_is_disclosed():
    world = _zone_world("signed", clock=FakeClock())
    real_udp = world.udp

    def slow_first(request, where, port=53, timeout=None, **kw):
        response = real_udp(request, where, port=port, timeout=timeout, **kw)
        if where == "10.0.0.1" and request.question[0].rdtype == 48:
            world.clock.now += 1000     # a truncated reply retried over TCP, say
        return response

    with patch.object(world, "udp", slow_first):
        rows = world.scan([ZONE], 10)
    flagged = _not_checked_rows(rows)
    assert not [c for c in world.calls if c[0] == "10.0.0.2" and c[2] == "DNSKEY"]
    assert len(flagged) == 1 and "10.0.0.2" in flagged[0].scan_error


def test_cr01_failed_name_lookup_is_disclosed():
    rows = _scan("signed", dead_names=["ns1.z.example.com"], ips=("10.0.0.1", "10.0.0.2"))
    flagged = _not_checked_rows(rows)
    assert len(flagged) == 1, [r.service_detail for r in rows]
    assert "ns1.z.example.com" in flagged[0].scan_error
    data = json.loads(flagged[0].dnssec_scan_json)
    assert data["ns_unresolved"] == ["ns1.z.example.com."]


def test_cr01_nxdomain_and_no_ipv4_are_stable_states_not_errors():
    world = _zone_world("signed", ips=("10.0.0.1", "10.0.0.2", "10.0.0.3"))
    world.addr.pop(next(n for n in world.addr if str(n).startswith("ns1.")))  # no IPv4
    real_resolve = world.resolve

    def nxdomain(qname, rdtype, lifetime=None, **kw):
        if str(qname).startswith("ns2."):
            raise dns.resolver.NXDOMAIN()
        return real_resolve(qname, rdtype, lifetime, **kw)

    with patch.object(world, "resolve", nxdomain):
        rows = world.scan([ZONE], 10)
    assert not _not_checked_rows(rows), [r.service_detail for r in rows]
    data = json.loads(rows[0].dnssec_scan_json)
    assert data["ns_unanswered"] == [] and data["ns_unresolved"] == []
    assert sorted(data["ns_no_address"]) == ["ns1.z.example.com.", "ns2.z.example.com."]


def test_cr01_all_answering_zone_gains_no_row_and_no_error():
    rows = _scan("signed")
    assert not _not_checked_rows(rows)
    assert all(r.scan_error is None for r in rows)


def test_cr01_hostile_names_are_sanitised_and_bounded():
    from quirk.scanner import dnssec_scanner as ds
    reason = ds._unanswered_reason(
        [f"10.0.0.{i}" for i in range(40)], ["evil\x1b[31m\nname.example.com."] * 3)
    assert "\x1b" not in reason and "\n" not in reason
    assert len(reason) <= ds._REASON_LIMIT


def _findings_for(rows):
    report = [f for f in derive_report_findings(rows)
              if f["title"] == "DNSSEC checks not completed"]
    dash = [f for f in derive_dashboard_finding_items(rows)
            if f.title == "DNSSEC checks not completed"]
    return report, dash


@pytest.mark.parametrize("unsigned", [False, True])
def test_cr01_finding_words_the_dnskey_check_on_both_surfaces(unsigned):
    extra = {("10.0.0.1", "DNSKEY"): "empty"} if unsigned else None
    rows = _zone_world("timeout", extra=extra).scan([ZONE], 10)
    report, dash = _findings_for(rows)
    assert len(report) == 1 and len(dash) == 1
    for text in (report[0]["description"], dash[0].description):
        assert "10.0.0.2" in text
        assert "were not heard" in text
        assert "gave no result" not in text
        assert "is not a clean result" in text
    assert "DNSKEY" in report[0]["recommendation"] or "nameservers" in report[0]["recommendation"]


# -- IN-05 ---------------------------------------------------------------------

def _row_with_reason(reason):
    from quirk.models import CryptoEndpoint
    return CryptoEndpoint(
        id=27650, host=ZONE, port=53, protocol="DNSSEC",
        service_detail="dnssec-not-checked", scan_error="DNSSEC checks not completed",
        scan_error_category="exception",
        dnssec_scan_json=json.dumps(
            {"not_checked": [{"check": "DS", "reason": reason}]}))


@pytest.mark.parametrize("reason", [
    "ran out of time looking for the nameservers of com",
    "no authoritative DS answer from the parent zone com (1 of 2 nameservers asked): no time left",
], ids=["ran-out-of-time", "no-time-left"])
def test_in05_recommendation_offers_the_time_budget_when_the_check_ran_out_of_time(reason):
    report, dash = _findings_for([_row_with_reason(reason)])
    for text in (report[0]["recommendation"], dash[0].remediation):
        assert "scan.timeouts.dnssec_seconds" in text


def test_in05_a_check_that_was_not_short_of_time_does_not_suggest_it():
    report, dash = _findings_for([_row_with_reason("10.0.9.1 answered SERVFAIL")])
    assert "dnssec_seconds" not in report[0]["recommendation"]
    assert "dnssec_seconds" not in dash[0].remediation


# -- CR-02 ---------------------------------------------------------------------

import time as _real_time  # noqa: E402
from datetime import datetime  # noqa: E402

import quirk.scanner.kerberos_scanner as ks  # noqa: E402
from quirk.intelligence.scope_signature import endpoint_has_family_evidence  # noqa: E402
from quirk.models import CryptoEndpoint  # noqa: E402
from quirk.scanner.target_outcome import OUTCOME_ANSWERED  # noqa: E402
from tests.test_kerberos_truth_276 import (  # noqa: E402
    CHILD, FIRST, HOST, LDAP_CHILD, LDAP_NO_NC, PH, _Chain, _FakeErr, _krb_error,
)

_KRAW = copy.deepcopy(_MINIMAL_RAW)
_KRAW["connectors"] = {"enable_kerberos": True, "kerberos_targets": [HOST]}
_UNKNOWN = ks.KerberosPrincipalUnknown("Administrator", 6, _FakeErr(6, FIRST, None))


def _krb_rows(monkeypatch, *, real_realm):
    """One scan of HOST: the first realm answers principal unknown, the host's
    rootDSE names CHILD, and CHILD answers per *real_realm* (a list of etypes or
    an exception: the KDC dropping the request)."""
    legs = _Chain(monkeypatch, kdc={FIRST: _UNKNOWN, CHILD: real_realm}, ldap=LDAP_CHILD)
    return legs.scan()[0]


def _krb_closure(tmp_path, first, second):
    return _closure(tmp_path, first, second, raw=_KRAW, family="kerberos_scanning")


def test_cr02_cut_short_realm_search_does_not_close_a_weak_etype_finding(tmp_path, monkeypatch):
    first = _krb_rows(monkeypatch, real_realm=[23, 18])
    assert any(r.service_detail.startswith("etype:23") for r in first)
    second = _krb_rows(monkeypatch, real_realm=OSError("dropped"))
    assert [r.service_detail for r in second] == ["kerberos-etypes-unavailable-principal-unknown"]
    result = _krb_closure(tmp_path, first, second)
    assert "closed" not in result, result
    assert result.get("refused_probe", 0) >= 1, result


def test_cr02_old_principal_unknown_row_without_realms_tried_is_refused_too(tmp_path, monkeypatch):
    first = _krb_rows(monkeypatch, real_realm=[23, 18])
    old = ks._principal_unknown_row(HOST, CHILD, 1, None, "Administrator",
                                    datetime(2026, 12, 1), ldap_result=dict(LDAP_CHILD))
    assert "realms_tried" not in json.loads(old.kerberos_scan_json)
    result = _krb_closure(tmp_path, first, [old])
    assert "closed" not in result, result


def test_cr02_a_row_with_etypes_still_closes_a_fixed_rc4_finding(tmp_path, monkeypatch):
    first = _krb_rows(monkeypatch, real_realm=[23, 18])
    second = _krb_rows(monkeypatch, real_realm=[18])
    result = _krb_closure(tmp_path, first, second)
    assert result.get("closed") == 1, result


def test_cr02_other_families_at_the_host_are_unaffected(tmp_path, monkeypatch):
    """A DNSSEC finding at the same host closes when fixed, while the Kerberos
    finding beside it, whose recheck proved nothing, does not."""
    raw = copy.deepcopy(_MINIMAL_RAW)
    raw["connectors"] = {"enable_kerberos": True, "kerberos_targets": [HOST],
                         "enable_dnssec": True, "dnssec_targets": [HOST]}
    k1 = _krb_rows(monkeypatch, real_realm=[23, 18])
    k2 = _krb_rows(monkeypatch, real_realm=OSError("dropped"))
    d1 = _scan([RSA], zone=HOST, parent="ad.corp.com")
    d2 = _scan("signed", zone=HOST, parent="ad.corp.com")
    db = str(tmp_path / "q.db")
    init_db(db)
    for sid, rows in (("s1", k1 + d1), ("s2", k2 + d2)):
        with get_session(db) as s:
            for r in rows:
                r.scan_run_id = sid
                s.add(r)
            s.commit()
            for r in rows:
                s.refresh(r)
            s.expunge_all()
        closure_tests.persist_remediation_snapshot(db, sid, rows, derive_report_findings(rows))
        assert persist_scope_signature(
            db, sid, config_from_dict(raw), rows,
            {"timings_sec": {"dnssec_scanning": 1.0, "kerberos_scanning": 1.0,
                             "tls_scanning": 1.0, "fingerprinting": 1.0}})
    compute_closure(db, "s2")
    with get_session(db) as s:
        closed = {r.finding_title for r in s.query(Fingerprint).filter(
            Fingerprint.scan_run_id == "s2", Fingerprint.state == "closed")}
    assert "DNSSEC: RSASHA1" in closed
    assert not any(t.startswith("Kerberos") for t in closed), closed


def test_cr02_per_row_evidence_for_the_kerberos_family_needs_etypes():
    def row(doc):
        return CryptoEndpoint(host=HOST, port=88, protocol="KERBEROS",
                              kerberos_scan_json=json.dumps(doc) if doc is not None else None)
    assert endpoint_has_family_evidence(row({"etypes": [18]}), "kerberos")
    assert not endpoint_has_family_evidence(row({"etypes": []}), "kerberos")
    assert not endpoint_has_family_evidence(row({"realm": "X", "etype_details": []}), "kerberos")
    assert not endpoint_has_family_evidence(row(None), "kerberos")
    assert not endpoint_has_family_evidence(row({"etypes": "x"}), "kerberos")
    # other families keep the old rule: any content in the evidence field
    tls = CryptoEndpoint(host=HOST, port=443, protocol="TLS", tls_capabilities_json='{"a": 1}')
    assert endpoint_has_family_evidence(tls, "tls")
    dns_row = CryptoEndpoint(host=HOST, port=53, protocol="DNSSEC", dnssec_scan_json='{"signed": false}')
    assert endpoint_has_family_evidence(dns_row, "dnssec")


# (b) the scanner row: a realm the host named and the scan could not reach

def _named_realm_rows(monkeypatch, *, via, kdc_child):
    if via == "rootdse":
        legs = _Chain(monkeypatch, kdc={FIRST: _UNKNOWN, CHILD: kdc_child}, ldap=LDAP_CHILD)
    elif via == "kdc-reply":
        legs = _Chain(monkeypatch, kdc={FIRST: _krb_error(68, FIRST, CHILD), CHILD: kdc_child},
                      ldap=LDAP_NO_NC)
    else:  # placeholder-reply
        legs = _Chain(monkeypatch, kdc={FIRST: _UNKNOWN, CHILD: kdc_child},
                      placeholder=(68, PH, CHILD), ldap=LDAP_NO_NC)
    return legs.scan()


via_source = {"rootdse": "ldap-rootdse", "kdc-reply": "kdc-reply",
              "placeholder-reply": "placeholder-reply"}


@pytest.mark.parametrize("via", ["rootdse", "kdc-reply", "placeholder-reply"])
def test_cr02_b_unreached_named_realm_is_a_counted_scan_error(monkeypatch, via):
    rows, outcomes = _named_realm_rows(monkeypatch, via=via, kdc_child=OSError("dropped"))
    [row] = rows
    assert row.scan_error and CHILD in row.scan_error and "not reached" in row.scan_error
    # a krb-error row keeps its own error first and gains the sentence
    text = (f"Kerberos realm search cut short, realm not reached: {CHILD} "
            f"(named by {via_source[via]}): no reply. Etypes were not assessed.")
    if via == "kdc-reply":
        own, _, rest = row.scan_error.partition("; ")
        assert own.strip() and "realm search" not in own and rest == text
    else:
        assert row.scan_error == text
    assert row.scan_error_category == "exception"
    doc = json.loads(row.kerberos_scan_json)
    assert [t["result"] for t in doc["realms_tried"]][-1] == "unreachable"
    assert outcomes.items[HOST][0][0] == OUTCOME_ANSWERED
    assert not any(r.service_detail.startswith("etype:") for r in rows)


def test_cr02_b_realm_not_tried_for_want_of_time_is_named_too(monkeypatch):
    class _Clock:
        offset = 0.0

        def __getattr__(self, name):
            return getattr(_real_time, name)

        def monotonic(self):
            return _real_time.monotonic() + self.offset

    clock = _Clock()
    monkeypatch.setattr(ks, "time", clock)
    legs = _Chain(monkeypatch, kdc={FIRST: _krb_error(68, FIRST, CHILD)}, ldap=LDAP_NO_NC)
    real_tcp = legs._tcp

    def slow(host, realm, *a, **kw):
        clock.offset += 1000.0     # the first probe used the whole target budget
        return real_tcp(host, realm, *a, **kw)

    monkeypatch.setattr(ks, "_probe_kdc", slow)
    rows, _ = legs.scan()
    [row] = rows
    doc = json.loads(row.kerberos_scan_json)
    assert any(t["result"] == "not-tried-deadline" and t["realm"] == CHILD
               for t in doc["realms_tried"])
    assert row.scan_error and CHILD in row.scan_error
    assert "time" in row.scan_error


@pytest.mark.parametrize("name,legs_kw", [
    ("principal unknown alone", dict(kdc={FIRST: _UNKNOWN}, ldap=LDAP_NO_NC)),
    ("silent LDAP port, no realm named", dict(kdc={FIRST: _UNKNOWN}, ldap=LDAP_NO_NC,
                                              placeholder=None)),
    ("parent-domain guess unreachable", dict(kdc={FIRST: _UNKNOWN, CHILD: OSError("x")},
                                             ldap=LDAP_NO_NC)),
], ids=["principal-unknown-alone", "silent-ldap-no-realm", "guess-unreachable"])
def test_cr02_b_phase_230_d25_stands_when_no_named_realm_was_lost(monkeypatch, name, legs_kw):
    rows, _ = _Chain(monkeypatch, **legs_kw).scan()
    assert [r.scan_error for r in rows] == [None], name
    assert rows[0].service_detail == "kerberos-etypes-unavailable-principal-unknown"


# -- WR-01 ---------------------------------------------------------------------

import socket  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402

import dns.flags  # noqa: E402
import dns.message  # noqa: E402
import dns.nameserver  # noqa: E402
import dns.query  # noqa: E402
import dns.rdatatype  # noqa: E402

from quirk.scanner import dnssec_scanner as _ds  # noqa: E402


class _LoopbackDns:
    """Two loopback UDP DNS servers: one never answers, one answers NS and A."""

    def __init__(self):
        self.dead = self._sock()
        self.good = self._sock()
        self.stop = False
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    @staticmethod
    def _sock():
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("127.0.0.1", 0))
        s.settimeout(0.2)
        return s

    def _serve(self):
        while not self.stop:
            try:
                data, addr = self.good.recvfrom(4096)
            except OSError:
                continue
            query = dns.message.from_wire(data)
            q = query.question[0]
            reply = dns.message.make_response(query)
            reply.flags |= dns.flags.RA
            text = dns.rdatatype.to_text(q.rdtype)
            name = q.name.to_text()
            if text == "NS" and name in ("example.com.", "com."):
                reply.answer.append(dns.rrset.from_text(
                    q.name, 60, "IN", "NS", "ns1." + name, "ns2." + name))
            if text == "A":
                reply.answer.append(dns.rrset.from_text(
                    q.name, 60, "IN", "A", "192.0.2.1" if "example" in name else "192.0.2.9"))
            self.good.sendto(reply.to_wire(), addr)

    def close(self):
        self.stop = True
        self.thread.join(2)
        self.dead.close()
        self.good.close()


def _authoritative(request, where, port=53, timeout=None, **kw):
    reply = dns.message.make_response(request)
    reply.flags |= dns.flags.AA
    q = request.question[0]
    if q.rdtype == dns.rdatatype.DNSKEY:
        reply.answer.append(dns.rrset.from_text(q.name, 60, "IN", "DNSKEY", DNSKEY_A))
    return reply, False


def _scan_through_loopback(servers, timeout):
    class _Outcomes:
        def __init__(self):
            self.items = {}

        def record(self, key, kind, detail="", **kw):
            self.items[key] = (kind, detail)

    def read_resolv_conf(self, f=None):
        self.nameservers = [dns.nameserver.Do53Nameserver("127.0.0.1", s.getsockname()[1])
                            for s in servers]
        self.timeout = 2.0

    outcomes = _Outcomes()
    start = time.monotonic()
    with patch.object(dns.resolver.Resolver, "read_resolv_conf", read_resolv_conf), \
            patch.object(dns.query, "udp_with_fallback", _authoritative):
        rows = _ds.scan_dnssec_targets(["example.com"], timeout=timeout, outcomes=outcomes)
    return rows, outcomes.items, time.monotonic() - start


def test_wr01_dead_first_resolver_still_reaches_the_second_at_the_default_timeout():
    loop = _LoopbackDns()
    try:
        rows, outcomes, took = _scan_through_loopback([loop.dead, loop.good], timeout=10)
    finally:
        loop.close()
    assert outcomes["example.com"][0] == "answered", outcomes
    assert {r.service_detail for r in rows} >= {"dnskey:tag=%d:role=KSK" % _tag(DNSKEY_A)}
    assert took < 6.0, took


def test_wr01_healthy_first_resolver_is_not_slower():
    loop = _LoopbackDns()
    try:
        rows, outcomes, took = _scan_through_loopback([loop.good, loop.dead], timeout=10)
    finally:
        loop.close()
    assert outcomes["example.com"][0] == "answered", outcomes
    assert rows
    assert took < 1.0, took


def test_wr01_total_bound_still_holds_when_every_resolver_is_dead():
    loop = _LoopbackDns()
    try:
        rows, outcomes, took = _scan_through_loopback([loop.dead, loop.dead], timeout=4)
    finally:
        loop.close()
    assert rows == []
    assert outcomes["example.com"][0] == "unreachable", outcomes
    assert took < 4 + 1.0, took


# -- WR-02 ---------------------------------------------------------------------

def _partial_ds_rows(second):
    return _scan(second)


def _ds_mismatch(rows):
    rep = [f for f in derive_report_findings(rows) if f["title"] == "DNSSEC: DS MISMATCH"]
    dash = [f for f in derive_dashboard_finding_items(rows) if f.title == "DNSSEC: DS MISMATCH"]
    assert len(rep) == 1 and len(dash) == 1
    return rep[0], dash[0]


@pytest.mark.parametrize("second", [[RSA], "empty"], ids=["other-key", "unsigned"])
def test_wr02_partial_ds_mismatch_has_its_own_text_and_advice(second):
    rep, dash = _ds_mismatch(_partial_ds_rows(second))
    assert rep["severity"] == dash.severity == "HIGH"
    assert rep["description"] == dash.description
    assert rep["recommendation"] == dash.remediation
    assert rep["description"].startswith(
        "Some of this zone's nameservers break the DNSSEC chain of trust. ")
    assert "does not match any DNSKEY" not in rep["description"]
    assert "10.0.0.2" in rep["description"] and "10.0.0.1" not in rep["description"]
    rec = rep["recommendation"]
    assert rec == (
        "Bring 10.0.0.2 in line with the zone's current signed copy, so that it serves the "
        "same DNSKEY records as the nameservers the DS records match. Leave the DS records "
        "unchanged unless a key rollover is in progress or the zone is signed by more than "
        "one DNS provider, where each provider's key needs its own DS record.")
    assert "Leave the DS records unchanged unless a key rollover is in progress" in rec
    assert "Verify DS records match" not in rec


def test_wr02_every_server_failing_keeps_the_base_text_and_advice():
    world = _zone_world([RSA], extra={("10.0.0.1", "DNSKEY"): [RSA]})
    rep, dash = _ds_mismatch(world.scan([ZONE], 10))
    assert rep["description"] == (
        "DS record key tag does not match any DNSKEY — broken chain of trust")
    assert rep["recommendation"] == "Verify DS records match published DNSKEYs."
    assert dash.remediation == rep["recommendation"]


def test_wr02_an_old_row_without_the_server_lists_keeps_the_base_text():
    row = CryptoEndpoint(id=27652, host=ZONE, port=53, protocol="DNSSEC",
                         cert_pubkey_alg="DS-MISMATCH", service_detail="ds-chain-broken",
                         dnssec_scan_json=json.dumps({"chain_valid": False}))
    rep, _dash = _ds_mismatch([row])
    assert rep["description"].endswith("broken chain of trust")
    assert rep["recommendation"] == "Verify DS records match published DNSKEYs."


# -- WR-03 ---------------------------------------------------------------------

from types import SimpleNamespace as _NS  # noqa: E402

import quirk.scanner.adcs_scanner as _adcs  # noqa: E402
from quirk.engine.findings_evaluator import scan_error_findings  # noqa: E402

_TPL_ENTRY = {"type": "searchResEntry", "raw_attributes": {
    "cn": [b"T1"], "msPKI-Certificate-Name-Flag": [b"1"],
    "pKIExtendedKeyUsage": [b"1.3.6.1.5.5.7.3.2"]}}
_CA_ENTRY = {"type": "searchResEntry", "raw_attributes": {"cn": [b"CA1"]}}


def _fail_after(entries):
    def gen():
        for entry in entries:
            yield entry
        raise OSError("connection reset")
    return gen()


def _adcs_scan(ca, tpl, result=0):
    searches = iter([ca, tpl])
    conn = _NS(server=_NS(schema=None),
               result={"result": result, "description": "x", "message": ""},
               extend=_NS(standard=_NS(paged_search=lambda **k: next(searches))),
               unbind=lambda: None)
    with patch.object(_adcs, "_bind_and_query",
                      lambda *a, **k: (conn, "CN=Configuration,DC=x")):
        return _adcs.scan_adcs_targets(["dc.x"])


def _lost_rows(rows, area):
    return [r for r in rows if r.scan_error and
            json.loads(r.adcs_scan_json or "{}").get("not_assessed") == area]


def _lost_text(row):
    rep = [f for f in scan_error_findings(row) if f["title"] == "AD CS checks not completed"]
    dash = [f for f in derive_dashboard_finding_items([row])
            if f.title == "AD CS checks not completed"]
    assert len(rep) == 1 and len(dash) == 1
    assert rep[0]["description"] == dash[0].description
    return rep[0]["description"]


@pytest.mark.parametrize("area,build", [
    ("template-enumeration", lambda: _adcs_scan([], _fail_after([_TPL_ENTRY]))),
    ("ca-enumeration", lambda: _adcs_scan(_fail_after([_CA_ENTRY]), [])),
])
def test_wr03_a_search_that_fails_after_entries_says_may_be_incomplete(area, build):
    rows = build()
    [lost] = _lost_rows(rows, area)
    assert json.loads(lost.adcs_scan_json)["entries_read"] == 1
    text = _lost_text(lost)
    assert "may be incomplete" in text
    assert "Entries the directory returned before it stopped were assessed" in text
    assert "were not run" not in text


@pytest.mark.parametrize("area,build", [
    ("template-enumeration", lambda: _adcs_scan([], _fail_after([]))),
    ("ca-enumeration", lambda: _adcs_scan(_fail_after([]), [])),
])
def test_wr03_a_search_that_fails_before_any_entry_says_not_run(area, build):
    [lost] = _lost_rows(build(), area)
    assert json.loads(lost.adcs_scan_json)["entries_read"] == 0
    text = _lost_text(lost)
    assert "were not run" in text and "may be incomplete" not in text


def test_wr03_result_code_after_entries_counts_them_and_says_may_be_incomplete():
    rows = _adcs_scan([_CA_ENTRY], [_TPL_ENTRY], result=11)
    [lost] = _lost_rows(rows, "template-enumeration")
    data = json.loads(lost.adcs_scan_json)
    assert data["entries_read"] == 1 and data["result_code"] == 11
    assert "may be incomplete" in _lost_text(lost)


def test_wr03_result_code_with_no_entry_says_the_checks_were_not_run():
    """276 D-44: the stored count proves nothing was assessed."""
    rows = _adcs_scan([], [], result=50)
    [lost] = _lost_rows(rows, "template-enumeration")
    assert json.loads(lost.adcs_scan_json)["entries_read"] == 0
    text = _lost_text(lost)
    assert "LDAP result 50" in text and "were not run" in text
    assert "may be incomplete" not in text and "were assessed" not in text


def test_wr03_old_rows_without_the_count_keep_their_text():
    def old(extra):
        return CryptoEndpoint(
            id=27653, host="dc.x", port=389, protocol="ADCS",
            service_detail="adcs-unreachable|base=CN=Certificate Templates,CN=Public Key Services",
            scan_error="LDAP failure", scan_error_category="exception",
            adcs_scan_json=json.dumps({"not_assessed": "template-enumeration", **extra}))
    with_code = _lost_text(old({"result_code": 11}))
    assert "may be incomplete" in with_code
    assert "Entries the directory returned before it stopped were assessed" in with_code
    without = _lost_text(old({}))
    assert "were not run" in without and "may be incomplete" not in without


# -- IN-01, IN-02 --------------------------------------------------------------

@pytest.mark.parametrize("name", ["EVIL.COM\n", "EVIL.COM\n\n", "EVIL\n.COM", "\nEVIL.COM"])
def test_in01_a_realm_with_a_newline_is_not_valid(name):
    assert ks.realm_is_valid(name) is False
    assert ks._normalise_realm(name) is None
    assert ks.adopt_realm_from_krb_error(68, name, None, "CORP.COM") is None


def test_in01_valid_realms_are_still_accepted():
    for name in ("EVIL.COM", "ad.corp.com", "CORP.COM.", "A_B-1.LOCAL"):
        assert ks.realm_is_valid(name) is True


def test_in02_a_no_preauth_answer_to_the_guess_is_not_recorded_as_etypes(monkeypatch):
    legs = _Chain(monkeypatch, kdc={FIRST: _UNKNOWN, CHILD: []}, ldap=LDAP_NO_NC)
    rows, _ = legs.scan()
    doc = json.loads(rows[0].kerberos_scan_json)
    assert [(t["realm"], t["source"], t["result"]) for t in doc["realms_tried"]] == [
        (FIRST, "last-two-labels", "principal_unknown"),
        (CHILD, "parent-domain-guess", "no_preauth"),
    ]
    assert doc["realm"] == FIRST


# -- IN-03 ---------------------------------------------------------------------

def test_in03_every_private_function_in_the_dnssec_scanner_is_used():
    import ast
    import re
    from pathlib import Path

    root = Path(_ds.__file__).resolve().parents[2]
    text = Path(_ds.__file__).read_text(encoding="utf-8")
    names = [n.name for n in ast.walk(ast.parse(text))
             if isinstance(n, ast.FunctionDef) and n.name.startswith("_")
             and not n.name.startswith("__")]
    users = [p.read_text(encoding="utf-8", errors="ignore")
             for p in (root / "tests").rglob("*.py") if p.name != Path(__file__).name]
    corpus = "\n".join([text] + [t for t in users if "dnssec_scanner" in t])
    unused = [n for n in names if len(re.findall(rf"\b{n}\b", corpus)) < 2]
    assert unused == []


# -- IN-04 ---------------------------------------------------------------------

@pytest.mark.parametrize("cause", [["x"], {"a": 1}, 5, None])
def test_in04_a_non_string_cause_in_stored_adcs_json_does_not_raise(cause):
    row = CryptoEndpoint(
        id=27654, host="dc.x", port=389, protocol="ADCS",
        service_detail="ca|cn=CA1|not-assessed", scan_error="CA certificate not assessed",
        scan_error_category="exception",
        adcs_scan_json=json.dumps({"not_assessed": "ca-certificate", "ca_cn": "CA1",
                                   "cause": cause}))
    text = _lost_text(row)
    assert "CA1" in text and "could not be read" in text
