"""Content gate for the hand-composed ``## [5.30.1]`` CHANGELOG section (release 5.30.1).

``release.yml`` publishes this section as the public release body. The date is reset at tag time, so only its
ISO shape is asserted. GHSA ids and internal ids are banned. Reads CHANGELOG.md only; never touches ``.planning/``.
"""
from __future__ import annotations

import re
from pathlib import Path

_CHANGELOG = Path(__file__).resolve().parent.parent / "CHANGELOG.md"
_HEADING = re.compile(r"^## \[5\.30\.1\] - \d{4}-\d{2}-\d{2}$", re.MULTILINE)
_INTERNAL_IDS = re.compile(
    r"999\.|\.planning|\b26\d{4}-|\bD-\d{2}\b|\bCR-0\d\b|\bWR-\d{2}\b|\bP-\d{2}\b|GHSA-"
    r"|\bSCORE-\d{2}\b|\bSENSOR-\d{2}\b"
)


def _text() -> str:
    return _CHANGELOG.read_text(encoding="utf-8")


def _s() -> str:
    text = _text()
    m = re.search(r"^## \[5\.30\.1\][^\n]*\n", text, re.MULTILINE)
    assert m, "CHANGELOG.md has no '## [5.30.1]' section"
    nxt = re.search(r"^## \[", text[m.end():], re.MULTILINE)
    end = m.end() + nxt.start() if nxt else len(text)
    return text[m.end():end]


def test_heading_dated_and_above_5300() -> None:
    text = _text()
    m = _HEADING.search(text)
    assert m, "missing '## [5.30.1] - YYYY-MM-DD' heading"
    old = re.search(r"^## \[5\.30\.0\]", text, re.MULTILINE)
    assert old and m.start() < old.start(), "[5.30.1] must sit above [5.30.0]"


def test_unreleased_stays_empty() -> None:
    """[Unreleased] may carry post-5.30.1 entries, but never the 5.30.1 release notes themselves."""
    text = _text()
    i = text.index("## [Unreleased]") + len("## [Unreleased]")
    nxt = re.search(r"^## \[", text[i:], re.MULTILINE)
    assert nxt, "no release heading after [Unreleased]"
    body = text[i:i + nxt.start()]
    assert "opentelemetry-api" not in body, "5.30.1 release notes must not be repeated under [Unreleased]"


def test_section_names_every_change() -> None:
    s = re.sub(r"\s+", " ", _s()).lower()
    assert "### fixed" in s and "### changed" in s
    for term in ("trends", "scanner_error", "skipped", "canonical database", "error-only", "protocol data",
                 "upgrade", "1.1.0", "2.3.0"):
        assert term in s, f"5.30.1 section must mention {term!r}"


def test_no_internal_or_advisory_ids() -> None:
    hits = _INTERNAL_IDS.findall(_s())
    assert not hits, f"internal or advisory ids leaked into release notes: {hits}"
