"""Config-to-dashboard parity registry and gate (Phase 250, PARITY-13).

Every key in the config model has exactly one disposition:

* ``new-scan``          -- settable per scan on the New Scan page
* ``connector-overlay`` -- settable per scan in the Connectors panel
* ``admin``             -- settable on the Server Settings page
* ``yaml-only``         -- stays in config.yaml, with a written reason

Keys are enumerated at run time with ``dataclasses.fields()`` (D-17), so a key
added later with no entry here fails the gate. Each non-yaml-only label is
checked against the live surface it names (D-19), never trusted on its own.
The admin keys and their YAML-only reasons are READ from
``quirk.util.server_settings`` (single source), not copied.

The gate prints its own counts; there is no hand-written expected total.
"""
from __future__ import annotations

import dataclasses
import typing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from quirk.util.server_settings import ADMIN_KEYS, YAML_ONLY_REASONS, validate_admin_value

KINDS = ("new-scan", "connector-overlay", "admin", "yaml-only")

_REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIGURATION_DOC = _REPO_ROOT / "docs" / "configuration.md"
CONNECTORS_PANEL_TSX = (
    _REPO_ROOT / "src" / "dashboard" / "src" / "components" / "ConnectorsPanel.tsx"
)


@dataclass(frozen=True)
class Disposition:
    kind: str
    target: str  # surface path(s) joined with "|", or the yaml-only reason


# ---------------------------------------------------------------------------
# Enumeration (D-17, A-02)
# ---------------------------------------------------------------------------

def _hints(cls: type) -> dict:
    try:
        return typing.get_type_hints(cls)
    except Exception:
        return {}


def _is_dc(tp: Any) -> bool:
    return isinstance(tp, type) and dataclasses.is_dataclass(tp)


def _walk(prefix: str, cls: type) -> list[str]:
    """Dotted keys of ``cls``; recurse into fields typed directly as a dataclass."""
    hints = _hints(cls)
    out: list[str] = []
    for f in dataclasses.fields(cls):
        if f.name.startswith("_"):
            continue
        tp = hints.get(f.name, f.type)
        if _is_dc(tp):
            out.extend(_walk(f"{prefix}.{f.name}", tp))
        else:
            out.append(f"{prefix}.{f.name}")
    return out


def _sections() -> list[tuple[str, type]]:
    from quirk import config as c
    from quirk.notify.config import NotifyCfg
    from quirk.siem.config import SiemCfg
    from quirk.ticketing.config import JiraTicketingCfg, ServiceNowTicketingCfg

    # AppConfig dataclass-typed sections, in declaration order. AppConfig is
    # walked rather than listed so a new section is enumerated automatically.
    out: list[tuple[str, type]] = []
    hints = _hints(c.AppConfig)
    for f in dataclasses.fields(c.AppConfig):
        tp = hints.get(f.name, f.type)
        if _is_dc(tp):
            out.append((f.name, tp))
    out.extend(
        [
            ("notifications", NotifyCfg),
            ("siem", SiemCfg),
            ("ticketing.jira", JiraTicketingCfg),
            ("ticketing.servicenow", ServiceNowTicketingCfg),
        ]
    )
    return out


def _non_dataclass_top_level() -> list[str]:
    from quirk import config as c

    hints = _hints(c.AppConfig)
    return [
        f.name
        for f in dataclasses.fields(c.AppConfig)
        if not f.name.startswith("_") and not _is_dc(hints.get(f.name, f.type))
    ]


def _console_keys() -> list[str]:
    from quirk.dashboard.api.routes.sensor import _load_auto_merge_config

    # A path that cannot exist returns the loader's defaults dict, whose keys
    # are the real console.auto_merge keys.
    return [
        f"console.auto_merge.{k}"
        for k in _load_auto_merge_config("/nonexistent/quirk-parity-probe.yaml")
    ]


def _notify_internal_keys() -> list[str]:
    """``notifications.<ch>.allow_internal`` for each NotifyCfg channel dataclass
    that has the field. ``_walk`` cannot see these: ``_is_dc`` does not unwrap
    ``Optional[...]`` (A-04)."""
    from quirk.notify.config import NotifyCfg

    out: list[str] = []
    for name, hint in _hints(NotifyCfg).items():
        for arg in typing.get_args(hint):
            if _is_dc(arg) and any(
                f.name == "allow_internal" for f in dataclasses.fields(arg)
            ):
                out.append(f"notifications.{name}.allow_internal")
    return out


def enumerate_config_keys(
    extra_sections: Iterable[tuple[str, type]] = (),
) -> list[str]:
    """Every config key, dotted, computed from the live dataclasses."""
    keys: list[str] = []
    for prefix, cls in [*_sections(), *extra_sections]:
        keys.extend(_walk(prefix, cls))
    keys.extend(_non_dataclass_top_level())
    keys.extend(_console_keys())
    keys.extend(_notify_internal_keys())
    keys.append("vertical")
    return sorted(set(keys))


def section_of(key: str) -> str:
    return key.split(".", 1)[0]


# ---------------------------------------------------------------------------
# Registry (D-18, A-02, A-03)
# ---------------------------------------------------------------------------

def _ns(key: str, *targets: str) -> Disposition:
    return Disposition("new-scan", "|".join(targets))


def _admin(key: str) -> Disposition:
    return Disposition("admin", f"ADMIN_KEYS:{key}")


def _yaml(reason: str) -> Disposition:
    return Disposition("yaml-only", reason)


_ASSESSMENT_FIELDS = ("name", "report_owner", "timezone", "crown_jewels")
_ADVANCED_SAME_NAME = (
    "ports_tls",
    "include_sni",
    "tls_enum_mode",
    "fingerprint_concurrency",
    "tls_concurrency",
    "ssh_concurrency",
    "motion_concurrency",
    "tls_designated_ports",
)
_TIMEOUTS = (
    "default_seconds",
    "fingerprint_seconds",
    "tls_seconds",
    "ssh_seconds",
    "jwt_seconds",
    "container_seconds",
    "source_seconds",
    "dnssec_seconds",
    "saml_seconds",
    "kerberos_seconds",
    "vault_seconds",
    "db_connect_seconds",
    "broker_seconds",
    "email_seconds",
)
_CONNECTOR_TOGGLES = (
    "enable_adcs", "enable_aws", "enable_azure", "enable_bacnet", "enable_blob",
    "enable_broker", "enable_codesign", "enable_container", "enable_db",
    "enable_dnssec", "enable_email", "enable_gcp", "enable_jwt", "enable_k8s",
    "enable_kerberos", "enable_modbus", "enable_s3", "enable_saml",
    "enable_smime", "enable_snmp", "enable_source", "enable_vault",
)  # fmt: skip
_CONNECTOR_DETAIL = (
    "adcs_allow_insecure_password", "adcs_ca_file",
    "adcs_search_base", "adcs_targets", "adcs_timeout", "adcs_user",
    "aks_clusters", "aws_endpoint_url", "aws_profile", "aws_region",
    "azure_keyvault_urls", "azure_subscription_id", "broker_azure_namespaces",
    "broker_sqs_regions", "broker_targets", "codesign_search_base",
    "codesign_targets", "codesign_timeout", "container_targets",
    "dnssec_resolver", "dnssec_targets", "gcp_project_id", "gke_clusters",
    "jwt_targets", "k8s_cluster_name", "k8s_context", "k8s_kubeconfig",
    "k8s_namespace", "k8s_provider", "kerberos_probe_principal",
    "kerberos_targets", "mysql_scanner_user", "mysql_targets",
    "pg_scanner_database", "pg_scanner_user", "pg_targets", "saml_targets",
    "smime_search_base", "smime_targets", "smime_timeout", "source_targets",
    "vault_addr", "vault_tls_verify", "vault_transit_mount",
)  # fmt: skip
_CONNECTOR_CREDENTIALS = (
    "adcs_password",
    "pg_scanner_password",
    "mysql_scanner_password",
    "vault_token",
    "snmp_community",
)

_REPORT_REASON = (
    "Excluded from the dashboard by the Phase 200/209 decision (exclusion, "
    "not exposure): report branding and template settings name server files "
    "or carry engagement branding, and are set in config.yaml."
)
_SIEM_REASON = (
    "Install-level integration that carries credentials. Set it in config.yaml."
)
_TICKETING_REASON = (
    "Install-level integration that carries credentials. Set it in config.yaml."
)


def _build_registry() -> dict[str, Disposition]:
    r: dict[str, Disposition] = {}

    for f in _ASSESSMENT_FIELDS:
        r[f"assessment.{f}"] = _ns(f, f"AssessmentFields.{f}")
    r["assessment.data_classification"] = _ns(
        "", "AdvancedScanFields.data_classification"
    )
    r["assessment.logo_path"] = _yaml(YAML_ONLY_REASONS["assessment.logo_path"])

    r["scan.concurrency"] = _ns("", "AdvancedScanFields.scan_concurrency")
    for f in _ADVANCED_SAME_NAME:
        r[f"scan.{f}"] = _ns("", f"AdvancedScanFields.{f}")
    for f in _TIMEOUTS:
        r[f"scan.timeouts.{f}"] = _ns("", f"AdvancedScanFields.timeout_{f}")
    r["scan.openapi_spec_path"] = _ns(
        "",
        "ScanSubmitRequest.openapi_spec_url",
        "ScanSubmitRequest.openapi_spec_upload",
    )
    r["scan.nmap_port_scope"] = _ns("", "ScanSubmitRequest.port_scope")
    for f in ("hardware_history_retention_days", "hardware_drift_event_retention_days"):
        r[f"scan.{f}"] = _admin(f"scan.{f}")

    r["targets.fqdns"] = _ns("", "ScanSubmitRequest.targets")
    r["targets.cidrs"] = _ns("", "ScanSubmitRequest.targets")
    r["targets.include_ips"] = _ns("", "ScanSubmitRequest.include_ips")
    r["targets.exclude_ips"] = _ns("", "ScanSubmitRequest.exclude_ips")

    r["connectors.enable_nmap"] = _ns("", "ScanSubmitRequest.enable_nmap")
    r["connectors.enable_recurring_otics"] = _yaml(
        "scheduler-only: set in the schedule's scan config"
    )
    r["connectors.enable_authenticated_mode"] = _yaml(
        "needs CLI --auth-* credential references, which a dashboard scan cannot supply"
    )
    for f in _CONNECTOR_TOGGLES:
        r[f"connectors.{f}"] = Disposition("connector-overlay", "enable_toggle")
    for f in _CONNECTOR_DETAIL:
        r[f"connectors.{f}"] = Disposition(
            "connector-overlay", "_CONNECTOR_DETAIL_KEY_TYPES"
        )
    for f in _CONNECTOR_CREDENTIALS:
        r[f"connectors.{f}"] = _ns("", f"ScanSubmitRequest.credentials:{f}")
    r["connectors.snmp_v3_credentials"] = _ns(
        "", "ScanSubmitRequest.credentials:snmpv3:host:auth"
    )

    r["output.directory"] = _yaml(
        "server-owned: the dashboard chooses each job's output directory and database"
    )
    r["output.db_path"] = _yaml(
        "server-owned: the dashboard chooses each job's output directory and database"
    )

    r["intelligence.intelligence_version"] = _yaml("server-stamped internal version")
    r["intelligence.profile"] = _ns("", "ScanSubmitRequest.calibration")
    r["intelligence.calibration_overrides"] = _yaml(
        "a structured per-finding override map that is edited as YAML"
    )

    for f in ("allow_internal_targets", "allow_cleartext_broker_probe",
              "allow_insecure_jwks", "trusted_targets",
              "require_current_sensor_push"):  # fmt: skip
        r[f"security.{f}"] = _admin(f"security.{f}")
    r["security.api_token"] = _yaml(YAML_ONLY_REASONS["security.api_token"])
    r["security.cors_origins"] = _yaml(YAML_ONLY_REASONS["security.cors_origins"])

    for f in ("client_name", "engagement_name", "prepared_by", "cover_date",
              "confidentiality_line", "logo_path"):  # fmt: skip
        r[f"report.branding.{f}"] = _yaml(_REPORT_REASON)
    r["report.template_dir"] = _yaml(_REPORT_REASON)
    r["report.profile"] = _yaml(_REPORT_REASON)

    for f in ("trigger_score_floor", "notify_on_hardware_lifecycle",
              "slack", "email", "webhook"):  # fmt: skip
        r[f"notifications.{f}"] = _admin("notifications")
    for k in _notify_internal_keys():
        r[k] = _yaml(YAML_ONLY_REASONS[k])

    for f in ("host", "port", "protocol", "export_after_scan", "timeout_seconds"):
        r[f"siem.{f}"] = _yaml(_SIEM_REASON)
    for f in ("jira_url", "jira_user_env", "jira_token_env", "project_key",
              "issue_type", "auth_mode", "allow_internal"):  # fmt: skip
        r[f"ticketing.jira.{f}"] = _yaml(_TICKETING_REASON)
    for f in ("instance_url", "user_env", "password_env", "table", "allow_internal"):
        r[f"ticketing.servicenow.{f}"] = _yaml(_TICKETING_REASON)

    r["console.auto_merge.enabled"] = _yaml("install topology")
    r["console.auto_merge.trigger_condition"] = _yaml("install topology")
    r["vertical"] = _yaml("the edition is selected by QUIRK_VERTICAL")

    r["remediation_aliases"] = _admin("remediation_aliases")
    r["broker_credentials"] = _ns("", "ScanSubmitRequest.credentials:broker:host")
    return r


CONFIG_KEY_DISPOSITIONS: dict[str, Disposition] = _build_registry()


# ---------------------------------------------------------------------------
# Gate (D-18, D-19, D-20)
# ---------------------------------------------------------------------------

def _model(name: str):
    from quirk.dashboard.api import schemas

    return getattr(schemas, name, None)


def _check_new_scan_target(key: str, target: str) -> list[str]:
    from quirk.dashboard.api.schemas import validate_credential_names

    problems: list[str] = []
    if not target:
        return [f"{key}: new-scan label has no target"]
    for t in target.split("|"):
        model_name, _, field = t.partition(".")
        model = _model(model_name)
        if model is None or not hasattr(model, "model_fields"):
            problems.append(f"{key}: new-scan target model {model_name!r} does not exist")
            continue
        if field.startswith("credentials:"):
            cred = field.split(":", 1)[1]
            if "credentials" not in model.model_fields:
                problems.append(f"{key}: {model_name} has no credentials field")
                continue
            try:
                validate_credential_names([cred])
            except ValueError:
                problems.append(f"{key}: credential name {cred!r} is not accepted")
        elif field not in model.model_fields:
            problems.append(f"{key}: {t} is not a field of the live request model")
    return problems


def _check_overlay_target(key: str, target: str, panel_text: Optional[str]) -> list[str]:
    from quirk.dashboard.api import schemas
    from quirk.dashboard.api.connector_availability import (
        CONNECTOR_AVAILABILITY_MAP,
        DASHBOARD_HIDDEN_TOGGLES,
    )

    name = key.split(".", 1)[1] if "." in key else key
    if target == "enable_toggle":
        if name not in CONNECTOR_AVAILABILITY_MAP:
            return [f"{key}: {name} is not a probed connector toggle"]
        if name in DASHBOARD_HIDDEN_TOGGLES:
            return [f"{key}: {name} is a hidden toggle, not a connector-overlay control"]
        return []
    if target == "_CONNECTOR_DETAIL_KEY_TYPES":
        if name not in schemas._CONNECTOR_DETAIL_KEY_TYPES:
            return [f"{key}: {name} is not in _CONNECTOR_DETAIL_KEY_TYPES"]
        if panel_text is not None and name not in panel_text:
            return [f"{key}: {name} does not appear in ConnectorsPanel.tsx"]
        return []
    return [f"{key}: unknown connector-overlay target {target!r}"]


def _check_admin_target(key: str, target: str) -> list[str]:
    prefix = "ADMIN_KEYS:"
    if not target.startswith(prefix):
        return [f"{key}: admin target {target!r} must start with {prefix}"]
    akey = target[len(prefix):]
    if akey not in ADMIN_KEYS:
        return [f"{key}: {akey} is not in server_settings.ADMIN_KEYS"]
    try:
        validate_admin_value(akey, ADMIN_KEYS[akey].default)
    except ValueError as exc:
        if str(exc) == "unknown server setting":
            return [f"{key}: validate_admin_value does not accept {akey}"]
    return []


def check_parity(
    keys: Optional[Iterable[str]] = None,
    registry: Optional[Mapping[str, Disposition]] = None,
    docs_text: Optional[str] = None,
    panel_text: Optional[str] = None,
) -> list[str]:
    """Return a list of problems; empty means parity holds.

    ``docs_text`` / ``panel_text`` default to the files on disk. Tests pass
    mutated copies to prove each guard can fail.
    """
    keys = list(enumerate_config_keys() if keys is None else keys)
    registry = CONFIG_KEY_DISPOSITIONS if registry is None else registry
    if docs_text is None:
        docs_text = CONFIGURATION_DOC.read_text(encoding="utf-8")
    if panel_text is None and CONNECTORS_PANEL_TSX.is_file():
        panel_text = CONNECTORS_PANEL_TSX.read_text(encoding="utf-8")

    problems: list[str] = []
    keyset = set(keys)
    for key in sorted(keyset - set(registry)):
        problems.append(f"{key}: undispositioned (add it to CONFIG_KEY_DISPOSITIONS)")
    for key in sorted(set(registry) - keyset):
        problems.append(f"{key}: stale registry entry (no such config key)")

    for key in sorted(keyset & set(registry)):
        d = registry[key]
        if d.kind not in KINDS:
            problems.append(f"{key}: unknown disposition kind {d.kind!r}")
        elif d.kind == "new-scan":
            problems.extend(_check_new_scan_target(key, d.target))
        elif d.kind == "connector-overlay":
            problems.extend(_check_overlay_target(key, d.target, panel_text))
        elif d.kind == "admin":
            problems.extend(_check_admin_target(key, d.target))
        else:
            if not d.target.strip():
                problems.append(f"{key}: yaml-only needs a non-empty reason")
            else:
                if key in YAML_ONLY_REASONS and d.target != YAML_ONLY_REASONS[key]:
                    problems.append(
                        f"{key}: reason differs from server_settings.YAML_ONLY_REASONS"
                    )
                if key not in docs_text or d.target not in docs_text:
                    problems.append(
                        f"{key}: yaml-only key or its reason is missing from docs/configuration.md"
                    )
    return problems


def count_by_kind(registry: Optional[Mapping[str, Disposition]] = None) -> dict[str, int]:
    registry = CONFIG_KEY_DISPOSITIONS if registry is None else registry
    counts = {k: 0 for k in KINDS}
    for d in registry.values():
        counts[d.kind] = counts.get(d.kind, 0) + 1
    return counts
