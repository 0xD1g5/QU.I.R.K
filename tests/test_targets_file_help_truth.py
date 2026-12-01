"""Phase 243 GUIDE-04 (D-09): ``--targets-file`` help states what it replaces.

The help used to say the file "Replaces config targets entirely", but
``apply_targets_file_override`` only assigns ``cfg.targets.fqdns`` and
``cfg.targets.cidrs``. ``targets.include_ips``, ``targets.exclude_ips`` and
every connector target list survive the override.

This module couples behaviour and help so they cannot drift:

* the replaced set is read from the AST of ``apply_targets_file_override``
  (every ``cfg.targets.<attr> = ...`` assignment), never hand-listed;
* the kept set is ``dataclasses.fields(TargetsCfg)`` minus the replaced set;
* the behaviour test runs the override on a real ``AppConfig`` loaded from
  YAML and diffs every flattened field, so a change to any field outside the
  replaced set fails;
* the help test reads the ``--targets-file`` ``help=`` literal from
  ``run_scan.py``'s AST and the real ``--help`` output via ``run_cli``.

Python 3.11 compatible (CI); no direct subprocess spawn.
"""
from __future__ import annotations

import ast
import dataclasses
import inspect
import os
import re
import textwrap
from pathlib import Path

import yaml

from quirk.config import TargetsCfg, load_config
from quirk.util import targets as targets_mod
from quirk.util.targets import apply_targets_file_override
from tests.cli_helpers import run_cli

REPO_ROOT = Path(__file__).resolve().parent.parent
RUN_SCAN = REPO_ROOT / "run_scan.py"
TEMPLATE = REPO_ROOT / "quirk" / "config_template.yaml"

_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _norm(text: str) -> str:
    return " ".join(_ANSI.sub("", text).split())


def _replaced_fields() -> set[str]:
    """Dotted ``targets.<attr>`` names assigned by the override, from its AST."""
    src = textwrap.dedent(inspect.getsource(apply_targets_file_override))
    tree = ast.parse(src)
    out: set[str] = set()
    for node in ast.walk(tree):
        targets = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
            targets = [node.target]
        for tgt in targets:
            if (
                isinstance(tgt, ast.Attribute)
                and isinstance(tgt.value, ast.Attribute)
                and tgt.value.attr == "targets"
                and isinstance(tgt.value.value, ast.Name)
                and tgt.value.value.id == "cfg"
            ):
                out.add(f"targets.{tgt.attr}")
    assert out, "no cfg.targets.<attr> assignment found (AST read is vacuous)"
    # The function must live where we think it does.
    assert inspect.getsourcefile(apply_targets_file_override) == inspect.getsourcefile(
        targets_mod
    )
    return out


def _kept_fields() -> set[str]:
    all_fields = {f"targets.{f.name}" for f in dataclasses.fields(TargetsCfg)}
    replaced = _replaced_fields()
    assert replaced <= all_fields, replaced - all_fields
    kept = all_fields - replaced
    assert kept, "TargetsCfg has no kept fields (derivation is vacuous)"
    return kept


def _targets_file_help_literal() -> str:
    """The ``help=`` value of ``add_argument("--targets-file", ...)`` in run_scan.py."""
    tree = ast.parse(RUN_SCAN.read_text(encoding="utf-8"))
    found: list[str] = []
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_argument"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and node.args[0].value == "--targets-file"
        ):
            continue
        for kw in node.keywords:
            if kw.arg == "help":
                # Adjacent string literals are folded into one ast.Constant.
                assert isinstance(kw.value, ast.Constant), ast.dump(kw.value)
                assert isinstance(kw.value.value, str)
                found.append(kw.value.value)
    assert len(found) == 1, f"expected one --targets-file help, found {found!r}"
    return found[0]


def _flatten(obj, prefix: str = "") -> dict[str, object]:
    out: dict[str, object] = {}
    if isinstance(obj, dict):
        if not obj and prefix:
            out[prefix] = obj
        for key, value in obj.items():
            out.update(_flatten(value, f"{prefix}.{key}" if prefix else str(key)))
    else:
        out[prefix] = obj
    return out


def test_override_changes_only_fqdns_and_cidrs_on_real_appconfig(tmp_path):
    raw = yaml.safe_load(TEMPLATE.read_text(encoding="utf-8"))
    raw["targets"]["fqdns"] = ["yaml-host.example.com"]
    raw["targets"]["cidrs"] = ["10.0.0.0/24"]
    raw["targets"]["include_ips"] = ["192.0.2.10"]
    raw["targets"]["exclude_ips"] = ["10.0.0.1"]
    raw.setdefault("connectors", {})
    raw["connectors"]["jwt_targets"] = ["https://jwt.example.com/.well-known/jwks.json"]
    raw["connectors"]["source_targets"] = ["/srv/src"]
    raw["connectors"]["broker_targets"] = ["broker.example.com:29092"]
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(yaml.safe_dump(raw), encoding="utf-8")

    cfg = load_config(str(cfg_path))
    # Non-vacuity: the kept lists really are populated before the override.
    assert cfg.targets.include_ips == ["192.0.2.10"]
    assert cfg.targets.exclude_ips == ["10.0.0.1"]
    assert cfg.connectors.jwt_targets
    assert cfg.connectors.broker_targets

    before = _flatten(dataclasses.asdict(cfg))
    targets_file = tmp_path / "hosts.txt"
    targets_file.write_text("file-host.example.com\n10.99.0.0/30\n# skip\n", encoding="utf-8")
    apply_targets_file_override(cfg, str(targets_file))
    after = _flatten(dataclasses.asdict(cfg))

    assert before.keys() == after.keys()
    changed = {k for k in before if before[k] != after[k]}
    assert changed == _replaced_fields() == {"targets.fqdns", "targets.cidrs"}
    assert cfg.targets.fqdns == ["file-host.example.com"]
    assert cfg.targets.cidrs == ["10.99.0.0/30"]


def test_help_names_replaced_and_kept_target_fields():
    help_text = _targets_file_help_literal()
    for name in sorted(_replaced_fields() | _kept_fields()):
        assert name in help_text, f"--targets-file help does not name {name}: {help_text!r}"
    assert "connector" in help_text, help_text
    assert "entirely" not in help_text, help_text
    assert "Phase 47" not in help_text, help_text


def test_real_parser_help_shows_targets_file_sentence(tmp_path):
    env = dict(os.environ)
    env["COLUMNS"] = "200"
    env["NO_COLOR"] = "1"
    env["QUIRK_DB_PATH"] = str(tmp_path / "absent.db")
    result = run_cli(["--help"], timeout=30, env=env)
    assert result.returncode == 0, result.stderr
    out = _norm(result.stdout)
    assert _norm(_targets_file_help_literal()) in out, out
    for name in sorted(_kept_fields()):
        assert name in out, f"real --help does not name kept field {name}"
