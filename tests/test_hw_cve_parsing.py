"""Phase 142 (CVE-01/02/03) — RED test scaffold for the firmware version parser.

Pins the executable contract for ``quirk.scanner.hw_cve.parse_firmware()`` before
the module exists. Covers the 5 verified real-world firmware string formats from
142-RESEARCH.md Pattern 2, plus fail-closed behavior on malformed/empty input
(CVE-03: an unparseable firmware string must never be fuzzy-matched).
"""
from __future__ import annotations

import pytest


# ---------------- verified format parsing ----------------

def test_parse_firmware_schneider_m221_4part() -> None:
    """Schneider M221 firmware "1.6.2.0" — 4-part dotted, no suffix."""
    from quirk.scanner.hw_cve import parse_firmware

    result = parse_firmware("1.6.2.0")
    assert result is not None
    assert isinstance(result, tuple)
    assert all(isinstance(part, int) for part in result)


def test_parse_firmware_johnson_controls_3part() -> None:
    """Johnson Controls FX16 firmware "9.0.1" — 3-part dotted, no suffix."""
    from quirk.scanner.hw_cve import parse_firmware

    result = parse_firmware("9.0.1")
    assert result is not None
    assert isinstance(result, tuple)


def test_parse_firmware_cisco_classic_ios_parenthetical() -> None:
    """Cisco classic IOS "15.2(4)M3" — parenthetical rebuild + train letters."""
    from quirk.scanner.hw_cve import parse_firmware

    result = parse_firmware("15.2(4)M3")
    assert result is not None
    assert isinstance(result, tuple)


def test_parse_firmware_cisco_iosxe_plain() -> None:
    """Cisco IOS-XE "16.9.1" — plain 3-part dotted, no parens."""
    from quirk.scanner.hw_cve import parse_firmware

    result = parse_firmware("16.9.1")
    assert result is not None
    assert isinstance(result, tuple)


def test_parse_firmware_juniper_junos_service_patch() -> None:
    """Juniper Junos "12.3R12-S19" — the -S19 service patch is a MORE-patched
    (greater) state than the bare "12.3R12" release — must NOT sort backwards
    via naive lexicographic/string comparison (142-RESEARCH.md Pitfall re:
    Juniper anti-pattern)."""
    from quirk.scanner.hw_cve import parse_firmware

    result = parse_firmware("12.3R12-S19")
    assert result is not None
    assert isinstance(result, tuple)


def test_parse_firmware_juniper_ordering_locks_anti_pattern() -> None:
    """Locks the Juniper anti-pattern: parse_firmware("12.3R12-S19") must
    compare GREATER than parse_firmware("12.3R12") — the service-patch suffix
    means more-patched, not less. A naive string compare gets this backwards."""
    from quirk.scanner.hw_cve import parse_firmware

    patched = parse_firmware("12.3R12-S19")
    base = parse_firmware("12.3R12")
    assert patched is not None
    assert base is not None
    assert patched > base


# ---------------- malformed / fail-closed inputs (CVE-03) ----------------

@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "not-a-version",
        "abc.def.ghi",
        "   ",
        "1.x.y",
    ],
)
def test_parse_firmware_malformed_returns_none(raw) -> None:
    """CVE-03: malformed/empty/None firmware strings must return None
    (fail-closed) — never a guessed/fuzzy comparable value."""
    from quirk.scanner.hw_cve import parse_firmware

    assert parse_firmware(raw) is None


# ---------------- Phase 259 (HWCVE-01, D-04): family-aware parse_version ----------------


def _pv(family: str, raw: str):
    from quirk.scanner.hw_cve import parse_version

    parsed = parse_version(family, raw)
    assert parsed is not None, f"{family} {raw!r} did not parse"
    return parsed


@pytest.mark.parametrize(
    "family,lower,higher",
    [
        ("IOS", "15.2(4)M3", "15.2(4)M10"),
        ("Junos", "12.3R12", "12.3R12-S19"),
        ("Junos", "15.1X49-D200", "15.1X49-D210"),
        ("FortiOS", "v7.2.5,build1517", "7.2.6"),
        ("PAN-OS", "10.2.3", "10.2.3-h1"),
        ("PAN-OS", "10.2.3-h1", "10.2.4"),
    ],
    ids=[
        "ios-rebuild-int-not-lexical",
        "junos-service-release",
        "junos-x-branch-d",
        "fortios-build-informational",
        "panos-hotfix-above-base",
        "panos-hotfix-below-next",
    ],
)
def test_parse_version_ordering(family, lower, higher) -> None:
    lo = _pv(family, lower)
    hi = _pv(family, higher)
    assert lo.branch == hi.branch
    assert lo.key < hi.key


@pytest.mark.parametrize(
    "family,raw",
    [
        ("IOS", "15.2(2a)E1"),
        ("IOS", "15.6(1)T0a"),
        ("IOS", "12.2(33)SRC5"),
        ("IOS", "15.0(2)SE11"),
        ("IOS", "12.2(4)YB"),
        ("IOS", "15.7"),
        ("IOS-XE", "16.9.1"),
        ("IOS-XE", "17.3.4a"),
        ("IOS-XE", "03.16.05.S"),
        ("IOS-XE", "15.5(3)S4"),
        ("Junos", "10.2R1.8"),
        ("Junos", "20.3R1-S2.12"),
        ("Junos", "15.1X49-D200.3"),
        ("Junos", "15.1F6-S12"),
        ("FortiOS", "v5.0,build0271"),
        ("PAN-OS", "11.1.4-h7"),
    ],
)
def test_parse_version_accepts_real_formats(family, raw) -> None:
    _pv(family, raw)


def test_parse_version_ios_train_recorded() -> None:
    parsed = _pv("IOS", "15.2(4)M3")
    assert parsed.train == "M"
    assert parsed.numeric[:3] == (15, 2, 4)
    assert _pv("IOS", "15.6(3)").train is None


def test_parse_version_junos_x_branch_is_its_own_branch() -> None:
    """Pitfall 3: 15.1X49 is not the 15.1 R mainline."""
    assert _pv("Junos", "15.1X49-D200").branch != _pv("Junos", "15.1R7-S10").branch


def test_parse_version_junos_spin_dropped() -> None:
    assert _pv("Junos", "15.1X49-D200.3").key == _pv("Junos", "15.1X49-D200").key


def test_parsed_version_is_frozen() -> None:
    import dataclasses

    parsed = _pv("IOS", "15.2(4)M3")
    with pytest.raises(dataclasses.FrozenInstanceError):
        parsed.train = "E"


@pytest.mark.parametrize(
    "family,raw",
    [
        ("Junos", "21.4R3-S5-EVO"),
        ("Junos", "8.5-20080528.0"),
        ("Junos", "10.0S14"),
        ("IOS", "garbage"),
        ("IOS", "17.3.4"),
        ("Junos", "garbage"),
        ("FortiOS", "garbage"),
        ("PAN-OS", "garbage"),
        ("IOS-XE", "garbage"),
        ("NX-OS", "5.2(1)N1(1)"),
        ("IOS", None),
        ("IOS", ""),
        pytest.param("IOS", "1" * 5000, id="IOS-5000-digit-string"),
    ],
)
def test_parse_version_unparseable_returns_none(family, raw) -> None:
    from quirk.scanner.hw_cve import parse_version

    assert parse_version(family, raw) is None
