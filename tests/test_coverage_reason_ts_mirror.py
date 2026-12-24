"""Phase 238 D-10/D-36: the dashboard's coverage vocabulary mirrors the Python source.

``src/dashboard/src/lib/coverage-reason.ts`` hand-copies
``COVERAGE_SKIP_ADVISORY_CATEGORIES`` from ``quirk/scanner/target_outcome.py``
(the Executive page reads it to label a partial failure Skipped rather than
Partial), and ``ScanCoverageChip.tsx`` keys its colour map by skip reason (an
unknown key silently falls back to the medium colour). Both copies are read
from the TS source at test time and compared with the live Python sets, so a
new category or reason that reaches only one side turns this file red.
Modelled on the NO_TARGET_ANSWERED_DETAIL read in tests/test_scan_coverage_api.py.
"""
from __future__ import annotations

import pathlib
import re

from quirk.models import SCAN_PHASE_SKIP_REASONS
from quirk.scanner.target_outcome import COVERAGE_SKIP_ADVISORY_CATEGORIES

_DASHBOARD_SRC = pathlib.Path(__file__).resolve().parents[1] / "src" / "dashboard" / "src"


def _read(rel: str) -> str:
    return (_DASHBOARD_SRC / rel).read_text(encoding="utf-8")


def test_ts_advisory_categories_mirror_python():
    src = _read("lib/coverage-reason.ts")
    m = re.search(
        r"export const COVERAGE_SKIP_ADVISORY_CATEGORIES: readonly string\[\] = \[(.*?)\]",
        src,
        re.S,
    )
    assert m, "COVERAGE_SKIP_ADVISORY_CATEGORIES not found in coverage-reason.ts"
    ts_categories = re.findall(r'"([a-z_]+)"', m.group(1))
    assert len(ts_categories) == 9  # Phase 247 D-11 added invalid_input; Phase 246 review WR-04 added scanner_error
    assert sorted(ts_categories) == sorted(COVERAGE_SKIP_ADVISORY_CATEGORIES)


def test_chip_colours_every_skip_reason():
    src = _read("components/ScanCoverageChip.tsx")
    m = re.search(
        r"const STATUS_COLOR_CLASS: Record<string, string> = \{(.*?)\n\}",
        src,
        re.S,
    )
    assert m, "STATUS_COLOR_CLASS not found in ScanCoverageChip.tsx"
    keys = re.findall(r'^\s*"?([a-z-]+)"?\s*:', m.group(1), re.M)
    assert len(keys) == 12  # Phase 247 D-11 added invalid-config; "ran" plus the ten skip reasons (246 WR-04: scanner-error)
    assert set(SCAN_PHASE_SKIP_REASONS) <= set(keys)


def test_ts_target_outcome_kinds_mirror_python():
    """238 UI review fix 1: phaseRecordText strips these codes from user-facing
    text, so a kind added only on the Python side would reach a sentence."""
    from quirk.scanner.target_outcome import OUTCOME_KINDS

    src = _read("lib/coverage-reason.ts")
    m = re.search(
        r"export const TARGET_OUTCOME_KINDS: readonly string\[\] = \[(.*?)\]",
        src,
        re.S,
    )
    assert m, "TARGET_OUTCOME_KINDS not found in coverage-reason.ts"
    ts_kinds = re.findall(r'"([a-z_]+)"', m.group(1))
    assert len(ts_kinds) == 8  # Phase 247 D-11 added invalid_config; Phase 246 review WR-04 added scanner_error
    assert sorted(ts_kinds) == sorted(OUTCOME_KINDS)


def test_every_skip_reason_has_plain_wording():
    """Phase 268 D-16: HUMAN_REASON covers every skip reason with words, never a slug."""
    src = _read("lib/coverage-reason.ts")
    m = re.search(
        r"const HUMAN_REASON: Record<string, string> = \{(.*?)\n\}",
        src,
        re.S,
    )
    assert m, "HUMAN_REASON not found in coverage-reason.ts"
    body = "\n".join(
        line for line in m.group(1).splitlines() if not line.strip().startswith("//")
    )
    pairs = re.findall(r'^\s*"?([a-z-]+)"?\s*:\s*"([^"]*)"', body, re.M)
    assert len(pairs) == len(SCAN_PHASE_SKIP_REASONS), pairs
    assert {k for k, _ in pairs} == set(SCAN_PHASE_SKIP_REASONS)
    for key, value in pairs:
        assert value != key, f"{key} renders as its own slug"
        assert not re.search(r"\b[a-z]+-[a-z]+\b", value), f"{key}: slug in {value!r}"
