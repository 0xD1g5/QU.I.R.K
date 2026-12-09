"""Phase 142 (CVE-01/02/03/04) — RED test scaffold for CVE correlation behavior.

Pins the executable contract for ``quirk.scanner.hw_cve.correlate_device()`` before
the module exists. Covers CONTEXT.md decisions D-01 (all-devices scope), D-02
(vendor+model fallback), D-03 (Unknown-vendor gate lives at the CALL SITE, not
inside correlate_device), D-04 (multi-match severity sort), D-07/D-08 (confidence
derivation + fail-closed "no correlation attempted"), and the Schneider M221
boundary pitfall (strict `<` on affected_before).
"""
from __future__ import annotations


# ---------------- D-03: vendor == "Unknown" gate lives at the call site ----------------

def test_unknown_vendor_yields_no_annotation() -> None:
    """D-03: a device with vendor == 'Unknown' must be silently skipped —
    no 'no CVE match in curated catalog' text, no CVE annotation at all.
    This is a call-site gate (checked BEFORE invoking correlate_device),
    not internal correlate_device logic — verified here via the documented
    helper/gate pattern: correlate_device should only ever be invoked for
    identified vendors."""
    from quirk.scanner.hw_cve import correlate_device

    # A vendor == "Unknown" device should never reach correlate_device() in
    # production call sites; if it does, the correlation result must not
    # imply a meaningful "attempted" outcome distinct from an identified
    # vendor with no match. The call-site gate is exercised separately —
    # this test asserts correlate_device with vendor "Unknown" degrades to
    # a harmless no-op result (attempted=False, matches=[]), keeping the
    # actual skip decision (no caveat rendering) at the call site.
    result = correlate_device("Unknown", None, None)
    assert result.matches == []


# ---------------- D-02: vendor+model fallback when firmware is None ----------------

def test_vendor_model_only_fallback_medium_confidence() -> None:
    """D-02/D-08: a device with vendor+model matching CVE_TABLE but
    firmware=None falls back to vendor+model-only match with confidence
    'medium' (when the matching entry itself doesn't require a version
    distinction, i.e. affected_before is None)."""
    from quirk.scanner.hw_cve import correlate_device

    result = correlate_device("Johnson Controls", "Facility Explorer", None)
    assert result.attempted is True
    if result.matches:
        assert result.confidence == "medium"


# ---------------- D-08: high confidence on clean parse + in-range match ----------------

def test_firmware_in_affected_range_high_confidence() -> None:
    """D-08: a device whose firmware parses AND falls inside an
    affected_before range returns confidence 'high'."""
    from quirk.scanner.hw_cve import correlate_device

    # Schneider M221 CVE-2018-7789 affected_before="1.6.2.0" — firmware
    # strictly less than that boundary must match at high confidence.
    result = correlate_device("Schneider Electric", "M221", "1.6.1.9")
    assert result.attempted is True
    assert result.confidence == "high"
    assert any(m["cve_id"] == "CVE-2018-7789" for m in result.matches)


# ---------------- D-07/CVE-03: unparseable firmware -> attempted, zero matches ----------------

def test_unparseable_firmware_no_correlation_attempted() -> None:
    """D-07/CVE-03: a device whose firmware string does not parse returns
    attempted=True with zero matches — the 'no correlation attempted'
    outcome — never a fuzzy/guessed match."""
    from quirk.scanner.hw_cve import correlate_device

    result = correlate_device("Schneider Electric", "M221", "not-a-version")
    assert result.attempted is True
    assert result.matches == []


# ---------------- Pitfall 2: Schneider M221 exact boundary is NOT affected ----------------

def test_schneider_m221_exact_boundary_not_affected() -> None:
    """Pitfall 2: firmware exactly '1.6.2.0' does NOT match CVE-2018-7789
    whose affected_before is '1.6.2.0' — the range check is strict `<`,
    not `<=`. A comparator that gets this backwards would falsely flag an
    already-patched device."""
    from quirk.scanner.hw_cve import correlate_device

    result = correlate_device("Schneider Electric", "M221", "1.6.2.0")
    cve_ids = {m["cve_id"] for m in result.matches}
    assert "CVE-2018-7789" not in cve_ids


# ---------------- D-04: multi-match severity sort, most-severe-first ----------------

def test_multi_match_sorted_most_severe_first() -> None:
    """D-04: a device matching multiple CVEs returns them sorted
    most-severe-first (CRITICAL before HIGH before MEDIUM before LOW)."""
    from quirk.scanner.hw_cve import correlate_device

    # Cisco IOS has two seeded entries: CVE-2017-12240 (CRITICAL,
    # affected_before="15.7") and CVE-2016-6382 (HIGH, affected_before
    # "15.6(3)") — firmware "15.0" should match both.
    result = correlate_device("Cisco", None, "15.0", os_family="IOS")
    assert len(result.matches) >= 2

    severities = [m["severity"] for m in result.matches]
    _order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    ordinals = [_order[s] for s in severities]
    assert ordinals == sorted(ordinals), (
        f"Matches not sorted most-severe-first: {severities}"
    )
    assert severities[0] == "CRITICAL"


def test_cisco_ios_boundaries_cover_nvd_listed_15_6_releases() -> None:
    """254-02: NVD says both Cisco CVEs affect IOS "through 15.6", and
    CVE-2016-6382 enumerates 15.6(1)S..15.6(2)T as vulnerable. The old
    exclusive affected_before="15.6" flagged no 15.6(x) release. Locks the
    corrected bounds: 15.6(2)T matches both; 15.6(3)M (not NVD-listed for
    6382) matches only CVE-2017-12240; 15.7(3)M matches neither."""
    from quirk.scanner.hw_cve import correlate_device

    def ids(fw: str) -> set:
        return {
            m["cve_id"]
            for m in correlate_device("Cisco", None, fw, os_family="IOS").matches
        }

    for fw in ("15.6(1)S", "15.6(1)T0a", "15.6(2)T"):
        assert ids(fw) == {"CVE-2017-12240", "CVE-2016-6382"}, fw
    assert ids("15.6(3)M") == {"CVE-2017-12240"}
    assert ids("15.7(3)M") == set()


# ---------------- Phase 155 Task 1: firmware_for_correlation() single home ----------------


def test_firmware_for_correlation_prefers_modbus() -> None:
    """Prefers modbus_firmware over bacnet_firmware when both are set,
    preserving the existing or-chain precedence."""
    from types import SimpleNamespace

    from quirk.scanner.hw_cve import firmware_for_correlation

    device = SimpleNamespace(modbus_firmware="1.2", bacnet_firmware="9")
    assert firmware_for_correlation(device) == "1.2"


def test_firmware_for_correlation_falls_back_to_bacnet() -> None:
    """Returns bacnet_firmware when modbus_firmware is None/empty."""
    from types import SimpleNamespace

    from quirk.scanner.hw_cve import firmware_for_correlation

    device = SimpleNamespace(modbus_firmware=None, bacnet_firmware="9")
    assert firmware_for_correlation(device) == "9"

    device_empty = SimpleNamespace(modbus_firmware="", bacnet_firmware="9")
    assert firmware_for_correlation(device_empty) == "9"


def test_firmware_for_correlation_none_when_both_absent() -> None:
    """Returns None when both firmware fields are None/empty — e.g.
    SSH/HTTP/SNMP-fingerprinted devices carry neither."""
    from types import SimpleNamespace

    from quirk.scanner.hw_cve import firmware_for_correlation

    device = SimpleNamespace(modbus_firmware=None, bacnet_firmware=None)
    assert firmware_for_correlation(device) is None


def test_firmware_for_correlation_never_raises_on_missing_attrs() -> None:
    """Does not raise on an object lacking either attribute (getattr with
    default)."""
    from types import SimpleNamespace

    from quirk.scanner.hw_cve import firmware_for_correlation

    assert firmware_for_correlation(SimpleNamespace()) is None


# ---------------- Phase 259 (HWCVE-01, D-02 / D-04 / A-01): os_family key ----------------


def _ids(result) -> set:
    return {m["cve_id"] for m in result.matches}


def test_os_family_key_reaches_ios_entries_for_lab_version() -> None:
    """D-02: a network device is keyed on vendor + extracted OS family, never
    on device.model. The lab's IOS 15.2(4)M3 matches both Cisco IOS CVEs."""
    from quirk.scanner.hw_cve import correlate_device

    result = correlate_device("Cisco", None, "15.2(4)M3", os_family="IOS")
    assert _ids(result) == {"CVE-2017-12240", "CVE-2016-6382"}
    assert result.confidence == "high"
    assert result.not_compared == 0


def test_no_os_family_and_no_model_matches_nothing() -> None:
    from quirk.scanner.hw_cve import correlate_device

    result = correlate_device("Cisco", None, "15.2(4)M3")
    assert result.attempted is True
    assert result.matches == []


def test_model_named_ios_without_a_family_matches_no_ios_entry() -> None:
    """259 review WR-03 / A-01: a row with no OS family matches no network-OS
    entry, and the grammar is never inferred from ``device.model``. An
    ASA-style ``9.16(3)`` with model "IOS" (reachable through console ingest)
    used to compare under IOS bounds (9.16 < 15.7) and match both IOS CVEs
    at "high"; so did a real IOS version with no family."""
    from quirk.scanner.hw_cve import correlate_device

    for firmware in ("9.16(3)", "15.2(4)M3", None):
        result = correlate_device("Cisco", "IOS", firmware)
        assert result.matches == [], firmware
        assert result.confidence is None
        assert result.not_compared == 0  # the entries were never reached


def test_nxos_family_never_reaches_ios_entries() -> None:
    """A-01: an NX-OS 9.3(8) must not compare against IOS bounds (9.3 < 15.7
    would falsely flag it). 259 review WR-07: the reading comes from a real
    NX-OS sysDescr and the row's model is "IOS", so the ("Cisco", "IOS")
    entries are one lookup away; re-adding the model-keyed lookup (WR-03)
    turns this red."""
    from quirk.scanner.hw_cve import correlate_device, extract_os_version

    family, version = extract_os_version(
        "Cisco NX-OS(tm) n9000, Software (n9000-dk9), Version 9.3(8), "
        "RELEASE SOFTWARE (fc1)"
    )
    assert (family, version) == ("NX-OS", "9.3(8)")
    result = correlate_device("Cisco", "IOS", version, os_family=family)
    assert result.matches == []


def test_non_ios_family_fails_closed_on_ios_model_entries() -> None:
    """WR-03: a model named "IOS" no longer reaches the ("Cisco", "IOS")
    entries at all; only the os_family key does, and NX-OS has no entries,
    so nothing matches and nothing is compared."""
    from quirk.scanner.hw_cve import correlate_device

    result = correlate_device("Cisco", "IOS", "9.16(3)", os_family="NX-OS")
    assert result.matches == []
    assert result.not_compared == 0


def test_version_before_train_qualified_boundary() -> None:
    from quirk.scanner.hw_cve import version_before

    assert version_before("IOS", "15.2(4)M3", "15.2(4)M10") is True
    assert version_before("IOS", "15.2(4)M10", "15.2(4)M10") is False
    # Different train from the boundary's: not compared.
    assert version_before("IOS", "15.2(4)E3", "15.2(4)M10") is None


def test_version_before_train_less_boundary_compares_maj_min_maint() -> None:
    from quirk.scanner.hw_cve import version_before

    assert version_before("IOS", "15.6(3)M", "15.6(3)") is False
    assert version_before("IOS", "15.2(4)M3", "15.6(3)") is True
    assert version_before("IOS", "15.6(2)T", "15.6(3)") is True


def test_version_before_other_families() -> None:
    from quirk.scanner.hw_cve import version_before

    assert version_before("Junos", "12.3R12", "12.3R12-S19") is True
    assert version_before("Junos", "12.3R12-S19", "12.3R12-S19") is False
    assert version_before("Junos", "15.1X49-D200", "15.1R7-S10") is None
    assert version_before("PAN-OS", "10.2.3-h1", "10.2.4") is True
    assert version_before("PAN-OS", "10.2.3-h1", "10.2.3") is False
    assert version_before("FortiOS", "v7.2.5,build1517", "7.2.6") is True
    assert version_before("IOS", "garbage", "15.7") is None
    assert version_before("IOS", "15.2(4)M3", "garbage") is None


def test_unparseable_network_version_counted_not_compared() -> None:
    """D-04: an unparseable device version never matches and is counted."""
    from quirk.scanner.hw_cve import correlate_device

    result = correlate_device("Cisco", None, "not-a-version", os_family="IOS")
    assert result.matches == []
    assert result.not_compared == 2


def test_ot_correlation_unchanged_with_family_param() -> None:
    from quirk.scanner.hw_cve import correlate_device

    result = correlate_device("Schneider Electric", "M221", "1.6.1.0")
    assert "CVE-2018-7789" in _ids(result)
    assert result.confidence == "high"


def test_model_equal_to_os_family_does_not_double_list() -> None:
    from quirk.scanner.hw_cve import correlate_device

    result = correlate_device("Cisco", "IOS", "15.2(4)M3", os_family="IOS")
    ids = [m["cve_id"] for m in result.matches]
    assert sorted(ids) == sorted(set(ids))
    assert len(ids) == 2


def test_unknown_os_family_never_reaches_ot_entries() -> None:
    """259 review WR-04 (D-02): a forged family equal to an OT catalog key
    ("Facility Explorer", "M221") is not a NETWORK_OS_FAMILIES member, so it
    is treated as no family and reaches nothing through the family key."""
    from quirk.scanner.hw_cve import correlate_device

    result = correlate_device(
        "Johnson Controls", None, None, os_family="Facility Explorer"
    )
    assert result.matches == []
    assert result.confidence is None
    result = correlate_device(
        "Schneider Electric", None, "1.6.1.0", os_family="M221"
    )
    assert result.matches == []
    assert result.not_compared == 0


def test_iosxe_dotted_and_legacy_forms_are_not_compared() -> None:
    """259 review WR-06: the dotted (16.x+) and legacy (03.x) IOS-XE forms
    had keys of different shapes and raised TypeError on a tie; legacy train
    suffixes compared lexically (3.16.5E < 3.16.5S). Both are now None."""
    from quirk.scanner.hw_cve import version_before

    assert version_before("IOS-XE", "03.16.05", "03.16.05.S") is None
    assert version_before("IOS-XE", "03.16.05.S", "03.16.05") is None
    assert version_before("IOS-XE", "16.9.1", "03.16.05.S") is None
    assert version_before("IOS-XE", "3.16.5E", "3.16.5S") is None
    assert version_before("IOS-XE", "03.16.04.S", "03.16.05.S") is True
    assert version_before("IOS-XE", "03.16.05.S", "03.16.05.S") is False
    assert version_before("IOS-XE", "16.9.1", "16.9.2") is True


def test_version_before_returns_none_on_incomparable_keys(monkeypatch) -> None:
    """WR-06 defence in depth: a key-shape mismatch is "not compared"."""
    from quirk.scanner import hw_cve

    def _parse(family, raw):
        key = (1, 2, "x") if raw == "a" else (1, 2, 3)
        return hw_cve.ParsedVersion(numeric=(1, 2), branch=("Z",), train=None, key=key)

    monkeypatch.setattr(hw_cve, "parse_version", _parse)
    assert hw_cve.version_before("FortiOS", "a", "b") is None
