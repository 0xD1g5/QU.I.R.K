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


# ------------ 259 review WR-01: the version belongs to the family's phrase ------------


def test_http_body_free_floating_version_is_not_the_ios_version() -> None:
    """WR-01: an HTTP body naming "Cisco IOS Software" plus an unrelated
    ``Version 1.12`` (a jQuery banner) used to read as IOS 1.12 and match
    both IOS CVEs at "high". The version must come from the family's own
    phrase, so the body yields the family and no version."""
    from quirk.scanner.hw_cve import correlate_device

    body = "<html>Cisco IOS Software docs. jquery Version 1.12</html>"
    assert extract_os_version(body) == ("IOS", None)
    family, version = extract_os_version(body)
    result = correlate_device("Cisco", None, version, os_family=family)
    assert result.matches == []


def test_version_after_an_unrelated_comma_is_not_taken() -> None:
    body = "Cisco IOS Software docs, jquery Version 1.12"
    assert extract_os_version(body) == ("IOS", None)


def test_rom_bootstrap_version_is_not_the_firmware_version() -> None:
    """WR-01: ``12.2(44r)SE3`` is a ROMMON/bootstrap image, not firmware."""
    text = "Cisco IOS Software, ROM: Bootstrap program, Version 12.2(44r)SE3"
    assert extract_os_version(text) == ("IOS", None)


def test_rom_line_after_the_ios_line_does_not_replace_it() -> None:
    text = (
        "Cisco IOS Software, C3750E Software (C3750E-UNIVERSALK9-M), "
        "Version 15.2(4)E10, RELEASE SOFTWARE (fc2)\n"
        "ROM: Bootstrap program is C3750E boot loader, Version 12.2(44r)SE3"
    )
    assert extract_os_version(text) == ("IOS", "15.2(4)E10")


def test_iosxe_everest_phrase_reads_its_own_version() -> None:
    text = (
        "Cisco IOS Software [Everest], ISR Software "
        "(X86_64_LINUX_IOSD-UNIVERSALK9-M), Version 16.6.4, RELEASE SOFTWARE"
    )
    _family, version = extract_os_version(text)
    assert version == "16.6.4"


def test_ios_major_below_ten_is_not_an_ios_version() -> None:
    """WR-01: no IOS release has a major below 10, so ``1.12`` and an
    ASA-style ``9.16(3)`` never parse as IOS (counted not compared)."""
    from quirk.scanner.hw_cve import correlate_device, parse_version

    assert parse_version("IOS", "1.12") is None
    assert parse_version("IOS", "9.16(3)") is None
    assert parse_version("IOS", "12.2(44r)SE3") is None
    assert parse_version("IOS", "12.4(25e)") is not None
    result = correlate_device("Cisco", None, "1.12", os_family="IOS")
    assert result.matches == []
    assert result.not_compared == 2


@pytest.mark.parametrize(
    "text,expected",
    [
        (
            "Cisco IOS Software [Everest], ISR Software "
            "(X86_64_LINUX_IOSD-UNIVERSALK9-M), Version 16.6.4, RELEASE SOFTWARE",
            ("IOS-XE", "16.6.4"),
        ),
        (
            "Cisco IOS Software, ASR1000 Software "
            "(X86_64_LINUX_IOSD-ADVENTERPRISEK9-M), Version 15.5(3)S4, "
            "RELEASE SOFTWARE (fc2)",
            ("IOS-XE", "15.5(3)S4"),
        ),
    ],
    ids=["isr4k-16x", "asr1k-3x-iosd"],
)
def test_linux_iosd_image_is_iosxe(text, expected) -> None:
    """259 review IN-01: ISR4K / ASR1K sysDescr carries X86_64_LINUX_IOSD and
    no "IOS-XE" token; the family is IOS-XE, never classic IOS, so future
    IOS-XE entries reach these rows."""
    assert extract_os_version(text) == expected



# ------------ 259 review iteration 2, WR-01: only the software banner shape ------------

# CVE-2016-6382's 107 vulnerable cpe:2.3:o:cisco:ios versions, read from the NVD
# API (services.nvd.nist.gov/rest/json/cves/2.0?cveId=CVE-2016-6382) on
# 2026-12-09, unescaped and with the train letters upper-cased as IOS prints them.
NVD_CVE_2016_6382_IOS_VERSIONS = [
    "15.2(1)SY", "15.2(1)SY0a", "15.2(1)SY1", "15.2(1)SY1a", "15.2(2)E", "15.2(2)E1",
    "15.2(2)E2", "15.2(2)E4", "15.2(2)EA1", "15.2(2)EA2", "15.2(2)EA3", "15.2(2)EB",
    "15.2(2)EB1", "15.2(2)EB2", "15.2(2)SY", "15.2(2)SY1", "15.2(2a)E1", "15.2(3)E",
    "15.2(3)E1", "15.2(3)E2", "15.2(3)E3", "15.2(3)EA", "15.2(3a)E", "15.2(3m)E2",
    "15.2(4)E", "15.2(4)E1", "15.2(4)EA", "15.2(4)EA1", "15.2(4)EA3", "15.2(4m)E1",
    "15.3(1)SY", "15.3(3)S", "15.3(3)S1", "15.3(3)S1a", "15.3(3)S2", "15.3(3)S3",
    "15.3(3)S4", "15.3(3)S5", "15.3(3)S6", "15.3(3)S7", "15.4(1)CG", "15.4(1)CG1",
    "15.4(1)S", "15.4(1)S1", "15.4(1)S2", "15.4(1)S3", "15.4(1)S4", "15.4(1)T",
    "15.4(1)T1", "15.4(1)T2", "15.4(1)T3", "15.4(1)T4", "15.4(2)CG", "15.4(2)S",
    "15.4(2)S1", "15.4(2)S2", "15.4(2)S3", "15.4(2)S4", "15.4(2)T", "15.4(2)T1",
    "15.4(2)T2", "15.4(2)T3", "15.4(2)T4", "15.4(3)M", "15.4(3)M1", "15.4(3)M2",
    "15.4(3)M3", "15.4(3)M4", "15.4(3)M5", "15.4(3)S", "15.4(3)S1", "15.4(3)S2",
    "15.4(3)S3", "15.4(3)S4", "15.4(3)S5", "15.5(1)S", "15.5(1)S1", "15.5(1)S2",
    "15.5(1)S3", "15.5(1)T", "15.5(1)T1", "15.5(1)T2", "15.5(1)T3", "15.5(1)T4",
    "15.5(2)S", "15.5(2)S1", "15.5(2)S2", "15.5(2)T", "15.5(2)T1", "15.5(2)T2",
    "15.5(2)T3", "15.5(3)M", "15.5(3)M0a", "15.5(3)M1", "15.5(3)M2", "15.5(3)S",
    "15.5(3)S0a", "15.5(3)S1", "15.5(3)S1a", "15.5(3)S2", "15.5(3)SN", "15.6(1)S",
    "15.6(1)S1", "15.6(1)T", "15.6(1)T0a", "15.6(1)T1", "15.6(2)T",
]


def test_doc_title_prose_gives_no_ios_version() -> None:
    """WR-01 (iteration 2): page prose naming the product and then a version
    is not a software banner. It used to give ('IOS', '15.0') and two "high"
    IOS matches from the HTTP leg."""
    from quirk.scanner.hw_cve import correlate_device

    text = "<p>Cisco IOS Software Configuration Guide, Version 15.0 (PDF)</p>"
    assert extract_os_version(text) == ("IOS", None)
    result = correlate_device("Cisco", None, None, os_family="IOS")
    assert result.matches == []


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Cisco IOS Software, Version 15.2(4)M3, RELEASE SOFTWARE (fc2)", "15.2(4)M3"),
        ("Cisco IOS Software, C2960 Software (C2960-LANBASEK9-M), Version "
         "15.0(2)SE11, RELEASE SOFTWARE (fc3)", "15.0(2)SE11"),
        ("Cisco IOS Software, s72033_rp Software (s72033_rp-ADVIPSERVICESK9_WAN-M), "
         "Version 12.2(33)SXI4, RELEASE SOFTWARE (fc3)", "12.2(33)SXI4"),
        ("Cisco IOS XE Software, Version 17.03.04a", "17.03.04a"),
    ],
    ids=["lab-adjacent", "c2960-image", "c6500-image", "iosxe-adjacent"],
)
def test_software_banner_shapes_read_their_version(text, expected) -> None:
    assert extract_os_version(text)[1] == expected


@pytest.mark.parametrize("version", NVD_CVE_2016_6382_IOS_VERSIONS)
def test_nvd_cve_2016_6382_versions_parse_in_a_real_banner(version) -> None:
    """Every IOS release NVD lists for CVE-2016-6382 parses under the IOS
    grammar and is read back from a real sysDescr banner wrapping it."""
    from quirk.scanner.hw_cve import parse_version

    assert len(NVD_CVE_2016_6382_IOS_VERSIONS) == 107
    assert parse_version("IOS", version) is not None
    banner = (
        "Cisco IOS Software, C3750E Software (C3750E-UNIVERSALK9-M), "
        f"Version {version}, RELEASE SOFTWARE (fc1)"
    )
    assert extract_os_version(banner) == ("IOS", version)


def test_a_rejected_version_does_not_hide_a_later_real_banner() -> None:
    """Iteration-2 IN-01: the first phrase-tied version the IOS grammar parses
    wins; "1.2" (below the IOS floor) no longer stops the scan."""
    text = (
        "Cisco IOS Software, Version 1.2 docs, Cisco IOS Software, C2960 "
        "Software (C2960-LANBASEK9-M), Version 12.2(55)SE7, RELEASE SOFTWARE"
    )
    assert extract_os_version(text) == ("IOS", "12.2(55)SE7")


def test_only_unparseable_versions_keep_the_first_one() -> None:
    """Fail-closed: when nothing parses, the first candidate is kept and is
    counted not compared, never replaced by a guess."""
    assert extract_os_version("Cisco IOS Software, Version 1.2") == ("IOS", "1.2")
