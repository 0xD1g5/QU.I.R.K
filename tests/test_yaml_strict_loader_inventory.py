"""Phase 249 D-10: run-time inventory of YAML loaders and load_config callers.

Site lists are regenerated from source on every run (AST), never hand-listed.
"""

from __future__ import annotations

import ast
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
YAML_LOADERS = {"safe_load", "load", "full_load", "unsafe_load"}

EXEMPT = {
    ("quirk/scanner/source_scanner.py", "_bundled_rule_ids"): (
        "bundled rule files shipped as package data, not operator config"
    ),
    ("quirk/scanner/openapi_scanner.py", "_parse_spec_dict"): (
        "a scanned target's OpenAPI spec; a scan must not refuse a target's YAML"
    ),
}
assert len(EXEMPT) == 2

DISPOSITIONS = {
    "coded-exit",
    "warns-config-005",
    "propagates-to-coded-handler",
    "machine-written-input",
}

LOAD_CONFIG_CALLERS = {
    ("quirk/config.py", "get_cors_origins"): ("warns-config-005", "249-06"),
    ("quirk/dashboard/api/routes/reports.py", "_output_directory"): (
        "warns-config-005",
        "249-07 task 3",
    ),
    ("quirk/dashboard/api/routes/exposure_map.py", "_declared_crown_jewels"): (
        "warns-config-005",
        "249-07 task 3",
    ),
    ("quirk/cli/scheduler_cmd.py", "_dispatch_schedule"): (
        "coded-exit",
        "startup preflight exit plus failed-run marking",
    ),
    ("quirk/cli/scheduler_cmd.py", "run_scheduler"): (
        "coded-exit",
        "CONFIG-005 preflight before the SCHED-AUTH-001 gate",
    ),
    ("quirk/cli/report_cmd.py", "_run_save"): (
        "coded-exit",
        "except ValueError -> console message + sys.exit(1)",
    ),
    ("quirk/dashboard/api/config_preview.py", "resolve_effective_config"): (
        "machine-written-input",
        "file just written by yaml.dump",
    ),
    ("run_scan.py", "_resolve_db_path"): (
        "propagates-to-coded-handler",
        "surfaced by _db_resolution_error (249-06)",
    ),
    ("run_scan.py", "main"): ("coded-exit", "249-06 --config handler"),
}


def _py_files(include_run_scan: bool):
    files = [
        p for p in (REPO / "quirk").rglob("*.py") if "__pycache__" not in p.parts
    ]
    if include_run_scan:
        files.append(REPO / "run_scan.py")
    return sorted(files)


def _walk(tree: ast.AST):
    """Yield (call_node, enclosing qualname)."""

    def rec(node, stack):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                yield from rec(child, stack + [child.name])
            else:
                if isinstance(child, ast.Call):
                    yield child, ".".join(stack) or "<module>"
                yield from rec(child, stack)

    yield from rec(tree, [])


def _yaml_aliases(tree: ast.AST) -> set:
    names = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.name == "yaml":
                    names.add(a.asname or "yaml")
    return names


def collect_yaml_sites(source: str, rel: str) -> set:
    tree = ast.parse(source)
    aliases = _yaml_aliases(tree)
    out = set()
    for call, qual in _walk(tree):
        f = call.func
        if (
            isinstance(f, ast.Attribute)
            and f.attr in YAML_LOADERS
            and isinstance(f.value, ast.Name)
            and f.value.id in aliases
        ):
            out.add((rel, qual))
    return out


def collect_load_config_sites(source: str, rel: str) -> set:
    tree = ast.parse(source)
    out = set()
    for call, qual in _walk(tree):
        f = call.func
        name = f.id if isinstance(f, ast.Name) else getattr(f, "attr", None)
        if name == "load_config":
            out.add((rel, qual))
    return out


def _scan(collector, include_run_scan: bool) -> set:
    sites = set()
    for p in _py_files(include_run_scan):
        rel = p.relative_to(REPO).as_posix()
        sites |= collector(p.read_text(encoding="utf-8-sig"), rel)
    return sites


def test_every_yaml_load_is_strict_or_exempt():
    sites = _scan(collect_yaml_sites, False)
    bad = sorted(s for s in sites if s not in EXEMPT)
    assert not bad, f"non-strict YAML loaders neither strict nor exempt: {bad}"


def test_exempt_entries_still_exist():
    sites = _scan(collect_yaml_sites, False)
    for key, reason in EXEMPT.items():
        assert reason
        assert key in sites, f"stale exemption {key}"


def test_gate_can_fail():
    snippet = "import yaml\ndef f(p):\n    return yaml.safe_load(p)\n"
    assert collect_yaml_sites(snippet, "x.py") == {("x.py", "f")}


def test_every_load_config_caller_is_dispositioned():
    sites = _scan(collect_load_config_sites, True)
    missing = sorted(s for s in sites if s not in LOAD_CONFIG_CALLERS)
    assert not missing, f"load_config callers without a disposition: {missing}"
    for key, (disp, reason) in LOAD_CONFIG_CALLERS.items():
        assert disp in DISPOSITIONS and reason, key


def test_load_config_callers_not_stale():
    sites = _scan(collect_load_config_sites, True)
    stale = sorted(k for k in LOAD_CONFIG_CALLERS if k not in sites)
    assert not stale, f"stale load_config caller entries: {stale}"


def test_load_config_gate_can_fail():
    snippet = (
        "from quirk.config import load_config\n"
        "def g(p):\n    return load_config(p)\n"
    )
    assert collect_load_config_sites(snippet, "y.py") == {("y.py", "g")}
