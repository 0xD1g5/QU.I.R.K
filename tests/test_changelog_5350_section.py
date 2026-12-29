"""Content gate for the hand-written ``## [5.35.0]`` CHANGELOG section (release 5.35.0).

``release.yml`` publishes this section as the public release body. The date is reset at tag time, so only its
ISO shape is asserted. Advisory ids, internal ids, UAT case ids, requirement ids and phase numbers are banned.
Reads CHANGELOG.md only and does not touch ``.planning/``.
"""
from __future__ import annotations

import re
from pathlib import Path

_CHANGELOG = Path(__file__).resolve().parent.parent / "CHANGELOG.md"
_HEADING = re.compile(r"^## \[5\.35\.0\] - \d{4}-\d{2}-\d{2}$", re.MULTILINE)
_INTERNAL_IDS = re.compile(
    r"999\.|\.planning|\b26\d{4}-|\bD-\d{2}\b|\bCR-0\d\b|\bWR-\d{2}\b|\bP-\d{2}\b|GHSA-"
    r"|\bSCORE-\d{2}\b|\bSENSOR-\d{2}\b|\bUAT-\d|\bLAB-\d{2}\b|\bREL-\d{2}\b|\bPhase \d{3}\b"
    r"|\bHWCVE-\d{2}\b|\bSECG-\d{2}\b|\bSNMP-\d{2}\b|\bCAL-\d{2}\b|\blp-0\d\b"
    r"|\bHWSCOPE-\d{2}\b|\bCBOMTRUTH-\d{2}\b|\bDETECT-\d{2}\b|\bCITRUTH-\d{2}\b"
    r"|\b(?:NOTIFY|EXPORT|COMPARE|COVTRUTH|DASH|QRAMM|STORY|A11Y|TICKET|SIEM|OTICS|FIND|XSURF|CLOSE|DOCS|ADCS|DNSSEC|KERB|FUZZ|SPEC)-\d{2}\b"
)
# Phrases that only the 5.35.0 notes carry; none may reappear under [Unreleased].
_ONLY_5350 = (
    "API spec declares a plaintext HTTP server",
    "quantum_risk_class",
    "agility_openapi_plaintext_ratio",
)
# The scoring version is matched as a whole token, not a substring of "4.30" or "v5.4.3".
_SCORING_43 = re.compile(r"(?<![\d.])4\.3(?!\.?\d)")
_TERMS = (
    "not comparable with 4.2", "in both directions", "(84 to 68)", "(75 to 61)", "from 71 to 73", "from 73 to 75",
    "api operations without authentication", "not computed", "broker default ports", "rsa-pss", "base path",
    "ad cs checks not completed", "dnssec checks not completed", "ds mismatch", "real realm", "incomplete",
    "protocol filter", "not assessed", "sslyze 7", "command-line report", "checked again against their sources",
)


def _text() -> str:
    return _CHANGELOG.read_text(encoding="utf-8")


def _s() -> str:
    text = _text()
    m = re.search(r"^## \[5\.35\.0\][^\n]*\n", text, re.MULTILINE)
    assert m, "CHANGELOG.md has no '## [5.35.0]' section"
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


def test_heading_dated_and_above_5341() -> None:
    text = _text()
    m = _HEADING.search(text)
    assert m, "missing '## [5.35.0] - YYYY-MM-DD' heading"
    old = re.search(r"^## \[5\.34\.1\]", text, re.MULTILINE)
    assert old and m.start() < old.start(), "[5.35.0] must sit above [5.34.1]"
    assert text.index("## [Unreleased]") < m.start(), "[5.35.0] must sit below [Unreleased]"


def test_unreleased_has_no_released_section() -> None:
    assert not re.search(r"^## \[\d", _unreleased(), re.MULTILINE), (
        "[Unreleased] may carry newer entries but not a released section"
    )


def test_unreleased_does_not_repeat_5350() -> None:
    body = _unreleased()
    for phrase in _ONLY_5350:
        assert phrase not in body, f"5.35.0 release notes must not be repeated under [Unreleased]: {phrase!r}"


def test_one_heading_per_kind() -> None:
    kinds = re.findall(r"^### (.+?)\s*$", _s(), re.MULTILINE)
    assert kinds, "5.35.0 section has no '### <Kind>' headings"
    dupes = sorted({k for k in kinds if kinds.count(k) > 1})
    assert not dupes, f"5.35.0 section repeats a kind heading: {dupes}"


def test_section_names_every_change() -> None:
    s = re.sub(r"\s+", " ", _s()).lower()
    for term in _TERMS:
        assert term in s, f"5.35.0 section must mention {term!r}"
    assert _SCORING_43.search(s), "5.35.0 section must name scoring version 4.3"


def test_no_internal_or_advisory_ids() -> None:
    hits = _INTERNAL_IDS.findall(_s())
    assert not hits, f"internal or advisory ids leaked into release notes: {hits}"
