"""GUIDE-01: every operator hint names something that exists (Phase 243 D-01, D-01a, D-02, D-03, D-03a).

The hints are enumerated from source at run time, never from a hand list:

* every ``ErrorEntry.fix`` in ``quirk.errors.ERROR_REGISTRY``;
* every reachable string literal (docstrings and ``help=`` excluded, f-strings
  flattened) in ``quirk/cli/doctor_cmd.py`` and the two modules whose messages
  doctor prints (``quirk/util/scanner_binaries.py``,
  ``quirk/dashboard/api/deps.py``), minus the direct arguments of
  ``format_error(...)`` (those are error codes, checked against the registry by
  ``test_doctor_format_error_codes_exist_in_registry``).

Each reference a hint contains is resolved against the live artifact it names:

* **Commands** (``quirk ...`` / ``run_scan.py ...``) structurally: the first word
  must be one of the top-level names ``run_scan.main`` dispatches on
  (``_sys.argv[1] == "<name>"``, read from the AST), each following word must be
  one of the current level's real ``{choices}`` (from ``--help``), and each
  ``--flag`` must appear, as a whole token, in the deepest level's real help.
  A ``--help`` exit code is never used as proof: argparse prints help and exits
  0 for ``quirk dashboard up --help`` too.
* **Standalone flags** (a ``--flag`` outside a command span) against the main
  scan parser's help, or the help of a subcommand the same hint names.
* **HTTP headers** against the headers the dashboard middleware reads or emits
  (AST of ``middleware/{auth,csrf,rate_limit}.py``).
* **HTTP routes** (``GET /api/...``) against ``create_app().routes``, method-aware.
* **Config keys**: dotted paths whose first segment is an ``AppConfig`` field
  (backticked or not), walked through the dataclass schema; a backticked bare
  snake_case token in a hint that mentions config.yaml is a top-level block.
* **Doc paths** against ``git ls-files docs`` and ``#anchors`` against the
  heading slugs of that file; any other ``*.md`` / ``*.py`` path must be
  git-tracked (never ``Path.exists()``: ``CLAUDE.md`` exists locally but is
  untracked).
* **Env vars** (``QUIRK_*``) against the names ``quirk/`` actually reads.

Bans are separate tests so the failing node names the rule: no hint recommends
``cmvp refresh`` (it has corrupted the CMVP cache, RVW-022), and no hint names
``CLAUDE.md``, ``.planning`` or an internal ``Phase N``.

Non-vacuity: per-category reference floors, and a detector self-test that feeds
the resolver known-bad and known-good hints.
"""
from __future__ import annotations

import ast
import dataclasses
import functools
import os
import re
import shutil
import typing
from collections import Counter
from pathlib import Path

from tests.cli_helpers import run_cli, run_fork_safe
from tests.test_install_hint_package_name import reachable_literals, tracked_files

REPO = Path(__file__).resolve().parent.parent
RUN_SCAN = REPO / "run_scan.py"
DOCTOR = REPO / "quirk" / "cli" / "doctor_cmd.py"
DOCTOR_SOURCES = (
    DOCTOR,
    REPO / "quirk" / "util" / "scanner_binaries.py",
    REPO / "quirk" / "dashboard" / "api" / "deps.py",
)
MIDDLEWARE = tuple(
    REPO / "quirk" / "dashboard" / "api" / "middleware" / f"{n}.py"
    for n in ("auth", "csrf", "rate_limit")
)

# External tools are out of scope: a backticked span that starts with one of
# these names is a third-party command (``pip install ...``, ``lsof -i``,
# ``playwright install chromium``, ``man 5 crontab``), not a QUIRK command, and
# is neither resolved nor scanned for QUIRK flags. Allow-listed by name only.
EXTERNAL_TOOLS = frozenset({"pip", "pip3", "brew", "apt", "lsof", "playwright", "man"})

BANS = {
    "cmvp_refresh": re.compile(r"cmvp\s+refresh"),
    "claude_md": re.compile(r"CLAUDE\.md"),
    "planning_dir": re.compile(r"\.planning"),
    "internal_phase": re.compile(r"\bPhase \d"),
}
INTERNAL_BANS = ("claude_md", "planning_dir", "internal_phase")

# Reference floors (non-vacuity). Measured on the pre-fix tree (HEAD ec9892ab plus
# this file, the RED commit of plan 243-01) and on the post-fix tree (Task 2):
#   category                  RED  post-fix
#   commands                   17       13   (4 removed: 2x cmvp refresh, quirk config, quirk init)
#   subcommand_flags            4        3   (--dns removed)
#   standalone_flags            9        9
#   headers                     3        4
#   routes                      4        4
#   config_keys_backticked      2        9   (backticked dotted keys + backticked bare blocks)
#   config_keys_unbackticked    6        6
#   doc_paths                   2        5
#   env_vars                    8        8
#   top_level_names            17       17
# Since 243-REVIEW WR-01 the floors count RESOLVED references (``resolve()``),
# not extractions, so a reference that stops resolving lowers its count. Resolved
# counts on the post-review tree: commands 13, subcommand_flags 3,
# standalone_flags 9, headers 4, routes 4, config_keys_backticked 9,
# config_keys_unbackticked 6, doc_paths 6, env_vars 8.
# Each floor is at or below min(RED, post-fix), rounded down with headroom where
# the count allows it, so neither tree can fall below it. Never raise a floor
# above a measurement, and never lower one to get green.
FLOORS = {
    "commands": 12,
    "subcommand_flags": 3,
    "standalone_flags": 8,
    "headers": 3,
    "routes": 3,
    "config_keys_backticked": 2,
    "config_keys_unbackticked": 5,
    "doc_paths": 2,
    "env_vars": 6,
}
TOP_LEVEL_FLOOR = 17

_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_FLAG = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]*")
_HEADER = re.compile(r"(?<![\w-])(X-[A-Za-z][A-Za-z-]*[A-Za-z]|Authorization|Retry-After)(?![\w-])")
_ROUTE = re.compile(r"(?:\b(GET|POST|PUT|PATCH|DELETE)\s+)?(?<![\w])(/api(?:/[\w{}-]+)*)")
_DOC = re.compile(r"(?<![\w/.-])(docs/[\w/.-]*?\.md)(#[\w-]+)?")
_PATHLIKE = re.compile(r"(?<![\w/.~-])((?:[\w.-]+/)*[\w-]+(?:\.[\w-]+)*\.(?:md|py))(?![\w])")
_ENV = re.compile(r"(?<![\w])(QUIRK_[A-Z0-9_]*[A-Z0-9])(?![\w])")
_BACKTICK = re.compile(r"`([^`]+)`")
_BARE_BLOCK = re.compile(r"[a-z][a-z0-9_]*")
_BLOCK_AFTER = re.compile(r"\s+block\b")
_DOTTED = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+")
_FILE_EXTS = frozenset({
    "yaml", "yml", "json", "md", "py", "csv", "txt", "toml", "db", "cfg",
    "ini", "log", "html", "pdf", "sh", "xml", "pem", "crt", "key",
})
_UNTICKED_CMD = re.compile(
    r"(?<![\w`./-])(?:quirk|run_scan\.py)((?: +(?:--[a-z][\w-]*|[a-z][a-z0-9-]*|<[^>\s]+>))+)"
)


# --------------------------------------------------------------------------
# Live artifacts
# --------------------------------------------------------------------------

@functools.lru_cache(maxsize=None)
def top_level_names() -> frozenset[str]:
    """Names ``run_scan.main`` dispatches on via ``_sys.argv[1] == "<name>"``."""
    tree = ast.parse(RUN_SCAN.read_bytes(), filename=str(RUN_SCAN))
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    names = set()
    for node in ast.walk(main):
        if not (isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ast.Eq)):
            continue
        left, right = node.left, node.comparators[0]
        if not (isinstance(right, ast.Constant) and isinstance(right.value, str)):
            continue
        if (
            isinstance(left, ast.Subscript)
            and isinstance(left.slice, ast.Constant)
            and left.slice.value == 1
            and isinstance(left.value, ast.Attribute)
            and left.value.attr == "argv"
        ):
            names.add(right.value)
    return frozenset(names)


@functools.lru_cache(maxsize=None)
def _raw_help(path: tuple[str, ...]) -> str:
    env = dict(os.environ)
    env.update({"COLUMNS": "200", "NO_COLOR": "1"})
    env.pop("FORCE_COLOR", None)
    result = run_cli([*path, "--help"], timeout=30, env=env)
    out = _ANSI.sub("", result.stdout or "")
    # WR-01: a crashed or empty ``--help`` must fail loudly, never read as
    # "this parser has no actions and no flags".
    assert result.returncode == 0 and out.strip(), (
        f"`quirk {' '.join(path)} --help` exited {result.returncode} with "
        f"{len(out)} chars of stdout: {result.stderr[-500:]!r}"
    )
    return out


def help_text(path: tuple[str, ...]) -> str:
    """Real ``--help`` output for ``path``, ANSI-stripped and whitespace-normalised."""
    return " ".join(_raw_help(path).split())


def parse_choices(raw: str) -> frozenset[str]:
    """The ``{a,b,c}`` subcommand choices in one ``--help`` text.

    WR-01: raises when the usage line shows a positional ``{a,b}`` group (a
    parser with subcommands) but the ``positional arguments:`` block does not
    parse, so a help-format change cannot silently turn every action word into
    a pass. A ``{x,y}`` group that follows an option (``--format {text,json}``)
    is an option's choices, not subcommands, and is ignored.
    """
    assert raw.strip(), "empty --help text"
    m = re.search(r"positional arguments:\s*\n\s*\{([\w,-]+)\}", raw)
    if m:
        return frozenset(m.group(1).split(","))
    usage = raw.split("\n\n", 1)[0]
    for g in re.finditer(r"\{[\w,-]+\}", usage):
        before = usage[: g.start()].split()
        prev = before[-1] if before else ""
        is_option_value = prev.lstrip("[").startswith("-") and not prev.endswith("]")
        if not is_option_value:
            raise AssertionError(
                f"usage shows subcommands {g.group(0)} but no parsable "
                f"'positional arguments:' block:\n{raw[:800]}"
            )
    return frozenset()


def help_choices(path: tuple[str, ...]) -> frozenset[str]:
    """The ``{a,b,c}`` subcommand choices of ``path``'s positional arguments."""
    return parse_choices(_raw_help(path))


def takes_positionals(path: tuple[str, ...]) -> bool:
    """True when ``path``'s real help lists any positional argument."""
    return "positional arguments:" in _raw_help(path)


def has_flag(path: tuple[str, ...], flag: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(flag)}(?![\w-])", help_text(path)) is not None


@functools.lru_cache(maxsize=None)
def middleware_headers() -> frozenset[str]:
    """Headers the dashboard middleware reads (``headers.get``), authenticates
    (``HTTPBearer`` => Authorization) or emits (``headers={...}``)."""
    found = set()
    for f in MIDDLEWARE:
        tree = ast.parse(f.read_bytes(), filename=str(f))
        consts = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        consts[t.id] = node.value.value
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "get"
                and isinstance(node.func.value, ast.Attribute)
                and node.func.value.attr == "headers"
                and node.args
            ):
                a = node.args[0]
                if isinstance(a, ast.Constant) and isinstance(a.value, str):
                    found.add(a.value)
                elif isinstance(a, ast.Name) and a.id in consts:
                    found.add(consts[a.id])
            elif isinstance(node, ast.Name) and node.id == "HTTPBearer":
                found.add("Authorization")
            elif isinstance(node, ast.keyword) and node.arg == "headers" and isinstance(node.value, ast.Dict):
                for k in node.value.keys:
                    if isinstance(k, ast.Constant) and isinstance(k.value, str):
                        found.add(k.value)
    return frozenset(found)


def _template(path: str) -> str:
    return re.sub(r"\{[^}]*\}", "{}", path.rstrip("/")) or "/"


def collect_routes(routes, prefix: str = "") -> set[tuple[str, str]]:
    """Walk APIRoutes, descending into include_router() wrappers.

    Same technique as tests/test_sensor_ingest.py::_all_route_paths: on
    fastapi>=0.141 ``app.routes`` holds ``_IncludedRouter`` wrappers whose
    APIRoutes live under ``original_router.routes`` with the prefix on
    ``include_context.prefix``; older fastapi flattens them.
    """
    from fastapi.routing import APIRoute

    out: set[tuple[str, str]] = set()
    for route in routes:
        if type(route).__name__ == "_IncludedRouter":
            sub = getattr(route.include_context, "prefix", "") or ""
            out |= collect_routes(route.original_router.routes, prefix + sub)
        elif isinstance(route, APIRoute):
            for method in route.methods or ():
                out.add((method, _template(prefix + route.path)))
    return out


@functools.lru_cache(maxsize=None)
def api_routes() -> frozenset[tuple[str, str]]:
    from quirk.dashboard.api.app import create_app

    return frozenset(collect_routes(create_app().routes))


def _app_config():
    from quirk.config import AppConfig

    return AppConfig


@functools.lru_cache(maxsize=None)
def config_key_re() -> re.Pattern:
    AppConfig = _app_config()
    tops = sorted((f.name for f in dataclasses.fields(AppConfig)), key=len, reverse=True)
    return re.compile(rf"(?<![\w.])((?:{'|'.join(tops)})(?:\.[a-z_][a-z0-9_]*)+)")


def _dataclass_of(tp):
    if dataclasses.is_dataclass(tp):
        return tp
    for arg in typing.get_args(tp):
        if dataclasses.is_dataclass(arg):
            return arg
    return None


def config_path_ok(dotted: str) -> bool:
    cls = _app_config()
    for seg in dotted.split("."):
        cls = _dataclass_of(cls)
        if cls is None or seg not in {f.name for f in dataclasses.fields(cls)}:
            return False
        cls = typing.get_type_hints(cls).get(seg)
    return True


@functools.lru_cache(maxsize=None)
def tracked_set() -> frozenset[str]:
    git = shutil.which("git") or "/usr/bin/git"
    r = run_fork_safe([git, "-C", str(REPO), "ls-files", "-z"], check=True)
    return frozenset(p for p in r.stdout.split("\0") if p)


@functools.lru_cache(maxsize=None)
def doc_anchors(rel: str) -> frozenset[str]:
    from scripts.build_master_guide import HEADING_RE, AnchorAllocator, _iter_lines

    alloc = AnchorAllocator()
    out = set()
    text = (REPO / rel).read_text(encoding="utf-8")
    for line, in_fence in _iter_lines(text):
        if in_fence:
            continue
        m = HEADING_RE.match(line)
        if m:
            out.add(alloc.allocate(m.group(2).strip()))
    return frozenset(out)


@functools.lru_cache(maxsize=None)
def env_vars_read() -> frozenset[str]:
    """``QUIRK_*`` names read via os.environ.get / os.getenv / os.environ[...]."""
    names = set()
    for f in tracked_files(("quirk",)):
        if f.suffix != ".py" or not f.is_file():
            continue
        tree = ast.parse(f.read_bytes(), filename=str(f))
        consts = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        consts[t.id] = node.value.value

        def lit(n):
            if isinstance(n, ast.Constant) and isinstance(n.value, str):
                return n.value
            if isinstance(n, ast.Name):
                return consts.get(n.id)
            return None

        for node in ast.walk(tree):
            arg = None
            if isinstance(node, ast.Call) and node.args:
                fn = node.func
                if isinstance(fn, ast.Attribute) and fn.attr == "get" and (
                    (isinstance(fn.value, ast.Attribute) and fn.value.attr == "environ")
                    or (isinstance(fn.value, ast.Name) and fn.value.id == "environ")
                ):
                    arg = node.args[0]
                elif (isinstance(fn, ast.Attribute) and fn.attr == "getenv") or (
                    isinstance(fn, ast.Name) and fn.id == "getenv"
                ):
                    arg = node.args[0]
            elif isinstance(node, ast.Subscript) and (
                (isinstance(node.value, ast.Attribute) and node.value.attr == "environ")
                or (isinstance(node.value, ast.Name) and node.value.id == "environ")
            ):
                arg = node.slice
            value = lit(arg) if arg is not None else None
            if value and value.startswith("QUIRK_"):
                names.add(value)
    return frozenset(names)


# --------------------------------------------------------------------------
# Hint enumeration
# --------------------------------------------------------------------------

def _format_error_args(path: Path) -> set[tuple[int, str]]:
    tree = ast.parse(path.read_bytes(), filename=str(path))
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "format_error":
            for a in node.args:
                if isinstance(a, ast.Constant) and isinstance(a.value, str):
                    out.add((a.lineno, a.value))
    return out


def all_hints() -> list[tuple[str, str]]:
    from quirk.errors import ERROR_REGISTRY

    hints = [(f"errors:{code}", entry.fix) for code, entry in ERROR_REGISTRY.items()]
    for src in DOCTOR_SOURCES:
        skip = _format_error_args(src)
        for rel, lineno, text in reachable_literals([src]):
            if (lineno, text) in skip:
                continue
            hints.append((f"{Path(rel).name}:{lineno}", text))
    return hints


# --------------------------------------------------------------------------
# Resolver
# --------------------------------------------------------------------------

def _clean(tok: str) -> str:
    return tok.strip(".,;:()'\"")


def _is_placeholder(tok: str) -> bool:
    return tok.startswith("<") or tok in ("...", "…") or re.fullmatch(r"[A-Z][A-Z0-9_]*", tok) is not None


def resolve_command(words: list[str], strict: bool) -> tuple[tuple[str, ...], list[str], list[str]]:
    """Resolve the words after ``quirk``; return (deepest path, flags, problems)."""
    words = [_clean(w) for w in words if _clean(w)]
    path: tuple[str, ...] = ()
    problems: list[str] = []
    flags: list[str] = []
    positional = True
    for w in words:
        if w.startswith("--"):
            positional = False
            flags.append(w.split("=")[0])
            continue
        if not positional or _is_placeholder(w):
            positional = False
            continue
        if not path:
            if w not in top_level_names():
                problems.append(f"command: unknown subcommand {w!r}")
                return path, [], problems
            path = (w,)
            continue
        choices = help_choices(path)
        if w in choices:
            path = (*path, w)
            continue
        positional = False
        if choices:
            # WR-01: unbackticked ``quirk compliance frob`` is resolved too.
            problems.append(f"command: 'quirk {' '.join(path)}' has no action {w!r}")
        elif strict and not takes_positionals(path):
            # WR-01: a leaf that takes no positional argument (``quirk serve``)
            # rejects any extra bare word.
            problems.append(f"command: 'quirk {' '.join(path)}' takes no argument {w!r}")
    for flag in flags:
        if not has_flag(path, flag):
            problems.append(f"command: {' '.join(('quirk', *path))!r} has no flag {flag}")
    return path, flags, problems


def extract(text: str) -> dict:
    """Every reference in ``text``, by category."""
    refs = {
        "commands": [],  # (words, strict)
        "subcommand_flags": [],
        "standalone_flags": [],
        "headers": _HEADER.findall(text),
        "routes": [(m.group(1), m.group(2)) for m in _ROUTE.finditer(text)],
        "config_keys_backticked": [],
        "config_keys_unbackticked": [],
        "config_blocks": [],
        "doc_paths": [(m.group(1), m.group(2)) for m in _DOC.finditer(text)],
        "other_paths": [],
        "env_vars": _ENV.findall(text),
    }
    outside = text
    spans = []
    for m in _BACKTICK.finditer(text):
        spans.append((m.group(1), bool(_BLOCK_AFTER.match(text, m.end()))))
        outside = outside[: m.start()] + " " * (m.end() - m.start()) + outside[m.end():]
    mentions_config = "config.yaml" in text
    tops = {f.name for f in dataclasses.fields(_app_config())}
    for span, block_after in spans:
        words = span.split()
        if not words:
            continue
        head = words[0]
        if head in ("quirk", "run_scan.py"):
            if len(words) > 1:
                refs["commands"].append((words[1:], True))
        elif head in EXTERNAL_TOOLS:
            continue
        elif head.startswith("--"):
            refs["standalone_flags"].extend(_FLAG.findall(span))
        elif len(words) == 1 and _BARE_BLOCK.fullmatch(head) and (
            block_after or (mentions_config and "_" in head)
        ):
            # WR-01: "`scanner` block" is a block reference even without an
            # underscore.
            refs["config_blocks"].append(head)
        elif (
            len(words) == 1
            and mentions_config
            and _DOTTED.fullmatch(head)
            and head.rsplit(".", 1)[1] not in _FILE_EXTS
            and head.split(".", 1)[0] not in tops
        ):
            # WR-01: a backticked dotted key whose top-level block is not an
            # AppConfig field (`jwt_scanner.enabled`); config_key_re() only
            # sees keys that start with a real field.
            refs["config_keys_backticked"].append(head)
        for m in config_key_re().finditer(span):
            refs["config_keys_backticked"].append(m.group(1))
    covered = outside
    for m in _UNTICKED_CMD.finditer(outside):
        refs["commands"].append((m.group(1).split(), False))
        covered = covered[: m.start()] + " " * (m.end() - m.start()) + covered[m.end():]
    refs["standalone_flags"].extend(_FLAG.findall(covered))
    for m in config_key_re().finditer(outside):
        refs["config_keys_unbackticked"].append(m.group(1))
    for m in _PATHLIKE.finditer(text):
        p = m.group(1)
        if not p.startswith("docs/") and p != "run_scan.py":
            refs["other_paths"].append(p)
    return refs


def resolve(text: str) -> tuple[list[str], Counter]:
    """Resolve every reference in ``text`` (bans not included).

    Returns (problems, resolved): ``resolved`` counts, by floor category, only
    the references that resolved, so the floors measure resolutions rather than
    extractions (WR-01).
    """
    refs = extract(text)
    problems: list[str] = []
    resolved: Counter = Counter()
    named_paths: set[tuple[str, ...]] = {()}
    for words, strict in refs["commands"]:
        path, flags, probs = resolve_command(words, strict)
        problems.extend(probs)
        named_paths.add(path)
        if not probs:
            resolved["commands"] += 1
            resolved["subcommand_flags"] += len(flags)
    for flag in refs["standalone_flags"]:
        if any(has_flag(p, flag) for p in named_paths):
            resolved["standalone_flags"] += 1
        else:
            problems.append(f"flag: {flag} is not in the help of quirk or any subcommand this hint names")
    for h in refs["headers"]:
        if h in middleware_headers():
            resolved["headers"] += 1
        else:
            problems.append(f"header: {h} is not read or emitted by the dashboard middleware")
    routes = api_routes()
    paths = {p for _, p in routes}
    for verb, path in refs["routes"]:
        t = _template(path)
        if verb and (verb, t) not in routes:
            problems.append(f"route: {verb} {path} does not exist")
        elif not verb and t not in paths:
            problems.append(f"route: {path} does not exist")
        else:
            resolved["routes"] += 1
    for cat in ("config_keys_backticked", "config_keys_unbackticked"):
        for key in refs[cat]:
            if config_path_ok(key):
                resolved[cat] += 1
            else:
                problems.append(f"config: {key} is not in the AppConfig schema")
    tops = {f.name for f in dataclasses.fields(_app_config())}
    for block in refs["config_blocks"]:
        if block in tops:
            # A backticked bare block (`jwt_scanner`) is a backticked config reference too.
            resolved["config_keys_backticked"] += 1
        else:
            problems.append(f"config: block {block!r} is not an AppConfig field")
    for doc, anchor in refs["doc_paths"]:
        if doc not in tracked_set():
            problems.append(f"doc: {doc} is not a tracked file")
        elif anchor and anchor[1:] not in doc_anchors(doc):
            problems.append(f"doc: {doc}{anchor} matches no heading")
        else:
            resolved["doc_paths"] += 1
    for p in refs["other_paths"]:
        if p not in tracked_set():
            problems.append(f"file: {p} is not a tracked file")
    for ev in refs["env_vars"]:
        if ev in env_vars_read():
            resolved["env_vars"] += 1
        else:
            problems.append(f"env: {ev} is never read by quirk/")
    return problems, resolved


def resolve_problems(text: str) -> list[str]:
    """Every reference in ``text`` that does not resolve (bans not included)."""
    return resolve(text)[0]


def ban_problems(text: str, rules=tuple(BANS)) -> list[str]:
    return [f"banned ({r}): {BANS[r].pattern}" for r in rules if BANS[r].search(text)]


def all_problems(text: str) -> list[str]:
    return resolve_problems(text) + ban_problems(text)


def _report(bad: list[str], rule: str) -> str:
    return f"{len(bad)} operator hint problem(s) ({rule}):\n" + "\n".join(bad)


# --------------------------------------------------------------------------
# Tests
# --------------------------------------------------------------------------

def test_registry_and_doctor_hints_resolve():
    bad = [f"{src}: {p}" for src, text in all_hints() for p in resolve_problems(text)]
    assert not bad, _report(bad, "GUIDE-01 D-01/D-01a: every reference must resolve")


def test_no_hint_recommends_cmvp_refresh():
    bad = [f"{src}: {p}" for src, text in all_hints() for p in ban_problems(text, ("cmvp_refresh",))]
    assert not bad, _report(bad, "D-02: re-verify the CMVP cache by hand, never via cmvp refresh")


def test_no_hint_names_untracked_or_internal_references():
    bad = []
    for src, text in all_hints():
        bad += [f"{src}: {p}" for p in ban_problems(text, INTERNAL_BANS)]
        refs = extract(text)
        for doc, _ in refs["doc_paths"]:
            if doc not in tracked_set():
                bad.append(f"{src}: untracked {doc}")
        for p in refs["other_paths"]:
            if p not in tracked_set():
                bad.append(f"{src}: untracked {p}")
    assert not bad, _report(bad, "D-01/D-02: no untracked file, .planning or internal Phase N")


def test_doctor_format_error_codes_exist_in_registry():
    from quirk.cli import doctor_cmd
    from quirk.errors import ERROR_REGISTRY
    from quirk.util.scanner_binaries import SCANNER_BINARIES

    codes = {v for _, v in _format_error_args(DOCTOR)}
    codes |= set(doctor_cmd._BINARY_TO_CODE.values())
    codes |= {sb.error_code for sb in SCANNER_BINARIES.values()}
    assert len(codes) >= 4
    missing = sorted(c for c in codes if c not in ERROR_REGISTRY)
    assert not missing, f"doctor passes unregistered codes to format_error: {missing}"


def _category_counts() -> Counter:
    """Resolved references per floor category across every shipped hint."""
    counts: Counter = Counter()
    for _, text in all_hints():
        counts.update(resolve(text)[1])
    return counts


def test_reference_floors_are_met():
    counts = _category_counts()
    low = {cat: (counts[cat], floor) for cat, floor in FLOORS.items() if counts[cat] < floor}
    assert not low, f"resolver extracted too few references (count, floor): {low}; full counts {dict(counts)}"
    assert len(top_level_names()) >= TOP_LEVEL_FLOOR, sorted(top_level_names())
    assert len(middleware_headers()) >= 4, sorted(middleware_headers())


def test_install_005_matches_doctor_python_bounds():
    from quirk.cli import doctor_cmd
    from quirk.errors import ERROR_REGISTRY

    lo, hi = doctor_cmd._PYTHON_MIN, doctor_cmd._PYTHON_MAX_EXCLUSIVE
    want = f"{lo[0]}.{lo[1]} to {hi[0]}.{hi[1] - 1}"
    assert want in ERROR_REGISTRY["INSTALL-005"].fix


def test_resolver_flags_known_bad_hints():
    bad = [
        "Start the dashboard with `quirk dashboard up` and retry.",
        "Start the dashboard with quirk dashboard up and retry.",
        "Verify DNS or run `quirk config --dns x`.",
        "Send the token in the X-Quirk-Auth header.",
        "Check `jwt_scanner` block in your config.yaml.",
        "List jobs via GET /api/jobs.",
        "See CLAUDE.md for details.",
        "Run `quirk compliance cmvp refresh`.",
        "QRAMM module not installed — run Phase 51 first",
        "See docs/operators-guide.md#no-such-anchor.",
        "See docs/not-a-file.md.",
        "Set scan.no_such_key in config.yaml.",
        "Re-run with --no-such-flag and inspect logs.",
        "Re-run with --verbos and inspect logs.",
        "Run `quirk schedule frobnicate <name>`.",
        "Run `quirk serve --no-such-flag`.",
        "Set QUIRK_NO_SUCH_VARIABLE first.",
        # 243-REVIEW WR-01 counterexamples (each returned [] before the fix):
        "Run `quirk serve frobnicate`.",
        "Check `jwt_scanner.enabled` in your config.yaml.",
        "Check `scanner` block in your config.yaml.",
        "Run quirk compliance frob now.",
    ]
    missed = [h for h in bad if not all_problems(h)]
    assert not missed, f"resolver accepted known-bad hints: {missed}"

    good = [
        "Use `quirk serve --port <other>`.",
        "Use quirk serve --port 9000 instead.",
        "Set scan.ports_tls in config.yaml.",
        "Re-run with --verbose and inspect logs.",
        "Re-run with `--verbose` and inspect logs.",
        "Remove it with `quirk schedule remove <name>`.",
        "Send the token in the `X-API-Key` header, or as `Authorization: Bearer <token>`.",
        "Increase `scan.timeouts.ssh_seconds` in config.yaml.",
        "List scans via GET /api/scans.",
        "Fetch GET /api/jobs/{job_id}.",
        "See docs/operators-guide.md#75-cmvp-validated-modules-cache.",
        "Verify QUIRK_DB_PATH.",
        "Run your first scan: `quirk --config config.yaml`.",
        "Look it up with `quirk errors TLS-001`.",
    ]
    flagged = {h: all_problems(h) for h in good if all_problems(h)}
    assert not flagged, f"resolver rejected known-good hints: {flagged}"


def test_parse_choices_fails_loudly_on_unparsable_subcommand_help():
    """WR-01: help text with a subcommand group the regex cannot read raises,
    instead of returning no choices (which would pass every action word)."""
    import pytest

    with pytest.raises(AssertionError):
        parse_choices("")
    with pytest.raises(AssertionError):
        parse_choices("usage: quirk compliance [-h] {status,cmvp} ...\n\noptions:\n  -h\n")
    assert parse_choices(
        "usage: quirk compliance status [-h] [--format {text,json}]\n\noptions:\n  -h\n"
    ) == frozenset()


def test_route_walk_descends_into_included_routers():
    """fastapi>=0.141 keeps include_router() routes under an ``_IncludedRouter``
    wrapper (``original_router.routes``, prefix on ``include_context.prefix``)
    instead of flattening them onto ``app.routes``. The local pin may predate
    that, so build the wrapped shape by hand: the walk must find the nested
    route with its prefix, or CI resolves zero routes."""
    from types import SimpleNamespace

    from fastapi.routing import APIRoute

    inner = APIRoute("/scans", endpoint=lambda: None, methods=["GET"])
    wrapper_cls = type("_IncludedRouter", (), {})
    wrapped = wrapper_cls()
    wrapped.original_router = SimpleNamespace(routes=[inner])
    wrapped.include_context = SimpleNamespace(prefix="/api")
    assert ("GET", "/api/scans") in collect_routes([wrapped])


def test_help_choices_is_not_vacuous():
    """WR-01: a help-format change (or a crashed ``--help``) must not turn every
    action word into a silent pass. Known parents must yield their real choices."""
    assert help_choices(("compliance",)) >= {"status", "cmvp"}, help_choices(("compliance",))
    assert help_choices(("schedule",)) >= {"list", "remove"}, help_choices(("schedule",))
    assert help_choices(("compliance", "cmvp")) >= {"status", "refresh"}


def test_dashboard_001_hint_headers_authenticate(monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker

    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db
    from quirk.errors import ERROR_REGISTRY
    from tests.conftest import make_isolated_memory_engine

    headers = _HEADER.findall(ERROR_REGISTRY["DASHBOARD-001"].fix)
    assert headers, "DASHBOARD-001 names no header"
    token = "guide01-token"
    monkeypatch.setenv("QUIRK_API_TOKEN", token)
    session = sessionmaker(bind=make_isolated_memory_engine(), autoflush=False, autocommit=False)

    def override_get_db():
        db = session()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    tc = TestClient(app, raise_server_exceptions=False)

    # 243-REVIEW WR-05 negative controls: auth must actually engage on this
    # route, so the same request with no token, or a wrong one, is a 401
    # carrying DASHBOARD-001. Without these, a route that never reaches auth
    # would pass the loop below.
    controls = {
        "no token": {"X-Quirk-Request": "1"},
        "wrong X-API-Key": {"X-Quirk-Request": "1", "X-API-Key": "wrong-token"},
        "wrong bearer": {"X-Quirk-Request": "1", "Authorization": "Bearer wrong-token"},
    }
    for label, hdrs in controls.items():
        r = tc.post("/api/qramm/sessions", json={}, headers=hdrs)
        assert r.status_code == 401, (label, r.status_code, r.text[:300])
        assert "DASHBOARD-001" in r.text, (label, r.text[:300])

    rejected = []
    for h in headers:
        value = f"Bearer {token}" if h == "Authorization" else token
        r = tc.post("/api/qramm/sessions", json={}, headers={"X-Quirk-Request": "1", h: value})
        if r.status_code == 401:
            rejected.append(h)
        else:
            # Accepted means the request got past auth into the route: a 2xx,
            # or a 422 body validation error, never a 403/429/5xx short-circuit.
            assert 200 <= r.status_code < 300 or r.status_code == 422, (h, r.status_code, r.text[:300])
    assert not rejected, f"DASHBOARD-001 names header(s) the API does not authenticate: {rejected}"


def test_doctor_db_hint_does_not_say_init_creates_database():
    pat = re.compile(r"quirk init.{0,40}creat\w*.{0,15}database", re.I)
    bad = [
        f"{Path(rel).name}:{n}: {t!r}"
        for rel, n, t in reachable_literals(list(DOCTOR_SOURCES))
        if pat.search(t)
    ]
    assert not bad, "D-03a: `quirk init` only writes config.yaml; the first scan creates the database:\n" + "\n".join(bad)


def test_timeout_hints_name_real_config_keys():
    from quirk.errors import ERROR_REGISTRY

    for code in ("TLS-002", "SSH-002"):
        refs = extract(ERROR_REGISTRY[code].fix)
        keys = refs["config_keys_backticked"] + refs["config_keys_unbackticked"]
        assert keys, f"{code} names no config key: {ERROR_REGISTRY[code].fix!r}"
        bad = [k for k in keys if not config_path_ok(k)]
        assert not bad, f"{code} names unknown config key(s): {bad}"


def test_timeout_hints_match_exclude_ips_behaviour():
    """243-REVIEW WR-03: ``targets.exclude_ips`` drops exact IP addresses from
    ``targets.cidrs`` / ``targets.include_ips`` expansion but never filters
    ``targets.fqdns`` (nor does a CIDR string in it exclude a range). The
    TLS-002 / SSH-002 hints must say a hostname is removed from
    ``targets.fqdns`` and must not tell the operator to list hosts in
    ``exclude_ips``."""
    from types import SimpleNamespace

    from quirk.errors import ERROR_REGISTRY
    from quirk.scanner.target_expander import expand_targets

    cfg = SimpleNamespace(
        targets=SimpleNamespace(
            fqdns=["slow.example.test"],
            cidrs=["192.0.2.0/30"],
            include_ips=[],
            exclude_ips=["slow.example.test", "192.0.2.1", "192.0.2.2/32"],
        ),
        scan=SimpleNamespace(ports_tls=[443]),
        connectors=SimpleNamespace(enable_modbus=False),
    )
    hosts = {h for h, _ in expand_targets(cfg)}
    assert "slow.example.test" in hosts, "exclude_ips now filters FQDNs: update the hints"
    assert "192.0.2.1" not in hosts
    assert "192.0.2.2" in hosts, "a CIDR in exclude_ips now excludes a range: update the hints"

    for code in ("TLS-002", "SSH-002"):
        fix = ERROR_REGISTRY[code].fix
        assert "`targets.fqdns`" in fix, (code, fix)
        assert "unreachable hosts in `targets.exclude_ips`" not in fix, (code, fix)
        assert re.search(r"IP address\w* in `targets\.exclude_ips`", fix), (code, fix)
