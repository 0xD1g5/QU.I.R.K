"""Tests for quirk/util/target_trust.py — Phase 143 / TAIL-02.

Covers the allowlist matcher (``is_target_trusted``) and the single CLI-side
enforcement chokepoint (``enforce_trusted_targets``), per D-03 (empty =
allow-all) and D-06 (exact host/IP + CIDR containment only, no wildcards).
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from quirk.util.target_trust import RC_NOT_IN_ALLOWLIST, enforce_trusted_targets, is_target_trusted


def test_empty_allowlist_allows_all():
    """D-03: an empty/absent trusted_targets list allows everything."""
    result = is_target_trusted("1.2.3.4", [])
    assert result.ok is True


def test_exact_and_cidr_matching():
    """D-06: exact string membership and CIDR containment both match."""
    exact = is_target_trusted("host.example.com", ["host.example.com"])
    assert exact.ok is True

    cidr_match = is_target_trusted("10.0.0.5", ["10.0.0.0/24"])
    assert cidr_match.ok is True

    cidr_miss = is_target_trusted("192.168.9.9", ["10.0.0.0/24"])
    assert cidr_miss.ok is False
    assert cidr_miss.reason == RC_NOT_IN_ALLOWLIST


def test_cli_entry_point_enforces():
    """enforce_trusted_targets() raises for out-of-allowlist CLI targets, is a
    no-op when trusted_targets is empty (D-03)."""
    cfg = SimpleNamespace(
        security=SimpleNamespace(trusted_targets=["10.0.0.0/24"]),
        targets=SimpleNamespace(fqdns=[], cidrs=["192.168.9.0/24"]),
    )
    with pytest.raises(ValueError):
        enforce_trusted_targets(cfg)

    cfg_open = SimpleNamespace(
        security=SimpleNamespace(trusted_targets=[]),
        targets=SimpleNamespace(fqdns=["anything.example.com"], cidrs=[]),
    )
    enforce_trusted_targets(cfg_open)  # must not raise


def test_enforce_trusted_targets_rejects_out_of_allowlist_broker_host():
    """T-190-01 (Phase 190): a connectors.broker_targets host outside the
    allowlist is rejected by the same chokepoint as targets.fqdns/cidrs."""
    cfg = SimpleNamespace(
        security=SimpleNamespace(trusted_targets=["10.0.0.0/24"]),
        targets=SimpleNamespace(fqdns=[], cidrs=[]),
        connectors=SimpleNamespace(broker_targets=["evil.example.com:29092"]),
    )
    with pytest.raises(ValueError):
        enforce_trusted_targets(cfg)


def test_enforce_trusted_targets_allows_in_allowlist_broker_host():
    cfg = SimpleNamespace(
        security=SimpleNamespace(trusted_targets=["kafka.internal"]),
        targets=SimpleNamespace(fqdns=[], cidrs=[]),
        connectors=SimpleNamespace(broker_targets=["kafka.internal:29092"]),
    )
    enforce_trusted_targets(cfg)  # must not raise


def test_enforce_trusted_targets_empty_allowlist_allows_broker_host():
    """D-03: empty allowlist is allow-all, including for broker_targets hosts."""
    cfg = SimpleNamespace(
        security=SimpleNamespace(trusted_targets=[]),
        targets=SimpleNamespace(fqdns=[], cidrs=[]),
        connectors=SimpleNamespace(broker_targets=["anything.example.com:29092"]),
    )
    enforce_trusted_targets(cfg)  # must not raise


def test_enforce_trusted_targets_unchanged_with_no_broker_targets():
    """Backward compatibility: cfg with no connectors attribute at all behaves
    exactly as before (no AttributeError, no behavior change)."""
    cfg = SimpleNamespace(
        security=SimpleNamespace(trusted_targets=["10.0.0.0/24"]),
        targets=SimpleNamespace(fqdns=[], cidrs=["10.0.0.0/24"]),
    )
    enforce_trusted_targets(cfg)  # must not raise; no connectors attr present


# ---------------------------------------------------------------------------
# Phase 225.1 / SECH-03 (D-07, D-26): include_ips + dispositioned connector hosts
# ---------------------------------------------------------------------------
import dataclasses

from quirk.util import target_trust as _tt


def _table():
    return getattr(_tt, "CONNECTOR_HOST_FIELD_DISPOSITION", {})


_CHECK_FIELDS = sorted(k for k, v in _table().items() if v == "check")


def _cfg(trusted, connectors=None, include_ips=None):
    targets = SimpleNamespace(fqdns=[], cidrs=[])
    if include_ips is not None:
        targets.include_ips = include_ips
    return SimpleNamespace(
        security=SimpleNamespace(trusted_targets=trusted),
        targets=targets,
        connectors=SimpleNamespace(**(connectors or {})),
    )


def test_include_ips_is_checked():
    with pytest.raises(ValueError):
        enforce_trusted_targets(_cfg(["127.0.0.1"], include_ips=["127.0.0.2"]))
    enforce_trusted_targets(_cfg(["127.0.0.1"], include_ips=["127.0.0.1"]))


def test_check_fields_not_empty():
    assert len(_CHECK_FIELDS) >= 10


@pytest.mark.parametrize("field_name", _CHECK_FIELDS)
def test_untrusted_connector_field_refused_and_named(field_name):
    value = "untrusted.invalid"
    cfg = _cfg(["trusted.invalid"], {field_name: [value] if field_name.endswith("s") else value})
    with pytest.raises(ValueError, match=field_name):
        enforce_trusted_targets(cfg)


@pytest.mark.parametrize("field_name", _CHECK_FIELDS)
def test_trusted_connector_field_passes(field_name):
    cfg = _cfg(["trusted.invalid"], {field_name: ["trusted.invalid"] if field_name.endswith("s") else "trusted.invalid"})
    enforce_trusted_targets(cfg)


def test_disabled_connector_still_checked():
    cfg = _cfg(["t.example"], {"enable_jwt": False, "jwt_targets": ["https://evil.example/x"]})
    with pytest.raises(ValueError, match="jwt_targets"):
        enforce_trusted_targets(cfg)


def test_unparseable_checked_whole_and_fails_closed():
    cfg = _cfg(["t.example"], {"saml_targets": ["not a host!!"]})
    with pytest.raises(ValueError):
        enforce_trusted_targets(cfg)


def test_empty_allowlist_allows_connector_hosts():
    enforce_trusted_targets(_cfg([], {"jwt_targets": ["evil.example"]}))


@pytest.mark.parametrize(
    "ref,host",
    [
        ("registry.internal:5000/app:1", "registry.internal"),
        ("localhost/app", "localhost"),
        ("ghcr.io/org/app", "ghcr.io"),
        ("nginx:1.25", None),
        ("library/nginx", None),
        ("[2001:db8::1]:5000/x", "2001:db8::1"),
        ("registry:a.example/x", _tt.AMBIGUOUS_TARGET),
        ("a.example:5000:6000/x", _tt.AMBIGUOUS_TARGET),
        # 5.29.3 (W3): read the registry after the user part, as the scanner does.
        ("a/b:SECRET@reg.example:5000/x", "reg.example"),
        ("u:SECRET@reg.example/x", "reg.example"),
        ("robot@ghcr.io/org/app", "ghcr.io"),
        ("ghcr.io/org/app@sha256:abcd", "ghcr.io"),
    ],
    ids=[f"r{i:02d}" for i in range(12)],
)
def test_registry_host(ref, host):
    assert _tt._registry_host(ref) == host


@pytest.mark.parametrize("ref", ["registry:a.example/x", "a.example:5000:6000/x"])
def test_container_registry_not_one_host_is_refused(ref):
    pairs = _tt.connector_host_values({"container_targets": [ref]})
    assert [h for _f, h in pairs] == [_tt.AMBIGUOUS_TARGET]
    with pytest.raises(ValueError, match="connectors.container_targets") as exc:
        enforce_trusted_targets(_cfg(["t.example"], {"container_targets": [ref]}))
    assert "does not read as exactly one host and port" in str(exc.value)


def test_container_registry_host_checked():
    with pytest.raises(ValueError, match="container_targets"):
        enforce_trusted_targets(_cfg(["t.example"], {"container_targets": ["evil.example/app:1"]}))
    enforce_trusted_targets(_cfg(["t.example"], {"container_targets": ["nginx:1.25"]}))


def test_container_registry_after_slash_user_part_is_checked():
    # 5.29.3 (W3): "a/b:S@evil.example/x" read "a" as a bare first segment
    # (default registry, unchecked); the scanner reads evil.example.
    with pytest.raises(ValueError, match="container_targets"):
        enforce_trusted_targets(
            _cfg(["t.example"], {"container_targets": ["a/b:S@evil.example/x"]})
        )


def test_dnssec_dispositions():
    t = _table()
    assert t["dnssec_targets"] == "check"
    assert t["dnssec_resolver"].startswith("exempt: ")


def test_every_host_shaped_connector_field_is_dispositioned():
    """Run-time walk of EVERY ConnectorsCfg field (no name-suffix filter): each
    one is either a dispositioned host field or an explicit non-host field with
    a reason, never both, and neither table names a field that does not exist."""
    from quirk.config import ConnectorsCfg

    names = [f.name for f in dataclasses.fields(ConnectorsCfg)]
    print("ConnectorsCfg fields walked:", len(names))
    assert len(names) >= 60, names
    host = _table()
    non_host = getattr(_tt, "CONNECTOR_NON_HOST_FIELDS", {})
    unclassified = [n for n in names if n not in host and n not in non_host]
    both = sorted(set(host) & set(non_host))
    stale = sorted((set(host) | set(non_host)) - set(names))
    bad = [
        n for n, v in host.items()
        if not (
            v in ("check", "check-registry", "check-kubeconfig")
            or (v.startswith("exempt: ") and v[8:].strip())
        )
    ]
    no_reason = [n for n, v in non_host.items() if not str(v).strip()]
    assert not unclassified, f"unclassified ConnectorsCfg fields: {unclassified}"
    assert not both, f"classified as both host and non-host: {both}"
    assert not stale, f"classification names fields ConnectorsCfg does not have: {stale}"
    assert not bad, f"malformed dispositions: {bad}"
    assert not no_reason, f"non-host fields without a reason: {no_reason}"


def test_azure_keyvault_urls_hosts_are_checked():
    assert _table()["azure_keyvault_urls"] == "check"
    with pytest.raises(ValueError, match="azure_keyvault_urls"):
        enforce_trusted_targets(
            _cfg(["vault.example"], {"azure_keyvault_urls": ["https://elsewhere.example/"]})
        )
    enforce_trusted_targets(
        _cfg(["vault.example"], {"azure_keyvault_urls": ["https://vault.example/"]})
    )


def _kubeconfig(tmp_path, *servers):
    clusters = "".join(
        f"- name: c{i}\n  cluster:\n    server: {srv}\n" for i, srv in enumerate(servers)
    )
    path = tmp_path / "kubeconfig"
    path.write_text("apiVersion: v1\nkind: Config\nclusters:\n" + clusters)
    return str(path)


def test_kubeconfig_cluster_servers_are_checked(tmp_path):
    assert _table()["k8s_kubeconfig"] == "check-kubeconfig"
    good = _kubeconfig(tmp_path, "https://api.trusted.example:6443")
    enforce_trusted_targets(_cfg(["api.trusted.example"], {"k8s_kubeconfig": good}))
    mixed = _kubeconfig(tmp_path, "https://api.trusted.example:6443", "https://10.9.9.9:6443")
    with pytest.raises(ValueError, match="k8s_kubeconfig"):
        enforce_trusted_targets(_cfg(["api.trusted.example"], {"k8s_kubeconfig": mixed}))


@pytest.mark.parametrize(
    "server", ["https://u@api.trusted.example:6443", "ftp://api.trusted.example"], ids=["k00", "k01"]
)
def test_kubeconfig_server_not_one_host_is_refused(tmp_path, server):
    path = _kubeconfig(tmp_path, server)
    with pytest.raises(ValueError) as exc:
        enforce_trusted_targets(_cfg(["api.trusted.example"], {"k8s_kubeconfig": path}))
    msg = str(exc.value)
    assert "connectors.k8s_kubeconfig" in msg
    assert "does not read as exactly one host and port" in msg


def test_kubeconfig_cluster_without_server_is_checked_as_the_path(tmp_path):
    path = tmp_path / "kubeconfig"
    path.write_text(
        "apiVersion: v1\nkind: Config\nclusters:\n"
        "- name: a\n  cluster:\n    server: https://api.trusted.example:6443\n"
        "- name: b\n  cluster: {}\n"
    )
    with pytest.raises(ValueError, match="k8s_kubeconfig"):
        enforce_trusted_targets(_cfg(["api.trusted.example"], {"k8s_kubeconfig": str(path)}))


@pytest.mark.parametrize("shape", ["missing", "directory", "not-yaml", "no-clusters"])
def test_unusable_kubeconfig_fails_closed(tmp_path, shape):
    path = tmp_path / "kc"
    if shape == "directory":
        path.mkdir()
    elif shape == "not-yaml":
        path.write_text("clusters: [unclosed\n")
    elif shape == "no-clusters":
        path.write_text("apiVersion: v1\nkind: Config\n")
    with pytest.raises(ValueError, match="k8s_kubeconfig"):
        enforce_trusted_targets(_cfg(["api.trusted.example"], {"k8s_kubeconfig": str(path)}))


def test_kubeconfig_not_read_when_allowlist_empty(tmp_path):
    enforce_trusted_targets(_cfg([], {"k8s_kubeconfig": str(tmp_path / "absent")}))


# ---------------------------------------------------------------------------
# Phase 239 plan 03: TRUST-01 (D-06 gate element rule) and TRUST-03 (D-12..D-15)
# ---------------------------------------------------------------------------
# Non-ASCII zone-id IP literals, written with escapes (neutral ids on purpose).
R16_STRINGS = (
    "fe80::1%\u0131.attacker.example",
    "fe80::1%en\u0131",
    "::ffff:1.2.3.4%\u00e9",
)
R16_IDS = ["dotted-zone", "suffix-zone", "v4mapped-zone"]
_NON_ASCII_ALLOWLIST = ["fe80::/10", "::ffff:0:0/96"]


@pytest.mark.parametrize("target", R16_STRINGS, ids=R16_IDS)
def test_non_ascii_ip_literal_refused(target):
    from quirk.util import target_trust as _tt

    result = is_target_trusted(target, _NON_ASCII_ALLOWLIST)
    assert result.ok is False
    assert result.reason == _tt.RC_NON_ASCII_IP_LITERAL


@pytest.mark.parametrize("target", R16_STRINGS, ids=R16_IDS)
def test_non_ascii_ip_literal_refused_even_if_listed_exactly(target):
    from quirk.util import target_trust as _tt

    result = is_target_trusted(target, [target, "fe80::/10"])
    assert result.ok is False
    assert result.reason == _tt.RC_NON_ASCII_IP_LITERAL


def test_ascii_zone_id_still_passes():
    assert is_target_trusted("fe80::1%en0", ["fe80::/10"]).ok is True


@pytest.mark.parametrize("target", R16_STRINGS, ids=R16_IDS)
def test_non_ascii_ip_literal_passes_when_allowlist_empty(target):
    assert is_target_trusted(target, []).ok is True


def test_non_ascii_url_form_refused_via_enforce():
    cfg = _cfg(["fe80::/10"], {"jwt_targets": ["https://[fe80::1%\u0131.x]:389"]})
    with pytest.raises(ValueError) as exc:
        enforce_trusted_targets(cfg)
    msg = str(exc.value)
    assert "non-ASCII" in msg and "jwt_targets" in msg
    assert "is not in the trusted-targets allowlist" not in msg


@pytest.mark.parametrize("shape", [{"dc01.evil.example": 1}, 123, None],
                         ids=["mapping-no-host", "int", "none"])
def test_unreadable_check_element_refused_and_named(shape):
    cfg = _cfg(["trusted.invalid"], {"jwt_targets": [shape]})
    with pytest.raises(ValueError, match="jwt_targets") as exc:
        enforce_trusted_targets(cfg)
    assert "no readable host" in str(exc.value)


def test_unreadable_pairs_emitted():
    from quirk.util.target_trust import connector_host_values

    pairs = connector_host_values({"jwt_targets": [{"dc01.evil.example": 1}, 123, None, "", "  "]})
    assert pairs == [("jwt_targets", None)] * 3


def test_empty_elements_still_pass():
    enforce_trusted_targets(_cfg(["trusted.invalid"], {"jwt_targets": ["", "  "]}))


def test_unreadable_passes_when_allowlist_empty():
    enforce_trusted_targets(_cfg([], {"jwt_targets": [123]}))


def test_container_non_str_element_refused():
    with pytest.raises(ValueError, match="container_targets"):
        enforce_trusted_targets(_cfg(["trusted.invalid"], {"container_targets": [123]}))


def test_container_registryless_ref_still_passes():
    enforce_trusted_targets(_cfg(["trusted.invalid"], {"container_targets": ["nginx:1.25"]}))


@pytest.mark.parametrize("value", [None, 123, {"a": 1}], ids=["none", "int", "mapping"])
def test_is_target_trusted_non_str_never_raises(value):
    from quirk.util import target_trust as _tt

    result = is_target_trusted(value, ["trusted.invalid"])
    assert result.ok is False
    assert result.reason == _tt.RC_UNREADABLE_TARGET
    assert isinstance(result.redacted_preview, str)


def test_refusal_message_default_branch_byte_identical():
    from quirk.util import target_trust as _tt

    r = _tt.ValidationResult(False, RC_NOT_IN_ALLOWLIST, "x.invalid")
    assert _tt.refusal_message(r) == (
        "Target 'x.invalid' is not in the trusted-targets allowlist "
        "(security.trusted_targets in config.yaml)."
    )
    assert _tt.refusal_message(r, "jwt_targets") == (
        "Target 'x.invalid' (connectors.jwt_targets) is not in the trusted-targets "
        "allowlist (security.trusted_targets in config.yaml)."
    )


def test_refusal_message_used_at_every_site():
    import ast
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    files = [
        "quirk/util/target_trust.py",
        "quirk/dashboard/api/routes/jobs.py",
        "quirk/dashboard/api/routes/schedules.py",
        "quirk/cli/schedule_cmd.py",
    ]
    assert len(files) == 4
    for rel in files:
        src = (root / rel).read_text(encoding="utf-8")
        assert "refusal_message(" in src, rel
        tree = ast.parse(src)
        allowed = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "refusal_message":
                allowed.update(id(n) for n in ast.walk(node))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and ("trusted-targets allowlist" in node.value
                     or "is not in the trusted-targets" in node.value)
            ):
                assert id(node) in allowed, f"{rel}:{node.lineno} formats the refusal text locally"


@pytest.mark.parametrize(
    "entries",
    [[10], [True], [False], [1.5], ["10.0.0.0/8", 10]],
    ids=["int", "true", "false", "float", "mixed"],
)
@pytest.mark.parametrize("target", ["10.1.1.1", "localhost", "ambiguous"])
def test_non_string_allowlist_entry_refused_with_code(entries, target):
    from quirk.util import target_trust as _tt

    host = _tt.AMBIGUOUS_TARGET if target == "ambiguous" else target
    result = _tt.is_target_trusted(host, entries)
    assert result.ok is False
    assert result.reason == _tt.RC_INVALID_ALLOWLIST_ENTRY


def test_empty_allowlist_and_string_allowlist_unchanged():
    assert is_target_trusted("10.1.1.1", []).ok
    assert is_target_trusted("10.1.1.1", ["10.0.0.0/8"]).ok
    assert not is_target_trusted("11.1.1.1", ["10.0.0.0/8"]).ok


def test_enforce_non_string_allowlist_entry_raises_refusal():
    from quirk.util import target_trust as _tt

    cfg = _cfg(False)
    cfg.targets.fqdns = ["a.example"]
    expected = _tt.refusal_message(
        _tt.ValidationResult(False, _tt.RC_INVALID_ALLOWLIST_ENTRY, "")
    )
    with pytest.raises(ValueError) as excinfo:
        enforce_trusted_targets(cfg)
    assert str(excinfo.value) == expected
    assert "not a host name, IP address or CIDR string" in expected
