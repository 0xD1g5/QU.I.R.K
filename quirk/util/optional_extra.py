"""Phase 45 / Plan 02: centralized optional-extra registry + probe.
Phase 47 / Plan 02: extended with optional ``binary`` field for binary-availability probing.
Phase 47 / Plan 03: added ``cbom`` registry entry for CBOM JSON schema validation (D-13, D-16).

Per Phase 45 / D-08, D-10, and Q1/Q3 user decisions:

- REGISTRY covers: identity, db-postgresql, db-mysql, gcp, k8s, vault, hw-snmp,
  hw-modbus, hw-bacnet, dashboard, nmap, cbom, tickets (one entry per scanner /
  driver; Plan 242-05, D-15/D-16).
- ``motion`` is INTENTIONALLY OMITTED — the Phase 41 inline
  ``_emit_missing_extra_advisory`` calls at ``run_scan.py:782`` (email_scanner)
  and ``run_scan.py:827`` (broker_scanner) already cover those scanners. Adding
  motion here would double-emit (see ``45-RESEARCH.md`` §4 caveat).
- ``redis`` is OMITTED — covered transitively via motion; a standalone entry
  would also double-emit and would never fire (no ``enable_*`` flag is dedicated
  to it).
- D-11: existing per-scanner ``*_AVAILABLE`` flags
  (e.g. ``broker_scanner.SSLYZE_AVAILABLE``, ``vault_connector.HVAC_AVAILABLE``)
  are NOT migrated — they keep their existing patch points for the 9+ test
  files that depend on them.

The optional ``binary`` field (added Phase 47 / D-08) extends the availability
check: when ``binary`` is set, the entry is only "available" if all ``modules``
are importable AND ``shutil.which(binary)`` is not None. This lets binary deps
like ``nmap`` participate in the same advisory-emit loop without a new helper.

Public surface:

- ``OptionalExtra`` — frozen dataclass describing one extra.
- ``REGISTRY`` — module-level tuple of ``OptionalExtra`` (13 entries, unique ``key``).
- ``is_extra_available(extra)`` — bool; uses ``importlib.util.find_spec`` so
  partial installs cannot trigger ImportError (RESEARCH.md anti-pattern §1).
  When ``binary`` is set, also checks ``shutil.which``.
- ``probe_missing_extras(cfg, error_endpoints)`` — appends one
  ``CryptoEndpoint(protocol="ADVISORY", scan_error_category="missing_extra")``
  row per enabled-but-unavailable extra. Config-disabled scanners stay silent
  (D-08). One advisory per skipped scanner (D-05).
"""
from __future__ import annotations

import shutil
import sys
from dataclasses import dataclass, field
from importlib.util import find_spec
from typing import Optional, Tuple

from quirk.errors import format_error


@dataclass(frozen=True)
class OptionalExtra:
    """Describes one optional-extra group.

    Attributes:
        extra: PyPI extras name (e.g. ``"identity"`` for ``pip install 'quirk-scanner[identity]'``).
        modules: Tuple of importable module names that gate availability.
            ALL must be importable for the extra to count as "available".
        scanner_label: Human-readable scanner name; populates ``CryptoEndpoint.host``
            on the advisory row.
        install_hint: User-facing message; MUST contain the literal
            ``pip install 'quirk-scanner[<extra>]'`` substring (INSTALL-04 / D-09) OR contain
            actionable install instructions (for binary-only extras like nmap).
        enabled_attrs: Tuple of ``cfg.connectors.enable_*`` attribute names.
            The probe emits an advisory only if at least one is True
            (D-08: config-disabled = silent). An empty tuple means "always probe"
            — used for the dashboard entry, which is not gated by a scan-time flag.
        binary: Optional system binary name (e.g. ``"nmap"``). When set, the entry
            is only "available" if all ``modules`` are importable AND
            ``shutil.which(binary)`` is not None. Default None (Phase 45 entries
            are unaffected — backward compatible). Phase 47 / D-08.
        key: Unique lookup key (defaults to ``extra``). Several entries may share
            one pip ``extra`` (e.g. gcp/k8s/vault all ship in ``cloud``); the
            key tells them apart (Plan 242-05, D-16a).
        in_all: True when pyproject's ``[all]`` reaches ``extra``; False for
            ``hw`` and ``identity``, which ``[all]`` deliberately excludes
            (D-15a). Gated by tests/test_optional_extra_in_all.py.
        required_attrs: ``cfg.connectors`` attribute names that must ALL be
            truthy for the advisory to fire (e.g. ``pg_targets``), so a driver
            nobody configured stays silent (D-16).
    """

    extra: str
    modules: Tuple[str, ...]
    scanner_label: str
    install_hint: str
    enabled_attrs: Tuple[str, ...]
    binary: Optional[str] = None
    key: str = ""
    in_all: bool = True
    required_attrs: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.key:
            object.__setattr__(self, "key", self.extra)


REGISTRY: Tuple[OptionalExtra, ...] = (
    OptionalExtra(
        extra="identity",
        modules=("impacket",),
        scanner_label="kerberos_scanner",
        install_hint=(
            "Kerberos scanning skipped — run `pip install 'quirk-scanner[identity]'` to enable"
        ),
        enabled_attrs=("enable_kerberos",),
        in_all=False,
    ),
    OptionalExtra(
        extra="db",
        key="db-postgresql",
        modules=("psycopg2",),
        scanner_label="db_connector",
        install_hint=(
            "PostgreSQL TLS scanning skipped — psycopg2 is missing; "
            "run `pip install 'quirk-scanner[db]'` to enable"
        ),
        enabled_attrs=("enable_db",),
        required_attrs=("pg_targets",),
    ),
    OptionalExtra(
        extra="db",
        key="db-mysql",
        modules=("pymysql",),
        scanner_label="db_connector",
        install_hint=(
            "MySQL TLS scanning skipped — PyMySQL is missing; "
            "run `pip install 'quirk-scanner[db]'` to enable"
        ),
        enabled_attrs=("enable_db",),
        required_attrs=("mysql_targets",),
    ),
    OptionalExtra(
        extra="cloud",
        key="gcp",
        modules=("googleapiclient",),
        scanner_label="gcp_connector",
        install_hint=(
            "GCP Cloud KMS scanning skipped — "
            "run `pip install 'quirk-scanner[cloud]'` to enable"
        ),
        enabled_attrs=("enable_gcp",),
    ),
    OptionalExtra(
        extra="cloud",
        key="k8s",
        modules=("kubernetes",),
        scanner_label="k8s_connector",
        install_hint=(
            "Kubernetes API, GKE and AKS inspection needs the kubernetes SDK — "
            "run `pip install 'quirk-scanner[cloud]'` to enable"
        ),
        enabled_attrs=("enable_k8s",),
    ),
    OptionalExtra(
        extra="cloud",
        key="vault",
        modules=("hvac",),
        scanner_label="vault_connector",
        install_hint=(
            "HashiCorp Vault scanning skipped — "
            "run `pip install 'quirk-scanner[cloud]'` to enable"
        ),
        enabled_attrs=("enable_vault",),
    ),
    OptionalExtra(
        extra="hw",
        key="hw-snmp",
        modules=("pysnmp",),
        scanner_label="snmp_scanner",
        install_hint=(
            "SNMP scanning skipped — "
            "run `pip install 'quirk-scanner[hw]'` to enable"
        ),
        enabled_attrs=("enable_snmp",),
        in_all=False,
    ),
    OptionalExtra(
        extra="hw",
        key="hw-modbus",
        modules=("pymodbus",),
        scanner_label="modbus_scanner",
        install_hint=(
            "Modbus scanning skipped — "
            "run `pip install 'quirk-scanner[hw]'` to enable"
        ),
        enabled_attrs=("enable_modbus",),
        in_all=False,
    ),
    OptionalExtra(
        extra="hw",
        key="hw-bacnet",
        modules=("bacpypes3",),
        scanner_label="bacnet_scanner",
        install_hint=(
            "BACnet scanning skipped — "
            "run `pip install 'quirk-scanner[hw]'` to enable"
        ),
        enabled_attrs=("enable_bacnet",),
        in_all=False,
    ),
    OptionalExtra(
        extra="dashboard",
        modules=("fastapi", "uvicorn", "playwright"),
        scanner_label="dashboard",
        install_hint=(
            "Web dashboard / PDF export unavailable — "
            "run `pip install 'quirk-scanner[dashboard]'` to enable"
        ),
        # Empty tuple = always probe; the dashboard / PDF export is not gated by
        # a scan-time enable_* flag (separate `quirk serve` concern). See plan
        # 45-02 task 2 step 3 (option a).
        enabled_attrs=(),
    ),
    OptionalExtra(
        extra="nmap",
        modules=(),
        binary="nmap",  # D-08: binary-availability probe via shutil.which
        scanner_label="nmap_discovery",
        install_hint=(
            "Nmap discovery unavailable — install nmap "
            "(https://nmap.org/) and ensure it is in PATH; "
            "falling back to consulting-tls port list"
        ),
        enabled_attrs=("enable_nmap",),
    ),
    # D-13 / D-16 (Phase 47 / Plan 03): CBOM JSON schema validation via
    # cyclonedx-python-lib[json-validation] (jsonschema + referencing).
    # enabled_attrs=() means "always probe" — CBOM is always written.
    # Missing deps → one coverage_gap INFO advisory; validation skipped silently.
    OptionalExtra(
        extra="cbom",
        modules=("jsonschema", "referencing"),
        scanner_label="cbom_validator",
        install_hint=(
            "CBOM JSON schema validation skipped — "
            "run `pip install 'quirk-scanner[cbom]'` to enable"
        ),
        enabled_attrs=(),  # always probe — CBOM is always written
    ),
    # Phase 104 / TICKET-01: Jira ticketing backend.
    # enabled_attrs=() means "always probe" — ticketing is a CLI-invoked command,
    # not gated by a scan-time enable_* flag (mirrors dashboard/cbom pattern).
    OptionalExtra(
        extra="tickets",
        modules=("jira",),
        scanner_label="jira_ticketing",
        install_hint=(
            "Jira ticketing skipped — run `pip install 'quirk-scanner[tickets]'` to enable"
        ),
        enabled_attrs=(),  # always probe — CLI command, not a scan-time flag
    ),
)


def is_extra_available(extra: str) -> bool:
    """Return True iff every module in the extra's gate list is importable,
    AND (if the entry has a ``binary`` set) the binary is resolvable via
    ``shutil.which``.

    With several entries sharing one pip extra (cloud, db, hw) the extra is
    available only when every entry's modules are found.

    Uses ``importlib.util.find_spec`` (does NOT actually import) so partial
    installs cannot trigger ImportError (T-45-07 / RESEARCH.md anti-pattern).
    Phase 47 / D-08: binary field extends the check.
    """
    entries = [e for e in REGISTRY if e.extra == extra]
    if not entries:
        return False
    for entry in entries:
        if not all(find_spec(m) is not None for m in entry.modules):
            return False
        if entry.binary is not None and shutil.which(entry.binary) is None:
            return False
    return True


def registry_entry(key: str) -> Optional[OptionalExtra]:
    """Return the REGISTRY entry whose unique ``key`` is *key*, or None."""
    return next((e for e in REGISTRY if e.key == key), None)


def select_nmap_port_list(cfg, nmap_available: bool) -> list:
    """Return the port list to use for nmap scanning (D-08).

    When nmap is available, returns ``cfg.scan.ports_tls`` (the operator-
    configured list). When nmap is NOT available, falls back to
    ``CONSULTING_TLS_PORTS`` from ``quirk.interactive`` — the curated 17-port
    consulting list. This is a pure helper so both ``run_scan.py`` and tests
    can import from the same canonical location.

    Args:
        cfg: AppConfig instance with a ``.scan.ports_tls`` attribute.
        nmap_available: True if the nmap binary was found via is_extra_available.

    Returns:
        List of port integers.
    """
    if not nmap_available:
        from quirk.interactive import CONSULTING_TLS_PORTS  # D-08: fallback
        return CONSULTING_TLS_PORTS
    return getattr(cfg.scan, "ports_tls", None) or []


def nmap_ports_for_scope(cfg, nmap_available: bool) -> list:
    """Return the explicit nmap TCP port list for the non-wide scopes.

    Phase 249 D-12/A-06: when ``scan.nmap_port_scope == "custom"`` (written by
    the dashboard custom scope) the list is exactly ``scan.ports_tls`` (plus 502
    only when Modbus is explicitly enabled). Every other scope keeps the
    historical extras ``[22, 80, 8080, 8000]``.
    """
    ports = list(getattr(cfg.scan, "ports_tls", None) or [])
    modbus = bool(getattr(getattr(cfg, "connectors", None), "enable_modbus", False))
    if getattr(cfg.scan, "nmap_port_scope", None) == "custom":
        base = ports
    else:
        # Phase 141 OTICS-01/D-04: 502 only with Modbus; BACnet UDP is not TCP.
        base = list(select_nmap_port_list(cfg, nmap_available)) + [22, 80, 8080, 8000]
    if modbus:
        base = base + [502]
    return sorted(set(base))


def _entry_reports(entry: OptionalExtra, connectors) -> bool:
    """True iff ``probe_missing_extras`` emits *entry*'s advisory row."""
    # Gating check: silent if every gating flag is False.
    if entry.enabled_attrs:
        if not any(getattr(connectors, attr, False) for attr in entry.enabled_attrs):
            return False
    if entry.required_attrs and not all(
        getattr(connectors, a, None) for a in entry.required_attrs
    ):
        return False
    # Availability check: silent if every module is importable AND binary (if set) is found.
    modules_ok = all(find_spec(m) is not None for m in entry.modules)
    binary_ok = (entry.binary is None) or (shutil.which(entry.binary) is not None)
    return not (modules_ok and binary_ok)


def probe_reports_module(cfg, module: str) -> bool:
    """Phase 235.3 review B-CR-01/B-CR-02: has ``probe_missing_extras`` already
    emitted a ``missing_extra`` row that covers *module* for this *cfg*?

    A connector closure that skips ``missing-extra`` calls this so the missing
    extra is counted exactly once: it emits its own advisory only when the
    probe did not. Same decision as the probe itself (``_entry_reports``), so
    the two cannot drift.
    """
    connectors = getattr(cfg, "connectors", cfg)
    return any(
        module in entry.modules and _entry_reports(entry, connectors)
        for entry in REGISTRY
    )


def probe_missing_extras(cfg, error_endpoints) -> None:
    """Walk REGISTRY; append one ADVISORY ``CryptoEndpoint`` per gap.

    For each registry entry whose ``enabled_attrs`` includes at least one True
    flag on ``cfg.connectors`` (or whose ``enabled_attrs`` is empty), AND whose
    modules are NOT all importable (or whose ``binary`` is set and not found),
    append exactly one advisory row to ``error_endpoints``.

    The advisory shape matches the Phase 41 ``_emit_missing_extra_advisory``
    contract verbatim so the existing ``trends.py`` exclusion
    (``scan_error_category == "missing_extra"``) keeps working unchanged.

    D-08: config-disabled scanners stay silent.
    D-05: one advisory per skipped scanner — never aggregated.
    INSTALL-01: never raises ImportError; uses ``find_spec`` only.
    Phase 47 / D-08: binary check uses shutil.which (not a new helper).
    """
    # Local import to avoid circulars (CryptoEndpoint pulls SQLAlchemy).
    from quirk.models import CryptoEndpoint

    connectors = getattr(cfg, "connectors", cfg)

    for entry in REGISTRY:
        if not _entry_reports(entry, connectors):
            continue
        # Enabled (or always-probe) AND missing → emit one advisory.
        print(format_error("INSTALL-001"), file=sys.stderr)
        error_endpoints.append(
            CryptoEndpoint(
                host=entry.scanner_label,
                port=0,
                protocol="ADVISORY",
                scan_error=entry.install_hint,
                scan_error_category="missing_extra",
            )
        )
