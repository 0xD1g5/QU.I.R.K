"""Generator-drift gate: docs/cli-reference.md must match build() output.

Mirrors tests/test_master_guide_freshness.py and
tests/test_error_codes_freshness.py.

WHY THIS GATE
-------------
docs/cli-reference.md is generated from the live argparse parsers by
scripts/build_cli_reference.py (Phase 273, DOCS-09/10). The generator cannot
disagree with the CLI, only lag it: a flag added to run_scan.py or a
quirk/cli/*_cmd.py module, with no regeneration, leaves the committed file
describing a CLI that no longer exists. tests/test_cli_reference_build.py
tests the generator and tests/test_cli_reference_coverage.py tests that every
command path has a section, but both read build(), never the committed
artifact. This file is the only one that opens it.

It rides the Linux Full Suite (`pytest -q -m ""` in python-ci.yml), not the
staleness workflow. There is no `last_verified` date: when it fails,
regenerate and recommit.

The environment leg runs the generator twice in subprocesses with different
HOME, user, locale, colour and terminal width, and requires identical bytes:
CI runs on another machine and Python version (3.11 vs the local 3.14), so
any environment value that leaked into the output would make this gate red
in CI only.

croniter is a `[dashboard]` extra imported at module top by
quirk/cli/schedule_cmd.py, so build() cannot run without it. The module skips
locally without croniter and fails when CI is set (A-07).
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import sys
from pathlib import Path

import pytest

if importlib.util.find_spec("croniter") is None:
    if os.environ.get("CI"):
        pytest.fail(
            "croniter missing in CI; the CLI reference freshness gate must run, "
            "not skip. Install the [dashboard] extra.",
            pytrace=False,
        )
    pytest.skip(
        "croniter not installed locally ([dashboard] extra); "
        "quirk/cli/schedule_cmd.py imports it at module top",
        allow_module_level=True,
    )

from scripts.build_cli_reference import build  # noqa: E402
from tests.cli_helpers import run_fork_safe  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
CLI_REFERENCE_MD = REPO_ROOT / "docs" / "cli-reference.md"

REGEN = ".venv/bin/python -m scripts.build_cli_reference > docs/cli-reference.md"


def test_cli_reference_exists():
    assert CLI_REFERENCE_MD.exists(), (
        f"docs/cli-reference.md is missing. Generate with: {REGEN}"
    )


def test_cli_reference_is_current():
    """docs/cli-reference.md must byte-match a fresh build()."""
    generated = build().rstrip("\n")
    current = CLI_REFERENCE_MD.read_text(encoding="utf-8").rstrip("\n")
    assert generated == current, (
        "docs/cli-reference.md is stale -- a CLI parser changed without "
        f"regenerating it. Regenerate with: {REGEN}"
    )


def test_cli_reference_gate_is_not_vacuous(monkeypatch):
    """Prove build() reads the live parsers: a new serve flag changes it.

    Baseline is an UNMUTATED build(), never the committed artifact, so this
    proof cannot pass trivially when the artifact is already stale.
    """
    import run_scan

    baseline = build()
    original = run_scan._build_serve_parser

    def _with_probe() -> argparse.ArgumentParser:
        parser = original()
        parser.add_argument("--zz-probe", action="store_true", help="mutation probe")
        return parser

    monkeypatch.setattr(run_scan, "_build_serve_parser", _with_probe)
    mutated = build()
    assert mutated != baseline, (
        "Adding --zz-probe to the serve parser did NOT change build() -- the "
        "generator no longer reads the live parsers, so the gate is vacuous."
    )
    assert "`--zz-probe`" in mutated


def _generator_env(root: Path, **extra: str) -> dict[str, str]:
    home = root / "home"
    home.mkdir(parents=True)
    dbdir = root / "db"
    dbdir.mkdir()
    env = {
        k: v for k, v in os.environ.items()
        if k not in ("FORCE_COLOR", "NO_COLOR", "COLUMNS", "LANG", "LC_ALL", "USER")
    }
    env.update({
        "HOME": str(home),
        "QUIRK_DB_PATH": str(dbdir / "quirk.db"),
        "QUIRK_CONFIG_PATH": str(root / "absent-config.yaml"),
        "PYTHONPATH": str(REPO_ROOT),
    })
    env.update(extra)
    return env


def test_cli_reference_is_environment_independent(tmp_path):
    """Two env-perturbed generator runs emit identical bytes."""
    argv = [sys.executable, "-m", "scripts.build_cli_reference"]
    env_a = _generator_env(
        tmp_path / "a", COLUMNS="10", USER="a", LANG="C", NO_COLOR="1",
    )
    env_b = _generator_env(
        tmp_path / "b", COLUMNS="250", USER="b", LANG="en_US.UTF-8", FORCE_COLOR="1",
    )
    a = run_fork_safe(argv, env=env_a, timeout=120)
    b = run_fork_safe(argv, env=env_b, timeout=120)
    assert a.returncode == 0, a.stderr
    assert b.returncode == 0, b.stderr
    assert a.stdout, "generator printed nothing"
    assert a.stdout == b.stdout, (
        "generator output depends on the environment (HOME, USER, LANG, "
        "COLUMNS or colour); CI would see different bytes"
    )
    for root in ("a", "b"):
        assert sorted(os.listdir(tmp_path / root / "db")) == []


def test_cli_reference_bytes_do_not_depend_on_stdout_encoding(tmp_path):
    """273 WR-05: the page holds non-ASCII (the banner's em dash, an arrow in
    a help string). Written through a text-mode stdout it crashed under a
    latin-1 stdout, after `>` had already truncated the committed file, and
    a cp1252 shell wrote different bytes. The generator writes UTF-8 bytes."""
    argv = [sys.executable, "-m", "scripts.build_cli_reference"]
    plain = run_fork_safe(argv, env=_generator_env(tmp_path / "u"), timeout=120)
    latin = run_fork_safe(
        argv, env=_generator_env(tmp_path / "l", PYTHONIOENCODING="latin-1"), timeout=120,
    )
    assert plain.returncode == 0, plain.stderr
    assert latin.returncode == 0, latin.stderr
    assert "\u2014" in plain.stdout, "no non-ASCII in the page; this test would be vacuous"
    assert latin.stdout == plain.stdout
