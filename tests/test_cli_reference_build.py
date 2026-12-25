"""Generator-correctness guards for scripts/build_cli_reference.py (Phase 273).

`docs/cli-reference.md` is generated from the live argparse parsers. The
freshness gate (Plan 02) only proves the committed file equals the generator's
output; it cannot notice a generator that renders a row wrongly, drops a
command, leaks an environment value, or republishes help text the doc-claim
ledger has disproved. This file pins those rules:

- rendering rules for the Value / Default / Description columns (D-03),
- `|` escaped in every table cell, code spans included (A-06),
- section order: the default `quirk` scan section first, then the AST
  dispatch order of run_scan.main() (D-04 / A-04),
- `quirk ticket create` gets its own heading (A-02),
- the suppressed-flag list is explicit and checked against the live set (D-05),
- capture side effects are contained and argparse is restored (D-02),
- set / frozenset choices fail closed (W4),
- the generator source never reads help formatting or environment values.

croniter is a `[dashboard]` extra and quirk/cli/schedule_cmd.py imports it at
module top, so the generator cannot capture `quirk schedule` without it. The
module skips locally without croniter and fails when CI is set (A-07).
"""
from __future__ import annotations

import argparse
import ast
import importlib
import importlib.util
import os
import re
import sys
from pathlib import Path

import pytest

if importlib.util.find_spec("croniter") is None:
    if os.environ.get("CI"):
        pytest.fail(
            "croniter missing in CI; the CLI reference generator must run, not skip. "
            "Install the [dashboard] extra.",
            pytrace=False,
        )
    pytest.skip(
        "croniter not installed locally ([dashboard] extra); "
        "quirk/cli/schedule_cmd.py imports it at module top",
        allow_module_level=True,
    )

REPO_ROOT = Path(__file__).resolve().parent.parent
RUN_SCAN = REPO_ROOT / "run_scan.py"
GENERATOR = REPO_ROOT / "scripts" / "build_cli_reference.py"

_UNESCAPED_PIPE = re.compile(r"(?<!\\)\|")
_HEADING = re.compile(r"^(#{2,6}) `(quirk[^`]*)`$")


@pytest.fixture(scope="module")
def gen():
    return importlib.import_module("scripts.build_cli_reference")


@pytest.fixture(scope="module")
def built(gen) -> str:
    return gen.build()


def _parser() -> argparse.ArgumentParser:
    return argparse.ArgumentParser(prog="unit", add_help=False)


def _headings(text: str) -> list[tuple[int, str]]:
    out = []
    for line in text.splitlines():
        m = _HEADING.match(line)
        if m:
            out.append((len(m.group(1)), m.group(2)))
    return out


def _dispatch_order_from_source() -> list[str]:
    """Independent AST walk: argv[1] == "<name>" in main(), source order."""
    tree = ast.parse(RUN_SCAN.read_text(encoding="utf-8"))
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    hits = []
    for node in ast.walk(main):
        if not (isinstance(node, ast.Compare) and len(node.ops) == 1
                and isinstance(node.ops[0], ast.Eq)):
            continue
        left, right = node.left, node.comparators[0]
        if (isinstance(right, ast.Constant) and isinstance(right.value, str)
                and isinstance(left, ast.Subscript)
                and isinstance(left.slice, ast.Constant) and left.slice.value == 1
                and isinstance(left.value, ast.Attribute) and left.value.attr == "argv"):
            hits.append((node.lineno, node.col_offset, right.value))
    names: list[str] = []
    for _, _, name in sorted(hits):
        if name not in names:
            names.append(name)
    return names


# --------------------------------------------------------------------------
# Value column
# --------------------------------------------------------------------------

def test_value_flag_only_action_renders_dash(gen):
    a = _parser().add_argument("--quiet", action="store_true")
    assert gen.render_value("quirk", a) == "—"


def test_value_choices_without_metavar(gen):
    a = _parser().add_argument("--mode", choices=["a", "b"])
    assert gen.render_value("quirk", a) == "`{a,b}`"


def test_value_metavar_wins_over_choices(gen):
    a = _parser().add_argument("--mode", choices=["a", "b"], metavar="M")
    assert gen.render_value("quirk", a) == "`M`"


def test_value_dest_upper_for_optional_and_dest_for_positional(gen):
    p = _parser()
    assert gen.render_value("quirk", p.add_argument("--db-path")) == "`DB_PATH`"
    assert gen.render_value("quirk", p.add_argument("target")) == "`target`"


@pytest.mark.parametrize(
    ("nargs", "expected"),
    [("?", "`[V]`"), ("*", "`[V ...]`"), ("+", "`V [V ...]`"), (2, "`V V`")],
)
def test_value_nargs_forms(gen, nargs, expected):
    a = _parser().add_argument("--x", nargs=nargs, metavar="V")
    assert gen.render_value("quirk", a) == expected


def test_value_append_action_is_repeatable(gen):
    a = _parser().add_argument("--ns", action="append", metavar="NS")
    assert gen.render_value("quirk", a) == "`NS (repeatable)`"


@pytest.mark.parametrize("choices", [{"b", "a"}, frozenset({"b", "a"})])
def test_set_choices_raise_naming_path_and_dest(gen, choices):
    a = _parser().add_argument("--mode", choices=choices)
    with pytest.raises(ValueError) as exc:
        gen.render_value("quirk zz", a)
    assert "quirk zz" in str(exc.value)
    assert "mode" in str(exc.value)


@pytest.mark.parametrize(
    ("choices", "expected"),
    [
        (["b", "a"], "`{b,a}`"),
        (("b", "a"), "`{b,a}`"),
        ({"b": 1, "a": 2}, "`{b,a}`"),
        (range(3), "`{0,1,2}`"),
    ],
)
def test_ordered_choices_render_in_their_own_order(gen, choices, expected):
    a = _parser().add_argument("--mode", choices=choices)
    assert gen.render_value("quirk", a) == expected


# --------------------------------------------------------------------------
# Default column
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"required": True}, "required"),
        ({}, "—"),
        ({"default": argparse.SUPPRESS}, "—"),
        ({"default": True}, "`true`"),
        ({"default": False}, "`false`"),
        ({"default": 24}, "`24`"),
        ({"default": 0.0}, "`0.0`"),
        ({"default": ""}, '`""`'),
        ({"default": "standard"}, "`standard`"),
        ({"default": []}, "—"),
    ],
)
def test_default_rules(gen, kwargs, expected):
    a = _parser().add_argument("--x", **kwargs)
    assert gen.render_default("quirk", a) == expected


def test_default_unsupported_type_raises(gen):
    a = _parser().add_argument("--x", default=object())
    with pytest.raises(ValueError):
        gen.render_default("quirk", a)


@pytest.mark.parametrize("value", ["/tmp/x", "~/x", "C:\\x"])
def test_env_dependent_default_raises_unless_listed(gen, monkeypatch, value):
    a = _parser().add_argument("--x", default=value)
    with pytest.raises(ValueError) as exc:
        gen.render_default("quirk zz", a)
    assert "quirk zz" in str(exc.value)
    monkeypatch.setitem(gen.ENV_DEPENDENT_DEFAULTS, ("quirk zz", "x"), "why")
    assert gen.render_default("quirk zz", a) == "(set at run time)"


def test_env_dependent_defaults_is_empty_today(gen):
    assert gen.ENV_DEPENDENT_DEFAULTS == {}


# --------------------------------------------------------------------------
# Description column and escaping
# --------------------------------------------------------------------------

def test_description_collapses_whitespace_and_expands_default(gen):
    a = _parser().add_argument("--ttl", default=24, help="Cache  TTL\n in hours (default: %(default)s)")
    assert gen.render_description("quirk", a) == "Cache TTL in hours (default: `24`)"


def test_cell_escapes_pipe(gen):
    assert gen.cell("`TOKEN|@FILE|-`") == "`TOKEN\\|@FILE\\|-`"


def test_every_table_row_has_header_column_count(built):
    header_cols = None
    for line in built.splitlines():
        if not line.startswith("|"):
            header_cols = None
            continue
        cols = len(_UNESCAPED_PIPE.findall(line))
        if header_cols is None:
            header_cols = cols
            continue
        assert cols == header_cols, f"row column count {cols} != header {header_cols}: {line}"


def test_analyze_token_positional_pipe_is_escaped(built):
    assert "TOKEN\\|@FILE\\|-" in built


# --------------------------------------------------------------------------
# Layout, order, headings
# --------------------------------------------------------------------------

def test_banner_and_regen_command(gen, built):
    first = built.splitlines()[0]
    assert "do not hand-edit" in first
    assert ("Regenerate with: .venv/bin/python -m scripts.build_cli_reference "
            "> docs/cli-reference.md") in first
    assert gen.REGEN == ".venv/bin/python -m scripts.build_cli_reference > docs/cli-reference.md"


def test_command_index_precedes_first_section(built):
    idx = built.index("| Command | Summary |")
    assert idx < built.index("\n## `quirk`\n")


def test_first_section_is_default_scan_then_dispatch_order(built):
    top = [path for level, path in _headings(built) if level == 2]
    assert top[0] == "quirk"
    expected = [f"quirk {n}" for n in _dispatch_order_from_source()]
    assert top[1:] == expected


def test_ticket_create_heading_one_level_below_ticket(built):
    heads = _headings(built)
    levels = {path: level for level, path in heads}
    assert "quirk ticket create" in levels
    assert levels["quirk ticket create"] == levels["quirk ticket"] + 1
    assert "Takes the flags of `quirk ticket` above." in built


def test_heading_anchors_are_unique(gen, built):
    from scripts.build_master_guide import base_anchor

    anchors = [base_anchor(f"`{path}`") for _, path in _headings(built)]
    dupes = sorted({a for a in anchors if anchors.count(a) > 1})
    assert not dupes, dupes


def test_wizard_rendered_from_no_option_constant(gen, built):
    section = built.split("\n## `quirk wizard`\n", 1)[1].split("\n## ", 1)[0]
    rows = [ln for ln in section.splitlines() if ln.startswith("| `")]
    assert len(rows) <= 3
    assert "--quiet" not in section
    assert "quirk wizard [-h] [--version]" in section
    assert "Takes no other option" in section
    assert "wizard" in gen.NO_OPTION_COMMANDS


def test_wizard_summary_matches_live_parser_description(gen):
    import run_scan

    with gen.isolated_env():
        parser = gen.capture(run_scan.main, ["wizard"])
    assert gen.NO_OPTION_COMMANDS["wizard"] == gen.cell(parser.description or "")


# --------------------------------------------------------------------------
# Suppressed flags (D-05)
# --------------------------------------------------------------------------

def _assert_suppressed_matches(gen, live):
    expected = set(gen.SUPPRESSED_FLAGS)
    assert live == expected, (
        f"help=SUPPRESS flags differ from SUPPRESSED_FLAGS: "
        f"unlisted={sorted(live - expected)} stale={sorted(expected - live)}"
    )


def test_suppressed_flags_constant_equals_live_set(gen):
    assert gen.SUPPRESSED_FLAGS == ()
    _assert_suppressed_matches(gen, gen.live_suppressed(gen.capture_all()))


def test_planted_suppress_flag_is_hidden_and_named(gen, monkeypatch):
    import run_scan

    original = run_scan._build_serve_parser

    def planted():
        p = original()
        p.add_argument("--zz-hidden", help=argparse.SUPPRESS)
        return p

    monkeypatch.setattr(run_scan, "_build_serve_parser", planted)
    sections = gen.capture_all()
    live = gen.live_suppressed(sections)
    assert ("quirk serve", "--zz-hidden") in live
    assert "--zz-hidden" not in gen.render(sections)
    with pytest.raises(AssertionError) as exc:
        _assert_suppressed_matches(gen, live)
    assert "('quirk serve', '--zz-hidden')" in str(exc.value)


# --------------------------------------------------------------------------
# Capture isolation (D-02)
# --------------------------------------------------------------------------

def test_build_restores_argparse_argv_and_env(gen, monkeypatch):
    monkeypatch.delenv("QUIRK_DB_PATH", raising=False)
    home = os.environ.get("HOME")
    pa = argparse.ArgumentParser.parse_args
    pka = argparse.ArgumentParser.parse_known_args
    argv = list(sys.argv)
    gen.build()
    assert argparse.ArgumentParser.parse_args is pa
    assert argparse.ArgumentParser.parse_known_args is pka
    assert sys.argv == argv
    assert "QUIRK_DB_PATH" not in os.environ
    assert os.environ.get("HOME") == home


def test_capture_raises_when_no_parser_is_reached(gen):
    with pytest.raises(RuntimeError) as exc:
        gen.capture(lambda: None, ["zz-none"])
    assert "quirk zz-none" in str(exc.value)


def test_file_written_during_capture_fails_closed(gen, monkeypatch):
    import run_scan

    original = run_scan._build_serve_parser

    def writes():
        Path(os.environ["HOME"], "leak.txt").write_text("x", encoding="utf-8")
        return original()

    monkeypatch.setattr(run_scan, "_build_serve_parser", writes)
    with pytest.raises(RuntimeError) as exc:
        gen.capture_all()
    assert "leak.txt" in str(exc.value)


# --------------------------------------------------------------------------
# Source hygiene (D-03 / A-06 / T-273-01)
# --------------------------------------------------------------------------

def test_generator_source_never_reads_help_formatting_or_env(gen):
    lines = GENERATOR.read_text(encoding="utf-8").splitlines()
    code = "\n".join(ln for ln in lines if not re.match(r"^\s*#", ln))
    for pat in (r"format_help", r"format_usage", r"\.prog\b", r"\.version\b",
                r"\.deprecated\b", r"Path\.home"):
        assert not re.search(pat, code), pat
