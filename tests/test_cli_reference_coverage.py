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
  * each branch body is read in source order; a call to a function of the
    same module, or of a `from quirk.cli.<mod> import <fn>` in the branch, is
    followed and its `return <parser>` is the call's value;
  * `v = argparse.ArgumentParser(...)` is a parser at the branch's path;
  * `s = p.add_subparsers(...)` inherits p's path;
  * `[v =] s.add_parser("n", ...)` gives path(s) + [n];
  * the FIRST positional `add_argument("<any name>", choices=[...])` of a
    parser with no subparsers gives one path per choice. It is keyed on the
    choices, never on the dest name (273 WR-01: both sides once keyed on
    `"action"`, so renaming it hid `quirk ticket create` from both);
  * the default scan path `quirk` itself, built by main()'s statements
    outside the dispatch branches.

The same walk records every `add_argument("--x", ...)` option string per
path (`derive_flags`), so the every-flag check has a leg that does not depend
on the parser capture (273 WR-01: a pre-parser parsed first would be the only
parser the capture ever sees).

Fail closed (273 WR-06): a dispatch branch that builds no ArgumentParser
after following calls (other than NO_OPTION_COMMANDS), an `add_parser` /
`add_argument` / `add_subparsers` on a receiver that is not a known parser,
a non-literal subcommand name or option string, non-literal positional
`choices=`, and `ArgumentParser(parents=...)` all raise naming the line,
instead of deriving nothing and leaving the gate to trust the generator.
Annotated assignments and `async def` entry points are followed.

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


@pytest.fixture(scope="module")
def source_flags() -> "SourceFlags":
    return derive_flags(_live_run_scan(), _read_live_module)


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


_Value = tuple  # ("parser" | "subs" | "group", path tuple)


class _Deriver(ast.NodeVisitor):
    """Walks one function body in source order and records, from SOURCE,
    every command path and every option string a parser built there gets.

    Values tracked per local name: a parser (`ArgumentParser(...)`,
    `s.add_parser(...)`), a subparsers object (`p.add_subparsers(...)`) or an
    argument group (`p.add_argument_group(...)`), each with its command path.
    A call to a function of the same module (or one imported from
    quirk.cli.* in the dispatch branch) is followed, with the same root path,
    and its `return <name>` becomes the call's value (D-02's
    `build_<cmd>_parser()` shape).
    """

    def __init__(self, state: "_State", root: tuple, funcs: dict, env: dict | None = None,
                 label: str = "run_scan.py"):
        self.s = state
        self.root = root
        self.funcs = funcs
        self.label = label
        self.env: dict[str, _Value] = dict(env or {})
        self.values: dict[int, _Value | None] = {}
        self.returned: _Value | None = None

    # -- statements -------------------------------------------------------
    def visit_FunctionDef(self, node):  # nested defs are not executed here
        return None

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_Lambda = visit_FunctionDef
    visit_ClassDef = visit_FunctionDef

    def _bind(self, target: ast.AST, value: ast.AST) -> None:
        v = self._value_of(value)
        if isinstance(target, ast.Name):
            if v is None:
                self.env.pop(target.id, None)
            else:
                self.env[target.id] = v

    def visit_Assign(self, node):
        self.visit(node.value)
        for t in node.targets:
            self._bind(t, node.value)

    def visit_AnnAssign(self, node):  # 273 WR-06: `p: ArgumentParser = ...`
        if node.value is not None:
            self.visit(node.value)
            self._bind(node.target, node.value)

    def visit_Return(self, node):
        if node.value is not None:
            self.visit(node.value)
            v = self._value_of(node.value)
            if v is not None:
                self.returned = v

    # -- expressions ------------------------------------------------------
    def _value_of(self, node: ast.AST) -> _Value | None:
        if isinstance(node, ast.Name):
            return self.env.get(node.id)
        if isinstance(node, ast.Call):
            return self.values.get(id(node))
        return None

    def visit_Call(self, node):
        self.generic_visit(node)
        self.values[id(node)] = self._call(node)

    def _fail(self, node: ast.AST, what: str) -> None:
        """273 WR-06: a shape the deriver cannot resolve fails closed instead
        of silently deriving nothing (the gate would then trust the
        generator's own walk, the Pitfall-1 situation)."""
        raise ValueError(
            f"{self.label} line {getattr(node, 'lineno', '?')}: {what}: "
            f"{ast.unparse(node)}. tests/test_cli_reference_coverage.py cannot "
            "derive command paths from it; build the parser in a shape it follows "
            "or teach the deriver this one."
        )

    def _call(self, call: ast.Call) -> _Value | None:
        f = call.func
        name = _call_name(call)
        recv = self._value_of(f.value) if isinstance(f, ast.Attribute) else None
        if name == "ArgumentParser":
            if any(kw.arg == "parents" for kw in call.keywords):
                self._fail(call, "ArgumentParser(parents=...) inherits flags from source "
                                 "the deriver does not read")
            self.s.parsers += 1
            return ("parser", self.root)
        if name == "add_subparsers":
            if not (recv and recv[0] == "parser"):
                self._fail(call, "add_subparsers on a receiver that is not a known parser")
            self.s.has_sub.add(recv[1])
            return ("subs", recv[1])
        if name == "add_parser":
            if not (recv and recv[0] == "subs"):
                self._fail(call, "add_parser on a receiver that is not a known subparsers object")
            child = _str_arg0(call)
            if child is None:
                self._fail(call, "add_parser name is not a string literal")
            path = recv[1] + (child,)
            if path not in self.s.paths:
                self.s.paths.append(path)
            if any(kw.arg == "help" and _is_suppress(kw.value) for kw in call.keywords):
                self.s.hidden.add(path)
            return ("parser", path)
        if name in ("add_argument_group", "add_mutually_exclusive_group"):
            if not (recv and recv[0] in ("parser", "group")):
                self._fail(call, f"{name} on a receiver that is not a known parser")
            return ("group", recv[1])
        if name == "add_argument":
            if not (recv and recv[0] in ("parser", "group")):
                self._fail(call, "add_argument on a receiver that is not a known parser or group")
            self._argument(recv[1], call)
            return None
        if isinstance(f, ast.Name) and f.id in self.funcs:
            return self._follow(f.id, call)
        return None

    def _argument(self, path: tuple, call: ast.Call) -> None:
        if not call.args or not all(
                isinstance(a, ast.Constant) and isinstance(a.value, str) for a in call.args):
            self._fail(call, "add_argument name or option strings are not string literals")
        strs = [a.value for a in call.args]
        if strs[0].startswith("-"):
            args = self.s.flags.setdefault(path, [])
            if tuple(strs) not in args:
                args.append(tuple(strs))
            return
        values = None
        for kw in call.keywords:
            if kw.arg != "choices":
                continue
            if not (isinstance(kw.value, (ast.List, ast.Tuple)) and all(
                    isinstance(e, ast.Constant) and isinstance(e.value, str)
                    for e in kw.value.elts)):
                self._fail(call, "positional choices are not a literal list of strings")
            values = [e.value for e in kw.value.elts]
        self.s.positionals.setdefault(path, []).append(values)

    def _follow(self, fname: str, call: ast.Call) -> _Value | None:
        module_funcs, fn, label = self.funcs[fname]
        key = (id(module_funcs), fname)
        if key in self.s.stack:
            return None
        # Bind the call's arguments to the callee's parameters, so a parser
        # handed to a helper (`add_flags(parser)`) keeps its path.
        env: dict[str, _Value] = {}
        params = [a.arg for a in fn.args.posonlyargs + fn.args.args]
        for pname, arg in zip(params, call.args):
            v = self._value_of(arg)
            if v is not None:
                env[pname] = v
        for kw in call.keywords:
            v = self._value_of(kw.value)
            if kw.arg and v is not None:
                env[kw.arg] = v
        self.s.stack.append(key)
        try:
            sub = _Deriver(self.s, self.root, module_funcs, env, label)
            for st in fn.body:
                sub.visit(st)
            return sub.returned
        finally:
            self.s.stack.pop()


class _State:
    def __init__(self) -> None:
        self.paths: list[tuple] = []
        self.flags: dict[tuple, list[tuple[str, ...]]] = {}
        self.positionals: dict[tuple, list] = {}
        self.has_sub: set[tuple] = set()
        self.hidden: set[tuple] = set()
        self.parsers = 0
        self.stack: list = []

    def choice_paths(self) -> list[tuple]:
        """A-02 / 273 WR-01: the FIRST positional of a parser with no
        subparsers, when it has choices, gives one path per choice, whatever
        its dest is."""
        out = []
        for path, pos in self.positionals.items():
            if path not in self.has_sub and pos and pos[0]:
                out.extend(path + (v,) for v in pos[0])
        return out


def _is_suppress(node: ast.AST) -> bool:
    """`argparse.SUPPRESS` or a bare `SUPPRESS` name."""
    return ((isinstance(node, ast.Attribute) and node.attr == "SUPPRESS")
            or (isinstance(node, ast.Name) and node.id == "SUPPRESS"))


def _listed_hidden(state: "_State") -> list[tuple]:
    """Hidden subcommand paths SUPPRESSED_FLAGS names (D-05). An unlisted
    hidden subcommand stays expected, so the gate names it until listed."""
    listed = set(SUPPRESSED_FLAGS)
    return [p for p in state.hidden if (_text(p[:-1]), p[-1]) in listed]


def _under(path: tuple, roots: list[tuple]) -> bool:
    return any(path[: len(r)] == r for r in roots)


def _module_funcs(tree: ast.Module, label: str) -> dict:
    """Top-level `def` and `async def` (273 WR-06) of a module, by name."""
    funcs: dict = {}
    for d in tree.body:
        if isinstance(d, (ast.FunctionDef, ast.AsyncFunctionDef)):
            funcs[d.name] = (funcs, d, label)
    return funcs


def _is_dispatch(node: ast.AST) -> str | None:
    if isinstance(node, ast.If):
        return next((n for n in map(_argv1_name, ast.walk(node.test)) if n), None)
    return None


def _derive(run_scan_src: str, read_module: Callable[[str], str]) -> _State:
    tree = ast.parse(run_scan_src)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    _check_argv1_uses(fn)
    funcs = _module_funcs(tree, "run_scan.py")
    state = _State()

    # The default scan parser: main()'s own statements outside the dispatch
    # branches, without following calls (the bare-`quirk` branch calls
    # _build_serve_parser(), whose flags belong to `quirk serve`).
    class _Root(_Deriver):
        def visit_If(self, node):
            if _is_dispatch(node):
                return None
            self.generic_visit(node)

    root = _Root(state, (), {})
    for st in fn.body:
        root.visit(st)

    for node in ast.walk(fn):
        name = _is_dispatch(node)
        if not name:
            continue
        path = (name,)
        if path not in state.paths:
            state.paths.append(path)
        branch_funcs = dict(funcs)
        for sub in ast.walk(node):
            if isinstance(sub, ast.ImportFrom) and (sub.module or "").startswith("quirk.cli."):
                label = sub.module.replace(".", "/") + ".py"
                mfuncs = _module_funcs(ast.parse(read_module(sub.module)), label)
                for alias in sub.names:
                    if alias.name in mfuncs:
                        branch_funcs[alias.asname or alias.name] = mfuncs[alias.name]
        before = state.parsers
        d = _Deriver(state, path, branch_funcs)
        for st in node.body:
            d.visit(st)
        if state.parsers == before and name not in NO_OPTION_COMMANDS:
            # 273 WR-06: fail closed. The branch reaches its parser through a
            # shape not followed here (a factory, a class, a lambda, a
            # module-level object), so nothing would be derived for it.
            raise ValueError(
                f"run_scan.py line {node.lineno}: dispatch branch {name!r} builds no "
                "argparse.ArgumentParser the deriver can follow (after following "
                "same-module and quirk.cli.* calls). Build it in a def the branch "
                "calls, or teach tests/test_cli_reference_coverage.py the shape."
            )
    for p in state.choice_paths():
        if p not in state.paths:
            state.paths.append(p)
    return state


def _text(path: tuple) -> str:
    return " ".join(["quirk", *path])


def derive_paths(run_scan_src: str, read_module: Callable[[str], str]) -> list[str]:
    """Every command path, from source. `read_module("quirk.cli.x")` -> source."""
    state = _derive(run_scan_src, read_module)
    hidden = _listed_hidden(state)
    out: list[str] = ["quirk"]
    for p in state.paths:
        if _under(p, hidden):
            continue
        t = _text(p)
        if t not in out:
            out.append(t)
    return out


SourceFlags = dict[str, list[tuple[str, ...]]]


def derive_flags(run_scan_src: str, read_module: Callable[[str], str]) -> SourceFlags:
    """Command path -> the option strings of each `add_argument`, from source."""
    state = _derive(run_scan_src, read_module)
    hidden = _listed_hidden(state)
    return {_text(p): list(args) for p, args in state.flags.items()
            if not _under(p, hidden)}


def flags_missing(source_flags: SourceFlags, generated_md: str) -> list[tuple[str, str]]:
    """(path, option) for every source option string with no row in its section.
    An argument whose (path, first option) is in SUPPRESSED_FLAGS is skipped."""
    sections = section_texts(generated_md)
    suppressed = set(SUPPRESSED_FLAGS)
    out: list[tuple[str, str]] = []
    for path, args in source_flags.items():
        if path.split(" ", 1)[-1] in NO_OPTION_COMMANDS:
            continue
        cells = set(flag_cells(sections.get(path, "")))
        for opts in args:
            if (path, opts[0]) in suppressed:
                continue
            out.extend((path, o) for o in opts if o not in cells)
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


_PARSE_ENTRY_POINTS = tuple(
    m for m in ("parse_args", "parse_known_args",
                "parse_intermixed_args", "parse_known_intermixed_args")
    if hasattr(argparse.ArgumentParser, m)
)


class _Got(BaseException):
    def __init__(self, parser: argparse.ArgumentParser) -> None:
        super().__init__("captured")
        self.parser = parser


def capture_parser(main: Callable[[], object], argv: list[str]) -> argparse.ArgumentParser:
    orig = {m: getattr(argparse.ArgumentParser, m) for m in _PARSE_ENTRY_POINTS}
    saved_argv = sys.argv

    def _stop(self, *args, **kwargs):
        raise _Got(self)

    for m in _PARSE_ENTRY_POINTS:
        setattr(argparse.ArgumentParser, m, _stop)
    sys.argv = ["quirk", *argv]
    try:
        main()
    except _Got as got:
        return got.parser
    finally:
        for m, fn in orig.items():
            setattr(argparse.ArgumentParser, m, fn)
        sys.argv = saved_argv
    raise AssertionError(f"quirk {' '.join(argv)} returned without parsing")


@pytest.mark.parametrize("method", [
    "parse_args", "parse_known_args",
    "parse_intermixed_args", "parse_known_intermixed_args",
])
def test_capture_parser_intercepts_every_parse_entry_point(method):
    """273 WR-02: the test's own capture must not run a command that parses
    with parse_(known_)intermixed_args (3.13+ bypasses parse_known_args)."""
    ran: list[bool] = []

    def main():
        p = argparse.ArgumentParser(prog="unit")
        p.add_argument("--zz")
        getattr(p, method)([])
        ran.append(True)

    before = {m: getattr(argparse.ArgumentParser, m) for m in _PARSE_ENTRY_POINTS}
    captured = capture_parser(main, ["zz"])
    assert ran == []
    assert any("--zz" in a.option_strings for a in captured._actions)
    assert {m: getattr(argparse.ArgumentParser, m) for m in _PARSE_ENTRY_POINTS} == before


def parser_tree(path: str, parser: argparse.ArgumentParser):
    """Every parser under `path`, skipping a help=SUPPRESS subcommand only
    when SUPPRESSED_FLAGS lists it (D-05, 273 WR-03)."""
    yield path, parser
    listed = set(SUPPRESSED_FLAGS)
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            helps = {c.dest: c.help for c in action._choices_actions}
            seen: set[int] = set()
            for name, sub in action.choices.items():
                if id(sub) in seen:  # 273 IN-01: an alias of a name already walked
                    continue
                seen.add(id(sub))
                if helps.get(name) is argparse.SUPPRESS and (path, name) in listed:
                    continue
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
        # A branch that builds no parser now fails closed (273 WR-06), so the
        # planted command builds one, like every real dispatch branch.
        + "        argparse.ArgumentParser(prog='quirk zz-probe').parse_args(_sys.argv[2:])\n"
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


_TICKET_ACTION = 'parser.add_argument(\n        "action",\n        choices=["create"],'


def _ticket_reader(dest: str) -> Callable[[str], str]:
    module = "quirk.cli.ticket_cmd"
    original = _read_live_module(module)
    assert _TICKET_ACTION in original, "ticket_cmd.py's action positional moved"
    edited = original.replace(_TICKET_ACTION, _TICKET_ACTION.replace('"action"', f'"{dest}"'), 1)
    assert edited != original

    def read(mod: str) -> str:
        return edited if mod == module else _read_live_module(mod)

    return read


@pytest.mark.parametrize("dest", ["verb", "command", "op"])
def test_positional_choice_path_derived_whatever_its_dest(built, dest):
    """273 WR-01: the deriver keys on the first positional's choices, not on
    the dest name `action` the generator once keyed on too."""
    paths = derive_paths(_live_run_scan(), _ticket_reader(dest))
    assert "quirk ticket create" in paths
    # A generator that keyed on the old dest name would drop the heading.
    dropped = built.replace("### `quirk ticket create`\n", "", 1)
    assert dropped != built
    assert "quirk ticket create" in missing_paths(paths, dropped)


def test_every_source_flag_is_in_its_section(source_flags, built):
    """273 WR-01: every `add_argument("--x")` found in SOURCE has a row in its
    path's section, independent of the parser capture (a pre-parser caught
    first would hide the real parser's flags from the capture-based leg)."""
    count = sum(len(opts) for args in source_flags.values() for opts in args)
    print(f"\ncli-reference coverage: {count} source option strings checked")
    assert ("--port",) in source_flags.get("quirk serve", [])
    assert ("--db-path",) in source_flags.get("quirk", [])
    assert flags_missing(source_flags, built) == []


def test_source_flag_leg_catches_a_missing_row(source_flags, built):
    sec = section_texts(built)["quirk serve"]
    pruned_sec = "\n".join(ln for ln in sec.split("\n") if not ln.startswith("| `--port`"))
    assert pruned_sec != sec
    pruned = built.replace(sec, pruned_sec, 1)
    assert ("quirk serve", "--port") in flags_missing(source_flags, pruned)


def _token_reader_with(line: str) -> Callable[[str], str]:
    module = "quirk.cli.token_cmd"
    original = _read_live_module(module)
    m = re.search(r"^(\s*)\w+\s*=\s*(\w+)\.add_parser\(", original, re.MULTILINE)
    assert m, "token_cmd.py no longer registers a subparser by assignment"
    edited = (original[: m.start()] + m.group(1) + line.format(subs=m.group(2)) + "\n"
              + original[m.start():])

    def read(mod: str) -> str:
        return edited if mod == module else _read_live_module(mod)

    return read


def test_hidden_subcommand_must_be_listed_to_be_skipped(built, monkeypatch):
    """273 WR-03 / D-05: an `add_parser(..., help=argparse.SUPPRESS)` path is
    still expected (so the gate names it) until SUPPRESSED_FLAGS lists it."""
    read = _token_reader_with('{subs}.add_parser("zz", help=argparse.SUPPRESS)')
    paths = derive_paths(_live_run_scan(), read)
    assert "quirk token zz" in paths
    assert "quirk token zz" in missing_paths(paths, built)
    monkeypatch.setattr(sys.modules[__name__], "SUPPRESSED_FLAGS", (("quirk token", "zz"),))
    assert "quirk token zz" not in derive_paths(_live_run_scan(), read)


# ---------------------------------------------------------------- WR-06 shapes
# 273 WR-06: parser-building shapes the deriver must follow, or refuse, rather
# than silently derive nothing and leave the gate trusting the generator.

def _synthetic(branch: str, module: str = "") -> tuple[str, Callable[[str], str]]:
    body = "".join(f"        {ln}\n" for ln in branch.strip("\n").split("\n"))
    src = (
        "import argparse\n\n"
        + module
        + "\n\ndef main():\n    import sys as _sys\n"
        + '    if len(_sys.argv) > 1 and _sys.argv[1] == "zz":\n'
        + body
        + "        return\n"
    )
    return src, lambda mod: module


_HELPER = """
def build_zz_parser():
    p = argparse.ArgumentParser()
    s = p.add_subparsers()
    s.add_parser("a")
    return p
"""


@pytest.mark.parametrize(("branch", "module", "path"), [
    ("build_zz_parser().parse_args()", _HELPER, "quirk zz a"),
    ("p = build_zz_parser()\ns = p.add_subparsers()\ns.add_parser('b')", _HELPER.replace(
        '    s = p.add_subparsers()\n    s.add_parser("a")\n', ""), "quirk zz b"),
    ("parser: argparse.ArgumentParser = argparse.ArgumentParser()\n"
     "sub: object = parser.add_subparsers()\nsub.add_parser('c')", "", "quirk zz c"),
    ("from quirk.cli.zz_cmd import run_zz\nrun_zz([])",
     "async def run_zz(argv):\n    p = argparse.ArgumentParser()\n"
     "    s = p.add_subparsers()\n    s.add_parser('d')\n", "quirk zz d"),
])
def test_deriver_follows_parser_building_shapes(branch, module, path):
    src, read = _synthetic(branch, module)
    assert path in derive_paths(src, read)


def test_deriver_follows_a_parser_passed_to_a_helper():
    src, read = _synthetic(
        "p = argparse.ArgumentParser()\nadd_flags(p)\np.parse_args()",
        "def add_flags(parser):\n    parser.add_argument('--zz-x')\n",
    )
    assert derive_flags(src, read)["quirk zz"] == [("--zz-x",)]


@pytest.mark.parametrize(("branch", "module", "message"), [
    ("p = argparse.ArgumentParser()\np.add_argument('verb', choices=VERBS)", "VERBS = ['a']\n",
     "choices"),
    ("from quirk.cli.zz_cmd import run_zz\nrun_zz([])", "run_zz = make_runner()\n",
     "no argparse.ArgumentParser"),
    ("p = argparse.ArgumentParser()\ns = p.add_subparsers()\ns.add_parser(NAME)", "NAME = 'a'\n",
     "add_parser"),
    ("add_flags(object())", "def add_flags(parser):\n    parser.add_argument('--zz-x')\n",
     "add_argument"),
    ("p = argparse.ArgumentParser(parents=[base])", "", "parents="),
])
def test_deriver_fails_closed_on_unresolvable_shapes(branch, module, message):
    src, read = _synthetic(branch, module)
    with pytest.raises(ValueError, match=re.escape(message)):
        derive_paths(src, read)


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
