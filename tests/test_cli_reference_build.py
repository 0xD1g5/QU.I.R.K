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


def test_value_tuple_metavar_with_int_nargs_is_not_repeated(gen):
    """273 IN-03: argparse pairs a tuple metavar with nargs=N one to one."""
    a = _parser().add_argument("--pair", nargs=2, metavar=("KEY", "VALUE"))
    assert gen.render_value("quirk", a) == "`KEY VALUE`"


@pytest.mark.parametrize("formatter", [
    argparse.RawDescriptionHelpFormatter, argparse.RawTextHelpFormatter])
def test_raw_formatter_epilog_keeps_its_lines(gen, formatter):
    """273 IN-03: RawTextHelpFormatter subclasses RawDescriptionHelpFormatter,
    so its epilog is pre-formatted too and must not be collapsed."""
    p = argparse.ArgumentParser(prog="unit", formatter_class=formatter,
                                epilog="EXAMPLES:\n  quirk zz one\n  quirk zz two\n")
    lines: list[str] = []
    gen._render_parser(lines, "quirk zz", p)
    i = lines.index("EXAMPLES:")
    assert lines[i - 1] == "```text"
    assert lines[i + 1: i + 4] == ["  quirk zz one", "  quirk zz two", "```"]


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


def test_every_index_row_has_a_summary(built):
    """273 IN-08: a parser with no description left an empty index cell."""
    rows = [ln for ln in built.splitlines() if ln.startswith("| [`quirk")]
    assert rows
    empty = [r for r in rows if r.rstrip().endswith("|  |")]
    assert not empty, f"index rows with no summary (give the parser a description): {empty}"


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


@pytest.mark.parametrize("dest", ["action", "verb", "command", "op"])
def test_positional_choice_subsections_do_not_depend_on_dest(gen, dest):
    """273 WR-01: the first positional's choices give subsections whatever its dest."""
    p = argparse.ArgumentParser(prog="unit")
    p.add_argument(dest, choices=["create", "close"])
    p.add_argument("--x")
    lines: list[str] = []
    gen._render_parser(lines, "quirk zz", p)
    heads = [ln for ln in lines if ln.startswith("###")]
    assert heads == ["### `quirk zz create`", "### `quirk zz close`"]


def test_positional_without_choices_gets_no_subsection(gen):
    p = argparse.ArgumentParser(prog="unit")
    p.add_argument("name")
    lines: list[str] = []
    gen._render_parser(lines, "quirk zz", p)
    assert not [ln for ln in lines if ln.startswith("###")]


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


def _hidden_subcommand_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="unit", description="unit parser")
    subs = p.add_subparsers(dest="action")
    subs.add_parser("vis", help="shown")
    hidden = subs.add_parser("hidden", help=argparse.SUPPRESS)
    hidden.add_argument("--zz-inner", help="inside the hidden subcommand")
    return p


def test_planted_hidden_subcommand_is_omitted_and_named(gen):
    """273 WR-03 / D-05: a help=SUPPRESS subcommand is excluded like a
    SUPPRESS flag, never rendered as `==SUPPRESS==`, and named in the live
    suppressed set so SUPPRESSED_FLAGS must list it."""
    sections = [("quirk zz", _hidden_subcommand_parser())]
    out = gen.render(sections)
    assert "==SUPPRESS==" not in out
    assert "quirk zz hidden" not in out
    assert "--zz-inner" not in out
    usage = next(ln for ln in out.splitlines() if ln.startswith("quirk zz "))
    assert usage.endswith(" {vis} ..."), usage
    assert "### `quirk zz vis`" in out
    live = gen.live_suppressed(sections)
    assert ("quirk zz", "hidden") in live
    with pytest.raises(AssertionError) as exc:
        _assert_suppressed_matches(gen, live)
    assert "('quirk zz', 'hidden')" in str(exc.value)


def test_subcommand_alias_is_a_note_not_a_duplicate_section(gen):
    """273 IN-01: `choices` maps every alias to the same parser; render the
    primary name once and name its aliases there."""
    p = argparse.ArgumentParser(prog="unit")
    subs = p.add_subparsers(dest="action")
    subs.add_parser("ls", aliases=["list"], help="list things")
    subs.add_parser("rm", help="remove")
    out = gen.render([("quirk zz", p)])
    heads = [ln for ln in out.splitlines() if ln.startswith("###")]
    assert heads == ["### `quirk zz ls`", "### `quirk zz rm`"]
    assert "Aliases: `list`." in out
    usage = next(ln for ln in out.splitlines() if ln.startswith("quirk zz "))
    assert usage.endswith(" {ls,rm} ..."), usage
    assert [path for path, _ in gen.walk([("quirk zz", p)])] == [
        "quirk zz", "quirk zz ls", "quirk zz rm"]


def test_built_reference_never_prints_suppress_marker(built):
    assert "==SUPPRESS==" not in built
    assert argparse.SUPPRESS not in built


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


PARSE_ENTRY_POINTS = (
    "parse_args", "parse_known_args",
    "parse_intermixed_args", "parse_known_intermixed_args",
)


@pytest.mark.parametrize("method", PARSE_ENTRY_POINTS)
def test_capture_intercepts_every_parse_entry_point(gen, method):
    """273 WR-02: on 3.13+ parse_(known_)intermixed_args bypasses
    parse_known_args, so a command using it would RUN during generation."""
    ran: list[bool] = []

    def main():
        p = argparse.ArgumentParser(prog="unit")
        p.add_argument("--zz")
        getattr(p, method)([])
        ran.append(True)

    captured = gen.capture(main, ["zz"])
    assert ran == [], f"{method} was not intercepted: the command ran"
    assert any("--zz" in a.option_strings for a in captured._actions)


def test_capture_restores_every_parse_entry_point(gen):
    before = {m: getattr(argparse.ArgumentParser, m) for m in PARSE_ENTRY_POINTS}
    with pytest.raises(RuntimeError):
        gen.capture(lambda: None, ["zz-none"])
    assert {m: getattr(argparse.ArgumentParser, m) for m in PARSE_ENTRY_POINTS} == before


ISOLATED_KEYS = ("QUIRK_DB_PATH", "HOME", "QUIRK_CONFIG_PATH", "XDG_CONFIG_HOME",
                 "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME")


def test_capture_isolates_config_and_xdg_paths(gen, monkeypatch):
    """273 IN-04: every path a parser builder could read or write under
    (HOME, the DB, QUIRK_CONFIG_PATH, the XDG dirs platformdirs uses) points
    into the capture's temp dir, and each is restored afterwards."""
    import run_scan

    monkeypatch.setenv("XDG_CONFIG_HOME", "/zz/xdg-config")
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    before = {k: os.environ.get(k) for k in ISOLATED_KEYS}
    seen: dict[str, str] = {}
    original = run_scan._build_serve_parser

    def record():
        seen.update({k: os.environ.get(k, "") for k in ISOLATED_KEYS})
        return original()

    monkeypatch.setattr(run_scan, "_build_serve_parser", record)
    gen.capture_all()
    tmp = os.path.dirname(seen["QUIRK_DB_PATH"])
    assert seen["HOME"] == tmp
    for k in ISOLATED_KEYS:
        assert seen[k].startswith(tmp), (k, seen[k])
    assert {k: os.environ.get(k) for k in ISOLATED_KEYS} == before


def test_run_scan_is_imported_inside_the_isolated_env(gen):
    """273 IN-04: import-time side effects of run_scan also run isolated."""
    tree = ast.parse(GENERATOR.read_text(encoding="utf-8"))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "capture_all")
    withs = [n for n in ast.walk(fn) if isinstance(n, ast.With)
             and any("isolated_env" in ast.unparse(i.context_expr) for i in n.items)]
    assert withs, "capture_all no longer uses isolated_env()"
    inside = {id(n) for w in withs for n in ast.walk(w)}
    imports = [n for n in ast.walk(fn) if isinstance(n, ast.Import)
               and any(a.name == "run_scan" for a in n.names)]
    assert imports and all(id(n) in inside for n in imports)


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


# --------------------------------------------------------------------------
# A-03 / A-09: help strings the doc-claim ledger disproved (Task 2)
# --------------------------------------------------------------------------
#
# The generated reference republishes every `help=` string verbatim, so a
# help string that contradicts a FIXED doc-claim ledger row, or leaves out one
# of its conditions, would become the authoritative page. The A-09 audit
# compared every FIXED row of configuration.md's Scan Flags and Serve Flags
# tables with its flag's live help. A09_ROWS is the recorded snapshot of that
# candidate set (Plan 04 moves those rows out of the two sections and rewrites
# their anchors, so the set cannot be re-derived from the sections later).

LEDGER = REPO_ROOT / "docs" / "doc-claim-ledger.jsonl"
A09_SECTIONS = ("### `quirk` — Scan Flags", "### `quirk serve` — Dashboard Flags")

A09_ROWS: dict[str, str] = {
    "DCL-CONFIG-B-0967": "--help",
    "DCL-CONFIG-B-0968": "--targets-file",
    "DCL-CONFIG-B-0209": "--score-profile",
    "DCL-CONFIG-B-0210": "--score-profile",
    "DCL-CONFIG-B-0221": "--resume",
    "DCL-CONFIG-B-0222": "--resume",
    "DCL-CONFIG-B-0969": "--resume-scan-id",
    "DCL-CONFIG-B-0970": "--allow-internal-targets",
    "DCL-CONFIG-B-0971": "--allow-cleartext-broker-probe",
    "DCL-CONFIG-B-0972": "--allow-insecure-jwks",
    "DCL-CONFIG-B-0973": "--db-path",
    "DCL-CONFIG-B-0974": "--auth-bearer",
    "DCL-CONFIG-B-0975": "--auth-api-key",
    "DCL-CONFIG-B-0976": "--auth-api-key-query",
    "DCL-CONFIG-B-0977": "--auth-basic",
    "DCL-CONFIG-B-0224": "--inventory-code-signing",
    "DCL-CONFIG-B-0978": "--fuzz",
    "DCL-CONFIG-B-0979": "--fuzz-jwt-alg-confusion",
    "DCL-CONFIG-B-0228": "--fuzz-budget",
    "DCL-CONFIG-B-0980": "--enable-bacnet",
    "DCL-CONFIG-B-0981": "--insecure",
    "DCL-CONFIG-B-0259": "--insecure",
}

# flag -> phrases that must be ABSENT from its live help (the disproved or
# incomplete wording the audit replaced).
DISPROVEN_HELP: dict[str, tuple[str, ...]] = {
    "--allow-internal-targets": ("Permit SAML/broker fetches", "Emits HIGH advisory per affected target"),
    "--allow-cleartext-broker-probe": ("advisory per affected target",),
    "--allow-insecure-jwks": ("advisory per affected target",),
    "--fuzz": ("Requires --openapi-spec",),
    "--fuzz-jwt-alg-confusion": ("Requires --fuzz. Attempts",),
    "--fuzz-budget": ("Hard maximum: 500.",),
    "--enable-bacnet": ("single directed-unicast Who-Is",),
    "--score-profile": ("(lenient|balanced|strict). Does NOT",),
    "--resume": ("Reuse cache if valid",),
    "--db-path": ("Required when --job-id is set",),
    "--auth-basic": ("do not pre-encode). Bare flag",),
    "--insecure": ("with no QUIRK_API_TOKEN set",),
}

# flag -> key facts that must be PRESENT in its live help.
CORRECTED_HELP: dict[str, tuple[str, ...]] = {
    "--allow-internal-targets": (
        "JWT/JWKS", "OpenAPI", "SAML", "fuzzer", "169.254.169.254",
        "Broker probes never read this flag",
        "Only the SAML scanner emits a HIGH advisory, one per internal target",
    ),
    "--allow-cleartext-broker-probe": ("one HIGH advisory per RabbitMQ host", "Redis targets get none"),
    "--allow-insecure-jwks": ("HIGH finding", "readiness score"),
    "--fuzz": ("scan.openapi_spec_path", "--openapi-spec overrides"),
    "--fuzz-jwt-alg-confusion": ("--auth-bearer", "RS256", "control token"),
    "--fuzz-budget": ("500", "only when --fuzz is set"),
    "--enable-bacnet": ("Who-Is", "two ReadProperty requests"),
    "--score-profile": ("intelligence.profile", "balanced"),
    "--resume": ("only when --cache is also set",),
    "--db-path": ("--job-id", "nothing checks", "output.db_path"),
    "--auth-basic": ("a value with no colon is rejected",),
    "--insecure": ("QUIRK_API_TOKEN", "security.api_token", "exit code 2"),
}

# flag -> why the live help already states the full corrected fact.
HELP_AUDIT_CONSISTENT: dict[str, str] = {
    "--help": "row 0967 is about the guide table's flag order versus --help output; "
              "no help string states an order, and the generated page lists flags "
              "in registration order",
    "--targets-file": "help already says it replaces targets.fqdns and targets.cidrs "
                      "(does not merge) and keeps include_ips/exclude_ips",
    "--resume-scan-id": "help states no checkpoint precondition; the row's --db-path "
                        "condition is stale since Phase 237 D-14 (stage checkpoints "
                        "fall back to output.db_path), so it must not be added. Since "
                        "273 WR-04 resume reads checkpoints from the DB they were "
                        "written to, which the --db-path help states",
    "--auth-bearer": "help never said the header is stripped; it lists the reference forms",
    "--auth-api-key": "help says the key is sent as the X-Api-Key header",
    "--auth-api-key-query": "help says the key goes on the fetch URL as a query parameter, "
                            "never a header, and never said it is redacted before sending",
    "--inventory-code-signing": "help names LDAP userCertificate and the TLS EKU check "
                                "and never said the EKU check finds nothing",
}


@pytest.fixture(scope="module")
def live_help(gen) -> dict[str, str]:
    out: dict[str, str] = {}
    for path, p in gen.walk(gen.capture_all()):
        if path not in ("quirk", "quirk serve"):
            continue
        for a in p._actions:
            for opt in a.option_strings:
                out.setdefault(opt, " ".join((a.help or "").split()))
    return out


def _ledger_rows() -> list[dict]:
    import json

    return [json.loads(ln) for ln in LEDGER.read_text(encoding="utf-8").splitlines() if ln.strip()]


@pytest.mark.parametrize("flag", sorted(DISPROVEN_HELP))
def test_disproven_help_phrases_absent(live_help, flag):
    assert flag in live_help, f"{flag} is not a live flag"
    for phrase in DISPROVEN_HELP[flag]:
        assert phrase not in live_help[flag], f"{flag} help still says {phrase!r}"


@pytest.mark.parametrize("flag", sorted(CORRECTED_HELP))
def test_corrected_help_pinned(live_help, flag):
    assert flag in live_help, f"{flag} is not a live flag"
    missing = [fact for fact in CORRECTED_HELP[flag] if fact not in live_help[flag]]
    assert not missing, f"{flag} help is missing {missing}: {live_help[flag]!r}"


def test_help_audit_corrected_and_disproven_keys_agree():
    assert set(CORRECTED_HELP) == set(DISPROVEN_HELP)
    assert not set(CORRECTED_HELP) & set(HELP_AUDIT_CONSISTENT)


def test_help_audit_covers_ledger_rows():
    rows = _ledger_rows()
    by_id = {r["id"]: r for r in rows}
    missing_ids = sorted(i for i in A09_ROWS if i not in by_id)
    assert not missing_ids, f"A09_ROWS ids absent from the ledger: {missing_ids}"
    accounted = set(CORRECTED_HELP) | set(HELP_AUDIT_CONSISTENT)
    unaccounted = sorted({f for f in A09_ROWS.values() if f not in accounted})
    assert not unaccounted, f"audited flags with no verdict: {unaccounted}"
    live_candidates = sorted(
        r["id"] for r in rows
        if r.get("doc") == "docs/configuration.md"
        and r.get("status") == "FIXED"
        and r.get("section") in A09_SECTIONS
    )
    escaped = [i for i in live_candidates if i not in A09_ROWS]
    assert not escaped, f"FIXED Scan/Serve rows missing from the A-09 audit: {escaped}"


def test_wizard_rejects_options(gen, built, tmp_path):
    from tests.cli_helpers import run_cli

    env = dict(os.environ)
    env["QUIRK_DB_PATH"] = str(tmp_path / "quirk.db")
    proc = run_cli(["wizard", "--quiet"], env=env)
    assert proc.returncode == 2, proc.stderr
    assert "takes no options" in proc.stderr
    assert not (tmp_path / "quirk.db").exists()

    section = "## `quirk wizard`\n" + built.split("\n## `quirk wizard`\n", 1)[1].split("\n## ", 1)[0]
    lines: list[str] = []
    gen._render_no_option(lines, "quirk wizard", gen.NO_OPTION_COMMANDS["wizard"])
    assert section.rstrip("\n") == "\n".join(lines).rstrip("\n")
    assert "--quiet" not in section
