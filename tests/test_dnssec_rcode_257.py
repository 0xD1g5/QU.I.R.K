"""Phase 257 SCORE-25 (D-10, D-34, D-35): DNSKEY rcode gate.

Only a DNSKEY response with rcode NOERROR and no DNSKEY rrset is an unsigned
zone. Any other rcode (SERVFAIL, REFUSED, NXDOMAIN, NOTAUTH, ...) is an
unanswered target: with an outcome sink it records
``OUTCOME_UNEXPECTED_RESPONSE`` naming the rcode, and in every case it
returns no row. A DNSKEY query that gets no answer at all (``None``) never
reaches the unsigned branch either, with or without a sink.

The DNS traffic is faked at ``dns.query.udp_with_fallback`` with real
dnspython response messages (``dns.message.make_response`` + ``set_rcode``),
so ``response.rcode()`` is the parsed field the scanner reads in production,
not an auto-vivified mock (RESEARCH F7).
"""
import base64
from unittest.mock import MagicMock, patch

import dns.exception
import dns.flags
import dns.message
import dns.rcode
import dns.rdatatype
import dns.rrset
import pytest

from quirk.scanner.dnssec_scanner import scan_dnssec_targets
from quirk.scanner.target_outcome import (
    OUTCOME_ANSWERED,
    OUTCOME_UNEXPECTED_RESPONSE,
    OUTCOME_UNREACHABLE,
    TargetOutcomes,
)

NS_IP = "10.0.0.1"
_P256_KEY = base64.b64encode(bytes(range(64))).decode()

NON_NOERROR = [
    pytest.param(dns.rcode.SERVFAIL, "SERVFAIL", id="SERVFAIL"),
    pytest.param(dns.rcode.REFUSED, "REFUSED", id="REFUSED"),
    pytest.param(dns.rcode.NXDOMAIN, "NXDOMAIN", id="NXDOMAIN"),
    pytest.param(dns.rcode.NOTAUTH, "NOTAUTH", id="NOTAUTH"),
]


def _ns_resolve(qname, rdtype, **kwargs):
    """System-resolver fake: every zone has one NS that resolves to NS_IP."""
    if rdtype == "NS":
        ns = MagicMock()
        ns.target = MagicMock()
        ns.target.__str__ = MagicMock(return_value="ns1.example.")
        ans = MagicMock()
        ans.__iter__ = MagicMock(return_value=iter([ns]))
        return ans
    a = MagicMock()
    a.address = NS_IP
    ans = MagicMock()
    ans.__iter__ = MagicMock(return_value=iter([a]))
    return ans


def _fake_udp(dnskey_by_zone):
    """Build a udp_with_fallback fake.

    *dnskey_by_zone* maps a zone name to one of:
      - ``("empty", rcode)``: a response with that rcode and no answer, AA set
        (an authoritative server's answer; 257 review WR-03)
      - ``("empty-noaa", rcode)``: the same with AA clear (a referral, a lame
        or recursive server)
      - ``("signed", None)``: NOERROR carrying one alg-13 DNSKEY rrset
      - ``("timeout", None)``: no answer at all (the scanner sees ``None``)
    Every non-DNSKEY query (DS at the parent, the NSEC probe) gets NOERROR-empty.
    """
    def fake(request, where, port=53, timeout=None, **kw):
        q = request.question[0]
        resp = dns.message.make_response(request)
        if q.rdtype != dns.rdatatype.DNSKEY:
            return resp, False
        zone = q.name.to_text(omit_final_dot=True)
        shape, rc = dnskey_by_zone[zone]
        if shape == "timeout":
            raise dns.exception.Timeout()
        if shape == "signed":
            resp.answer.append(dns.rrset.from_text(
                q.name, 300, "IN", "DNSKEY", f"257 3 13 {_P256_KEY}"))
            return resp, False
        if shape == "empty":
            resp.flags |= dns.flags.AA
        resp.set_rcode(rc)
        return resp, False
    return fake


def _scan(dnskey_by_zone, zones, outcomes=None, resolver=None):
    with patch("quirk.scanner.dnssec_scanner.dns.resolver.resolve", side_effect=_ns_resolve), \
         patch("quirk.scanner.dnssec_scanner.dns.query.udp_with_fallback",
               side_effect=_fake_udp(dnskey_by_zone)), \
         patch("quirk.scanner.dnssec_scanner.DNSPYTHON_AVAILABLE", True):
        return scan_dnssec_targets(zones, timeout=5, outcomes=outcomes, resolver=resolver)


def _kinds(sink, zone):
    return [k for k, _d, _e in sink.items.get(zone, [])]


# ---------------------------------------------------------------------------
# Non-NOERROR rcodes: never an unsigned zone
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("rc, text", NON_NOERROR)
def test_non_noerror_with_outcomes_is_unexpected_response_no_row(rc, text):
    sink = TargetOutcomes(["zone.example"])
    rows = _scan({"zone.example": ("empty", rc)}, ["zone.example"], outcomes=sink)
    assert rows == []
    assert sink.items["zone.example"] == [(
        OUTCOME_UNEXPECTED_RESPONSE,
        f"authoritative nameserver {NS_IP} answered {text} to the DNSKEY query",
        False,
    )]


@pytest.mark.parametrize("rc, text", NON_NOERROR)
def test_non_noerror_without_outcomes_returns_no_row(rc, text):
    assert _scan({"zone.example": ("empty", rc)}, ["zone.example"]) == []


# ---------------------------------------------------------------------------
# NOERROR: the only answers that produce rows
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("with_sink", [True, False], ids=["outcomes", "no-outcomes"])
def test_noerror_empty_is_the_only_unsigned_zone(with_sink):
    sink = TargetOutcomes(["zone.example"]) if with_sink else None
    rows = _scan({"zone.example": ("empty", dns.rcode.NOERROR)}, ["zone.example"], outcomes=sink)
    assert len(rows) == 1
    assert rows[0].cert_pubkey_alg == "NONE"
    assert rows[0].service_detail == "unsigned-zone"
    if with_sink:
        assert _kinds(sink, "zone.example") == [OUTCOME_ANSWERED]


@pytest.mark.parametrize("with_sink", [True, False], ids=["outcomes", "no-outcomes"])
def test_noerror_with_dnskey_is_signed(with_sink):
    sink = TargetOutcomes(["zone.example"]) if with_sink else None
    rows = _scan({"zone.example": ("signed", None)}, ["zone.example"], outcomes=sink)
    assert rows, "a signed zone yields its DNSKEY rows"
    assert all(r.service_detail != "unsigned-zone" for r in rows)
    assert all(r.cert_pubkey_alg != "NONE" for r in rows)
    assert any(r.cert_pubkey_alg == "ECDSAP256SHA256" for r in rows)
    if with_sink:
        assert _kinds(sink, "zone.example") == [OUTCOME_ANSWERED]


# ---------------------------------------------------------------------------
# No answer at all (None)
# ---------------------------------------------------------------------------

def test_no_answer_with_outcomes_is_unreachable_no_row():
    sink = TargetOutcomes(["zone.example"])
    rows = _scan({"zone.example": ("timeout", None)}, ["zone.example"], outcomes=sink)
    assert rows == []
    assert _kinds(sink, "zone.example") == [OUTCOME_UNREACHABLE]


def test_no_answer_without_outcomes_returns_no_row():
    """D-10: with no sink, a None DNSKEY response used to reach the unsigned branch."""
    assert _scan({"zone.example": ("timeout", None)}, ["zone.example"]) == []


# ---------------------------------------------------------------------------
# Downstream: no "DNSSEC: NONE" finding on either surface
# ---------------------------------------------------------------------------

def _derivers():
    from quirk.engine.findings_evaluator import derive_report_findings
    from quirk.dashboard.api.routes.scan import derive_dashboard_scoring_findings
    return [derive_report_findings, derive_dashboard_scoring_findings]


def test_servfail_zone_yields_no_dnssec_none_finding_on_either_surface():
    """A SERVFAIL zone beside an answered unsigned sibling: only the sibling is NONE.

    The SERVFAIL zone becomes run_scan's per-target ERROR row (category
    target_unanswered); that row's finding is the generic scan-error finding,
    not a DNSSEC finding.
    """
    import run_scan

    zones = ["bad.example", "good.example"]
    sink = TargetOutcomes(zones)
    rows = _scan(
        {"bad.example": ("empty", dns.rcode.SERVFAIL),
         "good.example": ("empty", dns.rcode.NOERROR)},
        zones, outcomes=sink,
    )
    assert [r.host for r in rows] == ["good.example"]
    failures = [o for o in sink.resolved() if o.kind != OUTCOME_ANSWERED]
    assert [o.target for o in failures] == ["bad.example"]
    error_rows = [run_scan._per_target_error_row("dnssec_scanner", o) for o in failures]
    assert error_rows[0].scan_error_category == "target_unanswered"
    assert "answered SERVFAIL" in error_rows[0].scan_error

    for derive in _derivers():
        findings = derive(rows + error_rows)
        none_hosts = [f.get("host") for f in findings if f.get("title") == "DNSSEC: NONE"]
        assert none_hosts == ["good.example"], (derive.__name__, findings)
        bad = [f for f in findings if f.get("host") == "bad.example"]
        assert bad, (derive.__name__, findings)
        assert all(not str(f.get("title", "")).startswith("DNSSEC") for f in bad), bad


def test_servfail_only_zone_yields_no_findings_without_outcomes():
    rows = _scan({"zone.example": ("empty", dns.rcode.SERVFAIL)}, ["zone.example"])
    for derive in _derivers():
        assert not [f for f in derive(rows) if f.get("title") == "DNSSEC: NONE"]


# ---------------------------------------------------------------------------
# 257 review WR-03: NOERROR-empty without AA
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("with_sink", [True, False], ids=["outcomes", "no-outcomes"])
def test_direct_noerror_empty_without_aa_is_not_unsigned(with_sink):
    """Direct path (no dnssec_resolver): the DNSKEY query went to the zone's own
    nameserver, so NOERROR + no DNSKEY + AA clear is a referral or a lame
    server. It is an unanswered target and yields no row."""
    sink = TargetOutcomes(["zone.example"]) if with_sink else None
    rows = _scan({"zone.example": ("empty-noaa", dns.rcode.NOERROR)},
                 ["zone.example"], outcomes=sink)
    assert rows == []
    if with_sink:
        assert sink.items["zone.example"] == [(
            OUTCOME_UNEXPECTED_RESPONSE,
            f"nameserver {NS_IP} answered the DNSKEY query non-authoritatively "
            "(NOERROR, no DNSKEY, AA flag clear)",
            False,
        )]


@pytest.mark.parametrize("with_sink", [True, False], ids=["outcomes", "no-outcomes"])
def test_configured_resolver_noerror_empty_without_aa_is_still_unsigned(with_sink):
    """Resolver path (connectors.dnssec_resolver set, e.g. a recursive 8.8.8.8):
    recursive answers never carry AA, so AA is not required there, or every
    genuinely unsigned zone would disappear."""
    sink = TargetOutcomes(["zone.example"]) if with_sink else None
    rows = _scan({"zone.example": ("empty-noaa", dns.rcode.NOERROR)},
                 ["zone.example"], outcomes=sink, resolver="192.0.2.53:53")
    assert len(rows) == 1
    assert rows[0].cert_pubkey_alg == "NONE"
    assert rows[0].service_detail == "unsigned-zone"
    if with_sink:
        assert _kinds(sink, "zone.example") == [OUTCOME_ANSWERED]


def test_direct_signed_answer_without_aa_still_yields_dnskey_rows():
    """The AA gate only guards the unsigned conclusion; DNSKEY data present in
    the answer is parsed as before."""
    rows = _scan({"zone.example": ("signed", None)}, ["zone.example"])
    assert any(r.cert_pubkey_alg == "ECDSAP256SHA256" for r in rows)
