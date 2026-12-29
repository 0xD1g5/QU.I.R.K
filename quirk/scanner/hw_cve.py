"""Phase 142 (CVE-01/02/03): curated firmware CVE correlation.

Third instance of the curated-catalog + staleness-gate + status-report triad
already established by ``quirk/compliance/__init__.py`` (Phase 49) and
``quirk/qramm/model_meta.py`` (Phase 51). This module is advisory-only:
CVE correlation output is never read by ``quirk/intelligence/scoring.py``
(``SCORE_WEIGHTS``) or ``quirk/scanner/hardware_tier.py`` (``assign_tier()``)
(CVE-04, guarded by tests/test_cve_score_guard.py).

Zero network calls, stdlib only (``re`` + ``datetime``) — CVE-02.

``correlate_device()`` does NOT gate on ``vendor == "Unknown"`` (D-03); that
skip decision is the CALL SITE's responsibility (RESEARCH.md Pitfall 4) —
callers must check ``vendor != "Unknown"`` before invoking this function.
"""
from __future__ import annotations

import datetime
import re
from dataclasses import dataclass, field
from typing import Optional

# ---------------------------------------------------------------------------
# Staleness gate (D-09) — mirrors quirk/qramm/model_meta.py::is_qramm_model_stale
# ---------------------------------------------------------------------------

# D-09: shorter than QRAMM's 90-day cadence — CVE data churns faster.
# See CLAUDE.md "Staleness Review Cadence" for the re-verification bump procedure.
STALENESS_THRESHOLD_DAYS: int = 30

# Phase 259 D-11: "last_verified" is min() of the per-entry last_verified
# dates in CVE_TABLE (kept a literal; tests/test_cve_staleness.py enforces
# the min()). Re-verifying one entry never moves it on its own.
CVE_TABLE_META = {
    "last_verified": "2026-12-29",
    "source": "NVD",
    "source_url": "https://nvd.nist.gov",
}


def is_cve_table_stale(today: Optional[datetime.date] = None) -> bool:
    """Returns True when the CVE snapshot has not been re-verified within
    ``STALENESS_THRESHOLD_DAYS`` (30) days of ``today`` (default: ``today()``).

    Boundary: ``age > STALENESS_THRESHOLD_DAYS`` (strict greater-than), so
    exactly 30 days is NOT stale (D-09).
    """
    reference = today or datetime.date.today()
    last_verified = datetime.date.fromisoformat(CVE_TABLE_META["last_verified"])
    age = (reference - last_verified).days
    return age > STALENESS_THRESHOLD_DAYS


def nvd_url(cve_id: str) -> str:
    """Single source of truth for the NVD detail-page URL format (D-15)."""
    return f"https://nvd.nist.gov/vuln/detail/{cve_id}"


# ---------------------------------------------------------------------------
# Curated CVE table (D-05/D-06) — per-entry builder mirrors compliance's _pci()
# ---------------------------------------------------------------------------


def _cve(
    cve_id: str,
    severity: str,
    description: str,
    *,
    affected_before: Optional[str] = None,
    affected_branches: Optional[list] = None,
    published: str,
    last_verified: str,
) -> dict:
    """Per-entry CVE builder (D-06). ``affected_before`` is exclusive
    ("firmware < affected_before" is the affected range).

    ``affected_branches`` (Phase 259 D-05 / A-02) is a list of
    ``{"branch": "18.4R3", "fixed": "18.4R3-S9" | None}`` rows for entries
    whose advisory names several release lines; ``fixed`` None means the
    line has no fixed release (affected). An entry carries one or the other.
    When both are ``None`` the entry is a vendor+model-only match (D-08
    'medium' confidence, no version distinction is available/needed).

    ``last_verified`` is required (Phase 259 D-11): each entry carries the
    date it was itself re-verified against its ``source_url``; the
    table-level date is min() of these dates (it is never read here).
    """
    return {
        "cve_id": cve_id,
        "severity": severity,  # CVSS v3.x baseSeverity: CRITICAL|HIGH|MEDIUM|LOW
        "description": description,
        "affected_before": affected_before,
        "affected_branches": affected_branches,
        "published": published,
        "last_verified": last_verified,
        "source_url": nvd_url(cve_id),
    }


# Source: NVD (nvd.nist.gov) — each entry independently verified during
# 142-RESEARCH.md (2026-08-02). See that file's Sources section for the
# per-CVE fetch citations. Re-verified 2026-09-02 (177-02-SUMMARY.md) against
# the live NVD REST API (services.nvd.nist.gov/rest/json/cves/2.0); one
# correction made (CVE-2017-12240 published date 2017-09-28 -> 2017-09-29).
# Re-verified 2026-09-13 (203-02-SUMMARY.md) against the live NVD REST API
# (services.nvd.nist.gov/rest/json/cves/2.0); no corrections needed — all 6 IDs
# live (none REJECTED/withdrawn), all baseSeverity and published values matched
# the catalog exactly; bounded CRITICAL/HIGH delta over the 4 existing keys
# since 2026-09-02 found none (8 queries, product x severity, all 0 — trusted
# because a control query returned a known-present CVE AND a no-keyword window
# control showed 5218 CVEs published in the same window).
# Re-verified 2026-10-13 against the live NVD REST API (cveId lookups, all 6
# IDs): no corrections needed; none REJECTED; severity, published and
# affected_before all match NVD.
# Re-verified 2026-10-29 (235-11) against the live NVD REST API (cveId
# lookups, all 6 IDs): none REJECTED; baseSeverity and published match for all
# 6; versionEnd* ranges match for the 3 IDs that carry them. No new-CVE delta
# query was run this time.
# Re-verified 2026-11-19 (240-07) against the live NVD REST API (cveId
# lookups, all 6 IDs): none REJECTED; baseSeverity and published match for all
# 6; version ranges unchanged. No new-CVE delta query was run.
# Re-verified 2026-12-02 (246-01) against the live NVD REST API (cveId lookups,
# all 6 IDs): none REJECTED; baseSeverity and published match for all 6; version
# ranges unchanged. No new-CVE delta query was run.
# Re-verified 2026-12-06 (254-02): 6 entries re-verified against the NVD API
# (cveId lookups, all 6 IDs); none REJECTED; baseSeverity and published match
# for all 6. Two boundary corrections: CVE-2017-12240 affected_before
# "15.6" -> "15.7" (NVD versionEndIncluding 15.6, "IOS 12.2 through 15.6") and
# CVE-2016-6382 "15.6" -> "15.6(3)" (NVD lists 15.6(1)S..15.6(2)T as
# vulnerable). The exclusive "15.6" bound flagged no 15.6(x) release.
# Both bounds over-approximate: the version comparison ignores Cisco train
# letters and has no lower bound, so some 15.6(x) trains NVD does not list
# (and older 12.x / IOS-XE 03.x strings) also compare as affected.
# CVE-2021-0283's single bound covers only the 12.3 branch (NVD also lists
# 15.1-21.2); a schema limit, not corrected (fixed by 259-02 below).
# Explicit mapping: NVD files
# CVE-2017-16744 under tridium:niagara / tridium:niagara_ax_framework, keyed
# here as ("Johnson Controls", "Facility Explorer") on purpose (see below).
# Re-verified 2026-12-09 (259-02), CVE-2021-0283 ONLY, re-entered with
# affected_branches (D-05) from the Juniper-authored CNA record
# (cveawg.mitre.org/api/cve/CVE-2021-0283, dateUpdated 2024-09-17) and the
# NVD API (lastModified 2026-06-17, vulnStatus Modified, 341 junos CPEs):
# all 22 CNA branches plus the R-line rows its lessThan lists name. The
# 15.1F and 15.1A rows (fixed None) come from NVD's CPE list (15.1:f*,
# 15.1:a1 vulnerable), not from the CNA text, which names no F/A fix.
# JSA11200 (kb.juniper.net) was NOT read: it redirects to a Salesforce page
# that serves no advisory text without a browser, and the executor had none.
# Severity HIGH and published 2021-07-15 unchanged. The other five entries
# were NOT re-verified in 259-02 and keep last_verified 2026-12-06, so
# the table-level last_verified (min() of the entries) stayed 2026-12-06
# (superseded by the 261-09 re-verification below).
# Evidence: .planning/phases/259-firmware-cve-reach/259-evidence/catalogs/
# hw_cve.md.
# Re-verified 2026-12-10 (261-09): 6 entries against the NVD API (cveId
# lookups, all 6 IDs); none REJECTED; severity, published, CPE vendor:product
# and version bounds match for all 6. CVE-2021-0283 also against the CNA
# record (byte-identical to the 259-02 read, dateUpdated 2024-09-17) and
# JSA11200, read in a real browser this time (Last Updated 2021-10-27): its
# 22 affected branches and fixed releases match _CVE_2021_0283_BRANCHES row
# by row, and the NVD CPE sweep still matches 333 of 341 (8 bare-branch). No
# corrections. All 6 entries and the table-level date are now 2026-12-10.
# Evidence: .planning/phases/261-release-5-32-0/261-evidence/catalogs/
# hw_cve.md.
# Re-verified 2026-12-23 (267 D-01): 6 entries against the NVD API (cveId
# lookups, all 6 IDs); none REJECTED; severity, published, CPE vendor:product
# and version bounds match for all 6 (every lastModified unchanged since
# 2026-06-17). CVE-2021-0283 also against the CNA record (byte-identical to
# the 261-09 read, dateUpdated 2024-09-17): its 22 affected branches and
# fixed releases match _CVE_2021_0283_BRANCHES row by row, and the NVD CPE
# sweep still matches 333 of 341 (8 bare-branch). JSA11200 was NOT re-read
# this time (no browser available; it serves no advisory text to curl). No
# corrections. All 6 entries and the table-level date are now 2026-12-23.
# Evidence: .planning/phases/267-release-5-33-0/267-evidence/hw_cve/
# READ-LOG.md.
# Re-verified 2026-12-27 UTC (274, REL-27): 6 entries against the NVD API
# (cveId lookups, all 6 IDs); none REJECTED; every record unchanged since the
# 267 read; severity and published match. CVE-2021-0283 also against the CNA
# record (byte-identical, dateUpdated 2024-09-17) and JSA11200, read in a real
# browser (Last Updated 2021-10-27): its 22 affected branches and fixed
# releases match _CVE_2021_0283_BRANCHES. No new-CVE delta query was run. No
# corrections. All 6 entries and the table-level date are now 2026-12-27.
# Evidence: .planning/phases/274-release-5-34-0/274-evidence/hw_cve/
# READ-LOG.md.
# Re-verified 2026-12-29 UTC (280, REL-31): 6 entries against the NVD API
# (cveId lookups, all 6 IDs); none REJECTED; every record unchanged since the
# 274 read; severity and published match. CVE-2021-0283 also against the CNA
# record (byte-identical) and JSA11200, read in a real browser (Last Updated
# 2021-10-27): its 22 affected branches and fixed releases match
# _CVE_2021_0283_BRANCHES. No new-CVE delta query was run. No corrections.
# All 6 entries and the table-level date are now 2026-12-29. Evidence:
# .planning/phases/280-release-5-35-0/280-evidence/hw_cve/READ-LOG.md.
_CVE_2021_0283_BRANCHES = [
    {"branch": "12.3", "fixed": "12.3R12-S19"},
    {"branch": "15.1", "fixed": "15.1R7-S10"},
    {"branch": "15.1F", "fixed": None},  # NVD-sourced (15.1:f* CPEs)
    {"branch": "15.1A", "fixed": None},  # NVD-sourced (15.1:a1 CPE)
    {"branch": "16.1", "fixed": None},
    {"branch": "16.2", "fixed": None},
    {"branch": "17.1", "fixed": None},
    {"branch": "17.2", "fixed": None},
    {"branch": "17.3", "fixed": "17.3R3-S12"},
    {"branch": "17.4", "fixed": None},
    {"branch": "18.1", "fixed": "18.1R3-S13"},
    {"branch": "18.2", "fixed": None},
    {"branch": "18.3", "fixed": "18.3R3-S5"},
    {"branch": "18.4", "fixed": "18.4R2-S9"},
    {"branch": "18.4R3", "fixed": "18.4R3-S9"},
    {"branch": "19.1", "fixed": "19.1R3-S6"},
    {"branch": "19.2", "fixed": "19.2R1-S7"},
    {"branch": "19.2R2", "fixed": None},  # no 19.2R2 fix; NVD lists R2-S1
    {"branch": "19.2R3", "fixed": "19.2R3-S3"},
    {"branch": "19.3", "fixed": "19.3R2-S7"},
    {"branch": "19.3R3", "fixed": "19.3R3-S3"},
    {"branch": "19.4", "fixed": "19.4R3-S5"},
    {"branch": "20.1", "fixed": "20.1R2-S2"},
    {"branch": "20.1R3", "fixed": "20.1R3-S1"},
    {"branch": "20.2", "fixed": "20.2R3-S2"},
    {"branch": "20.3", "fixed": "20.3R3"},
    {"branch": "20.4", "fixed": "20.4R2-S1"},
    {"branch": "20.4R3", "fixed": "20.4R3"},
    {"branch": "21.1", "fixed": "21.1R1-S1"},
    {"branch": "21.1R2", "fixed": "21.1R2"},
    {"branch": "21.2", "fixed": "21.2R1-S1"},
    {"branch": "21.2R2", "fixed": "21.2R2"},
]

CVE_TABLE: dict = {
    ("Schneider Electric", "M221"): [
        _cve(
            "CVE-2018-7789", "HIGH",
            "Improper exception handling allows unauthorized remote reboot of "
            "Modicon M221 via crafted programming-protocol frames.",
            affected_before="1.6.2.0", published="2018-08-29",
            last_verified="2026-12-29",
        ),
        _cve(
            "CVE-2018-7821", "HIGH",
            "Cycle-time impact when flooding the M221 Ethernet interface while "
            "the EtherNet/IP adapter is activated (affects SoMachine Basic too).",
            affected_before="1.10.0.0", published="2019-05-22",
            last_verified="2026-12-29",
        ),
    ],
    ("Cisco", "IOS"): [
        _cve(
            "CVE-2017-12240", "CRITICAL",
            "Buffer overflow in the DHCP relay subsystem allows unauthenticated "
            "remote code execution via crafted DHCPv4 packets (Cisco IOS 12.2-15.6).",
            affected_before="15.7", published="2017-09-29",
            last_verified="2026-12-29",
        ),
        _cve(
            "CVE-2016-6382", "HIGH",
            "Malformed IPv6 PIM register packet causes unauthenticated remote "
            "device restart / DoS (Cisco IOS 15.2-15.6).",
            affected_before="15.6(3)", published="2016-10-05",
            last_verified="2026-12-29",
        ),
    ],
    ("Juniper", "Junos"): [
        _cve(
            "CVE-2021-0283", "HIGH",
            "TCP/IP stack buffer overflow triggers SYSTEM_ABNORMAL_SHUTDOWN via "
            "crafted packet sequences targeting the device directly (multi-branch).",
            affected_branches=_CVE_2021_0283_BRANCHES,
            published="2021-07-15",
            last_verified="2026-12-29",
        ),
    ],
    # RESEARCH.md Open Question 1: no NVD/CISA advisory names "FX16"
    # specifically — Johnson Controls' documented CVE history sits under the
    # "Facility Explorer" / Tridium Niagara product family, which FX16 field
    # controllers register under. Keyed on the real-CVE product family
    # ("Facility Explorer") per Recommendation (a); affected_before=None
    # (vendor+model-only match, D-08 'medium' confidence, CVE-03-safe
    # default — no FX16-specific version range is NVD-verifiable).
    ("Johnson Controls", "Facility Explorer"): [
        _cve(
            "CVE-2017-16744", "HIGH",
            "Path-traversal flaw in Tridium Niagara (used by Facility Explorer) "
            "exploitable by an authenticated admin on Windows installations.",
            affected_before=None, published="2018-08-20",
            last_verified="2026-12-29",
        ),
    ],
}


# ---------------------------------------------------------------------------
# Firmware version comparator (D-07) — fail-closed, format-tolerant tuple parser
# ---------------------------------------------------------------------------

# ReDoS-safe (T-142-01): no nested/overlapping quantifiers. Handles the 5
# verified real-world formats from 142-RESEARCH.md Pattern 2:
#   "1.6.2.0"        Schneider M221 (4-part dotted)
#   "9.0.1"          Johnson Controls FX16 (3-part dotted)
#   "15.2(4)M3"      Cisco classic IOS (parenthetical rebuild + train letters)
#   "16.9.1"         Cisco IOS-XE (plain 3-part dotted)
#   "12.3R12-S19"    Juniper Junos (release + service-patch suffix)
_FW_RE = re.compile(
    r"^(?P<major>\d+)\.(?P<minor>\d+)"
    r"(?:\.(?P<patch>\d+))?"
    r"(?:\.(?P<build>\d+))?"
    r"(?:R(?P<release>\d+))?"
    r"(?:\((?P<rebuild>\d+)\))?"
    r"[A-Za-z0-9]*"
    r"(?:-S(?P<service>\d+))?"
    r"$"
)


def parse_firmware(raw: Optional[str]) -> Optional[tuple]:
    """Parses a firmware string into a comparable int tuple, or returns
    ``None`` if the string doesn't cleanly parse (CVE-03: fail-closed —
    never a guessed/fuzzy comparable value).

    Service-patch level sorts LAST so Juniper's "-S19" compares greater than
    the bare "R12" release it patches (more patched = greater), per
    142-RESEARCH.md's documented Juniper anti-pattern.
    """
    if not raw:
        return None
    m = _FW_RE.match(raw.strip())
    if not m:
        return None
    g = m.groupdict()
    return (
        int(g["major"]),
        int(g["minor"]),
        int(g["patch"] or 0),
        int(g["build"] or 0),
        int(g["release"] or 0),
        int(g["rebuild"] or 0),
        int(g["service"] or 0),
    )


def _in_range(fw_tuple: tuple, affected_before: str) -> bool:
    """Returns True when ``fw_tuple`` is strictly less than the parsed form
    of ``affected_before`` (RESEARCH.md Pitfall 2: "prior to X" NVD language
    is exclusive — strict `<`, not `<=`). If ``affected_before`` itself
    doesn't parse, the range is unusable and this returns False (fail-closed,
    never guess)."""
    boundary = parse_firmware(affected_before)
    if boundary is None:
        return False
    return fw_tuple < boundary


# ---------------------------------------------------------------------------
# Phase 259 (HWCVE-01, D-01 / A-06): OS-family + version extractor
# ---------------------------------------------------------------------------
#
# Our own stdlib extractor, not sysdescrparser (D-01): that library returns
# None/'UNKNOWN' for the lab IOS string and for PAN-OS sysDescr text.
#
# T-259-01 (ReDoS): device text is attacker-controlled. Input is capped at
# _TEXT_CAP characters before any regex runs, every repetition carries an
# explicit {m,n} bound, and no pattern nests quantifiers.

NETWORK_OS_FAMILIES = frozenset(
    {"IOS", "IOS-XE", "IOS-XR", "NX-OS", "Junos", "Junos-Evolved",
     "FortiOS", "PAN-OS"}
)

_TEXT_CAP = 4096

# WR-01 (259 review, iterations 1 and 2): a Cisco version is read only from
# the software banner's own shape, matched from the end of the family token.
# One of three things may sit between the family token and ", Version X":
#   - nothing, or " Software": "Cisco IOS Software, Version 15.2(4)M3" (the
#     lab sysDescr), "Cisco IOS XE Software, Version 17.03.04a";
#   - the rest of the image name the token sits in: "(CAT9K_IOSXE), Version",
#     "(X86_64_LINUX_IOSD-UNIVERSALK9-M), Version";
#   - "<platform> Software (<IMAGE>)", the image a hyphenated token:
#     "C2960 Software (C2960-LANBASEK9-M), Version",
#     "IOS (tm) C2600 Software (C2600-I-M), Version".
# Page prose never matches: "Cisco IOS Software Configuration Guide,
# Version 15.0" and "Cisco IOS Software docs. jquery Version 1.12" give no
# version. Every repetition is bounded (T-259-01).
_CISCO_VERSION_RE = re.compile(
    r"(?:"
    r"(?:\s{1,4}Software)?"
    r"|[A-Za-z0-9_-]{0,40}\)"
    r"|[^<>\n.]{0,160}?\bSoftware\s{1,4}"
    r"\([A-Za-z0-9_]{1,40}(?:-[A-Za-z0-9_]{1,40}){1,6}\)"
    r"),\s{0,4}Version\s{1,8}([0-9][0-9A-Za-z.()]{0,40})"
)
# A ROM / bootstrap image ("12.2(44r)SE3"): the "r" maintenance letter marks
# ROMMON, which is not the running firmware.
_ROM_VERSION_RE = re.compile(r"\(\d{1,3}r\)")
# Detector hits examined per family (bounds the work on adversarial text).
_MAX_FAMILY_HITS = 16
_JUNOS_VERSION_RE = re.compile(
    r"\bJUNOS\s{1,8}([0-9][0-9A-Za-z.\-]{0,40})", re.IGNORECASE
)
_FORTIOS_VERSION_RE = re.compile(
    r"\b(v\d{1,2}\.\d{1,2}(?:\.\d{1,3})?,build\d{1,5})"
)
_PANOS_VERSION_RE = re.compile(
    r"PAN-OS\s{1,8}(?:version\s{1,8})?(\d{1,2}\.\d{1,2}\.\d{1,3}(?:-h\d{1,3})?)"
)

# Ordered, first detector wins. NX-OS and IOS-XR precede IOS because their
# version strings look like IOS. The IOS-XE detector has NO leading \b
# (A-06 / Pitfall 1): "CAT9K_IOSXE" puts a word char ("_") before "IOSXE".
# The third element says where the version is read: "after" = only in the
# family's own phrase, starting where the detector hit ends (Cisco, WR-01);
# "anywhere" = the version pattern itself carries the family token or a
# family-specific shape ("JUNOS 12.3R12", "PAN-OS 10.2.3", "v7.2.5,build").
_OS_RULES = (
    ("NX-OS", re.compile(r"\bNX-OS\b"), _CISCO_VERSION_RE, "after"),
    ("IOS-XR", re.compile(r"\bIOS[ -]XR\b"), _CISCO_VERSION_RE, "after"),
    # 259 review IN-01: ISR4K / ASR1K images carry X86_64_LINUX_IOSD, not
    # "IOS-XE"; "LINUX_IOSD" (no leading \b, after "_") marks IOS-XE too.
    ("IOS-XE", re.compile(r"IOS[ -]?XE|LINUX_IOSD"), _CISCO_VERSION_RE, "after"),
    (
        "IOS",
        re.compile(
            r"Cisco IOS Software|Internetwork Operating System Software"
            r"|\bIOS \(tm\)"
        ),
        _CISCO_VERSION_RE,
        "after",
    ),
    ("Junos", re.compile(r"\bJUNOS\b", re.IGNORECASE), _JUNOS_VERSION_RE,
     "anywhere"),
    ("FortiOS", re.compile(r"FortiOS|FortiGate"), _FORTIOS_VERSION_RE,
     "anywhere"),
    ("PAN-OS", re.compile(r"PAN-OS|Palo Alto Networks"), _PANOS_VERSION_RE,
     "anywhere"),
)


def _clean_version(raw: str) -> Optional[str]:
    version = raw.rstrip(",.-") or None
    if version and _ROM_VERSION_RE.search(version):
        return None
    return version


def extract_os_version(
    text: Optional[str],
) -> tuple[Optional[str], Optional[str]]:
    """Reads ``(os_family, version)`` from sysDescr / HTTP / SSH banner text.

    Returns ``(family, None)`` when the family is detected but no version is
    present (e.g. PAN-OS sysDescr, the "SSH partial" case), and
    ``(None, None)`` when no family rule fires. Families are the members of
    ``NETWORK_OS_FAMILIES``. A Junos version ending in ``-EVO`` is reported as
    family ``Junos-Evolved`` (a different product, Pitfall 4).
    """
    if not text:
        return None, None
    capped = text[:_TEXT_CAP]
    for family, detector, version_re, where in _OS_RULES:
        hits = []
        for hit in detector.finditer(capped):
            hits.append(hit)
            if len(hits) >= _MAX_FAMILY_HITS:
                break
        if not hits:
            continue
        version = None
        if where == "after":
            # WR-01: the version must sit in the phrase the family token
            # opens; a ROM/bootstrap version is never the firmware version.
            # Iteration-2 IN-01: the first version the family's grammar
            # parses wins; a rejected one ("1.2") does not hide a real later
            # banner. If none parses, the first candidate is kept (it is
            # never compared: fail-closed).
            first = None
            for hit in hits:
                m = version_re.match(capped, hit.end())
                candidate = _clean_version(m.group(1)) if m else None
                if not candidate:
                    continue
                if first is None:
                    first = candidate
                if (
                    family not in _VERSION_PARSERS
                    or parse_version(family, candidate) is not None
                ):
                    version = candidate
                    break
            if version is None:
                version = first
        else:
            m = version_re.search(capped)
            if m:
                version = _clean_version(m.group(1))
        if family == "Junos" and version and version.upper().endswith("-EVO"):
            family = "Junos-Evolved"
        return family, version
    return None, None


# ---------------------------------------------------------------------------
# Phase 259 (HWCVE-01, D-04): per-family version grammars
# ---------------------------------------------------------------------------

_VERSION_CAP = 64

_IOS_RE = re.compile(
    r"^(\d{1,2})\.(\d{1,2})"
    r"(?:\((\d{1,3})([a-z])?\)([A-Z]{1,4})?(\d{1,3})?([a-z])?(\d{1,2})?)?$"
)
_IOSXE_DOTTED_RE = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{1,2})([a-z])?$")
_IOSXE_LEGACY_RE = re.compile(r"^0?(\d)\.(\d{1,2})\.(\d{1,2})\.?([A-Z]{1,2})$")
_JUNOS_RE = re.compile(
    r"^(\d{1,2})\.(\d{1,2})"
    r"(?:([RFA])(\d{1,3})?(?:-S(\d{1,3}))?|X(\d{1,3})-D(\d{1,4}))"
    r"(?:\.(\d{1,4}))?$"
)
_FORTIOS_RE = re.compile(
    r"^v?(\d{1,2})\.(\d{1,2})(?:\.(\d{1,3}))?(?:,build(\d{1,5}))?"
    r"(?:,[0-9A-Za-z .()]{0,40})?$"
)
_PANOS_RE = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{1,3})(?:-h(\d{1,3}))?$")


@dataclass(frozen=True)
class ParsedVersion:
    """A family-parsed network-OS version (D-04).

    - ``numeric``: the numeric release components (IOS: maj, min, maint,
      maint-letter ordinal).
    - ``branch``: the comparability class; two versions on different branches
      are never compared (Junos ``(maj, min, "R")`` vs ``(maj, min, "X49")``).
    - ``train``: the IOS train letters (``"M"``) or the Junos release type;
      ``None`` when the string names none.
    - ``key``: the full ordering key, valid only between equal branches.
    """

    numeric: tuple
    branch: tuple
    train: Optional[str]
    key: tuple


def _letter_ord(letter: Optional[str]) -> int:
    return (ord(letter) - ord("a") + 1) if letter else 0


# WR-01: no IOS release has a major below 10 ("1.12", an ASA "9.16(3)").
_IOS_MIN_MAJOR = 10


def _parse_ios(raw: str, branch: tuple = ()) -> Optional[ParsedVersion]:
    m = _IOS_RE.match(raw)
    if not m:
        return None
    maj, mnr, maint, mletter, train, rebuild, sletter, sdigits = m.groups()
    # WR-01: below the IOS floor, or a ROM/bootstrap image ("12.2(44r)").
    if int(maj) < _IOS_MIN_MAJOR or mletter == "r":
        return None
    numeric = (int(maj), int(mnr), int(maint or 0), _letter_ord(mletter))
    key = numeric + (
        train or "",
        int(rebuild or 0),
        _letter_ord(sletter),
        int(sdigits or 0),
    )
    return ParsedVersion(numeric=numeric, branch=branch, train=train, key=key)


def _parse_iosxe(raw: str) -> Optional[ParsedVersion]:
    m = _IOSXE_DOTTED_RE.match(raw)
    if m:
        a, b, c, letter = m.groups()
        numeric = (int(a), int(b), int(c), _letter_ord(letter))
        return ParsedVersion(numeric=numeric, branch=("XE",), train=None,
                             key=numeric)
    m = _IOSXE_LEGACY_RE.match(raw)
    if m:
        # 259 review WR-06: the legacy 3.x form is its own branch ("XE3"),
        # never compared with the dotted 16.x+ form, and its suffix (E, S,
        # SG ...) names a train, so two trains are never compared either.
        # The key is ints only.
        a, b, c, suffix = m.groups()
        numeric = (int(a), int(b), int(c))
        return ParsedVersion(numeric=numeric, branch=("XE3",), train=suffix,
                             key=numeric)
    # IOS-XE 3.x reports the IOSd version (15.5(3)S4) in sysDescr.
    return _parse_ios(raw, branch=("IOSd",))


def _parse_junos(raw: str) -> Optional[ParsedVersion]:
    m = _JUNOS_RE.match(raw)
    if not m:
        return None
    maj, mnr, rtype, rnum, svc, xnum, dnum, _spin = m.groups()
    maj, mnr = int(maj), int(mnr)
    if xnum is not None:
        train = f"X{int(xnum)}"
        numeric = (maj, mnr, int(dnum))
    else:
        train = rtype
        numeric = (maj, mnr, int(rnum or 0), int(svc or 0))
    # The spin (".N") is dropped: it does not order releases.
    return ParsedVersion(numeric=numeric, branch=(maj, mnr, train),
                         train=train, key=numeric)


def _parse_fortios(raw: str) -> Optional[ParsedVersion]:
    m = _FORTIOS_RE.match(raw)
    if not m:
        return None
    maj, mnr, patch, _build = m.groups()
    # The build number is informational only; it does not order releases.
    numeric = (int(maj), int(mnr), int(patch or 0))
    return ParsedVersion(numeric=numeric, branch=(), train=None, key=numeric)


def _parse_panos(raw: str) -> Optional[ParsedVersion]:
    m = _PANOS_RE.match(raw)
    if not m:
        return None
    maj, mnr, patch, hotfix = m.groups()
    numeric = (int(maj), int(mnr), int(patch), int(hotfix or 0))
    return ParsedVersion(numeric=numeric, branch=(), train=None, key=numeric)


_VERSION_PARSERS = {
    "IOS": _parse_ios,
    "IOS-XE": _parse_iosxe,
    "Junos": _parse_junos,
    "FortiOS": _parse_fortios,
    "PAN-OS": _parse_panos,
}

# Families whose train-less boundaries compare (maj, min, maint) only, so
# "15.6(3)M" is NOT before "15.6(3)" (locks 254-02's bounds).
_IOS_GRAMMAR_BRANCHES = {(), ("IOSd",)}


def parse_version(family: str, raw: Optional[str]) -> Optional[ParsedVersion]:
    """Parses ``raw`` with ``family``'s grammar (D-04), or returns ``None``.

    Fail-closed: an unknown family (NX-OS, IOS-XR, Junos-Evolved have no
    grammar), an over-long string, or any string the anchored grammar does not
    accept returns ``None`` and is never compared.
    """
    if not raw:
        return None
    raw = raw.strip()
    if not raw or len(raw) > _VERSION_CAP:
        return None
    parser = _VERSION_PARSERS.get(family)
    if parser is None:
        return None
    return parser(raw)


def version_before(
    family: str, device_raw: Optional[str], boundary_raw: Optional[str]
) -> Optional[bool]:
    """Train-aware "device < boundary" compare (D-04).

    Returns True (affected), False (not affected) or None (not compared:
    either side unparseable for ``family``, different branches, or the
    boundary names a train the device is not on).

    - A boundary that names a train (``15.2(4)M10``, any Junos release type)
      only compares against a device on the same train; then the full key
      is compared as ints, never lexically.
    - A train-less IOS-grammar boundary (``15.7``, ``15.6(3)``) compares
      ``(maj, min, maint)`` only, missing parts as 0, so ``15.6(3)M`` is NOT
      before ``15.6(3)`` (tests/test_hw_cve_correlation.py 254-02 bounds).
    - Other train-less grammars (FortiOS, PAN-OS, IOS-XE dotted) compare the
      full key.
    """
    device = parse_version(family, device_raw)
    boundary = parse_version(family, boundary_raw)
    if device is None or boundary is None:
        return None
    if device.branch != boundary.branch:
        return None
    try:
        if boundary.train is not None:
            if device.train != boundary.train:
                return None
            return device.key < boundary.key
        if boundary.branch in _IOS_GRAMMAR_BRANCHES and family in (
            "IOS", "IOS-XE"
        ):
            return device.numeric[:3] < boundary.numeric[:3]
        return device.key < boundary.key
    except TypeError:
        # WR-06 defence in depth: keys of different shapes are not compared.
        return None


# ---------------------------------------------------------------------------
# Phase 259 (HWCVE-02, D-05 / A-02): multi-branch entries
# ---------------------------------------------------------------------------

# A branch name: "15.1" (R releases), "15.1F" / "15.1A" (F/A releases) or an
# R-line "18.4R3". Junos only: the only multi-branch entry is CVE-2021-0283.
_JUNOS_BRANCH_RE = re.compile(r"^(\d{1,2})\.(\d{1,2})(?:([RFA])(\d{1,3})?)?$")


def _parse_branch(family: str, branch: Optional[str]) -> Optional[tuple]:
    """Returns ``(branch_tuple, rline)`` for a catalog branch name, or None.

    ``branch_tuple`` uses ``ParsedVersion.branch``'s shape
    (``(maj, min, type)``); a bare ``"maj.min"`` means the R releases.
    ``rline`` is the R-line number when the name carries one, else None.
    """
    if family != "Junos" or not branch:
        return None
    m = _JUNOS_BRANCH_RE.match(branch)
    if not m:
        return None
    maj, mnr, rtype, rline = m.groups()
    return (int(maj), int(mnr), rtype or "R"), (
        int(rline) if rline is not None else None
    )


def _branch_affected(
    family: str, device: ParsedVersion, branches: list
) -> Optional[bool]:
    """Multi-branch compare (A-02). True affected, False not affected, None
    not compared.

    The most specific branch whose parsed components equal the device's wins
    (an R-line row beats the bare branch). Components, never string prefix:
    ``15.1X49-D200`` is branch ``(15, 1, "X49")`` and matches no ``15.1`` row.
    No matching branch -> False. ``fixed`` None -> True. Otherwise affected
    iff the device is strictly below ``fixed`` on the same branch; a fixed
    release on a different branch (type mismatch) -> None.
    """
    best = None
    for row in branches:
        parsed = _parse_branch(family, row.get("branch"))
        if parsed is None:
            continue
        branch, rline = parsed
        if branch != device.branch:
            continue
        if rline is not None and rline != device.numeric[2]:
            continue
        specific = rline is not None
        if best is None or specific > best[0]:
            best = (specific, row.get("fixed"))
    if best is None:
        return False
    if best[1] is None:
        return True
    fixed = parse_version(family, best[1])
    if fixed is None or fixed.branch != device.branch:
        return None
    try:
        return device.key < fixed.key
    except TypeError:
        return None  # WR-06: keys of different shapes are not compared.


# ---------------------------------------------------------------------------
# Correlation join (D-01..D-04, D-08)
# ---------------------------------------------------------------------------

# NVD CVSS v3.x baseSeverity ordinal — most severe first (D-04).
_SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}


@dataclass
class CveMatchResult:
    """Result of a ``correlate_device()`` call."""

    matches: list = field(default_factory=list)
    confidence: Optional[str] = None  # "high" | "medium" | None
    attempted: bool = False
    # Phase 259 D-04: version-ranged entries that could not be compared
    # (unparseable or absent device version, or a different branch/train).
    not_compared: int = 0


def _firmware_reading(device) -> tuple[Optional[str], Optional[str], str]:
    """The one firmware-reading rule for CVE correlation (Phase 259 D-01).

    Returns ``(version, os_family, source)`` where ``source`` is one of
    ``"modbus"``, ``"bacnet"``, ``"stored"``, ``"sysdescr"`` or ``""``.
    ``firmware_for_correlation`` and ``os_family_for_correlation`` are thin
    views over this function so the version and the family can never come
    from two different rules (Phase 154 WR-02).

    Chain (first non-empty wins), using ``getattr`` defaults so it never
    raises on an object lacking a column (pre-259 ORM rows, test doubles):

    1. ``modbus_firmware`` -> family None (OT entries keep model keys).
    2. ``bacnet_firmware`` -> family None.
    3. ``firmware_version`` (filled at fingerprint time) with the stored
       ``firmware_os_family``.
    4. The read-time fallback for rows written before Phase 259:
       ``extract_os_version(snmp_sysdescr)``. When a family is stored but no
       version, the sysDescr version is used only if the sysDescr's family is
       that same family (A-01: a version from one OS is never compared under
       another OS's grammar); otherwise the version is None and the stored
       family stands.

    A stored version with no stored family keeps family None, so it reaches
    no network-OS entry (A-01: the family is never inferred from the
    version's shape).
    """
    modbus = getattr(device, "modbus_firmware", None)
    if modbus:
        return modbus, None, "modbus"
    bacnet = getattr(device, "bacnet_firmware", None)
    if bacnet:
        return bacnet, None, "bacnet"
    stored_version = getattr(device, "firmware_version", None) or None
    stored_family = getattr(device, "firmware_os_family", None) or None
    if stored_version:
        return stored_version, stored_family, "stored"
    family, version = extract_os_version(getattr(device, "snmp_sysdescr", None))
    if stored_family:
        if family == stored_family and version:
            return version, stored_family, "sysdescr"
        return None, stored_family, "stored"
    if family:
        return version, family, "sysdescr"
    return None, None, ""


def firmware_for_correlation(device) -> Optional[str]:
    """Single home of the firmware-version selection rule for CVE correlation
    (Phase 155 D-155-03; widened by Phase 259 D-01).

    Returns the version of ``_firmware_reading(device)``: ``modbus_firmware``,
    else ``bacnet_firmware``, else the stored ``firmware_version``, else the
    version parsed from the stored ``snmp_sysdescr`` (the read-time fallback
    for rows written before Phase 259), else ``None``. Never raises on an
    object lacking any of these attributes.

    Vendor-``"Unknown"`` gating remains the CALLER's responsibility — it is
    NOT performed here, matching this module's existing house rule for
    ``correlate_device()`` (D-03/Pitfall 4).

    The three callers (``quirk/dashboard/api/routes/scan.py``,
    ``quirk/reports/writer.py`` and
    ``quirk/scanner/hardware_drift.py::cve_delta()``) all go through this
    function and ``os_family_for_correlation()``, per the Phase 154 WR-02
    lesson.
    """
    return _firmware_reading(device)[0]


def os_family_for_correlation(device) -> Optional[str]:
    """The OS family paired with ``firmware_for_correlation(device)``
    (Phase 259 D-01 / D-02 / A-01).

    ``None`` when the version came from Modbus/BACnet (OT entries keep their
    ``(vendor, model)`` keys); else the stored ``firmware_os_family``; else
    the family read from ``snmp_sysdescr``; ``None`` when nothing parses, in
    which case no network-OS catalog entry can match.
    """
    return _firmware_reading(device)[1]


def correlate_device(
    vendor: Optional[str],
    model: Optional[str],
    firmware: Optional[str],
    os_family: Optional[str] = None,
) -> CveMatchResult:
    """Joins a fingerprinted device against the curated ``CVE_TABLE``.

    NOTE: this function does NOT gate on ``vendor == "Unknown"`` (D-03) —
    that skip decision (no CVE annotation rendered at all) is the CALL
    SITE's responsibility, exercised before invoking this function
    (RESEARCH.md Pitfall 4). Callers must check ``vendor != "Unknown"``
    themselves; calling this with an unidentified/absent vendor+model simply
    yields an empty (attempted, no-match) result here.

    Candidate entries (Phase 259 D-02 / A-01): ``CVE_TABLE[(vendor, model)]``
    unless ``model`` names a ``NETWORK_OS_FAMILIES`` member, plus, when
    ``os_family`` is set, ``CVE_TABLE[(vendor, os_family)]``, de-duplicated
    by ``cve_id``. Network-OS entries are reached by the OS family the
    extractor read from device text, never by ``device.model`` (WR-03): with
    no family, no network-OS entry matches, whatever the model says. OT
    entries (Modbus/BACnet) keep their ``(vendor, model)`` keys.

    Version grammar per entry: ``os_family``'s grammar for an entry reached
    by the family key; the legacy OT ``parse_firmware`` + ``_in_range``
    numeric compare (unchanged) for an entry reached by the model key.

    Logic (D-02/D-07/D-08, Phase 259 D-04):
    - No candidate entries: attempted=True, matches=[], confidence=None.
    - For each candidate CVE entry:
      - ``affected_branches`` set (Phase 259 D-05 / A-02) -> checked FIRST,
        never the medium path: the device version is parsed with the
        grammar and ``_branch_affected`` decides (True appends "high", False
        no match, None or an unparseable/absent version no match and
        increments ``not_compared``).
      - ``affected_before is None`` -> vendor+key-only match (append,
        contributes "medium" confidence, D-08).
      - ``affected_before`` is set -> network-OS grammar: ``version_before``
        True appends ("high"), False does not match, None does not match and
        increments ``not_compared`` (fail-closed: an unparseable or
        cross-family/cross-train version never matches). Legacy grammar:
        parse ``firmware``; in range appends ("high"); unparseable or None
        firmware does not match and increments ``not_compared``.
    - Overall confidence: "high" if any high-confidence match, else "medium"
      if any vendor+key-only match, else None.
    - Matches sorted by severity, most severe first (D-04).
    """
    # WR-04 (D-02): only a NETWORK_OS_FAMILIES member is a family; any other
    # value (a forged "Facility Explorer" or "M221") is treated as None, so
    # it can never reach an OT entry through the family key.
    if os_family not in NETWORK_OS_FAMILIES:
        os_family = None
    # WR-03 (A-01 / D-02): network-OS entries are reached only through the
    # OS family read from device text, never through device.model; a model
    # that names a network-OS family ("IOS") reaches nothing, and with no
    # family no network-OS entry can match. The grammar comes from the key
    # that reached the entry: the family's grammar for the family key, the
    # legacy OT parse_firmware compare for the (vendor, model) key.
    entries: list = []  # (entry, grammar or None)
    seen: set = set()
    keyed: list = []
    if model not in NETWORK_OS_FAMILIES:
        keyed.append(((vendor, model), None))
    if os_family:
        keyed.append(((vendor, os_family), os_family))
    for key, key_grammar in keyed:
        for entry in CVE_TABLE.get(key) or ():
            if entry["cve_id"] in seen:
                continue
            seen.add(entry["cve_id"])
            entries.append((entry, key_grammar))
    if not entries:
        return CveMatchResult(matches=[], confidence=None, attempted=True)

    fw_tuple = parse_firmware(firmware) if firmware else None

    matches: list = []
    saw_high = False
    saw_medium = False
    not_compared = 0
    for entry, grammar in entries:
        branches = entry.get("affected_branches")
        if branches:
            device = (
                parse_version(grammar, firmware) if grammar is not None
                else None
            )
            verdict = (
                _branch_affected(grammar, device, branches)
                if device is not None else None
            )
            if verdict is True:
                matches.append(entry)
                saw_high = True
            elif verdict is None:
                not_compared += 1
            continue
        affected_before = entry["affected_before"]
        if affected_before is None:
            matches.append(entry)
            saw_medium = True
            continue
        if grammar is not None:
            verdict = version_before(grammar, firmware, affected_before)
            if verdict is True:
                matches.append(entry)
                saw_high = True
            elif verdict is None:
                not_compared += 1
        elif fw_tuple is None:
            not_compared += 1
        elif _in_range(fw_tuple, affected_before):
            matches.append(entry)
            saw_high = True
        # else: firmware outside the range -> that entry does not match.

    confidence = "high" if saw_high else ("medium" if saw_medium else None)
    matches.sort(key=lambda m: _SEVERITY_ORDER.get(m["severity"], len(_SEVERITY_ORDER)))

    return CveMatchResult(
        matches=matches,
        confidence=confidence,
        attempted=True,
        not_compared=not_compared,
    )


# ---------------------------------------------------------------------------
# status_report() — mirrors compliance.status_report()'s print-table shape
# ---------------------------------------------------------------------------


def _status_rows() -> list[dict]:
    """One row per catalog entry for ``status_report`` and ``quirk cve status``.

    Phase 259 D-06: ``affected_before`` is null for a multi-branch entry and
    ``affected_branches`` lists every branch; a single-range entry reports
    ``[{"branch": None, "fixed": affected_before}]``.
    """
    rows = []
    for (vendor, model), entries in CVE_TABLE.items():
        for entry in entries:
            branches = entry.get("affected_branches")
            if branches:
                affected_before = None
                branch_rows = [
                    {"branch": b.get("branch"), "fixed": b.get("fixed")}
                    for b in branches
                ]
            else:
                affected_before = entry["affected_before"]
                branch_rows = [{"branch": None, "fixed": affected_before}]
            rows.append(
                {
                    "vendor": vendor,
                    "model": model,
                    "cve_id": entry["cve_id"],
                    "severity": entry["severity"],
                    "affected_before": affected_before,
                    "affected_branches": branch_rows,
                    "source_url": entry["source_url"],
                }
            )
    return rows


def print_entry_table(rows: Optional[list[dict]] = None) -> None:
    """Print the per-entry table, one line per affected branch (D-06).

    Shared by ``status_report("text")`` and ``quirk cve status`` text output
    so the two cannot drift.
    """
    if rows is None:
        rows = _status_rows()
    print(f"{'Vendor':<20} {'Model':<22} {'CVE ID':<18} {'Severity':<10} "
          f"{'Branch':<8} {'Affected Before':<22} Source URL")
    print("-" * 133)
    for row in rows:
        for branch_row in row["affected_branches"]:
            branch = branch_row["branch"] or "-"
            print(
                f"{row['vendor']:<20} {row['model']:<22} {row['cve_id']:<18} "
                f"{row['severity']:<10} {branch:<8} "
                f"{_fixed_text(branch_row):<22} {row['source_url']}"
            )


def _fixed_text(branch_row: dict) -> str:
    """The text table's "Affected Before" cell (259 review IN-02). ``fixed``
    None means opposite things: on a named branch, no fixed release (every
    release on it is affected); on the single-range row, a vendor+model-only
    entry with no version bound. Neither prints as a bare ``None``."""
    fixed = branch_row.get("fixed")
    if fixed is not None:
        return str(fixed)
    if branch_row.get("branch") is not None:
        return "no fix (all affected)"
    return "vendor match"


def status_report(
    fmt: str = "text", today: Optional[datetime.date] = None
) -> None:
    """Prints ``CVE_TABLE_META`` version/last_verified/verdict plus a
    per-entry (vendor, model, cve_id, severity, affected_before,
    affected_branches, source_url) table. Used by ``quirk cve status`` (D-10,
    wired in Plan 02).

    Phase 259 D-06: every JSON row keeps ``affected_before`` (null for a
    multi-branch entry) and adds ``affected_branches``; a single-range entry
    reports ``[{"branch": null, "fixed": affected_before}]``. The text table
    prints one row per branch.

    The verdict is judged against ``today`` (default: the real clock). Phase
    253 HWSURF-03: ``quirk cve status`` passes the date it resolved from
    ``QUIRK_CI_STALENESS_OVERRIDE_DATE`` so the printed verdict and the exit
    code come from one date.
    """
    verdict = "STALE" if is_cve_table_stale(today) else "FRESH"
    rows = _status_rows()

    if fmt == "json":
        import json as _json

        print(
            _json.dumps(
                {
                    "source": CVE_TABLE_META["source"],
                    "last_verified": CVE_TABLE_META["last_verified"],
                    "verdict": verdict,
                    "entries": rows,
                },
                indent=2,
                sort_keys=True,
            )
        )
        return

    print(f"Source: {CVE_TABLE_META['source']}")
    print(f"Last Verified: {CVE_TABLE_META['last_verified']}")
    print(f"Verdict: {verdict}")
    print()
    print_entry_table(rows)


__all__ = [
    "STALENESS_THRESHOLD_DAYS",
    "CVE_TABLE_META",
    "CVE_TABLE",
    "CveMatchResult",
    "is_cve_table_stale",
    "nvd_url",
    "parse_firmware",
    "NETWORK_OS_FAMILIES",
    "extract_os_version",
    "ParsedVersion",
    "parse_version",
    "version_before",
    "firmware_for_correlation",
    "os_family_for_correlation",
    "correlate_device",
    "print_entry_table",
    "status_report",
]
