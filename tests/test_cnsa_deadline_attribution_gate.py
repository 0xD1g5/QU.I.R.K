"""Phase 253 D-12 / A-03 (HWSURF-04): no shipped surface attributes a deadline to CNSA 2.0.

QU.I.R.K. does not ship CNSA 2.0 dates. ``quirk/scanner/pqc_deadlines.py`` records why:
NSA's primary source returns HTTP 403 to non-browser agents and secondary sources must not
be laundered into apparent facts. The 2030 / 2033 years on the hardware advisory are
QU.I.R.K.'s own planning windows (``quirk.scanner.hardware_tier.TIER_PLANNING_WINDOW``),
and before Phase 253 four hand-kept copies of them were labelled as CNSA 2.0 deadlines.

This gate scans every shipped file under ``quirk/`` and ``src/dashboard/src/``, enumerated
at run time (never a hand-written file list), and fails on:

- R1: a line pairing CNSA with the year 2030 or 2033;
- R2: the phrase "CNSA 2.0 deadline" unless directly negated ("not CNSA 2.0 deadline",
  "not NSA CNSA 2.0 deadline");
- R3: the identifier ``cnsa_deadline`` / ``_CNSA_DEADLINE`` / ``CNSA_DEADLINE`` (any case,
  letter/digit boundaries, because ``\\b`` cannot see the edge between ``_`` and ``C``);
- R4: the removed column header "CNSA 2.0 Timeline" (any case or separator), which carries
  no year and no "deadline" and so passes R1-R3 (253-REVIEW IN-05).

The self-tests below pin each rule against the strings it was written for, and against the
known-good CNSA lines it must not flag.
"""
from __future__ import annotations

import pathlib
import re
from typing import Iterable, Iterator

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
SCAN_ROOTS = (
    PROJECT_ROOT / "quirk",
    PROJECT_ROOT / "src" / "dashboard" / "src",
)
SCAN_SUFFIXES = frozenset(
    {".py", ".j2", ".html", ".ts", ".tsx", ".json", ".yaml", ".yml", ".md", ".txt", ".csv", ".css"}
)
_STATIC_DIR = PROJECT_ROOT / "quirk" / "dashboard" / "static"

RULES: tuple[tuple[str, "re.Pattern[str]"], ...] = (
    (
        "R1 CNSA paired with 2030/2033 on one line",
        re.compile(r"cnsa[^\n]*\b20(30|33)\b|\b20(30|33)\b[^\n]*cnsa", re.IGNORECASE),
    ),
    # R2 reconciles D-11 with D-12: D-11 mandates the disclaimer "... not NSA CNSA 2.0
    # deadlines." on the HTML/DOCX note and in hardware_tier.py. An unexempted R2 would flag
    # both disclaimers and make the gate fail by construction, so a directly negated phrase
    # ("not CNSA 2.0 deadline", "not NSA CNSA 2.0 deadline") is exempt while any affirmative
    # attribution ("Replace by 2030 (CNSA 2.0 deadline)", "is a CNSA 2.0 deadline") is flagged.
    (
        "R2 affirmative 'CNSA 2.0 deadline'",
        re.compile(r"(?<!not )(?<!not NSA )cnsa[\s_-]*2\.?0[\s_-]*deadline", re.IGNORECASE),
    ),
    (
        "R3 cnsa_deadline identifier",
        re.compile(r"(?<![a-z0-9])_?cnsa_?deadline(?![a-z0-9])", re.IGNORECASE),
    ),
    (
        "R4 'CNSA 2.0 Timeline' header",
        re.compile(r"cnsa[\s_-]*2[._]?0[\s_-]*timeline", re.IGNORECASE),
    ),
)


def cnsa_deadline_violations(lines: Iterable[tuple[str, int, str]]) -> list[str]:
    """Return ``"path:line: <rule>"`` for every (path, lineno, text) that breaks a rule."""
    out: list[str] = []
    for path, lineno, text in lines:
        for name, pattern in RULES:
            if pattern.search(text):
                out.append(f"{path}:{lineno}: {name}")
    return out


def _is_excluded(path: pathlib.Path) -> bool:
    parts = path.parts
    if "__pycache__" in parts or "__tests__" in parts or "__fixtures__" in parts:
        return True
    if ".test." in path.name:
        return True
    try:
        path.relative_to(_STATIC_DIR)
        return True
    except ValueError:
        return False


def _iter_shipped_files() -> Iterator[pathlib.Path]:
    for root in SCAN_ROOTS:
        for path in sorted(root.rglob("*")):
            if path.is_file() and path.suffix in SCAN_SUFFIXES and not _is_excluded(path):
                yield path


def _one(text: str) -> list[str]:
    return cnsa_deadline_violations([("sample", 1, text)])


# ---------------------------------------------------------------------------
# Live leg: the shipped tree is clean.
# ---------------------------------------------------------------------------


def test_no_cnsa_deadline_attribution_in_shipped_source() -> None:
    files = list(_iter_shipped_files())
    lines: list[tuple[str, int, str]] = []
    for path in files:
        rel = path.relative_to(PROJECT_ROOT).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        for lineno, line in enumerate(text.splitlines(), start=1):
            lines.append((rel, lineno, line))
    assert len(files) > 0, "CNSA gate scanned no files: scan roots or suffixes drifted"
    assert any(p.suffix == ".py" for p in files), "CNSA gate scanned no .py file"
    assert any(p.suffix == ".tsx" for p in files), "CNSA gate scanned no .tsx file"
    violations = cnsa_deadline_violations(lines)
    assert not violations, (
        "Shipped source attributes a deadline to CNSA 2.0. QU.I.R.K. ships no CNSA 2.0 "
        "dates (see quirk/scanner/pqc_deadlines.py); the tier years are QU.I.R.K. planning "
        "windows held in quirk.scanner.hardware_tier.TIER_PLANNING_WINDOW.\n"
        + "\n".join(violations)
    )


# ---------------------------------------------------------------------------
# Self-tests: each rule flags the strings it was written for.
# ---------------------------------------------------------------------------


def test_gate_flags_old_html_tier_string() -> None:
    hits = _one('        "Tier 1":   "Replace by 2030 (CNSA 2.0 deadline)",')
    assert any(h.endswith(RULES[0][0]) for h in hits)
    assert any(h.endswith(RULES[1][0]) for h in hits)


def test_gate_flags_affirmative_cnsa_deadline() -> None:
    assert _one("This is a CNSA 2.0 deadline")
    assert _one("This is a CNSA 2.0 deadline")[0].endswith(RULES[1][0])


def test_gate_flags_cnsa_deadline_dict_key() -> None:
    hits = _one('                        "cnsa_deadline":      {')
    assert hits and hits[0].endswith(RULES[2][0])


def test_gate_flags_scan_py_constant() -> None:
    assert _one("_CNSA_DEADLINE = {")
    assert _one('            remediation = _CNSA_DEADLINE.get(tier, "Review device PQC roadmap")')


def test_gate_flags_html_local_constant() -> None:
    assert _one("    CNSA_DEADLINE = {")
    assert _one('        cnsa = _html.escape(CNSA_DEADLINE.get(tier, ""))')


def test_gate_flags_cnsa_with_year_on_one_line() -> None:
    hits = _one("CNSA 2.0 Timeline: 2033")
    assert hits and hits[0].endswith(RULES[0][0])


def test_gate_flags_returning_cnsa_timeline_header() -> None:
    # 253-REVIEW IN-05: the removed column header carried no year and no "deadline", so R1-R3
    # all passed it. R4 catches it in any shipped file, in any spelling.
    for line in (
        "<th>CNSA 2.0 Timeline</th>",
        '        "CNSA 2.0 Timeline",',
        "cnsa_2_0_timeline = col",
        "CNSA-2.0-timeline",
    ):
        hits = _one(line)
        assert any(h.endswith(RULES[3][0]) for h in hits), line


def test_gate_allows_known_good_cnsa_lines() -> None:
    known_good = [
        '    "CNSA2": "CNSA 2.0",',
        "(CNSA 2.0-aligned)",
        "CNSA 2.0 is a DELIBERATE, DOCUMENTED omission, not a silent gap: ``media.defense.gov``",
        "Listed for post-quantum migration planning only. Planning windows are QU.I.R.K. "
        "targets, not NSA CNSA 2.0 deadlines.",
        "# QU.I.R.K.'s own PQC migration planning windows, not NSA CNSA 2.0 deadlines",
    ]
    for line in known_good:
        assert _one(line) == [], line
