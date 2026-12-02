"""Phase 235.1 D-04 (INSTALL-06): a bare clone imports without tomllib.

A bare 3.10 clone has no installed distribution (PackageNotFoundError) and no
``tomllib`` (3.11+) or ``tomli``. ``import quirk`` must still yield the
pyproject version, not raise ModuleNotFoundError.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from tests.cli_helpers import run_fork_safe
from tests.pyproject_helpers import pyproject_version

REPO = Path(__file__).resolve().parent.parent

_SNIPPET = """
import importlib.metadata as m
def _raise(*a, **k):
    raise m.PackageNotFoundError("quirk-scanner")
m.version = _raise
import sys
sys.modules["tomllib"] = None
sys.modules["tomli"] = None
import quirk
print(quirk.__version__)
"""


def test_bare_clone_import_without_tomllib_yields_pyproject_version():
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO)
    proc = run_fork_safe([sys.executable, "-c", _SNIPPET], env=env)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == pyproject_version()


_FORCE_FALLBACK = """
import importlib.metadata as m
def _raise(*a, **k):
    raise m.PackageNotFoundError("quirk-scanner")
m.version = _raise
import sys
sys.modules["tomllib"] = None
sys.modules["tomli"] = None
"""

_NAMES = """
import quirk
print(sorted(n for n in vars(quirk) if not n.startswith("__")))
"""


def _run(snippet):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO)
    proc = run_fork_safe([sys.executable, "-c", snippet], env=env)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


def test_fallback_mode_leaks_no_helper_names():
    """Phase 244 IN-09: the fallback leaves the same module names as packaged mode."""
    packaged = _run(_NAMES)
    fallback = _run(_FORCE_FALLBACK + _NAMES)
    assert fallback == packaged


def test_version_regex_accepts_trailing_comment():
    """Phase 244 IN-09: ``version = "1.2.3"  # comment`` parses without tomllib."""
    out = _run(_FORCE_FALLBACK + """
import quirk
text = '[project]\\nname = "x"\\nversion = "1.2.3"  # c\\n[tool.x]\\n'
try:
    print(quirk._version_from_text(text))
except Exception as exc:
    print("ERR", type(exc).__name__, exc)
""")
    assert out == "1.2.3"
