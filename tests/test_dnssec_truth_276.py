"""Phase 276 DNSSEC-09 (D-07, D-08): the verdict does not depend on nameserver order.

Every authoritative answer counts, any signed one makes the zone signed, keys
from all signed answers are merged, a shared address is asked once, and name
resolution plus the DNSKEY stage end by a fixed share of the per-domain
deadline so silent servers leave time for the NSEC and DS checks.

Offline and deterministic: ``tests.dnssec_world_276.DnsWorld`` fakes both DNS
paths, and a fake clock replaces wall time in every timing test.
"""
import itertools
import json
import time

import pytest

from quirk.scanner.target_outcome import (
    OUTCOME_UNEXPECTED_RESPONSE,
    TargetOutcomes,
)
from tests.dnssec_world_276 import (
    DNSKEY_A,
    DNSKEY_B,
    RESOLVER_IP,
    DnsWorld,
    FakeClock,
    serialize,
)

ZONE = "zone.example"
IPS = ["10.0.0.1", "10.0.0.2", "10.0.0.3", "10.0.0.4"]
PATHS = [pytest.param(None, id="direct"), pytest.param(RESOLVER_IP, id="resolver")]


def _scan(zone_ips, replies, **kw):
    resolver = kw.pop("resolver", None)
    world = DnsWorld({ZONE: zone_ips}, replies, **kw)
    return world, world.scan([ZONE], resolver=resolver)


@pytest.mark.parametrize("resolver", PATHS)
def test_verdict_is_order_independent(resolver):
    """signed + unsigned + lame + silent, every order: identical rows."""
    replies = {
        (IPS[0], "DNSKEY"): "signed",
        (IPS[1], "DNSKEY"): "empty",
        (IPS[2], "DNSKEY"): "lame",
        (IPS[3], "DNSKEY"): "timeout",
    }
    seen = set()
    for perm in itertools.permutations(IPS):
        _w, rows = _scan(list(perm), replies, resolver=resolver)
        assert rows, perm
        assert all(r.service_detail != "unsigned-zone" for r in rows), perm
        seen.add(json.dumps(serialize(rows)))
    assert len(seen) == 1
    scan = json.loads(json.loads(next(iter(seen)))[0][5])
    assert scan["signed"] is True
    assert scan["ns_queried"] == IPS[0]
    # one authoritative signed, one authoritative unsigned: recorded, not a finding
    assert scan["ns_disagreement"] == {
        "signed": [IPS[0]], "unsigned": [IPS[1]], "key_sets_differ": False}


@pytest.mark.parametrize("resolver", PATHS)
def test_unsigned_verdict_is_order_independent(resolver):
    replies = {
        (IPS[0], "DNSKEY"): "empty",
        (IPS[1], "DNSKEY"): "lame",
        (IPS[2], "DNSKEY"): "timeout",
    }
    seen = set()
    for perm in itertools.permutations(IPS[:3]):
        _w, rows = _scan(list(perm), replies, resolver=resolver)
        # 276 D-37 (review CR-01): the silent and the lame server were not heard,
        # so the zone also gets the one extra not-checked row.
        assert [r.service_detail for r in rows] == [
            "unsigned-zone", "dnssec-not-checked"], perm
        seen.add(json.dumps(serialize(rows)))
    assert len(seen) == 1
    assert json.loads(json.loads(next(iter(seen)))[0][5])["ns_queried"] == IPS[0]


def test_signed_servers_with_different_keys_are_merged():
    replies = {
        (IPS[0], "DNSKEY"): [DNSKEY_A],
        (IPS[1], "DNSKEY"): [DNSKEY_A, DNSKEY_B],
    }
    out = []
    for order in (IPS[:2], IPS[1::-1]):
        _w, rows = _scan(order, replies)
        out.append(serialize(rows))
    assert out[0] == out[1]
    keys = json.loads(out[0][0][5])["dnskeys"]
    assert [(k["flags"], k["alg"]) for k in keys] == [(256, 13), (257, 13)]
    assert keys == sorted(keys, key=lambda k: (k["flags"], k["alg"], k["tag"]))
    dis = json.loads(out[0][0][5])["ns_disagreement"]
    assert dis == {"signed": IPS[:2], "unsigned": [], "key_sets_differ": True}


def test_agreeing_servers_record_no_disagreement():
    replies = {(ip, "DNSKEY"): "signed" for ip in IPS[:2]}
    _w, rows = _scan(IPS[:2], replies)
    assert json.loads(rows[0].dnssec_scan_json)["ns_disagreement"] is None


def test_shared_address_is_asked_once():
    """Three names, two addresses: the shared one gets one DNSKEY query and the
    failure text counts distinct servers."""
    sink = TargetOutcomes([ZONE])
    world = DnsWorld({ZONE: [IPS[0], IPS[0], IPS[1]]},
                     {(IPS[0], "DNSKEY"): "lame", (IPS[1], "DNSKEY"): "lame"})
    rows = world.scan([ZONE], outcomes=sink)
    assert rows == []
    assert len(world.dnskey_calls(IPS[0])) == 1
    assert len(world.dnskey_calls(IPS[1])) == 1
    [(kind, detail, _)] = sink.items[ZONE]
    assert kind == OUTCOME_UNEXPECTED_RESPONSE
    assert "no authoritative answer from 2 nameservers" in detail


@pytest.mark.parametrize("resolver", PATHS)
def test_silent_servers_leave_the_reserve(resolver):
    from quirk.scanner import dnssec_scanner as ds
    total = 4

    # four silent servers: the DNSKEY stage ends by its share of the deadline
    clock = FakeClock()
    start = clock.now
    world = DnsWorld({ZONE: IPS}, {(ip, "DNSKEY"): "timeout" for ip in IPS}, clock=clock)
    assert world.scan([ZONE], total, resolver=resolver) == []
    assert len(world.dnskey_calls()) == 4
    assert clock.now - start <= ds._DNSKEY_STAGE_SHARE * total + 1e-6

    # one silent and one signed: the NSEC stage still starts with the reserve
    clock = FakeClock()
    world = DnsWorld({ZONE: IPS[:2]},
                     {(IPS[0], "DNSKEY"): "timeout", (IPS[1], "DNSKEY"): "signed"},
                     clock=clock)
    rows = world.scan([ZONE], total, resolver=resolver)
    assert rows
    probe = [c for c in world.calls if c[1].startswith("_quirk_probe_")]
    assert probe, "the NSEC probe never ran"
    # Plan 07 (D-08) changed this on purpose: the NSEC probe no longer takes
    # the whole reserve; it gets half of the time left after the DNSKEY stage,
    # split over its two tries, so the DS stage always keeps the other half.
    # The lower bound is therefore one try of that share, not the whole reserve.
    nsec_try = (1 - ds._DNSKEY_STAGE_SHARE) * total * ds._NSEC_STAGE_SHARE / ds._NSEC_TRIES
    assert probe[0][3] >= nsec_try - 1e-6


@pytest.mark.parametrize("resolver", PATHS)
def test_dead_child_ns_name_leaves_query_time(resolver):
    """ns0 never resolves; ns1 is signed. The dead name costs only its share,
    so the signed server is still asked, with the reserved query time."""
    from quirk.scanner import dnssec_scanner as ds
    total = 10
    clock = FakeClock()
    world = DnsWorld({ZONE: [IPS[0], IPS[1]]}, {(IPS[1], "DNSKEY"): "signed"},
                     dead_names=[f"ns0.{ZONE}"], clock=clock)
    rows = world.scan([ZONE], total, resolver=resolver)
    assert rows, "the signed server was never reached"
    calls = world.dnskey_calls(IPS[1])
    assert len(calls) == 1
    reserved = total * ds._DNSKEY_STAGE_SHARE * (1 - ds._RESOLVE_SHARE_OF_STAGE)
    assert calls[0][3] >= reserved - 1e-6


def test_unsigned_zone_sends_no_ds_query():
    world = DnsWorld({ZONE: IPS[:1]}, {(IPS[0], "DNSKEY"): "empty"})
    rows = world.scan([ZONE])
    assert [(r.cert_pubkey_alg, r.service_detail) for r in rows] == [("NONE", "unsigned-zone")]
    assert not [c for c in world.calls if c[2] == "DS"]


# ===========================================================================
# Plan 07: DNSSEC-08 (DS read from the parent zone) and DNSSEC-10 (a failed DS
# or NSEC query is "not checked", never "absent"). D-05, D-06, D-08, D-09,
# D-10, D-11, D-26, D-27, D-32, D-33.
#
# Names that exist only after plan 07 are imported inside the test that needs
# them, so this file still collects on the base tree for the saved red run.
# ===========================================================================
import dns.rcode

PARENT = "example"
PIP, PIP2 = "10.0.9.1", "10.0.9.2"
ROOT_IP = "10.0.8.1"
CHILD, CHILD2 = IPS[0], IPS[1]
# Key tags of DNSKEY_A and DNSKEY_B (dns.dnssec.key_id), asserted below.
TAG_A, TAG_B = 59409, 2097
NO_DS_AT_PARENT = {"authority_soa": PARENT}   # a true "no DS": parent's SOA


def _ds(tag, digest_type=2):
    size = 20 if digest_type == 1 else 32
    return f"{tag} 13 {digest_type} " + "ab" * size


def _world(parent_replies=None, child_replies=None, *, parents=(PIP,),
           children=(CHILD,), **kw):
    replies = {(c, "DNSKEY"): "signed" for c in children}
    replies.update(child_replies or {})
    for p in parents:
        replies.setdefault((p, "DS"), NO_DS_AT_PARENT)
    replies.update(parent_replies or {})
    return DnsWorld({ZONE: list(children), PARENT: list(parents)}, replies, **kw)


def _scan_json(rows):
    """The shared dnssec_scan_json of a signed zone's DNSKEY rows."""
    row = next(r for r in rows if (r.service_detail or "").startswith("dnskey:"))
    return json.loads(row.dnssec_scan_json)


def _details(rows):
    return [r.service_detail for r in rows]


def _not_checked_rows(rows):
    return [r for r in rows if r.service_detail == "dnssec-not-checked"]


def _ds_calls(world):
    return [(c[0], c[1]) for c in world.calls if c[2] == "DS"]


def test_key_tags_used_by_these_tests():
    import dns.dnssec
    import dns.rdata
    assert dns.dnssec.key_id(dns.rdata.from_text("IN", "DNSKEY", DNSKEY_A)) == TAG_A
    assert dns.dnssec.key_id(dns.rdata.from_text("IN", "DNSKEY", DNSKEY_B)) == TAG_B


# -- DNSSEC-08: DS comes from the parent --------------------------------------

@pytest.mark.parametrize("resolver", PATHS)
def test_ds_is_read_from_the_parent_zone(resolver):
    """D-05/D-27: parent and child have separate addresses. A mismatched DS held
    only by the parent gives ds-chain-broken, and the DS query goes to the
    parent address, never the child."""
    world = _world({(PIP, "DS"): [_ds(TAG_A + 1)]})
    rows = world.scan([ZONE], resolver=resolver)
    assert "ds-chain-broken" in _details(rows)
    assert (PIP, ZONE) in _ds_calls(world)
    assert not [c for c in _ds_calls(world) if c[0] == CHILD]
    data = _scan_json(rows)
    assert data["chain_valid"] is False
    assert data["ds_status"] == "present"
    assert data["ds_parent_zone"] == PARENT
    assert data["ds_queried"] == PIP
    assert data["not_checked"] == []
    assert not _not_checked_rows(rows)

    # a matching SHA-256 DS: the chain is valid
    world = _world({(PIP, "DS"): [_ds(TAG_A)]})
    rows = world.scan([ZONE], resolver=resolver)
    assert "ds-chain-broken" not in _details(rows)
    assert "sha1-ds-digest" not in _details(rows)
    data = _scan_json(rows)
    assert data["chain_valid"] is True
    assert data["chain_broken_at"] == []


@pytest.mark.parametrize("resolver", PATHS)
def test_ds_at_the_child_is_never_used(resolver):
    """D-05: a DS in the child's DNSKEY answer or served at the child apex is
    ignored; the parent says there is none."""
    child_replies = {
        (CHILD, "DNSKEY"): {"answer": [DNSKEY_A], "extra": [("DS", [_ds(TAG_A + 1)])]},
        (CHILD, "DS"): [_ds(TAG_A + 1)],
    }
    world = _world(None, child_replies)
    rows = world.scan([ZONE], resolver=resolver)
    assert "ds-chain-broken" not in _details(rows)
    data = _scan_json(rows)
    assert data["ds_records"] == []
    assert data["ds_status"] == "absent"
    assert data["chain_valid"] is None
    assert not _not_checked_rows(rows)


@pytest.mark.parametrize("resolver", PATHS)
def test_ds_with_another_owner_name_is_not_a_ds_for_the_zone(resolver):
    world = _world({(PIP, "DS"): {"answer": [_ds(TAG_A + 1)], "owner": "other.example"}})
    rows = world.scan([ZONE], resolver=resolver)
    assert "ds-chain-broken" not in _details(rows)
    assert _scan_json(rows)["ds_status"] == "absent"


@pytest.mark.parametrize("resolver", PATHS)
def test_sha1_ds_at_the_parent_is_reported(resolver):
    """D-05, D-11: a SHA-1 DS held only by the parent gives its finding, and
    stays reported beside a SHA-256 DS (RFC 4509 judgement, existing rule)."""
    world = _world({(PIP, "DS"): [_ds(TAG_A, 1)]})
    rows = world.scan([ZONE], resolver=resolver)
    assert "sha1-ds-digest" in _details(rows)
    assert "ds-chain-broken" not in _details(rows)
    assert (PIP, ZONE) in _ds_calls(world)

    world = _world({(PIP, "DS"): [_ds(TAG_A, 1), _ds(TAG_A, 2)]})
    rows = world.scan([ZONE], resolver=resolver)
    assert _details(rows).count("sha1-ds-digest") == 1
    assert _scan_json(rows)["chain_valid"] is True


@pytest.mark.parametrize("resolver", PATHS)
def test_walk_passes_nxdomain_and_no_ns_labels(resolver):
    """Zone two labels below its parent: the walk passes the label that has no
    NS records (NXDOMAIN or no answer) and asks the real parent."""
    deep = "www.zone.example"
    for nonzone in ("nxdomain", "noanswer"):
        world = DnsWorld(
            {deep: [CHILD], PARENT: [PIP]},
            {(CHILD, "DNSKEY"): "signed",
             (PIP, "DS"): {"answer": [_ds(TAG_A + 1)], "owner": deep}},
            nonzone=nonzone)
        rows = world.scan([deep], resolver=resolver)
        assert "ds-chain-broken" in _details(rows), nonzone
        assert _scan_json(rows)["ds_parent_zone"] == PARENT
        asked = [c[1] for c in world.calls if c[2] == "NS"]
        assert asked[-2:] == ["zone.example", "example"], (nonzone, asked)
        assert (PIP, deep) in _ds_calls(world)


@pytest.mark.parametrize("resolver", PATHS)
def test_tld_zone_uses_the_root_and_root_nxdomain_is_absent(resolver):
    world = DnsWorld(
        {"example": [CHILD], ".": [ROOT_IP]},
        {(CHILD, "DNSKEY"): "signed",
         (ROOT_IP, "DS"): {"rcode": dns.rcode.NXDOMAIN, "authority_soa": "."}})
    rows = world.scan(["example"], resolver=resolver)
    assert (ROOT_IP, "example") in _ds_calls(world)
    data = _scan_json(rows)
    assert data["ds_status"] == "absent"
    assert data["ds_parent_zone"] == "."
    assert not _not_checked_rows(rows)


@pytest.mark.parametrize("resolver", PATHS)
@pytest.mark.parametrize("how", ["servfail", "refused", "timeout"])
def test_failing_ancestor_stops_the_walk(resolver, how):
    """Walk rule 4: an ancestor that answers SERVFAIL, REFUSED or nothing stops
    the walk: DS not checked, and no higher ancestor is asked. (A mismatched DS
    waits at the higher ancestor, so reading it would be a false verdict.)"""
    deep = "www.zone.example"
    world = DnsWorld(
        {deep: [CHILD], PARENT: [PIP]},
        {(CHILD, "DNSKEY"): "signed",
         (PIP, "DS"): {"answer": [_ds(TAG_A + 1)], "owner": deep}},
        ns_failures={"zone.example": how}, clock=FakeClock())
    rows = world.scan([deep], 10, resolver=resolver)
    assert not [c for c in world.calls if c[1] == "example" and c[2] == "NS"]
    assert not _ds_calls(world)
    assert "ds-chain-broken" not in _details(rows)
    data = _scan_json(rows)
    assert data["ds_status"] == "not_checked"
    assert [n["check"] for n in data["not_checked"]] == ["DS"]
    assert len(_not_checked_rows(rows)) == 1


@pytest.mark.parametrize("resolver", PATHS)
def test_silent_first_parent_server_then_an_authoritative_one(resolver):
    for first in ("timeout", "lame", "servfail"):
        world = _world({(PIP, "DS"): first, (PIP2, "DS"): [_ds(TAG_A + 1)]},
                       parents=(PIP, PIP2), clock=FakeClock())
        rows = world.scan([ZONE], 10, resolver=resolver)
        assert "ds-chain-broken" in _details(rows), first
        assert [c[0] for c in _ds_calls(world)] == [PIP, PIP2], first
        assert _scan_json(rows)["ds_queried"] == PIP2


@pytest.mark.parametrize("resolver", PATHS)
def test_empty_answer_from_the_childs_own_soa_is_not_the_parents(resolver):
    """D-26: an empty AA answer whose SOA owner is the child itself came from a
    child-only server: the next server is asked; with only such answers the DS
    check is not checked."""
    child_soa = {"authority_soa": ZONE}
    world = _world({(PIP, "DS"): child_soa, (PIP2, "DS"): [_ds(TAG_A + 1)]},
                   parents=(PIP, PIP2))
    rows = world.scan([ZONE], resolver=resolver)
    assert "ds-chain-broken" in _details(rows)
    assert [c[0] for c in _ds_calls(world)] == [PIP, PIP2]

    world = _world({(PIP, "DS"): child_soa, (PIP2, "DS"): child_soa},
                   parents=(PIP, PIP2))
    rows = world.scan([ZONE], resolver=resolver)
    data = _scan_json(rows)
    assert data["ds_status"] == "not_checked"
    assert len(_not_checked_rows(rows)) == 1
    assert "ds-chain-broken" not in _details(rows)


def test_resolver_waiver_referral_is_not_no_ds():
    """D-26 under the resolver waiver (the parent address is the configured
    resolver host, which never sets AA): NOERROR, empty, NS in authority and no
    SOA is a referral, so not checked; the same with a SOA is absent."""
    zones = {ZONE: [CHILD], PARENT: [RESOLVER_IP]}
    base = {(CHILD, "DNSKEY"): "signed"}
    world = DnsWorld(zones, {**base, (RESOLVER_IP, "DS"):
                             {"aa": False, "authority_ns": ZONE}})
    rows = world.scan([ZONE], resolver=RESOLVER_IP)
    assert _scan_json(rows)["ds_status"] == "not_checked"
    assert len(_not_checked_rows(rows)) == 1

    world = DnsWorld(zones, {**base, (RESOLVER_IP, "DS"):
                             {"aa": False, "authority_soa": PARENT}})
    rows = world.scan([ZONE], resolver=RESOLVER_IP)
    assert _scan_json(rows)["ds_status"] == "absent"
    assert not _not_checked_rows(rows)

    # the waiver covers the resolver host only: a lame answer from any other
    # address is not an answer
    world = _world({(PIP, "DS"): {"aa": False, "authority_soa": PARENT}})
    rows = world.scan([ZONE], resolver=RESOLVER_IP)
    assert _scan_json(rows)["ds_status"] == "not_checked"


# -- DNSSEC-10: not checked, never absent --------------------------------------

FAILURES = ["timeout", "servfail", {"rcode": dns.rcode.REFUSED, "aa": False}, "lame"]
FAILURE_IDS = ["timeout", "servfail", "refused", "no-aa"]


@pytest.mark.parametrize("resolver", PATHS)
@pytest.mark.parametrize("which", ["DS", "NSEC", "both"])
@pytest.mark.parametrize("failure", FAILURES, ids=FAILURE_IDS)
def test_failed_ds_query_is_not_checked(resolver, which, failure):
    """D-09: a DS or NSEC query that times out, errors, returns a non-answer
    rcode or lacks AA is not_checked, separately from absent, and is one extra
    row at the zone's host and port that names every failed check."""
    parent_replies = {(PIP, "DS"): failure} if which in ("DS", "both") else {}
    child_replies = {(CHILD, "A"): failure} if which in ("NSEC", "both") else {}
    world = _world(parent_replies, child_replies, clock=FakeClock())
    sink = TargetOutcomes([ZONE])
    rows = world.scan([ZONE], 10, resolver=resolver, outcomes=sink)

    extra = _not_checked_rows(rows)
    assert len(extra) == 1, _details(rows)
    row = extra[0]
    dnskey_rows = [r for r in rows if r.service_detail.startswith("dnskey:")]
    assert dnskey_rows
    assert (row.host, row.port, row.protocol) == (
        dnskey_rows[0].host, dnskey_rows[0].port, "DNSSEC")
    assert row.cert_pubkey_alg is None and row.cert_pubkey_size is None
    assert row.scan_error and row.scan_error_category == "exception"
    expected = ["DS", "NSEC"] if which == "both" else [which]
    data = json.loads(row.dnssec_scan_json)
    assert [n["check"] for n in data["not_checked"]] == expected
    assert all(n["reason"] and len(n["reason"]) < 400 for n in data["not_checked"])
    for name in expected:
        assert name in row.scan_error
    assert data["ds_status"] == ("not_checked" if which != "NSEC" else "absent")
    assert data["nsec_status"] == ("not_checked" if which != "DS" else "absent")
    assert data["chain_valid"] is None
    assert "ds-chain-broken" not in _details(rows)
    assert "nsec-exposure" not in _details(rows)
    # the target stays one answered target
    [(kind, _detail, _extra)] = sink.items[ZONE]
    assert kind == "answered"


def test_nsec_absent_and_present_and_second_server_asked():
    # answered with AA and no NSEC/NSEC3: absent, no row
    world = _world()
    rows = world.scan([ZONE])
    data = _scan_json(rows)
    assert data["nsec_status"] == "absent" and data["nsec_type"] is None
    assert not _not_checked_rows(rows)

    # first signed server silent, second shows NSEC: the second is asked
    world = _world(None, {(CHILD, "A"): "timeout",
                          (CHILD2, "A"): {"rcode": dns.rcode.NXDOMAIN,
                                          "authority_nsec": "NSEC"}},
                   children=(CHILD, CHILD2), clock=FakeClock())
    rows = world.scan([ZONE], 10)
    assert "nsec-exposure" in _details(rows)
    data = _scan_json(rows)
    assert data["nsec_status"] == "present" and data["nsec_type"] == "NSEC"
    assert not _not_checked_rows(rows)
    probes = [c[0] for c in world.calls if c[1].startswith("_quirk_probe_")]
    assert probes == [CHILD, CHILD2]

    # NSEC3 is present, not an exposure
    world = _world(None, {(CHILD, "A"): {"rcode": dns.rcode.NXDOMAIN,
                                         "authority_nsec": "NSEC3"}})
    rows = world.scan([ZONE])
    assert "nsec-exposure" not in _details(rows)
    assert _scan_json(rows)["nsec_type"] == "NSEC3"


def test_exhausted_budget_before_a_query_is_not_checked_never_absent():
    """Every server silent for the NSEC probe and a spent clock: not checked."""
    clock = FakeClock()
    world = _world(None, {(CHILD, "A"): "timeout"}, clock=clock)
    rows = world.scan([ZONE], 1)
    data = _scan_json(rows)
    assert data["nsec_status"] == "not_checked"
    assert data["nsec_type"] is None


# -- budget (D-08) -------------------------------------------------------------

@pytest.mark.parametrize("resolver", PATHS)
def test_dead_parent_ns_name_leaves_ds_query_time(resolver):
    """D-08: the parent has two nameserver names and the first in sorted order
    never resolves. The DS query still goes to the second with at least the
    part of the DS share that is kept for it, and the verdict is reached."""
    from quirk.scanner import dnssec_scanner as ds
    total = 10
    clock = FakeClock()
    world = _world({(PIP2, "DS"): [_ds(TAG_A + 1)]}, parents=(PIP, PIP2),
                   dead_names=[f"ns0.{PARENT}"], clock=clock)
    world.clock = clock
    rows = world.scan([ZONE], total, resolver=resolver)
    assert "ds-chain-broken" in _details(rows), "the second parent server was never asked"
    calls = [c for c in world.calls if c[2] == "DS" and c[0] == PIP2]
    assert len(calls) == 1
    kept = total * (1 - ds._DS_WALK_SHARE)
    assert calls[0][3] >= kept - 1e-6
    assert not _not_checked_rows(rows)


@pytest.mark.parametrize("resolver", PATHS)
def test_silent_nsec_servers_leave_the_ds_query_time(resolver):
    total = 10
    clock = FakeClock()
    start = clock.now
    world = _world({(PIP, "DS"): [_ds(TAG_A + 1)]}, {(c, "A"): "timeout" for c in IPS[:2]},
                   children=tuple(IPS[:2]), clock=clock)
    rows = world.scan([ZONE], total, resolver=resolver)
    calls = [c for c in world.calls if c[2] == "DS"]
    assert calls and calls[0][3] > 0, "the DS query got no time"
    assert "ds-chain-broken" in _details(rows)
    assert [n["check"] for n in _scan_json(rows)["not_checked"]] == ["NSEC"]
    assert clock.now - start <= total + 1e-6

    # and the whole domain, parent silent too, still ends by the deadline
    clock = FakeClock()
    start = clock.now
    world = _world({(PIP, "DS"): "timeout"}, {(c, "A"): "timeout" for c in IPS[:2]},
                   children=tuple(IPS[:2]), clock=clock)
    rows = world.scan([ZONE], total, resolver=resolver)
    assert [n["check"] for n in _scan_json(rows)["not_checked"]] == ["DS", "NSEC"]
    assert clock.now - start <= total + 1e-6


# -- consumers of the row ------------------------------------------------------

def _failed_ds_rows():
    world = _world({(PIP, "DS"): "timeout"}, clock=FakeClock())
    rows = world.scan([ZONE], 10)
    assert len(_not_checked_rows(rows)) == 1
    return rows


def test_not_checked_row_refuses_closure_and_control_closes(tmp_path):
    """T-276-20: the scanner's own rows for a not-checked zone, re-keyed to the
    closure scenario's host, port and scan, make compute_closure refuse. The
    control (a DS that answered 'absent') closes the finding, so the refusal is
    caused by the row and not by missing evidence."""
    from quirk.db import get_session
    from quirk.intelligence.closure import compute_closure
    from tests.test_closure_verification import (
        CURRENT_SCAN_ID, HOST, PORT, _assert_not_closed, _health, _scenario,
    )

    def run(rows, sub):
        db = _scenario(tmp_path / sub, prior_protocols=["DNSSEC"],
                       health=_health(dnssec="healthy"))
        with get_session(db) as s:
            for r in rows:
                r.host, r.port, r.scan_run_id = HOST, PORT, CURRENT_SCAN_ID
                assert r.dnssec_scan_json and r.dnssec_scan_json != "{}"
                s.add(r)
            s.commit()
        return db, compute_closure(db, CURRENT_SCAN_ID)

    (tmp_path / "control").mkdir()
    (tmp_path / "failed").mkdir()
    control_rows = _world().scan([ZONE])
    assert not _not_checked_rows(control_rows)
    db, counters = run(control_rows, "control")
    assert counters["closed"] == 1, counters

    db, counters = run(_failed_ds_rows(), "failed")
    assert counters["refused_probe"] == 1, counters
    _assert_not_closed(db, counters)


def test_not_checked_row_adds_no_cbom_algorithm():
    from quirk.cbom.builder import build_cbom
    [row] = _not_checked_rows(_failed_ds_rows())
    bom = build_cbom([row])
    refs = [str(c.bom_ref) for c in bom.components if "crypto/algorithm/" in str(c.bom_ref)]
    assert refs == []


def test_not_checked_row_reads_as_info_on_both_surfaces():
    from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
    from quirk.engine.findings_evaluator import derive_report_findings
    [row] = _not_checked_rows(_failed_ds_rows())
    rep = [f for f in derive_report_findings([row]) if f["title"] == "DNSSEC checks not completed"]
    dash = [f for f in derive_dashboard_finding_items([row]) if f.title == "DNSSEC checks not completed"]
    assert len(rep) == 1 and len(dash) == 1
    assert rep[0]["severity"] == dash[0].severity == "INFO"
    assert "DS chain" in rep[0]["description"]
    assert rep[0]["recommendation"] == (
        "Re-scan once the parent zone's or the zone's nameservers answer so that "
        "the DS check can be completed.")
    assert rep[0]["recommendation"] == dash[0].remediation
    assert rep[0]["description"] == dash[0].description
    assert "Informational protocol observation" not in {
        f["title"] for f in derive_report_findings([row])}


# -- D-32: the chain is judged per nameserver ----------------------------------

def _chain_world(order, b_reply, ds):
    """Server A (CHILD) serves DNSKEY_A; server B (CHILD2) serves *b_reply*.
    The DS is held at the parent; the same DS is also placed at server A, which
    is where the pre-plan-07 scanner reads it, so the test is red there for the
    merged-keys reason and not only because the parent was never asked."""
    replies = {(CHILD, "DNSKEY"): [DNSKEY_A], (CHILD2, "DNSKEY"): b_reply,
               (PIP, "DS"): ds, (CHILD, "DS"): ds}
    return DnsWorld({ZONE: list(order), PARENT: [PIP]}, replies)


def _chain_findings(rows):
    from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
    from quirk.engine.findings_evaluator import derive_report_findings
    rep = [f for f in derive_report_findings(rows) if f["title"] == "DNSSEC: DS MISMATCH"]
    dash = [f for f in derive_dashboard_finding_items(rows) if f.title == "DNSSEC: DS MISMATCH"]
    return rep, dash


@pytest.mark.parametrize("b_reply", [[DNSKEY_B], "empty"], ids=["other-keys", "unsigned"])
def test_chain_is_judged_per_nameserver(b_reply):
    """D-32: server A's keys match the parent DS and server B's do not (or B
    answers unsigned): one ds-chain-broken row naming only B, in every order,
    on both surfaces. On the merged keys the chain looked valid."""
    seen = set()
    for order in ([CHILD, CHILD2], [CHILD2, CHILD]):
        world = _chain_world(order, b_reply, [_ds(TAG_A)])
        rows = world.scan([ZONE])
        assert _details(rows).count("ds-chain-broken") == 1, order
        data = _scan_json(rows)
        assert data["chain_valid"] is False
        assert data["chain_broken_at"] == [CHILD2]
        assert data["ns_answered"] == [CHILD, CHILD2]
        seen.add(json.dumps(serialize(rows)))
        rep, dash = _chain_findings(rows)
        assert len(rep) == 1 and len(dash) == 1
        assert rep[0]["description"] == dash[0].description
        assert CHILD2 in rep[0]["description"]
        assert CHILD not in rep[0]["description"]
        # the read finished text, not a phrase. 276 D-39 (review WR-02): when
        # only some servers fail, the base sentence "does not match any DNSKEY"
        # is false, so the partial case has its own base text.
        assert rep[0]["description"] == (
            "Some of this zone's nameservers break the DNSSEC chain of trust. "
            f"The DS records match the keys of the other nameservers that answered but not those of {CHILD2}: "
            "it serves keys that no DS record matches, or answers without DNSSEC keys. "
            "A resolver that asks it cannot validate this zone.")
        assert rep[0]["severity"] == "HIGH"
    assert len(seen) == 1


def test_chain_valid_when_each_server_matches_a_ds():
    world = _chain_world([CHILD, CHILD2], [DNSKEY_B], [_ds(TAG_A), _ds(TAG_B)])
    rows = world.scan([ZONE])
    assert "ds-chain-broken" not in _details(rows)
    data = _scan_json(rows)
    assert data["chain_valid"] is True and data["chain_broken_at"] == []
    assert data["ns_disagreement"]["key_sets_differ"] is True


def test_every_server_failing_keeps_the_plain_finding_text():
    """Only some servers failing names them; when every server fails the old
    text stands and names nobody."""
    from quirk.engine.findings_evaluator import _DNSSEC_WEAK_MAP
    world = _chain_world([CHILD, CHILD2], [DNSKEY_B], [_ds(TAG_B + 7)])
    rows = world.scan([ZONE])
    assert _scan_json(rows)["chain_broken_at"] == [CHILD, CHILD2]
    rep, dash = _chain_findings(rows)
    assert rep[0]["description"] == dash[0].description == _DNSSEC_WEAK_MAP["DS-MISMATCH"][1]


# -- D-33: unusable keys never make a zone signed -------------------------------

TRUNCATED = "257 3 13 " + __import__("base64").b64encode(bytes(10)).decode()


def test_unusable_keys_never_make_a_zone_signed():
    """D-33: a DNSKEY RRset with no usable key is an unexpected response, not
    signed and not unsigned, and never outvotes a valid answer."""
    # alone: no row, an unanswered target
    sink = TargetOutcomes([ZONE])
    world = DnsWorld({ZONE: [CHILD]}, {(CHILD, "DNSKEY"): [TRUNCATED]})
    assert world.scan([ZONE], outcomes=sink) == []
    [(kind, detail, _)] = sink.items[ZONE]
    assert kind == OUTCOME_UNEXPECTED_RESPONSE
    assert "malformed DNSKEY RRset" in detail and CHILD in detail

    # beside a valid unsigned server: the unsigned row, whatever the order
    for order in ([CHILD, CHILD2], [CHILD2, CHILD]):
        world = DnsWorld({ZONE: order}, {(CHILD, "DNSKEY"): [TRUNCATED],
                                         (CHILD2, "DNSKEY"): "empty"})
        rows = world.scan([ZONE])
        # 276 D-37: the malformed server was not heard, so the extra row follows.
        assert _details(rows) == ["unsigned-zone", "dnssec-not-checked"], order
        assert json.loads(rows[0].dnssec_scan_json)["ns_queried"] == CHILD2

    # beside a valid signed server: that server's keys only, no disagreement
    for order in ([CHILD, CHILD2], [CHILD2, CHILD]):
        world = DnsWorld({ZONE: order}, {(CHILD, "DNSKEY"): [TRUNCATED],
                                         (CHILD2, "DNSKEY"): "signed"})
        rows = world.scan([ZONE])
        assert len([r for r in rows if r.service_detail.startswith("dnskey:")]) == 1
        data = _scan_json(rows)
        assert data["ns_queried"] == CHILD2
        assert [k["tag"] for k in data["dnskeys"]] == [TAG_A]
        assert data["ns_disagreement"] is None


def test_not_checked_row_for_both_checks_reads_plainly():
    from quirk.engine.findings_evaluator import derive_report_findings
    world = _world({(PIP, "DS"): "timeout"}, {(CHILD, "A"): "servfail"}, clock=FakeClock())
    [row] = _not_checked_rows(world.scan([ZONE], 10))
    [f] = [f for f in derive_report_findings([row]) if f["title"] == "DNSSEC checks not completed"]
    assert f["recommendation"].endswith("so that the DS and NSEC checks can be completed.")
    assert "DS, NSEC" not in f["recommendation"]


def test_several_servers_failing_the_chain_are_all_named():
    ip3 = "10.0.0.3"
    world = DnsWorld({ZONE: [CHILD, CHILD2, ip3], PARENT: [PIP]},
                     {(CHILD, "DNSKEY"): [DNSKEY_A], (CHILD2, "DNSKEY"): [DNSKEY_B],
                      (ip3, "DNSKEY"): "empty", (PIP, "DS"): [_ds(TAG_A)]})
    rows = world.scan([ZONE])
    assert _scan_json(rows)["chain_broken_at"] == [CHILD2, ip3]
    rep, dash = _chain_findings(rows)
    assert rep[0]["description"] == dash[0].description
    assert rep[0]["description"].endswith(
        f"The DS records match the keys of the other nameservers that answered but not those of {CHILD2}, {ip3}: "
        "they serve keys that no DS record matches, or answer without DNSSEC keys. "
        "A resolver that asks one of them cannot validate this zone.")


@pytest.mark.parametrize("zone, probe", [
    (".", "_quirk_probe_."), ("example.test.", "_quirk_probe_.example.test."),
    ("example.test", "_quirk_probe_.example.test"),
])
def test_nsec_probe_name_is_valid_for_every_target_spelling(monkeypatch, zone, probe):
    """276-07: the root became "_quirk_probe_..", an empty label, so its probe
    was never sent (seen live against the real root servers)."""
    import dns.name
    from quirk.scanner import dnssec_scanner as ds

    asked = []
    monkeypatch.setattr(ds, "_query_rrset",
                        lambda name, *a, **k: asked.append(name))
    ds._detect_nsec(zone, ["10.0.0.1"], 53, None, time.monotonic() + 5)
    assert [dns.name.from_text(n) for n in asked] == [dns.name.from_text(probe)]


@pytest.mark.parametrize("resolver", PATHS)
def test_a_broken_chain_is_found_behind_a_validating_resolver(resolver):
    """D-34: a validating resolver answers SERVFAIL for exactly the zones whose
    chain is broken, so without checking disabled the finding could never appear
    there (seen live with dnssec-failed.org)."""
    world = DnsWorld(
        {"example": ["10.0.1.1"], "zone.example": ["10.0.0.1"]},
        {("10.0.0.1", "DNSKEY"): "signed",
         ("10.0.1.1", "DS"): ["12345 13 2 " + "AB" * 32]},
        bogus=["zone.example"])
    from quirk.scanner.target_outcome import OUTCOME_ANSWERED

    outcomes = TargetOutcomes(["zone.example"])
    rows = world.scan(["zone.example"], resolver=resolver, outcomes=outcomes)
    assert "ds-chain-broken" in [r.service_detail for r in rows]
    assert outcomes.items["zone.example"][0][0] == OUTCOME_ANSWERED


def test_a_servfail_that_survives_checking_disabled_is_unreachable():
    """D-34: the retry changes nothing for a zone that really does not resolve."""
    world = DnsWorld({"zone.example": ["10.0.0.1"]}, ns_failures={"zone.example": "servfail"})
    from quirk.scanner.target_outcome import OUTCOME_UNREACHABLE

    outcomes = TargetOutcomes(["zone.example"])
    assert world.scan(["zone.example"], outcomes=outcomes) == []
    assert outcomes.items["zone.example"][0][0] == OUTCOME_UNREACHABLE
    assert [c[2] for c in world.calls] == ["NS", "NS"]
