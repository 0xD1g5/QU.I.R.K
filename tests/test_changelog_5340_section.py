"""Content gate for the hand-written ``## [5.34.0]`` CHANGELOG section (release 5.34.0).

``release.yml`` publishes this section as the public release body. The date is reset at tag time, so only its
ISO shape is asserted. Advisory ids, internal ids, UAT case ids, requirement ids and phase numbers are banned.
Reads CHANGELOG.md only and does not touch ``.planning/``.
"""
from __future__ import annotations

import re
from pathlib import Path

_CHANGELOG = Path(__file__).resolve().parent.parent / "CHANGELOG.md"
_HEADING = re.compile(r"^## \[5\.34\.0\] - \d{4}-\d{2}-\d{2}$", re.MULTILINE)
_INTERNAL_IDS = re.compile(
    r"999\.|\.planning|\b26\d{4}-|\bD-\d{2}\b|\bCR-0\d\b|\bWR-\d{2}\b|\bP-\d{2}\b|GHSA-"
    r"|\bSCORE-\d{2}\b|\bSENSOR-\d{2}\b|\bUAT-\d|\bLAB-\d{2}\b|\bREL-\d{2}\b|\bPhase \d{3}\b"
    r"|\bHWCVE-\d{2}\b|\bSECG-\d{2}\b|\bSNMP-\d{2}\b|\bCAL-\d{2}\b|\blp-0\d\b"
    r"|\bHWSCOPE-\d{2}\b|\bCBOMTRUTH-\d{2}\b|\bDETECT-\d{2}\b|\bCITRUTH-\d{2}\b"
    r"|\b(?:NOTIFY|EXPORT|COMPARE|COVTRUTH|DASH|QRAMM|STORY|A11Y|TICKET|SIEM|OTICS|FIND|XSURF|CLOSE|DOCS)-\d{2}\b"
)
# Phrases that only the 5.34.0 notes carry; none may reappear under [Unreleased].
_ONLY_5340 = (
    "JWT algorithm confusion: server accepted a forged HS256 token",
    "QRK-DASHBOARD-016",
    "finding_key",
)
# The scoring version is matched as a whole token, not a substring of "4.20" or "v5.4.2".
_SCORING_42 = re.compile(r"(?<![\d.])4\.2(?!\.?\d)")
_TERMS = (
    "not comparable", "from 74 to 30", "from 74 to 61", "allow_internal", "scan_run_id", "finding_key",
    "storyline", "ticket fingerprint", "exits 0 when every ticket", "provisional", "raw json", "below basic",
    "docs/cli-reference.md", "422", "checked again against their sources", "400 or 422",
)


def _text() -> str:
    return _CHANGELOG.read_text(encoding="utf-8")


def _s() -> str:
    text = _text()
    m = re.search(r"^## \[5\.34\.0\][^\n]*\n", text, re.MULTILINE)
    assert m, "CHANGELOG.md has no '## [5.34.0]' section"
    nxt = re.search(r"^## \[", text[m.end():], re.MULTILINE)
    end = m.end() + nxt.start() if nxt else len(text)
    return text[m.end():end]


def _unreleased() -> str:
    text = _text()
    start = text.find("## [Unreleased]")
    assert start != -1, "CHANGELOG.md has no '## [Unreleased]' heading"
    i = start + len("## [Unreleased]")
    nxt = re.search(r"^## \[", text[i:], re.MULTILINE)
    assert nxt, "no release heading after [Unreleased]"
    return text[i:i + nxt.start()]


def test_heading_dated_and_above_5330() -> None:
    text = _text()
    m = _HEADING.search(text)
    assert m, "missing '## [5.34.0] - YYYY-MM-DD' heading"
    old = re.search(r"^## \[5\.33\.0\]", text, re.MULTILINE)
    assert old and m.start() < old.start(), "[5.34.0] must sit above [5.33.0]"
    assert text.index("## [Unreleased]") < m.start(), "[5.34.0] must sit below [Unreleased]"


def test_unreleased_has_no_released_section() -> None:
    assert not re.search(r"^## \[\d", _unreleased(), re.MULTILINE), (
        "[Unreleased] may carry newer entries but not a released section"
    )


def test_unreleased_does_not_repeat_5340() -> None:
    body = _unreleased()
    for phrase in _ONLY_5340:
        assert phrase not in body, f"5.34.0 release notes must not be repeated under [Unreleased]: {phrase!r}"


def test_one_heading_per_kind() -> None:
    kinds = re.findall(r"^### (.+?)\s*$", _s(), re.MULTILINE)
    assert kinds, "5.34.0 section has no '### <Kind>' headings"
    dupes = sorted({k for k in kinds if kinds.count(k) > 1})
    assert not dupes, f"5.34.0 section repeats a kind heading: {dupes}"


def test_section_names_every_change() -> None:
    s = re.sub(r"\s+", " ", _s()).lower()
    for term in _TERMS:
        assert term in s, f"5.34.0 section must mention {term!r}"
    assert _SCORING_42.search(s), "5.34.0 section must name scoring version 4.2"


def test_no_internal_or_advisory_ids() -> None:
    hits = _INTERNAL_IDS.findall(_s())
    assert not hits, f"internal or advisory ids leaked into release notes: {hits}"
