"""Phase 65 — /api/jobs router (UI-SCAN-01/02/03).

Two routers:
  - read_router  : require_auth only         (GET)
  - write_router : require_auth + require_csrf (POST, DELETE)

Both are mounted under /api by app.py.

Subprocess dispatch follows the Phase 63 scheduler Popen pattern but
MUST NOT block (Pitfall 2): we return immediately after Popen and let
the spawned run_scan.py update scan_jobs progress via --job-id flag.
"""
from __future__ import annotations

import copy
import dataclasses
import logging
import os
import re
import signal
import subprocess
import sys
import threading
import uuid
import yaml
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

from fastapi import APIRouter, Depends, HTTPException
from quirk.errors import format_error
from sqlalchemy.orm import Session

from quirk.dashboard.api._timestamp_utils import stamp_utc_iso
from quirk.dashboard.api.deps import get_db, _default_db_path
from quirk.dashboard.api.middleware.auth import require_auth
from quirk.dashboard.api.middleware.csrf import require_csrf
from quirk.dashboard.api.openapi_spec_input import (
    SpecInputError,
    decode_spec_upload,
    http_detail,
    validate_spec_url_policy,
)
from quirk.dashboard.api.schemas import (
    AdvancedScanFields,
    AssessmentFields,
    JobConfigResponse,
    JobStatusResponse,
    ScanSubmitRequest,
    validate_connectors_overlay,
)
from quirk.models import ScanJob

logger = logging.getLogger(__name__)

read_router = APIRouter(dependencies=[Depends(require_auth)])
write_router = APIRouter(dependencies=[Depends(require_auth), Depends(require_csrf)])

_STAGE_ORDER = [
    "discovery", "tls", "ssh", "api", "identity", "data_at_rest", "reports",
]
_STAGE_TOTAL = 7

# Phase 194 / PARITY-04 / D-01 / D-02: allowlists for build_job_config_dict's
# scan_overlay/assessment_overlay kwargs -- same shape as _KNOWN_CONNECTOR_KEYS
# (quirk/config.py), gating what an operator-supplied delta may write into
# the job YAML.
# Phase 198 / PARITY-08 / PARITY-09 / D-10: extended with the 6 new
# TOP-LEVEL keys the 19-field overlay expansion introduces (5 concurrency
# scalars + tls_designated_ports). The 13 nested fields (11 timeouts + 2
# backoffs) need no allowlist change. Phase 249: "retry" was removed from
# both sets (scan.retry retired); retry fields are accepted but ignored.
_KNOWN_SCAN_OVERLAY_KEYS = frozenset(
    {
        "ports_tls", "tls_enum_mode", "include_sni", "timeouts",
        "concurrency", "fingerprint_concurrency", "tls_concurrency",
        "ssh_concurrency", "motion_concurrency", "tls_designated_ports",
    }
)
_SCAN_OVERLAY_SUBTABLE_KEYS = frozenset({"timeouts"})
# Phase 249 D-03/D-04: retired AdvancedScanFields -> scan.retry key names.
_RETIRED_RETRY_FIELDS = (
    ("retry_count", "retry_count"),
    ("retry_backoff_base_seconds", "backoff_base_seconds"),
    ("retry_backoff_max_seconds", "backoff_max_seconds"),
)
# Phase 250 / D-02 / A-03: the "Report details" fields join data_classification.
_KNOWN_ASSESSMENT_OVERLAY_KEYS = frozenset(
    {"data_classification", "name", "report_owner", "timezone", "crown_jewels"}
)
_KNOWN_TARGETS_OVERLAY_KEYS = frozenset({"include_ips", "exclude_ips"})


def build_per_scan_overlays(
    advanced: Optional[AdvancedScanFields],
    assessment: Optional[AssessmentFields],
    include_ips: Optional[List[str]],
    exclude_ips: Optional[List[str]],
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Phase 250 / PARITY-10: ``(scan_overlay, assessment_overlay,
    targets_overlay)`` for build_job_config_dict, shared by submit and preview.

    Delta-only: unset / blank fields never appear, so a request that sends
    none of the new fields yields the same overlays (and job YAML) as before.
    """
    scan_overlay, assessment_overlay = build_advanced_overlays(advanced)
    if assessment is not None:
        assessment_overlay.update(assessment.model_dump(exclude_none=True))
    targets_overlay: Dict[str, Any] = {}
    if include_ips:
        targets_overlay["include_ips"] = list(include_ips)
    if exclude_ips:
        targets_overlay["exclude_ips"] = list(exclude_ips)
    return scan_overlay, assessment_overlay, targets_overlay


def _utcnow_naive() -> datetime:
    """Tz-naive UTC datetime — matches schedules.py convention (Pitfall 6)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _parse_port_spec_fixed_error(field_name: str, raw: str) -> list:
    """Run `parse_port_spec`, re-raising a fixed message that names the field.

    Phase 269 gap closure (DASH-14 / SC2): the parser's own message quotes the
    offending token, and the route turns it into a 422 body.  The dashboard
    answers with a fixed sentence instead; the CLI keeps the parser's message.
    """
    from quirk.util.port_spec import parse_port_spec

    try:
        return parse_port_spec(raw)
    except ValueError:
        raise ValueError(
            f"{field_name} is not a valid port list "
            "(integers or low-high ranges in 1-65535, separated by commas)"
        ) from None


def build_advanced_overlays(
    advanced: Optional[AdvancedScanFields],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Map `AdvancedScanFields` onto `build_job_config_dict`'s
    `scan_overlay`/`assessment_overlay` kwargs (Phase 194 / PARITY-04 / D-01).

    Delta-only (D-02): reads `advanced.model_dump(exclude_unset=True)` so a
    field the operator never touched never appears in either overlay dict.
    Returns `({}, {})` when `advanced` is None. `ports_tls`'s ValueError from
    `parse_port_spec` propagates to the caller (converted to 422 by the same
    `except ValueError` sites `connectors_overlay` already uses).
    """
    scan_overlay: Dict[str, Any] = {}
    assessment_overlay: Dict[str, Any] = {}
    if advanced is None:
        return scan_overlay, assessment_overlay

    values = advanced.model_dump(exclude_unset=True)

    if "ports_tls" in values:
        scan_overlay["ports_tls"] = _parse_port_spec_fixed_error(
            "advanced.ports_tls", values["ports_tls"]
        )
    if "tls_enum_mode" in values:
        scan_overlay["tls_enum_mode"] = values["tls_enum_mode"]
    if "include_sni" in values:
        scan_overlay["include_sni"] = values["include_sni"]

    timeouts: Dict[str, Any] = {}
    if "timeout_default_seconds" in values:
        timeouts["default_seconds"] = values["timeout_default_seconds"]
    if "timeout_tls_seconds" in values:
        timeouts["tls_seconds"] = values["timeout_tls_seconds"]
    if "timeout_ssh_seconds" in values:
        timeouts["ssh_seconds"] = values["timeout_ssh_seconds"]
    # Phase 198 / D-01: 11 new per-scanner timeout fields, same "timeouts"
    # sub-dict as the 3 pre-existing ones above.
    if "timeout_fingerprint_seconds" in values:
        timeouts["fingerprint_seconds"] = values["timeout_fingerprint_seconds"]
    if "timeout_jwt_seconds" in values:
        timeouts["jwt_seconds"] = values["timeout_jwt_seconds"]
    if "timeout_container_seconds" in values:
        timeouts["container_seconds"] = values["timeout_container_seconds"]
    if "timeout_source_seconds" in values:
        timeouts["source_seconds"] = values["timeout_source_seconds"]
    if "timeout_dnssec_seconds" in values:
        timeouts["dnssec_seconds"] = values["timeout_dnssec_seconds"]
    if "timeout_saml_seconds" in values:
        timeouts["saml_seconds"] = values["timeout_saml_seconds"]
    if "timeout_kerberos_seconds" in values:
        timeouts["kerberos_seconds"] = values["timeout_kerberos_seconds"]
    if "timeout_vault_seconds" in values:
        timeouts["vault_seconds"] = values["timeout_vault_seconds"]
    if "timeout_db_connect_seconds" in values:
        timeouts["db_connect_seconds"] = values["timeout_db_connect_seconds"]
    if "timeout_broker_seconds" in values:
        timeouts["broker_seconds"] = values["timeout_broker_seconds"]
    if "timeout_email_seconds" in values:
        timeouts["email_seconds"] = values["timeout_email_seconds"]
    if timeouts:
        scan_overlay["timeouts"] = timeouts

    # Phase 249 / D-03 / D-04: scan.retry is retired. The three retry fields
    # stay accepted on AdvancedScanFields so old saved jobs and clones still
    # submit, but nothing is written to the job YAML; one warning per field
    # present, naming the key path only (never the submitted value).
    for field_name, key in _RETIRED_RETRY_FIELDS:
        if field_name in values:
            logger.warning("'scan.retry.%s' has no effect and will be removed", key)

    # Phase 198 / D-02: 5 concurrency scalars, top-level scan_overlay keys.
    # scan_concurrency maps to the bare "concurrency" key; the other 4 keep
    # their flat names.
    if "scan_concurrency" in values:
        scan_overlay["concurrency"] = values["scan_concurrency"]
    if "fingerprint_concurrency" in values:
        scan_overlay["fingerprint_concurrency"] = values["fingerprint_concurrency"]
    if "tls_concurrency" in values:
        scan_overlay["tls_concurrency"] = values["tls_concurrency"]
    if "ssh_concurrency" in values:
        scan_overlay["ssh_concurrency"] = values["ssh_concurrency"]
    if "motion_concurrency" in values:
        scan_overlay["motion_concurrency"] = values["motion_concurrency"]

    # Phase 198 / D-03: reuse the same fixed-message port-spec helper
    # as ports_tls -- no second parser.
    if "tls_designated_ports" in values:
        scan_overlay["tls_designated_ports"] = _parse_port_spec_fixed_error(
            "advanced.tls_designated_ports", values["tls_designated_ports"]
        )

    if "data_classification" in values:
        assessment_overlay["data_classification"] = values["data_classification"]

    return scan_overlay, assessment_overlay


def build_job_config_dict(
    output_dir: Path,
    targets: str,
    db_path: str,
    calibration: str,
    allow_internal_targets: bool = False,
    port_scope: str = "top1000",
    custom_ports: Optional[str] = None,
    *,
    connectors_overlay: Optional[
        Dict[str, Union[bool, str, int, List[str], List[dict]]]
    ] = None,
    scan_overlay: Optional[Dict[str, Any]] = None,
    assessment_overlay: Optional[Dict[str, Any]] = None,
    trusted_targets: Optional[List[str]] = None,
    targets_overlay: Optional[Dict[str, List[str]]] = None,
    openapi_spec_path: Optional[str] = None,
    server_settings: Optional[Dict[str, Any]] = None,
) -> dict:
    """Build the dict a dashboard-dispatched scan's job config YAML is dumped from.

    run_scan.py has no --target CLI flag; all target/output config must live
    in a YAML file passed via --config. Targets are classified as cidrs (if
    they contain '/') or fqdns (hostnames and bare IPs).

    Phase 121: port_scope controls the scan.ports_tls (common/custom) or
    scan.nmap_port_scope (top1000/all, or the "custom" marker alongside
    ports_tls, Phase 249 A-06) written to the job YAML. ValueError
    from parse_port_spec propagates to the caller (create_job wraps it as 422).

    Phase 121 follow-up: a Custom port spec means "scan exactly these ports".
    The email/broker connectors carry their own fixed service-port tables
    (email_scanner.EMAIL_PORTS etc.) that the standard/deep profiles auto-enable
    independently of ports_tls, so a custom scan leaks ~7 email ports the user
    never asked for. For custom scope only, write an explicit connectors block
    disabling them. Because config loading records these keys in
    ConnectorsCfg._user_set_fields, apply_profile() honors the explicit False
    and will NOT re-enable them under the deep profile (Phase 72 D-02/WR-11).
    Common scope is intentionally left alone — CONSULTING_TLS_PORTS already
    curates in the implicit-TLS email ports (993/995/465), so its connector
    coverage is by design, not a leak.

    Phase 192 / PARITY-01: extracted out of `_write_job_config` so
    `quirk/dashboard/api/config_preview.py`'s `resolve_effective_config` can
    build the exact same dict a real submission would dump, without writing a
    file itself.

    Phase 193 / PARITY-02 / D-13 / D-14: `connectors_overlay` is a delta-only
    keyword-only parameter — only the connector flags the operator explicitly
    touched are written into `config["connectors"]`. It is merged LAST, after
    the Phase 121 custom-port-scope suppression below, so an explicit operator
    toggle wins over that suppression (D-14). This is the only path connector
    selections may reach the job YAML through — never a post-load `setattr` on
    a loaded `ConnectorsCfg` (Phase 75 D-13's replaced anti-pattern).

    Phase 194 / PARITY-04 / D-01 / D-02: `scan_overlay`/`assessment_overlay`
    are the same delta-only, merged-LAST shape as `connectors_overlay` above,
    built by `build_advanced_overlays`. `scan_overlay` merges into
    `scan_block` AFTER every port_scope-derived default, so an explicit
    operator `ports_tls` always beats whatever `port_scope` produced --
    including under `port_scope == "custom"`, where the overlay value and the
    port_scope value both derive from the same operator-supplied port-spec
    string, so the merge is idempotent there (RESEARCH Pitfall 5). Nested
    `timeouts`/`retry` sub-dicts are merged as whole dicts
    (`{**scan_block.get(k, {}), **overlay[k]}`) rather than replacing the
    parent key outright, so a partial timeout override does not erase
    sibling defaults -- `load_config` fills the untouched ones from
    `TimeoutsCfg`/`RetryCfg`. `assessment_overlay` merges into
    `config["assessment"]`, overriding the hardcoded `"confidential"` only
    when the operator actually set `data_classification`.

    Phase 250 / PARITY-10 / D-01: `targets_overlay` (`include_ips` /
    `exclude_ips`) replaces the empty defaults only for the keys present; with
    None the dict is byte-identical to before. The assessment overlay also
    carries name/report_owner/timezone/crown_jewels (D-02, A-03).

    Phase 250 / PARITY-10 / D-04: `openapi_spec_path` is a dedicated,
    server-generated value (an absolute path to an uploaded spec in the job
    dir, an already-gated http(s) URL, or a preview label). It is set only when
    not None, so the dict is byte-identical otherwise. It is deliberately NOT a
    scan_overlay key: no browser value may name a server path.

    Phase 250 / ADMIN-04 / D-15 / A-07: `server_settings` is the output of
    `quirk.util.server_settings.server_job_block` (the server's effective
    aliases, security switches, retention and admin notifications). run_scan
    reads only this YAML, so this is how admin values reach a dashboard scan.
    It is a dedicated, server-sourced kwarg, never a scan_overlay key, so no
    operator input can set retention or security flags. With None or an empty
    block the dict is byte-identical to before.
    """
    from quirk.interactive import CONSULTING_TLS_PORTS  # importable side-effect-free

    target_list = [t.strip() for t in targets.split(",") if t.strip()]
    fqdns = [t for t in target_list if "/" not in t]
    cidrs = [t for t in target_list if "/" in t]

    # Phase 121: resolve scan block from port_scope. connectors_block stays None
    # for every scope except custom (explicit fixed-port-connector suppression).
    connectors_block: Optional[dict] = None
    if port_scope == "common":
        scan_block: dict = {
            "concurrency": 100,
            "ports_tls": list(CONSULTING_TLS_PORTS),
            "include_sni": True,
        }
    elif port_scope == "custom":
        scan_block = {
            "concurrency": 100,
            "ports_tls": _parse_port_spec_fixed_error("custom_ports", custom_ports or ""),
            "include_sni": True,
            # Phase 249 A-06: marker so run_scan sends exactly ports_tls to nmap.
            "nmap_port_scope": "custom",
        }
        connectors_block = {
            "enable_email": False,
            "enable_broker": False,
        }
    else:
        # top1000 or all — nmap-native scopes; write hint for run_scan.py
        scan_block = {
            "concurrency": 100,
            "ports_tls": list(CONSULTING_TLS_PORTS),
            "include_sni": True,
            "nmap_port_scope": port_scope,
        }

    config = {
        "assessment": {
            "name": "Dashboard Scan",
            "data_classification": "confidential",
            "report_owner": "Dashboard",
            "timezone": "UTC",
        },
        "scan": scan_block,
        "targets": {
            "fqdns": fqdns,
            "cidrs": cidrs,
            "include_ips": [],
            "exclude_ips": [],
        },
        "output": {
            "directory": str(output_dir),
            "db_path": db_path,
        },
        "intelligence": {
            "intelligence_version": "4.8.0",
            "profile": calibration,
        },
        "security": {
            "allow_internal_targets": allow_internal_targets,
        },
    }
    # 225.1 / D-07: carry the server's trusted_targets into the job YAML so
    # run_scan.py's own enforce_trusted_targets gate enforces it.
    if trusted_targets:
        config["security"]["trusted_targets"] = list(trusted_targets)
    # D-14: an explicit operator toggle (connectors_overlay) beats the
    # custom-port-scope suppression above (enable_email/enable_broker=False),
    # so the overlay is merged LAST — {**suppression, **overlay}. D-13:
    # delta-only — only keys the operator actually touched are written, never
    # the full ConnectorsCfg surface.
    #
    # Phase 197 / PARITY-05 / PARITY-06 / D-09 (enforcement point b):
    # validate_connectors_overlay is the SAME function ScanSubmitRequest's
    # field_validator (enforcement point a) and routes/config.py's preview
    # query-param parsing (enforcement point c) call -- widening only this
    # site would let a payload pass submit validation and still be rejected
    # here, or vice versa (RESEARCH Pitfall 1). It raises ValueError, caught
    # by create_job's existing `except ValueError -> HTTPException(422)`.
    if connectors_overlay:
        filtered_overlay = validate_connectors_overlay(connectors_overlay)
        connectors_block = {**(connectors_block or {}), **filtered_overlay}
    if connectors_block is not None:
        config["connectors"] = connectors_block

    # Phase 194 / PARITY-04 / D-01 / D-02: scan_overlay merges into scan_block
    # LAST, after every port_scope-derived default above, so an explicit
    # operator value always wins. Unrecognized keys raise ValueError, caught
    # by create_job's existing `except ValueError -> HTTPException(422)`.
    if scan_overlay:
        for key in scan_overlay:
            if key not in _KNOWN_SCAN_OVERLAY_KEYS:
                raise ValueError(
                    f"{key!r} is not a recognized advanced scan field"
                )
        for key, value in scan_overlay.items():
            if key in _SCAN_OVERLAY_SUBTABLE_KEYS:
                scan_block[key] = {**scan_block.get(key, {}), **value}
            else:
                scan_block[key] = value

    if openapi_spec_path is not None:
        scan_block["openapi_spec_path"] = openapi_spec_path

    if targets_overlay:
        for key in targets_overlay:
            if key not in _KNOWN_TARGETS_OVERLAY_KEYS:
                raise ValueError(f"{key!r} is not a recognized targets field")
        config["targets"] = {**config["targets"], **{
            k: list(v) for k, v in targets_overlay.items()
        }}

    if assessment_overlay:
        for key in assessment_overlay:
            if key not in _KNOWN_ASSESSMENT_OVERLAY_KEYS:
                raise ValueError(
                    f"{key!r} is not a recognized advanced scan field"
                )
        config["assessment"] = {**config["assessment"], **assessment_overlay}

    if server_settings:
        # Shared merge (also used by scheduled scans); deep-copies the block.
        from quirk.util.server_settings import apply_server_block

        apply_server_block(config, server_settings)

    return config


# Phase 250 / PARITY-12 / W1: keys the ADMIN owns (250-08 injects them into job
# YAMLs). The Clone inverse never maps them into the per-scan form -- they are
# stripped before any mapping runs, and AdvancedScanFields is extra="forbid", so
# a mis-mapped ``scan.*`` key would 422 on resubmit. 250-08 extends THIS set.
_SERVER_BLOCK_KEYS = frozenset(
    {
        "remediation_aliases",
        "notifications",
        "security.allow_internal_targets",
        "security.trusted_targets",
        "security.allow_cleartext_broker_probe",
        "security.allow_insecure_jwks",
        "security.allow_insecure_adcs_password",
        "security.require_current_sensor_push",
        "scan.hardware_history_retention_days",
        "scan.hardware_drift_event_retention_days",
    }
)

# Inverse of build_advanced_overlays' timeouts mapping: YAML key -> form field.
_TIMEOUT_YAML_TO_FORM = {
    "default_seconds": "timeout_default_seconds",
    "tls_seconds": "timeout_tls_seconds",
    "ssh_seconds": "timeout_ssh_seconds",
    "fingerprint_seconds": "timeout_fingerprint_seconds",
    "jwt_seconds": "timeout_jwt_seconds",
    "container_seconds": "timeout_container_seconds",
    "source_seconds": "timeout_source_seconds",
    "dnssec_seconds": "timeout_dnssec_seconds",
    "saml_seconds": "timeout_saml_seconds",
    "kerberos_seconds": "timeout_kerberos_seconds",
    "vault_seconds": "timeout_vault_seconds",
    "db_connect_seconds": "timeout_db_connect_seconds",
    "broker_seconds": "timeout_broker_seconds",
    "email_seconds": "timeout_email_seconds",
}
_CONCURRENCY_FORM_KEYS = (
    "fingerprint_concurrency", "tls_concurrency", "ssh_concurrency",
    "motion_concurrency",
)
# The four assessment values build_job_config_dict hardcodes; equal = unset.
_ASSESSMENT_DEFAULTS = {
    "name": "Dashboard Scan",
    "report_owner": "Dashboard",
    "timezone": "UTC",
}


def _compress_ports(ports: List[int]) -> str:
    """Inverse of parse_port_spec: sorted ints -> "a,b,c-d" (runs of 3+ -> range)."""
    nums = sorted({p for p in ports if type(p) is int})
    parts: List[str] = []
    i = 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        if j - i >= 2:
            parts.append(f"{nums[i]}-{nums[j]}")
        else:
            parts.extend(str(n) for n in nums[i : j + 1])
        i = j + 1
    return ",".join(parts)


def _strip_server_block(config: dict) -> dict:
    """Copy of ``config`` without any ``_SERVER_BLOCK_KEYS`` path."""
    out = {k: v for k, v in config.items() if k not in _SERVER_BLOCK_KEYS}
    for dotted in _SERVER_BLOCK_KEYS:
        section, _, key = dotted.partition(".")
        if key and isinstance(out.get(section), dict):
            out[section] = {k: v for k, v in out[section].items() if k != key}
    return out


def job_config_to_form(config: dict, row: ScanJob) -> Tuple[dict, Dict[str, bool]]:
    """Phase 250 / PARITY-12 / A-07: inverse of ``build_job_config_dict``.

    Returns ``(form, notices)``. ``form`` is New Scan form state keyed by
    ScanSubmitRequest field names (delta-only: optional keys appear only when
    non-default). ``notices`` is ``{credentials_omitted, uploaded_spec_omitted}``.
    ``profile``/``calibration``/``enable_nmap`` come from the ``ScanJob`` row
    (they are argv-only, never in the YAML). Credential values, the server
    block and uploaded-spec server paths are never mapped.
    """
    from quirk.config import _KNOWN_CONNECTOR_KEYS
    from quirk.config_redaction import (
        REDACTED_SET,
        REDACTED_UNSET,
        _URL_USERINFO_PATTERN,
        _redact_value,
        is_credential_field,
    )
    from quirk.dashboard.api.connector_availability import DASHBOARD_HIDDEN_TOGGLES
    from quirk.dashboard.api.schemas import _CONNECTOR_DETAIL_KEY_TYPES
    from quirk.interactive import CONSULTING_TLS_PORTS

    cfg = _strip_server_block(config or {})
    unset_markers = (REDACTED_SET, REDACTED_UNSET)

    def _strip_url_userinfo(value: Any) -> tuple:
        """Remove ``user:pass@`` from every URL string; report whether any was."""
        if isinstance(value, str):
            out = _URL_USERINFO_PATTERN.sub(r"\1", value)
            return out, out != value
        if isinstance(value, list):
            pairs = [_strip_url_userinfo(v) for v in value]
            return [v for v, _ in pairs], any(c for _, c in pairs)
        if isinstance(value, dict):
            changed = False
            result = {}
            for k, v in value.items():
                result[k], c = _strip_url_userinfo(v)
                changed = changed or c
            return result, changed
        return value, False

    def _dict(value: Any) -> dict:
        return value if isinstance(value, dict) else {}

    scan = _dict(cfg.get("scan"))
    conn = _dict(cfg.get("connectors"))
    targets = _dict(cfg.get("targets"))
    assessment_cfg = _dict(cfg.get("assessment"))
    notices = {"credentials_omitted": False, "uploaded_spec_omitted": False}

    # ---- targets ---------------------------------------------------------
    token_list = [
        t for t in list(targets.get("fqdns") or []) + list(targets.get("cidrs") or [])
        if isinstance(t, str)
    ]

    # ---- port scope ------------------------------------------------------
    ports = [p for p in (scan.get("ports_tls") or []) if type(p) is int]
    default_ports = sorted(set(CONSULTING_TLS_PORTS))
    nmap_scope = scan.get("nmap_port_scope")
    advanced: Dict[str, Any] = {}
    custom_ports: Optional[str] = None
    if nmap_scope == "custom":
        port_scope = "custom"
        custom_ports = _compress_ports(ports)
    elif nmap_scope in ("top1000", "all"):
        port_scope = nmap_scope
        if sorted(set(ports)) != default_ports and ports:
            advanced["ports_tls"] = _compress_ports(ports)
    else:
        if not ports or sorted(set(ports)) == default_ports:
            port_scope = "common"
        elif conn.get("enable_email") is False and conn.get("enable_broker") is False:
            # Pre-249 custom job: no marker, but the custom-scope suppression.
            port_scope = "custom"
            custom_ports = _compress_ports(ports)
        else:
            port_scope = "common"
            advanced["ports_tls"] = _compress_ports(ports)

    # ---- connectors ------------------------------------------------------
    connectors: Dict[str, Any] = {}
    enable_nmap = bool(row.enable_nmap)
    for key, value in conn.items():
        if not isinstance(key, str):
            continue
        if key == "enable_nmap":
            enable_nmap = enable_nmap or value is True
            continue
        if key in DASHBOARD_HIDDEN_TOGGLES:
            continue
        if key in _CONNECTOR_DETAIL_KEY_TYPES:
            if value in unset_markers or value is None:
                continue
            # WR-05: the form is resubmitted as-is, so URL userinfo is dropped
            # outright (a masked "••••@" would run as username "••••").
            stripped, had_userinfo = _strip_url_userinfo(copy.deepcopy(value))
            if had_userinfo:
                notices["credentials_omitted"] = True
            connectors[key] = _redact_value(stripped, "connectors")
        elif key.startswith("enable_") and key in _KNOWN_CONNECTOR_KEYS:
            if type(value) is bool:
                connectors[key] = value
        elif key == "snmp_v3_credentials":
            if value:
                notices["credentials_omitted"] = True
        elif key in _KNOWN_CONNECTOR_KEYS and is_credential_field("connectors", key):
            if value and value not in unset_markers:
                notices["credentials_omitted"] = True
    if port_scope == "custom":
        # enable_email/enable_broker False under custom scope is the
        # suppression build_job_config_dict writes, not an operator toggle.
        for key in ("enable_email", "enable_broker"):
            if connectors.get(key) is False:
                del connectors[key]
    if cfg.get("broker_credentials"):
        notices["credentials_omitted"] = True

    # ---- advanced --------------------------------------------------------
    if scan.get("tls_enum_mode") in ("fast", "deep"):
        advanced["tls_enum_mode"] = scan["tls_enum_mode"]
    if scan.get("include_sni") is False:
        advanced["include_sni"] = False
    concurrency = scan.get("concurrency")
    if type(concurrency) is int and concurrency != 100:
        advanced["scan_concurrency"] = concurrency
    for key in _CONCURRENCY_FORM_KEYS:
        if type(scan.get(key)) is int:
            advanced[key] = scan[key]
    designated = scan.get("tls_designated_ports")
    if isinstance(designated, list) and designated:
        advanced["tls_designated_ports"] = _compress_ports(designated)
    for yaml_key, value in _dict(scan.get("timeouts")).items():
        field = _TIMEOUT_YAML_TO_FORM.get(yaml_key)
        if field and type(value) is int:
            advanced[field] = value
    if assessment_cfg.get("data_classification") in ("public", "internal", "regulated"):
        advanced["data_classification"] = assessment_cfg["data_classification"]

    # ---- assessment ------------------------------------------------------
    assessment: Dict[str, Any] = {}
    for key, default in _ASSESSMENT_DEFAULTS.items():
        value = assessment_cfg.get(key)
        if isinstance(value, str) and value and value != default \
                and value not in unset_markers:
            assessment[key] = value
    jewels = assessment_cfg.get("crown_jewels")
    if isinstance(jewels, list) and jewels:
        assessment["crown_jewels"] = [j for j in jewels if isinstance(j, str)]

    # ---- OpenAPI spec ----------------------------------------------------
    spec_url: Optional[str] = None
    spec_path = scan.get("openapi_spec_path")
    if isinstance(spec_path, str) and spec_path and spec_path not in unset_markers:
        if spec_path.lower().startswith(("http://", "https://")):
            spec_url = _redact_value(spec_path, "scan")
        else:
            # A server-side upload path: never returned.
            notices["uploaded_spec_omitted"] = True

    form: Dict[str, Any] = {
        "targets": ",".join(token_list),
        "profile": row.profile,
        "calibration": row.calibration,
        "enable_nmap": enable_nmap,
        "port_scope": port_scope,
    }
    if custom_ports is not None:
        form["custom_ports"] = custom_ports
    if connectors:
        form["connectors"] = connectors
    if advanced:
        form["advanced"] = advanced
    for key in ("include_ips", "exclude_ips"):
        values = [v for v in (targets.get(key) or []) if isinstance(v, str)]
        if values:
            form[key] = values
    if assessment:
        form["assessment"] = assessment
    if spec_url:
        form["openapi_spec_url"] = spec_url
    return form, notices


def _write_job_config(
    output_dir: Path,
    targets: str,
    db_path: str,
    calibration: str,
    allow_internal_targets: bool = False,
    port_scope: str = "top1000",
    custom_ports: Optional[str] = None,
) -> str:
    """Write a minimal config YAML for a dashboard-dispatched scan.

    Dict construction lives in `build_job_config_dict` (Phase 192 / PARITY-01);
    this function's remaining job is to dump that dict to the job's config path.
    """
    config = build_job_config_dict(
        output_dir, targets, db_path, calibration,
        allow_internal_targets=allow_internal_targets,
        port_scope=port_scope,
        custom_ports=custom_ports,
    )
    config_path = str(output_dir / "config.yaml")
    with open(config_path, "w") as fh:
        yaml.dump(config, fh, default_flow_style=False)
    return config_path


# Phase 193 / PARITY-03 / D-09/D-10: sanitize a per-host key into the
# [A-Z0-9_] alphabet used for env-var names. Uppercases and replaces every
# other character with "_" — never drops characters, so two DISTINCT hosts
# can still collide (e.g. "a.b" and "a_b" both sanitize to "A_B"), which the
# caller below detects and rejects rather than silently overwriting one
# host's credential with another's (T-193-30).
_SANITIZE_NON_ENV_CHARS = re.compile(r"[^A-Z0-9_]")


def _sanitize_host_for_env(host: str) -> str:
    return _SANITIZE_NON_ENV_CHARS.sub("_", host.upper())


def _build_credential_env(
    credentials: Optional[Dict[str, str]],
) -> Tuple[Dict[str, str], Dict[str, dict]]:
    """Map `ScanSubmitRequest.credentials` into a Popen env injection dict
    plus a job-YAML fragment carrying env-var NAMES ONLY (D-09).

    Returns `(injected_env, connectors_yaml_fragment)`:
      - `injected_env` — {ENV_VAR_NAME: value} for `subprocess.Popen(env=...)`.
        This is a plain local dict; the caller must never assign it to a
        `ScanJob` column, a logger call, or the written config.yaml (D-11/D-12).
      - `connectors_yaml_fragment` — optional `broker_credentials` /
        `snmp_v3_credentials` keys, each value carrying only `pass_env` /
        `auth_key_env` / `priv_key_env` NAMES, never the credential value
        itself (mirrors `quirk/scanner/broker_scanner.py`'s
        `os.environ.get(pass_env, "")` / `snmp_scanner.py`'s
        `os.environ.get(credential.auth_key_env, "")` read idiom — no
        scanner-side change is required).

    Three key shapes, derived from `ScanSubmitRequest.known_credential_keys_only`'s
    allowlist (plan 03):
      - flat `CREDENTIAL_REGISTRY` names (e.g. `adcs_password`) -> the
        registry entry's own `env_fallback` name, so the registry (plan 02)
        stays the single source of truth — never a hardcoded name table here.
      - `broker:<host>` -> `QUIRK_JOB_BROKER_<SANITIZED_HOST>`.
      - `snmpv3:<host>:auth` / `snmpv3:<host>:priv` ->
        `QUIRK_JOB_SNMPV3_<SANITIZED_HOST>_AUTH` / `..._PRIV`.
      - `broker:<host>:user` / `snmpv3:<host>:username` -> USERNAMES
        (identifiers, not secrets — Phase 193 review CR-03): written inline
        into the YAML fragment's `user`/`username` fields per the
        BrokerCredential/SnmpV3Credential config contract, never injected
        into the subprocess env.

    The host slot `"default"` (the dashboard's single-slot credential UI)
    has documented fallback semantics at every consumer: scanners use the
    `"default"` entry for any host lacking a host-specific entry
    (broker_scanner mgmt enrichment, run_scan.py's SNMP phase,
    hardware_scanner's v3 ladder + bridge-evidence walk).

    Raises `ValueError` (the caller converts to 422) if two distinct hosts
    sanitize to the same env-var name, so one host's credential can never be
    delivered to another host's scan (T-193-30).
    """
    injected_env: Dict[str, str] = {}
    if not credentials:
        return injected_env, {}

    from quirk.config_redaction import CREDENTIAL_REGISTRY

    registry_by_name = {
        entry.name: entry for entry in CREDENTIAL_REGISTRY if entry.section == "connectors"
    }

    # env-var NAME -> the credentials key that claimed it, for collision detection.
    claimed_env_names: Dict[str, str] = {}

    def _claim(env_name: str, source_key: str) -> None:
        prior = claimed_env_names.get(env_name)
        if prior is not None and prior != source_key:
            raise ValueError(
                f"Credential env-var name collision: {source_key!r} and {prior!r} "
                f"both sanitize to {env_name!r} — use distinguishable host names"
            )
        claimed_env_names[env_name] = source_key

    broker_credentials: Dict[str, dict] = {}
    snmp_v3_credentials: Dict[str, dict] = {}

    for key, value in credentials.items():
        if not value:
            # D-15: blank credential values never block submission here —
            # they simply inject nothing. The connector-enabled-with-blank-
            # credentials warning is computed separately in create_job.
            continue
        if key.startswith("broker:"):
            remainder = key[len("broker:"):]
            if remainder.endswith(":user"):
                # Phase 193 review CR-03: `broker:<host>:user` carries the
                # USERNAME — an identifier, not a secret. BrokerCredential
                # stores `user` inline in YAML by contract (only the password
                # rides env-var indirection via `pass_env`), and
                # broker_scanner requires BOTH user and pass_env to
                # authenticate. Never injected into the subprocess env.
                host = remainder[: -len(":user")]
                broker_credentials.setdefault(host, {})["user"] = value
                continue
            host = remainder
            env_name = f"QUIRK_JOB_BROKER_{_sanitize_host_for_env(host)}"
            _claim(env_name, key)
            injected_env[env_name] = value
            broker_credentials.setdefault(host, {})["pass_env"] = env_name
        elif key.startswith("snmpv3:"):
            # Phase 193 review WR-02: parse the KIND from the END (rsplit) —
            # the validator's `^snmpv3:.+:(auth|priv)$` regex accepts hosts
            # containing colons (IPv6 literals), so a `split(":", 2)` parse
            # truncated the host and silently misfiled auth as priv. Any kind
            # outside the contract raises (caller converts to 422) instead of
            # defaulting to priv.
            prefix_host, kind = key.rsplit(":", 1)
            host = prefix_host[len("snmpv3:"):]
            if kind == "auth":
                env_name = f"QUIRK_JOB_SNMPV3_{_sanitize_host_for_env(host)}_AUTH"
                field_name = "auth_key_env"
            elif kind == "priv":
                env_name = f"QUIRK_JOB_SNMPV3_{_sanitize_host_for_env(host)}_PRIV"
                field_name = "priv_key_env"
            elif kind == "username":
                # Phase 193 review CR-03: `snmpv3:<host>:username` carries the
                # USM USERNAME — an identifier, not a secret. SnmpV3Credential
                # stores `username` inline in YAML by contract (only the
                # auth/priv passphrases ride env-var indirection), and USM
                # authentication with an empty username cannot succeed. Never
                # injected into the subprocess env.
                snmp_v3_credentials.setdefault(host, {})["username"] = value
                continue
            else:
                raise ValueError(
                    f"Unrecognized snmpv3 credential kind in {key!r} — "
                    "expected 'auth' or 'priv'"
                )
            _claim(env_name, key)
            injected_env[env_name] = value
            snmp_v3_credentials.setdefault(host, {})[field_name] = env_name
        else:
            entry = registry_by_name.get(key)
            if entry is None or not entry.env_fallback:
                continue
            injected_env[entry.env_fallback] = value

    yaml_fragment: Dict[str, dict] = {}
    if broker_credentials:
        yaml_fragment["broker_credentials"] = broker_credentials
    if snmp_v3_credentials:
        yaml_fragment["snmp_v3_credentials"] = snmp_v3_credentials
    return injected_env, yaml_fragment


def _connectors_with_blank_credential_warnings(
    resolved_connectors, credentials: Optional[Dict[str, str]]
) -> list:
    """D-15: connectors enabled with ALL declared credential fields blank warn,
    never block. Returns a list of `{"connector": flag, "message": str}` dicts
    for the success response's `credential_warnings` key.

    Scoped to the flat `CREDENTIAL_REGISTRY` connector fields this plan wires
    up (adcs/pg/mysql/snmp password fields and, since Phase 269 D-07, the
    Vault token) — broker/SNMPv3 per-host credentials have no single
    enabled/disabled flag to key a warning off of and are intentionally out
    of this helper's scope (the panel still warns about them).

    Messages name flags and field names only, never values.
    """
    from quirk.config_redaction import CREDENTIAL_REGISTRY, credential_is_set

    submitted = credentials or {}
    # Map connector enable_* flag -> the CREDENTIAL_REGISTRY field name(s) it
    # gates, derived from this plan's own naming convention (enable_db gates
    # BOTH the PostgreSQL and MySQL password fields — a connector is only
    # warned about when EVERY one of its gated fields is blank).
    _FLAG_TO_CREDENTIAL_FIELDS = {
        "enable_adcs": ("adcs_password",),
        "enable_db": ("pg_scanner_password", "mysql_scanner_password"),
        "enable_snmp": ("snmp_community",),
        "enable_vault": ("vault_token",),
    }
    warnings: list = []
    registry_names = {entry.name for entry in CREDENTIAL_REGISTRY if entry.section == "connectors"}
    # Phase 193 review WR-06: a field still holding its dataclass DEFAULT
    # (e.g. snmp_community == "public") that the operator never wrote into
    # the raw YAML is NOT a supplied credential — without this, the truthy
    # "public" default made the enable_snmp warning unreachable dead code.
    # `_user_set_fields` (Phase 72 D-02) is the explicit-vs-default record.
    _field_defaults = {
        f.name: f.default for f in dataclasses.fields(type(resolved_connectors))
    }
    _user_set = getattr(resolved_connectors, "_user_set_fields", frozenset())
    for flag, field_names in _FLAG_TO_CREDENTIAL_FIELDS.items():
        applicable_fields = [f for f in field_names if f in registry_names]
        if not applicable_fields:
            continue
        if not getattr(resolved_connectors, flag, False):
            continue
        all_blank = True
        for field_name in applicable_fields:
            config_value = getattr(resolved_connectors, field_name, None)
            if (
                field_name not in _user_set
                and config_value == _field_defaults.get(field_name)
            ):
                # Pure default, never operator-written: treat as unset so
                # the warning can fire. credential_is_set(None) still
                # reports a live env-var fallback as "set".
                config_value = None
            already_set = credential_is_set("connectors", field_name, config_value)
            submitted_value = submitted.get(field_name)
            if already_set or (submitted_value and submitted_value.strip()):
                all_blank = False
                break
        if not all_blank:
            continue
        if flag == "enable_vault":
            message = (
                "enable_vault is enabled but no vault_token was supplied; the "
                "Vault phase will be skipped and recorded as missing credentials."
            )
        else:
            message = (
                f"{flag} is enabled but no credential was supplied for "
                f"{', '.join(repr(f) for f in applicable_fields)}; the scan "
                "will try this connector without credentials and report "
                "whatever error it gets."
            )
        warnings.append({"connector": flag, "message": message})
    return warnings


def _stage_index(current_stage: Optional[str], status: str) -> int:
    """Map current_stage string to a 0..7 index for the progress bar.

    queued / None -> 0
    each named stage -> its 1-based index in _STAGE_ORDER
    completed (any status terminal with stage missing) -> 7
    """
    if status == "completed":
        return _STAGE_TOTAL
    if current_stage is None:
        return 0
    try:
        return _STAGE_ORDER.index(current_stage) + 1
    except ValueError:
        return 0


def _to_response(row: ScanJob) -> JobStatusResponse:
    return JobStatusResponse(
        job_id=row.job_id,
        status=row.status,
        current_stage=row.current_stage,
        started_at=stamp_utc_iso(row.started_at),
        completed_at=stamp_utc_iso(row.completed_at),
        scan_run_id=row.scan_run_id,
        error_message=row.error_message,
        stage_index=_stage_index(row.current_stage, row.status),
        stage_total=_STAGE_TOTAL,
        discovery_batch_index=getattr(row, "discovery_batch_index", None),
        discovery_batch_total=getattr(row, "discovery_batch_total", None),
        discovery_hosts_checked=getattr(row, "discovery_hosts_checked", None),
    )


def _job_output_dir(job_id: str) -> Path:
    """Single owner of the per-job output layout (config.yaml, run.log)."""
    return Path("output/jobs") / job_id


def _get_or_404(db: Session, job_id: str) -> ScanJob:
    row = db.get(ScanJob, job_id)
    if row is None:
        raise HTTPException(status_code=404, detail=format_error("DASHBOARD-008"))
    return row


# Popen handles for scans spawned by THIS server process, keyed by job_id.
# Liveness must come from the handle (proc.poll()), never from the bare pid:
# os.kill(pid, 0) reports zombies as alive (the server never wait()s its
# children, so a crashed scan stays a zombie until the next Popen), can be
# fooled by pid reuse, and on Windows sig 0 is CTRL_C_EVENT — it would
# interrupt the scan it was meant to observe. poll() has none of these
# problems and reaps the child as a side effect.
_PROCS: dict[str, subprocess.Popen] = {}
_PROCS_LOCK = threading.Lock()


def _reconcile_if_dead(db: Session, row: ScanJob) -> None:
    """Flip a `running` job to `failed` when its subprocess has already exited.

    On clean completion run_scan sets status to `completed` itself; on a crash
    (bad config, missing dependency, systemd sandbox denial) it dies without
    updating the row, which otherwise leaves the UI polling `running` forever.
    This reconciles such rows live, on the next status poll, and points the
    operator at the captured subprocess log.

    Rows whose handle is not in `_PROCS` were spawned by a previous server
    process; the startup sweep (`_recover_stale_jobs`) owns those.
    """
    if row.status != "running":
        return
    with _PROCS_LOCK:
        proc = _PROCS.get(row.job_id)
    if proc is None:
        return
    returncode = proc.poll()  # reaps the child if it exited
    if returncode is None:
        return
    with _PROCS_LOCK:
        _PROCS.pop(row.job_id, None)
    # Absolute path: the operator reading this message is rarely in the
    # server's CWD. Same process as the spawn, so resolve() matches the file
    # actually created in create_job.
    log_hint = (_job_output_dir(row.job_id) / "run.log").resolve()
    # Guarded update, not a blind write: the child commits its own terminal
    # status (completed/failed) just before exiting, and this poll may hold a
    # row read from before that commit. WHERE status='running' makes the
    # child's terminal status win the race.
    db.query(ScanJob).filter(
        ScanJob.job_id == row.job_id, ScanJob.status == "running"
    ).update(
        {
            "status": "failed",
            "completed_at": _utcnow_naive(),
            "error_message": (
                f"Scan process (pid {row.pid}) exited without completing "
                f"(exit code {returncode}). See {log_hint} for captured output."
            ),
        },
        synchronize_session=False,
    )
    db.commit()
    db.refresh(row)


@write_router.post("/jobs", status_code=201)
def create_job(payload: ScanSubmitRequest, db: Session = Depends(get_db)) -> dict:
    """Create a scan_jobs row and spawn run_scan.py as a subprocess. Non-blocking."""
    # AUDIT-07: validate and normalize targets before any DB write or subprocess spawn.
    from quirk.util.targets import parse_target_tokens
    try:
        valid_fqdns, valid_cidrs = parse_target_tokens(payload.targets)
    except ValueError:
        # Phase 269 gap closure (DASH-14 / SC2): the parser's message quotes
        # the bad token; the dashboard answers with a fixed sentence instead.
        raise HTTPException(
            status_code=422,
            detail=(
                "targets contains an entry that is not a valid hostname, IP "
                "address or CIDR range (use a comma-separated list such as "
                "example.com,10.0.0.5,192.168.1.0/24)"
            ),
        ) from None

    all_valid_tokens = valid_fqdns + valid_cidrs
    if not all_valid_tokens:
        raise HTTPException(
            status_code=422,
            detail="No valid targets provided — targets must not be empty or whitespace-only",
        )

    # Phase 143 / TAIL-02 / D-04: server-enforced trusted-targets consent gate.
    # 225.1 / D-03, D-07: one tolerant reader; an unreadable server config is a
    # 503, never an empty (allow-all) list. Overlay connector hosts are checked too.
    from quirk.util.server_config import load_server_security
    from quirk.util.target_trust import (
        connector_host_values,
        is_target_trusted,
        refusal_message,
    )
    from quirk.util.server_settings import resolve_server_settings, server_job_block
    # Phase 250 / D-13: admin-aware, and still fail-closed on a YAML read error.
    sec = load_server_security(db=db)
    if sec.error:
        logger.error("Server security configuration could not be read: %s", sec.error)
        raise HTTPException(status_code=503, detail=format_error("DASHBOARD-014"))
    # WR-04: the job block's resolve is a second read of config.yaml; its error
    # must fail closed too, or admin values drop silently from the job.
    resolved = resolve_server_settings(db)
    if resolved.error:
        logger.error("Server configuration could not be read: %s", resolved.error)
        raise HTTPException(status_code=503, detail=format_error("DASHBOARD-014"))
    server_block = server_job_block(resolved)
    trusted_targets_cfg: list = sec.trusted_targets
    if trusted_targets_cfg:
        for _target in all_valid_tokens:
            _result = is_target_trusted(_target, trusted_targets_cfg)
            if not _result.ok:
                raise HTTPException(
                    status_code=422,
                    detail=refusal_message(_result),
                )
        # Phase 250 / D-01 / Pitfall 5: include_ips are scanned as single
        # hosts, so they get the same submit-time gate as Targets rather than
        # failing later inside run_scan.
        for _target in payload.include_ips or []:
            _result = is_target_trusted(_target, trusted_targets_cfg)
            if not _result.ok:
                raise HTTPException(
                    status_code=422,
                    detail=refusal_message(_result, "include_ips").replace(
                        "(connectors.include_ips)", "(include_ips)"
                    ),
                )
        for _field, _host in connector_host_values(payload.connectors or {}):
            _result = is_target_trusted(_host, trusted_targets_cfg)
            if not _result.ok:
                raise HTTPException(
                    status_code=422,
                    detail=refusal_message(_result, _field),
                )

    # Phase 250 / PARITY-10 / D-04: OpenAPI spec gates. Everything is validated
    # (and an upload decoded to memory) BEFORE any file is written, so a 422
    # leaves no stored spec. The scan-time fetch check stays authoritative.
    spec_upload_bytes: Optional[bytes] = None
    spec_upload_ext = "json"
    spec_path_value: Optional[str] = None
    try:
        if payload.openapi_spec_url:
            validate_spec_url_policy(
                payload.openapi_spec_url,
                all_valid_tokens,
                sec.trusted_targets,
                sec.allow_internal_targets,
            )
            spec_path_value = payload.openapi_spec_url
        elif payload.openapi_spec_upload is not None:
            spec_upload_bytes, spec_upload_ext = decode_spec_upload(
                payload.openapi_spec_upload.content_b64
            )
    except SpecInputError as exc:
        raise HTTPException(status_code=422, detail=http_detail(exc)) from None

    # Phase 144 / D-02: large ranges are now chunked, not rejected. nmap
    # discovery used to run as a single subprocess covering the entire target
    # set with one hardcoded 300s timeout — an oversized CIDR would grind
    # through nmap's --host-timeout 10s per unreachable host until that wall
    # clock killed it. The discovery batch loop (run_scan.py, Plan 144-02)
    # now splits the deduplicated host list into _MAX_HOSTS_PER_CIDR-sized
    # sequential batches, each with its own fresh timeout, so no total-range
    # ceiling is needed here anymore — this block is informational-only
    # (logs the projected batch count) and never raises for host count.
    _force_nmap = payload.enable_nmap or payload.port_scope in ("top1000", "all")
    if _force_nmap and valid_cidrs:
        import ipaddress as _ipaddress
        import math as _math
        from quirk.scanner.target_expander import _MAX_HOSTS_PER_CIDR
        _total_nmap_hosts = len(valid_fqdns)
        for _cidr in valid_cidrs:
            _net = _ipaddress.ip_network(_cidr, strict=False)
            _total_nmap_hosts += _net.num_addresses
        _projected_batches = _math.ceil(_total_nmap_hosts / _MAX_HOSTS_PER_CIDR) or 1
        logger.info(
            "new job: %d nmap discovery hosts projected across %d sequential "
            "batch(es) of up to %d hosts each (Phase 144 chunked discovery, "
            "no reject ceiling)",
            _total_nmap_hosts, _projected_batches, _MAX_HOSTS_PER_CIDR,
        )

    # Re-join stripped tokens; this is what gets stored and passed to the scanner.
    normalized_targets = ",".join(all_valid_tokens)

    # Phase 193 / PARITY-02 / D-08: server-side availability re-check — the
    # client's disabled Switch (ConnectorsPanel) is UX only, never the
    # guarantee (T-193-23). Evaluate the FULLY RESOLVED post-apply_profile
    # connector state via the same `resolve_effective_config` the GET
    # /api/config/effective route uses, not just the raw `payload.connectors`
    # delta, so a vertical preset silently enabling an unavailable connector
    # is also caught (T-193-24). Placed before any ScanJob row or output
    # directory is created, so a 422 here leaves no trace.
    from quirk.dashboard.api.config_preview import resolve_effective_config
    from quirk.dashboard.api.connector_availability import probe_all_connectors
    from quirk.util.server_config import ServerConfigError

    # Phase 194 / PARITY-04 / D-01: same try block as build_job_config_dict
    # below -- a parse_port_spec ValueError from an advanced ports_tls value
    # becomes 422 here too. Passed to resolve_effective_config as well so the
    # D-08 availability gate evaluates the same fully-resolved config the
    # scan will run with.
    try:
        scan_overlay, assessment_overlay, targets_overlay = build_per_scan_overlays(
            payload.advanced, payload.assessment,
            payload.include_ips, payload.exclude_ips,
        )
        resolved_cfg, _resolved_dict, _preset_changed = resolve_effective_config(
            targets=normalized_targets,
            profile=payload.profile,
            calibration=payload.calibration,
            enable_nmap=payload.enable_nmap,
            port_scope=payload.port_scope,
            custom_ports=payload.custom_ports,
            connectors_overlay=payload.connectors,
            scan_overlay=scan_overlay,
            assessment_overlay=assessment_overlay,
            targets_overlay=targets_overlay,
            openapi_spec_path=spec_path_value or (
                "uploaded file" if spec_upload_bytes is not None else None
            ),
            db=db,
        )
    except ServerConfigError as exc:
        logger.error("Server security configuration could not be read: %s", exc)
        raise HTTPException(status_code=503, detail=format_error("DASHBOARD-014")) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    availability = probe_all_connectors()
    unavailable_offenders = []
    for field in dataclasses.fields(resolved_cfg.connectors):
        flag_name = field.name
        if not flag_name.startswith("enable_"):
            continue
        if not getattr(resolved_cfg.connectors, flag_name, False):
            continue
        entry = availability.get(flag_name)
        if entry is not None and not entry.available:
            unavailable_offenders.append(entry)
    if unavailable_offenders:
        detail = "; ".join(
            f"Scan rejected: {entry.label} is not available in this environment "
            f"({entry.reason})"
            for entry in unavailable_offenders
        )
        raise HTTPException(status_code=422, detail=detail)

    job_id = str(uuid.uuid4())
    db_path = _default_db_path()
    output_dir = _job_output_dir(job_id)
    output_dir.mkdir(parents=True, exist_ok=True)
    if spec_upload_bytes is not None:
        # Server-chosen name inside the job dir; the client filename is never used.
        # The bytes are written only after every later 422 gate (config build,
        # credentials), just before config.yaml, so a rejected submit leaves
        # no stored spec.
        spec_file = output_dir / f"openapi-spec.{spec_upload_ext}"
        spec_path_value = str(spec_file.resolve())

    row = ScanJob(
        job_id=job_id,
        status="queued",
        target=normalized_targets,
        profile=payload.profile,
        calibration=payload.calibration,
        enable_nmap=payload.enable_nmap,
        started_at=_utcnow_naive(),
    )
    db.add(row)
    db.flush()

    # Phase 120 / AC-03: server-policy only; client-supplied value (if any) is
    # dropped by ScanSubmitRequest extra="ignore". We source the flag from the
    # server-side config — QUIRK_CONFIG_PATH env wins, falling back to
    # ./config.yaml. Any resolution failure defaults to False (fail-safe deny).
    allow_internal = sec.allow_internal_targets

    # Phase 193 / PARITY-02 (D-13/D-14): connectors_overlay threads the
    # operator's accepted toggles into the job YAML — build_job_config_dict
    # already merges it LAST, after the custom-port-scope suppression.
    try:
        config_dict = build_job_config_dict(
            output_dir, normalized_targets, db_path, payload.calibration,
            allow_internal_targets=allow_internal,
            trusted_targets=sec.trusted_targets,
            port_scope=payload.port_scope,
            custom_ports=payload.custom_ports,
            connectors_overlay=payload.connectors,
            scan_overlay=scan_overlay,
            assessment_overlay=assessment_overlay,
            targets_overlay=targets_overlay,
            openapi_spec_path=spec_path_value,
            server_settings=server_block,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    # Phase 193 / PARITY-03 / D-09/D-11/D-12: credential VALUES are held in a
    # request-local variable ONLY (never assigned to `row`, never merged into
    # `config_dict`'s values, never logged) and injected into the scan
    # subprocess's environment below. The job YAML gets env-var NAMES ONLY,
    # via `credential_yaml_fragment` (`broker_credentials`/`snmp_v3_credentials`
    # — never a bare credential value).
    try:
        injected_env, credential_yaml_fragment = _build_credential_env(payload.credentials)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    # D-15: connectors enabled with every declared credential field blank
    # warn, never block. Computed against the fully resolved connector state
    # from the D-08 gate above (`resolved_cfg`).
    credential_warnings = _connectors_with_blank_credential_warnings(
        resolved_cfg.connectors, payload.credentials
    )

    if credential_yaml_fragment:
        # Phase 193 review CR-02: `broker_credentials` is a TOP-LEVEL
        # AppConfig key (quirk/config.py reads `raw.get("broker_credentials")`)
        # — writing it under `connectors:` would trip the loader's
        # unknown-connector-key filter and be silently discarded.
        # `snmp_v3_credentials` IS a genuine ConnectorsCfg field and stays
        # under `connectors:`.
        broker_fragment = credential_yaml_fragment.get("broker_credentials")
        if broker_fragment:
            config_dict["broker_credentials"] = broker_fragment
        connectors_fragment = {
            k: v
            for k, v in credential_yaml_fragment.items()
            if k != "broker_credentials"
        }
        if connectors_fragment:
            config_dict["connectors"] = {
                **config_dict.get("connectors", {}),
                **connectors_fragment,
            }

    if spec_upload_bytes is not None:
        spec_file.write_bytes(spec_upload_bytes)

    config_path = str(output_dir / "config.yaml")
    with open(config_path, "w") as fh:
        yaml.dump(config_dict, fh, default_flow_style=False)

    cmd = [
        sys.executable, "-m", "run_scan",
        "--config", config_path,
        "--profile", payload.profile,
        "--quiet",
        "--db-path", db_path,
        "--job-id", job_id,
    ]
    # Phase 121: auto-enable nmap for wide port scopes; honor user's explicit
    # enable_nmap checkbox for common/custom scopes (RESEARCH Pitfall 5).
    force_nmap = payload.port_scope in ("top1000", "all")
    if payload.enable_nmap or force_nmap:
        # Phase 146 / DISC-05, Pitfall 2: no static timeout is passed here —
        # the spawned run_scan.py process computes a per-batch timeout via
        # discovery_timeout_for_batch(), which is the only place that knows
        # batch sizes. That helper's hard min(..., 300) clamp is what
        # enforces the 300s ceiling now, not a static CLI flag.
        cmd += ["--discovery", "nmap"]

    # Phase 250 / D-06: the Code Signing switch must reach run_scan. The flag
    # derives only from the validated, resolved boolean (T-250-16).
    if getattr(resolved_cfg.connectors, "enable_codesign", False):
        cmd.append("--inventory-code-signing")

    # Pitfall 2: non-blocking — do not call communicate or proc.wait.
    # stdin=DEVNULL prevents the subprocess from inheriting the server's TTY;
    # without this, probe-budget and fuzz-gate input() prompts block silently.
    #
    # Capture stdout+stderr to a per-job log file rather than discarding them.
    # When run_scan dies on startup (bad config, missing dep, systemd sandbox
    # denial) the error lands here instead of /dev/null, so the failure is
    # diagnosable. The child dups the fd at exec, so the parent closes its own
    # handle immediately after Popen.
    log_path = output_dir / "run.log"
    log_fh = open(log_path, "wb")
    try:
        # Phase 193 / PARITY-03 / D-09: env is the PARENT environment merged
        # with the request-local injected credential vars — never a bare
        # dict of only `injected_env` (that would drop PATH/PYTHONPATH/
        # QUIRK_CONFIG_PATH and break every scan), and never
        # a direct assignment into os.environ (mutating it in place) of the server process (a race
        # under FastAPI's threadpool — two concurrent create_job calls would
        # stomp each other's env vars). `injected_env` is never stored beyond
        # this call (D-12).
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            env={**os.environ, **injected_env},
        )
    finally:
        log_fh.close()
    with _PROCS_LOCK:
        _PROCS[job_id] = proc
    row.pid = proc.pid
    row.status = "running"
    db.commit()

    response: dict = {"job_id": job_id, "status": "running"}
    if credential_warnings:
        response["credential_warnings"] = credential_warnings

    logger.info("scan_job created job_id=%s pid=%d target=%s", job_id, proc.pid, payload.targets)
    return response


@read_router.get("/jobs/{job_id}", response_model=JobStatusResponse)
def get_job(job_id: str, db: Session = Depends(get_db)) -> JobStatusResponse:
    row = _get_or_404(db, job_id)
    _reconcile_if_dead(db, row)
    return _to_response(row)


@read_router.get("/jobs/{job_id}/config", response_model=JobConfigResponse)
def get_job_config(job_id: str, db: Session = Depends(get_db)) -> JobConfigResponse:
    """Phase 250 / PARITY-12 / D-09: a past job's redacted config plus the New
    Scan form state it maps back to, for Clone.

    ``_get_or_404`` validates the id against the DB before any path is built.
    A job directory that is gone (e.g. the server restarted in another CWD)
    is a 404 with a fixed message -- the frontend falls back to the row data.
    """
    from quirk.config_redaction import _redact_value
    from quirk.util.yaml_strict import safe_load_strict

    row = _get_or_404(db, job_id)
    config_path = _job_output_dir(row.job_id) / "config.yaml"
    try:
        with open(config_path, "r") as fh:
            raw = safe_load_strict(fh)
    except (OSError, yaml.YAMLError):
        raise HTTPException(status_code=404, detail=format_error("DASHBOARD-008")) from None
    if not isinstance(raw, dict):
        raise HTTPException(status_code=404, detail=format_error("DASHBOARD-008"))
    form, notices = job_config_to_form(raw, row)
    redacted = {
        section: _redact_value(value, section if isinstance(section, str) else "")
        for section, value in raw.items()
    }
    return JobConfigResponse(config=redacted, form=form, notices=notices)


@write_router.delete("/jobs/{job_id}", status_code=204)
def cancel_job(job_id: str, db: Session = Depends(get_db)) -> None:
    row = _get_or_404(db, job_id)
    if row.pid and row.status == "running":
        try:
            os.kill(row.pid, signal.SIGTERM)
        except ProcessLookupError:
            # Race: process already exited. Optimistic cancel proceeds anyway.
            pass
    row.status = "cancelled"
    row.completed_at = _utcnow_naive()
    db.commit()
    return None
