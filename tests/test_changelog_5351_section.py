"""Content gate for the hand-written ``## [5.35.1]`` CHANGELOG section.

``release.yml`` publishes this section as the public release body, so it must tell an AD CS user what to do and must
carry no internal or advisory ids. Reads CHANGELOG.md only.
"""
from __future__ import annotations

import re
from pathlib import Path

from tests.test_changelog_5350_section import _INTERNAL_IDS

_TEXT = (Path(__file__).resolve().parent.parent / "CHANGELOG.md").read_text(encoding="utf-8")


def _s() -> str:
    m = re.search(r"^## \[5\.35\.1\] - \d{4}-\d{2}-\d{2}\n(.*?)(?=^## \[)", _TEXT, re.MULTILINE | re.DOTALL)
    assert m, "missing '## [5.35.1] - YYYY-MM-DD' section"
    return m.group(1)


def test_section_sits_between_unreleased_and_5350() -> None:
    _s()
    assert (_TEXT.index("## [Unreleased]") < _TEXT.index("## [5.35.1]") < _TEXT.index("## [5.35.0]"))


def test_section_tells_the_user_what_to_do() -> None:
    s = re.sub(r"\s+", " ", _s()).lower()
    for term in (
        "then change that password", "now refused", "the score can go up", "not an improvement",
        "connectors.adcs_ca_file", "security.allow_insecure_adcs_password", "usercertificate;binary",
    ):
        assert term in s, f"5.35.1 section must mention {term!r}"


def test_no_internal_or_advisory_ids() -> None:
    assert not _INTERNAL_IDS.findall(_s()) and not re.search(r"\bLDAP-\d{2}\b", _s())
