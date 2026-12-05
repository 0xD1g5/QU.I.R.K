"""Phase 249 CFG-05 (D-14 / A-03): CIDR ranges and hostnames in
``targets.exclude_ips`` work at both expander sites via one shared matcher."""
import logging
from types import SimpleNamespace

from quirk.scanner import target_expander
from quirk.scanner.target_expander import (
    _expand_and_dedup_hosts,
    build_exclude_matcher,
    expand_targets,
)


def _cfg(fqdns=(), cidrs=(), include_ips=(), exclude_ips=()):
    return SimpleNamespace(
        targets=SimpleNamespace(
            fqdns=list(fqdns),
            cidrs=list(cidrs),
            include_ips=list(include_ips),
            exclude_ips=list(exclude_ips),
        ),
        scan=SimpleNamespace(ports_tls=[443]),
        connectors=SimpleNamespace(enable_modbus=False),
    )


def _hosts(cfg):
    return {h for h, _ in expand_targets(cfg)}


def test_cidr_exclude_removes_all_four():
    base = dict(cidrs=["10.0.0.0/29"], include_ips=["10.0.0.0", "10.0.0.3"])
    control = _hosts(_cfg(**base))
    assert {"10.0.0.0", "10.0.0.1", "10.0.0.2", "10.0.0.3"} <= control
    got = _hosts(_cfg(exclude_ips=["10.0.0.0/30"], **base))
    assert got == {"10.0.0.4", "10.0.0.5", "10.0.0.6"}
    # nmap expander path agrees
    out = set(_expand_and_dedup_hosts(["10.0.0.0/29", "10.0.0.0", "10.0.0.3"], ["10.0.0.0/30"]))
    assert out == {"10.0.0.4", "10.0.0.5", "10.0.0.6"}


def test_ipv6_range_exclude():
    inc = [f"2001:db8::{i}" for i in range(5)]
    got = _hosts(_cfg(include_ips=inc, exclude_ips=["2001:db8::/126"]))
    assert got == {"2001:db8::4"}


def test_bare_address_and_host_bits():
    got = _hosts(_cfg(include_ips=["10.0.0.5", "10.0.0.6", "10.0.1.1"], exclude_ips=["10.0.0.5"]))
    assert got == {"10.0.0.6", "10.0.1.1"}
    got = _hosts(_cfg(include_ips=["10.0.0.5", "10.0.0.6", "10.0.1.1"], exclude_ips=["10.0.0.5/24"]))
    assert got == {"10.0.1.1"}


def test_hostname_exclude_matches_everywhere(caplog):
    with caplog.at_level(logging.WARNING):
        got = _hosts(_cfg(fqdns=["a.example", "B.example"], exclude_ips=["b.example"]))
        assert got == {"a.example"}
        out = list(_expand_and_dedup_hosts(["a.example", "B.example"], ["b.example"]))
    assert out == ["a.example"]
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_invalid_cidr_warns_and_is_ignored(caplog):
    with caplog.at_level(logging.WARNING):
        got = _hosts(_cfg(include_ips=["10.0.0.1"], exclude_ips=["10.0.0.0/33"]))
    assert got == {"10.0.0.1"}
    warns = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warns) == 1
    assert "10.0.0.0/33" in warns[0].getMessage()


def test_matcher_unit():
    m = build_exclude_matcher(["10.0.0.0/30", "host.x"])
    assert m("10.0.0.3") is True
    assert m("10.0.0.4") is False
    assert m("HOST.x") is True
    assert m("::1") is False
    assert callable(target_expander.build_exclude_matcher)


def test_run_scan_filter_excludes_uses_shared_matcher():
    """Phase 249 A-03: run_scan._filter_excludes drops CIDR members and
    case-insensitive hostnames, like expand_targets."""
    import run_scan

    pairs = [("10.0.0.1", 443), ("10.0.0.9", 443), ("h.example", 443)]
    assert run_scan._filter_excludes(pairs, ["10.0.0.0/30", "H.example"]) == [
        ("10.0.0.9", 443)
    ]
    assert run_scan._filter_excludes(pairs, []) == pairs
