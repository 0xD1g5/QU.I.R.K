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

CVE_TABLE_META = {
    "last_verified": "2026-12-06",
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
    affected_before: Optional[str],
    published: str,
) -> dict:
    """Per-entry CVE builder (D-06). ``affected_before`` is exclusive
    ("firmware < affected_before" is the affected range) — ``None`` means a
    vendor+model-only match (D-08 'medium' confidence, no version distinction
    is available/needed for this entry)."""
    return {
        "cve_id": cve_id,
        "severity": severity,  # CVSS v3.x baseSeverity: CRITICAL|HIGH|MEDIUM|LOW
        "description": description,
        "affected_before": affected_before,
        "published": published,
        "last_verified": CVE_TABLE_META["last_verified"],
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
# 15.1-21.2); a schema limit, not corrected. Explicit mapping: NVD files
# CVE-2017-16744 under tridium:niagara / tridium:niagara_ax_framework, keyed
# here as ("Johnson Controls", "Facility Explorer") on purpose (see below).
CVE_TABLE: dict = {
    ("Schneider Electric", "M221"): [
        _cve(
            "CVE-2018-7789", "HIGH",
            "Improper exception handling allows unauthorized remote reboot of "
            "Modicon M221 via crafted programming-protocol frames.",
            affected_before="1.6.2.0", published="2018-08-29",
        ),
        _cve(
            "CVE-2018-7821", "HIGH",
            "Cycle-time impact when flooding the M221 Ethernet interface while "
            "the EtherNet/IP adapter is activated (affects SoMachine Basic too).",
            affected_before="1.10.0.0", published="2019-05-22",
        ),
    ],
    ("Cisco", "IOS"): [
        _cve(
            "CVE-2017-12240", "CRITICAL",
            "Buffer overflow in the DHCP relay subsystem allows unauthenticated "
            "remote code execution via crafted DHCPv4 packets (Cisco IOS 12.2-15.6).",
            affected_before="15.7", published="2017-09-29",
        ),
        _cve(
            "CVE-2016-6382", "HIGH",
            "Malformed IPv6 PIM register packet causes unauthenticated remote "
            "device restart / DoS (Cisco IOS 15.2-15.6).",
            affected_before="15.6(3)", published="2016-10-05",
        ),
    ],
    ("Juniper", "Junos"): [
        _cve(
            "CVE-2021-0283", "HIGH",
            "TCP/IP stack buffer overflow triggers SYSTEM_ABNORMAL_SHUTDOWN via "
            "crafted packet sequences targeting the device directly (multi-branch).",
            affected_before="12.3R12-S19", published="2021-07-15",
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

_CISCO_VERSION_RE = re.compile(r"Version\s{1,8}([0-9][0-9A-Za-z.()]{0,40})")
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
_OS_RULES = (
    ("NX-OS", re.compile(r"\bNX-OS\b"), _CISCO_VERSION_RE),
    ("IOS-XR", re.compile(r"\bIOS[ -]XR\b"), _CISCO_VERSION_RE),
    ("IOS-XE", re.compile(r"IOS[ -]?XE"), _CISCO_VERSION_RE),
    (
        "IOS",
        re.compile(
            r"Cisco IOS Software|Internetwork Operating System Software"
            r"|\bIOS \(tm\)"
        ),
        _CISCO_VERSION_RE,
    ),
    ("Junos", re.compile(r"\bJUNOS\b", re.IGNORECASE), _JUNOS_VERSION_RE),
    ("FortiOS", re.compile(r"FortiOS|FortiGate"), _FORTIOS_VERSION_RE),
    ("PAN-OS", re.compile(r"PAN-OS|Palo Alto Networks"), _PANOS_VERSION_RE),
)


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
    for family, detector, version_re in _OS_RULES:
        if not detector.search(capped):
            continue
        version = None
        m = version_re.search(capped)
        if m:
            version = m.group(1).rstrip(",.-") or None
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


def _parse_ios(raw: str, branch: tuple = ()) -> Optional[ParsedVersion]:
    m = _IOS_RE.match(raw)
    if not m:
        return None
    maj, mnr, maint, mletter, train, rebuild, sletter, sdigits = m.groups()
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
        a, b, c, suffix = m.groups()
        numeric = (int(a), int(b), int(c))
        return ParsedVersion(numeric=numeric, branch=("XE",), train=None,
                             key=numeric + (suffix,))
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
    if boundary.train is not None:
        if device.train != boundary.train:
            return None
        return device.key < boundary.key
    if boundary.branch in _IOS_GRAMMAR_BRANCHES and family in ("IOS", "IOS-XE"):
        return device.numeric[:3] < boundary.numeric[:3]
    return device.key < boundary.key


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


def firmware_for_correlation(device) -> Optional[str]:
    """Single home of the firmware-column-selection rule for CVE correlation
    (Phase 155 D-155-03, RESEARCH.md Open Question 1).

    ``HardwareDevice`` has no unified ``firmware`` column — only
    ``modbus_firmware`` and ``bacnet_firmware`` (OT/ICS-specific fields from
    Phase 141). Returns ``device.modbus_firmware`` when set, else
    ``device.bacnet_firmware`` when set, else ``None`` (e.g. SSH/HTTP/SNMP-
    fingerprinted devices carry neither). Uses ``getattr`` with a default so
    it never raises on an object lacking either attribute.

    Vendor-``"Unknown"`` gating remains the CALLER's responsibility — it is
    NOT performed here, matching this module's existing house rule for
    ``correlate_device()`` (D-03/Pitfall 4).

    This consolidates what was previously two duplicated copies of the same
    ``modbus_firmware or bacnet_firmware or None`` expression
    (``quirk/dashboard/api/routes/scan.py`` and ``quirk/reports/writer.py``);
    ``quirk/scanner/hardware_drift.py::cve_delta()`` would have been a third
    copy, so the rule is consolidated here per the Phase 154 WR-02 lesson.
    """
    return (
        getattr(device, "modbus_firmware", None)
        or getattr(device, "bacnet_firmware", None)
        or None
    )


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
    plus, when ``os_family`` is set, ``CVE_TABLE[(vendor, os_family)]``,
    de-duplicated by ``cve_id``. Network-OS entries are reached by the OS
    family the extractor read from device text, never by ``device.model``;
    OT entries (Modbus/BACnet) keep their ``(vendor, model)`` keys.

    Version grammar: ``os_family`` when given, else ``model`` when it is a
    ``NETWORK_OS_FAMILIES`` name, else the legacy OT ``parse_firmware`` +
    ``_in_range`` numeric compare (unchanged).

    Logic (D-02/D-07/D-08, Phase 259 D-04):
    - No candidate entries: attempted=True, matches=[], confidence=None.
    - For each candidate CVE entry:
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
    entries: list = []
    seen: set = set()
    keys = [(vendor, model)]
    if os_family:
        keys.append((vendor, os_family))
    for key in keys:
        for entry in CVE_TABLE.get(key) or ():
            if entry["cve_id"] in seen:
                continue
            seen.add(entry["cve_id"])
            entries.append(entry)
    if not entries:
        return CveMatchResult(matches=[], confidence=None, attempted=True)

    if os_family:
        grammar: Optional[str] = os_family
    elif model in NETWORK_OS_FAMILIES:
        grammar = model
    else:
        grammar = None

    fw_tuple = (
        parse_firmware(firmware) if (grammar is None and firmware) else None
    )

    matches: list = []
    saw_high = False
    saw_medium = False
    not_compared = 0
    for entry in entries:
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


def status_report(
    fmt: str = "text", today: Optional[datetime.date] = None
) -> None:
    """Prints ``CVE_TABLE_META`` version/last_verified/verdict plus a
    per-entry (vendor, model, cve_id, severity, affected_before, source_url)
    table. Used by ``quirk cve status`` (D-10, wired in Plan 02).

    The verdict is judged against ``today`` (default: the real clock). Phase
    253 HWSURF-03: ``quirk cve status`` passes the date it resolved from
    ``QUIRK_CI_STALENESS_OVERRIDE_DATE`` so the printed verdict and the exit
    code come from one date.
    """
    verdict = "STALE" if is_cve_table_stale(today) else "FRESH"

    rows = []
    for (vendor, model), entries in CVE_TABLE.items():
        for entry in entries:
            rows.append(
                {
                    "vendor": vendor,
                    "model": model,
                    "cve_id": entry["cve_id"],
                    "severity": entry["severity"],
                    "affected_before": entry["affected_before"],
                    "source_url": entry["source_url"],
                }
            )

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
    print(f"{'Vendor':<20} {'Model':<22} {'CVE ID':<18} {'Severity':<10} "
          f"{'Affected Before':<18} Source URL")
    print("-" * 120)
    for row in rows:
        print(
            f"{row['vendor']:<20} {row['model']:<22} {row['cve_id']:<18} "
            f"{row['severity']:<10} {str(row['affected_before']):<18} "
            f"{row['source_url']}"
        )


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
    "correlate_device",
    "status_report",
]
