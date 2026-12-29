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
}
# The OpenAPI scanner's spec parse no longer calls a yaml load function: it composes the
# document with a SafeLoader, bounds it, then constructs it (278 review fixes).
assert len(EXEMPT) == 1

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
        "startup preflight exit plus failed-run marking; any other load failure "
        "is recorded as a failed run by the per-schedule boundary (260 D-17)",
    ),
    ("quirk/cli/scheduler_cmd.py", "run_scheduler"): (
        "coded-exit",
        "CONFIG-005 preflight before the SCHED-AUTH-001 gate; any other load "
        "failure logs a startup warning (260 D-16)",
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


# ---------------------------------------------------------------------------
# Phase 260 D-06 (SECG-02): broad ``except`` around ``safe_load_strict``.
#
# ``DuplicateKeyError`` subclasses ``yaml.YAMLError``, so a ``try`` around
# ``safe_load_strict`` whose first handler able to catch it is broad
# (``Exception``, ``BaseException``, bare, ``yaml.YAMLError``) swallows a
# repeated key. ``quirk sensor enroll`` did exactly that and silently rotated
# the sensor's hmac_key. Every such site must name ``DuplicateKeyError`` in
# that first handler or be listed here, keyed by (file, qualname), with the
# reason swallowing is harmless there.
# ---------------------------------------------------------------------------

BROAD_EXCEPT_NAMES = {"Exception", "BaseException", "YAMLError"}

BROAD_EXCEPT_ALLOWED = {
    ("quirk/util/server_config.py", "_read_once"): (
        "returns the parse failure as a reason string to its caller"
    ),
    ("quirk/intelligence/calibration.py", "load_console_calibration"): (
        "logs a warning and falls back to the default calibration"
    ),
    ("quirk/cli/doctor_cmd.py", "_load_connectors"): (
        "returns {}; doctor's _check_config reports the parse error on its own row"
    ),
    # The two sites below were found by this scan on its first run (260-04);
    # 260-RESEARCH's table listed only ``except Exception`` sites. Both catch
    # ``yaml.YAMLError`` and REFUSE (no fallback, nothing written), so a
    # repeated key is rejected, just under a generic message.
    ("quirk/dashboard/api/openapi_spec_input.py", "decode_spec_upload"): (
        "raises SpecInputError: the upload is refused as not valid JSON or YAML"
    ),
    ("quirk/dashboard/api/routes/jobs.py", "get_job_config"): (
        "raises a DASHBOARD-008 404 for the machine-written job config.yaml"
    ),
}
assert len(BROAD_EXCEPT_ALLOWED) == 5


def _handler_names(handler: ast.ExceptHandler):
    """Return the handler's caught type names, or None for a bare except."""
    if handler.type is None:
        return None
    elts = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    names = set()
    for e in elts:
        if isinstance(e, ast.Name):
            names.add(e.id)
        elif isinstance(e, ast.Attribute):
            names.add(e.attr)
    return names


def _calls_safe_load_strict(stmts) -> bool:
    for stmt in stmts:
        for n in ast.walk(stmt):
            if isinstance(n, ast.Call):
                f = n.func
                name = f.id if isinstance(f, ast.Name) else getattr(f, "attr", None)
                if name == "safe_load_strict":
                    return True
    return False


def _swallows_duplicate_key(node: ast.Try) -> bool:
    for handler in node.handlers:
        names = _handler_names(handler)
        if names is None:
            return True
        if "DuplicateKeyError" in names:
            return False
        if names & BROAD_EXCEPT_NAMES:
            return True
    return False


def collect_broad_except_sites(source: str, rel: str) -> set:
    tree = ast.parse(source)
    out = set()
    try_types = tuple(
        t for t in (ast.Try, getattr(ast, "TryStar", None)) if t is not None
    )

    def rec(node, stack):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                rec(child, stack + [child.name])
                continue
            if (
                isinstance(child, try_types)
                and _calls_safe_load_strict(child.body)
                and _swallows_duplicate_key(child)
            ):
                out.add((rel, ".".join(stack) or "<module>"))
            rec(child, stack)

    rec(tree, [])
    return out


def test_no_unlisted_broad_except_around_safe_load_strict():
    sites = _scan(collect_broad_except_sites, False)
    bad = sorted(s for s in sites if s not in BROAD_EXCEPT_ALLOWED)
    assert not bad, (
        "broad except around safe_load_strict swallows DuplicateKeyError; put "
        f"`except DuplicateKeyError` first or list the site with a reason: {bad}"
    )


def test_broad_except_allowlist_not_stale():
    sites = _scan(collect_broad_except_sites, False)
    for key, reason in BROAD_EXCEPT_ALLOWED.items():
        assert reason
        assert key in sites, f"stale broad-except allowance {key}"


def test_broad_except_gate_can_fail():
    head = "import yaml\nfrom quirk.util.yaml_strict import safe_load_strict\n"
    broad = head + (
        "def f(x):\n    try:\n        return safe_load_strict(x)\n"
        "    except Exception:\n        pass\n"
    )
    assert collect_broad_except_sites(broad, "x.py") == {("x.py", "f")}

    bare = head + (
        "def g(x):\n    try:\n        return safe_load_strict(x)\n"
        "    except:\n        pass\n"
    )
    assert collect_broad_except_sites(bare, "x.py") == {("x.py", "g")}

    yaml_error_first = head + (
        "def h(x):\n    try:\n        return safe_load_strict(x)\n"
        "    except yaml.YAMLError:\n        pass\n"
        "    except DuplicateKeyError:\n        raise\n"
    )
    assert collect_broad_except_sites(yaml_error_first, "x.py") == {("x.py", "h")}

    duplicate_first = head + (
        "def k(x):\n    try:\n        return safe_load_strict(x)\n"
        "    except DuplicateKeyError:\n        raise\n"
        "    except Exception:\n        pass\n"
    )
    assert collect_broad_except_sites(duplicate_first, "x.py") == set()

    narrow = head + (
        "def m(x):\n    try:\n        return safe_load_strict(x)\n"
        "    except OSError:\n        pass\n"
    )
    assert collect_broad_except_sites(narrow, "x.py") == set()
