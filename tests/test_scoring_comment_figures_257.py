"""Phase 257 SCORE-22 (D-08 / D-30): scoring comments stop quoting figures other code owns.

``quirk/intelligence/scoring.py`` said the weight sum "is 275.0 BY DESIGN" long after
the real sum moved (the expected sum lives in ``tests/test_score_weights_invariant.py``),
and ``quirk/intelligence/evidence.py`` cited ``foo.py:NNN`` line numbers that had drifted
or pointed at a file that no longer holds the code. A copied figure in a comment cannot be
kept true by anything, so this guard forbids two shapes in those two modules' comments
and docstrings:

* a weight-sum literal: ``sum is <number>``
* a file-and-line citation: ``<name>.py:<digits>``

Name the symbol instead (``quirk.reports.technical`` ``inv_eps`` filter, not
``technical.py:88``). A bare ``:412``-style reference without a file name is not matched.

The checker is run against a fixture string first (negative control): a guard that can
only pass proves nothing.
"""
from __future__ import annotations

import io
import pathlib
import re
import tokenize
from typing import List, Tuple

_REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
_GUARDED = (
    _REPO_ROOT / "quirk" / "intelligence" / "scoring.py",
    _REPO_ROOT / "quirk" / "intelligence" / "evidence.py",
)

_PATTERNS = (
    ("weight-sum literal", re.compile(r"sum is \d+(\.\d+)?", re.IGNORECASE)),
    ("file:line citation", re.compile(r"\b[\w/.-]+\.py:\d+")),
)


def _comment_and_docstring_text(source: str) -> List[Tuple[int, str]]:
    """Return (line number, text) for every comment and every string-literal line.

    String tokens are included as a whole (docstrings count as comments for this
    guard); a string literal that is not a docstring rarely carries a file:line
    citation, and if one does it is just as stale.
    """
    out: List[Tuple[int, str]] = []
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type == tokenize.COMMENT:
            out.append((tok.start[0], tok.string))
        elif tok.type == tokenize.STRING:
            for offset, line in enumerate(tok.string.splitlines()):
                out.append((tok.start[0] + offset, line))
    return out


def find_violations(source: str) -> List[Tuple[int, str, str]]:
    """Return (line, pattern name, text) for each forbidden figure in comments/docstrings."""
    hits: List[Tuple[int, str, str]] = []
    for lineno, text in _comment_and_docstring_text(source):
        for name, pattern in _PATTERNS:
            if pattern.search(text):
                hits.append((lineno, name, text.strip()))
    return hits


def test_negative_control_checker_flags_both_patterns() -> None:
    fixture = (
        "# These weights: their sum is 275.0 BY DESIGN.\n"
        "x = 1  # mirrors foo.py:12\n"
        'def f():\n    """See quirk/reports/technical.py:88."""\n'
    )
    hits = find_violations(fixture)
    names = {(line, name) for line, name, _ in hits}
    assert (1, "weight-sum literal") in names
    assert (2, "file:line citation") in names
    assert (4, "file:line citation") in names
    # A bare ":412" reference and a symbol name are not violations.
    assert find_violations("# see _aggregate_headline (was :412)\n") == []


def test_scoring_and_evidence_comments_quote_no_owned_figures() -> None:
    report = []
    for path in _GUARDED:
        source = path.read_text(encoding="utf-8")
        for lineno, name, text in find_violations(source):
            report.append(f"{path.relative_to(_REPO_ROOT)}:{lineno}: {name}: {text}")
    assert not report, (
        "Comments must name the symbol that owns a figure, not copy the figure "
        "(Phase 257 D-30):\n" + "\n".join(report)
    )
