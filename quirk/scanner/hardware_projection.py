"""Shared hardware-device projection (Phase 262 D-09).

Phase 262 W-3: the per-device hardware dict was hand-copied at three sites
(CLI writer, dashboard, merge) and the merge copy silently lost the CVE keys,
so a merged CBOM never carried ``quirk:hw-cve-ids``. This module is the single
projection used by the writer and merge paths.

It is fastapi-free on purpose: ``quirk.merge.scan`` and ``quirk.reports.writer``
run from the CLI, which must not need the ``[dashboard]`` extra.
"""
import logging

from quirk.scanner import hw_cve

logger = logging.getLogger(__name__)


def correlate_hardware_cves(device) -> dict:
    """Return the four ``cve_*`` keys for one device.

    All None when the vendor is unidentified (Phase 142 D-03) or when
    correlation raises (259 WR-06: one device's error never skips the section).
    """
    out = {
        "cve_matches": None,
        "cve_confidence": None,
        "cve_attempted": None,
        "cve_not_compared": None,
    }
    vendor = getattr(device, "vendor", None)
    if not vendor or vendor == "Unknown":
        return out
    try:
        firmware = hw_cve.firmware_for_correlation(device)
        result = hw_cve.correlate_device(
            device.vendor, device.model, firmware,
            os_family=hw_cve.os_family_for_correlation(device),
        )
        out["cve_matches"] = result.matches
        out["cve_confidence"] = result.confidence
        out["cve_attempted"] = result.attempted
        out["cve_not_compared"] = result.not_compared
    except Exception:
        logger.warning(
            "CVE correlation failed for one hardware device (non-fatal)",
            exc_info=True,
        )
        out = dict.fromkeys(out)
    return out


def project_hardware_device(device) -> dict:
    """Project one HardwareDevice row to the dict the renderers and CBOM read."""
    d = device
    tier = getattr(d, "remediation_tier", "Tier N/A") or "Tier N/A"
    proj = {
        "vendor": d.vendor,
        "model": d.model,
        "host": d.host,
        "port": d.port,
        "pqc_status": d.pqc_status,
        "remediation_tier": tier,
        "confidence": d.confidence,
        "fingerprint_method": d.fingerprint_method,
        "eol_date": d.eol_date.isoformat() if d.eol_date else None,
        # SNMP-02 / Phase 133
        "snmp_sysdescr": getattr(d, "snmp_sysdescr", None),
        "snmp_sysname": getattr(d, "snmp_sysname", None),
        "snmp_sysobjectid": getattr(d, "snmp_sysobjectid", None),
        "snmp_vendor": getattr(d, "snmp_vendor", None),
        # SNMPV3-02 / Phase 139
        "snmp_version": getattr(d, "snmp_version", None),
        "snmp_auth_protocol": getattr(d, "snmp_auth_protocol", None),
        "snmp_priv_protocol": getattr(d, "snmp_priv_protocol", None),
        "bridge_evidence_json": getattr(d, "bridge_evidence_json", None),
        "bridge_confirmed_at": getattr(d, "bridge_confirmed_at", None),
        # OTICS-06 / Phase 141
        "modbus_vendor": getattr(d, "modbus_vendor", None),
        "modbus_model": getattr(d, "modbus_model", None),
        "modbus_firmware": getattr(d, "modbus_firmware", None),
        "modbus_probe_state": getattr(d, "modbus_probe_state", None),
        "bacnet_vendor": getattr(d, "bacnet_vendor", None),
        "bacnet_model": getattr(d, "bacnet_model", None),
        "bacnet_firmware": getattr(d, "bacnet_firmware", None),
        "bacnet_probe_state": getattr(d, "bacnet_probe_state", None),
    }
    proj.update(correlate_hardware_cves(d))
    # Phase 159 HWLC-13: NULL must read as False.
    proj["is_partial_scan"] = bool(getattr(d, "is_partial_scan", False))
    return proj
