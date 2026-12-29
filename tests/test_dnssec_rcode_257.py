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
      - ``("signed", None)``: NOERROR carrying one alg-13 DNSKEY rrset, AA set
      - ``("timeout", None)``: no answer at all (the scanner sees ``None``)
    Every non-DNSKEY query (DS at the parent, the NSEC probe) gets NOERROR-empty.
    """
    def fake(request, where, port=53, timeout=None, **kw):
        q = request.question[0]
        resp = dns.message.make_response(request)
        if q.rdtype != dns.rdatatype.DNSKEY:
            resp.flags |= dns.flags.AA  # 276: a real authoritative server sets AA
            return resp, False
        zone = q.name.to_text(omit_final_dot=True)
        shape, rc = dnskey_by_zone[zone]
        if shape == "timeout":
            raise dns.exception.Timeout()
        if shape == "signed":
            resp.answer.append(dns.rrset.from_text(
                q.name, 300, "IN", "DNSKEY", f"257 3 13 {_P256_KEY}"))
            resp.flags |= dns.flags.AA  # an authoritative answer (R2-WR-02)
            return resp, False
        if shape == "empty":
            resp.flags |= dns.flags.AA
        resp.set_rcode(rc)
        return resp, False
    return fake


def _scan(dnskey_by_zone, zones, outcomes=None, resolver=None):
    with patch("quirk.scanner.dnssec_scanner.dns.resolver.Resolver.resolve", side_effect=_ns_resolve), \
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
# 257 review WR-03 / R2-WR-01 / R2-WR-02: authoritative answers, per nameserver
# ---------------------------------------------------------------------------

RESOLVER_IP = "192.0.2.53"


def _answer(request, shape):
    """A real dnspython reply to a DNSKEY *request* in one of these shapes:
    ``unsigned`` (NOERROR, empty, AA), ``signed`` (NOERROR, DNSKEY, AA),
    ``lame`` (NOERROR, empty, AA clear), ``lame-signed`` (DNSKEY, AA clear),
    ``servfail`` (AA clear)."""
    q = request.question[0]
    resp = dns.message.make_response(request)
    if shape in ("signed", "lame-signed"):
        resp.answer.append(dns.rrset.from_text(
            q.name, 300, "IN", "DNSKEY", f"257 3 13 {_P256_KEY}"))
    if shape in ("unsigned", "signed"):
        resp.flags |= dns.flags.AA
    if shape == "servfail":
        resp.set_rcode(dns.rcode.SERVFAIL)
    return resp


def _scan_multi(shapes_by_ip, zones=("zone.example",), outcomes=None, resolver=None,
                ns_ips_via_resolver=None, ns_rcode=None, udp=None, scan_timeout=5):
    """Scan with one NS per entry of *shapes_by_ip* (dict order = NS order).

    Direct path: the system resolver returns those NS addresses. With
    *resolver*, the resolver answers the NS query with names that resolve to
    *ns_ips_via_resolver*: one NS name per entry; a ``None`` entry is an NS
    name with no A record (glueless). An empty list is an NS answer with no NS
    records at all (NODATA, or *ns_rcode* such as NXDOMAIN): not a zone apex.
    *udp* optionally replaces the DNSKEY leg of the fake (``udp(request,
    where, timeout)``) for timing tests.
    """
    ips = list(shapes_by_ip)

    def ns_resolve(qname, rdtype, **kwargs):
        if rdtype == "NS":
            recs = []
            for n in range(len(ips)):
                rec = MagicMock()
                rec.target = f"ns{n}.example."
                recs.append(rec)
            ans = MagicMock()
            ans.__iter__ = MagicMock(return_value=iter(recs))
            return ans
        a = MagicMock()
        a.address = ips[int(str(qname)[2:].split(".")[0])]
        ans = MagicMock()
        ans.__iter__ = MagicMock(return_value=iter([a]))
        return ans

    via = ns_ips_via_resolver if ns_ips_via_resolver is not None else ips

    def fake(request, where, port=53, timeout=None, **kw):
        q = request.question[0]
        resp = dns.message.make_response(request)
        resp.flags |= dns.flags.AA  # 276: real authoritative servers set AA on every reply
        if q.rdtype == dns.rdatatype.NS and where == RESOLVER_IP:
            if ns_rcode is not None:
                resp.set_rcode(ns_rcode)
            for n in range(len(via)):
                resp.answer.append(dns.rrset.from_text(
                    q.name, 300, "IN", "NS", f"ns{n}.example."))
            return resp, False
        if q.rdtype == dns.rdatatype.A and where == RESOLVER_IP:
            n = int(q.name.to_text()[2:].split(".")[0])
            if via[n] is not None:
                resp.answer.append(dns.rrset.from_text(q.name, 300, "IN", "A", via[n]))
            return resp, False
        if q.rdtype != dns.rdatatype.DNSKEY:
            return resp, False
        if udp is not None:
            return udp(request, where, timeout), False
        shape = shapes_by_ip[where]
        if shape == "timeout":
            raise dns.exception.Timeout()
        return _answer(request, shape), False

    with patch("quirk.scanner.dnssec_scanner.dns.resolver.Resolver.resolve", side_effect=ns_resolve), \
         patch("quirk.scanner.dnssec_scanner.dns.query.udp_with_fallback", side_effect=fake), \
         patch("quirk.scanner.dnssec_scanner.DNSPYTHON_AVAILABLE", True):
        return scan_dnssec_targets(
            list(zones), timeout=scan_timeout, outcomes=outcomes,
            resolver=f"{resolver}:53" if resolver else None,
        )


def _verdict(rows):
    if not rows:
        return "none"
    if any(r.service_detail == "unsigned-zone" for r in rows):
        return "unsigned"
    assert any(r.cert_pubkey_alg == "ECDSAP256SHA256" for r in rows)
    return "signed"


@pytest.mark.parametrize("with_sink", [True, False], ids=["outcomes", "no-outcomes"])
def test_direct_noerror_empty_without_aa_is_not_unsigned(with_sink):
    """Direct path (no dnssec_resolver): NOERROR + no DNSKEY + AA clear from the
    zone's own nameserver is a referral or a lame server, not an unsigned zone."""
    sink = TargetOutcomes(["zone.example"]) if with_sink else None
    rows = _scan({"zone.example": ("empty-noaa", dns.rcode.NOERROR)},
                 ["zone.example"], outcomes=sink)
    assert rows == []
    if with_sink:
        assert sink.items["zone.example"] == [(
            OUTCOME_UNEXPECTED_RESPONSE,
            f"nameserver {NS_IP} answered the DNSKEY query non-authoritatively "
            "(NOERROR, AA flag clear)",
            False,
        )]


@pytest.mark.parametrize("with_sink", [True, False], ids=["outcomes", "no-outcomes"])
def test_resolver_configured_query_to_zone_ns_still_needs_aa(with_sink):
    """R2-WR-01: with dnssec_resolver set, the resolver only locates the
    nameservers; the DNSKEY query goes to the zone's NS (10.0.0.9 here), which
    must answer authoritatively. A lame NS gives no unsigned row."""
    sink = TargetOutcomes(["zone.example"]) if with_sink else None
    rows = _scan_multi({"10.0.0.9": "lame"}, outcomes=sink, resolver=RESOLVER_IP)
    assert rows == []
    if with_sink:
        assert _kinds(sink, "zone.example") == [OUTCOME_UNEXPECTED_RESPONSE]


@pytest.mark.parametrize("with_sink", [True, False], ids=["outcomes", "no-outcomes"])
def test_resolver_glueless_ns_fallback_noerror_empty_without_aa_is_unsigned(with_sink):
    """R2-WR-01 / R3-WR-01 (A-04): the zone has NS records, but no NS name
    resolves to an address (glueless, as in the lab bind9), so the DNSKEY
    query goes to the configured resolver itself. That answer is
    resolver-trusting: AA is not required (a recursive resolver never sets it)."""
    sink = TargetOutcomes(["zone.example"]) if with_sink else None
    rows = _scan_multi({RESOLVER_IP: "lame"}, outcomes=sink, resolver=RESOLVER_IP,
                       ns_ips_via_resolver=[None])
    assert _verdict(rows) == "unsigned"
    if with_sink:
        assert _kinds(sink, "zone.example") == [OUTCOME_ANSWERED]


@pytest.mark.parametrize("ns_rcode, detail", [
    pytest.param(None, "no-ns-answer", id="nodata"),
    pytest.param(dns.rcode.NXDOMAIN, "nxdomain", id="nxdomain"),
])
def test_resolver_no_ns_records_is_not_a_zone(ns_rcode, detail):
    """R3-WR-01 (A-04): a name with no NS records (www.example.com under its
    parent) is not a zone apex. The resolver path must not fall back to the
    resolver with the AA waiver (a recursive resolver answers NOERROR-empty,
    AA clear, for any non-apex name): no row, one outcome, the same shape as
    the direct path (D-03: answered / no-ns-answer or nxdomain)."""
    sink = TargetOutcomes(["www.example"])
    rows = _scan_multi({RESOLVER_IP: "lame"}, zones=("www.example",), outcomes=sink,
                       resolver=RESOLVER_IP, ns_ips_via_resolver=[], ns_rcode=ns_rcode)
    assert rows == []
    assert sink.items["www.example"] == [(OUTCOME_ANSWERED, detail, False)]
    assert _scan_multi({RESOLVER_IP: "lame"}, zones=("www.example",),
                       resolver=RESOLVER_IP, ns_ips_via_resolver=[],
                       ns_rcode=ns_rcode) == []


@pytest.mark.parametrize("ns_rcode, rcode_text", [
    pytest.param(dns.rcode.SERVFAIL, "SERVFAIL", id="servfail"),
    pytest.param(dns.rcode.REFUSED, "REFUSED", id="refused"),
])
def test_resolver_ns_query_error_rcode_is_an_unanswered_target(ns_rcode, rcode_text):
    """LEDGER 261208-dnssec-resolver-servfail-ns-silently-answered (257
    HUMAN-UAT items 3 and 5): a SERVFAIL or REFUSED reply to the NS query is
    not a statement that the name has no NS records. It is recorded as an
    unexpected response (D-35's unanswered-target shape), like the direct
    path, and never falls back to the resolver (R3-WR-01): no row."""
    sink = TargetOutcomes(["zone.example"])
    rows = _scan_multi({RESOLVER_IP: "lame"}, outcomes=sink, resolver=RESOLVER_IP,
                       ns_ips_via_resolver=[], ns_rcode=ns_rcode)
    assert rows == []
    [(kind, detail, emitted)] = sink.items["zone.example"]
    assert kind == OUTCOME_UNEXPECTED_RESPONSE
    assert f"answered {rcode_text} to the NS query" in detail
    assert emitted is False


@pytest.mark.parametrize("order", ["as-listed", "swapped"])
@pytest.mark.parametrize("shapes, expected", [
    pytest.param(["signed", "unsigned"], "signed", id="signed+unsigned"),
    pytest.param(["lame", "unsigned"], "unsigned", id="lame+good-unsigned"),
    pytest.param(["signed", "lame"], "signed", id="good-signed+lame"),
    pytest.param(["lame-signed", "unsigned"], "unsigned", id="lame-signed+good-unsigned"),
    pytest.param(["servfail", "signed"], "signed", id="servfail+good-signed"),
    pytest.param(["timeout", "unsigned"], "unsigned", id="silent+good-unsigned"),
])
def test_every_authoritative_answer_counts_in_any_order(shapes, expected, order):
    """R2-WR-02, changed by 276 D-07: every NS is asked and every authoritative
    NOERROR answer counts (any signed answer makes the zone signed), so the
    verdict does not depend on NS order."""
    if order == "swapped":
        shapes = list(reversed(shapes))
    ips = ["10.0.0.1", "10.0.0.2"]
    sink = TargetOutcomes(["zone.example"])
    rows = _scan_multi(dict(zip(ips, shapes)), outcomes=sink)
    assert _verdict(rows) == expected
    assert _kinds(sink, "zone.example") == [OUTCOME_ANSWERED]
    assert all(r.host == "zone.example" for r in rows)


@pytest.mark.parametrize("with_sink", [True, False], ids=["outcomes", "no-outcomes"])
@pytest.mark.parametrize("shapes", [
    pytest.param(["lame", "lame"], id="lame+lame"),
    pytest.param(["lame", "servfail"], id="lame+servfail"),
    pytest.param(["servfail", "lame-signed"], id="servfail+lame-signed"),
])
def test_no_authoritative_nameserver_gives_no_row(shapes, with_sink):
    """R2-WR-02: only when no NS answers authoritatively is the zone an
    unanswered target (D-35 shape): no row, OUTCOME_UNEXPECTED_RESPONSE."""
    for ordered in (shapes, list(reversed(shapes))):
        sink = TargetOutcomes(["zone.example"]) if with_sink else None
        rows = _scan_multi(dict(zip(["10.0.0.1", "10.0.0.2"], ordered)), outcomes=sink)
        assert rows == []
        if with_sink:
            [(kind, detail, _)] = sink.items["zone.example"]
            assert kind == OUTCOME_UNEXPECTED_RESPONSE
            assert "no authoritative answer from 2 nameservers" in detail


def test_all_nameservers_silent_is_unreachable():
    sink = TargetOutcomes(["zone.example"])
    rows = _scan_multi({"10.0.0.1": "timeout", "10.0.0.2": "timeout"}, outcomes=sink)
    assert rows == []
    assert _kinds(sink, "zone.example") == [OUTCOME_UNREACHABLE]


# ---------------------------------------------------------------------------
# 257 review R3-WR-02: the per-domain deadline is shared among nameservers
# ---------------------------------------------------------------------------

class _FakeClock:
    """Stands in for the scanner module's ``time``: ``monotonic()`` only moves
    when a silent nameserver uses up the timeout it was given."""

    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now


def _timed_scan(shapes, scan_timeout):
    """Scan one zone whose NS answer per *shapes*; a ``timeout`` NS consumes
    exactly the ``timeout=`` it is passed. Returns (rows, [(ip, timeout)],
    elapsed fake seconds)."""
    clock = _FakeClock()
    start = clock.now
    calls = []
    shapes_by_ip = {f"10.0.0.{n + 1}": shape for n, shape in enumerate(shapes)}

    def udp(request, where, timeout):
        calls.append((where, timeout))
        shape = shapes_by_ip[where]
        if shape == "timeout":
            clock.now += timeout
            raise dns.exception.Timeout()
        return _answer(request, shape)

    with patch("quirk.scanner.dnssec_scanner.time", clock):
        rows = _scan_multi(shapes_by_ip, udp=udp, scan_timeout=scan_timeout)
    return rows, calls, clock.now - start


def test_silent_nameservers_share_the_deadline_evenly():
    """Four silent NS within T=4: each gets ~T/4 and together they stay within
    T. Without the split the first one takes all of T and the rest are never
    asked."""
    # 276 D-08: the DNSKEY stage is a fixed share of the deadline, split evenly.
    from quirk.scanner.dnssec_scanner import _DNSKEY_STAGE_SHARE
    rows, calls, elapsed = _timed_scan(["timeout"] * 4, scan_timeout=4)
    assert rows == []
    assert [ip for ip, _ in calls] == ["10.0.0.1", "10.0.0.2", "10.0.0.3", "10.0.0.4"]
    for _ip, t in calls:
        assert t == pytest.approx(_DNSKEY_STAGE_SHARE * 4 / 4, abs=0.01)
    assert elapsed <= _DNSKEY_STAGE_SHARE * 4 + 1e-6


def test_silent_first_nameserver_does_not_starve_the_authoritative_one():
    # 276 D-08: the slice comes from the stage share, not the whole deadline.
    from quirk.scanner.dnssec_scanner import _DNSKEY_STAGE_SHARE
    rows, calls, elapsed = _timed_scan(["timeout", "unsigned"], scan_timeout=4)
    assert _verdict(rows) == "unsigned"
    assert [ip for ip, _ in calls] == ["10.0.0.1", "10.0.0.2"]
    assert calls[0][1] == pytest.approx(_DNSKEY_STAGE_SHARE * 4 / 2, abs=0.01)
    assert elapsed <= _DNSKEY_STAGE_SHARE * 4 + 1e-6
