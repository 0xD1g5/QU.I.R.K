"""Phase 127 — HWCOMPAT-01 hardware scanner behavior contract tests.

No network connections are made. CryptoEndpoint fixtures have service_detail
set directly to simulate SSH banner data already captured by ssh_scanner.py.
HTTP mgmt path is out of scope for these unit tests (no live socket/HTTP).

Fixture note: CryptoEndpoint.__new__(CryptoEndpoint) creates an uninstrumented
SQLAlchemy object. Attributes are set via ep.__dict__ to bypass ORM
instrumentation (avoids AttributeError on NoneType in SQLAlchemy 2.x when
there is no active mapper state — the conftest DB session is not required for
these pure-logic tests).
"""
from __future__ import annotations

import json


def _make_ep(host: str, port: int, service_detail: str, ssh_audit_json=None):
    """Create a CryptoEndpoint fixture without DB/ORM setup."""
    from quirk.models import CryptoEndpoint
    ep = CryptoEndpoint.__new__(CryptoEndpoint)
    ep.__dict__["host"] = host
    ep.__dict__["port"] = port
    ep.__dict__["protocol"] = "SSH"
    ep.__dict__["service_detail"] = service_detail
    ep.__dict__["ssh_audit_json"] = ssh_audit_json
    return ep


# ------------ Cisco SSH banner: high-confidence match ------------

def test_cisco_ssh_banner_high_confidence() -> None:
    from quirk.scanner.hardware_scanner import fingerprint_one

    ep = _make_ep("10.0.0.1", 22, "SSH-2.0-Cisco-1.25")
    device = fingerprint_one(ep, timeout=3)

    assert device.vendor == "Cisco"
    assert device.confidence in {"high", "medium"}
    assert device.fingerprint_method == "ssh_banner"


# ------------ Unknown banner: never suppressed (D-06) ------------

def test_unknown_banner_not_suppressed() -> None:
    from quirk.scanner.hardware_scanner import fingerprint_one

    ep = _make_ep("10.0.0.2", 22, "SSH-2.0-OpenSSH_9.6")
    device = fingerprint_one(ep)

    # D-06: vendor=Unknown rows are never suppressed
    assert device.vendor == "Unknown"
    assert device.confidence in {"low", "unknown"}


# ------------ Batch function: one result per endpoint, Unknown emitted ------------

def test_fingerprint_hardware_returns_one_per_endpoint() -> None:
    from quirk.scanner.hardware_scanner import fingerprint_hardware

    ep_cisco = _make_ep("10.0.0.1", 22, "SSH-2.0-Cisco-1.25")
    ep_unknown = _make_ep("10.0.0.3", 22, "SSH-2.0-dropbear_2022.83")

    results = fingerprint_hardware([ep_cisco, ep_unknown])

    assert len(results) == 2

    hosts_in_output = {d.host for d in results}
    assert "10.0.0.1" in hosts_in_output
    assert "10.0.0.3" in hosts_in_output

    # D-06: Unknown rows must appear in results (not dropped)
    unknown_rows = [d for d in results if d.vendor == "Unknown"]
    assert len(unknown_rows) >= 1


# ------------ Phase 154 HWLC-01/02: SSH host-key fingerprint extraction ------------

_SSH_AUDIT_JSON_HIGH = json.dumps(
    {
        "fingerprints": [
            {"hash_alg": "SHA256", "hash": "SHA256:abc123"},
        ]
    }
)


def _no_op_probes(monkeypatch) -> None:
    """Monkeypatch outbound network probes so no test makes a real connection."""
    import quirk.scanner.hardware_scanner as hw_mod

    monkeypatch.setattr(hw_mod, "_probe_http_mgmt", lambda host, port, timeout: None)
    monkeypatch.setattr(
        "quirk.scanner.snmp_scanner.probe_snmp_target",
        lambda *a, **kw: {"snmp_sysdescr": None, "snmp_sysname": None, "snmp_sysobjectid": None},
    )


def test_fingerprint_one_extracts_ssh_host_key_fingerprint(monkeypatch) -> None:
    from quirk.scanner.hardware_scanner import fingerprint_one

    _no_op_probes(monkeypatch)
    ep = _make_ep(
        "10.0.0.4", 22, "SSH-2.0-dropbear_2022.83", ssh_audit_json=_SSH_AUDIT_JSON_HIGH
    )
    device = fingerprint_one(ep, timeout=3)

    assert device.ssh_host_key_fingerprint == "SHA256:abc123"
    assert device.match_confidence == "high"


def test_fingerprint_one_without_ssh_audit_is_low_confidence(monkeypatch) -> None:
    from quirk.scanner.hardware_scanner import fingerprint_one

    _no_op_probes(monkeypatch)
    ep = _make_ep("10.0.0.5", 22, "SSH-2.0-dropbear_2022.83", ssh_audit_json=None)
    device = fingerprint_one(ep, timeout=3)

    assert device.ssh_host_key_fingerprint is None
    assert device.match_confidence == "low"


def test_fingerprint_one_extracts_fingerprint_even_when_vendor_identified() -> None:
    from quirk.scanner.hardware_scanner import fingerprint_one

    ep = _make_ep(
        "10.0.0.6", 22, "SSH-2.0-Cisco-1.25", ssh_audit_json=_SSH_AUDIT_JSON_HIGH
    )
    device = fingerprint_one(ep, timeout=3)

    assert device.vendor != "Unknown"
    assert device.match_confidence == "high"


def test_fingerprint_one_malformed_ssh_audit_json_is_low_confidence(monkeypatch) -> None:
    from quirk.scanner.hardware_scanner import fingerprint_one

    _no_op_probes(monkeypatch)
    ep = _make_ep(
        "10.0.0.7", 22, "SSH-2.0-dropbear_2022.83", ssh_audit_json="{not json"
    )
    device = fingerprint_one(ep, timeout=3)

    assert device.match_confidence == "low"
    assert device.ssh_host_key_fingerprint is None


# ------------ Phase 154 HWLC-01/02: probe_status classification ------------

def test_probe_status_success_on_unknown_vendor(monkeypatch) -> None:
    from quirk.scanner.hardware_scanner import fingerprint_one

    _no_op_probes(monkeypatch)
    ep = _make_ep("10.0.0.8", 22, "SSH-2.0-dropbear_2022.83")
    device = fingerprint_one(ep, timeout=3)

    assert device.vendor == "Unknown"
    assert device.probe_status == "success"


def test_probe_status_failed_when_nothing_responds(monkeypatch) -> None:
    from quirk.scanner.hardware_scanner import fingerprint_one

    _no_op_probes(monkeypatch)
    ep = _make_ep("10.0.0.9", 22, "")
    device = fingerprint_one(ep, timeout=3)

    assert device.probe_status == "failed"


def test_probe_status_failed_on_probe_exception(monkeypatch) -> None:
    import quirk.scanner.hardware_scanner as hw_mod
    from quirk.scanner.hardware_scanner import fingerprint_one

    def _raise(*a, **kw):
        raise RuntimeError("simulated probe failure")

    monkeypatch.setattr(hw_mod, "_match_matrix", _raise)
    ep = _make_ep("10.0.0.10", 22, "SSH-2.0-Cisco-1.25")
    device = fingerprint_one(ep, timeout=3)

    assert device.probe_status == "failed"


def test_probe_status_success_on_http_response_without_vendor_match(monkeypatch) -> None:
    import quirk.scanner.hardware_scanner as hw_mod
    from quirk.scanner.hardware_scanner import fingerprint_one

    monkeypatch.setattr(
        hw_mod,
        "_probe_http_mgmt",
        lambda host, port, timeout: {"entry": None, "body": "", "responded": True},
    )
    monkeypatch.setattr(
        "quirk.scanner.snmp_scanner.probe_snmp_target",
        lambda *a, **kw: {"snmp_sysdescr": None, "snmp_sysname": None, "snmp_sysobjectid": None},
    )
    ep = _make_ep("10.0.0.11", 22, "")
    device = fingerprint_one(ep, timeout=3)

    assert device.probe_status == "success"
    assert device.vendor == "Unknown"


# ------------ Phase 155 HWLC-09/D-16/D-18: catalog-sourced eol_date ------------

import datetime as _dt_mod  # noqa: E402


def test_eol_date_populated_from_catalog_when_vendor_model_match(monkeypatch) -> None:
    from quirk.scanner import hardware_eol
    from quirk.scanner.hardware_scanner import fingerprint_one

    _no_op_probes(monkeypatch)
    fake_eol_date = _dt_mod.date(2028, 6, 1)
    monkeypatch.setattr(
        hardware_eol,
        "EOL_TABLE",
        {("Cisco", None): {"eol_date": "2028-06-01", "eos_date": None, "source_url": "https://example.test"}},
    )
    ep = _make_ep("10.0.0.20", 22, "SSH-2.0-Cisco-1.25")
    device = fingerprint_one(ep, timeout=3)

    assert device.vendor == "Cisco"
    assert device.eol_date == fake_eol_date
    assert isinstance(device.eol_date, _dt_mod.date)
    assert not isinstance(device.eol_date, str)


def test_eol_date_none_when_no_catalog_match(monkeypatch) -> None:
    from quirk.scanner import hardware_eol
    from quirk.scanner.hardware_scanner import fingerprint_one

    _no_op_probes(monkeypatch)
    monkeypatch.setattr(hardware_eol, "EOL_TABLE", {})
    ep = _make_ep("10.0.0.21", 22, "SSH-2.0-Cisco-1.25")
    device = fingerprint_one(ep, timeout=3)

    assert device.eol_date is None


def test_eol_date_never_a_string(monkeypatch) -> None:
    from quirk.scanner import hardware_eol
    from quirk.scanner.hardware_scanner import fingerprint_one

    _no_op_probes(monkeypatch)
    monkeypatch.setattr(
        hardware_eol,
        "EOL_TABLE",
        {("Cisco", None): {"eol_date": "2028-06-01", "eos_date": None, "source_url": "https://example.test"}},
    )
    ep = _make_ep("10.0.0.22", 22, "SSH-2.0-Cisco-1.25")
    device = fingerprint_one(ep, timeout=3)

    assert device.eol_date is None or not isinstance(device.eol_date, str)


def test_eol_date_populated_after_bacnet_resolved_vendor_model(monkeypatch) -> None:
    """A device whose vendor/model is only resolved by the BACnet step still
    receives its catalog eol_date — the apply_eol_date() call site runs after
    every vendor/model-resolution path in fingerprint_one()."""
    from types import SimpleNamespace
    from unittest.mock import patch

    from quirk.models import CryptoEndpoint
    from quirk.scanner import hardware_eol
    from quirk.scanner.hardware_scanner import fingerprint_one

    _no_op_probes(monkeypatch)

    monkeypatch.setattr(
        hardware_eol,
        "EOL_TABLE",
        {
            ("Johnson Controls", "Facility Explorer"): {
                "eol_date": "2027-01-01",
                "eos_date": None,
                "source_url": "https://example.test",
            }
        },
    )
    # bacnet_vendors resolves the raw numeric vendorID/model-name into these
    # canonical strings before EOL_TABLE lookup — patch resolution directly
    # so the test doesn't depend on the live curated resolver catalog.
    monkeypatch.setattr(
        "quirk.scanner.bacnet_vendors.resolve_bacnet_vendor",
        lambda raw: "Johnson Controls",
    )
    monkeypatch.setattr(
        "quirk.scanner.bacnet_vendors.resolve_bacnet_model_family",
        lambda vendor, raw: "Facility Explorer",
    )

    ep = CryptoEndpoint.__new__(CryptoEndpoint)
    ep.__dict__["host"] = "10.0.0.23"
    ep.__dict__["port"] = 80
    ep.__dict__["protocol"] = "TCP"
    ep.__dict__["service_detail"] = None
    ep.__dict__["ssh_audit_json"] = None

    cfg = SimpleNamespace(
        connectors=SimpleNamespace(
            enable_modbus=False, enable_bacnet=True, snmp_v3_credentials={}
        )
    )
    with patch("quirk.scanner.bacnet_scanner.probe_bacnet_target") as mock_probe:
        mock_probe.return_value = {
            "bacnet_vendor": "999",
            "bacnet_model": "raw-model-token",
            "bacnet_firmware": "2.3",
            "bacnet_probe_state": "identified",
        }
        device = fingerprint_one(ep, timeout=1, cfg=cfg)

    assert device.vendor == "Johnson Controls"
    assert device.model == "Facility Explorer"
    assert device.eol_date == _dt_mod.date(2027, 1, 1)


def test_apply_eol_date_exception_leaves_eol_date_none(monkeypatch) -> None:
    import quirk.scanner.hardware_scanner as hw_mod
    from quirk.scanner.hardware_scanner import fingerprint_one

    _no_op_probes(monkeypatch)

    def _raise(vendor, model):
        raise RuntimeError("simulated catalog failure")

    monkeypatch.setattr("quirk.scanner.hardware_eol.correlate_eol", _raise)
    ep = _make_ep("10.0.0.24", 22, "SSH-2.0-Cisco-1.25")
    device = fingerprint_one(ep, timeout=3)

    # Catalog failure must not propagate out of fingerprint_one()
    assert device.eol_date is None
    assert device.vendor == "Cisco"


def test_apply_eol_date_unit_never_reparses_string() -> None:
    """apply_eol_date() must assign correlate_eol()'s already-parsed date
    directly — never re-parse via fromisoformat (RESEARCH.md Pitfall 5)."""
    from quirk.models import HardwareDevice
    from quirk.scanner.hardware_scanner import apply_eol_date

    device = HardwareDevice(
        host="10.0.0.30",
        port=22,
        vendor="NoSuchVendor",
        model="NoSuchModel",
    )
    apply_eol_date(device)

    assert device.eol_date is None


def test_assign_tier_returns_na_for_pre_2030_catalog_eol_date(monkeypatch) -> None:
    """D-18: a device that received a pre-2030 catalog eol_date must be
    classified Tier N/A by the pre-existing assign_tier() override."""
    from quirk.scanner import hardware_eol
    from quirk.scanner.hardware_scanner import fingerprint_one
    from quirk.scanner.hardware_tier import assign_tier

    _no_op_probes(monkeypatch)
    monkeypatch.setattr(
        hardware_eol,
        "EOL_TABLE",
        {("Cisco", None): {"eol_date": "2028-06-01", "eos_date": None, "source_url": "https://example.test"}},
    )
    ep = _make_ep("10.0.0.25", 22, "SSH-2.0-Cisco-1.25")
    device = fingerprint_one(ep, timeout=3)

    assert device.eol_date == _dt_mod.date(2028, 6, 1)
    assert assign_tier(device) == "Tier N/A"


# ------------ Phase 259 (HWCVE-01, D-01 / A-01): firmware fill at fingerprint time ------------

_LAB_SYSDESCR = "Cisco IOS Software, Version 15.2(4)M3, RELEASE SOFTWARE (fc2)"
_PANOS_SYSDESCR = "Palo Alto Networks PA-220 series firewall"
_FORTI_BODY = "FortiGate v7.2.5,build1517"


def _blank_row():
    from types import SimpleNamespace

    return SimpleNamespace(firmware_version=None, firmware_os_family=None)


def test_fill_firmware_sets_family_and_version() -> None:
    from quirk.scanner.hardware_scanner import fill_firmware_from_text

    row = _blank_row()
    assert fill_firmware_from_text(row, _LAB_SYSDESCR) is True
    assert row.firmware_os_family == "IOS"
    assert row.firmware_version == "15.2(4)M3"


def test_fill_firmware_family_only_when_text_has_no_version() -> None:
    from quirk.scanner.hardware_scanner import fill_firmware_from_text

    row = _blank_row()
    assert fill_firmware_from_text(row, _PANOS_SYSDESCR) is True
    assert row.firmware_os_family == "PAN-OS"
    assert row.firmware_version is None


def test_fill_firmware_never_stores_a_foreign_family_version() -> None:
    """Plan-checker fix 7 / A-01: a PAN-OS sysDescr (family, no version)
    followed by a FortiGate HTTP body carrying a version must not store the
    FortiOS version under the PAN-OS family."""
    from quirk.scanner.hardware_scanner import fill_firmware_from_text

    row = _blank_row()
    fill_firmware_from_text(row, _PANOS_SYSDESCR)
    assert fill_firmware_from_text(row, _FORTI_BODY) is False
    assert row.firmware_os_family == "PAN-OS"
    assert row.firmware_version is None


def test_fill_firmware_first_source_wins_within_a_family() -> None:
    from quirk.scanner.hardware_scanner import fill_firmware_from_text

    row = _blank_row()
    fill_firmware_from_text(row, _LAB_SYSDESCR)
    assert fill_firmware_from_text(row, "Cisco IOS Software, Version 15.1(1)SY") is False
    assert row.firmware_version == "15.2(4)M3"


def test_fill_firmware_version_joins_a_matching_stored_family() -> None:
    from quirk.scanner.hardware_scanner import fill_firmware_from_text

    row = _blank_row()
    row.firmware_os_family = "IOS"
    assert fill_firmware_from_text(row, _LAB_SYSDESCR) is True
    assert row.firmware_version == "15.2(4)M3"


def test_fill_firmware_ignores_empty_and_familyless_text() -> None:
    from quirk.scanner.hardware_scanner import fill_firmware_from_text

    for text in (None, "", "SSH-2.0-Cisco-1.25", "SSH-2.0-OpenSSH_9.6"):
        row = _blank_row()
        assert fill_firmware_from_text(row, text) is False, text
        assert row.firmware_os_family is None
        assert row.firmware_version is None


def _snmp_cfg():
    from types import SimpleNamespace

    return SimpleNamespace(
        connectors=SimpleNamespace(
            enable_snmp=True,
            snmp_community="public",
            _user_set_fields=frozenset(),
            snmp_v3_credentials={},
            enable_modbus=False,
            enable_bacnet=False,
        )
    )


def _run_fingerprint(monkeypatch, *, banner, http=None, sysdescr=None):
    """fingerprint_one with HTTP and SNMP stubbed; ``http`` is the
    _probe_http_mgmt return for the first port (later ports: None)."""
    import quirk.scanner.hardware_scanner as hw_mod
    from quirk.scanner import snmp_scanner

    monkeypatch.setattr(snmp_scanner, "_PYSNMP_AVAILABLE", True)
    answers = [http]

    def _http(host, port, timeout):
        return answers.pop(0) if answers else None

    monkeypatch.setattr(hw_mod, "_probe_http_mgmt", _http)
    monkeypatch.setattr(
        "quirk.scanner.snmp_scanner.probe_snmp_target",
        lambda *a, **kw: {
            "snmp_sysdescr": sysdescr, "snmp_sysname": None, "snmp_sysobjectid": None,
        },
    )
    ep = _make_ep("10.0.9.1", 22, banner)
    return hw_mod.fingerprint_one(ep, timeout=1, cfg=_snmp_cfg())


def test_step3_lab_sysdescr_fills_ios_version(monkeypatch) -> None:
    device = _run_fingerprint(
        monkeypatch, banner="SSH-2.0-OpenSSH_9.6", sysdescr=_LAB_SYSDESCR
    )
    assert device.firmware_os_family == "IOS"
    assert device.firmware_version == "15.2(4)M3"
    # Existing hwcompat Step 3 identity is unchanged.
    assert device.vendor == "Cisco"
    assert device.model is None
    assert device.pqc_status == "partial"
    assert device.confidence == "medium"
    assert device.fingerprint_method == "snmp"


def test_http_body_fills_fortios_when_it_is_the_only_source(monkeypatch) -> None:
    import quirk.scanner.hardware_scanner as hw_mod

    http = {
        "entry": hw_mod._match_matrix(_FORTI_BODY),
        "body": _FORTI_BODY,
        "responded": True,
    }
    device = _run_fingerprint(monkeypatch, banner="SSH-2.0-OpenSSH_9.6", http=http)
    assert device.vendor == "Fortinet"
    assert device.firmware_os_family == "FortiOS"
    assert device.firmware_version == "v7.2.5,build1517"


_CISCO_HTTP_BODY = (
    "Server: cisco-IOS <html>Cisco IOS Software, C800 Software "
    "(C800-UNIVERSALK9-M), Version 15.1(1)SY, RELEASE SOFTWARE</html>"
)


def test_http_identified_device_reading_is_replaced_by_a_later_sysdescr(
    monkeypatch,
) -> None:
    """WR-02 (the real case): a *matched* HTTP body identifies the vendor, so
    Step 3 SNMP is skipped and the HTTP body fills the reading. The bulk
    sweep's sysDescr for the same row arrives later and, being the higher
    precedence source (sysDescr > HTTP > SSH banner), replaces the pair."""
    import quirk.scanner.hardware_scanner as hw_mod
    from quirk.scanner.hardware_scanner import fill_firmware_from_text

    http = {
        "entry": hw_mod._match_matrix(_CISCO_HTTP_BODY),
        "body": _CISCO_HTTP_BODY,
        "responded": True,
    }
    assert http["entry"] is not None
    device = _run_fingerprint(
        monkeypatch, banner="SSH-2.0-OpenSSH_9.6", http=http, sysdescr=_LAB_SYSDESCR
    )
    assert device.vendor == "Cisco"
    assert device.snmp_version is None  # Step 3 skipped: the sweep will probe it
    assert (device.firmware_os_family, device.firmware_version) == ("IOS", "15.1(1)SY")

    assert fill_firmware_from_text(device, _LAB_SYSDESCR, source="sysdescr") is True
    assert (device.firmware_os_family, device.firmware_version) == ("IOS", "15.2(4)M3")


def test_lower_precedence_reading_never_replaces_a_higher_one() -> None:
    from quirk.scanner.hardware_scanner import fill_firmware_from_text

    row = _blank_row()
    fill_firmware_from_text(row, _LAB_SYSDESCR, source="sysdescr")
    assert fill_firmware_from_text(row, _CISCO_HTTP_BODY, source="http") is False
    assert fill_firmware_from_text(row, _CISCO_HTTP_BODY, source="banner") is False
    assert (row.firmware_os_family, row.firmware_version) == ("IOS", "15.2(4)M3")

    row = _blank_row()
    fill_firmware_from_text(row, _CISCO_HTTP_BODY, source="http")
    assert fill_firmware_from_text(row, _LAB_SYSDESCR, source="banner") is False
    assert row.firmware_version == "15.1(1)SY"


def test_higher_precedence_reading_replaces_family_and_version_as_a_pair() -> None:
    """WR-02 / A-01: a higher-precedence reading of a different family brings
    its own version (or none); a lower source's version never survives under
    the new family."""
    from quirk.scanner.hardware_scanner import fill_firmware_from_text

    row = _blank_row()
    fill_firmware_from_text(row, _FORTI_BODY, source="http")
    assert (row.firmware_os_family, row.firmware_version) == ("FortiOS", "v7.2.5,build1517")
    assert fill_firmware_from_text(row, _PANOS_SYSDESCR, source="sysdescr") is True
    assert (row.firmware_os_family, row.firmware_version) == ("PAN-OS", None)


def test_same_family_sysdescr_without_version_keeps_the_http_version() -> None:
    from quirk.scanner.hardware_scanner import fill_firmware_from_text

    row = _blank_row()
    fill_firmware_from_text(row, "PAN-OS 10.2.3-h1", source="http")
    fill_firmware_from_text(row, _PANOS_SYSDESCR, source="sysdescr")
    assert (row.firmware_os_family, row.firmware_version) == ("PAN-OS", "10.2.3-h1")


def test_persisted_reading_without_a_recorded_source_is_never_replaced() -> None:
    """A reading this process did not fill (a persisted or sensor row) has no
    recorded source and is only filled, never replaced."""
    from quirk.scanner.hardware_scanner import fill_firmware_from_text

    row = _blank_row()
    row.firmware_os_family = "PAN-OS"
    assert fill_firmware_from_text(row, _LAB_SYSDESCR, source="sysdescr") is False
    assert (row.firmware_os_family, row.firmware_version) == ("PAN-OS", None)


def test_panos_sysdescr_then_fortigate_body_stores_no_version(monkeypatch) -> None:
    http = {"entry": None, "body": _FORTI_BODY, "responded": True}
    device = _run_fingerprint(
        monkeypatch, banner="SSH-2.0-OpenSSH_9.6", http=http, sysdescr=_PANOS_SYSDESCR
    )
    assert device.firmware_os_family == "PAN-OS"
    assert device.firmware_version is None


def test_cisco_ssh_banner_fills_no_firmware(monkeypatch) -> None:
    device = _run_fingerprint(monkeypatch, banner="SSH-2.0-Cisco-1.25")
    assert device.vendor == "Cisco"
    assert device.firmware_os_family is None
    assert device.firmware_version is None


# ------------ Phase 259 D-07: one catalog PQC rule for both paths ------------

_PQC_CASES = [
    # (text, expected pqc_status, expected confidence) -- the values
    # _apply_entry has always produced for these strings.
    (_LAB_SYSDESCR, "partial", "medium"),
    ("Cisco IOS Software, Version 15.2(4)M3", "partial", "medium"),
    (_PANOS_SYSDESCR, "unsupported", "high"),
    ("SSH-2.0-Cisco-1.25", "partial", "medium"),
    (_FORTI_BODY, "partial", "medium"),
]


def _snmp_row(vendor, pqc_status="unknown", confidence="medium"):
    from types import SimpleNamespace

    return SimpleNamespace(
        vendor=vendor, model="kept-model", pqc_status=pqc_status,
        confidence=confidence, fingerprint_method="snmp",
    )


def test_matrix_pqc_values() -> None:
    from quirk.scanner.hardware_scanner import _match_matrix, matrix_pqc

    for text, status, confidence in _PQC_CASES:
        assert matrix_pqc(_match_matrix(text), text) == (status, confidence), text


def test_matrix_pqc_equals_apply_entry() -> None:
    from quirk.models import HardwareDevice
    from quirk.scanner.hardware_scanner import _apply_entry, _match_matrix, matrix_pqc

    for text, _status, _confidence in _PQC_CASES:
        entry = _match_matrix(text)
        dev = HardwareDevice(host="h", port=1, vendor="Unknown")
        _apply_entry(dev, entry, method="snmp", body=text)
        assert (dev.pqc_status, dev.confidence) == matrix_pqc(entry, text), text


def test_matrix_pqc_has_one_home() -> None:
    """D-07: _apply_entry and apply_matrix_pqc_status both call matrix_pqc,
    and neither computes the confidence itself."""
    import ast
    import inspect

    import quirk.scanner.hardware_scanner as hw_mod

    tree = ast.parse(inspect.getsource(hw_mod))
    funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    for name in ("_apply_entry", "apply_matrix_pqc_status"):
        called = {
            c.func.id for c in ast.walk(funcs[name])
            if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)
        }
        assert "matrix_pqc" in called, name
        src = ast.unparse(funcs[name])
        assert "'high'" not in src and '"high"' not in src, name


def test_apply_matrix_pqc_status_fills_unknown_snmp_row() -> None:
    from quirk.scanner.hardware_scanner import apply_matrix_pqc_status

    row = _snmp_row("Palo Alto")
    assert apply_matrix_pqc_status(row, _PANOS_SYSDESCR) is True
    assert (row.pqc_status, row.confidence) == ("unsupported", "high")
    assert (row.vendor, row.model, row.fingerprint_method) == (
        "Palo Alto", "kept-model", "snmp",
    )


def test_apply_matrix_pqc_status_fills_none_and_empty() -> None:
    from quirk.scanner.hardware_scanner import apply_matrix_pqc_status

    for start in (None, ""):
        row = _snmp_row("Cisco", pqc_status=start)
        assert apply_matrix_pqc_status(row, _LAB_SYSDESCR) is True
        assert (row.pqc_status, row.confidence) == ("partial", "medium")


def test_apply_matrix_pqc_status_never_overrides_a_set_status() -> None:
    from quirk.scanner.hardware_scanner import apply_matrix_pqc_status

    row = _snmp_row("Cisco", pqc_status="unsupported", confidence="high")
    assert apply_matrix_pqc_status(row, _LAB_SYSDESCR) is False
    assert (row.pqc_status, row.confidence) == ("unsupported", "high")


def test_apply_matrix_pqc_status_needs_the_rows_own_vendor() -> None:
    from quirk.scanner.hardware_scanner import apply_matrix_pqc_status

    row = _snmp_row("Juniper")
    assert apply_matrix_pqc_status(row, _LAB_SYSDESCR) is False
    assert (row.vendor, row.pqc_status, row.confidence) == ("Juniper", "unknown", "medium")


def test_apply_matrix_pqc_status_ignores_unmatched_text() -> None:
    from quirk.scanner.hardware_scanner import apply_matrix_pqc_status

    for text in (None, "", "Linux router 5.15"):
        row = _snmp_row("Cisco")
        assert apply_matrix_pqc_status(row, text) is False
        assert row.pqc_status == "unknown"


def test_familyless_version_is_replaced_only_as_a_pair() -> None:
    """259 review iteration 2, IN-04 (A-01): a version with no family is
    never paired with a family from other text. A higher-ranked reading
    replaces the pair; a same-or-lower one leaves the row alone."""
    from quirk.scanner.hardware_scanner import (
        _FIRMWARE_RANK_ATTR,
        fill_firmware_from_text,
    )

    row = _blank_row()
    row.firmware_version = "15.0(1)"
    setattr(row, _FIRMWARE_RANK_ATTR, 1)  # read from a banner this scan
    assert fill_firmware_from_text(row, _CISCO_HTTP_BODY, source="banner") is False
    assert (row.firmware_os_family, row.firmware_version) == (None, "15.0(1)")
    assert fill_firmware_from_text(row, _LAB_SYSDESCR, source="sysdescr") is True
    assert (row.firmware_os_family, row.firmware_version) == ("IOS", "15.2(4)M3")
