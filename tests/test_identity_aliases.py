"""Phase 249-02: one-hop alias normaliser (D-07)."""

from quirk.util.identity_aliases import alias_host, validate_alias_map


def test_plain_map_passes():
    assert validate_alias_map({"10.0.0.4": "10.0.0.5"}) == ({"10.0.0.4": "10.0.0.5"}, [])


def test_self_map_dropped():
    m, w = validate_alias_map({"a": "a"})
    assert m == {} and len(w) == 1 and "'a'" in w[0] and "maps to itself" in w[0]


def test_chain_dropped_tail_kept():
    m, w = validate_alias_map({"a": "b", "b": "c"})
    assert m == {"b": "c"}
    assert len(w) == 1 and "'a'" in w[0] and "'b'" in w[0] and "chains are not followed" in w[0]


def test_cycle_dropped():
    m, w = validate_alias_map({"a": "b", "b": "a"})
    assert m == {} and len(w) == 2 and all("cycle" in x for x in w)


def test_ip_canonicalisation():
    m, _ = validate_alias_map({"2001:DB8::1": "2001:DB8::2", "010.0.0.4": "x"})
    assert m["2001:db8::1"] == "2001:db8::2"
    assert m["010.0.0.4"] == "x"


def test_never_raises_on_odd_input():
    assert validate_alias_map(None) == ({}, [])
    assert validate_alias_map(["a"]) == ({}, [])
    m, _ = validate_alias_map({"a": None, "b": {"x": 1}, 3: "c", "": "d", "e": ["f"]})
    assert m == {"3": "c"}


def test_alias_host_one_hop_and_passthrough():
    m = {"10.0.0.4": "10.0.0.5"}
    assert alias_host("10.0.0.4", m) == "10.0.0.5"
    assert alias_host("x", m) == "x"
    assert alias_host("x", None) == "x"
    assert alias_host(None, m) is None


def test_hostname_key_case_insensitive():
    assert alias_host("WEB01.corp", {"web01.corp": "10.0.0.9"}) == "10.0.0.9"


def test_one_hop_even_for_unvalidated_chain():
    assert alias_host("a", {"a": "b", "b": "c"}) == "b"
