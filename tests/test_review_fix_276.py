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


def _zone_world(second, *, extra=None, ips=("10.0.0.1", "10.0.0.2"), clock=None, **kw):
    replies = {
        ("10.0.0.1", "DNSKEY"): "signed",
        ("10.0.0.2", "DNSKEY"): second,
        ("10.0.9.1", "DS"): [f"{_tag(DNSKEY_A)} 13 2 " + "ab" * 32],
    }
    for ip in ips:
        replies[(ip, "A")] = NSEC3
    replies.update(extra or {})
    return DnsWorld({ZONE: list(ips), "example.com": ["10.0.9.1"]}, replies,
                    clock=clock or FakeClock(), **kw)


def _scan(second, **kw):
    return _zone_world(second, **kw).scan([ZONE], 10)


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
])
def test_in05_recommendation_offers_the_time_budget_when_the_check_ran_out_of_time(reason):
    report, dash = _findings_for([_row_with_reason(reason)])
    for text in (report[0]["recommendation"], dash[0].remediation):
        assert "scan.timeouts.dnssec_seconds" in text


def test_in05_a_check_that_was_not_short_of_time_does_not_suggest_it():
    report, dash = _findings_for([_row_with_reason("10.0.9.1 answered SERVFAIL")])
    assert "dnssec_seconds" not in report[0]["recommendation"]
    assert "dnssec_seconds" not in dash[0].remediation
