"""Plan 242-06 (D-17): the --fuzz advisory follows schemathesis availability.

``is_extra_available("schemathesis")`` named no REGISTRY extra, so the
advisory fired on every --fuzz run. ``_fuzz_extra_missing`` asks find_spec
directly, and a literal gate stops another unregistered name sneaking in.
"""
from __future__ import annotations

import ast
import shutil
from pathlib import Path

import run_scan
from quirk.util.optional_extra import REGISTRY
from tests.cli_helpers import run_fork_safe

ROOT = Path(__file__).resolve().parent.parent


def test_fuzz_advisory_silent_when_schemathesis_importable(monkeypatch):
    monkeypatch.setattr(run_scan, "_module_available", lambda name: True)
    assert run_scan._fuzz_extra_missing() is False


def test_fuzz_advisory_fires_once_when_schemathesis_missing(monkeypatch):
    seen = []
    monkeypatch.setattr(
        run_scan, "_module_available", lambda name: seen.append(name) or False,
    )
    assert run_scan._fuzz_extra_missing() is True
    assert seen == ["schemathesis"]


def _tracked_py():
    git = shutil.which("git") or "git"
    out = run_fork_safe(
        [git, "-C", str(ROOT), "ls-files", "quirk/*.py", "run_scan.py"], check=True,
    ).stdout.split()
    return [ROOT / p for p in out if (ROOT / p).exists()]


def test_is_extra_available_literals_name_registry_extras():
    valid = {e.extra for e in REGISTRY}
    sites = []
    for path in _tracked_py():
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else getattr(fn, "attr", None)
            if name != "is_extra_available" or not node.args:
                continue
            arg = node.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                sites.append((path.name, node.lineno, arg.value))
    assert len(sites) >= 2, sites
    bad = [s for s in sites if s[2] not in valid]
    assert not bad, f"is_extra_available literals not in REGISTRY: {bad}"
