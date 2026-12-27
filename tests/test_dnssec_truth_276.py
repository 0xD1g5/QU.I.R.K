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
        assert [r.service_detail for r in rows] == ["unsigned-zone"], perm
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
    assert probe[0][3] >= (1 - ds._DNSKEY_STAGE_SHARE) * total - 1e-6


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
