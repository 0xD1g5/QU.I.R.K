"""Phase 164 FIRSTRUN-03 / D-15: repo-wide doc-form gate.

This test converts UAT-161-07's manual `grep` step into a CI gate. The manual
form is precisely why four `labs/` copies of the nonexistent `quirk scan
--target ...` invocation survived that prior sweep — nobody re-ran the grep.
This module walks every git-tracked file, so a future reintroduction of a
nonexistent `quirk` invocation fails the build instead of waiting for the
next human-driven sweep.

No existing test in this repo walks the full set of git-tracked files
(`grep -rn "git ls-files" tests/ quirk/` returns zero matches at authoring
time). This module is a synthesis of two existing conventions rather than a
direct copy of either:
  - tests/test_hygiene.py's "collect all violations into a list, fail once
    with the whole list" shape.
  - tests/test_skip_registry.py's "allowlist as a visible in-file module-
    level constant" convention (EXEMPT_FILES / ALLOWED_* naming mirrors it).
The file-source mechanism (`git ls-files -z`, not `rglob`) has no in-repo
precedent — it is required because the sweep must reach every tracked file
regardless of extension (.md, .tsx, .js, .sh, extensionless files like
lab.sh), not just `.py` files under one directory.
"""
from __future__ import annotations

import functools
import re
import shutil
from pathlib import Path

import pytest
import yaml

from tests.cli_helpers import run_fork_safe

REPO_ROOT = Path(__file__).resolve().parent.parent

# Forbidden-form matcher (D-15, widened per Phase 164 planning-time discovery).
#
# The terminator alternation below MUST include a backtick and end-of-line,
# not just a space. A space-only matcher is the exact blind spot that hid
# docs/UAT-SERIES.md:13052 (`` `quirk scan` ``, backtick-terminated) from the
# first sweep of this very phase -- and it is the same class of hole as the
# manual UAT-161-07 grep that let four labs/ files survive undetected. A
# gate built to replace a leaky grep must not inherit its leak.
#
# The terminator MUST be required, never optional: without it,
# "quirk --targets-file" would match on the "--targets" prefix alone and the
# legitimate canonical invocation would be flagged repo-wide.
FORBIDDEN_RE = re.compile(r"quirk (scan|--targets)( |`|$)")

# Path prefixes whose historical text must stay verbatim. Each entry quotes
# the defect deliberately as a historical record, not a live instruction.
ALLOWED_PREFIXES: tuple[str, ...] = (
    # Historical release-notes prose; the whole directory records past fixes.
    "docs/release-notes/",
    # Source-review evidence and its action plan quote the defect verbatim.
    "docs/reviews/",
    # Review-evidence scripts and historical BACK-* backlog records.
    "docs/superpowers/",
    # Archived milestone/planning records (HORIZON.md, MILESTONES.md,
    # PROJECT.md, REQUIREMENTS.md, and archived .planning/milestones/*
    # summaries including the v5.12-phases/149-test-suite-triage/ set) that
    # quote the defect deliberately as history, per D-14's
    # ".planning/milestones/" exclusion generalised to all of ".planning/".
    ".planning/",
    # Superseded oracle; its own header declares it retained for historical
    # reference only.
    "quantum-chaos-enterprise-lab/expected_results_v3.md",
)

# Files exempt from the walk entirely: the gate necessarily contains its own
# needles (in FORBIDDEN_RE's pattern text and in this module's docstring/
# test bodies), so it must not scan itself.
EXEMPT_FILES = {"test_doc_command_forms.py"}

# Individual historical lines inside otherwise-swept files, keyed on exact
# stripped line TEXT (not line number -- line numbers in docs/UAT-SERIES.md
# shift every time a new UAT series is appended).
ALLOWED_LINES: tuple[tuple[str, str], ...] = (
    # UAT-161-07 recorded PASS (2026-08-25); D-16 forbids re-litigating or
    # editing an already-recorded-PASS case. These three lines document the
    # historical defect and its fix as part of that case's own evidence.
    (
        "docs/UAT-SERIES.md",
        '1. `grep -rn "quirk scan " docs/*.md src/dashboard/src` — expect no hits outside',
    ),
    (
        "docs/UAT-SERIES.md",
        "Note the review's traceback claim applies to `quirk --targets X` (argparse prefix-matches",
    ),
    (
        "docs/UAT-SERIES.md",
        "`--targets-file`), not to `quirk scan --targets X`, which fails cleanly with",
    ),
    # CHANGELOG.md historical release prose recording a PAST fix, not a live
    # instruction. Allowlisted by line (not by adding CHANGELOG.md to
    # ALLOWED_PREFIXES) so the rest of the changelog stays swept and future
    # release prose cannot smuggle in a live bad form.
    (
        "CHANGELOG.md",
        "- Five legacy `quirk scan` CLI references in `docs/UAT-SERIES.md` (lines 1526, 3866, 4772,",
    ),
    # UAT-281-05 exercises the refusal, so it must quote the refused forms.
    (
        "docs/UAT-SERIES.md",
        "1. From `quantum-chaos-enterprise-lab/`, run `./lab.sh up identity; echo rc=$?` and `./lab.sh up core; echo rc=$?`; both forms are refused.",
    ),
)


def _is_allowed_prefix(path: str) -> bool:
    return any(path.startswith(prefix) for prefix in ALLOWED_PREFIXES)


def _is_exempt_file(path: str) -> bool:
    return Path(path).name in EXEMPT_FILES


def _is_allowed_line(path: str, line_text: str) -> bool:
    return (path, line_text) in ALLOWED_LINES


def test_no_nonexistent_command_forms() -> None:
    """No unallowlisted tracked file instructs a nonexistent quirk invocation."""
    git = shutil.which("git")
    if not git:
        pytest.skip("git binary not available")
    result = run_fork_safe(
        [git, "-C", str(REPO_ROOT), "ls-files", "-z"],
        timeout=30,
    )
    assert result.returncode == 0, (
        f"git ls-files failed (rc={result.returncode}): {result.stderr!r}. "
        "This gate requires a git checkout to enumerate tracked files."
    )
    files = [p for p in result.stdout.split("\0") if p]
    assert files, (
        "git ls-files returned an empty file list — the sweep would pass "
        "vacuously. Refusing to report success on zero swept files."
    )

    violations: list[tuple[str, int, str, str]] = []

    for rel_path in files:
        if _is_allowed_prefix(rel_path) or _is_exempt_file(rel_path):
            continue

        abs_path = REPO_ROOT / rel_path
        try:
            text = abs_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        for lineno, line in enumerate(text.split("\n"), start=1):
            stripped = line.rstrip("\n")
            match = FORBIDDEN_RE.search(stripped)
            if not match:
                continue
            if _is_allowed_line(rel_path, stripped.strip()):
                continue
            violations.append((rel_path, lineno, match.group(0), stripped.strip()))

    if violations:
        formatted = "\n".join(
            f"  {path}:{lineno} [{needle}] {text}"
            for path, lineno, needle, text in violations
        )
        pytest.fail(
            "Found tracked file(s) instructing a nonexistent quirk invocation:\n"
            f"{formatted}\n\n"
            "Remediation: use `quirk --targets-file targets.txt` or "
            "`quirk --config <file>.yaml` instead. If the text is deliberate "
            "history, add its path prefix to ALLOWED_PREFIXES or the exact "
            "line to ALLOWED_LINES (with a reason) in "
            "tests/test_doc_command_forms.py."
        )


@pytest.mark.parametrize(
    "path",
    [
        "docs/release-notes/4.6.0.md",
        "docs/reviews/2026-08-24-functional-review-findings.md",
        "quantum-chaos-enterprise-lab/expected_results_v3.md",
    ],
)
def test_allowlisted_history_is_still_present(path: str) -> None:
    """The allowlist must be load-bearing, not decorative.

    If someone "helpfully" sanitises the historical record inside an
    allowlisted file, this test catches it — the allowlisted files must
    still genuinely contain the historical forbidden text they were
    allowlisted for.
    """
    abs_path = REPO_ROOT / path
    text = abs_path.read_text(encoding="utf-8", errors="replace")
    found = any(FORBIDDEN_RE.search(line) for line in text.split("\n"))
    assert found, (
        f"{path} no longer contains any forbidden-form text. It was "
        "allowlisted because it records history containing the defect — "
        "if the historical text was removed, remove the allowlist entry too."
    )


def test_matcher_detects_every_terminator_form() -> None:
    """Negative control: FORBIDDEN_RE must not be blind to any terminator.

    A space-only matcher would pass the backtick- and end-of-line-terminated
    cases below and is therefore forbidden. This is the exact defect class
    that hid docs/UAT-SERIES.md:13052 from the first sweep of this phase —
    a future editor who "simplifies" FORBIDDEN_RE back to space-suffixed
    substrings will get a failing test with this reason attached.
    """
    detected_cases = [
        "quirk scan --target localhost",  # space terminator (labs/ residue form)
        "5. `quirk scan` runs unchanged against an existing pre-v5.4 SQLite database",  # backtick terminator (UAT-SERIES.md:13052 form)
        "Run a scan first: quirk scan",  # end-of-line terminator
        "quirk --targets 127.0.0.1",  # space terminator, abbreviation form
        "the review's claim applies to `quirk --targets` here",  # backtick terminator
    ]
    for case in detected_cases:
        assert FORBIDDEN_RE.search(case), (
            f"FORBIDDEN_RE failed to detect a known-bad form: {case!r}"
        )

    not_detected_cases = [
        "quirk --targets-file targets.txt",  # canonical invocation — must NOT match
        "quirk --targets-file targets.txt --profile standard",
        "quirk --config config-lab-core.yaml",
        "quirk scanner",  # a word merely prefixed by "scan"
    ]
    for case in not_detected_cases:
        assert not FORBIDDEN_RE.search(case), (
            f"FORBIDDEN_RE over-matched a legitimate invocation: {case!r}"
        )


def test_findings_empty_state_command_is_real() -> None:
    """D-11: findings.tsx's locked empty-state command stays pinned against regression."""
    findings_tsx = REPO_ROOT / "src" / "dashboard" / "src" / "pages" / "findings.tsx"
    text = findings_tsx.read_text(encoding="utf-8")
    # 251 follow-up: the empty state points at New Scan, or the real
    # `quirk --config FILE` invocation for CLI users.
    # 251 UI review (5d7709c2) made "New Scan" a link, so match the rendered
    # phrase with the link in place and require it to target /scan/new.
    assert re.search(
        r'open <Link to="/scan/new"[^>]*>New Scan</Link> in the dashboard', text
    ), "findings.tsx must link 'New Scan' to /scan/new in its empty state"
    assert "quirk --config FILE" in text, (
        "findings.tsx must instruct the real quirk --config invocation"
    )
    assert "quirk scan" not in text, (
        "findings.tsx must not regress to the nonexistent quirk scan form"
    )


# ---------------------------------------------------------------------------
# Phase 281 LAB-13 / D-10..D-12: unsupported profile forms of `lab.sh up`.
#
# `lab.sh up` forwards its arguments to `docker compose up`, which takes
# services, never profiles, and has no --profile flag. The supported form is
# PROFILE_ARGS="--profile <x>" ./lab.sh up (plain ./lab.sh up for core).
# Profile and service sets are derived from the compose file at test time.
# ---------------------------------------------------------------------------
COMPOSE_PATH = REPO_ROOT / "quantum-chaos-enterprise-lab" / "docker-compose.yml"

# Files that exercise the refused form on purpose (this one, and the lab.sh
# refusal test). Kept separate from EXEMPT_FILES so the `quirk scan` rule
# still sweeps test_lab_up_positional.py.
LAB_UP_EXEMPT_FILES = {"test_doc_command_forms.py", "test_lab_up_positional.py"}

# `lab.sh up` (optionally path-prefixed), then the rest of that command: the
# tail stops at a backtick, &, ;, |, #, end of line, or a quote that does not
# open a quoted argument (so `up "identity"` is read, `"lab.sh up" x` is not).
LAB_UP_RE = re.compile(
    r"""lab\.sh[ \t]+up(?![\w-])(?P<tail>(?:[^`"'&;|#\n]|(?<=\s)"[\w.-]+"|(?<=\s)'[\w.-]+')*)"""
)
# `docker compose up` flags whose value is the next word.
_VALUE_FLAGS = frozenset(
    {"--profile", "--pull", "--scale", "--timeout", "-t", "--wait-timeout"}
)
_PROFILE_FLAG_RE = re.compile(r"(?:^|\s)--profile(?:=|\s|$)")


@functools.lru_cache(maxsize=1)
def _compose_profiles_and_services() -> tuple[frozenset[str], frozenset[str]]:
    data = yaml.safe_load(COMPOSE_PATH.read_text(encoding="utf-8"))
    services = frozenset(data["services"])
    profiles: set[str] = set()
    for svc in data["services"].values():
        profiles.update((svc or {}).get("profiles") or [])
    assert services and profiles, "compose file yielded no services/profiles"
    return frozenset(profiles), services


def unsupported_lab_up_words(
    line: str, profiles: frozenset[str], services: frozenset[str]
) -> list[str]:
    """Return the unsupported profile forms `lab.sh up` takes on this line."""
    found: list[str] = []
    for match in LAB_UP_RE.finditer(line):
        tail = match.group("tail")
        if _PROFILE_FLAG_RE.search(tail):
            found.append("--profile")
        skip_next = False
        for raw in tail.split():
            word = raw.rstrip(".,:)").strip("\"'")
            if skip_next:  # a flag's value; --profile is already reported once
                skip_next = False
                continue
            if word.startswith("-"):
                skip_next = word in _VALUE_FLAGS
                continue
            if word == "core" or (word in profiles and word not in services):
                found.append(word)
            elif word in profiles or word in services:
                continue
            else:
                break
    return found


def test_no_positional_profile_lab_up_forms() -> None:
    """No tracked file tells a reader to run `lab.sh up <profile>` or `--profile`."""
    git = shutil.which("git")
    if not git:
        pytest.skip("git binary not available")
    result = run_fork_safe([git, "-C", str(REPO_ROOT), "ls-files", "-z"], timeout=30)
    assert result.returncode == 0, f"git ls-files failed: {result.stderr!r}"
    files = [p for p in result.stdout.split("\0") if p]
    assert files, "git ls-files returned nothing; refusing to pass vacuously"
    profiles, services = _compose_profiles_and_services()

    violations: list[str] = []
    for rel_path in files:
        if (
            rel_path.endswith(".jsonl")
            or _is_allowed_prefix(rel_path)
            or Path(rel_path).name in LAB_UP_EXEMPT_FILES
        ):
            continue
        try:
            text = (REPO_ROOT / rel_path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for lineno, line in enumerate(text.split("\n"), start=1):
            if "lab.sh" not in line or _is_allowed_line(rel_path, line.strip()):
                continue
            words = unsupported_lab_up_words(line, profiles, services)
            if words:
                violations.append(f"  {rel_path}:{lineno}: {', '.join(words)}")

    if violations:
        pytest.fail(
            "Tracked file(s) use an unsupported profile form of `lab.sh up`:\n"
            + "\n".join(violations)
            + '\n\nUse PROFILE_ARGS="--profile <x>" ./lab.sh up '
            "(plain ./lab.sh up for core). Services such as "
            "`./lab.sh up tls-modern` stay allowed."
        )


def test_lab_up_matcher_negative_control() -> None:
    """Every form in the 281-04 behaviour list is classified correctly."""
    profiles, services = _compose_profiles_and_services()

    def m(line: str) -> list[str]:
        return unsupported_lab_up_words(line, profiles, services)

    assert m("cd quantum-chaos-enterprise-lab && ./lab.sh up identity") == ["identity"]
    assert m("`./lab.sh up kerberos saml`") == ["kerberos", "saml"]
    assert m("`./lab.sh up core` running") == ["core"]
    assert m("./lab.sh up tls-modern") == []
    assert m("./lab.sh up postgres-tls") == []
    assert m("./lab.sh up --build") == []
    assert m("./lab.sh up --pull always") == []
    assert m('PROFILE_ARGS="--profile identity" ./lab.sh up') == []
    assert m("lab.sh up --profile tls") == ["--profile"]
    assert m("./lab.sh up --profile <name>") == ["--profile"]
    assert m("./lab.sh up --profile=email") == ["--profile"]
    assert m("./lab.sh up --build --profile email") == ["--profile"]
    assert m("./lab.sh down && ./lab.sh up --profile broker") == ["--profile"]
    assert m("lab.sh up identity") == ["identity"]
    assert m("quantum-chaos-enterprise-lab/lab.sh up identity") == ["identity"]
    assert m('`./lab.sh up` with `PROFILE_ARGS="--profile saml"`') == []
    assert m('./lab.sh up && PROFILE_ARGS="--profile pki" ./lab.sh up') == []
    assert m("./lab.sh up starts the 10 core services") == []
    assert m("./lab.sh up <profile>") == []
    # 281 review IN-01: flag values and quoted words.
    assert m("./lab.sh up --pull always identity") == ["identity"]
    assert m("./lab.sh up --pull=always identity") == ["identity"]
    assert m("./lab.sh up --build --scale tls-modern=2 --timeout 5 -t 5 identity") == ["identity"]
    assert m("./lab.sh up --wait --wait-timeout 60 core") == ["core"]
    assert m('./lab.sh up "identity"') == ["identity"]
    assert m("./lab.sh up 'kerberos' \"saml\"") == ["kerberos", "saml"]
    assert m("./lab.sh up \"tls-modern\"") == []
    assert m("subprocess.run(['./lab.sh up', 'identity'])") == []
    assert m('"./lab.sh up" starts identity') == []
    assert m('echo "run ./lab.sh up" identity') == []


# ---------------------------------------------------------------------------
# Phase 281 verification gap: unknown profile names.
#
# Compose ignores a profile that no service declares, so a misspelled or
# removed name starts only the core services and reports success.
# ---------------------------------------------------------------------------
DISTRIBUTED_COMPOSE_PATH = COMPOSE_PATH.with_name("docker-compose.distributed.yml")

# Only text that Compose reads: a PROFILE_ARGS value, or a `docker compose`
# command up to a backtick or separator. `quirk --profile quick` is separate.
_COMPOSE_PROFILE_TEXT_RE = re.compile(
    r"""PROFILE_ARGS=\\?(?:"[^"]*"|'[^']*')|docker[ -]compose\b[^`&;|#\n]*"""
)
_PROFILE_NAME_RE = re.compile(r"""--profile[ =]+["']?([A-Za-z0-9][\w.-]*)""")

# Lines that name a removed profile in order to say that it is gone.
REMOVED_PROFILE_LINES: tuple[tuple[str, str], ...] = (
    ("docs/chaos-lab.md", '`PROFILE_ARGS="--profile storage"` no longer adds any service'),
)


def unknown_compose_profiles(line: str, profiles: frozenset[str]) -> list[str]:
    """Return the profile names on this line that no compose service declares."""
    return [
        name
        for text in _COMPOSE_PROFILE_TEXT_RE.findall(line)
        for name in _PROFILE_NAME_RE.findall(text)
        if name.rstrip(".") not in profiles
    ]


def test_docs_name_only_existing_compose_profiles() -> None:
    """No tracked doc or script starts the lab with a profile that does not exist."""
    git = shutil.which("git")
    if not git:
        pytest.skip("git binary not available")
    result = run_fork_safe([git, "-C", str(REPO_ROOT), "ls-files", "-z"], timeout=30)
    assert result.returncode == 0, f"git ls-files failed: {result.stderr!r}"
    files = [
        p
        for p in result.stdout.split("\0")
        if p.endswith((".md", ".sh", ".yml", ".yaml")) and not _is_allowed_prefix(p)
    ]
    assert "docs/UAT-SERIES.md" in files, "the UAT series must be swept"
    profiles = _compose_profiles_and_services()[0]
    distributed = yaml.safe_load(DISTRIBUTED_COMPOSE_PATH.read_text(encoding="utf-8"))
    for svc in distributed["services"].values():
        profiles |= frozenset((svc or {}).get("profiles") or [])

    violations: list[str] = []
    checked = 0
    for rel_path in files:
        text = (REPO_ROOT / rel_path).read_text(encoding="utf-8", errors="replace")
        for lineno, line in enumerate(text.split("\n"), start=1):
            if "--profile" not in line:
                continue
            checked += bool(_COMPOSE_PROFILE_TEXT_RE.search(line))
            if any(rel_path == p and part in line for p, part in REMOVED_PROFILE_LINES):
                continue
            unknown = unknown_compose_profiles(line, profiles)
            if unknown:
                violations.append(f"  {rel_path}:{lineno}: {', '.join(unknown)}")
    assert checked, "no compose profile text was found; refusing to pass vacuously"
    assert not violations, (
        "Compose silently ignores these unknown profiles, so only core starts:\n"
        + "\n".join(violations)
    )


def test_unknown_profile_matcher_negative_control() -> None:
    profiles = _compose_profiles_and_services()[0]

    def m(line: str) -> list[str]:
        return unknown_compose_profiles(line, profiles)

    assert m('PROFILE_ARGS="--profile oqs" ./lab.sh up') == ["oqs"]
    assert m('PROFILE_ARGS="--profile pki --profile common" ./lab.sh up') == ["common"]
    assert m("1. `docker compose --profile storage up -d && sleep 10`") == ["storage"]
    assert m("docker compose -p chaoslab --profile=nope up -d") == ["nope"]
    assert m('PROFILE_ARGS="--profile oqs-nginx" ./lab.sh up') == []
    assert m("docker compose --profile phaseA up -d && quirk --profile quick") == []
    assert m("quirk --config config.yaml --profile standard") == []
    assert m('PROFILE_ARGS="--profile <name>" ./lab.sh up') == []
    assert m('docker compose --profile "*" down') == []
