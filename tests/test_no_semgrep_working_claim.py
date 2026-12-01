"""Standing guard: no tracked public doc carries the stale Semgrep registry-ruleset claim.

Phase 235 D-02/D-15 required every doc that presented Semgrep source scanning to
disclose that the ``p/cryptography`` registry pack no longer existed. Phase 242
(D-18) replaced that pack with a bundled offline ruleset, so the disclosure itself
is now the stale claim. What this checks:

* **Scan set.** Git-TRACKED ``*.md`` under README.md, docs and
  quantum-chaos-enterprise-lab, via ``git ls-files`` (never a recursive glob,
  which reaches gitignored trees). Exclusions are listed in ``EXCLUDED``.
* **Flagged line.** Contains ``p/cryptography``, or pairs ``semgrep`` / ``source``
  / ``ruleset`` with stale registry-defect wording (known defect, HTTP 404,
  registry pack or ruleset, "ruleset unavailable") within 120 characters.
* **Accepted.** The honest exit-7 wording ("the bundled ruleset could not be
  loaded by this semgrep") carries none of the stale phrases and is not flagged.
* **Scan-set limits.** Tracked ``*.md`` only. Dashboard copy, CLI help text
  and report templates are NOT scanned.
* **Floors.** A scan that sees nothing fails rather than passes.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from tests.cli_helpers import run_fork_safe

REPO = Path(__file__).resolve().parent.parent
ROOTS = ("README.md", "docs", "quantum-chaos-enterprise-lab")

EXCLUDED = {
    "docs/UAT-SERIES.md": "test record; dispositions owned by the UAT plan",
    "docs/uat-coverage-gaps.md": "generated from UAT-SERIES.md",
    "docs/error-codes.md": "generated from quirk/errors.py; INSTALL-008 is 'semgrep not found', not a capability claim",
    "CHANGELOG.md": "history, and outside the roots",
}

_SUBJECT = r"(?:semgrep|source|ruleset)"
_STALE = (
    r"(?:known defects?|http 404|registry (?:pack|ruleset)|"
    r"ruleset (?:is )?unavailable|ruleset unavailable since)"
)
STALE_RE = re.compile(
    rf"p/cryptography|{_SUBJECT}.{{0,120}}{_STALE}|{_STALE}.{{0,120}}{_SUBJECT}", re.I
)

KV_SENTENCE = "Key Vault key scanning has a known defect and currently records no keys"

# Measured on git ls-files at HEAD cc715e5e: 61 tracked *.md in the scan set,
# 76 lines mentioning semgrep. Floors sit a little below.
FILE_FLOOR = 40
SEMGREP_LINE_FLOOR = 30


def tracked_md() -> list[Path]:
    git = shutil.which("git") or "/usr/bin/git"
    r = run_fork_safe([git, "-C", str(REPO), "ls-files", "-z", "--", *ROOTS], check=True)
    out = []
    for p in r.stdout.split("\0"):
        if p.endswith(".md") and p not in EXCLUDED:
            out.append(REPO / p)
    return out


def stale_lines(lines: list[str]) -> list[int]:
    """Return 1-based numbers of lines carrying the stale registry-ruleset claim."""
    return [i + 1 for i, line in enumerate(lines) if STALE_RE.search(line)]


def _scan() -> tuple[dict[str, list[int]], int, int]:
    files = tracked_md()
    offenders: dict[str, list[int]] = {}
    semgrep_lines = 0
    for f in files:
        try:
            text = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        lines = text.splitlines()
        semgrep_lines += sum(1 for x in lines if re.search(r"\bsemgrep\b", x, re.I))
        bad = stale_lines(lines)
        if bad:
            offenders[f.relative_to(REPO).as_posix()] = bad
    return offenders, len(files), semgrep_lines


def test_no_doc_presents_p_cryptography_as_working():
    offenders, _, _ = _scan()
    assert not offenders, (
        "Stale registry-ruleset / p/cryptography claim about source scanning "
        f"(Phase 242 replaced it with a bundled offline ruleset): {offenders}"
    )


def test_readme_no_longer_claims_key_vault_defect():
    """CONN-01 (Phase 241): Key Vault keys are recorded, so the defect text must not return."""
    assert KV_SENTENCE not in (REPO / "README.md").read_text(encoding="utf-8")
    stale = ("currently records no keys", "currently emits no endpoints")
    for rel in (
        "README.md",
        "docs/connectors/azure.md",
        "docs/quirk-overview.md",
        "docs/operators-guide.md",
    ):
        text = (REPO / rel).read_text(encoding="utf-8")
        for s in stale:
            assert s not in text, f"{rel} still says {s!r}"


def test_guard_scan_is_not_vacuous():
    _, files, semgrep_lines = _scan()
    assert files >= FILE_FLOOR, f"only {files} files scanned"
    assert semgrep_lines >= SEMGREP_LINE_FLOOR, f"only {semgrep_lines} semgrep lines seen"


def test_detector_flags_registry_pack_name():
    assert stale_lines(["Semgrep `p/cryptography` finds crypto misuse", "other"]) == [1]


def test_detector_flags_known_defect_wording():
    assert stale_lines(["Known defect: the Semgrep ruleset is unavailable."]) == [1]
    assert stale_lines(["The source ruleset returns HTTP 404 since 5.28."]) == [1]


def test_detector_accepts_bundled_ruleset_claim():
    assert stale_lines(["QUIRK runs its bundled crypto ruleset with semgrep."]) == []


def test_detector_accepts_honest_exit_7_wording():
    line = "Failed means the bundled ruleset could not be loaded by this semgrep."
    assert stale_lines([line]) == []
