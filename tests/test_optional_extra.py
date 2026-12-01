"""Phase 45 / Plan 02: unit tests for the centralized optional-extra registry + probe.

Tests lock in the registry shape (which extras are covered, motion+redis omitted),
the install-hint contract (every advisory contains the literal `pip install
quirk[<extra>]` invocation), and probe semantics (config-disabled = silent;
extra-available = silent; one advisory per skipped scanner).
"""
from __future__ import annotations

import inspect
from types import SimpleNamespace
from unittest.mock import patch


# ---------------------------------------------------------------------------
# Test 1 — registry covers identity/db/cloud/dashboard; motion + redis omitted
# ---------------------------------------------------------------------------
def test_registry_omits_motion_and_redis():
    from quirk.util.optional_extra import REGISTRY

    extras = {entry.extra for entry in REGISTRY}
    assert "identity" in extras
    assert "db" in extras
    assert "cloud" in extras
    assert "dashboard" in extras
    # Q1: motion intentionally omitted (Phase 41 inline calls remain authoritative).
    assert "motion" not in extras
    # Q3: redis covered transitively; no standalone entry.
    assert "redis" not in extras


# ---------------------------------------------------------------------------
# Test 2 — every install_hint contains the literal `pip install 'quirk-scanner[<extra>]'`
#           (binary-only extras are exempt — they have no pip package)
# ---------------------------------------------------------------------------
def test_all_hints_contain_pip_install_literal():
    from quirk.util.optional_extra import REGISTRY

    for entry in REGISTRY:
        # Binary-only extras (modules=()) have no pip package — their install_hint
        # contains system-package instructions instead (Phase 47 / D-08).
        if not entry.modules:
            continue
        literal = f"pip install 'quirk-scanner[{entry.extra}]'"
        assert literal in entry.install_hint, (
            f"entry {entry.extra!r} hint missing literal {literal!r}: "
            f"{entry.install_hint!r}"
        )
        assert f"pip install quirk[{entry.extra}]" not in entry.install_hint, (
            f"entry {entry.extra!r} hint names the unrelated 'quirk' PyPI project"
        )


# ---------------------------------------------------------------------------
# Test 3 — is_extra_available uses find_spec (no actual import)
# ---------------------------------------------------------------------------
def test_is_extra_available_uses_find_spec():
    from quirk.util import optional_extra

    # All None → identity unavailable.
    with patch.object(optional_extra, "find_spec", return_value=None):
        assert optional_extra.is_extra_available("identity") is False

    # Non-None spec for every probed module → db available.
    fake_spec = object()
    with patch.object(optional_extra, "find_spec", return_value=fake_spec):
        assert optional_extra.is_extra_available("db") is True


# ---------------------------------------------------------------------------
# Test 4 — probe emits exactly one advisory per missing extra whose flag is on
# ---------------------------------------------------------------------------
def _make_cfg(**enable_flags):
    """Build a duck-typed cfg with cfg.connectors.enable_<flag> attributes."""
    connectors = SimpleNamespace(**enable_flags)
    return SimpleNamespace(connectors=connectors)


def test_probe_emits_one_advisory_per_missing_extra():
    from quirk.util import optional_extra

    cfg = _make_cfg(
        enable_kerberos=True,
        enable_db=True,
        pg_targets=["db.example.test"],
        enable_gcp=False,
        enable_k8s=False,
        enable_vault=False,
    )
    error_endpoints = []

    # Every module unavailable.
    with patch.object(optional_extra, "find_spec", return_value=None):
        optional_extra.probe_missing_extras(cfg, error_endpoints)

    # identity + db enabled-and-missing ⇒ 2 advisories.
    # dashboard has enabled_attrs=() (always probe) ⇒ +1 advisory = 3 total.
    advisories_by_label = {ep.host: ep for ep in error_endpoints}
    assert "kerberos_scanner" in advisories_by_label
    assert "db_connector" in advisories_by_label
    # cloud must NOT advise (all gating flags False).
    assert "cloud_connectors" not in advisories_by_label

    for ep in error_endpoints:
        assert ep.protocol == "ADVISORY"
        assert ep.scan_error_category == "missing_extra"

    # Hint literals.
    assert "pip install 'quirk-scanner[identity]'" in advisories_by_label["kerberos_scanner"].scan_error
    assert "pip install 'quirk-scanner[db]'" in advisories_by_label["db_connector"].scan_error


# ---------------------------------------------------------------------------
# Test 5 — config-disabled scanners stay silent (D-08)
# ---------------------------------------------------------------------------
def test_probe_silent_when_scanner_disabled():
    from quirk.util import optional_extra

    cfg = _make_cfg(
        enable_kerberos=False,
        enable_db=False,
        enable_gcp=False,
        enable_k8s=False,
        enable_vault=False,
    )
    error_endpoints = []

    with patch.object(optional_extra, "find_spec", return_value=None):
        optional_extra.probe_missing_extras(cfg, error_endpoints)

    # Only the dashboard entry (enabled_attrs=()) probes unconditionally.
    labels = [ep.host for ep in error_endpoints]
    assert "kerberos_scanner" not in labels
    assert "db_connector" not in labels
    assert "cloud_connectors" not in labels


# ---------------------------------------------------------------------------
# Test 6 — when extra is available, no advisory
# ---------------------------------------------------------------------------
def test_probe_silent_when_extra_available():
    from quirk.util import optional_extra

    cfg = _make_cfg(
        enable_kerberos=False,
        enable_db=True,
        enable_gcp=False,
        enable_k8s=False,
        enable_vault=False,
    )
    error_endpoints = []

    fake_spec = object()
    with patch.object(optional_extra, "find_spec", return_value=fake_spec):
        optional_extra.probe_missing_extras(cfg, error_endpoints)

    # All modules importable ⇒ zero advisories (incl. dashboard).
    assert len(error_endpoints) == 0


# ---------------------------------------------------------------------------
# Test 7 — INSTALL-01: probe never raises ImportError when extras absent
# ---------------------------------------------------------------------------
def test_no_importerror_when_extras_missing():
    from quirk.util import optional_extra

    cfg = _make_cfg(
        enable_kerberos=True,
        enable_db=True,
        enable_gcp=True,
        enable_k8s=True,
        enable_vault=True,
    )
    error_endpoints = []

    with patch.object(optional_extra, "find_spec", return_value=None):
        # Must not raise.
        optional_extra.probe_missing_extras(cfg, error_endpoints)


# ---------------------------------------------------------------------------
# Test 8 — run_scan.main wires probe exactly once + Phase 41 inline calls intact
# ---------------------------------------------------------------------------
def test_probe_invoked_in_run_scan_main():
    """run_scan.main() invokes probe_missing_extras exactly once after
    error_endpoints init. Asserts the call site exists by reading the source."""
    import run_scan

    src = inspect.getsource(run_scan)
    # Probe import must be present.
    assert "from quirk.util.optional_extra import probe_missing_extras" in src
    # Call must appear exactly once (not double-wired).
    assert src.count("probe_missing_extras(cfg, error_endpoints)") == 1
    # Existing Phase 41 inline advisories MUST still be present (D-11).
    # Phase 242-12 split these calls across lines (keyword message=); match
    # the call shape, not one line's formatting.
    import re as _re
    assert _re.search(r'_emit_missing_extra_advisory\(\s*"email_scanner",\s*"motion"', src)
    assert _re.search(r'_emit_missing_extra_advisory\(\s*"broker_scanner",\s*"motion"', src)


# ---------------------------------------------------------------------------
# Task 1 (47-02) — binary field + nmap registry entry + binary probe semantics
# ---------------------------------------------------------------------------

def test_binary_field_default_is_none():
    """OptionalExtra.binary defaults to None (backward-compat: existing 4 entries unchanged)."""
    from quirk.util.optional_extra import OptionalExtra

    entry = OptionalExtra(
        extra="x",
        modules=("y",),
        scanner_label="z",
        install_hint="hint with `pip install 'quirk-scanner[x]'`",
        enabled_attrs=(),
    )
    assert entry.binary is None


def test_nmap_registry_entry_present():
    """REGISTRY must contain exactly one entry with extra=='nmap', binary=='nmap',
    modules==(), enabled_attrs==('enable_nmap',), and install_hint containing
    the literal substring 'install nmap' (D-08)."""
    from quirk.util.optional_extra import REGISTRY

    nmap_entries = [e for e in REGISTRY if e.extra == "nmap"]
    assert len(nmap_entries) == 1, (
        f"Expected exactly 1 nmap entry in REGISTRY, found {len(nmap_entries)}"
    )
    entry = nmap_entries[0]
    assert entry.binary == "nmap"
    assert entry.modules == ()
    assert entry.enabled_attrs == ("enable_nmap",)
    assert "install nmap" in entry.install_hint, (
        f"nmap install_hint missing 'install nmap': {entry.install_hint!r}"
    )


def test_nmap_binary_missing_emits_advisory():
    """DISCOVER-02: when enable_nmap=True and shutil.which('nmap') returns None,
    probe_missing_extras appends one ADVISORY with host='nmap_discovery',
    protocol='ADVISORY', scan_error_category='missing_extra'."""
    from quirk.util import optional_extra
    from unittest.mock import patch

    cfg = _make_cfg(
        enable_kerberos=False,
        enable_db=False,
        enable_gcp=False,
        enable_k8s=False,
        enable_vault=False,
        enable_nmap=True,
    )
    error_endpoints = []

    # All modules importable (modules=()), binary missing.
    with patch.object(optional_extra, "find_spec", return_value=object()), \
         patch("shutil.which", return_value=None):
        optional_extra.probe_missing_extras(cfg, error_endpoints)

    nmap_advisories = [ep for ep in error_endpoints if ep.host == "nmap_discovery"]
    assert len(nmap_advisories) == 1, (
        f"Expected 1 nmap advisory, got {len(nmap_advisories)}: {error_endpoints}"
    )
    ep = nmap_advisories[0]
    assert ep.protocol == "ADVISORY"
    assert ep.scan_error_category == "missing_extra"


def test_nmap_binary_present_no_advisory():
    """When enable_nmap=True and shutil.which('nmap') returns a path, no advisory."""
    from quirk.util import optional_extra
    from unittest.mock import patch

    cfg = _make_cfg(
        enable_kerberos=False,
        enable_db=False,
        enable_gcp=False,
        enable_k8s=False,
        enable_vault=False,
        enable_nmap=True,
    )
    error_endpoints = []

    with patch.object(optional_extra, "find_spec", return_value=object()), \
         patch("shutil.which", return_value="/usr/bin/nmap"):
        optional_extra.probe_missing_extras(cfg, error_endpoints)

    nmap_advisories = [ep for ep in error_endpoints if ep.host == "nmap_discovery"]
    assert len(nmap_advisories) == 0, (
        "Expected no nmap advisory when binary is present"
    )


def test_nmap_disabled_silent():
    """D-08 silent-when-disabled: when enable_nmap=False and binary is absent,
    no advisory is emitted."""
    from quirk.util import optional_extra
    from unittest.mock import patch

    cfg = _make_cfg(
        enable_kerberos=False,
        enable_db=False,
        enable_gcp=False,
        enable_k8s=False,
        enable_vault=False,
        enable_nmap=False,
    )
    error_endpoints = []

    with patch.object(optional_extra, "find_spec", return_value=object()), \
         patch("shutil.which", return_value=None):
        optional_extra.probe_missing_extras(cfg, error_endpoints)

    nmap_advisories = [ep for ep in error_endpoints if ep.host == "nmap_discovery"]
    assert len(nmap_advisories) == 0, (
        "Expected no nmap advisory when scanner is disabled"
    )


# ---------------------------------------------------------------------------
# Task 2 (47-02) — select_nmap_port_list helper + CONSULTING_TLS_PORTS fallback
# ---------------------------------------------------------------------------

def test_nmap_fallback_uses_consulting_tls_ports():
    """When nmap is unavailable, select_nmap_port_list returns CONSULTING_TLS_PORTS (D-08)."""
    from quirk.util.optional_extra import select_nmap_port_list
    from quirk.interactive import CONSULTING_TLS_PORTS
    from types import SimpleNamespace

    cfg = SimpleNamespace(scan=SimpleNamespace(ports_tls=[443, 8443]))

    # When nmap is NOT available, should return CONSULTING_TLS_PORTS.
    result = select_nmap_port_list(cfg, nmap_available=False)
    assert result == CONSULTING_TLS_PORTS, (
        f"Expected CONSULTING_TLS_PORTS fallback when nmap unavailable, got {result!r}"
    )

    # When nmap IS available, should return cfg.scan.ports_tls.
    result_avail = select_nmap_port_list(cfg, nmap_available=True)
    assert result_avail == [443, 8443], (
        f"Expected cfg.scan.ports_tls when nmap available, got {result_avail!r}"
    )


# ---------------------------------------------------------------------------
# Task 1 (47-03) — cbom registry entry + advisory when jsonschema missing (D-13, D-16)
# ---------------------------------------------------------------------------

def test_cbom_registry_entry_present():
    """D-13 / D-16: REGISTRY must contain exactly one entry with extra=='cbom',
    modules==('jsonschema', 'referencing'), enabled_attrs==(),
    scanner_label=='cbom_validator', and install_hint containing the literal
    substring 'pip install 'quirk-scanner[cbom]'' (INSTALL-04 / Phase 45 D-09 invariant)."""
    from quirk.util.optional_extra import REGISTRY

    cbom_entries = [e for e in REGISTRY if e.extra == "cbom"]
    assert len(cbom_entries) == 1, (
        f"Expected exactly 1 cbom entry in REGISTRY, found {len(cbom_entries)}"
    )
    entry = cbom_entries[0]
    assert entry.modules == ("jsonschema", "referencing"), (
        f"cbom entry.modules mismatch: {entry.modules!r}"
    )
    assert entry.enabled_attrs == (), (
        f"cbom entry must always-probe (enabled_attrs=()), got {entry.enabled_attrs!r}"
    )
    assert entry.scanner_label == "cbom_validator", (
        f"cbom entry.scanner_label mismatch: {entry.scanner_label!r}"
    )
    assert "pip install 'quirk-scanner[cbom]'" in entry.install_hint, (
        f"cbom install_hint missing literal 'pip install 'quirk-scanner[cbom]'': {entry.install_hint!r}"
    )


def test_cbom_extra_advisory_when_jsonschema_missing():
    """D-16: when jsonschema module is absent, probe_missing_extras appends one
    ADVISORY row for cbom_validator; when modules are present, no advisory."""
    from quirk.util import optional_extra
    from types import SimpleNamespace

    # Build a cfg with no enable_* flags; cbom has enabled_attrs=() so always probes.
    cfg = SimpleNamespace(connectors=SimpleNamespace(
        enable_kerberos=False,
        enable_db=False,
        enable_gcp=False,
        enable_k8s=False,
        enable_vault=False,
        enable_nmap=False,
    ))

    # --- missing jsonschema: expect one cbom_validator advisory ---
    error_endpoints = []
    with patch.object(optional_extra, "find_spec", return_value=None), \
         patch("shutil.which", return_value="/usr/bin/nmap"):
        optional_extra.probe_missing_extras(cfg, error_endpoints)

    cbom_advisories = [ep for ep in error_endpoints if ep.host == "cbom_validator"]
    assert len(cbom_advisories) == 1, (
        f"Expected 1 cbom advisory when jsonschema absent, got {len(cbom_advisories)}"
    )
    ep = cbom_advisories[0]
    assert ep.protocol == "ADVISORY"
    assert ep.scan_error_category == "missing_extra"
    assert "pip install 'quirk-scanner[cbom]'" in ep.scan_error

    # --- modules present: no cbom_validator advisory ---
    error_endpoints2 = []
    with patch.object(optional_extra, "find_spec", return_value=object()), \
         patch("shutil.which", return_value="/usr/bin/nmap"):
        optional_extra.probe_missing_extras(cfg, error_endpoints2)

    cbom_advisories2 = [ep for ep in error_endpoints2 if ep.host == "cbom_validator"]
    assert len(cbom_advisories2) == 0, (
        "Expected no cbom advisory when jsonschema + referencing are present"
    )


# ---------------------------------------------------------------------------
# Plan 242-05 (INSTALL-08 / INSTALL-09): per-scanner, per-driver and hw entries
# ---------------------------------------------------------------------------
def _find_spec_missing(*missing):
    """find_spec stand-in: None for the named modules, a truthy spec otherwise."""
    return lambda name, *a, **k: None if name in missing else object()


def _advisories(cfg, *missing):
    from quirk.util import optional_extra

    out = []
    with patch.object(optional_extra, "find_spec", side_effect=_find_spec_missing(*missing)), \
         patch("shutil.which", return_value="/usr/bin/x"):
        optional_extra.probe_missing_extras(cfg, out)
    return out


def test_registry_keys_unique_and_split():
    from quirk.util.optional_extra import REGISTRY

    keys = [e.key for e in REGISTRY]
    assert len(keys) == len(set(keys))
    for k in ("gcp", "k8s", "vault", "db-postgresql", "db-mysql",
              "hw-snmp", "hw-modbus", "hw-bacnet", "identity", "dashboard",
              "nmap", "cbom", "tickets"):
        assert k in keys, k
    assert "cloud_connectors" not in {e.scanner_label for e in REGISTRY}
    assert "cloud_connectors" not in keys


def test_single_missing_cloud_sdk_advises_only_that_scanner():
    cfg = _make_cfg(enable_gcp=True, enable_k8s=True, enable_vault=True)
    out = _advisories(cfg, "hvac")
    assert len(out) == 1
    assert out[0].host == "vault_connector"
    assert "quirk-scanner[cloud]" in out[0].scan_error


def test_db_advisory_only_for_engine_with_targets_and_missing_driver():
    cfg = _make_cfg(enable_db=True, pg_targets=["a"])
    assert _advisories(cfg, "pymysql") == []
    cfg = _make_cfg(enable_db=True, pg_targets=["a"], mysql_targets=["b"])
    out = _advisories(cfg, "pymysql")
    assert len(out) == 1
    assert "MySQL" in out[0].scan_error
    cfg = _make_cfg(enable_db=True, mysql_targets=["b"])
    assert _advisories(cfg, "psycopg2") == []


def test_db_enabled_without_targets_is_silent():
    cfg = _make_cfg(enable_db=True)
    assert _advisories(cfg, "psycopg2", "pymysql") == []


def test_hw_missing_extra_advisories():
    for flag, mod in (("enable_snmp", "pysnmp"), ("enable_modbus", "pymodbus"),
                      ("enable_bacnet", "bacpypes3")):
        out = _advisories(_make_cfg(**{flag: True}), mod)
        assert len(out) == 1, flag
        assert "pip install 'quirk-scanner[hw]'" in out[0].scan_error
        assert _advisories(_make_cfg(**{flag: False}), mod) == []


def test_k8s_hint_does_not_claim_skipped():
    from quirk.util.optional_extra import registry_entry

    assert "skipped" not in registry_entry("k8s").install_hint


def test_is_extra_available_aggregates_entries():
    from quirk.util import optional_extra

    with patch.object(optional_extra, "find_spec", side_effect=_find_spec_missing("hvac")):
        assert optional_extra.is_extra_available("cloud") is False
    with patch.object(optional_extra, "find_spec", return_value=object()):
        assert optional_extra.is_extra_available("cloud") is True
    assert optional_extra.is_extra_available("no-such-extra") is False


def test_probe_reports_module_kubernetes():
    from quirk.util import optional_extra

    with patch.object(optional_extra, "find_spec", side_effect=_find_spec_missing("kubernetes")):
        assert optional_extra.probe_reports_module(_make_cfg(enable_k8s=True), "kubernetes") is True
        assert optional_extra.probe_reports_module(_make_cfg(enable_k8s=False), "kubernetes") is False


def test_scope_signature_extras_present_deduplicated():
    from tests.test_scan_scope_signature import _cfg
    from quirk.intelligence.scope_signature import build_scope_signature
    from quirk.util import optional_extra

    with patch.object(optional_extra, "find_spec", return_value=object()), \
         patch("shutil.which", return_value="/usr/bin/x"):
        extras = build_scope_signature(_cfg())["extras_present"]
    assert len(extras) == len(set(extras))
    assert extras.count("cloud") == 1 and extras.count("db") == 1
