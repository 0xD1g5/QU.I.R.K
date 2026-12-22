"""Scoring-free dashboard hardware projection (Phase 262 D-07/D-09).

Shared by the per-scan ``/api/scan/latest`` and the fleet ``/api/hardware/fleet``
routes. Both hand it a device list; this module never queries the database and
never imports the scan route module (``routes/hardware_drift.py`` is imported by that
module, so the dependency must point one way). Kept advisory-only by design
(T-156-04): nothing here feeds the score.
"""
import logging

from quirk.cbom.bridge import _confirm_upstream_mitigation, _detect_crypto_bridges
from quirk.dashboard.api._timestamp_utils import stamp_utc_iso
from quirk.dashboard.api.schemas import (
    FleetHardwareFinding,
    HardwareComponent,
    HardwareFinding,
)
from quirk.scanner import hw_cve
from quirk.scanner.hardware_projection import correlate_hardware_cves
from quirk.scanner.hardware_tier import TIER_ORDER as _TIER_ORDER
from quirk.scanner.hardware_tier import TIER_PLANNING_WINDOW

logger = logging.getLogger(__name__)

_TIER_SEVERITY = {
    "Tier 1": "HIGH",
    "Tier 2": "MEDIUM",
    "Tier 3": "LOW",
    "Tier N/A": "INFO",
}

_METHOD_LABEL = {
    "ssh_banner": "SSH Banner",
    "http_mgmt": "HTTP Mgmt",
}


def _bridge_status_by_host(devices) -> dict:
    """Phase 140 BRIDGE-03: bridge-pairing + evidence-gated promotion."""
    bridge_dicts = [
        {
            "host": getattr(d, "host", "") or "",
            "pqc_status": getattr(d, "pqc_status", "unknown") or "unknown",
            "bridge_evidence_json": getattr(d, "bridge_evidence_json", None),
        }
        for d in devices
    ]
    confirmed = _confirm_upstream_mitigation(_detect_crypto_bridges(bridge_dicts))
    return {c["host"]: c.get("bridge_status") for c in confirmed}


def project_hardware_findings(devices) -> list[HardwareFinding]:
    """Synthesize HardwareFinding list from a device list.

    Advisory-only (Phase 128 HWCOMPAT-SCORE-LOCK): any mapping error is
    non-fatal and returns an empty list.
    """
    try:
        if not devices:
            return []
        bridge_status_by_host = _bridge_status_by_host(devices)

        results: list[HardwareFinding] = []
        for d in devices:
            tier = getattr(d, "remediation_tier", None) or "Tier N/A"
            vendor = getattr(d, "vendor", "Unknown") or "Unknown"
            model = getattr(d, "model", None) or None
            pqc_status = getattr(d, "pqc_status", "unknown") or "unknown"
            confidence = getattr(d, "confidence", "unknown") or "unknown"
            fp_method = getattr(d, "fingerprint_method", "unknown") or "unknown"
            eol_iso = stamp_utc_iso(getattr(d, "eol_date", None))
            host = getattr(d, "host", "") or ""
            port = getattr(d, "port", 0) or 0

            severity = _TIER_SEVERITY.get(tier, "INFO")
            title = f"{vendor} {model or 'Device'} - Hardware PQC Advisory"
            description = (
                f"PQC status: {pqc_status}. "
                f"Confidence: {confidence}. "
                f"Method: {_METHOD_LABEL.get(fp_method, fp_method)}."
            )
            remediation = TIER_PLANNING_WINDOW.get(tier, "Review device PQC roadmap")
            quantum_risk = (
                "quantum-safe" if pqc_status == "supported" else "quantum-vulnerable"
            )

            # Phase 262 D-09: shared CVE block (vendor gate + per-device
            # failure isolation live in correlate_hardware_cves).
            cve = correlate_hardware_cves(d)
            cve_matches = cve["cve_matches"]
            if cve_matches is not None:
                cve_matches = [
                    {
                        "cve_id": m["cve_id"],
                        "severity": m["severity"],
                        "source_url": m.get("source_url") or hw_cve.nvd_url(m["cve_id"]),
                    }
                    for m in cve_matches
                ]

            results.append(HardwareFinding(
                host=host,
                port=port,
                severity=severity,
                title=title,
                description=description,
                remediation=remediation,
                quantum_risk=quantum_risk,
                vendor=vendor,
                model=model,
                pqc_status=pqc_status,
                remediation_tier=tier,
                confidence=confidence,
                fingerprint_method=fp_method,
                eol_date=eol_iso,
                snmp_version=getattr(d, "snmp_version", None),  # Phase 139 SNMPV3-02
                bridge_status=bridge_status_by_host.get(host),  # Phase 140 BRIDGE-03
                modbus_vendor=getattr(d, "modbus_vendor", None),
                modbus_model=getattr(d, "modbus_model", None),
                modbus_firmware=getattr(d, "modbus_firmware", None),
                modbus_probe_state=getattr(d, "modbus_probe_state", None),
                bacnet_vendor=getattr(d, "bacnet_vendor", None),
                bacnet_model=getattr(d, "bacnet_model", None),
                bacnet_firmware=getattr(d, "bacnet_firmware", None),
                bacnet_probe_state=getattr(d, "bacnet_probe_state", None),
                cve_matches=cve_matches,
                cve_confidence=cve["cve_confidence"],
                cve_attempted=cve["cve_attempted"],
                cve_not_compared=cve["cve_not_compared"],  # 259 review WR-05
                is_partial_scan=bool(getattr(d, "is_partial_scan", False)),
            ))

        results.sort(key=lambda f: _TIER_ORDER.get(f.remediation_tier, 99))
        return results
    except Exception:
        logger.exception("project_hardware_findings failed (advisory-only, skipping)")
        return []


def last_seen_kind(device) -> str:
    """Derive how a fleet device was last seen (Phase 262 D-04/D-08).

    sensor push beats everything; else a scan key plus is_partial_scan is a
    check-in; else a scan key is a full scan; no keys is pre-5.33 (unrecorded).
    """
    if getattr(device, "push_payload_id", None):
        return "sensor_push"
    if getattr(device, "scan_run_id", None):
        return "check_in" if getattr(device, "is_partial_scan", False) else "scan"
    return "unrecorded"


def project_fleet_findings(devices) -> list[FleetHardwareFinding]:
    """Fleet projection: HardwareFinding fields plus per-row provenance (D-07).

    Advisory-only and non-fatal: any error returns an empty list.
    """
    try:
        if not devices:
            return []
        devices = list(devices)
        results: list[FleetHardwareFinding] = []
        # project_hardware_findings sorts by tier, so project one device at a
        # time (bridge pairing needs the whole list, so pass it per call and
        # pick this device's finding by identity of the single-device call).
        bridge_status = _bridge_status_by_host(devices)
        for d in devices:
            base = project_hardware_findings([d])
            if not base:
                continue
            data = base[0].model_dump()
            host = getattr(d, "host", "") or ""
            data["bridge_status"] = bridge_status.get(host)
            results.append(FleetHardwareFinding(
                **data,
                last_seen_kind=last_seen_kind(d),
                scan_run_id=getattr(d, "scan_run_id", None),
                push_payload_id=getattr(d, "push_payload_id", None),
                scanned_at=stamp_utc_iso(getattr(d, "scanned_at", None)),
            ))
        results.sort(key=lambda f: _TIER_ORDER.get(f.remediation_tier, 99))
        return results
    except Exception:
        logger.exception("project_fleet_findings failed (advisory-only, skipping)")
        return []


def project_hardware_components(devices) -> list[HardwareComponent]:
    """Build HardwareComponent list from a device list (advisory-only, CBOM-02)."""
    try:
        if not devices:
            return []
        bridge_status_by_host = _bridge_status_by_host(devices)

        results: list[HardwareComponent] = []
        for d in devices:
            host = getattr(d, "host", "") or ""
            results.append(HardwareComponent(
                host=host,
                port=getattr(d, "port", 0) or 0,
                vendor=getattr(d, "vendor", "Unknown") or "Unknown",
                model=getattr(d, "model", None) or "Unknown",
                pqc_status=getattr(d, "pqc_status", "unknown") or "unknown",
                remediation_tier=getattr(d, "remediation_tier", None) or "Tier N/A",
                snmp_version=getattr(d, "snmp_version", None),
                snmp_auth_protocol=getattr(d, "snmp_auth_protocol", None),
                snmp_priv_protocol=getattr(d, "snmp_priv_protocol", None),
                bridge_status=bridge_status_by_host.get(host),
                modbus_vendor=getattr(d, "modbus_vendor", None),
                modbus_model=getattr(d, "modbus_model", None),
                modbus_firmware=getattr(d, "modbus_firmware", None),
                modbus_probe_state=getattr(d, "modbus_probe_state", None),
                bacnet_vendor=getattr(d, "bacnet_vendor", None),
                bacnet_model=getattr(d, "bacnet_model", None),
                bacnet_firmware=getattr(d, "bacnet_firmware", None),
                bacnet_probe_state=getattr(d, "bacnet_probe_state", None),
            ))
        results.sort(key=lambda c: _TIER_ORDER.get(c.remediation_tier, 99))
        return results
    except Exception:
        logger.exception("project_hardware_components failed (advisory-only, skipping)")
        return []
