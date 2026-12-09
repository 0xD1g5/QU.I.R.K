"""Phase 168 Plan 02 (UATREC-03): the anti-fabrication guard for
``docs/UAT-SERIES.md`` deferral annotations.

Why this exists: dispositioning ~300 UAT cases has one dominant failure
mode -- inventing coverage. Writing ``DEFERRED -- covered by
tests/test_foo.py::test_bar`` where that node does not exist, or exists but
tests something else, converts an honest gap into a false green. This
module makes that mechanically impossible by checking every named
substitute two ways:

  1. EXISTENCE -- the node ID must resolve against a real
     ``pytest --collect-only`` node set (globs included).
  2. EXECUTION -- the node must actually pass. Critically, a *skip* is
     NOT proof of coverage: ``pytest`` exits 0 for a run containing only
     passes and skips, so an exit-code-only check would accept a
     ``@pytest.mark.skipif``-guarded substitute as "coverage" with zero
     assertions executed. This module parses the pytest summary instead
     of trusting the return code, and treats any skip as a hard failure.

It also asserts the JSONL ledger (``docs/uat-disposition-ledger.jsonl``,
Phase 168 Plan 01) and the Markdown document cannot drift apart, and that a
bare requirement-ID token (``DISC-01``, ``LAB-03``) is never accepted as a
substitute -- only a real ``<file>.py::<test>`` node ID counts.

Independence (same discipline as ``tests/test_uat_series_format.py``,
Phase 167): every parsing helper below is written from scratch and imports
NOTHING from ``scripts/uat_series_normalize.py`` or
``scripts/uat_disposition_apply.py``. A shared parsing bug in either script
would otherwise let the writer and this checker agree with each other while
both are wrong about what the document actually says.

Phase 169 Plan 02 (D-05, first half): a second dialect, for a vitest
substitute under ``src/dashboard/src/**/__tests__/*.test.tsx``, checked with
the same two-way rigor as a pytest node -- EXISTENCE (source-text regex over
``it(``/``test(``/``describe(`` call sites, no subprocess) and EXECUTION
(a real ``npm --prefix <dashboard> test`` run via ``run_fork_safe``, JSON
reporter parsed for passed/failed/skipped). Vitest test titles are free-form
English sentences -- commas, conjunctions, punctuation -- unlike pytest's
identifier-shaped node names, so they cannot be delimited by a bare
``\\w+`` boundary the way ``NODE_REF_RE`` delimits a pytest test name. This module
therefore requires the title segment of a vitest citation to be wrapped in
double quotes, giving an unambiguous end-of-reference delimiter regardless
of surrounding prose, e.g.::

    DEFERRED — covered by src/dashboard/src/pages/__tests__/foo.test.tsx::"renders the error banner"

A deferral annotation may cite pytest refs, vitest refs, or both, without
the caller special-casing either kind -- ``iter_deferred_covered`` extracts
both via ``NODE_REF_RE`` and ``VITEST_REF_RE`` and yields them in one list.
The vitest execution leg requires the dashboard's Node toolchain
(``npm`` on PATH and ``src/dashboard/node_modules`` installed); when either
is absent -- as in the ``Linux Full Suite`` CI job, which does not set up
Node -- the slow vitest tests skip with an explicit, honest reason
(``VITEST_SKIP_REASON``) rather than faking a pass.

Non-vacuity: at the time this module was written, zero deferrals exist in
the document yet (Phase 168 plans 03-08 populate them; plan 09 re-runs this
guard against the fully dispositioned document). Every document-driven test
below therefore currently passes over zero real cases -- that is expected
and is explicitly NOT sufficient proof the guard works. The negative-control
and non-vacuity-demonstration tests exercise every helper against synthetic
input (fabricated node references, bare requirement IDs, ledger/document
mismatches, and real scratch pytest files that deliberately fail or skip)
to prove each helper flags exactly what it claims to flag.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from tests.cli_helpers import run_fork_safe

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[1]
UAT_SERIES_PATH = REPO_ROOT / "docs" / "UAT-SERIES.md"
LEDGER_PATH = REPO_ROOT / "docs" / "uat-disposition-ledger.jsonl"
DASHBOARD_DIR = REPO_ROOT / "src" / "dashboard"

# ---------------------------------------------------------------------------
# Grammar (independently re-derived -- see module docstring on independence).
# This mirrors the frozen interface grammar from 168-01-PLAN.md / the Phase
# 167 canonical **Result:** line, not any imported constant.
# ---------------------------------------------------------------------------

CASE_ID_PATTERN = r"UAT-[A-Za-z0-9.]+(?:-[A-Za-z0-9.]+)*"
HEADING_RE = re.compile(r"^### *(" + CASE_ID_PATTERN + r")")

# The `**Notes:**` line prefix. 205-06: citations live here as often as on the
# Result line -- 15 of the corpus's 140, and 4 of those were the only vitest
# citations in the document. See iter_coverage_citations().
NOTES_PREFIX = "**Notes:**"

# Canonical **Result:** line, with named capture groups for each box state
# and its (optional) trailing annotation.
RESULT_RE = re.compile(
    r"^\*\*Result:\*\* "
    r"- \[(?P<pass_box>[ x])\] PASS(?: \((?P<pass_ann>[^)]*)\))?  "
    r"- \[(?P<fail_box>[ x])\] FAIL(?: \((?P<fail_ann>[^)]*)\))?  "
    r"- \[(?P<skip_box>[ x])\] SKIP(?: \((?P<skip_ann>[^)]*)\))?$"
)

# A real pytest node reference: <path ending .py>::<test name>, where the
# test-name segment may end in a single `*` glob. The optional trailing
# `(?:::[\w*]+)?` group admits a class-scoped second segment
# (`Class::method`) -- 205-CONTEXT.md's <falsification> block proved this
# ALREADY resolves end-to-end; do not remove it (see
# test_node_ref_re_pins_two_colon_class_scoped_capability, D-01).
#
# 205-01, D-02 empirical probe (re-run against the live interpreter before
# this fix; recorded here, not the CONTEXT's original unverified "silently
# skipped" paraphrase, per this phase's own falsification discipline):
#   ann = "...DEFERRED — covered by tests/test_scratch.py::test_bar[y]"
#   NODE_REF_RE.findall(ann) -> ['tests/test_scratch.py::test_bar']   # TRUNCATED at '[' -- '[' is not in [\w*]
#   NODE_REF_RE.fullmatch(that truncated string) -> True              # so find_unresolvable_node_refs's
#                                                                      # `continue` guard never fires
#   fnmatch.filter({'tests/test_scratch.py::test_bar[y]'}, 'tests/test_scratch.py::test_bar') -> []
#   => reported unresolvable, naming a phantom string the document never contained.
# This is a MISLEADING DIAGNOSTIC, not a silent skip: the ref IS checked, but
# against the wrong (truncated) string. The trailing `(?:\[[^\]\n]*\])?` group
# below closes this by admitting the literal bracket into the match, so the
# real (untruncated) node id is what gets checked.
NODE_REF_RE = re.compile(r"tests/[\w/]+\.py::[\w*]+(?:::[\w*]+)?(?:\[[^\]\n]*\])?")

# A vitest test reference under src/dashboard/src/**/__tests__/*.test.tsx.
# The title segment MUST be double-quoted -- see module docstring (D-05) for
# why: vitest titles are free-form prose, not `\w+`-shaped identifiers, so a
# quoted string is the only unambiguous end-of-reference delimiter.
VITEST_REF_RE = re.compile(r'src/dashboard/src/(?:[\w-]+/)*__tests__/[\w.-]+\.test\.tsx::"[^"]+"')

# A bare requirement-ID-shaped token (e.g. DISC-01, LAB-03, HWCOMPAT-02) --
# NEVER sufficient as a substitute (D-02).
REQ_ID_ONLY_RE = re.compile(r"^[A-Z][A-Z0-9]*(?:-[0-9]+)+$")

# Both em-dash and plain-hyphen spellings are accepted document text, per
# scripts/uat_disposition_apply.py's own evidence validator.
DEFERRED_COVERED_PREFIXES = ("DEFERRED — covered by ", "DEFERRED - covered by ")

# 205-06: a DECLARED limitation for a substitute that cannot execute in CI.
#
# `UAT-182-03` cites tests/test_gsd_state_patch.py, whose whole module skips via
# GSD_TOOLCHAIN_AVAILABLE when `~/.claude/get-shit-done/` is absent -- which is
# always, in the `Linux Full Suite` job, because CI provisions no operator
# toolchain. CLAUDE.md states plainly that such a skip "is not a pass and must
# not be read as one". The coverage is nonetheless REAL: it executes, and
# passes, on an operator machine.
#
# Three options were considered and two rejected. Re-dispositioning the case as
# 'no substitute coverage' would understate reality (the substitute exists and
# works). Silently exempting environment-skipped nodes from the skipped==0 rule
# would be exactly the allowlist CLAUDE.md forbids -- it would let a genuinely
# broken substitute pass unnoticed ANYWHERE in the corpus, not just here.
#
# So the limitation is DECLARED in the document, and the guard still enforces
# everything it can:
#   - the node must EXIST (unchanged -- the existence leg never exempts anything)
#   - the node must never FAIL or ERROR (unchanged)
#   - only the `skipped == 0` rule is relaxed, and only for declared citations
#   - the marker must be followed by a non-empty reason, asserted against the
#     live corpus, so it cannot degrade into a bare opt-out token
# The declaration makes the page honest about what CI does not prove; it does
# not make the guard trust it.
CI_EXEMPT_MARKER = "CI-EXEMPT:"

# D-06 (legal, exempt): a 'no substitute coverage' annotation carries no
# coverage claim by design -- but its free-text explanation MAY still
# mention a real node in passing (e.g. "the only candidate,
# tests/test_x.py::test_y, is unconditionally skipped per TRIAGE-149" --
# live at docs/UAT-SERIES.md:7463 and :15961). 205-02b's widened, prefix-free
# node-shaped-ref sweep (see iter_deferred_covered) would otherwise treat
# that incidental mention as a coverage citation and existence/execution
# check it -- exactly the false positive this prefix list exists to
# prevent. Checked BEFORE the node-ref sweep, not after, so these
# annotations never reach it regardless of what they happen to mention.
NO_SUBSTITUTE_COVERAGE_PREFIXES = (
    "GAP — no substitute coverage",
    "GAP - no substitute coverage",
    "DEFERRED — no substitute coverage",
    "DEFERRED - no substitute coverage",
)

NODE_ID_LINE_RE = re.compile(r"^tests/[\w/.-]+\.py::\S+$")


def _read_lines(path: Path) -> list[str]:
    with path.open(encoding="utf-8", newline="") as f:
        return f.readlines()


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def iter_results(lines):
    """Yield (1-based lineno, case_id, groupdict) for every **Result:** line.

    ``case_id`` is the ID of the most recently seen ``### UAT-`` heading
    (None if a Result line somehow precedes any heading -- should not
    happen in a well-formed document, but the caller can detect it)."""
    current_id = None
    for i, line in enumerate(lines, start=1):
        hm = HEADING_RE.match(line)
        if hm:
            current_id = hm.group(1)
            continue
        rm = RESULT_RE.match(line.rstrip("\n"))
        if rm:
            yield i, current_id, rm.groupdict()


def iter_deferred_covered(lines):
    """Yield (lineno, case_id, annotation, refs) for every SKIP-checked
    Result line that names a substitute -- EITHER phrased as a
    'DEFERRED — covered by ...' deferral, OR any other SKIP annotation that
    simply cites a node-shaped reference directly (the plain
    ``[x] SKIP (tests/foo.py::test_bar -- verified passing)`` form used by
    several UAT-58-* / UAT-89-02-02 cases). ``refs`` is the list of node
    references extracted via NODE_REF_RE (pytest) AND VITEST_REF_RE (D-05,
    vitest) combined -- a citation may use either kind, or both, without
    special-casing the caller.

    205-02b: this used to key extraction on the 'DEFERRED — covered by'
    PROSE PHRASING alone, so a real, verified node reference cited in plain
    SKIP prose (no 'DEFERRED —' prefix at all) was never existence- or
    execution-checked -- a proven blind spot (6 live citations, 5 of them
    API-security tests). Extraction is now keyed on EITHER condition:

      1. the annotation starts with a DEFERRED_COVERED_PREFIXES prefix (kept
         so a bare-requirement-ID substitute like 'DEFERRED — covered by
         DISC-01' still yields with an EMPTY refs list -- that emptiness is
         exactly what find_deferrals_without_node_ref() below flags), OR
      2. the annotation contains at least one node-shaped reference, however
         phrased -- UNLESS the annotation starts with a
         NO_SUBSTITUTE_COVERAGE_PREFIXES prefix (D-06, checked first, see
         that constant's docstring): a GAP/DEFERRED 'no substitute coverage'
         annotation's free-text explanation may incidentally MENTION a real
         node (to say it does NOT cover the case, or as related-but-
         insufficient evidence) without that mention being a coverage claim.

    'DEFERRED — no substitute coverage' / 'GAP — no substitute coverage'
    annotations (D-06, legal) remain correctly EXEMPT: branch 1 doesn't
    match their prose, and branch 2 is explicitly skipped for them
    regardless of what they happen to mention."""
    for lineno, case_id, groups in iter_results(lines):
        if groups["skip_box"] != "x":
            continue
        ann = groups["skip_ann"]
        if not ann:
            continue
        if any(ann.startswith(prefix) for prefix in NO_SUBSTITUTE_COVERAGE_PREFIXES):
            continue
        refs = NODE_REF_RE.findall(ann) + VITEST_REF_RE.findall(ann)
        is_covered_prefix = any(ann.startswith(prefix) for prefix in DEFERRED_COVERED_PREFIXES)
        if is_covered_prefix or refs:
            yield lineno, case_id, ann, refs


def iter_coverage_citations(lines):
    """Yield (lineno, case_id, annotation, refs) for EVERY coverage citation
    in the document, wherever it lives -- the superset
    ``iter_deferred_covered`` is the SKIP-only subset of.

    205-06: `iter_deferred_covered` gates on ``skip_box == "x"`` and reads
    only the **Result:** line's SKIP annotation. That is two independent
    restrictions, and a citation escaping EITHER one was never existence- or
    execution-checked. Measured against the live corpus before this fix:

        Result line, [x] SKIP  ->  74 citations   (the only ones checked)
        Result line, [x] PASS  ->  51 citations   INVISIBLE
        Notes line,  [x] PASS  ->  13 citations   INVISIBLE
        Notes line,  [x] SKIP  ->   2 citations   INVISIBLE

    So the guard verified 74 of 140 -- 47% of the corpus's coverage claims
    were unguarded, including all 4 real vitest citations (UAT-193-01/-02/
    -05/-08), which is why the vitest execution leg read "vacuous today"
    when the document had in fact carried executable substitutes since
    Series 193 landed. All 66 were re-derived independently of this module
    and proved honest at the time of the fix; the defect was never a false
    coverage claim, only a gate that could not see them.

    This is the THIRD axis this defect class has been found on, after the
    prose-phrasing axis (205-02b, 6 citations) and the marker-selection axis
    (205-02b's `collected_node_ids` `-m ""` fix, 4 citations). Per CLAUDE.md
    §GSD `state.*` Verb Integrity's standing lesson, the axes that have ever
    produced a miss are enumerated here deliberately rather than left to a
    future reader's recollection: prose phrasing, marker selection,
    disposition box, citation line, and title-quoting dialect.

    A PASS-checked case citing a node is making exactly the same coverage
    claim a SKIP-checked one is -- "this automated test is what stands in for
    the manual steps" -- so it earns the same verification. The D-06
    incidental-mention exemption (NO_SUBSTITUTE_COVERAGE_PREFIXES) is applied
    identically on every path.

    ``iter_deferred_covered`` is deliberately NOT widened: its SKIP-specific
    semantics are load-bearing for find_deferrals_without_node_ref(), whose
    "'covered by' deferral naming zero refs" rule is a DEFERRED-grammar check
    that would mis-flag PASS-checked cases. The resolution legs point here;
    the grammar leg stays there."""
    notes_by_case: dict[str, tuple[int, str]] = {}
    current_id = None
    for i, line in enumerate(lines, start=1):
        hm = HEADING_RE.match(line)
        if hm:
            current_id = hm.group(1)
            continue
        if current_id and line.startswith(NOTES_PREFIX):
            notes_by_case.setdefault(current_id, (i, line[len(NOTES_PREFIX) :].strip()))

    seen: set[tuple[int, str]] = set()
    for lineno, case_id, groups in iter_results(lines):
        anns = []
        for box, ann_key in (("pass_box", "pass_ann"), ("fail_box", "fail_ann"), ("skip_box", "skip_ann")):
            if groups[box] == "x" and groups[ann_key]:
                anns.append((lineno, groups[ann_key]))
        note = notes_by_case.get(case_id)
        if note:
            anns.append(note)
        for ann_lineno, ann in anns:
            if not ann:
                continue
            if any(ann.startswith(prefix) for prefix in NO_SUBSTITUTE_COVERAGE_PREFIXES):
                continue
            refs = NODE_REF_RE.findall(ann) + VITEST_REF_RE.findall(ann)
            is_covered_prefix = any(ann.startswith(prefix) for prefix in DEFERRED_COVERED_PREFIXES)
            if not (is_covered_prefix or refs):
                continue
            key = (ann_lineno, ann)
            if key in seen:
                continue
            seen.add(key)
            yield ann_lineno, case_id, ann, refs


def find_deferrals_without_node_ref(lines):
    """Return [(lineno, case_id, annotation)] for every 'covered by'
    deferral that names zero real node references -- catches bare
    requirement-ID substitutes and any other malformed evidence."""
    return [
        (lineno, case_id, ann)
        for lineno, case_id, ann, refs in iter_deferred_covered(lines)
        if not refs
    ]


def find_unresolvable_node_refs(lines, node_id_set):
    """Return [(lineno, case_id, ref)] for every PYTEST node reference that
    fails to resolve against ``node_id_set``. Vitest refs (D-05) are
    deliberately skipped here -- they are not pytest-node-shaped and are
    checked separately by find_unresolvable_vitest_refs().

    D-02: a ref containing a literal `*` keeps glob semantics (fnmatch, so a
    glob matching zero nodes counts as unresolvable). A ref with no `*` --
    including one carrying a literal `[param]` bracket -- is checked by
    EXACT set membership instead. fnmatch would otherwise misinterpret a
    literal `[...]` bracket as a glob character class, which could silently
    accept (or reject) a bracketed citation for the wrong reason.

    205-06: reads iter_coverage_citations() (every citation, any disposition
    box, Result or Notes line) rather than the SKIP-only
    iter_deferred_covered(). Also resolves two forms that are legal pytest
    selectors but are NOT leaf node IDs, so they never appear in a
    `--collect-only` set and were reported unresolvable for the wrong reason:

      - a CLASS-SCOPED selector (`file.py::ClassName`, no method), which
        selects every test in that class -- UAT-38-01 cites
        `tests/test_identity_surface.py::Issue3ScanWindowRegressionTest`,
        a real class with 3 real leaf tests beneath it.
      - a PARAMETRIZED BASE (`file.py::test_name` where the collected nodes
        are `test_name[case]`), the sibling of 205-01's bracket-truncation
        fix approached from the citation side.

    Both resolve by leaf-prefix membership. A ref resolving this way is
    genuinely runnable -- `pytest <ref>` selects the leaves -- so accepting
    it is correct, not a loosened gate."""
    bad = []
    for lineno, case_id, _ann, refs in iter_coverage_citations(lines):
        for ref in refs:
            if not NODE_REF_RE.fullmatch(ref):
                continue
            if "*" in ref:
                if not fnmatch.filter(node_id_set, ref):
                    bad.append((lineno, case_id, ref))
            elif ref not in node_id_set and not any(
                node.startswith(ref + "::") or node.startswith(ref + "[") for node in node_id_set
            ):
                bad.append((lineno, case_id, ref))
    return bad


def parse_vitest_ref(ref: str) -> tuple[str, str]:
    """Split a VITEST_REF_RE match into (file_path, test_name).
    ``file_path`` is repo-root-relative (e.g.
    'src/dashboard/src/pages/__tests__/foo.test.tsx'); ``test_name`` has its
    wrapping double quotes stripped."""
    file_part, _, quoted = ref.partition("::")
    return file_part, quoted[1:-1]


def _vitest_title_pattern(name: str) -> re.Pattern:
    """A regex matching an it()/test()/describe() call (including
    `.skip`/`.only`/`.todo`/`.each` chained variants) whose first argument
    is the literal string ``name``, quoted with a matching quote char."""
    return re.compile(r"(?:it|test|describe)(?:\.\w+)*\s*\(\s*(['\"`])" + re.escape(name) + r"\1")


def find_unresolvable_vitest_refs(lines):
    """Return [(lineno, case_id, ref)] for every vitest reference (D-05)
    whose file does not exist under the repo, or whose quoted test name does
    not appear as an it()/test()/describe() call argument in that file's
    source. A pure source-text check -- deliberately does NOT shell out to
    Node for existence (that is reserved for the execution leg,
    _run_vitest_nodes, which actually proves the test PASSES rather than
    merely exists).

    205-06: reads iter_coverage_citations() for the same reason
    find_unresolvable_node_refs() does -- all 4 of the corpus's real vitest
    citations are PASS-checked Notes-line citations and were invisible to the
    SKIP-only iterator."""
    bad = []
    for lineno, case_id, _ann, refs in iter_coverage_citations(lines):
        for ref in refs:
            if not VITEST_REF_RE.fullmatch(ref):
                continue
            file_part, name = parse_vitest_ref(ref)
            path = REPO_ROOT / file_part
            if not path.is_file():
                bad.append((lineno, case_id, ref))
                continue
            src = path.read_text(encoding="utf-8")
            if not _vitest_title_pattern(name).search(src):
                bad.append((lineno, case_id, ref))
    return bad


def find_ledger_document_mismatches(ledger_rows, lines):
    """Return [str] describing every disagreement between a ledger row and
    the document's Result line for the same case ID, checked in both
    directions:

      - ledger outcome non-null -> document must show exactly the expected
        box checked, with the annotation matching the ledger evidence.
      - ledger outcome null -> document must show NO box checked (catches a
        hand-edit that dispositions the document while bypassing the
        ledger)."""
    results_by_id: dict[str, tuple[int, dict]] = {}
    for lineno, case_id, groups in iter_results(lines):
        if case_id is not None:
            results_by_id[case_id] = (lineno, groups)

    mismatches: list[str] = []
    for row in ledger_rows:
        case_id = row["id"]
        outcome = row.get("outcome")
        evidence = row.get("evidence") or ""
        entry = results_by_id.get(case_id)
        if entry is None:
            mismatches.append(f"{case_id}: no **Result:** line found for this ledger id")
            continue
        lineno, groups = entry
        checked = [label for label in ("pass", "fail", "skip") if groups[f"{label}_box"] == "x"]

        if outcome is None:
            if checked:
                mismatches.append(
                    f"{case_id}: ledger outcome is null but document line {lineno} "
                    f"has box(es) checked: {checked}"
                )
            continue

        if outcome in ("PASS", "FAIL", "SKIP"):
            expected_box = outcome.lower()
        elif outcome in ("DEFERRED", "GAP"):
            expected_box = "skip"
        else:
            mismatches.append(f"{case_id}: unknown ledger outcome {outcome!r}")
            continue

        if checked != [expected_box]:
            mismatches.append(
                f"{case_id}: expected only {expected_box!r} box checked, "
                f"found {checked} at line {lineno}"
            )
            continue

        ann = groups[f"{expected_box}_ann"] or ""
        if outcome is not None and not evidence:
            mismatches.append(f"{case_id}: ledger outcome is {outcome!r} but evidence is empty")
        elif ann != evidence:
            mismatches.append(
                f"{case_id}: ledger evidence {evidence!r} != document annotation "
                f"{ann!r} at line {lineno}"
            )
    return mismatches


def parse_ledger_rows(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


SUMMARY_COUNT_PATTERNS = {
    "passed": re.compile(r"(\d+) passed"),
    "failed": re.compile(r"(\d+) failed"),
    "errors": re.compile(r"(\d+) error"),
    "skipped": re.compile(r"(\d+) skipped"),
    # SECG-05 / D-11 (Phase 260): a deselected cited node never ran, so it is a
    # counted outcome that both legs of the gate assert is zero. It used to be
    # accounting-only, which let the child run inherit addopts' ``-m 'not slow'``
    # and quietly skip every cited slow node while the chunk still looked complete.
    "deselected": re.compile(r"(\d+) deselected"),
}


# 244-REVIEW CR-01: outcomes that account for a node without being one of the
# gate's counted outcomes. A cited node that xfails or xpasses was still handled
# by the run; only a node that no outcome accounts for means the child died.
ACCOUNTING_ONLY_PATTERNS = {
    "xfailed": re.compile(r"(\d+) xfailed"),
    "xpassed": re.compile(r"(\d+) xpassed"),
}


def parse_pytest_summary(output: str) -> dict:
    """Parse pytest's -q terminal summary line into counts. Does NOT trust
    the return code -- a run containing only passes and skips exits 0, so
    callers must inspect these counts (especially ``skipped``) directly.

    Only pytest's final summary line is read (Phase 249 plan 13): ``-rA`` echoes every passing
    test's captured output, and a captured log line such as "batch 1 failed" matched
    ``(\\d+) failed`` and counted a phantom failure, which made a chunk "account for" 501 of 500
    nodes as soon as a corpus change moved that test into a different chunk."""
    line = _summary_line(output)
    return {key: int(m.group(1)) if (m := pat.search(line)) else 0 for key, pat in SUMMARY_COUNT_PATTERNS.items()}


_SUMMARY_LINE_RE = re.compile(r"\d+ \w+.* in \d+(?:\.\d+)?s\b")


def _summary_line(output: str) -> str:
    """The last line shaped like pytest's ``N passed, ... in 1.23s`` summary, else the whole output."""
    for line in reversed(output.splitlines()):
        if _SUMMARY_LINE_RE.search(line) and not line.startswith(("XPASS", "XFAIL", "PASSED", "FAILED", "SKIPPED")):
            return line
    return output


def _skipped_report_lines(output: str) -> list[str]:
    """Lines from a `-rA`/`-rs` pytest run naming each skipped node and its
    reason, e.g. 'SKIPPED [1] tests/test_x.py:12: reason text'."""
    return [line for line in output.splitlines() if line.startswith("SKIPPED ")]


def _absolutize_node_id(node_id: str) -> str:
    """Make the file-path portion of a pytest node ID absolute (relative to
    REPO_ROOT), leaving an already-absolute path (e.g. a tmp_path scratch
    file) untouched. ``run_fork_safe`` forbids a ``cwd`` kwarg (Phase 166
    fork-safety fix, tests/cli_helpers.py), so every path-like argv element
    must already be absolute before it reaches the child process."""
    path_part, sep, rest = node_id.partition("::")
    path = Path(path_part)
    if not path.is_absolute():
        path = (REPO_ROOT / path).resolve()
    return f"{path}{sep}{rest}"


def _run_pytest_nodes(node_ids, *, timeout: int = 180) -> tuple[int, str]:
    """Run the given node IDs in ONE subprocess. Returns (returncode,
    combined stdout+stderr). Empty input is a no-op (rc=0, no output).

    Uses ``run_fork_safe`` (Phase 166 GATE-03), not a raw ``subprocess.run``
    with ``cwd=`` -- that combination is the exact macOS fork()-after-
    Network.framework SIGSEGV documented in
    ``.planning/milestones/v5.16-phases/164-first-run-correctness/164-FINDING-fork-crash.md``,
    reproduced by this module in a full unfiltered suite run (168-09)."""
    node_ids = sorted(node_ids)
    if not node_ids:
        return 0, ""
    abs_node_ids = [_absolutize_node_id(n) for n in node_ids]
    # SECG-05 / D-11: ``-m ""`` overrides pyproject's ``addopts = -m 'not slow'``,
    # which otherwise deselects a cited slow node even when it is named explicitly.
    proc = run_fork_safe(
        [sys.executable, "-m", "pytest", "-q", "-rA", "-m", "", *abs_node_ids],
        timeout=timeout,
    )
    return proc.returncode, proc.stdout + "\n" + proc.stderr


def _slow_marked_node_ids(node_ids) -> set[str]:
    """The subset of ``node_ids`` carrying the ``slow`` marker, read from source
    at run time: one child ``pytest --collect-only -q -m slow`` over the files
    the ids live in (A-02). Never a hand-maintained list."""
    node_ids = set(node_ids)
    if not node_ids:
        return set()
    files = sorted({_absolutize_node_id(n).partition("::")[0] for n in node_ids})
    proc = run_fork_safe(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-m", "slow", *files],
        timeout=180,
    )
    # rc 5 = nothing selected, i.e. no slow node in these files.
    if proc.returncode not in (0, 5):
        pytest.fail(
            f"pytest --collect-only -m slow failed (rc={proc.returncode}) -- refusing to "
            f"treat every cited node as fast.\nSTDOUT (tail):\n{proc.stdout[-3000:]}\n"
            f"STDERR (tail):\n{proc.stderr[-3000:]}"
        )
    collected = {_absolutize_node_id(line.strip()) for line in proc.stdout.splitlines() if "::" in line}
    return {n for n in node_ids if _absolutize_node_id(n) in collected}


# 261201-uat-citation-batch-near-fixed-timeout (Phase 244): the citation gate
# used to run every cited node in ONE subprocess under a fixed 180 s timeout.
# That timeout is a hang guard, but the corpus grows with every UAT series, so
# it had quietly become a wall-clock budget: 181.9 s in CI on Phase 243, then
# over it on every run from 2026-12-01 with no code change. Chunks keep the hang
# guard per subprocess while letting the total grow with the corpus.
CITATION_CHUNK_SIZE = 500
CITATION_CHUNK_TIMEOUT = 180

# SECG-05 / A-02 (Phase 260): with ``-m ""`` the cited slow-marked nodes run, and
# three of them (tests/test_connector_target_shape.py) alone cost 167 s in CI --
# they would push one 500-node chunk past the 180 s guard. Slow nodes therefore
# run in their own per-file chunks under this guard, sized from CI's junit:
# Python CI run 48404578560 (main a75f727f), largest per-file total of slow cited
# nodes = tests/test_connector_target_shape.py, 72.7 + 57.6 + 35.2 = 165.6 s;
# guard = max(300, ceil(3 x 165.6)) = 497 s. Evidence:
# .planning/phases/260-security-and-gate-integrity/260-evidence/slow-cited-timings.txt.
# Re-measure if a slow cited file grows past a third of this.
SLOW_CITATION_CHUNK_TIMEOUT = 497

# SECG-05 / D-12 (Phase 260): the gate's own two execution legs never go into the
# child run -- the substitute leg would recurse into itself, and the vitest leg
# already runs as its own test. Pinned to exactly these two ids by
# test_self_executing_legs_are_exactly_the_two_self_legs.
SELF_EXECUTING_LEGS = frozenset(
    {
        "tests/test_uat_disposition_integrity.py::test_substitute_nodes_pass",
        "tests/test_uat_disposition_integrity.py::test_vitest_substitute_nodes_pass",
    }
)


def _plan_citation_chunks(
    node_ids,
    slow_ids=frozenset(),
    *,
    chunk_size: int = CITATION_CHUNK_SIZE,
    timeout: int = CITATION_CHUNK_TIMEOUT,
    slow_timeout: int = SLOW_CITATION_CHUNK_TIMEOUT,
) -> list[tuple[str, list[str], int]]:
    """Plan ``(kind, chunk, guard)`` triples: every node in ``slow_ids`` goes in a
    per-file ``slow`` chunk under ``slow_timeout``; the rest go in sorted ``fast``
    chunks of at most ``chunk_size`` under ``timeout``."""
    nodes = sorted(set(node_ids))
    slow = [n for n in nodes if n in slow_ids]
    fast = [n for n in nodes if n not in slow_ids]
    plan: list[tuple[str, list[str], int]] = [
        ("fast", fast[start : start + chunk_size], timeout) for start in range(0, len(fast), chunk_size)
    ]
    by_file: dict[str, list[str]] = {}
    for node in slow:
        by_file.setdefault(node.partition("::")[0], []).append(node)
    plan += [("slow", chunk, slow_timeout) for _file, chunk in sorted(by_file.items())]
    return plan


def _run_pytest_node_chunks(
    node_ids,
    *,
    chunk_size: int = CITATION_CHUNK_SIZE,
    timeout: int = CITATION_CHUNK_TIMEOUT,
    slow_ids=frozenset(),
    slow_timeout: int = SLOW_CITATION_CHUNK_TIMEOUT,
) -> dict:
    """Run node IDs in sorted chunks of at most ``chunk_size``, one subprocess
    per chunk, each bounded by ``timeout``. Sorting keeps a file's nodes
    together, so a chunk boundary rarely re-imports a module. Nodes in
    ``slow_ids`` run in per-file chunks bounded by ``slow_timeout`` instead
    (see _plan_citation_chunks).

    Returns ``{"chunks": n, "totals": {passed, failed, errors, skipped,
    deselected}, "output": combined, "timed_out": [chunk node lists],
    "timed_out_guards": [guard per timed-out chunk], "incomplete":
    [(chunk index, returncode, accounted, chunk node list)]}``. A chunk that
    hits its hang guard is recorded in ``timed_out`` by its node IDs rather
    than raising, so the caller can name exactly which citations hung while
    the other chunks still run and count.

    Each chunk prints one census line to stdout (SECG-05 W4), so the gate's own
    output shows which guard applied and that nothing was deselected:
    ``[citation-chunk] kind=<fast|slow> guard=<s> nodes=<n> passed=<n>
    skipped=<n> deselected=<n> wall=<s>``.

    244-REVIEW CR-01: a chunk is ``incomplete`` when its returncode is not 0
    or 1, or when its summary does not account for every node it was sent.
    A subprocess that dies without a summary (os._exit, SIGSEGV, OOM-kill,
    INTERNALERROR) adds nothing to ``totals``, so without this check the
    chunks that passed would hide it."""
    totals = {key: 0 for key in SUMMARY_COUNT_PATTERNS}
    outputs: list[str] = []
    timed_out: list[list[str]] = []
    timed_out_guards: list[int] = []
    incomplete: list[tuple[int, int, int, list[str]]] = []
    chunks = 0
    plan = _plan_citation_chunks(
        node_ids, slow_ids, chunk_size=chunk_size, timeout=timeout, slow_timeout=slow_timeout
    )
    for index, (kind, chunk, guard) in enumerate(plan):
        chunks += 1
        started = time.monotonic()
        try:
            rc, output = _run_pytest_nodes(chunk, timeout=guard)
        except subprocess.TimeoutExpired:
            timed_out.append(chunk)
            timed_out_guards.append(guard)
            print(
                f"[citation-chunk] kind={kind} guard={guard} nodes={len(chunk)} passed=0 "
                f"skipped=0 deselected=0 wall={time.monotonic() - started:.1f} TIMED-OUT",
                flush=True,
            )
            continue
        counts = parse_pytest_summary(output)
        print(
            f"[citation-chunk] kind={kind} guard={guard} nodes={len(chunk)} passed={counts['passed']} "
            f"skipped={counts['skipped']} deselected={counts['deselected']} "
            f"wall={time.monotonic() - started:.1f}",
            flush=True,
        )
        accounted = sum(counts.values()) + sum(
            int(m.group(1)) for pat in ACCOUNTING_ONLY_PATTERNS.values() if (m := pat.search(_summary_line(output)))
        )
        if rc not in (0, 1) or accounted != len(chunk):
            incomplete.append((index, rc, accounted, chunk))
        for key, value in counts.items():
            totals[key] += value
        outputs.append(output)
    return {
        "chunks": chunks,
        "totals": totals,
        "output": "\n".join(outputs),
        "timed_out": timed_out,
        "timed_out_guards": timed_out_guards,
        "incomplete": incomplete,
    }


def _incomplete_message(incomplete: list[tuple[int, int, int, list[str]]]) -> str:
    return "\n".join(
        f"chunk {index} exited {rc} and accounted for {accounted} of "
        f"{len(chunk)} node(s) -- its citations were not all verified: "
        + ", ".join(chunk[:5])
        + (" ..." if len(chunk) > 5 else "")
        for index, rc, accounted, chunk in incomplete
    )


def _timed_out_message(timed_out: list[list[str]], guards: list[int] | None = None) -> str:
    """Name each hung chunk and the guard that applied to it (fast or slow)."""
    if guards is None:
        guards = [CITATION_CHUNK_TIMEOUT] * len(timed_out)
    return "\n".join(
        f"chunk of {len(chunk)} node(s) exceeded its {guard} s hang guard: "
        + ", ".join(chunk[:5])
        + (" ..." if len(chunk) > 5 else "")
        for chunk, guard in zip(timed_out, guards)
    )


# ---------------------------------------------------------------------------
# D-05: vitest execution dispatcher + JSON-reporter summary parser.
#
# 220-01 correction: the Linux Full Suite CI job (.github/workflows/
# python-ci.yml) HAS installed the dashboard's Node toolchain since Phase 205
# D-04 (Setup Node + `npm ci` in src/dashboard, before `pytest -q -m ""`
# runs) -- VITEST_TOOLCHAIN_AVAILABLE is therefore True in that job and this
# leg executes for real there. A skip here reflects only a LOCAL toolchain
# gap (no npm on PATH, or `npm ci` not yet run in src/dashboard/), not a CI
# job that omits Node. VITEST_TOOLCHAIN_AVAILABLE gates the slow vitest tests
# below with that honest, checkable skip (VITEST_SKIP_REASON) rather than
# faking a pass when npm or src/dashboard/node_modules is absent.
# ---------------------------------------------------------------------------

DASHBOARD_NODE_MODULES = DASHBOARD_DIR / "node_modules"
NPM_PATH = shutil.which("npm")
VITEST_TOOLCHAIN_AVAILABLE = NPM_PATH is not None and DASHBOARD_NODE_MODULES.is_dir()
VITEST_SKIP_REASON = (
    "vitest toolchain unavailable in this environment (npm on PATH: "
    f"{NPM_PATH is not None}, src/dashboard/node_modules present: "
    f"{DASHBOARD_NODE_MODULES.is_dir()}) -- the Linux Full Suite CI job DOES "
    "install the dashboard's Node toolchain (Phase 205 D-04: Setup Node + "
    "`npm ci` in src/dashboard before `pytest -q -m \"\"`), so a skip here "
    "reflects a local toolchain gap only, not a CI omission. Run `npm ci` "
    "in src/dashboard/ to exercise it locally."
)

_JS_REGEX_SPECIAL_RE = re.compile(r"[.*+?^${}()|[\]\\]")


def _js_regex_escape(name: str) -> str:
    """Escape JS regex metacharacters in ``name`` for safe use as a vitest
    `-t`/testNamePattern argument (vitest's `-t` is a regex, not a literal
    substring match)."""
    return _JS_REGEX_SPECIAL_RE.sub(lambda m: "\\" + m.group(0), name)


def _dashboard_relative_path(repo_relative_file: str) -> str:
    """Convert a repo-root-relative vitest ref file path (e.g.
    'src/dashboard/src/pages/__tests__/foo.test.tsx') into a path relative
    to DASHBOARD_DIR, as required by the `npm --prefix <dashboard> test --
    <file>` invocation."""
    return str(Path(repo_relative_file).relative_to("src/dashboard"))


def parse_vitest_summary(data: dict) -> dict:
    """Parse a vitest `--reporter=json` report into counts. Does NOT trust
    the process return code -- mirrors parse_pytest_summary's rationale.
    ``skipped`` folds in vitest's numPendingTests, which covers both
    `.skip` and `.todo` -- neither is proof of coverage."""
    if not data:
        return {"passed": 0, "failed": 0, "skipped": 0, "total": 0}
    return {
        "passed": data.get("numPassedTests", 0),
        "failed": data.get("numFailedTests", 0),
        "skipped": data.get("numPendingTests", 0),
        "total": data.get("numTotalTests", 0),
    }


def vitest_cited_summary(data: dict, cited_names) -> tuple[dict, list[str]]:
    """Score ONLY the cited tests, by exact `assertionResults[].title` match
    (that field is verbatim the `it()`/`test()` first argument, i.e. exactly
    what a citation names). Returns (counts, cited-but-absent-titles).

    205-06: parse_vitest_summary()'s FILE-LEVEL counts cannot be used to
    judge a citation, because vitest reports every test filtered OUT by `-t`
    as `status: "skipped"`, which `numPendingTests` folds in. Citing 4 titles
    in the real 19-test ConnectorsPanel.test.tsx therefore produced
    `skipped == 15` and tripped the execution leg's `skipped == 0` assertion
    on 15 tests nobody cited and nobody intended to run.

    This defect was structurally invisible to 205-04's CI red-proof: that
    induction put its single deliberately-failing test in a file OF ITS OWN,
    so there were no sibling tests for `-t` to filter out and the aggregate
    happened to equal the cited-only figure. A guard exercised only against a
    one-test file has not been exercised. Recorded here rather than in a
    SUMMARY alone because the same trap applies to any future filter-based
    execution leg in this module.

    A cited test that is `.skip`/`.todo` in source still reports `skipped`
    here and is still correctly flagged -- a skip is never proof of coverage.
    The distinction this function draws is between "the test I cited did not
    run" and "a test I never cited did not run"; only the former is a defect.
    """
    wanted = set(cited_names)
    counts = {"passed": 0, "failed": 0, "skipped": 0, "total": 0}
    seen: set[str] = set()
    for tr in data.get("testResults", []):
        for a in tr.get("assertionResults", []):
            title = a.get("title")
            if title not in wanted:
                continue
            seen.add(title)
            counts["total"] += 1
            status = a.get("status")
            if status == "passed":
                counts["passed"] += 1
            elif status == "failed":
                counts["failed"] += 1
            else:
                counts["skipped"] += 1
    return counts, sorted(wanted - seen)


def _vitest_assertion_lines(data: dict, cited_names=None) -> list[str]:
    """Non-passed assertion result lines, for failure-message context.

    205-06: when ``cited_names`` is given, restricted to cited tests. The
    unrestricted form listed every `-t`-filtered sibling as "skipped: ...",
    burying the real signal under 15 lines of irrelevance in the live case.

    220-01: each non-passed line now also carries its `duration` (ms) and the
    first 600 characters of each `failureMessages` entry (joined with " | ",
    newlines flattened), so a batch failure explains itself without a second
    local run. The "status: fullName" prefix is unchanged so existing readers
    (and existing greps) still match."""
    wanted = None if cited_names is None else set(cited_names)
    lines = []
    for tr in data.get("testResults", []):
        for a in tr.get("assertionResults", []):
            if wanted is not None and a.get("title") not in wanted:
                continue
            if a.get("status") != "passed":
                duration = a.get("duration")
                failure_messages = a.get("failureMessages") or []
                msg_part = " | ".join(
                    str(m)[:600].replace("\n", " ") for m in failure_messages
                )
                line = f"{a.get('status')}: {a.get('fullName')} (duration={duration}ms)"
                if msg_part:
                    line += f" failureMessages={msg_part}"
                lines.append(line)
    return lines


def _run_vitest_nodes(
    file_and_names: list[tuple[str, str]], *, root: Path | None = None, timeout: int = 180
) -> tuple[dict, str]:
    """Run the given (dashboard-relative-file, test-name) pairs in ONE
    subprocess via `npm --prefix <dashboard> test -- <files> -t <pattern>
    --reporter=json --outputFile=<tmp>`. Returns (summary_dict,
    combined_output_for_debugging). Empty input is a no-op.

    Never passes a `cwd` kwarg to run_fork_safe (Phase 166 GATE-03,
    identical constraint to _run_pytest_nodes) -- `root` (when given, for a
    synthetic scratch tree under a caller's tmp_path) is threaded through
    vitest's own `--root` flag instead of a subprocess working-directory
    change; the real-document call path passes root=None and relies on
    `npm --prefix` to locate the dashboard package without a cwd change
    either.
    """
    if not file_and_names:
        return {"passed": 0, "failed": 0, "skipped": 0, "total": 0}, ""
    assert NPM_PATH, (
        "npm not found on PATH -- cannot run the vitest execution leg. "
        "Callers must check VITEST_TOOLCHAIN_AVAILABLE and skip honestly "
        "instead of calling this helper when npm is absent."
    )
    files = sorted({f for f, _ in file_and_names})
    pattern = "|".join(_js_regex_escape(n) for _, n in file_and_names)

    fd, tmp_name = tempfile.mkstemp(suffix=".json", prefix="vitest_report_")
    os.close(fd)
    out_path = Path(tmp_name)
    try:
        argv = [NPM_PATH, "--prefix", str(DASHBOARD_DIR), "test", "--"]
        if root is not None:
            argv += ["--root", str(root)]
        argv += [*files, "-t", pattern, "--reporter=json", f"--outputFile={out_path}"]
        proc = run_fork_safe(argv, timeout=timeout)
        data = {}
        if out_path.exists() and out_path.stat().st_size:
            data = json.loads(out_path.read_text(encoding="utf-8"))
        # 205-06: score the CITED tests only -- see vitest_cited_summary()
        # for why the file-level counts are unusable under a `-t` filter.
        cited_names = [n for _, n in file_and_names]
        summary, missing = vitest_cited_summary(data, cited_names)
        combined = proc.stdout + "\n" + proc.stderr
        assertion_lines = _vitest_assertion_lines(data, cited_names)
        if assertion_lines:
            combined += "\n" + "\n".join(assertion_lines)
        if missing:
            combined += "\n" + "\n".join(
                f"absent from report (cited but never collected): {name}" for name in missing
            )
            # A cited title the report never mentions did not run. Surface it
            # as a failure rather than letting passed==0 read as "collected
            # nothing" for an ambiguous reason.
            summary["failed"] += len(missing)
        file_counts = parse_vitest_summary(data)
        combined += (
            f"\n[205-06] cited={summary} "
            f"file-level={file_counts} (file-level skipped includes -t-filtered siblings)"
        )
        # 220-01: diagnostic-only census -- warning class counts across
        # stdout+stderr, the slowest cited assertion, and per-file wall time
        # for any file whose cited assertions did not all pass. No new
        # assertions are added here; this exists so a future failure
        # explains itself without a second local run.
        warn_act = combined.count("not wrapped in act(")
        warn_unhandled = combined.count("Unhandled Rejection") + combined.count(
            "unhandledRejection"
        )
        warn_econnrefused = combined.count("ECONNREFUSED")
        warn_console_error = combined.count("console.error")
        cited_set = set(cited_names)
        slowest_title = None
        slowest_ms = -1
        file_all_passed: dict[str, bool] = {}
        for tr in data.get("testResults", []):
            file_name = tr.get("name")
            all_passed = True
            for a in tr.get("assertionResults", []):
                title = a.get("title")
                if title not in cited_set:
                    continue
                dur = a.get("duration") or 0
                if dur > slowest_ms:
                    slowest_ms = dur
                    slowest_title = a.get("fullName") or title
                if a.get("status") != "passed":
                    all_passed = False
            if file_name is not None:
                file_all_passed[file_name] = file_all_passed.get(file_name, True) and all_passed
        combined += (
            f"\n[220-01] warnings act={warn_act} unhandled={warn_unhandled} "
            f"econnrefused={warn_econnrefused} console_error={warn_console_error} "
            f"slowest={slowest_title}:{slowest_ms}"
        )
        for tr in data.get("testResults", []):
            file_name = tr.get("name")
            if file_name in file_all_passed and not file_all_passed[file_name]:
                start = tr.get("startTime")
                end = tr.get("endTime")
                wall = (
                    end - start
                    if isinstance(start, (int, float)) and isinstance(end, (int, float))
                    else None
                )
                combined += f"\n[220-01] file_wall_time={file_name}:{wall}ms"
        return summary, combined
    finally:
        out_path.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def uat_series_lines() -> list[str]:
    assert UAT_SERIES_PATH.is_file(), f"UAT-SERIES.md not found at {UAT_SERIES_PATH}"
    return _read_lines(UAT_SERIES_PATH)


@pytest.fixture(scope="session")
def ledger_rows() -> list[dict]:
    assert LEDGER_PATH.is_file(), f"ledger not found at {LEDGER_PATH}"
    return parse_ledger_rows(LEDGER_PATH)


@pytest.fixture(scope="session")
def collected_node_ids() -> set[str]:
    """The real collect-only node ID set, collected exactly once per test
    session (collection over ~3700 nodes costs a few seconds; re-collecting
    per test would be wasteful and is explicitly disallowed by the plan).

    205-02b: passes `-m ""` (an empty marker expression, which OVERRIDES
    `pyproject.toml`'s `addopts = -m 'not slow'` rather than being additive
    with it -- same semantics CLAUDE.md's UAT Corpus Integrity Gate section
    documents for the `Linux Full Suite` CI job). Without this, the default
    addopts filter silently DESELECTS every `@pytest.mark.slow` node from
    this set -- a pure collection-time artifact, unrelated to whether the
    node actually exists. Widening iter_deferred_covered's extraction
    surfaced this: 4 real, collectible `@pytest.mark.slow` integration-test
    citations (UAT-5-20/21/22, UAT-44-03) were reported "unresolvable" by
    `find_unresolvable_node_refs` purely because this fixture's node-ID set
    excluded slow-marked tests, not because the citations were wrong.
    EXISTENCE-checking is a `--collect-only` operation -- no test body runs
    -- so filtering by marker here serves no purpose and only produces false
    unresolvable reports."""
    proc = run_fork_safe(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-m", "", str(REPO_ROOT / "tests")],
        timeout=180,
    )
    if proc.returncode != 0:
        pytest.fail(
            "pytest --collect-only failed (rc="
            f"{proc.returncode}) -- refusing to treat this as an empty node "
            f"set (that would make every existence assertion vacuously "
            f"fail in a confusing way).\nSTDOUT (tail):\n{proc.stdout[-3000:]}\n"
            f"STDERR (tail):\n{proc.stderr[-3000:]}"
        )
    node_ids = {line.strip() for line in proc.stdout.splitlines() if NODE_ID_LINE_RE.match(line.strip())}
    assert node_ids, "collect-only produced zero node ids -- collection is broken, not empty"
    return node_ids


# ---------------------------------------------------------------------------
# Task 1: document-driven checks (existence, ledger agreement)
#
# NOTE: at the time this module was written, zero deferrals exist in
# docs/UAT-SERIES.md yet (plans 03-08 populate them). The two
# `test_deferrals_*` / `test_substitute_nodes_resolve` assertions therefore
# currently iterate zero cases -- vacuously true today. `test_ledger_matches_document`
# is NOT vacuous today: it actively asserts all 299 ledger rows (outcome:
# null) correspond to document lines with NO box checked, which a stray
# hand-edit to the document would immediately violate.
# ---------------------------------------------------------------------------


def test_deferrals_name_a_real_node_reference(uat_series_lines):
    bad = find_deferrals_without_node_ref(uat_series_lines)
    assert bad == [], (
        f"{len(bad)} 'DEFERRED — covered by' annotation(s) name no resolvable "
        f"node reference (e.g. a bare requirement ID) -- vacuous over zero "
        f"real cases today, see module docstring: {bad}"
    )


def test_substitute_nodes_resolve(uat_series_lines, collected_node_ids):
    bad = find_unresolvable_node_refs(uat_series_lines, collected_node_ids)
    assert bad == [], f"{len(bad)} substitute node reference(s) do not resolve: {bad}"


def test_vitest_substitute_refs_resolve(uat_series_lines):
    """D-05 fast leg: every vitest reference in the document must resolve
    (file exists, quoted title found in source) -- no subprocess needed.
    Non-vacuous since 205-06 (4 real citations; the prior "vacuous today"
    reading came from the SKIP-only extractor, not the document).
    Historical note -- the original wording said zero citations exist until 169-06 spends this
    capability); see module docstring on non-vacuity."""
    bad = find_unresolvable_vitest_refs(uat_series_lines)
    assert bad == [], f"{len(bad)} vitest substitute reference(s) do not resolve: {bad}"


def test_ledger_matches_document(uat_series_lines, ledger_rows):
    mismatches = find_ledger_document_mismatches(ledger_rows, uat_series_lines)
    assert mismatches == [], (
        f"{len(mismatches)} ledger/document mismatch(es):\n" + "\n".join(mismatches)
    )


# ---------------------------------------------------------------------------
# Task 1: negative controls on synthetic input -- prove the helpers actually
# detect what they claim to, independent of the real document's current
# (empty) state.
# ---------------------------------------------------------------------------


def test_negative_control_bare_requirement_id_is_rejected():
    synthetic = [
        "### UAT-1-01: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP (DEFERRED — covered by DISC-01)\n",
    ]
    bad = find_deferrals_without_node_ref(synthetic)
    assert bad == [(2, "UAT-1-01", "DEFERRED — covered by DISC-01")]
    # Sanity: the bare token really is requirement-ID-shaped, confirming
    # this is testing the intended failure mode, not an unrelated typo.
    assert REQ_ID_ONLY_RE.match("DISC-01")


def test_negative_control_fabricated_node_reference_is_rejected():
    synthetic = [
        "### UAT-2-01: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP "
        "(DEFERRED — covered by tests/test_does_not_exist.py::test_nope)\n",
    ]
    bad = find_unresolvable_node_refs(synthetic, node_id_set=set())
    assert bad == [(2, "UAT-2-01", "tests/test_does_not_exist.py::test_nope")]


def test_negative_control_glob_matching_zero_nodes_is_rejected():
    synthetic = [
        "### UAT-6-01: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP "
        "(DEFERRED — covered by tests/test_real.py::test_ok_*)\n",
    ]
    # Glob resolves against nothing -> rejected.
    assert find_unresolvable_node_refs(synthetic, node_id_set=set()) == [
        (2, "UAT-6-01", "tests/test_real.py::test_ok_*")
    ]
    # Same glob resolves against a matching node -> accepted.
    assert find_unresolvable_node_refs(
        synthetic, node_id_set={"tests/test_real.py::test_ok_one"}
    ) == []


def test_negative_control_well_formed_deferral_is_accepted():
    synthetic = [
        "### UAT-4-01: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP "
        "(DEFERRED — covered by tests/test_real.py::test_ok)\n",
    ]
    assert find_deferrals_without_node_ref(synthetic) == []
    assert find_unresolvable_node_refs(synthetic, {"tests/test_real.py::test_ok"}) == []


def test_node_ref_re_pins_two_colon_class_scoped_capability():
    """D-01: pin the ALREADY-WORKING two-`::` class-scoped node syntax so a
    future narrowing of NODE_REF_RE back to single-`::` fails loudly here
    instead of silently resurrecting the `Class*method` glob-workaround
    class. 205-CONTEXT.md's <falsification> block proved end-to-end (against
    the live interpreter, before this plan existed) that this already
    resolves -- this test LOCKS that fact down as a regression guard; it
    does not "fix" anything. Manually verified this goes RED against a
    hypothetical narrowed `re.compile(r"tests/[\\w/]+\\.py::[\\w*]+")` (no
    trailing optional group): `fullmatch` returns None for the ref below."""
    ref = "tests/test_risk_engine.py::TestQuantumVulnerableCertKey::test_rsa_2048_produces_medium"
    assert NODE_REF_RE.fullmatch(ref)
    synthetic = [
        "### UAT-205-01: Example\n",
        f"**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP (DEFERRED — covered by {ref})\n",
    ]
    assert find_unresolvable_node_refs(synthetic, {ref}) == []


def test_negative_control_bracket_citation_resolves_exactly():
    """D-02 positive case: a literal, bracket-bearing pytest node id (the
    exact string `pytest --collect-only` prints for a parametrized test) now
    resolves exactly against the real node id, rather than being truncated
    at `[` and existence-checked as a phantom substring (see the empirical
    probe recorded above NODE_REF_RE). Before the fix this citation was
    reported unresolvable, naming the truncated phantom
    'tests/test_scratch.py::test_bar' -- not the ref actually written."""
    ref = "tests/test_scratch.py::test_bar[y]"
    synthetic = [
        "### UAT-205-02: Example\n",
        f"**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP (DEFERRED — covered by {ref})\n",
    ]
    assert find_unresolvable_node_refs(synthetic, {ref}) == []


def test_negative_control_bracket_citation_wrong_param_still_rejected():
    """D-02 negative case: widening to admit literal brackets must not
    create a false accept -- a citation of the wrong parametrize value is
    still correctly flagged unresolvable."""
    synthetic = [
        "### UAT-205-03: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP "
        "(DEFERRED — covered by tests/test_scratch.py::test_bar[wrong-param])\n",
    ]
    bad = find_unresolvable_node_refs(synthetic, {"tests/test_scratch.py::test_bar[y]"})
    assert bad == [(2, "UAT-205-03", "tests/test_scratch.py::test_bar[wrong-param]")]


def test_negative_control_live_glob_citations_unaffected_by_bracket_widening():
    """Regression: the two live trailing-`*` parametrized-glob citation
    shapes (UAT-96-01 at docs/UAT-SERIES.md:12002, UAT-179-04 at :21731)
    must keep resolving via the fnmatch glob branch, unchanged by the
    bracket widening (`*`-containing refs keep glob semantics)."""
    synthetic = [
        "### UAT-205-04: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP "
        "(DEFERRED — covered by "
        "tests/test_rest_fuzzer_gate.py::test_confirm_required_exact_string_rejects_bad_input*)\n",
        "### UAT-205-05: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP "
        "(DEFERRED — covered by "
        "tests/test_scan_scope_signature.py::test_digest_sensitivity_matrix_cfg_mutations*)\n",
    ]
    node_id_set = {
        "tests/test_rest_fuzzer_gate.py::test_confirm_required_exact_string_rejects_bad_input[case0]",
        "tests/test_scan_scope_signature.py::test_digest_sensitivity_matrix_cfg_mutations[caseA]",
    }
    assert find_unresolvable_node_refs(synthetic, node_id_set) == []


def test_negative_control_no_substitute_coverage_is_exempt_not_flagged():
    """D-06: a 'no substitute coverage' deferral is a LEGAL, node-ref-free
    annotation and must not be treated as a fabrication."""
    synthetic = [
        "### UAT-7-01: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP "
        "(DEFERRED — no substitute coverage; needs a broker-scanner unit test)\n",
    ]
    assert list(iter_deferred_covered(synthetic)) == []
    assert find_deferrals_without_node_ref(synthetic) == []


def test_negative_control_ledger_document_mismatch_detected():
    ledger_rows = [{"id": "UAT-3-01", "outcome": "PASS", "evidence": ""}]
    lines = [
        "### UAT-3-01: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP\n",
    ]
    mismatches = find_ledger_document_mismatches(ledger_rows, lines)
    assert len(mismatches) == 1
    assert "UAT-3-01" in mismatches[0]


def test_negative_control_null_ledger_but_dispositioned_document_detected():
    ledger_rows = [{"id": "UAT-5-01", "outcome": None, "evidence": ""}]
    lines = [
        "### UAT-5-01: Example\n",
        "**Result:** - [x] PASS  - [ ] FAIL  - [ ] SKIP\n",
    ]
    mismatches = find_ledger_document_mismatches(ledger_rows, lines)
    assert len(mismatches) == 1
    assert "UAT-5-01" in mismatches[0]


def test_negative_control_wr03_empty_evidence_nonnull_outcome_detected():
    """WR-03 (168-REVIEW.md): a ledger row with a non-null outcome and empty
    evidence must be flagged even when the document's annotation is
    non-empty garbage text. Before the fix, `if evidence and ann !=
    evidence` short-circuited to False whenever `evidence` was falsy,
    silently passing a malformed evidence-less non-null disposition. This
    test fails against the pre-fix predicate and passes against the fixed
    one."""
    ledger_rows = [{"id": "UAT-9-01", "outcome": "DEFERRED", "evidence": ""}]
    lines = [
        "### UAT-9-01: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP (unrelated garbage annotation)\n",
    ]
    mismatches = find_ledger_document_mismatches(ledger_rows, lines)
    assert len(mismatches) == 1
    assert "UAT-9-01" in mismatches[0]
    assert "evidence is empty" in mismatches[0]


def test_negative_control_wr03_matching_evidence_still_passes():
    """WR-03 fix must not introduce a false positive: a non-null outcome
    whose evidence matches the document annotation exactly must still
    pass with zero mismatches."""
    ledger_rows = [
        {
            "id": "UAT-9-02",
            "outcome": "DEFERRED",
            "evidence": "DEFERRED — covered by tests/test_foo.py::test_bar",
        }
    ]
    lines = [
        "### UAT-9-02: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP "
        "(DEFERRED — covered by tests/test_foo.py::test_bar)\n",
    ]
    mismatches = find_ledger_document_mismatches(ledger_rows, lines)
    assert mismatches == []


def test_negative_control_vitest_fabricated_file_is_rejected():
    synthetic = [
        "### UAT-10-01: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP "
        '(DEFERRED — covered by src/dashboard/src/pages/__tests__/does_not_exist.test.tsx::"some test")\n',
    ]
    bad = find_unresolvable_vitest_refs(synthetic)
    assert len(bad) == 1
    assert bad[0][1] == "UAT-10-01"


def test_negative_control_vitest_fabricated_title_in_real_file_is_rejected():
    synthetic = [
        "### UAT-10-02: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP "
        '(DEFERRED — covered by src/dashboard/src/context/__tests__/AuthProvider.test.tsx::'
        '"this title does not exist anywhere")\n',
    ]
    bad = find_unresolvable_vitest_refs(synthetic)
    assert len(bad) == 1
    assert bad[0][1] == "UAT-10-02"


def test_negative_control_vitest_well_formed_reference_is_accepted():
    synthetic = [
        "### UAT-10-03: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP "
        '(DEFERRED — covered by src/dashboard/src/context/__tests__/AuthProvider.test.tsx::'
        '"setToken writes to sessionStorage, NOT localStorage")\n',
    ]
    assert find_unresolvable_vitest_refs(synthetic) == []
    assert find_deferrals_without_node_ref(synthetic) == []


def test_negative_control_mixed_pytest_and_vitest_refs_in_one_annotation():
    """D-05: a single deferral annotation may cite a pytest ref and a vitest
    ref together -- iter_deferred_covered must yield both without the
    caller special-casing either kind."""
    synthetic = [
        "### UAT-10-04: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP "
        "(DEFERRED — covered by tests/test_real.py::test_ok and "
        'src/dashboard/src/context/__tests__/AuthProvider.test.tsx::'
        '"setToken writes to sessionStorage, NOT localStorage")\n',
    ]
    _lineno, _case_id, _ann, refs = next(iter(iter_deferred_covered(synthetic)))
    assert refs == [
        "tests/test_real.py::test_ok",
        'src/dashboard/src/context/__tests__/AuthProvider.test.tsx::'
        '"setToken writes to sessionStorage, NOT localStorage"',
    ]
    assert find_unresolvable_node_refs(synthetic, {"tests/test_real.py::test_ok"}) == []
    assert find_unresolvable_vitest_refs(synthetic) == []


def test_negative_control_plain_skip_node_citation_is_now_extracted():
    """205-02b: the proven blind spot. Before this fix, iter_deferred_covered
    only extracted refs from annotations phrased 'DEFERRED — covered by
    ...'. A plain ``[x] SKIP (tests/foo.py::test_bar -- verified passing)``
    citation -- no 'DEFERRED —' prefix at all -- was silently NEVER yielded,
    so find_unresolvable_node_refs and the execution leg (test_substitute_
    nodes_pass) never checked it. This is the exact shape of 6 live
    citations (UAT-58-01/02/03/04/06, UAT-89-02-02), 5 of them API-security
    tests. Manually verified this test goes RED against the pre-fix
    iter_deferred_covered (prefix-gated `for prefix in
    DEFERRED_COVERED_PREFIXES: if ann.startswith(prefix): ...`): refs would
    be []` because the synthetic annotation below starts with neither
    prefix string.

    This is a positive control, proving the widened form now WORKS -- not
    to be confused with a negative control (which would prove something is
    correctly REJECTED)."""
    synthetic = [
        "### UAT-58-01: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP "
        "(tests/test_api_auth.py::test_mutating_route_returns_401_without_token "
        "-- verified passing)\n",
    ]
    results = list(iter_deferred_covered(synthetic))
    assert len(results) == 1
    _lineno, case_id, ann, refs = results[0]
    assert case_id == "UAT-58-01"
    assert refs == ["tests/test_api_auth.py::test_mutating_route_returns_401_without_token"]
    # And it flows through to the existence check exactly like a
    # 'DEFERRED — covered by' citation would.
    assert find_unresolvable_node_refs(
        synthetic, {"tests/test_api_auth.py::test_mutating_route_returns_401_without_token"}
    ) == []
    assert find_unresolvable_node_refs(synthetic, node_id_set=set()) == [
        (2, "UAT-58-01", "tests/test_api_auth.py::test_mutating_route_returns_401_without_token")
    ]


def test_pass_checked_notes_line_citation_is_guarded():
    """205-06 positive control, and the shape of the proven blind spot: a
    PASS-checked case citing a substitute on its **Notes:** line.

    All 4 of the corpus's real vitest citations (UAT-193-01/-02/-05/-08) are
    exactly this shape, which is why the vitest execution leg's docstring read
    "vacuous today" while the document had carried executable substitutes
    since Series 193. `iter_deferred_covered` gates on ``skip_box == "x"`` AND
    reads only the Result line, so this citation escapes on BOTH counts.

    The two iterators are asserted to DISAGREE here deliberately -- that
    divergence is the fix, and pinning it means a future narrowing of
    iter_coverage_citations back toward SKIP-only cannot pass silently."""
    synthetic = [
        "### UAT-193-01: Example\n",
        "**Result:** - [x] PASS  - [ ] FAIL  - [ ] SKIP\n",
        "**Date:** 2026-09-09  **Tester:** automated\n",
        "**Notes:** DEFERRED — covered by tests/test_real.py::test_ok.\n",
    ]
    # Pre-fix behaviour, pinned: the SKIP-only iterator cannot see it at all.
    assert list(iter_deferred_covered(synthetic)) == []
    # Post-fix behaviour: the widened iterator does.
    results = list(iter_coverage_citations(synthetic))
    assert len(results) == 1
    _lineno, case_id, _ann, refs = results[0]
    assert case_id == "UAT-193-01"
    assert refs == ["tests/test_real.py::test_ok"]
    # ...and it reaches the existence check, in both directions.
    assert find_unresolvable_node_refs(synthetic, {"tests/test_real.py::test_ok"}) == []
    assert find_unresolvable_node_refs(synthetic, node_id_set=set()) == [
        (4, "UAT-193-01", "tests/test_real.py::test_ok")
    ]


def test_pass_checked_result_line_citation_is_guarded():
    """205-06: the larger half of the blind spot -- 51 of the corpus's 140
    citations sit in a PASS-checked Result-line annotation. A PASS-checked
    case naming an automated node is making the same coverage claim a
    SKIP-checked one is, and earns the same verification."""
    synthetic = [
        "### UAT-200-01: Example\n",
        "**Result:** - [x] PASS (2026-09-01 tests/test_real.py::test_ok run, exit 0)  "
        "- [ ] FAIL  - [ ] SKIP\n",
    ]
    assert list(iter_deferred_covered(synthetic)) == []
    refs = [r for _, _, _, rs in iter_coverage_citations(synthetic) for r in rs]
    assert refs == ["tests/test_real.py::test_ok"]
    assert find_unresolvable_node_refs(synthetic, node_id_set=set()) == [
        (2, "UAT-200-01", "tests/test_real.py::test_ok")
    ]


def test_no_substitute_coverage_exemption_also_applies_on_the_pass_path():
    """205-06 guard against over-widening, the PASS-path twin of
    test_negative_control_no_substitute_coverage_stays_exempt_even_mentioning_a_node.

    Widening extraction to PASS-checked cases means the D-06 incidental-
    mention exemption has to hold there too. This is not hypothetical:
    UAT-110-04's real Result annotation names a node in order to say it does
    NOT exist ("named node ... does not exist -- real equivalent ... located"),
    and an unexempted widening reported that dead name as an unresolvable
    citation -- flagging an honest record as a defect."""
    synthetic = [
        "### UAT-99-01: Example\n",
        "**Result:** - [x] PASS  - [ ] FAIL  - [ ] SKIP\n",
        "**Notes:** GAP — no substitute coverage; the only candidate, "
        "tests/test_real.py::test_ok, asserts something else entirely.\n",
    ]
    assert list(iter_coverage_citations(synthetic)) == []
    assert find_unresolvable_node_refs(synthetic, node_id_set=set()) == []


def partition_ci_exempt_refs(lines):
    """Split every cited ref into (enforced, ci_exempt) by whether its own
    annotation carries a CI_EXEMPT_MARKER declaration. 205-06.

    A ref cited in BOTH an exempt and a non-exempt annotation lands in
    `enforced` -- the strict reading wins, so one declaration cannot quietly
    relax a node another case depends on."""
    enforced: set[str] = set()
    exempt: set[str] = set()
    for _lineno, _case_id, ann, refs in iter_coverage_citations(lines):
        target = exempt if CI_EXEMPT_MARKER in ann else enforced
        target.update(refs)
    return enforced, exempt - enforced


def find_ci_exempt_declarations_without_reason(lines):
    """Return [(lineno, case_id)] for every CI-EXEMPT declaration that names no
    reason after the marker. 205-06: this is what stops the marker degrading
    into a bare opt-out token -- an exemption must say WHY CI cannot run the
    substitute, in the document, where a reader sees it."""
    bad = []
    for lineno, case_id, ann, _refs in iter_coverage_citations(lines):
        if CI_EXEMPT_MARKER not in ann:
            continue
        reason = ann.split(CI_EXEMPT_MARKER, 1)[1].strip().rstrip(").")
        if len(reason) < 15:
            bad.append((lineno, case_id))
    return bad


def test_ci_exempt_declarations_name_a_reason(uat_series_lines):
    """205-06: every CI-EXEMPT citation in the live corpus states why."""
    assert find_ci_exempt_declarations_without_reason(uat_series_lines) == []


def test_ci_exempt_partition_is_strict_by_default():
    """205-06: the CI-EXEMPT relaxation applies ONLY to declared citations, and
    the strict reading wins on any conflict.

    This is the test that keeps the marker from becoming the allowlist
    CLAUDE.md forbids: an undeclared citation is still enforced, and a node
    that some OTHER case cites without a declaration stays enforced even if one
    case declares it."""
    synthetic = [
        "### UAT-1-01: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP "
        "(DEFERRED — covered by tests/test_a.py::test_plain)\n",
        "### UAT-1-02: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP "
        "(DEFERRED — covered by tests/test_b.py::test_gated "
        "-- CI-EXEMPT: requires the operator GSD toolchain, honestly skipped in CI)\n",
        "### UAT-1-03: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP "
        "(DEFERRED — covered by tests/test_b.py::test_gated)\n",
    ]
    enforced, exempt = partition_ci_exempt_refs(synthetic)
    assert "tests/test_a.py::test_plain" in enforced
    # Cited WITHOUT a declaration by UAT-1-03, so the strict reading wins.
    assert "tests/test_b.py::test_gated" in enforced
    assert exempt == set()

    # With the undeclared citation removed, the declaration takes effect.
    enforced, exempt = partition_ci_exempt_refs(synthetic[:4])
    assert exempt == {"tests/test_b.py::test_gated"}
    assert "tests/test_b.py::test_gated" not in enforced

    # A declaration with no reason is rejected.
    assert find_ci_exempt_declarations_without_reason(synthetic[2:4]) == []
    no_reason = [
        "### UAT-1-04: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP "
        "(DEFERRED — covered by tests/test_b.py::test_gated -- CI-EXEMPT:)\n",
    ]
    assert find_ci_exempt_declarations_without_reason(no_reason) == [(2, "UAT-1-04")]


def test_ci_exempt_does_not_hide_a_failing_substitute(tmp_path):
    """205-06 RED-proof for the CI-EXEMPT relaxation itself.

    The relaxation must weaken EXACTLY one rule -- `skipped == 0` -- and nothing
    else. If a declared-exempt substitute FAILS rather than skips, the exempt
    run's own `failed == 0` assertion must still catch it. Without this proof the
    marker would be indistinguishable from the blanket allowlist CLAUDE.md
    forbids, and a broken substitute could hide behind a declaration.

    Proven by executing a deliberately-failing node through the same helper the
    exempt branch uses, rather than by reading the branch."""
    scratch = tmp_path / "test_scratch_exempt_fail.py"
    scratch.write_text("def test_deliberately_fails():\n    assert 1 == 2\n")
    node = f"{scratch}::test_deliberately_fails"

    _rc, output = _run_pytest_nodes({node})
    summary = parse_pytest_summary(output)
    assert summary["failed"] == 1, (
        "a declared CI-EXEMPT substitute that FAILS must still be caught -- the "
        f"exemption relaxes only the skip rule:\n{output[-2000:]}"
    )
    assert summary["skipped"] == 0, "this control must fail, not skip, or it proves nothing"


def test_class_scoped_and_parametrized_base_selectors_resolve():
    """205-06: two legal pytest selectors that are NOT leaf node IDs, so they
    never appear in a `--collect-only` set and were reported unresolvable for
    the wrong reason. UAT-38-01 cites the class-scoped form against a real
    3-test class."""
    leaves = {
        "tests/test_identity_surface.py::Issue3ScanWindowRegressionTest::test_a",
        "tests/test_identity_surface.py::Issue3ScanWindowRegressionTest::test_b",
        "tests/test_param.py::test_matrix[case-one]",
    }
    synthetic = [
        "### UAT-38-01: Example\n",
        "**Result:** - [x] PASS  - [ ] FAIL  - [ ] SKIP\n",
        "**Notes:** DEFERRED — covered by "
        "tests/test_identity_surface.py::Issue3ScanWindowRegressionTest.\n",
        "### UAT-38-02: Example\n",
        "**Result:** - [x] PASS  - [ ] FAIL  - [ ] SKIP\n",
        "**Notes:** DEFERRED — covered by tests/test_param.py::test_matrix.\n",
    ]
    assert find_unresolvable_node_refs(synthetic, leaves) == []
    # A class that genuinely has no leaves is still correctly unresolvable.
    assert find_unresolvable_node_refs(synthetic, {"tests/test_other.py::test_z"}) != []


def test_vitest_cited_summary_ignores_filter_excluded_siblings():
    """205-06: the execution-leg defect 205-04's red-proof could not expose.

    vitest reports every test excluded by `-t` as `status: "skipped"`, and
    `numPendingTests` folds those in -- so citing 4 titles in the real
    19-test ConnectorsPanel.test.tsx yielded `skipped == 15` and tripped the
    leg's `skipped == 0` assertion on 15 tests nobody cited. 205-04's
    induction put its single failing test in a file of its own, so there were
    no siblings to filter and the aggregate happened to be correct.

    A CITED test that is genuinely `.skip`/`.todo` must still be flagged --
    asserted below -- because a skip is never proof of coverage."""
    report = {
        "numTotalTests": 3,
        "numPassedTests": 1,
        "numFailedTests": 0,
        "numPendingTests": 2,
        "testResults": [
            {
                "assertionResults": [
                    {"title": "cited and passing", "fullName": "P cited and passing", "status": "passed"},
                    {"title": "never cited", "fullName": "P never cited", "status": "skipped"},
                    {"title": "cited but skipped", "fullName": "P cited but skipped", "status": "skipped"},
                ]
            }
        ],
    }
    # File-level counts are what the old code used -- wrong for a filtered run.
    assert parse_vitest_summary(report)["skipped"] == 2

    counts, missing = vitest_cited_summary(report, ["cited and passing"])
    assert (counts["passed"], counts["skipped"], counts["failed"]) == (1, 0, 0)
    assert missing == []

    # A cited .skip is still caught.
    counts, missing = vitest_cited_summary(report, ["cited and passing", "cited but skipped"])
    assert counts["skipped"] == 1
    assert missing == []

    # A cited title absent from the report is reported, not silently ignored.
    _counts, missing = vitest_cited_summary(report, ["typo in the citation"])
    assert missing == ["typo in the citation"]


def test_negative_control_no_substitute_coverage_stays_exempt_even_mentioning_a_node():
    """205-02b guard against over-widening: a D-06 'no substitute coverage'
    annotation's free-text explanation may incidentally MENTION a real node
    (to say it does NOT cover the case) without that being a coverage
    citation -- live at docs/UAT-SERIES.md:7463 and :15961. The widened,
    prefix-free node-shaped-ref sweep must not sweep these in; they are
    caught by NO_SUBSTITUTE_COVERAGE_PREFIXES, checked before the sweep."""
    synthetic = [
        "### UAT-7-99: Example\n",
        "**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP "
        "(GAP — no substitute coverage; the only candidate, "
        "tests/test_reports_writer.py::test_html_report_has_description_column, "
        "is unconditionally skipped per TRIAGE-149)\n",
    ]
    assert list(iter_deferred_covered(synthetic)) == []
    assert find_deferrals_without_node_ref(synthetic) == []
    assert find_unresolvable_node_refs(synthetic, node_id_set=set()) == []


# ---------------------------------------------------------------------------
# Task 2: execution check + non-vacuity proof
# ---------------------------------------------------------------------------


@pytest.mark.slow
def test_substitute_nodes_pass(uat_series_lines, collected_node_ids):
    """Deselected by default (addopts = -m 'not slow'); run explicitly with
    `-m slow`. Runs the deduplicated union of every named substitute node and
    asserts a clean pass -- failed==0, errors==0, skipped==0 (a skip is never
    proof of coverage), passed>=1.

    205-06, two fixes, both found by this leg turning CI red once it finally had
    the whole corpus to chew on rather than the SKIP-only subset:

    1. **Expansion was blind to non-glob multi-level refs.**
       `fnmatch.filter(collected_node_ids, ref)` matches nothing for a ref with
       no `*`, so a class-scoped (`file.py::Class`) or parametrized-base
       (`file.py::test_name`) citation contributed ZERO nodes to the run. The
       aggregate `assert expanded` stayed green because other refs filled it, so
       those citations were existence-checked but never executed. Expansion now
       adds exact matches and leaf-prefix descendants alongside glob matches.

    2. **CI-EXEMPT citations are run separately.** See CI_EXEMPT_MARKER. A
       declared citation may SKIP (the declaration says CI cannot run it) but
       must still never FAIL or ERROR. Everything undeclared keeps the strict
       skipped==0 rule."""
    enforced_refs, exempt_refs = partition_ci_exempt_refs(uat_series_lines)
    if not enforced_refs and not exempt_refs:
        return  # nothing to execute yet -- see module docstring

    def expand(refs):
        out: set[str] = set()
        for ref in sorted(refs):
            if "*" in ref:
                out.update(fnmatch.filter(collected_node_ids, ref))
            else:
                out.update(
                    node
                    for node in collected_node_ids
                    if node == ref or node.startswith(ref + "::") or node.startswith(ref + "[")
                )
        return out

    # D-12: the gate's own two execution legs never go into the child run.
    enforced = expand(enforced_refs) - SELF_EXECUTING_LEGS
    exempt = expand(exempt_refs) - enforced - SELF_EXECUTING_LEGS
    assert enforced or exempt, f"no nodes expanded from refs {sorted(enforced_refs | exempt_refs)}"
    # A-02: slow-marked nodes, read from source, run in their own guarded chunks.
    slow = _slow_marked_node_ids(enforced | exempt)

    if enforced:
        result = _run_pytest_node_chunks(enforced, slow_ids=slow)
        assert not result["timed_out"], _timed_out_message(result["timed_out"], result["timed_out_guards"])
        assert not result["incomplete"], _incomplete_message(result["incomplete"])
        output = result["output"]
        summary = result["totals"]
        tail = output[-4000:]
        skipped_lines = _skipped_report_lines(output)

        assert summary["failed"] == 0, f"substitute node(s) failed:\n{tail}"
        assert summary["errors"] == 0, f"substitute node(s) errored:\n{tail}"
        assert summary["deselected"] == 0, f"cited substitute node(s) were deselected and never ran:\n{tail}"
        assert summary["skipped"] == 0, (
            "substitute node(s) skipped -- a skip is NOT proof of coverage; pick "
            "a different substitute, record 'DEFERRED — no substitute coverage', "
            "or -- only if the substitute genuinely cannot run in CI -- declare it "
            f"with '{CI_EXEMPT_MARKER} <reason>' in the annotation:\n"
            + "\n".join(skipped_lines)
            + f"\n{tail}"
        )
        assert summary["passed"] >= 1, f"substitute run collected nothing:\n{tail}"

    if exempt:
        # Declared CI-exempt: a skip is permitted and expected HERE, and only
        # here. Failures and errors are not, so a declaration cannot hide a
        # broken substitute -- it only records that CI does not prove this one.
        result = _run_pytest_node_chunks(exempt, slow_ids=slow)
        assert not result["timed_out"], _timed_out_message(result["timed_out"], result["timed_out_guards"])
        assert not result["incomplete"], _incomplete_message(result["incomplete"])
        output = result["output"]
        summary = result["totals"]
        tail = output[-4000:]
        assert summary["failed"] == 0, f"CI-exempt substitute node(s) FAILED:\n{tail}"
        assert summary["errors"] == 0, f"CI-exempt substitute node(s) ERRORED:\n{tail}"
        assert summary["deselected"] == 0, f"CI-exempt substitute node(s) were deselected and never ran:\n{tail}"
        assert summary["passed"] + summary["skipped"] >= 1, (
            f"CI-exempt substitute run collected nothing:\n{tail}"
        )


def _write_scratch_tests(tmp_path, name, bodies):
    path = tmp_path / name
    path.write_text(
        "import time\n\n"
        + "".join(f"def test_{i}():\n    {body}\n\n" for i, body in enumerate(bodies))
    )
    return [f"{path}::test_{i}" for i in range(len(bodies))]


def test_citation_runner_splits_nodes_into_bounded_chunks_and_sums(tmp_path):
    """261201-uat-citation-batch-near-fixed-timeout: the citation gate must not
    run the whole corpus under ONE fixed timeout. Nodes are split into chunks of
    at most ``chunk_size``, each chunk is its own subprocess with its own hang
    guard, and the counts are summed across chunks."""
    nodes = []
    for name in ("test_a_scratch.py", "test_b_scratch.py", "test_c_scratch.py"):
        nodes += _write_scratch_tests(tmp_path, name, ["assert True", "assert True"])
    result = _run_pytest_node_chunks(nodes, chunk_size=2, timeout=120)
    assert result["chunks"] == 3
    assert result["totals"]["passed"] == 6
    assert result["totals"]["failed"] == 0
    assert result["timed_out"] == []


def test_citation_runner_names_the_nodes_of_a_chunk_that_hangs(tmp_path):
    """A chunk that exceeds its hang guard is reported by its node IDs instead
    of raising TimeoutExpired, and the other chunks still run and count."""
    slow = _write_scratch_tests(tmp_path, "test_slow_scratch.py", ["time.sleep(30)"])
    fast = _write_scratch_tests(tmp_path, "test_fast_scratch.py", ["assert True"])
    result = _run_pytest_node_chunks(slow + fast, chunk_size=1, timeout=8)
    assert result["timed_out"] == [sorted(slow)]
    assert result["totals"]["passed"] == 1


def test_citation_runner_flags_a_chunk_that_dies_without_a_summary(tmp_path):
    """244-REVIEW CR-01: a chunk whose subprocess dies before printing a pytest
    summary (os._exit, SIGSEGV, OOM-kill, INTERNALERROR) must not be hidden by
    the chunks that passed. Every chunk has to account for every node it was
    sent, and the report names the chunk index and its first nodes."""
    ok_a = _write_scratch_tests(tmp_path, "test_a_scratch.py", ["assert True"])
    dies = _write_scratch_tests(
        tmp_path, "test_b_scratch.py", ["__import__('os')._exit(0)"]
    )
    ok_c = _write_scratch_tests(tmp_path, "test_c_scratch.py", ["assert True"])
    result = _run_pytest_node_chunks(ok_a + dies + ok_c, chunk_size=2, timeout=120)
    assert result["chunks"] == 2
    assert result["timed_out"] == []
    assert len(result["incomplete"]) == 1
    message = _incomplete_message(result["incomplete"])
    assert "chunk 0" in message
    assert ok_a[0] in message
    assert dies[0] in message


def test_substitute_gate_asserts_every_chunk_is_complete():
    """Both legs of the gate must refuse an incomplete chunk, not just a hung one."""
    import inspect

    src = inspect.getsource(test_substitute_nodes_pass)
    assert src.count('assert not result["incomplete"]') == 2


def test_substitute_gate_uses_the_chunked_runner():
    """The enforced and CI-exempt legs both go through the chunked runner, so
    the corpus can grow without hitting a single fixed wall-clock budget."""
    import inspect

    src = inspect.getsource(test_substitute_nodes_pass)
    assert src.count("_run_pytest_node_chunks(") == 2
    assert "_run_pytest_nodes(enforced)" not in src
    assert "_run_pytest_nodes(exempt)" not in src


def test_child_run_selects_slow_cited_nodes(tmp_path):
    """SECG-05 / D-11: the citation child run must select a cited node even when
    the active ``addopts`` deselects ``slow``. The scratch ``pytest.ini`` makes
    ``-m "not slow"`` actually apply to the scratch file (260-RESEARCH Pitfall 5:
    a bare tmp_path file has no rootdir config, so it would pass either way)."""
    (tmp_path / "pytest.ini").write_text(
        '[pytest]\naddopts = -m "not slow"\nmarkers =\n    slow: slow\n'
    )
    scratch = tmp_path / "test_slow_scratch.py"
    scratch.write_text("import pytest\n\n\n@pytest.mark.slow\ndef test_s():\n    assert True\n")
    result = _run_pytest_node_chunks([f"{scratch}::test_s"], timeout=60)
    assert result["totals"]["deselected"] == 0, result["output"][-2000:]
    assert result["totals"]["passed"] == 1, result["output"][-2000:]
    assert result["incomplete"] == [], _incomplete_message(result["incomplete"])


def test_deselected_is_a_counted_failure():
    """SECG-05 / D-11: a deselected cited node is a counted outcome that both
    legs of the gate assert is zero, not an accounting-only outcome that lets
    the chunk look complete while the node never ran."""
    import inspect

    assert "deselected" not in ACCOUNTING_ONLY_PATTERNS
    assert set(ACCOUNTING_ONLY_PATTERNS) == {"xfailed", "xpassed"}
    summary = parse_pytest_summary("1 passed, 1 deselected in 0.01s")
    assert summary["deselected"] == 1
    assert summary["passed"] == 1
    src = inspect.getsource(test_substitute_nodes_pass)
    assert src.count('summary["deselected"] == 0') == 2


def test_self_executing_legs_are_exactly_the_two_self_legs(collected_node_ids):
    """SECG-05 / D-12: the gate's own two execution legs are pinned out of the
    child run (the substitute leg would recurse; the vitest leg runs itself).
    The pin is exactly those two ids, and both must still be collected, so a
    rename or an added id turns this red instead of silently widening it."""
    import inspect

    assert SELF_EXECUTING_LEGS == frozenset(
        {
            "tests/test_uat_disposition_integrity.py::test_substitute_nodes_pass",
            "tests/test_uat_disposition_integrity.py::test_vitest_substitute_nodes_pass",
        }
    )
    assert SELF_EXECUTING_LEGS <= collected_node_ids, sorted(SELF_EXECUTING_LEGS - collected_node_ids)
    src = inspect.getsource(test_substitute_nodes_pass)
    assert src.count("- SELF_EXECUTING_LEGS") == 2


def test_slow_cited_nodes_run_in_their_own_chunks():
    """SECG-05 / A-02: slow-marked cited nodes run in per-file chunks under
    SLOW_CITATION_CHUNK_TIMEOUT; every other node stays in chunks of at most
    CITATION_CHUNK_SIZE under the 180 s hang guard. Every node is planned
    exactly once."""
    fast = [f"tests/test_fast_{f}.py::test_{i}" for f in "ab" for i in range(600)]
    slow = [
        "tests/test_fast_a.py::test_slow_one",
        "tests/test_slow_x.py::test_slow_two",
        "tests/test_slow_x.py::test_slow_three",
        "tests/test_slow_y.py::test_slow_four[p]",
    ]
    plan = _plan_citation_chunks(fast + slow, set(slow))
    planned = [node for _kind, chunk, _guard in plan for node in chunk]
    assert sorted(planned) == sorted(fast + slow)
    slow_chunks = [(chunk, guard) for kind, chunk, guard in plan if kind == "slow"]
    fast_chunks = [(chunk, guard) for kind, chunk, guard in plan if kind == "fast"]
    assert len(slow_chunks) + len(fast_chunks) == len(plan)
    assert sorted(n for chunk, _ in slow_chunks for n in chunk) == sorted(slow)
    for chunk, guard in slow_chunks:
        assert guard == SLOW_CITATION_CHUNK_TIMEOUT
        assert len({n.split("::")[0] for n in chunk}) == 1, chunk
    assert len(slow_chunks) == 3
    for chunk, guard in fast_chunks:
        assert guard == CITATION_CHUNK_TIMEOUT
        assert len(chunk) <= CITATION_CHUNK_SIZE
        assert not set(chunk) & set(slow)
    assert SLOW_CITATION_CHUNK_TIMEOUT >= 300


def test_slow_cited_nodes_are_found_from_source():
    """A-02: the slow set is read from the markers at run time (a child
    ``--collect-only -m slow``), never a hand list."""
    import inspect

    slow_node = "tests/test_connector_target_shape.py::test_syft_registry_model_matches_real_syft"
    fast_node = "tests/test_uat_series_format.py::test_negative_control_canonical_line_passes"
    assert _slow_marked_node_ids({slow_node, fast_node}) == {slow_node}
    src = inspect.getsource(test_substitute_nodes_pass)
    assert "_slow_marked_node_ids(" in src
    assert src.count("slow_ids=slow") == 2


def test_fast_chunk_guard_is_still_180():
    """A-02: the fast-chunk hang guard is not loosened to make room for slow nodes."""
    assert CITATION_CHUNK_TIMEOUT == 180
    assert CITATION_CHUNK_SIZE == 500


def test_non_vacuity_demonstration_existence_vs_execution(tmp_path):
    """The flagship non-vacuity proof (168-02-PLAN.md Task 2): construct a
    synthetic scratch test file representing a substitute node that EXISTS
    but is deliberately made to FAIL, and a second node reference that does
    not exist at all. Demonstrate:

      1. the existence check (find_unresolvable_node_refs) flags the
         nonexistent node but NOT the existing-but-failing one (existence
         alone cannot see failure -- this is exactly why a second,
         execution-based check is required); and
      2. the execution check (parse_pytest_summary on a real subprocess
         run) flags the existing-but-failing node.

    Together these prove neither check alone is sufficient and both are
    necessary -- the core claim of the fabrication_hardening block."""
    scratch = tmp_path / "test_scratch_fail.py"
    scratch.write_text(
        "def test_deliberately_fails():\n"
        "    assert False, 'synthetic failure for non-vacuity proof'\n"
    )
    existing_but_failing = f"{scratch}::test_deliberately_fails"
    nonexistent = "tests/test_does_not_exist_synthetic_168_02.py::test_nope"

    synthetic_node_id_set = {existing_but_failing}  # the failing node DOES exist/collect

    synthetic_doc = [
        "### UAT-8-01: Existing but failing\n",
        f"**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP (DEFERRED — covered by {existing_but_failing})\n",
        "### UAT-8-02: Nonexistent\n",
        f"**Result:** - [ ] PASS  - [ ] FAIL  - [x] SKIP (DEFERRED — covered by {nonexistent})\n",
    ]

    existence_violations = find_unresolvable_node_refs(synthetic_doc, synthetic_node_id_set)
    # Existence check: only the nonexistent node is flagged. The
    # existing-but-failing node resolves fine -- existence alone is blind
    # to it, which is exactly the gap the execution check closes.
    assert existence_violations == [(4, "UAT-8-02", nonexistent)]

    rc, output = _run_pytest_nodes({existing_but_failing})
    summary = parse_pytest_summary(output)
    # Execution check: the existing-but-resolvable node is caught here.
    assert summary["failed"] == 1, (
        "expected the deliberately-failing synthetic node to be caught by "
        f"the execution check (rc={rc}):\n{output[-2000:]}"
    )


def test_non_vacuity_skipped_substitute_is_flagged(tmp_path):
    """Constraint 5 scenario: 'a deferral naming a node that exists but is
    skipped.' Proves a @pytest.mark.skip substitute is NOT accepted as
    coverage -- the exact hole an exit-code-only check would miss."""
    scratch = tmp_path / "test_scratch_skip.py"
    scratch.write_text(
        "import pytest\n\n"
        "@pytest.mark.skip(reason='synthetic skip for non-vacuity proof')\n"
        "def test_deliberately_skipped():\n"
        "    assert True\n"
    )
    node = f"{scratch}::test_deliberately_skipped"
    rc, output = _run_pytest_nodes({node})
    summary = parse_pytest_summary(output)
    assert rc == 0, "a skip-only run is expected to exit 0 -- proving exit code alone is insufficient"
    assert summary["skipped"] == 1, f"expected the synthetic skip to be detected:\n{output[-2000:]}"
    skipped_lines = _skipped_report_lines(output)
    assert skipped_lines, "expected a SKIPPED report line naming the node and its reason"
    # pytest's -rA "SKIPPED [1] <path>:<line>: <reason>" line names the file
    # and reason, not the bare test name -- assert on what it actually emits.
    assert "test_scratch_skip.py" in skipped_lines[0]
    assert "synthetic skip for non-vacuity proof" in skipped_lines[0]


def test_non_vacuity_passing_substitute_is_not_flagged():
    """Constraint 5 scenario: 'a well-formed deferral naming a real passing
    node.' Positive control -- proves the execution check does NOT
    false-positive on a genuinely healthy substitute."""
    node = "tests/test_uat_series_format.py::test_negative_control_canonical_line_passes"
    _rc, output = _run_pytest_nodes({node})
    summary = parse_pytest_summary(output)
    assert summary["failed"] == 0
    assert summary["errors"] == 0
    assert summary["skipped"] == 0
    assert summary["passed"] == 1


# ---------------------------------------------------------------------------
# D-05 (Task 2): vitest execution dispatcher + non-vacuity proof.
#
# Each scratch file below is written into a directory under tmp_path shaped
# as `<tmp_path>/src/__tests__/*.test.tsx` -- the same relative layout
# vitest.config.ts's `include` glob (`src/**/__tests__/**/*.test.tsx`)
# matches in the real dashboard tree -- then run with `--root <tmp_path>`,
# so the dashboard's own jsdom/react vitest config applies to a fully
# synthetic, throwaway tree without touching the real dashboard source.
# ---------------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.skipif(not VITEST_TOOLCHAIN_AVAILABLE, reason=VITEST_SKIP_REASON)
def test_vitest_non_vacuity_passing_substitute_is_not_flagged(tmp_path):
    """Positive control -- a genuinely passing vitest test is not flagged."""
    scratch_dir = tmp_path / "src" / "__tests__"
    scratch_dir.mkdir(parents=True)
    (scratch_dir / "scratch_pass.test.tsx").write_text(
        'import { describe, it, expect } from "vitest"\n'
        'describe("scratch", () => {\n'
        '  it("passes for real", () => { expect(1).toBe(1) })\n'
        "})\n"
    )
    summary, output = _run_vitest_nodes(
        [("src/__tests__/scratch_pass.test.tsx", "passes for real")], root=tmp_path
    )
    assert summary["failed"] == 0, output
    assert summary["skipped"] == 0, output
    assert summary["passed"] == 1, output


@pytest.mark.slow
@pytest.mark.skipif(not VITEST_TOOLCHAIN_AVAILABLE, reason=VITEST_SKIP_REASON)
def test_vitest_non_vacuity_skipped_substitute_is_flagged(tmp_path):
    """Constraint mirror of test_non_vacuity_skipped_substitute_is_flagged:
    an it.skip() substitute must NOT count as proof of coverage."""
    scratch_dir = tmp_path / "src" / "__tests__"
    scratch_dir.mkdir(parents=True)
    (scratch_dir / "scratch_skip.test.tsx").write_text(
        'import { describe, it, expect } from "vitest"\n'
        'describe("scratch", () => {\n'
        '  it.skip("deliberately skipped", () => { expect(1).toBe(2) })\n'
        "})\n"
    )
    summary, output = _run_vitest_nodes(
        [("src/__tests__/scratch_skip.test.tsx", "deliberately skipped")], root=tmp_path
    )
    assert summary["skipped"] == 1, (
        f"a skip must never count as proof of coverage, exactly like the pytest leg:\n{output}"
    )
    assert summary["passed"] == 0, output


@pytest.mark.slow
@pytest.mark.skipif(not VITEST_TOOLCHAIN_AVAILABLE, reason=VITEST_SKIP_REASON)
def test_vitest_non_vacuity_failing_substitute_is_flagged(tmp_path):
    """A deliberately-failing vitest test is caught by the execution leg,
    exactly like the pytest existing-but-failing non-vacuity proof."""
    scratch_dir = tmp_path / "src" / "__tests__"
    scratch_dir.mkdir(parents=True)
    (scratch_dir / "scratch_fail.test.tsx").write_text(
        'import { describe, it, expect } from "vitest"\n'
        'describe("scratch", () => {\n'
        '  it("deliberately fails", () => { expect(1).toBe(2) })\n'
        "})\n"
    )
    summary, output = _run_vitest_nodes(
        [("src/__tests__/scratch_fail.test.tsx", "deliberately fails")], root=tmp_path
    )
    assert summary["failed"] == 1, output


@pytest.mark.slow
@pytest.mark.skipif(not VITEST_TOOLCHAIN_AVAILABLE, reason=VITEST_SKIP_REASON)
def test_vitest_substitute_nodes_pass(uat_series_lines):
    """Vitest analogue of test_substitute_nodes_pass (D-05). Deduplicates
    every named vitest substitute across the real document and runs them in
    ONE subprocess, asserting a clean pass -- failed==0, skipped==0,
    passed>=1.

    205-06: NO LONGER VACUOUS. This docstring previously read "Vacuous today
    (zero vitest citations exist until 169-06 spends this capability)" -- and
    that was measured with this module's own SKIP-only extractor, which could
    not see the 4 real vitest citations the corpus has carried since Series
    193 (UAT-193-01/-02/-05/-08, ConnectorsPanel.test.tsx). The claim was
    true of the guard's view and false of the document. See
    iter_coverage_citations()."""
    refs = sorted(
        {
            ref
            for _, _, _, refs in iter_coverage_citations(uat_series_lines)
            for ref in refs
            if VITEST_REF_RE.fullmatch(ref)
        }
    )
    if not refs:
        return  # nothing to execute yet -- see module docstring

    pairs = [
        (_dashboard_relative_path(file_part), name)
        for file_part, name in (parse_vitest_ref(r) for r in refs)
    ]
    summary, output = _run_vitest_nodes(pairs)
    # 220-01: print the self-diagnosing census lines unconditionally (visible
    # locally with `-rP`) so a passing run still shows the warning census --
    # the next occurrence of a failure diagnoses itself from CI output alone.
    diag_lines = [
        line
        for line in output.splitlines()
        if line.startswith("[205-06]") or line.startswith("[220-01]")
    ]
    if diag_lines:
        print("\n".join(diag_lines[-2:]))
    # 220-01 (D-08): NO act() regression guard was added here. 10/10 local
    # D-10 runs showed zero "not wrapped in act(" warnings, but the planned
    # mutation-proof (temporarily remove one executive test's `await
    # waitFor(...)` and confirm the node goes red) did NOT turn the batch
    # red -- not with an immediately-resolving mocked fetchApi, and not with
    # a 20ms-delayed one either. React 19 + @testing-library/react 16's
    # act-environment and this component's own `cancelled`-flag guard
    # (executive.tsx:232-250) together mean no observable React warning is
    # producible from this effect in this toolchain regardless of whether
    # the fetch is awaited -- see 220-diag/DIAGNOSIS.md "## Mutation-proof
    # attempt (act() guard NOT added)" for both mutation attempts and their
    # outputs. Adding an assertion that cannot be demonstrated to fail on the
    # defect it claims to catch would be a tautology, not a guard, so it is
    # deliberately left out; the fetchApi mock + awaited settlement in the
    # three executive-*.test.tsx files is kept anyway as a correctness-hygiene
    # fix (D-08), independent of whether this gate can detect its absence.
    assert summary["failed"] == 0, f"vitest substitute node(s) failed:\n{output[-4000:]}"
    assert summary["skipped"] == 0, (
        "vitest substitute node(s) skipped -- a skip is NOT proof of coverage; pick a "
        f"different substitute or record 'DEFERRED — no substitute coverage' instead:\n"
        f"{output[-4000:]}"
    )
    assert summary["passed"] >= 1, f"vitest substitute run collected nothing:\n{output[-4000:]}"
