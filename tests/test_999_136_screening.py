"""999.136 member screening gate (Phase 260, SECG-06, D-13/D-14).

Every todo under ``.planning/todos/{pending,completed}/`` whose frontmatter ``owner:`` is
``"999.136"`` must carry a security-screening verdict in its frontmatter:

    security_screening: sensitive | not-sensitive
    screened: YYYY-MM-DD
    screening_reason: <one generic sentence>

The member set is regenerated from the todo files on every run, never from a hand list. The
owner is read with the backlog gate's own regex reader (``_frontmatter`` / ``_owner_of``),
not ``yaml.safe_load``: an unquoted ``999.136`` would parse as a float.

The reason line is public text. It must stay generic: any new detail about a sensitive member
belongs in the untracked embargo ledger, never here or in the todo.
"""

from __future__ import annotations

import re
from pathlib import Path

from tests.test_backlog_reconciliation_gate import (
    TODOS_COMPLETED_DIR,
    TODOS_PENDING_DIR,
    _frontmatter,
    _owner_of,
)

UMBRELLA = "999.136"
VERDICTS = ("sensitive", "not-sensitive")

_SCREENING_RE = re.compile(r"^security_screening:[ \t]*(.*?)[ \t]*$", re.M)
_SCREENED_RE = re.compile(r"^screened:[ \t]*(.*?)[ \t]*$", re.M)
_REASON_RE = re.compile(r"^screening_reason:[ \t]*(.*?)[ \t]*$", re.M)
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _members(dirs: list[Path]) -> list[Path]:
    """Every todo in ``dirs`` whose frontmatter owner is the 999.136 umbrella."""
    found = []
    for d in dirs:
        for path in sorted(d.glob("*.md")):
            owner, _ = _owner_of(path.read_text(encoding="utf-8", errors="replace"))
            if owner == UMBRELLA:
                found.append(path)
    return found


def _verdict_problems(text: str) -> list[str]:
    """Problems with one member's screening fields; empty when the verdict is complete."""
    fm = _frontmatter(text)
    if fm is None:
        return ["has no frontmatter"]
    problems = []
    for key, rx, valid in (
        ("security_screening", _SCREENING_RE, lambda v: v in VERDICTS),
        ("screened", _SCREENED_RE, lambda v: bool(_DATE_RE.match(v))),
        ("screening_reason", _REASON_RE, lambda v: bool(v.strip(" \"'"))),
    ):
        values = rx.findall(fm)
        if len(values) != 1:
            problems.append(f"has {len(values)} {key}: lines (exactly one required)")
        elif not valid(values[0]):
            problems.append(f"{key} value {values[0]!r} is not valid")
    return problems


def _screening_offenders(dirs: list[Path]) -> list[str]:
    offenders = []
    for path in _members(dirs):
        for problem in _verdict_problems(path.read_text(encoding="utf-8", errors="replace")):
            offenders.append(f"{path.parent.name}/{path.name}: {problem}")
    return offenders


REAL_DIRS = [TODOS_PENDING_DIR, TODOS_COMPLETED_DIR]


def test_999_136_members_found():
    members = _members(REAL_DIRS)
    assert len(members) >= 1, (
        f"no todo with owner \"{UMBRELLA}\" found under {REAL_DIRS}: the screening gate "
        "would pass vacuously"
    )


def test_every_999_136_member_has_a_screening_verdict():
    offenders = _screening_offenders(REAL_DIRS)
    assert not offenders, (
        f"{len(offenders)} 999.136 member problem(s); add security_screening "
        f"({' | '.join(VERDICTS)}), screened: YYYY-MM-DD and a generic screening_reason "
        "to each todo's frontmatter:\n" + "\n".join(offenders)
    )


def _write(path: Path, frontmatter: str) -> None:
    path.write_text(f"---\n{frontmatter}---\n\n# body\n\nowner: \"{UMBRELLA}\"\n", encoding="utf-8")


def test_screening_gate_can_fail(tmp_path):
    pending = tmp_path / "pending"
    pending.mkdir()
    _write(pending / "unscreened.md", f'title: x\nowner: "{UMBRELLA}"\n')
    _write(
        pending / "screened.md",
        f'title: y\nowner: "{UMBRELLA}"\nsecurity_screening: not-sensitive\n'
        "screened: 2026-12-09\nscreening_reason: correctness only.\n",
    )
    _write(pending / "bad-verdict.md", f'owner: "{UMBRELLA}"\nsecurity_screening: maybe\n'
           "screened: 2026-12-09\nscreening_reason: x.\n")
    _write(pending / "other-owner.md", 'owner: "999.130"\n')
    offenders = _screening_offenders([pending])
    names = {o.split(":", 1)[0] for o in offenders}
    assert names == {"pending/unscreened.md", "pending/bad-verdict.md"}, offenders
    assert len([o for o in offenders if o.startswith("pending/unscreened.md")]) == 3


def test_dropping_the_verdict_from_a_real_member_turns_the_gate_red(tmp_path):
    """D-19: a real member's text with its security_screening line removed is reported."""
    members = _members(REAL_DIRS)
    assert members
    real = members[0]
    text = real.read_text(encoding="utf-8")
    stripped = _SCREENING_RE.sub("", text, count=1)
    d = tmp_path / "pending"
    d.mkdir()
    (d / real.name).write_text(stripped, encoding="utf-8")
    offenders = _screening_offenders([d])
    assert any("security_screening" in o for o in offenders), offenders
