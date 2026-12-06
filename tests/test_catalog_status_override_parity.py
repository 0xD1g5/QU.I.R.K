"""Phase 243 GUIDE-03 (D-08, D-08a): every catalog status command honours the
staleness override date.

``QUIRK_CI_STALENESS_OVERRIDE_DATE`` moves the reference date for the catalog
status commands so CI simulations and operators see the verdict a future day
would give. ``quirk qramm status``, ``quirk cve status`` and ``quirk
compliance cmvp status`` honoured it; ``quirk compliance status`` did not, so
under one override date it disagreed with its siblings.

Design rules this file keeps:

* The command set is enumerated from ``run_scan.py``'s AST, never hand-listed,
  and must equal the parametrize set below, so a fifth status command cannot
  be missed silently.
* No date here comes from the real clock. Every date is derived from the
  catalogs' own ``last_verified`` values and thresholds, so a catalog falling
  due on the calendar can never redden this file.
* Each command's observed verdict is compared against the verdict computed
  from ITS OWN catalog. All four agree only at the all-stale date.
* ``compliance status`` always exits 0 (documented); its verdict is the
  ``Compliance map has`` warning. The other three exit 0 FRESH / 1 STALE.
  Text format is used for all of them. (``cve status --format json`` once
  read the real clock for its verdict, LEDGER
  261025-cve-status-json-verdict-ignores-date-override; Phase 253 HWSURF-03
  fixed it, and its JSON verdict now follows the override too. The two-leg
  guard for that lives in tests/test_cve_staleness.py.)
"""
from __future__ import annotations

import ast
import datetime
import json
import os
from pathlib import Path

import pytest

from tests.cli_helpers import run_cli

_REPO = Path(__file__).resolve().parent.parent
_RUN_SCAN = _REPO / "run_scan.py"
_OVERRIDE = "QUIRK_CI_STALENESS_OVERRIDE_DATE"
_COMPLIANCE_WARNING = "Compliance map has"


def _qramm_catalog() -> tuple[datetime.date, int]:
    from quirk.qramm.model_meta import QRAMM_MODEL, STALENESS_THRESHOLD_DAYS

    return (
        datetime.date.fromisoformat(QRAMM_MODEL["last_verified"]),
        STALENESS_THRESHOLD_DAYS,
    )


def _cve_catalog() -> tuple[datetime.date, int]:
    from quirk.scanner.hw_cve import CVE_TABLE_META, STALENESS_THRESHOLD_DAYS

    return (
        datetime.date.fromisoformat(CVE_TABLE_META["last_verified"]),
        STALENESS_THRESHOLD_DAYS,
    )


def _cmvp_catalog() -> tuple[datetime.date, int]:
    from quirk.compliance.cmvp import STALENESS_THRESHOLD_DAYS, _load_cache

    return (
        datetime.date.fromisoformat(_load_cache()["last_verified"]),
        STALENESS_THRESHOLD_DAYS,
    )


def _compliance_catalog() -> tuple[datetime.date, int]:
    from quirk.compliance import COMPLIANCE_MAP, STALENESS_THRESHOLD_DAYS

    oldest = min(
        datetime.date.fromisoformat(entry["last_verified"])
        for entries in COMPLIANCE_MAP.values()
        for entry in entries
    )
    return oldest, STALENESS_THRESHOLD_DAYS


# command -> (argv, catalog reader)
_COMMANDS = {
    "compliance status": (["compliance", "status"], _compliance_catalog),
    "compliance cmvp status": (
        ["compliance", "cmvp", "status"], _cmvp_catalog,
    ),
    "qramm status": (["qramm", "status"], _qramm_catalog),
    "cve status": (["cve", "status"], _cve_catalog),
}


def _catalogs() -> dict[str, tuple[datetime.date, int]]:
    return {name: reader() for name, (_argv, reader) in _COMMANDS.items()}


def _all_stale_date() -> datetime.date:
    return max(lv + datetime.timedelta(days=t) for lv, t in _catalogs().values()) + (
        datetime.timedelta(days=1)
    )


def _derived_dates() -> list[datetime.date]:
    dates = {_all_stale_date()}
    for lv, t in _catalogs().values():
        due = lv + datetime.timedelta(days=t)
        dates.update({lv, due, due + datetime.timedelta(days=1)})
    return sorted(dates)


def _expected_verdict(command: str, when: datetime.date) -> str:
    lv, t = _catalogs()[command]
    return "STALE" if (when - lv).days > t else "FRESH"


def _env(tmp_path, when: datetime.date) -> dict[str, str]:
    env = dict(os.environ)
    env["QUIRK_DB_PATH"] = str(tmp_path / "absent.db")
    env[_OVERRIDE] = when.isoformat()
    return env


def _observe(command: str, when: datetime.date, tmp_path):
    argv, _reader = _COMMANDS[command]
    result = run_cli(argv, timeout=30, env=_env(tmp_path, when))
    if command == "compliance status":
        assert result.returncode == 0, (
            f"compliance status must always exit 0; got {result.returncode}; "
            f"stdout={result.stdout!r} stderr={result.stderr!r}"
        )
        stale = _COMPLIANCE_WARNING in (result.stdout + result.stderr)
    else:
        assert result.returncode in (0, 1), (
            f"{command}: unexpected exit {result.returncode}; "
            f"stdout={result.stdout!r} stderr={result.stderr!r}"
        )
        stale = result.returncode == 1
    return ("STALE" if stale else "FRESH"), result


def _describe(command, verdict, result) -> str:
    return (
        f"{command}: verdict={verdict} exit={result.returncode}\n"
        f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    )


# ---------------------------------------------------------------------------
# Enumeration from source
# ---------------------------------------------------------------------------

def _call_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def _first_str_arg(call: ast.Call) -> str | None:
    if call.args and isinstance(call.args[0], ast.Constant) and isinstance(
        call.args[0].value, str
    ):
        return call.args[0].value
    return None


def _prog_kwarg(call: ast.Call) -> str | None:
    for kw in call.keywords:
        if kw.arg == "prog" and isinstance(kw.value, ast.Constant):
            return kw.value.value
    return None


def _receiver(call: ast.Call) -> str | None:
    value = call.func.value  # type: ignore[union-attr]
    return value.id if isinstance(value, ast.Name) else None


def _enumerate_status_commands() -> set[str]:
    tree = ast.parse(_RUN_SCAN.read_text(encoding="utf-8"))
    main = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "main"
    )
    nodes = [
        n for n in ast.walk(main) if isinstance(n, (ast.Assign, ast.Call))
    ]
    # Source order; a Call inside an Assign shares its line, and is handled
    # first so the receiver resolves against earlier assignments only.
    nodes.sort(key=lambda n: (n.lineno, 0 if isinstance(n, ast.Call) else 1))

    parser_prog: dict[str, str] = {}
    subparsers_owner: dict[str, str] = {}
    found: set[str] = set()
    for node in nodes:
        if isinstance(node, ast.Call):
            if _call_name(node) == "add_parser" and _first_str_arg(node) == "status":
                sub = _receiver(node)
                owner = subparsers_owner.get(sub or "")
                if owner is not None and owner in parser_prog:
                    found.add(f"{parser_prog[owner]} status")
            continue
        if len(node.targets) != 1 or not isinstance(node.targets[0], ast.Name):
            continue
        target = node.targets[0].id
        value = node.value
        name = _call_name(value)
        if name == "ArgumentParser":
            prog = _prog_kwarg(value)  # type: ignore[arg-type]
            if prog:
                parser_prog[target] = prog
        elif name == "add_subparsers":
            owner = _receiver(value)  # type: ignore[arg-type]
            if owner:
                subparsers_owner[target] = owner
        elif name == "add_parser":
            sub = _receiver(value)  # type: ignore[arg-type]
            owner = subparsers_owner.get(sub or "")
            child = _first_str_arg(value)  # type: ignore[arg-type]
            if owner in parser_prog and child:
                parser_prog[target] = f"{parser_prog[owner]} {child}"
    return {cmd.removeprefix("quirk ") for cmd in found}


def test_status_commands_enumerated_from_source() -> None:
    enumerated = _enumerate_status_commands()
    assert enumerated == set(_COMMANDS), (
        "run_scan.py's catalog status commands drifted from this parity "
        f"test's set: source={sorted(enumerated)} test={sorted(_COMMANDS)}"
    )


# ---------------------------------------------------------------------------
# Per-catalog verdicts under derived dates
# ---------------------------------------------------------------------------

_CASES = [
    (command, when) for when in _derived_dates() for command in _COMMANDS
]


@pytest.mark.parametrize(
    ("command", "when"),
    _CASES,
    ids=[f"{c.replace(' ', '-')}-{w.isoformat()}" for c, w in _CASES],
)
def test_each_status_verdict_follows_its_own_catalog(
    command: str, when: datetime.date, tmp_path,
) -> None:
    expected = _expected_verdict(command, when)
    verdict, result = _observe(command, when, tmp_path)
    assert verdict == expected, (
        f"override {when.isoformat()}: expected {expected} from the "
        f"command's own catalog\n" + _describe(command, verdict, result)
    )


def test_all_commands_agree_at_the_all_stale_date(tmp_path) -> None:
    when = _all_stale_date()
    observed = {}
    details = []
    for command in _COMMANDS:
        verdict, result = _observe(command, when, tmp_path)
        observed[command] = verdict
        details.append(_describe(command, verdict, result))
    assert set(observed.values()) == {"STALE"}, (
        f"override {when.isoformat()}: every catalog is past its threshold, "
        f"so every status command must report STALE; got {observed}\n"
        + "\n".join(details)
    )


def test_compliance_status_json_stays_valid_under_stale_override(
    tmp_path,
) -> None:
    when = _all_stale_date()
    result = run_cli(
        ["compliance", "status", "--format", "json"],
        timeout=30,
        env=_env(tmp_path, when),
    )
    assert result.returncode == 0, _describe("compliance status", "?", result)
    try:
        json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        pytest.fail(
            f"stdout is not valid JSON under a stale override ({exc})\n"
            + _describe("compliance status", "?", result)
        )
    assert _COMPLIANCE_WARNING in result.stderr, (
        "the staleness WARNING must reach stderr in JSON mode\n"
        + _describe("compliance status", "?", result)
    )
