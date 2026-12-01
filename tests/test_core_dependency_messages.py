"""Standing guard: a core dependency is never reported as a missing install (INSTALL-08, D-13/D-14).

Scope is the same as ``tests/test_install_hint_package_name.py``'s truth gate:
every user-reachable string literal (ast, docstrings and ``help=`` excluded) in
git-tracked ``*.py`` under ``quirk/`` plus ``run_scan.py``.

The core dependency names are read from ``pyproject.toml``
``[project.dependencies]`` at test time with ``tomllib`` (never a hand list),
plus the alias "azure SDK". A literal that says ``<name> ... not installed`` or
suggests ``pip install <name>`` is rejected unless the same literal tells the
operator to ``reinstall quirk-scanner``.
"""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

from tests.test_install_hint_package_name import reachable_literals

REPO = Path(__file__).resolve().parent.parent
REINSTALL = "reinstall quirk-scanner"
NAME_FLOOR = 15


def core_dependency_names() -> list[str]:
    data = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    names = []
    for spec in data["project"]["dependencies"]:
        m = re.match(r"\s*([A-Za-z0-9_.-]+)", spec)
        if m:
            names.append(m.group(1))
    return names + ["azure SDK"]


def offends(text: str, names: list[str]) -> bool:
    if REINSTALL in text:
        return False
    for n in names:
        q = re.escape(n)
        if re.search(rf"(?<![\w-]){q}(?![\w-]).{{0,25}}not installed", text, re.I | re.S):
            return True
        if re.search(rf"pip3?\s+install\s+['\"]?{q}(?![\w-])", text, re.I):
            return True
    return False


def test_core_dependencies_are_never_named_as_missing_extras():
    names = core_dependency_names()
    bad = [
        f"{p}:{n}: {t!r}"
        for p, n, t in reachable_literals()
        if offends(t, names)
    ]
    assert not bad, "core dependency reported as not installed:\n" + "\n".join(bad)


def test_core_dependency_gate_is_not_vacuous():
    names = core_dependency_names()
    assert len(names) >= NAME_FLOOR
    assert any(REINSTALL in t for _, _, t in reachable_literals())


def test_detector_cases():
    names = core_dependency_names()
    assert offends("boto3 not installed", names)
    assert offends("dnspython not installed — DNSSEC scanning disabled", names)
    assert offends("httpx not installed: ", names)
    assert not offends(
        "boto3 failed to import (a core dependency; reinstall quirk-scanner)", names
    )
    assert not offends("hvac not installed (extras: cloud)", names)
    assert not offends("azure-mgmt-storage not installed (extras: cloud)", names)
