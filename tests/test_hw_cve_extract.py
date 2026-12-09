"""Phase 259 (HWCVE-01, D-01 / A-06): OS-family + version extractor.

Pins ``quirk.scanner.hw_cve.extract_os_version(text)``: a stdlib regex
extractor (not ``sysdescrparser``) that reads ``(os_family, version)`` from
SNMP sysDescr, HTTP and SSH banner text. Detector order is first-wins
(NX-OS, IOS-XR, IOS-XE, IOS, Junos, FortiOS, PAN-OS), so lookalike Cisco
families never fall through to the IOS grammar.

T-259-01: device text is attacker-controlled, so the input is capped and every
regex is bounded; a 100 kB adversarial string must return quickly.
"""
from __future__ import annotations

import time

import pytest

from quirk.scanner.hw_cve import extract_os_version


LAB_SYSDESCR = "Cisco IOS Software, Version 15.2(4)M3, RELEASE SOFTWARE (fc2)"
CAT9K_SYSDESCR = (
    "Cisco IOS Software [Amsterdam], Catalyst L3 Switch Software "
    "(CAT9K_IOSXE), Version 17.3.4, RELEASE SOFTWARE (fc3)"
)


def test_extract_lab_ios_string() -> None:
    """The chaos-lab hwcompat sysDescr reads as classic IOS 15.2(4)M3."""
    assert extract_os_version(LAB_SYSDESCR) == ("IOS", "15.2(4)M3")


def test_extract_cat9k_iosxe_is_not_ios() -> None:
    """A-06 / Pitfall 1: ``CAT9K_IOSXE`` carries no word boundary before
    ``IOSXE`` (``_`` is a word char), so the IOS-XE detector must have no
    leading ``\\b``. Mutation (a) target."""
    family, version = extract_os_version(CAT9K_SYSDESCR)
    assert family == "IOS-XE"
    assert version == "17.3.4"


def test_extract_iosxe_3x_legacy_form() -> None:
    text = (
        "Cisco IOS Software, IOS-XE Software, Catalyst 4500 L3 Switch "
        "Software (cat4500e-UNIVERSALK9-M), Version 03.06.06E RELEASE SOFTWARE"
    )
    family, _ = extract_os_version(text)
    assert family == "IOS-XE"


def test_extract_nxos_before_ios() -> None:
    text = "Cisco NX-OS(tm) n5000, Software (n5000-uk9), Version 5.2(1)N1(1)"
    family, _ = extract_os_version(text)
    assert family == "NX-OS"


def test_extract_iosxr_before_ios() -> None:
    text = "Cisco IOS XR Software (Cisco ASR9K Series), Version 4.2.3[Default]"
    family, _ = extract_os_version(text)
    assert family == "IOS-XR"


def test_extract_old_ios_tm_form() -> None:
    text = (
        "Cisco Internetwork Operating System Software IOS (tm) C2600 Software "
        "(C2600-I-M), Version 12.2(4)YB, RELEASE SOFTWARE (fc1)"
    )
    assert extract_os_version(text) == ("IOS", "12.2(4)YB")


@pytest.mark.parametrize(
    "text,expected",
    [
        (
            "Juniper Networks, Inc. srx240h2 internet router, kernel JUNOS "
            "15.1X49-D200.3",
            ("Junos", "15.1X49-D200.3"),
        ),
        (
            "Juniper Networks, Inc. mx480 internet router, kernel JUNOS "
            "10.2R1.8 #0: 2010-05-27 20:13:49 UTC",
            ("Junos", "10.2R1.8"),
        ),
    ],
    ids=["srx-x-branch", "mx-r-release-spin"],
)
def test_extract_junos(text, expected) -> None:
    assert extract_os_version(text) == expected


def test_extract_junos_evolved_is_own_family() -> None:
    """Pitfall 4: an ``-EVO`` version is Junos OS Evolved, not Junos."""
    text = "Juniper Networks, Inc. ptx10003 internet router, kernel JUNOS 21.4R3-S5-EVO"
    family, _ = extract_os_version(text)
    assert family == "Junos-Evolved"


def test_extract_junose_is_not_junos() -> None:
    """JUNOSe (ERX/E-series) is a different OS and carries no JUNOS token."""
    text = (
        "Juniper Networks, Inc. ERX-1440 Edge Routing Switch, JUNOSe 7.1.0 "
        "patch-0.1 [BuildId 4529]"
    )
    assert extract_os_version(text) == (None, None)


def test_extract_fortios_get_system_status_form() -> None:
    text = "FortiGate-60F v7.4.4,build2662,240514 (GA.F)"
    assert extract_os_version(text) == ("FortiOS", "v7.4.4,build2662")


def test_extract_panos_sysdescr_has_no_version() -> None:
    text = "Palo Alto Networks PA-2000 series firewall"
    assert extract_os_version(text) == ("PAN-OS", None)


def test_extract_panos_version_text() -> None:
    assert extract_os_version("PAN-OS 10.2.3-h1") == ("PAN-OS", "10.2.3-h1")


@pytest.mark.parametrize(
    "text",
    ["SSH-2.0-Cisco-1.25", "", None, "   "],
    ids=["cisco-ssh-banner", "empty", "none", "blank"],
)
def test_extract_no_family(text) -> None:
    assert extract_os_version(text) == (None, None)


def test_extract_adversarial_100kb_is_bounded() -> None:
    """T-259-01: 4096-char cap + bounded regexes; 100 kB returns < 50 ms."""
    text = ("Version 1.(" * 5000) + ("JUNOS " * 8400)
    assert len(text) >= 100_000
    start = time.perf_counter()
    extract_os_version(text)
    elapsed = time.perf_counter() - start
    assert elapsed < 0.05, f"extract_os_version took {elapsed * 1000:.1f} ms"
