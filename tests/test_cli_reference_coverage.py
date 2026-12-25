"""Coverage gate for docs/cli-reference.md: every command path has a section.

The freshness gate (tests/test_cli_reference_freshness.py) only proves the
committed file equals the generator's output. If the generator itself misses
a command, both agree and both are green. That happened in research: the
prototype generator matched its own output byte for byte while omitting
`quirk ticket create`, a positional choice rather than a subparser.

So this file derives the command set a second way, from SOURCE, at run time,
with its own code (RESEARCH Pitfall 1). `derive_paths` reads `run_scan.py`
and the `quirk/cli/*_cmd.py` modules it imports with `ast` and never imports
a walker from scripts/build_cli_reference.py. The only generator names used
here are `build` (its output is what is being checked), `SUPPRESSED_FLAGS`
and `NO_OPTION_COMMANDS`.

Derivation rules (all from source, no hand list, no hard-coded count):
  * top-level names: `<x>.argv[1] == "<name>"` comparisons in run_scan.main();
  * parser roots: `v = argparse.ArgumentParser(...)` inside the branch, or in
    the function a `from quirk.cli.<mod> import <fn>` in the branch names;
  * `s = p.add_subparsers(...)` inherits p's path;
  * `[v =] s.add_parser("n", ...)` gives path(s) + [n];
  * positional `add_argument("action", choices=[...])` on a parser with no
    subparsers gives one path per choice;
  * the default scan path `quirk` itself.

Fail closed (W3): the generator and this deriver key on the same
`argv[1] == "<str>"` predicate, so a dispatch written in any other shape
would be invisible to both. Every `argv[1]` / `argv[1:]` use in main() must
be such a comparison or be listed, with a reason, in NON_DISPATCH_ARGV1_USES.

croniter is a `[dashboard]` extra imported at module top by
quirk/cli/schedule_cmd.py, so build() cannot run without it. The module skips
locally without croniter and fails when CI is set (A-07), like
tests/test_cli_reference_build.py.
"""
from __future__ import annotations

import argparse
import ast
import importlib.util
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Callable

import pytest

if importlib.util.find_spec("croniter") is None:
    if os.environ.get("CI"):
        pytest.fail(
            "croniter missing in CI; the CLI reference coverage gate must run, "
            "not skip. Install the [dashboard] extra.",
            pytrace=False,
        )
    pytest.skip(
        "croniter not installed locally ([dashboard] extra); "
        "quirk/cli/schedule_cmd.py imports it at module top",
        allow_module_level=True,
    )

from scripts.build_cli_reference import NO_OPTION_COMMANDS, SUPPRESSED_FLAGS, build  # noqa: E402
from tests.cli_helpers import run_fork_safe  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
RUN_SCAN = REPO_ROOT / "run_scan.py"

# Anchor for the planted-branch mutation legs: the first line of main().
MAIN_ANCHOR = "    # --- init subcommand: intercept before scan argparse ---\n"


def _live_run_scan() -> str:
    return RUN_SCAN.read_text(encoding="utf-8")


def _read_live_module(module: str) -> str:
    return (REPO_ROOT / (module.replace(".", "/") + ".py")).read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def built() -> str:
    return build()


@pytest.fixture(scope="module")
def expected() -> list[str]:
    return derive_paths(_live_run_scan(), _read_live_module)


# ---------------------------------------------------------------- deriver

# W3: `ast.unparse` of the expression enclosing an `argv[1]` / `argv[1:]` use
# in run_scan.main() that is NOT a dispatch comparison -> why it is not one.
# Empty: every such use is `_sys.argv[1] == "<name>"` today.
NON_DISPATCH_ARGV1_USES: dict[str, str] = {}


def _call_name(call: ast.Call) -> str | None:
    f = call.func
    if isinstance(f, ast.Attribute):
        return f.attr
    return f.id if isinstance(f, ast.Name) else None


def _receiver(call: ast.Call) -> str | None:
    f = call.func
    if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
        return f.value.id
    return None


def _str_arg0(call: ast.Call) -> str | None:
    if call.args and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str):
        return call.args[0].value
    return None


def _argv1_name(node: ast.AST) -> str | None:
    """`<x>.argv[1] == "<name>"` -> name."""
    if not (isinstance(node, ast.Compare) and len(node.ops) == 1
            and isinstance(node.ops[0], ast.Eq)):
        return None
    left, right = node.left, node.comparators[0]
    if (isinstance(right, ast.Constant) and isinstance(right.value, str)
            and _is_argv_index(left, 1)):
        return right.value
    return None


def _is_argv_index(node: ast.AST, index: int) -> bool:
    return (isinstance(node, ast.Subscript)
            and isinstance(node.value, ast.Attribute) and node.value.attr == "argv"
            and isinstance(node.slice, ast.Constant) and node.slice.value == index)


def _is_argv_from_1(node: ast.AST) -> bool:
    return (isinstance(node, ast.Subscript)
            and isinstance(node.value, ast.Attribute) and node.value.attr == "argv"
            and isinstance(node.slice, ast.Slice)
            and isinstance(node.slice.lower, ast.Constant) and node.slice.lower.value == 1)


def _check_argv1_uses(fn: ast.FunctionDef) -> None:
    """W3: raise on any argv[1] / argv[1:] use that is not a dispatch comparison."""
    parent: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(fn):
        for child in ast.iter_child_nodes(node):
            parent[child] = node
    for node in ast.walk(fn):
        if not (_is_argv_index(node, 1) or _is_argv_from_1(node)):
            continue
        up = parent.get(node)
        if up is not None and _argv1_name(up) is not None and up.left is node:
            continue
        expr = ast.unparse(up if isinstance(up, ast.expr) else node)
        if expr in NON_DISPATCH_ARGV1_USES:
            continue
        raise ValueError(
            f"run_scan.py line {node.lineno}: argv[1] used outside an "
            f'`argv[1] == "<name>"` dispatch comparison: {expr}. The coverage '
            "gate and the generator would both miss a command dispatched this "
            "way. Rewrite it as an Eq comparison or list it with a reason in "
            "NON_DISPATCH_ARGV1_USES."
        )


def _paths_in(body: list[ast.stmt], root: list[str]) -> list[list[str]]:
    parser_path: dict[str, list[str]] = {}
    sub_path: dict[str, list[str]] = {}
    has_sub: set[str] = set()
    out: list[list[str]] = []
    choices: list[tuple[str | None, list[str]]] = []

    def assigns():
        for st in body:
            for node in ast.walk(st):
                if (isinstance(node, ast.Assign) and isinstance(node.value, ast.Call)
                        and isinstance(node.targets[0], ast.Name)):
                    yield node.targets[0].id, node.value

    def calls():
        for st in body:
            for node in ast.walk(st):
                if isinstance(node, ast.Call):
                    yield node

    for name, call in assigns():
        if _call_name(call) == "ArgumentParser":
            parser_path[name] = list(root)
    # Fixed point: add_parser assignments make new parsers, whose
    # add_subparsers make new subparser objects (nested subcommands).
    changed = True
    while changed:
        changed = False
        for name, call in assigns():
            cn, rv = _call_name(call), _receiver(call)
            if cn == "add_subparsers" and rv in parser_path and name not in sub_path:
                sub_path[name] = parser_path[rv]
                has_sub.add(rv)
                changed = True
            elif cn == "add_parser" and rv in sub_path and name not in parser_path:
                child = _str_arg0(call)
                if child is not None:
                    parser_path[name] = sub_path[rv] + [child]
                    changed = True
    for call in calls():
        if _call_name(call) == "add_parser" and _receiver(call) in sub_path:
            child = _str_arg0(call)
            if child is not None:
                p = sub_path[_receiver(call)] + [child]
                if p not in out:
                    out.append(p)
        if _call_name(call) == "add_argument" and _str_arg0(call) == "action":
            for kw in call.keywords:
                if kw.arg == "choices" and isinstance(kw.value, (ast.List, ast.Tuple)):
                    choices.append((_receiver(call), [e.value for e in kw.value.elts]))
    for rv, values in choices:
        if rv in parser_path and rv not in has_sub:
            out.extend(parser_path[rv] + [v] for v in values)
    return out


def derive_paths(run_scan_src: str, read_module: Callable[[str], str]) -> list[str]:
    """Every command path, from source. `read_module("quirk.cli.x")` -> source."""
    tree = ast.parse(run_scan_src)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    _check_argv1_uses(fn)
    found: list[list[str]] = [[]]
    for node in ast.walk(fn):
        if not isinstance(node, ast.If):
            continue
        name = next((n for n in map(_argv1_name, ast.walk(node.test)) if n), None)
        if not name:
            continue
        found.append([name])
        found.extend(_paths_in(node.body, [name]))
        for sub in ast.walk(node):
            if isinstance(sub, ast.ImportFrom) and (sub.module or "").startswith("quirk.cli."):
                mtree = ast.parse(read_module(sub.module))
                for alias in sub.names:
                    f = next((d for d in mtree.body if isinstance(d, ast.FunctionDef)
                              and d.name == alias.name), None)
                    if f is not None:
                        found.extend(_paths_in(f.body, [name]))
    out: list[str] = []
    for p in found:
        text = " ".join(["quirk", *p])
        if text not in out:
            out.append(text)
    return out


# ---------------------------------------------------------------- doc readers

_HEADING = re.compile(r"^#{2,6} `(quirk(?: [^`]+)?)`$", re.MULTILINE)
_LINK = re.compile(r"cli-reference\.md#([A-Za-z0-9_-]+)")
_UNESCAPED_PIPE = re.compile(r"(?<!\\)\|")


def missing_paths(expected: list[str], generated_md: str) -> list[str]:
    headings = set(_HEADING.findall(generated_md))
    return [p for p in expected if p not in headings]


def section_texts(generated_md: str) -> dict[str, str]:
    """Heading path -> text up to the next command heading."""
    marks = list(_HEADING.finditer(generated_md))
    out = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(generated_md)
        out[m.group(1)] = generated_md[m.end():end]
    return out


def flag_cells(section: str) -> list[str]:
    """Code spans in the first column of the section's flag table."""
    out: list[str] = []
    for line in section.splitlines():
        if not line.startswith("| `"):
            continue
        first = _UNESCAPED_PIPE.split(line)[1]
        out.extend(re.findall(r"`([^`]+)`", first))
    return out


def _slug(heading: str) -> str:
    """GitHub heading slug: lowercase, drop punctuation but `-`, spaces to `-`."""
    s = re.sub(r"[^a-z0-9 _-]", "", heading.lower())
    return s.strip().replace(" ", "-")


def heading_slugs(generated_md: str) -> set[str]:
    return {_slug(h) for h in re.findall(r"^#{1,6} (.+)$", generated_md, re.MULTILINE)}


def unresolved_links(text: str, anchors: set[str]) -> list[str]:
    return [a for a in _LINK.findall(text) if a not in anchors]


# ---------------------------------------------------------------- live parsers
# The test's own capture, so the every-flag check does not trust the
# generator's walker (Pitfall 1). Same idea: stop at the first parse call.


class _Got(BaseException):
    def __init__(self, parser: argparse.ArgumentParser) -> None:
        super().__init__("captured")
        self.parser = parser


def capture_parser(main: Callable[[], object], argv: list[str]) -> argparse.ArgumentParser:
    orig = (argparse.ArgumentParser.parse_args, argparse.ArgumentParser.parse_known_args)
    saved_argv = sys.argv

    def _stop(self, *args, **kwargs):
        raise _Got(self)

    argparse.ArgumentParser.parse_args = _stop
    argparse.ArgumentParser.parse_known_args = _stop
    sys.argv = ["quirk", *argv]
    try:
        main()
    except _Got as got:
        return got.parser
    finally:
        argparse.ArgumentParser.parse_args, argparse.ArgumentParser.parse_known_args = orig
        sys.argv = saved_argv
    raise AssertionError(f"quirk {' '.join(argv)} returned without parsing")


def parser_tree(path: str, parser: argparse.ArgumentParser):
    yield path, parser
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, sub in action.choices.items():
                yield from parser_tree(f"{path} {name}", sub)


# ---------------------------------------------------------------- tests


def test_every_derived_path_is_documented(expected, built):
    print(f"\ncli-reference coverage: {len(expected)} command paths")
    assert expected, "derive_paths found no command paths in run_scan.py"
    assert expected[0] == "quirk"
    missing = missing_paths(expected, built)
    assert missing == [], (
        "command paths derived from the CLI source have no heading in "
        f"build(): {missing}. Teach scripts/build_cli_reference.py to emit them."
    )


def test_planted_dispatch_branch_is_reported_missing(built):
    src = _live_run_scan()
    assert MAIN_ANCHOR in src, "anchor comment above the init branch moved"
    planted = src.replace(
        MAIN_ANCHOR,
        MAIN_ANCHOR
        + '    if len(_sys.argv) > 1 and _sys.argv[1] == "zz-probe":\n'
        + "        return\n",
        1,
    )
    assert planted != src
    paths = derive_paths(planted, _read_live_module)
    assert "quirk zz-probe" in paths
    assert "quirk zz-probe" in missing_paths(paths, built)


def test_planted_subparser_is_reported_missing(built):
    module = "quirk.cli.token_cmd"
    original = _read_live_module(module)
    m = re.search(r"^(\s*)\w+\s*=\s*(\w+)\.add_parser\(", original, re.MULTILINE)
    assert m, "token_cmd.py no longer registers a subparser by assignment"
    indent, subs = m.group(1), m.group(2)
    edited = (
        original[: m.start()]
        + f'{indent}{subs}.add_parser("zz")\n'
        + original[m.start():]
    )
    assert edited != original

    def read(mod: str) -> str:
        return edited if mod == module else _read_live_module(mod)

    before = set(derive_paths(_live_run_scan(), _read_live_module))
    after = derive_paths(_live_run_scan(), read)
    new = [p for p in after if p not in before]
    assert new == ["quirk token zz"], new
    assert "quirk token zz" in missing_paths(after, built)


def test_non_eq_argv1_dispatch_fails_closed():
    src = _live_run_scan()
    derive_paths(src, _read_live_module)  # the live source must not raise
    planted_expr = '_sys.argv[1] in ("zz",)'
    planted = src.replace(
        MAIN_ANCHOR,
        MAIN_ANCHOR + f"    if {planted_expr}:\n        return\n",
        1,
    )
    assert planted != src
    with pytest.raises(ValueError) as exc:
        derive_paths(planted, _read_live_module)
    assert ast.unparse(ast.parse(planted_expr, mode="eval").body) in str(exc.value)
    assert "line " in str(exc.value)


def test_non_eq_argv1_slice_fails_closed():
    src = _live_run_scan()
    planted = src.replace(
        MAIN_ANCHOR,
        MAIN_ANCHOR + "    _zz = _sys.argv[1:]\n",
        1,
    )
    assert planted != src
    with pytest.raises(ValueError, match=r"_sys\.argv\[1:\]"):
        derive_paths(planted, _read_live_module)


def test_removed_heading_is_reported_missing(expected, built):
    renamed = built.replace("## `quirk doctor`\n", "## `quirk doctor-renamed`\n", 1)
    assert renamed != built, "build() has no `quirk doctor` heading to rename"
    assert "quirk doctor" in missing_paths(expected, renamed)
    assert "quirk doctor" not in missing_paths(expected, built)


def test_every_flag_is_in_its_section(expected, built, tmp_path, monkeypatch):
    monkeypatch.setenv("QUIRK_DB_PATH", str(tmp_path / "quirk.db"))
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    import run_scan

    sections = section_texts(built)
    suppressed = set(SUPPRESSED_FLAGS)
    checked = 0
    absent: list[tuple[str, str]] = []
    for top in [p for p in expected if len(p.split()) <= 2]:
        name = top.split(" ", 1)[1] if " " in top else None
        if name in NO_OPTION_COMMANDS:
            assert set(flag_cells(sections[top])) == {"-h", "--help", "--version"}
            checked += 3
            continue
        argv = [name] if name else ["--zz-coverage-probe"]
        root = capture_parser(run_scan.main, argv)
        for path, parser in parser_tree(top, root):
            assert path in sections, f"{path} has no section in build()"
            flags = set(flag_cells(sections[path]))
            for action in parser._actions:
                if not action.option_strings:
                    continue
                if (path, action.option_strings[0]) in suppressed:
                    continue
                for opt in action.option_strings:
                    checked += 1
                    if opt not in flags:
                        absent.append((path, opt))
    print(f"\ncli-reference coverage: {checked} option strings checked")
    assert checked > 0
    assert absent == [], f"option strings missing from their section's table: {absent}"
    assert sorted(os.listdir(home)) == [], "parser capture wrote into HOME"
    assert not (tmp_path / "quirk.db").exists(), "parser capture created a DB"


def test_cli_reference_links_resolve(built):
    anchors = heading_slugs(built)
    assert unresolved_links("see docs/cli-reference.md#quirk-zz", anchors) == ["quirk-zz"]
    assert unresolved_links("see cli-reference.md#quirk-serve", anchors) == []

    # Fork-safe spawn (tests/test_cli_helper_usage.py): git -C instead of cwd=.
    listed = run_fork_safe(
        [shutil.which("git") or "/usr/bin/git", "-C", str(REPO_ROOT), "ls-files", "docs/*.md"],
        check=True,
    ).stdout.split()
    assert listed, "git ls-files found no tracked docs"
    bad: dict[str, list[str]] = {}
    links = 0
    for rel in listed:
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        links += len(_LINK.findall(text))
        miss = unresolved_links(text, anchors)
        if miss:
            bad[rel] = miss
    index = re.findall(r"\]\(#([A-Za-z0-9_-]+)\)", built)
    print(f"\ncli-reference links: {links} in tracked docs, {len(index)} in the index")
    assert bad == {}, f"cli-reference.md links with no matching heading: {bad}"
    assert [a for a in index if a not in anchors] == []


# ---------------------------------------------------------------- guides guard
# DOCS-11 / D-10: the hand-written guides link to the generated reference
# instead of restating each flag's default and description. Sections are
# found by heading text, never by line number, so the mutation leg can feed
# edited copies.

GUIDE_SECTIONS: tuple[tuple[str, str], ...] = (
    ("docs/operators-guide.md", "## 21. Command Reference"),
    ("docs/configuration.md", "### `quirk` — Scan Flags"),
    ("docs/configuration.md", "### `quirk serve` — Dashboard Flags"),
)


def guide_restatements(docs: dict[str, str]) -> list[str]:
    """`<doc> <heading>: <problem>` for every guide section that lost its
    cli-reference.md# link or holds a per-flag table."""
    problems: list[str] = []
    for rel, heading in GUIDE_SECTIONS:
        tag = f"{rel} {heading}"
        section = guide_section(docs.get(rel, ""), heading)
        if section is None:
            problems.append(f"{tag}: heading not found")
            continue
        if not _LINK.search(section):
            problems.append(f"{tag}: no cli-reference.md# link")
        for header in table_headers(section):
            cells = [c.strip() for c in _UNESCAPED_PIPE.split(header.strip().strip("|"))]
            key_flags = any(re.fullmatch(r"key flags", c, re.I) for c in cells)
            flag_default = (any(re.search(r"\bflag\b", c, re.I) for c in cells)
                            and any(re.search(r"\bdefault\b", c, re.I) for c in cells))
            if key_flags or flag_default:
                problems.append(f"{tag}: per-flag table {header.strip()!r}")
    return problems


_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
_TABLE_SEP = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")


def guide_section(text: str, heading: str) -> str | None:
    """Text from the exact heading line to the next heading of the same or a
    higher level, ignoring heading-shaped lines inside code fences."""
    level = len(heading) - len(heading.lstrip("#"))
    lines = text.split("\n")
    start = None
    fence = False
    for i, line in enumerate(lines):
        if _FENCE.match(line):
            fence = not fence
            continue
        if fence:
            continue
        m = re.match(r"^(#{1,6})\s", line)
        if start is None:
            if line == heading:
                start = i
        elif m and len(m.group(1)) <= level:
            return "\n".join(lines[start:i])
    return None if start is None else "\n".join(lines[start:])


def table_headers(section: str) -> list[str]:
    """Header rows of the markdown tables in a section (a `|` row followed by
    a `|---|` separator row)."""
    lines = section.split("\n")
    return [lines[i] for i in range(len(lines) - 1)
            if lines[i].lstrip().startswith("|") and _TABLE_SEP.match(lines[i + 1].strip())]


def _guide_texts() -> dict[str, str]:
    return {rel: (REPO_ROOT / rel).read_text(encoding="utf-8")
            for rel in {d for d, _ in GUIDE_SECTIONS}}


def test_guides_link_not_restate():
    problems = guide_restatements(_guide_texts())
    assert problems == [], f"guide sections restate flags or lost their link: {problems}"


def test_guides_link_not_restate_detects_restatement():
    docs = _guide_texts()
    scan = "### `quirk` — Scan Flags"
    cfg = docs["docs/configuration.md"]
    assert cfg.count(scan + "\n") == 1
    planted = cfg.replace(
        scan + "\n",
        scan + "\n\n| Flag | Default | Description |\n|------|---------|-------------|\n"
        "| `--quiet` | `false` | x |\n",
    )
    got = guide_restatements({**docs, "docs/configuration.md": planted})
    assert [p for p in got if scan in p and "table" in p], got
    assert not [p for p in got if "operators-guide" in p], got

    ops = docs["docs/operators-guide.md"]
    stripped = re.sub(r"cli-reference\.md#[A-Za-z0-9_-]+", "#", ops)
    assert stripped != ops
    got = guide_restatements({**docs, "docs/operators-guide.md": stripped})
    assert [p for p in got if "## 21. Command Reference" in p and "link" in p], got

    keyflags = ops.replace("| Command | Purpose | Dashboard counterpart |",
                           "| Command | Purpose | Key flags |", 1)
    assert keyflags != ops
    got = guide_restatements({**docs, "docs/operators-guide.md": keyflags})
    assert [p for p in got if "## 21. Command Reference" in p and "table" in p], got
