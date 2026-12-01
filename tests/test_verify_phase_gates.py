"""Phase 151-01/151-02 ARTIFACT-01..04: Unit + integration tests for the
phase-completion artifact gate.

151-01 exercises `check_phase_close`, `check_destructive_archive`, and their
loaders/helpers from `scripts/verify_phase_gates.py` directly with literal
and real-fixture inputs — no subprocess, no network, no live git repo.
151-02 adds `_extract_phase_close_trigger()` / `main()` CLI-glue tests (with
an injectable `git_runner` seam so no real git subprocess is needed for
those) plus a `hook_integration` suite that drives a real disposable temp
git repo end-to-end through the installed `.githooks/pre-commit` hook.
`scripts/` is not an importable package, so the module is loaded via
`importlib.util.spec_from_file_location`.
"""
from __future__ import annotations

import importlib.util
import os
import pathlib
import shutil
import subprocess

import pytest

from tests.cli_helpers import run_fork_safe

# run_fork_safe requires argv[0] to contain a path separator (a bare "git"
# looked up via PATH defeats CPython's posix_spawn eligibility on this
# build -- see tests/cli_helpers.py::run_fork_safe's docstring, discovered
# in 166-05's full-suite proof run). Resolve once at import time.
_GIT = shutil.which("git")
assert _GIT is not None, "git not found on PATH -- required for hook-integration tests"

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT_PATH = REPO_ROOT / "scripts" / "verify_phase_gates.py"

# docs/UAT-SERIES.md IS git-tracked, so it can be read from disk directly.
REAL_UAT_SERIES_PATH = REPO_ROOT / "docs" / "UAT-SERIES.md"

# .planning/ is entirely gitignored (see .gitignore: "PUBREPO-PLANNING-EXCL —
# internal planning artifacts excluded from public repo"), so it is not
# guaranteed to be present or complete in any given checkout/worktree (see
# project memory "Public-repo GSD gotchas"). The two fixtures below are
# embedded verbatim (copied from the real files on 2026-08-13) instead of
# read from disk at test time, per this plan's Interfaces block instruction
# to reuse real content rather than hand-inventing a synthetic shape.

# Verbatim copy of
# .planning/milestones/v5.11-phases/147-backlog-drain-lifecycle-ledger-tail/147-VALIDATION.md
REAL_147_VALIDATION_TEXT = """---
phase: 147
slug: backlog-drain-lifecycle-ledger-tail
status: approved
nyquist_compliant: true
wave_0_complete: true
created: 2026-08-10
updated: 2026-08-11
---

# Phase 147 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest (existing project standard) |
| **Config file** | `pytest.ini` / `pyproject.toml` addopts (existing — deselects `@slow` by default per project memory) |
| **Quick run command** | `pytest tests/test_run_scan_otics_ssh_gate.py -x` (DRAIN-01); new BACnet-vendor test file (DRAIN-02) |
| **Full suite command** | `python -m pytest` |
| **Estimated runtime** | ~120 seconds (existing suite size) |

---

## Sampling Rate

- **After every task commit:** Run targeted `pytest` for the touched module (DRAIN-01/02 only; DRAIN-03/04 are doc-only, no automated command)
- **After every plan wave:** Run `python -m pytest` full suite (catches any regression from DRAIN-01's `run_scan.py` restructure — this file is heavily depended-upon)
- **Before `/gsd:verify-work`:** Full suite must be green, plus `python -m compileall` per CLAUDE.md
- **Max feedback latency:** ~120 seconds

---

## Per-Task Verification Map

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 147-01-* | 01 | 1 | DRAIN-01 | — | Resume path with ssh-checkpointed-complete still fingerprints OT-only hosts | unit | `pytest tests/test_run_scan_otics_ssh_gate.py -x` (extended with Group C) | ✅ exists | ✅ green |
| 147-02-* | 02 | 1 | DRAIN-02 | — | BACnet vendor ID 5 resolves to "Johnson Controls" and correlates to the existing CVE entry | unit | `pytest tests/test_bacnet_vendor_resolution.py -x` | ✅ exists | ✅ green |
| 147-03-* | 03 | 1 | DRAIN-03 | T-WR-02 / T-CD-03 | Ledger has zero undecided/stale rows; WR-02 fixed, CD-03 accept-risk documented | manual (doc review) | N/A — markdown correctness, not code | N/A | ✅ green |
| 147-04-* | 04 | 1 | DRAIN-04 | — | STATE.md Deferred Items ledger re-triaged, Authenticode item folded in | manual (doc review) | N/A — markdown correctness, not code | N/A | ✅ green |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

**Post-execution result (2026-08-11, v5.11 milestone-audit closeout):**
`pytest -q tests/test_run_scan_otics_ssh_gate.py tests/test_bacnet_vendor_resolution.py` →
**27 passed**. Both manual doc-review rows were independently confirmed by `147-VERIFICATION.md`
(status `passed`, 4/4 must-haves, criteria 3 and 4) against the live ledger files, including
`git cat-file -e` confirmation of all eight cited commit SHAs.

---

## Wave 0 Requirements

- [x] `tests/test_run_scan_otics_ssh_gate.py` — extended with Group C (resume-path OT-supplemental coverage), covers DRAIN-01
- [x] New test file `tests/test_bacnet_vendor_resolution.py` — no existing test covered BACnet vendor-ID→name resolution, covers DRAIN-02
- Framework install: none — pytest already present

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Audit ledger rows flipped to `[x] closed` with correct commit citations | DRAIN-03 | Markdown ledger correctness is not code-verifiable; requires human/agent cross-read against `git log -S` citations | Read `.planning/audit-2026-05-27/AUDIT-TASKS.md` after the plan's edits; confirm each of the 12 named rows has either `[x] closed` + commit SHA, or an explicit fresh fix-or-accept-risk call (WR-02, CD-03) |
| WR-02 CORS fix actually closes the origin/port mismatch | DRAIN-03 | Behavioral fix in `quirk/config.py::get_cors_origins` / `quirk/dashboard/api/app.py`; correctness verified by reading the diff against the documented mismatch, not a new automated CORS test (out of phase scope per drain-phase framing) | Read the diff; confirm default origins now include port; optionally curl-test if a local server is easy to stand up |
| STATE.md Deferred Items table re-triaged with accurate current status per row | DRAIN-04 | Ledger status of items like "Windows Authenticode production cert" is an external-state fact only the user can confirm | Read updated STATE.md table; confirm each row is either resolved with evidence, or re-confirmed blocked with a stated reason; Authenticode item explicitly flagged as awaiting user confirmation |

---

## Validation Sign-Off

- [x] All tasks have `<automated>` verify or Wave 0 dependencies
- [x] Sampling continuity: no 3 consecutive tasks without automated verify — DRAIN-03/04 are doc-only by design and are covered by the Manual-Only Verifications table below, both confirmed in `147-VERIFICATION.md`
- [x] Wave 0 covers all MISSING references — both test files now exist and are green
- [x] No watch-mode flags
- [x] Feedback latency < 120s — measured 6.7s for the combined targeted run
- [x] `nyquist_compliant: true` set in frontmatter

**Approval:** approved 2026-08-11 (retroactive closeout — this file was written pre-execution and
never updated when the phase completed; the v5.11 milestone audit flagged it as the milestone's
only `nyquist_compliant: false` phase. Closed by re-running both automated commands live and
cross-checking the two manual rows against `147-VERIFICATION.md`. No code changes were required.)
"""

# Verbatim frontmatter block from
# .planning/phases/150-test-suite-green-baseline-ci-gate/150-01-PLAN.md
REAL_150_01_PLAN_TEXT = """---
phase: 150-test-suite-green-baseline-ci-gate
plan: 01
type: execute
wave: 1
depends_on: []
files_modified:
  - quirk/scanner/kerberos_scanner.py
  - tests/test_identity_scanner_hardening.py
  - tests/skip_registry.py
  - docs/test-triage-149.md
autonomous: true
requirements: [SUITE-02]
---

# Phase 150 Plan 01
"""


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "verify_phase_gates", SCRIPT_PATH
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def vpg():
    return _load_module()


# ---------------------------------------------------------------------------
# ARTIFACT-01: VERIFICATION.md presence
# ---------------------------------------------------------------------------


def test_check_phase_close_blocks_when_verification_missing(vpg):
    blocked, reasons, _summary = vpg.check_phase_close(
        phase_num="999",
        verification_exists=False,
        validation_frontmatter={"nyquist_compliant": True},
        validation_body_text="",
        plan_files_modified=[],
        uat_series_text="",
    )
    assert blocked is True
    assert any("VERIFICATION.md" in r for r in reasons)


def test_check_phase_close_does_not_block_artifact01_when_verification_exists(vpg):
    blocked, reasons, _summary = vpg.check_phase_close(
        phase_num="999",
        verification_exists=True,
        validation_frontmatter={"nyquist_compliant": True},
        validation_body_text="",
        plan_files_modified=[],
        uat_series_text="",
    )
    assert blocked is False
    assert reasons == []


# ---------------------------------------------------------------------------
# ARTIFACT-02: is_validation_stale()
# ---------------------------------------------------------------------------


def test_is_validation_stale_true_on_nyquist_false(vpg):
    stale, reasons = vpg.is_validation_stale(
        {"nyquist_compliant": False}, "no pending rows here"
    )
    assert stale is True
    assert reasons


def test_is_validation_stale_true_on_genuine_pending_table_row(vpg):
    body = (
        "| Task ID | Plan | Status |\n"
        "|---------|------|--------|\n"
        "| 999-01-* | 01 | ⬜ pending |\n"
    )
    stale, reasons = vpg.is_validation_stale({"nyquist_compliant": True}, body)
    assert stale is True
    assert reasons


def test_is_validation_stale_false_on_real_147_validation_content(vpg):
    """Pitfall 4: the legend line contains the pending glyph even in a
    fully-green file — must NOT false-positive."""
    parts = REAL_147_VALIDATION_TEXT.split("---", 2)
    import yaml

    frontmatter = yaml.safe_load(parts[1])
    body = parts[2]
    assert "⬜ pending" in body  # sanity: the legend line IS present
    stale, reasons = vpg.is_validation_stale(frontmatter, body)
    assert stale is False
    assert reasons == []


def test_is_validation_stale_true_when_frontmatter_none(vpg):
    stale, reasons = vpg.is_validation_stale(None, "irrelevant body")
    assert stale is True
    assert reasons


# ---------------------------------------------------------------------------
# ARTIFACT-03: user_facing_plan_match() / uat_series_has_entry()
# ---------------------------------------------------------------------------


def test_user_facing_plan_match_true_for_dashboard_cli_and_new_scanner_paths(vpg):
    assert vpg.user_facing_plan_match(["src/dashboard/src/App.tsx"]) is True
    assert vpg.user_facing_plan_match(["quirk/cli/run_scan.py"]) is True
    assert vpg.user_facing_plan_match(["quirk/scanner/new_thing.py"]) is True


def test_user_facing_plan_match_false_for_internal_only_paths(vpg):
    assert (
        vpg.user_facing_plan_match(
            ["tests/test_foo.py", "scripts/bar.py", ".github/workflows/ci.yml"]
        )
        is False
    )


def test_uat_series_has_entry_true_for_real_series_150(vpg):
    text = REAL_UAT_SERIES_PATH.read_text(encoding="utf-8")
    assert vpg.uat_series_has_entry(text, "150") is True


def test_uat_series_has_entry_false_for_nonexistent_phase(vpg):
    text = REAL_UAT_SERIES_PATH.read_text(encoding="utf-8")
    assert vpg.uat_series_has_entry(text, "999999") is False


def test_uat_series_has_entry_true_for_decimal_phase_184_1(vpg):
    """Regression: decimal (gap-closure) phases were unmatchable.

    The matcher's series-number pattern was `\\d+:`, which consumed "184" from
    `## Series 184.1:` and then required a colon where a dot stood. Every X.Y
    phase therefore failed this gate no matter how correctly its Series heading
    was written — surfaced at Phase 184.1's close, when the gate blocked a
    commit against a heading that was present and well-formed.

    Reads the REAL corpus rather than a fixture so the test cannot pass against
    a synthetic heading while the shipped document still fails.
    """
    text = REAL_UAT_SERIES_PATH.read_text(encoding="utf-8")
    assert vpg.uat_series_has_entry(text, "184.1") is True


def test_uat_series_has_entry_does_not_confuse_decimal_with_integer_phase(vpg):
    """A `## Series 184.1: ... (Phase 184.1 ...)` heading must NOT satisfy a
    query for integer phase "184". Widening the series-number pattern to allow
    a decimal must not also widen which PHASE a heading answers for, or a
    gap-closure series would silently discharge its parent phase's gate."""
    text = "## Series 184.1: Coverage Metric Correctness (Phase 184.1 — v5.19)\n"
    assert vpg.uat_series_has_entry(text, "184.1") is True
    assert vpg.uat_series_has_entry(text, "184") is False


# ---------------------------------------------------------------------------
# load_phase_plan_files_modified()
# ---------------------------------------------------------------------------


def test_load_phase_plan_files_modified_parses_real_150_01_plan_verbatim(
    vpg, tmp_path
):
    phase_dir = tmp_path / "150-test-suite-green-baseline-ci-gate"
    phase_dir.mkdir()
    (phase_dir / "150-01-PLAN.md").write_text(
        REAL_150_01_PLAN_TEXT, encoding="utf-8"
    )

    result = vpg.load_phase_plan_files_modified(phase_dir)

    assert result == [
        [
            "quirk/scanner/kerberos_scanner.py",
            "tests/test_identity_scanner_hardening.py",
            "tests/skip_registry.py",
            "docs/test-triage-149.md",
        ]
    ]


def test_load_phase_plan_files_modified_multiple_plan_files_preserve_grouping(
    vpg, tmp_path
):
    phase_dir = tmp_path / "X-fixture-phase"
    phase_dir.mkdir()
    (phase_dir / "X-01-PLAN.md").write_text(
        "---\n"
        "phase: X\n"
        "plan: 01\n"
        "files_modified:\n"
        "  - quirk/foo.py\n"
        "---\n\n# Plan 1\n",
        encoding="utf-8",
    )
    (phase_dir / "X-02-PLAN.md").write_text(
        "---\n"
        "phase: X\n"
        "plan: 02\n"
        "files_modified:\n"
        "  - quirk/bar.py\n"
        "  - tests/test_bar.py\n"
        "---\n\n# Plan 2\n",
        encoding="utf-8",
    )

    result = vpg.load_phase_plan_files_modified(phase_dir)

    assert result == [
        ["quirk/foo.py"],
        ["quirk/bar.py", "tests/test_bar.py"],
    ]


def test_load_phase_plan_files_modified_empty_for_no_plan_files_or_missing_dir(
    vpg, tmp_path
):
    empty_dir = tmp_path / "empty-phase-dir"
    empty_dir.mkdir()
    assert vpg.load_phase_plan_files_modified(empty_dir) == []

    nonexistent = tmp_path / "does-not-exist"
    assert vpg.load_phase_plan_files_modified(nonexistent) == []


# ---------------------------------------------------------------------------
# check_phase_close() end-to-end with real loader output (ARTIFACT-03)
# ---------------------------------------------------------------------------


def test_check_phase_close_blocks_on_uat_series_using_real_loader_output(
    vpg, tmp_path
):
    phase_dir = tmp_path / "150-test-suite-green-baseline-ci-gate"
    phase_dir.mkdir()
    (phase_dir / "150-01-PLAN.md").write_text(
        REAL_150_01_PLAN_TEXT, encoding="utf-8"
    )

    plan_files_modified = vpg.load_phase_plan_files_modified(phase_dir)
    assert any(vpg.user_facing_plan_match(f) for f in plan_files_modified)

    blocked, reasons, _summary = vpg.check_phase_close(
        phase_num="150",
        verification_exists=True,
        validation_frontmatter={"nyquist_compliant": True},
        validation_body_text="",
        plan_files_modified=plan_files_modified,
        uat_series_text="no matching heading in this text at all",
    )
    assert blocked is True
    assert any("UAT-SERIES.md" in r for r in reasons)


def test_check_phase_close_artifact03_blocks_on_user_facing_no_entry_else_clean(vpg):
    blocked, reasons, _summary = vpg.check_phase_close(
        phase_num="999",
        verification_exists=True,
        validation_frontmatter={"nyquist_compliant": True},
        validation_body_text="",
        plan_files_modified=[["quirk/cli/run_scan.py"]],
        uat_series_text="no matching heading",
    )
    assert blocked is True
    assert any("UAT-SERIES.md" in r for r in reasons)

    blocked2, reasons2, _summary2 = vpg.check_phase_close(
        phase_num="999",
        verification_exists=True,
        validation_frontmatter={"nyquist_compliant": True},
        validation_body_text="",
        plan_files_modified=[["tests/test_foo.py"], ["scripts/bar.py"]],
        uat_series_text="no matching heading",
    )
    assert blocked2 is False
    assert reasons2 == []


def test_check_phase_close_clean_when_everything_green(vpg):
    blocked, reasons, summary = vpg.check_phase_close(
        phase_num="150",
        verification_exists=True,
        validation_frontmatter={"nyquist_compliant": True},
        validation_body_text="| Task | Status |\n|------|--------|\n| 1 | ✅ green |\n",
        plan_files_modified=[["quirk/cli/run_scan.py"]],
        uat_series_text="## Series 150: Test Suite Green Baseline + CI Gate (Phase 150 — v5.12)",
    )
    assert blocked is False
    assert reasons == []
    assert "Phase 150" in summary


# ---------------------------------------------------------------------------
# ARTIFACT-04: check_destructive_archive() and its loaders
# ---------------------------------------------------------------------------


def test_check_destructive_archive_blocks_on_archive_manifest_incident_shape(vpg):
    # Synthetic phase number (999) — NOT the real Phase 144, which is the one
    # accepted historical gap in _ACCEPTED_HISTORICAL_ARCHIVE_GAPS and must
    # NOT block (see the dedicated exception test below). This test proves
    # the general "unarchived incident" shape still blocks for any phase
    # that is not on that explicit, narrow allowlist.
    phase_map_rows = [("999", "v5.11")]
    disk_phase_dirs = {"145-liveness-pre-pass"}  # 999 absent
    archived_dirs_by_milestone = {"v5.11": set()}  # never archived

    blocked, reasons, _summary = vpg.check_destructive_archive(
        phase_map_rows, disk_phase_dirs, archived_dirs_by_milestone
    )
    assert blocked is True
    assert any("999" in r for r in reasons)


def test_check_destructive_archive_exempts_accepted_historical_phase_144(vpg):
    # Phase 144's directory was deleted with no archive by the exact
    # incident this gate exists to prevent (ARCHIVE-MANIFEST.md); D-06 in
    # 151-CONTEXT.md explicitly rejects backfilling it. Without this
    # exception, every future commit would be blocked forever once the hook
    # is installed, since Phase 144 can never gain a directory. Real repo
    # shape: reproduces .planning/STATE.md's actual v5.11 Phase Map row.
    phase_map_rows = [("144", "v5.11"), ("145", "v5.11")]
    disk_phase_dirs = set()
    archived_dirs_by_milestone = {"v5.11": {"145-liveness-pre-pass"}}

    blocked, reasons, _summary = vpg.check_destructive_archive(
        phase_map_rows, disk_phase_dirs, archived_dirs_by_milestone
    )
    assert blocked is False
    assert reasons == []


def test_check_destructive_archive_exception_is_milestone_scoped(vpg):
    # The exception is keyed on (phase_num, milestone_tag), not phase_num
    # alone — a hypothetical future "phase 144" reused under a different
    # milestone tag must still block normally.
    phase_map_rows = [("144", "v9.9")]
    disk_phase_dirs = set()
    archived_dirs_by_milestone = {"v9.9": set()}

    blocked, reasons, _summary = vpg.check_destructive_archive(
        phase_map_rows, disk_phase_dirs, archived_dirs_by_milestone
    )
    assert blocked is True
    assert any("144" in r for r in reasons)


def test_check_destructive_archive_does_not_block_when_properly_archived(vpg):
    phase_map_rows = [("144", "v5.11")]
    disk_phase_dirs = set()
    archived_dirs_by_milestone = {
        "v5.11": {"144-chunked-discovery-core"}
    }

    blocked, reasons, _summary = vpg.check_destructive_archive(
        phase_map_rows, disk_phase_dirs, archived_dirs_by_milestone
    )
    assert blocked is False
    assert reasons == []


def test_check_destructive_archive_does_not_block_when_still_live_on_disk(vpg):
    phase_map_rows = [("151", "v5.12")]
    disk_phase_dirs = {"151-phase-completion-artifact-gates"}
    archived_dirs_by_milestone = {}

    blocked, reasons, _summary = vpg.check_destructive_archive(
        phase_map_rows, disk_phase_dirs, archived_dirs_by_milestone
    )
    assert blocked is False
    assert reasons == []


def test_disk_phase_dirs_under_excludes_empty_directories(vpg, tmp_path):
    phases_root = tmp_path / "phases"
    phases_root.mkdir()
    populated = phases_root / "144-chunked-discovery-core"
    populated.mkdir()
    (populated / "144-01-PLAN.md").write_text("content", encoding="utf-8")
    empty = phases_root / "145-liveness-pre-pass"
    empty.mkdir()

    result = vpg.disk_phase_dirs_under(phases_root)
    assert result == {"144-chunked-discovery-core"}


def test_parse_state_phase_maps_extracts_rows_attributed_to_section(vpg):
    state_text = (
        "## v5.12 Phase Map\n"
        "\n"
        "| Phase | Name | Requirements | Gate | Status |\n"
        "|-------|------|--------------|------|--------|\n"
        "| 150 | Test Suite Green Baseline | SUITE-02 | None | Complete (2026-08-13) |\n"
        "| 151 | Phase-Completion Artifact Gates | ARTIFACT-01 | None | Not started |\n"
        "\n"
        "## v5.11 Phase Map (SHIPPED 2026-08-11)\n"
        "\n"
        "| Phase | Name | Requirements | Gate | Status |\n"
        "|-------|------|--------------|------|--------|\n"
        "| 144 | Chunked Discovery Core | DISC-01 | None | Complete (2026-08-10) |\n"
    )
    result = vpg.parse_state_phase_maps(state_text)

    assert ("150", "v5.12", "Complete (2026-08-13)") in result
    assert ("151", "v5.12", "Not started") in result
    assert ("144", "v5.11", "Complete (2026-08-10)") in result


def test_parse_state_phase_maps_includes_decimal_subphase_rows(vpg):
    """WR-03: `isdigit()` silently dropped decimal sub-phase rows (e.g.
    `64.1`, the codebase's own `64.1-audit-residual-blockers` precedent);
    the filter must accept `\\d+(?:\\.\\d+)?` like the trigger regex does."""
    state_text = (
        "## v5.11 Phase Map\n"
        "\n"
        "| Phase | Name | Requirements | Gate | Status |\n"
        "|-------|------|--------------|------|--------|\n"
        "| 64.1 | Audit Residual Blockers | — | None | Complete (2026-08-11) |\n"
    )
    result = vpg.parse_state_phase_maps(state_text)
    assert ("64.1", "v5.11", "Complete (2026-08-11)") in result


def test_check_destructive_archive_untracked_file_deletion_case(vpg, tmp_path):
    """Pitfall 1: the mechanism must be git-tracking-independent — a plain
    filesystem write + plain filesystem delete, no `git add`/`git rm`
    involved, must still be detected via before/after snapshot diff.

    Uses a synthetic phase number (999), not the real Phase 144 — 144 is the
    one accepted historical gap in _ACCEPTED_HISTORICAL_ARCHIVE_GAPS and
    must NOT block (see test_check_destructive_archive_exempts_accepted_
    historical_phase_144); this test proves the general mechanism for any
    phase not on that narrow allowlist."""
    phases_root = tmp_path / "phases"
    phases_root.mkdir()
    phase_dir = phases_root / "999-chunked-discovery-core"
    phase_dir.mkdir()
    (phase_dir / "999-01-PLAN.md").write_text("plain content", encoding="utf-8")

    before = vpg.disk_phase_dirs_under(phases_root)
    assert "999-chunked-discovery-core" in before

    # Simulate phases.clear: a plain filesystem delete, never git-tracked.
    (phase_dir / "999-01-PLAN.md").unlink()

    after = vpg.disk_phase_dirs_under(phases_root)
    assert "999-chunked-discovery-core" not in after

    phase_map_rows = [("999", "v5.11")]
    blocked, reasons, _summary = vpg.check_destructive_archive(
        phase_map_rows, after, {"v5.11": set()}
    )
    assert blocked is True
    assert any("999" in r for r in reasons)


# ---------------------------------------------------------------------------
# 151-02: _extract_phase_close_triggers()
# ---------------------------------------------------------------------------


def test_extract_phase_close_triggers_matches_real_b09c9bc_hunk(vpg):
    """Real diff hunk shape from `git show b09c9bc -- .planning/ROADMAP.md`
    (Phase 150's actual close commit) — Pattern 5."""
    diff_text = (
        "diff --git a/.planning/ROADMAP.md b/.planning/ROADMAP.md\n"
        "--- a/.planning/ROADMAP.md\n"
        "+++ b/.planning/ROADMAP.md\n"
        "@@ -64,7 +64,7 @@\n"
        "-- [ ] **Phase 150: Test Suite Green Baseline + CI Gate** — `pytest -q` green on a clean\n"
        "+- [x] **Phase 150: Test Suite Green Baseline + CI Gate** — `pytest -q` green on a clean\n"
        "       environment, held by a CI gate that fails the build on any new failure\n"
    )
    assert vpg._extract_phase_close_triggers(diff_text) == ["150"]


def test_extract_phase_close_triggers_empty_for_unrelated_roadmap_edit(vpg):
    diff_text = (
        "diff --git a/.planning/ROADMAP.md b/.planning/ROADMAP.md\n"
        "--- a/.planning/ROADMAP.md\n"
        "+++ b/.planning/ROADMAP.md\n"
        "@@ -10,3 +10,3 @@\n"
        "-Some wording tweak.\n"
        "+Some improved wording tweak.\n"
    )
    assert vpg._extract_phase_close_triggers(diff_text) == []


def test_extract_phase_close_triggers_handles_decimal_subphase_number(vpg):
    """Open Question 2: sub-phase closes (e.g. 64.1) must also trigger."""
    diff_text = "+- [x] **Phase 64.1: Audit Residual Blockers** — done\n"
    assert vpg._extract_phase_close_triggers(diff_text) == ["64.1"]


def test_extract_phase_close_triggers_returns_all_matches_for_multi_phase_close(vpg):
    """WR-01: a commit that flips more than one Phase checkbox to complete
    (e.g. a batch/squashed milestone-closeout commit) must return every
    matched phase number, not just the first."""
    diff_text = (
        "+- [x] **Phase 150: Test Suite Green Baseline + CI Gate** — done\n"
        "+- [x] **Phase 151: Phase-Completion Artifact Gates** — done\n"
    )
    assert vpg._extract_phase_close_triggers(diff_text) == ["150", "151"]


# ---------------------------------------------------------------------------
# 151-02: _extract_state_phase_close_triggers() (WR-02: STATE.md-only trigger)
# ---------------------------------------------------------------------------


def test_extract_state_phase_close_triggers_matches_added_complete_row(vpg):
    diff_text = "+| 999 | Fixture Phase | DISC-01 | None | Complete (2026-08-13) |\n"
    assert vpg._extract_state_phase_close_triggers(diff_text) == ["999"]


def test_extract_state_phase_close_triggers_ignores_non_complete_rows(vpg):
    diff_text = "+| 999 | Fixture Phase | DISC-01 | None | In progress |\n"
    assert vpg._extract_state_phase_close_triggers(diff_text) == []


def test_extract_state_phase_close_triggers_handles_decimal_subphase(vpg):
    diff_text = "+| 64.1 | Audit Residual Blockers | — | None | Complete (2026-08-11) |\n"
    assert vpg._extract_state_phase_close_triggers(diff_text) == ["64.1"]


def test_extract_state_phase_close_triggers_deduplicates_repeated_phase(vpg):
    diff_text = (
        "+| 999 | Fixture Phase | DISC-01 | None | Complete (2026-08-13) |\n"
        "+| 999 | Fixture Phase | DISC-01 | None | Complete (2026-08-13, verified) |\n"
    )
    assert vpg._extract_state_phase_close_triggers(diff_text) == ["999"]


# ---------------------------------------------------------------------------
# 151-02: main() CLI glue
# ---------------------------------------------------------------------------


def _fake_git_result(returncode: int, stdout: str = "", stderr: str = ""):
    return subprocess.CompletedProcess(
        args=["git"], returncode=returncode, stdout=stdout, stderr=stderr
    )


def test_main_returns_0_when_no_trigger_and_destructive_archive_clean(vpg, tmp_path):
    (tmp_path / ".planning").mkdir()
    exit_code = vpg.main(
        repo_root=tmp_path,
        git_runner=lambda: _fake_git_result(0, stdout="no trigger in this diff\n"),
    )
    assert exit_code == 0


def test_main_returns_1_when_trigger_fires_and_verification_missing(vpg, tmp_path):
    planning = tmp_path / ".planning"
    phase_dir = planning / "phases" / "999-fixture-phase"
    phase_dir.mkdir(parents=True)
    # Deliberately no 999-VERIFICATION.md written (ARTIFACT-01 violation).
    (planning / "STATE.md").write_text("", encoding="utf-8")
    diff_text = "+- [x] **Phase 999: Fixture Phase** — done\n"

    exit_code = vpg.main(
        repo_root=tmp_path,
        git_runner=lambda: _fake_git_result(0, stdout=diff_text),
    )
    assert exit_code == 1


def test_main_returns_1_when_validation_stale_with_verification_present(vpg, tmp_path):
    planning = tmp_path / ".planning"
    phase_dir = planning / "phases" / "999-fixture-phase"
    phase_dir.mkdir(parents=True)
    (phase_dir / "999-VERIFICATION.md").write_text("verified", encoding="utf-8")
    (phase_dir / "999-VALIDATION.md").write_text(
        "---\nphase: 999\nnyquist_compliant: false\n---\n\nbody\n", encoding="utf-8"
    )
    (planning / "STATE.md").write_text("", encoding="utf-8")
    diff_text = "+- [x] **Phase 999: Fixture Phase** — done\n"

    exit_code = vpg.main(
        repo_root=tmp_path,
        git_runner=lambda: _fake_git_result(0, stdout=diff_text),
    )
    assert exit_code == 1


def test_main_returns_1_when_uat_series_missing_via_real_loader_output(vpg, tmp_path):
    """Assembly-level proof: main() wires load_phase_plan_files_modified()'s
    real output into check_phase_close(), not an empty list/placeholder."""
    planning = tmp_path / ".planning"
    phase_dir = planning / "phases" / "150-fixture-phase"
    phase_dir.mkdir(parents=True)
    (phase_dir / "150-VERIFICATION.md").write_text("verified", encoding="utf-8")
    (phase_dir / "150-VALIDATION.md").write_text(
        "---\nphase: 150\nnyquist_compliant: true\n---\n\nbody\n", encoding="utf-8"
    )
    (phase_dir / "150-01-PLAN.md").write_text(
        REAL_150_01_PLAN_TEXT, encoding="utf-8"
    )
    (planning / "STATE.md").write_text("", encoding="utf-8")
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "UAT-SERIES.md").write_text(
        "no matching heading in this fixture at all", encoding="utf-8"
    )
    diff_text = "+- [x] **Phase 150: Fixture Phase** — done\n"

    exit_code = vpg.main(
        repo_root=tmp_path,
        git_runner=lambda: _fake_git_result(0, stdout=diff_text),
    )
    assert exit_code == 1


def test_main_returns_1_when_commit_closes_multiple_phases_and_second_is_missing_verification(
    vpg, tmp_path
):
    """WR-01: a commit that closes two phases in the same ROADMAP.md diff
    must run ARTIFACT-01/02/03 checks for BOTH phases, not just the first.
    Phase 998 is fully clean; phase 999 (the SECOND match) is deliberately
    missing VERIFICATION.md -- if only the first match were checked, this
    would wrongly return 0."""
    planning = tmp_path / ".planning"
    phase_998_dir = planning / "phases" / "998-fixture-phase"
    phase_998_dir.mkdir(parents=True)
    (phase_998_dir / "998-VERIFICATION.md").write_text("verified", encoding="utf-8")
    (phase_998_dir / "998-VALIDATION.md").write_text(
        "---\nphase: 998\nnyquist_compliant: true\n---\n\nbody\n", encoding="utf-8"
    )
    phase_999_dir = planning / "phases" / "999-fixture-phase"
    phase_999_dir.mkdir(parents=True)
    # Deliberately no 999-VERIFICATION.md (ARTIFACT-01 violation).
    (planning / "STATE.md").write_text("", encoding="utf-8")
    diff_text = (
        "+- [x] **Phase 998: Fixture Phase One** — done\n"
        "+- [x] **Phase 999: Fixture Phase Two** — done\n"
    )

    exit_code = vpg.main(
        repo_root=tmp_path,
        git_runner=lambda: _fake_git_result(0, stdout=diff_text),
    )
    assert exit_code == 1


def test_main_returns_1_on_state_md_only_status_flip_to_complete(vpg, tmp_path):
    """WR-02: a commit that updates ONLY STATE.md's phase-map Status cell to
    Complete (no matching ROADMAP.md checkbox flip in the same commit) must
    still fire ARTIFACT-01/02/03 for that phase -- matching D-03/Pattern 5's
    dual-source trigger design. Phase 999 is deliberately missing
    VERIFICATION.md, so if the STATE.md-only trigger never fired (bug),
    main() would wrongly return 0."""
    planning = tmp_path / ".planning"
    phase_dir = planning / "phases" / "999-fixture-phase"
    phase_dir.mkdir(parents=True)
    # Deliberately no 999-VERIFICATION.md (ARTIFACT-01 violation).
    (planning / "STATE.md").write_text("", encoding="utf-8")
    diff_text = (
        "diff --git a/.planning/STATE.md b/.planning/STATE.md\n"
        "--- a/.planning/STATE.md\n"
        "+++ b/.planning/STATE.md\n"
        "@@ -1,3 +1,3 @@\n"
        "-| 999 | Fixture Phase | DISC-01 | None | In progress |\n"
        "+| 999 | Fixture Phase | DISC-01 | None | Complete (2026-08-13) |\n"
    )

    exit_code = vpg.main(
        repo_root=tmp_path,
        git_runner=lambda: _fake_git_result(0, stdout=diff_text),
    )
    assert exit_code == 1


def test_main_returns_1_when_no_trigger_but_destructive_archive_incident(vpg, tmp_path):
    # Synthetic phase number (999) -- not the real Phase 144, which is the
    # one accepted historical gap in _ACCEPTED_HISTORICAL_ARCHIVE_GAPS and
    # must NOT block. See test_check_destructive_archive_exempts_accepted_
    # historical_phase_144 for that dedicated case.
    planning = tmp_path / ".planning"
    planning.mkdir()
    (planning / "STATE.md").write_text(_STATE_WITH_COMPLETE_999, encoding="utf-8")
    # 244-02 (D-05): an EMPTY .planning/phases/ dir -- the ARCHIVE-MANIFEST.md
    # incident left the directory behind with its phase dirs gone. An ABSENT
    # phases/ dir is a public clone, which the check now skips (see
    # test_main_skips_archive_check_when_phases_dir_absent).
    (planning / "phases").mkdir()
    # No .planning/phases/999-*/ dir and no .planning/milestones/v5.11-phases/999-*/
    # archive -- reproduces the ARCHIVE-MANIFEST.md incident shape.
    exit_code = vpg.main(
        repo_root=tmp_path,
        git_runner=lambda: _fake_git_result(0, stdout="no trigger in this diff\n"),
    )
    assert exit_code == 1


_STATE_WITH_COMPLETE_999 = (
    "## v5.11 Phase Map\n\n"
    "| Phase | Name | Requirements | Gate | Status |\n"
    "|-------|------|--------------|------|--------|\n"
    "| 999 | Chunked Discovery Core | DISC-01 | None | Complete (2026-08-10) |\n"
)


def test_main_skips_archive_check_when_phases_dir_absent(vpg, tmp_path, capsys):
    """244-02 PKG-03 (D-05): a public clone has no .planning/phases/ (it is
    gitignored) but does have the tracked STATE.md with real Complete rows.
    ARTIFACT-04 must be a no-op there, with one stderr line saying so."""
    planning = tmp_path / ".planning"
    planning.mkdir()
    (planning / "STATE.md").write_text(_STATE_WITH_COMPLETE_999, encoding="utf-8")
    assert not (planning / "phases").exists()

    exit_code = vpg.main(
        repo_root=tmp_path,
        git_runner=lambda: _fake_git_result(0, stdout="no trigger in this diff\n"),
    )

    captured = capsys.readouterr()
    assert exit_code == 0, captured.err
    skipped = [
        line for line in captured.err.splitlines() if "ARTIFACT-04 skipped" in line
    ]
    assert len(skipped) == 1, captured.err


def test_main_archive_check_strict_when_maintainer_clone_lost_phases_dir(vpg, tmp_path, capsys):
    """244-REVIEW WR-05: an absent phases/ dir is NOT always a public clone.
    A maintainer clone whose phases/ was moved or deleted wholesale is the most
    destructive form of the ARCHIVE-MANIFEST.md incident. The maintainer clone
    still has its untracked GSD config (.planning/config.json), which a public
    clone never does, so the check must stay strict and block."""
    planning = tmp_path / ".planning"
    planning.mkdir()
    (planning / "STATE.md").write_text(_STATE_WITH_COMPLETE_999, encoding="utf-8")
    (planning / "config.json").write_text("{}\n", encoding="utf-8")
    assert not (planning / "phases").exists()

    exit_code = vpg.main(
        repo_root=tmp_path,
        git_runner=lambda: _fake_git_result(0, stdout="no trigger in this diff\n"),
    )

    captured = capsys.readouterr()
    assert exit_code == 1, captured.err
    assert "ARTIFACT-04 skipped" not in captured.err


def test_main_archive_check_still_skips_public_clone_without_maintainer_marker(
    vpg, tmp_path, capsys
):
    """WR-05 companion: a public clone carries the tracked STATE.md and
    milestones/ but never config.json, so it still skips."""
    planning = tmp_path / ".planning"
    planning.mkdir()
    (planning / "STATE.md").write_text(_STATE_WITH_COMPLETE_999, encoding="utf-8")
    (planning / "milestones").mkdir()
    (planning / "LEDGER.md").write_text("# ledger\n", encoding="utf-8")

    exit_code = vpg.main(
        repo_root=tmp_path,
        git_runner=lambda: _fake_git_result(0, stdout="no trigger in this diff\n"),
    )

    captured = capsys.readouterr()
    assert exit_code == 0, captured.err
    assert "ARTIFACT-04 skipped" in captured.err


def test_main_archive_check_strict_when_phases_dir_empty(vpg, tmp_path):
    """244-02 (T-244-05): only an ABSENT phases/ dir skips. An empty one is
    the incident shape and must still block."""
    planning = tmp_path / ".planning"
    planning.mkdir()
    (planning / "STATE.md").write_text(_STATE_WITH_COMPLETE_999, encoding="utf-8")
    (planning / "phases").mkdir()

    exit_code = vpg.main(
        repo_root=tmp_path,
        git_runner=lambda: _fake_git_result(0, stdout="no trigger in this diff\n"),
    )
    assert exit_code == 1


def test_main_returns_2_and_writes_stderr_when_git_subprocess_fails(
    vpg, tmp_path, capsys
):
    exit_code = vpg.main(
        repo_root=tmp_path,
        git_runner=lambda: _fake_git_result(
            1, stdout="", stderr="fatal: not a git repository"
        ),
    )
    assert exit_code == 2
    captured = capsys.readouterr()
    assert "not a git repository" in captured.err
    assert "not a git repository" not in captured.out


# ---------------------------------------------------------------------------
# 151-02: hook_integration -- real end-to-end proof against a temp git repo
# ---------------------------------------------------------------------------

HOOK_PATH = REPO_ROOT / ".githooks" / "pre-commit"


def test_hook_integration_pre_commit_file_exists_executable_and_references_script():
    assert HOOK_PATH.exists(), f"{HOOK_PATH} does not exist"
    mode = HOOK_PATH.stat().st_mode
    assert mode & 0o111, f"{HOOK_PATH} is not executable"
    content = HOOK_PATH.read_text(encoding="utf-8")
    assert "verify_phase_gates.py" in content


def _init_fixture_repo(repo_dir: pathlib.Path) -> None:
    """Build a disposable git repo with its own copy of
    scripts/verify_phase_gates.py and .githooks/pre-commit, so the hook's
    `git rev-parse --show-toplevel` resolution and the script's own
    REPO_ROOT (computed from `__file__`) both correctly resolve to
    `repo_dir`, not the real QUIRK checkout."""
    run_fork_safe([_GIT, "-C", str(repo_dir), "init", "-q"], check=True)
    run_fork_safe(
        [_GIT, "-C", str(repo_dir), "config", "user.email",
         "hook-integration-test@example.invalid"],
        check=True,
    )
    run_fork_safe(
        [_GIT, "-C", str(repo_dir), "config", "user.name", "hook-integration-test"],
        check=True,
    )

    (repo_dir / "scripts").mkdir(parents=True)
    shutil.copy(
        REPO_ROOT / "scripts" / "verify_phase_gates.py",
        repo_dir / "scripts" / "verify_phase_gates.py",
    )
    # 220-05 ARTIFACT-05: verify_phase_gates.py loads job_gating from its
    # sibling branch_ci_state.py (single source of required-ness).
    shutil.copy(
        REPO_ROOT / "scripts" / "branch_ci_state.py",
        repo_dir / "scripts" / "branch_ci_state.py",
    )

    hooks_dir = repo_dir / ".githooks"
    hooks_dir.mkdir(parents=True)
    shutil.copy(HOOK_PATH, hooks_dir / "pre-commit")
    (hooks_dir / "pre-commit").chmod(0o755)

    run_fork_safe(
        [_GIT, "-C", str(repo_dir), "config", "core.hooksPath", ".githooks"],
        check=True,
    )

    planning = repo_dir / ".planning"
    planning.mkdir()
    (planning / "STATE.md").write_text("", encoding="utf-8")
    # Unchecked box: the initial-commit diff adds `+- [ ] **Phase 999...`
    # (space, not `x`) -- must NOT trigger the phase-close path.
    (planning / "ROADMAP.md").write_text(
        "# Roadmap\n\n- [ ] **Phase 999: Fixture Phase** — placeholder\n",
        encoding="utf-8",
    )
    docs_dir = repo_dir / "docs"
    docs_dir.mkdir()
    (docs_dir / "UAT-SERIES.md").write_text("no series yet\n", encoding="utf-8")


def _commit(repo_dir: pathlib.Path, message: str) -> subprocess.CompletedProcess:
    run_fork_safe([_GIT, "-C", str(repo_dir), "add", "-A"], check=True)
    return run_fork_safe(
        [_GIT, "-C", str(repo_dir), "commit", "-m", message],
        check=False,
    )


def test_hook_integration_green_path_commit_succeeds(tmp_path):
    repo_dir = tmp_path / "hook-green-repo"
    repo_dir.mkdir()
    _init_fixture_repo(repo_dir)

    result = _commit(repo_dir, "chore: initial fixture commit")

    assert result.returncode == 0, (
        f"expected a clean commit to succeed, got stderr: {result.stderr}"
    )


def test_hook_integration_red_path_commit_rejected_on_missing_verification(tmp_path):
    repo_dir = tmp_path / "hook-red-repo"
    repo_dir.mkdir()
    _init_fixture_repo(repo_dir)

    # Baseline commit (unchecked Phase 999 box -- no trigger, no violation).
    baseline = _commit(repo_dir, "chore: initial fixture commit")
    assert baseline.returncode == 0, baseline.stderr

    # Flip Phase 999's checkbox to complete -- fires the phase-close trigger.
    # The fixture phase directory deliberately has no 999-VERIFICATION.md.
    phase_dir = repo_dir / ".planning" / "phases" / "999-fixture-phase"
    phase_dir.mkdir(parents=True)
    (phase_dir / "999-01-PLAN.md").write_text(
        "---\nphase: 999\nplan: 01\nfiles_modified:\n  - tests/test_fixture.py\n---\n\n# Plan\n",
        encoding="utf-8",
    )
    (repo_dir / ".planning" / "ROADMAP.md").write_text(
        "# Roadmap\n\n- [x] **Phase 999: Fixture Phase** — placeholder\n",
        encoding="utf-8",
    )

    result = _commit(repo_dir, "docs: mark Phase 999 complete")

    assert result.returncode != 0, (
        "expected the commit to be rejected when VERIFICATION.md is missing"
    )
    assert "VERIFICATION.md" in result.stderr


# ---------------------------------------------------------------------------
# 244-02: PKG-03 -- a commit succeeds in a fresh public clone
# ---------------------------------------------------------------------------


def _pyyaml_shim_env(tmp_path: pathlib.Path) -> dict[str, str]:
    """An env whose PYTHONPATH starts with a shadow dir holding a `yaml.py`
    that raises, so PyYAML is unimportable for the hook's python."""
    shadow = tmp_path / "no-pyyaml"
    shadow.mkdir(exist_ok=True)
    (shadow / "yaml.py").write_text(
        'raise ModuleNotFoundError("No module named \'yaml\'")\n',
        encoding="utf-8",
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(shadow), env.get("PYTHONPATH", "")) if part
    )
    return env


def _fresh_public_clone(tmp_path: pathlib.Path) -> pathlib.Path:
    """A real `git clone` of this repository, with the working-tree hook
    files copied over it (a clone holds committed HEAD only, D-05a)."""
    clone = tmp_path / "public-clone"
    run_fork_safe(
        [_GIT, "clone", "-q", str(REPO_ROOT), str(clone)], check=True, timeout=120
    )
    for rel in (
        ("scripts", "verify_phase_gates.py"),
        ("scripts", "branch_ci_state.py"),
        (".githooks", "pre-commit"),
    ):
        shutil.copy(REPO_ROOT.joinpath(*rel), clone.joinpath(*rel))
    (clone / ".githooks" / "pre-commit").chmod(0o755)

    # What a public clone lacks, and what it still has.
    assert not (clone / ".planning" / "phases").exists()
    assert not (clone / "CLAUDE.md").exists()
    assert (clone / ".planning" / "STATE.md").exists()

    for key, value in (
        ("user.email", "fresh-clone-test@example.invalid"),
        ("user.name", "fresh-clone-test"),
        ("core.hooksPath", ".githooks"),
    ):
        run_fork_safe([_GIT, "-C", str(clone), "config", key, value], check=True)
    return clone


def _head(repo_dir: pathlib.Path) -> str:
    return run_fork_safe(
        [_GIT, "-C", str(repo_dir), "rev-parse", "HEAD"], check=True
    ).stdout.strip()


def _commit_readme_edit(
    clone: pathlib.Path, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess:
    readme = clone / "README.md"
    with readme.open("a", encoding="utf-8") as handle:
        handle.write("\n")
    run_fork_safe([_GIT, "-C", str(clone), "add", "README.md"], check=True)
    return run_fork_safe(
        [_GIT, "-C", str(clone), "commit", "-q", "-m", "unrelated"],
        env=env,
        check=False,
        timeout=120,
    )


def test_commit_succeeds_in_fresh_public_clone(tmp_path):
    clone = _fresh_public_clone(tmp_path)
    before = _head(clone)

    result = _commit_readme_edit(clone)

    assert result.returncode == 0, (
        f"a fresh public clone could not commit; stderr:\n{result.stderr}"
    )
    assert _head(clone) != before


def test_commit_succeeds_in_fresh_clone_without_pyyaml(tmp_path):
    clone = _fresh_public_clone(tmp_path)
    before = _head(clone)

    result = _commit_readme_edit(clone, env=_pyyaml_shim_env(tmp_path))

    assert result.returncode == 0, (
        f"a fresh clone without PyYAML could not commit; stderr:\n{result.stderr}"
    )
    assert "Traceback" not in result.stderr
    assert _head(clone) != before


def test_phase_close_without_pyyaml_is_blocked_with_one_line(tmp_path):
    repo_dir = tmp_path / "hook-no-pyyaml-repo"
    repo_dir.mkdir()
    _init_fixture_repo(repo_dir)
    baseline = _commit(repo_dir, "chore: initial fixture commit")
    assert baseline.returncode == 0, baseline.stderr

    phase_dir = repo_dir / ".planning" / "phases" / "999-fixture-phase"
    phase_dir.mkdir(parents=True)
    (phase_dir / "999-01-PLAN.md").write_text(
        "---\nphase: 999\nplan: 01\nfiles_modified:\n  - tests/test_fixture.py\n---\n\n# Plan\n",
        encoding="utf-8",
    )
    (repo_dir / ".planning" / "ROADMAP.md").write_text(
        "# Roadmap\n\n- [x] **Phase 999: Fixture Phase** — placeholder\n",
        encoding="utf-8",
    )
    run_fork_safe([_GIT, "-C", str(repo_dir), "add", "-A"], check=True)
    result = run_fork_safe(
        [_GIT, "-C", str(repo_dir), "commit", "-m", "docs: mark Phase 999 complete"],
        env=_pyyaml_shim_env(tmp_path),
        check=False,
    )

    assert result.returncode != 0, "a phase close without PyYAML must be blocked"
    assert "Traceback" not in result.stderr, result.stderr
    pyyaml_lines = [
        line
        for line in result.stderr.splitlines()
        if line.startswith("verify_phase_gates:") and "PyYAML" in line
    ]
    assert len(pyyaml_lines) == 1, result.stderr


def test_pre_commit_hook_prefers_repo_venv_python():
    content = HOOK_PATH.read_text(encoding="utf-8")
    assert ".venv/bin/python" in content
    assert "python3" in content
    assert "verify_phase_gates.py" in content


# ---------------------------------------------------------------------------
# 220-05: ARTIFACT-05 (CITRUTH-03 / D-13) -- recorded CI truth at phase close
# ---------------------------------------------------------------------------

BRANCH_CI_STATE_PATH = REPO_ROOT / "scripts" / "branch_ci_state.py"

_HEAD = "a" * 40
_OTHER = "b" * 40
_MAIN_NODES = [
    "tests/test_chaos_lab_idempotency.py::test_profile_re_up_is_idempotent[multihost]",
    "tests/test_chaos_lab_idempotency.py::test_profile_re_up_is_idempotent[storage-s3]",
]


@pytest.fixture(scope="module")
def bcs():
    spec = importlib.util.spec_from_file_location(
        "branch_ci_state_for_vpg_tests", BRANCH_CI_STATE_PATH
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _green_ci_block(head_sha, *, event="workflow_dispatch", bcs_module=None):
    """Schema-complete green `ci:` block built from branch_ci_state's own
    REQUIRED_JOBS so fixtures cannot drift from the constant."""
    module = bcs_module
    if module is None:
        spec = importlib.util.spec_from_file_location(
            "branch_ci_state_for_vpg_helper", BRANCH_CI_STATE_PATH
        )
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
    workflows = []
    for run_id, wf in enumerate(module.REQUIRED_WORKFLOWS, start=1000):
        workflows.append({
            "name": wf,
            "run_id": run_id,
            "head_sha": head_sha,
            "event": event,
            "status": "completed",
            "conclusion": "success",
            "observed": True,
            "jobs": [
                {
                    "name": job,
                    "conclusion": "success",
                    "required": True,
                    "advisory_reason": None,
                    "failing_nodes": [],
                }
                for job in module.REQUIRED_JOBS[wf]
            ],
        })
    return {
        "checked_at": "2026-10-01T00:00:00Z",
        "branch": "phase-999-fixture",
        "head_sha": head_sha,
        "verdict": "green",
        "reasons": [],
        "dispatch_hints": [],
        "workflows": workflows,
        "main": {
            "head_sha": _OTHER,
            "workflows": [
                {"name": "Python CI", "run_id": 1, "conclusion": "failure",
                 "failing_nodes": list(_MAIN_NODES)},
                {"name": "Dashboard Quality", "run_id": 2, "conclusion": "success",
                 "failing_nodes": []},
            ],
        },
    }


def _job(block, workflow, job):
    for wf in block["workflows"]:
        if wf["name"] == workflow:
            for j in wf["jobs"]:
                if j["name"] == job:
                    return j
    raise KeyError((workflow, job))


def _make_linux_red(block, nodes=None):
    job = _job(block, "Python CI", "Linux Full Suite")
    job["conclusion"] = "failure"
    job["failing_nodes"] = list(_MAIN_NODES if nodes is None else nodes)
    block["workflows"][0]["conclusion"] = "failure"
    return block


def _fm(ci=None, *, status="passed", waiver=None):
    fm = {"phase": "999", "status": status}
    if ci is not None:
        fm["ci"] = ci
    if waiver is not None:
        fm["ci_waiver"] = waiver
    return fm


def _joined(reasons):
    return "\n".join(reasons)


def test_check_ci_truth_blocks_when_no_ci_block(vpg):
    reasons = vpg.check_ci_truth("999", _fm(), _HEAD)
    assert reasons
    assert "no `ci:` block" in _joined(reasons)
    assert all(r.startswith("Phase 999: ARTIFACT-05 (CITRUTH-03):") for r in reasons)


def test_check_ci_truth_blocks_when_frontmatter_none(vpg):
    reasons = vpg.check_ci_truth("999", None, _HEAD)
    assert "no `ci:` block" in _joined(reasons)


def test_check_ci_truth_clean_for_green_block_at_head(vpg, bcs):
    assert vpg.check_ci_truth("999", _fm(_green_ci_block(_HEAD, bcs_module=bcs)), _HEAD) == []


def test_check_ci_truth_blocks_stale_head_and_names_both_shas(vpg, bcs):
    reasons = vpg.check_ci_truth("999", _fm(_green_ci_block(_OTHER, bcs_module=bcs)), _HEAD)
    text = _joined(reasons)
    assert reasons
    assert _HEAD in text and _OTHER in text
    assert "re-dispatch" in text and "re-verify" in text


def test_check_ci_truth_blocks_when_current_head_unresolvable(vpg, bcs):
    reasons = vpg.check_ci_truth("999", _fm(_green_ci_block(_HEAD, bcs_module=bcs)), None)
    assert reasons
    assert "HEAD" in _joined(reasons)


def test_check_ci_truth_blocks_unobserved_workflow(vpg, bcs):
    block = _green_ci_block(_HEAD, bcs_module=bcs)
    block["workflows"][1]["observed"] = False
    reasons = vpg.check_ci_truth("999", _fm(block), _HEAD)
    assert "Dashboard Quality" in _joined(reasons)


def test_check_ci_truth_blocks_missing_required_workflow(vpg, bcs):
    block = _green_ci_block(_HEAD, bcs_module=bcs)
    block["workflows"] = [w for w in block["workflows"] if w["name"] != "Dashboard Quality"]
    reasons = vpg.check_ci_truth("999", _fm(block), _HEAD)
    assert "Dashboard Quality" in _joined(reasons)


def test_check_ci_truth_blocks_missing_required_job(vpg, bcs):
    block = _green_ci_block(_HEAD, bcs_module=bcs)
    block["workflows"][1]["jobs"] = [
        j for j in block["workflows"][1]["jobs"] if j["name"] != "Bundle Freshness Gate"
    ]
    reasons = vpg.check_ci_truth("999", _fm(block), _HEAD)
    assert "Bundle Freshness Gate" in _joined(reasons)


def test_check_ci_truth_blocks_workflow_head_sha_mismatch(vpg, bcs):
    block = _green_ci_block(_HEAD, bcs_module=bcs)
    block["workflows"][0]["head_sha"] = _OTHER
    reasons = vpg.check_ci_truth("999", _fm(block), _HEAD)
    assert "Python CI" in _joined(reasons)


@pytest.mark.parametrize("conclusion", ["failure", "skipped", "cancelled", None])
def test_check_ci_truth_blocks_required_job_not_success(vpg, bcs, conclusion):
    block = _green_ci_block(_HEAD, bcs_module=bcs)
    _job(block, "Dashboard Quality", "Axe + Console Gate")["conclusion"] = conclusion
    reasons = vpg.check_ci_truth("999", _fm(block), _HEAD)
    assert "Axe + Console Gate" in _joined(reasons)


def test_check_ci_truth_advisory_job_failure_is_clean(vpg, bcs):
    block = _green_ci_block(_HEAD, bcs_module=bcs)
    block["workflows"][0]["jobs"].append({
        "name": "Windows Packaging Spike", "conclusion": "failure",
        "required": False, "advisory_reason": "continue-on-error", "failing_nodes": [],
    })
    assert vpg.check_ci_truth("999", _fm(block), _HEAD) == []


def test_check_ci_truth_ignores_block_required_false_on_truly_required_job(vpg, bcs):
    """T-220-20: required-ness is re-derived via job_gating, never trusted."""
    block = _green_ci_block(_HEAD, bcs_module=bcs)
    job = _job(block, "Python CI", "Linux Full Suite")
    job["conclusion"] = "failure"
    job["required"] = False
    job["advisory_reason"] = "hand-edited to look advisory"
    block["verdict"] = "green"
    reasons = vpg.check_ci_truth("999", _fm(block), _HEAD)
    assert "Linux Full Suite" in _joined(reasons)


def test_check_ci_truth_unclassified_job_failure_fails_closed(vpg, bcs):
    block = _green_ci_block(_HEAD, bcs_module=bcs)
    block["workflows"][0]["jobs"].append({
        "name": "Some Brand New Job", "conclusion": "failure",
        "required": False, "advisory_reason": None, "failing_nodes": [],
    })
    reasons = vpg.check_ci_truth("999", _fm(block), _HEAD)
    assert "Some Brand New Job" in _joined(reasons)


_WIN_E2E = "Windows Sensor E2E (frozen -> Linux-built console)"


def test_check_ci_truth_windows_e2e_dispatch_failure_blocks(vpg, bcs):
    # Todo 260929's dispatch exception is retired (branch_ci_state.DISPATCH_ADVISORY_JOBS).
    block = _green_ci_block(_HEAD, event="workflow_dispatch", bcs_module=bcs)
    _job(block, "Python CI", _WIN_E2E)["conclusion"] = "failure"
    reasons = vpg.check_ci_truth("999", _fm(block), _HEAD)
    assert _WIN_E2E in _joined(reasons)


def test_check_ci_truth_windows_e2e_pull_request_failure_blocks(vpg, bcs):
    block = _green_ci_block(_HEAD, event="pull_request", bcs_module=bcs)
    _job(block, "Python CI", _WIN_E2E)["conclusion"] = "failure"
    reasons = vpg.check_ci_truth("999", _fm(block), _HEAD)
    assert _WIN_E2E in _joined(reasons)


def test_check_ci_truth_status_passed_over_red_ci_is_explicit_violation(vpg, bcs):
    block = _make_linux_red(_green_ci_block(_HEAD, bcs_module=bcs))
    reasons = vpg.check_ci_truth("999", _fm(block, status="passed"), _HEAD)
    assert "status: passed" in _joined(reasons)
    # and the same red block without status: passed still blocks, minus that line
    reasons_gaps = vpg.check_ci_truth("999", _fm(block, status="gaps_found"), _HEAD)
    assert reasons_gaps
    assert "status: passed" not in _joined(reasons_gaps)


def test_check_ci_truth_status_passed_over_absent_ci_is_explicit_violation(vpg):
    reasons = vpg.check_ci_truth("999", _fm(status="passed"), _HEAD)
    assert "status: passed" in _joined(reasons)


def test_check_ci_truth_valid_ci_waiver_matching_main_is_clean(vpg, bcs):
    block = _make_linux_red(_green_ci_block(_HEAD, bcs_module=bcs))
    waiver = {"reason": "MinIO images withdrawn; same two nodes red on main",
              "failing_nodes": list(_MAIN_NODES)}
    assert vpg.check_ci_truth("999", _fm(block, waiver=waiver), _HEAD) == []


@pytest.mark.parametrize(
    "waiver",
    [
        {"failing_nodes": list(_MAIN_NODES)},                     # no reason
        {"reason": "   ", "failing_nodes": list(_MAIN_NODES)},    # blank reason
        {"reason": "r", "failing_nodes": []},                     # empty list
        {"reason": "r", "failing_nodes": _MAIN_NODES[:1]},        # set != main's
        {"reason": "r", "failing_nodes": _MAIN_NODES + ["tests/x.py::extra"]},
        "just a string",                                           # malformed
    ],
)
def test_check_ci_truth_ci_waiver_invalid_shapes_block(vpg, bcs, waiver):
    block = _make_linux_red(_green_ci_block(_HEAD, bcs_module=bcs))
    reasons = vpg.check_ci_truth("999", _fm(block, waiver=waiver), _HEAD)
    assert reasons
    assert "ci_waiver" in _joined(reasons)


def test_check_ci_truth_ci_waiver_never_covers_job_red_without_nodes(vpg, bcs):
    block = _make_linux_red(_green_ci_block(_HEAD, bcs_module=bcs), nodes=[])
    waiver = {"reason": "r", "failing_nodes": list(_MAIN_NODES)}
    reasons = vpg.check_ci_truth("999", _fm(block, waiver=waiver), _HEAD)
    assert "Linux Full Suite" in _joined(reasons)


def test_check_ci_truth_ci_waiver_blocks_when_branch_nodes_not_in_waiver(vpg, bcs):
    block = _make_linux_red(
        _green_ci_block(_HEAD, bcs_module=bcs),
        nodes=["tests/test_new_regression.py::test_it"],
    )
    waiver = {"reason": "r", "failing_nodes": list(_MAIN_NODES)}
    reasons = vpg.check_ci_truth("999", _fm(block, waiver=waiver), _HEAD)
    assert "test_new_regression" in _joined(reasons)


def test_check_ci_truth_ci_waiver_blocks_when_ci_main_absent(vpg, bcs):
    block = _make_linux_red(_green_ci_block(_HEAD, bcs_module=bcs))
    del block["main"]
    waiver = {"reason": "r", "failing_nodes": list(_MAIN_NODES)}
    reasons = vpg.check_ci_truth("999", _fm(block, waiver=waiver), _HEAD)
    assert "ci_waiver" in _joined(reasons)


def test_check_ci_truth_ci_waiver_does_not_cover_unobserved_or_stale(vpg, bcs):
    block = _make_linux_red(_green_ci_block(_OTHER, bcs_module=bcs))
    waiver = {"reason": "r", "failing_nodes": list(_MAIN_NODES)}
    assert vpg.check_ci_truth("999", _fm(block, waiver=waiver), _HEAD)


@pytest.mark.parametrize(
    "ci",
    [
        "green",
        ["not", "a", "dict"],
        {"head_sha": "abc123", "workflows": []},
        {"head_sha": _HEAD.upper(), "workflows": []},
        {"head_sha": _HEAD, "workflows": "nope"},
        {"head_sha": _HEAD, "workflows": [None, 3]},
        {"head_sha": _HEAD, "workflows": [{"name": "Python CI", "observed": True,
                                           "head_sha": _HEAD, "jobs": "x"}]},
        {"head_sha": _HEAD, "workflows": [{"name": "Python CI", "observed": True,
                                           "head_sha": _HEAD, "jobs": [None]}]},
    ],
)
def test_check_ci_truth_malformed_ci_blocks_and_never_raises(vpg, ci):
    reasons = vpg.check_ci_truth("999", {"status": "passed", "ci": ci}, _HEAD)
    assert reasons


def _write_closable_phase(tmp_path, ci_block=None):
    planning = tmp_path / ".planning"
    phase_dir = planning / "phases" / "999-fixture-phase"
    phase_dir.mkdir(parents=True)
    import yaml as _yaml

    fm = {"phase": "999", "status": "passed"}
    if ci_block is not None:
        fm["ci"] = ci_block
    (phase_dir / "999-VERIFICATION.md").write_text(
        "---\n" + _yaml.safe_dump(fm, sort_keys=False) + "---\n\n# Verification\n",
        encoding="utf-8",
    )
    (phase_dir / "999-VALIDATION.md").write_text(
        "---\nphase: 999\nnyquist_compliant: true\n---\n\nbody\n", encoding="utf-8"
    )
    (planning / "STATE.md").write_text("", encoding="utf-8")
    return "+- [x] **Phase 999: Fixture Phase** — done\n"


def test_main_returns_0_when_trigger_and_green_ci_block_at_head(vpg, bcs, tmp_path, capsys):
    diff_text = _write_closable_phase(tmp_path, _green_ci_block(_HEAD, bcs_module=bcs))
    exit_code = vpg.main(
        repo_root=tmp_path,
        git_runner=lambda: _fake_git_result(0, stdout=diff_text),
        head_sha_resolver=lambda: _HEAD,
    )
    assert exit_code == 0
    assert "ARTIFACT-05" in capsys.readouterr().out


def test_main_returns_1_when_trigger_and_no_ci_block(vpg, tmp_path, capsys):
    diff_text = _write_closable_phase(tmp_path, None)
    exit_code = vpg.main(
        repo_root=tmp_path,
        git_runner=lambda: _fake_git_result(0, stdout=diff_text),
        head_sha_resolver=lambda: _HEAD,
    )
    assert exit_code == 1
    assert "ci:" in capsys.readouterr().err


def test_main_returns_1_when_green_ci_block_is_at_a_stale_head(vpg, bcs, tmp_path):
    diff_text = _write_closable_phase(tmp_path, _green_ci_block(_OTHER, bcs_module=bcs))
    exit_code = vpg.main(
        repo_root=tmp_path,
        git_runner=lambda: _fake_git_result(0, stdout=diff_text),
        head_sha_resolver=lambda: _HEAD,
    )
    assert exit_code == 1


def _flip_phase_999_with_verification(repo_dir, ci_block):
    """After a baseline commit: write a passed VERIFICATION.md (with or
    without a ci block), a clean VALIDATION.md, and flip ROADMAP's box."""
    import yaml as _yaml

    phase_dir = repo_dir / ".planning" / "phases" / "999-fixture-phase"
    phase_dir.mkdir(parents=True)
    (phase_dir / "999-01-PLAN.md").write_text(
        "---\nphase: 999\nplan: 01\nfiles_modified:\n  - tests/test_fixture.py\n---\n\n# Plan\n",
        encoding="utf-8",
    )
    fm = {"phase": "999", "status": "passed"}
    if ci_block is not None:
        fm["ci"] = ci_block
    (phase_dir / "999-VERIFICATION.md").write_text(
        "---\n" + _yaml.safe_dump(fm, sort_keys=False) + "---\n\n# Verification\n",
        encoding="utf-8",
    )
    (phase_dir / "999-VALIDATION.md").write_text(
        "---\nphase: 999\nnyquist_compliant: true\n---\n\nbody\n", encoding="utf-8"
    )
    (repo_dir / ".planning" / "ROADMAP.md").write_text(
        "# Roadmap\n\n- [x] **Phase 999: Fixture Phase** — placeholder\n",
        encoding="utf-8",
    )


def _fixture_head(repo_dir):
    return run_fork_safe(
        [_GIT, "-C", str(repo_dir), "rev-parse", "HEAD"], check=True
    ).stdout.strip()


def test_hook_integration_phase_close_with_green_ci_block_at_head_succeeds(tmp_path, bcs):
    repo_dir = tmp_path / "hook-ci-green-repo"
    repo_dir.mkdir()
    _init_fixture_repo(repo_dir)
    baseline = _commit(repo_dir, "chore: initial fixture commit")
    assert baseline.returncode == 0, baseline.stderr

    _flip_phase_999_with_verification(
        repo_dir, _green_ci_block(_fixture_head(repo_dir), bcs_module=bcs)
    )
    result = _commit(repo_dir, "docs: mark Phase 999 complete")
    assert result.returncode == 0, (
        f"expected a phase close with green CI at HEAD to succeed: {result.stderr}"
    )


def test_hook_integration_phase_close_without_ci_block_rejected(tmp_path):
    repo_dir = tmp_path / "hook-ci-red-repo"
    repo_dir.mkdir()
    _init_fixture_repo(repo_dir)
    baseline = _commit(repo_dir, "chore: initial fixture commit")
    assert baseline.returncode == 0, baseline.stderr

    _flip_phase_999_with_verification(repo_dir, None)
    result = _commit(repo_dir, "docs: mark Phase 999 complete")
    assert result.returncode != 0, "expected a phase close with no ci: block to be rejected"
    assert "ci:" in result.stderr
