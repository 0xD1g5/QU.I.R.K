"""GUIFIRST-02 / D-12: every live top-level subcommand has one verified triage entry.

Subcommands are enumerated at run time from ``run_scan.main`` (the same AST
scan the operator-hint resolver uses), so a subcommand added later with no entry
in ``quirk.cli_triage.TRIAGE`` fails here. There is no hand-written expected
count: the gate prints its own. The self-tests mutate copies to prove each guard
can fail.
"""
from __future__ import annotations

import pytest

from quirk import cli_triage as ct
from quirk.cli_triage import TRIAGE, Disposition, check_triage, count_by_kind
from tests.test_operator_hint_resolver import top_level_names

NAMES = sorted(top_level_names())
APP = ct.APP_TSX.read_text(encoding="utf-8")
LEDGER = ct.LEDGER_MD.read_text(encoding="utf-8")


def _docs_for(registry) -> str:
    rows = "\n".join(f"| `quirk {n}` | x | y | z | w |" for n in registry)
    return f"{ct.DOCS_START}\n{rows}\n{ct.DOCS_END}\n"


DOCS = _docs_for(TRIAGE)


def _problems(**kw) -> list[str]:
    kw.setdefault("names", NAMES)
    kw.setdefault("registry", TRIAGE)
    kw.setdefault("app_tsx_text", APP)
    kw.setdefault("docs_text", DOCS)
    kw.setdefault("ledger_text", LEDGER)
    return check_triage(**kw)


def test_enumeration_is_non_vacuous():
    assert top_level_names(), "no subcommands enumerated"
    assert "wizard" in top_level_names()
    assert "doctor" in top_level_names()


def test_shipped_registry_matches_live_cli_and_prints_counts(capsys):
    counts = count_by_kind()
    print(f"triage gate: {len(NAMES)} commands; dispositions {counts}")
    assert _problems(docs_text=None) == []
    assert sum(counts.values()) == len(NAMES)
    assert "triage gate:" in capsys.readouterr().out


def test_shipped_registry_matches_operators_guide():
    assert check_triage(NAMES) == []


def test_spec_dispositions():
    assert TRIAGE["doctor"] == Disposition("dashboard", "/health", TRIAGE["doctor"].reason)
    assert (TRIAGE["serve"].kind, TRIAGE["serve"].surface) == ("dashboard", "/")
    assert (TRIAGE["wizard"].kind, TRIAGE["wizard"].surface) == ("dashboard", "/scan/new")
    assert (TRIAGE["qramm"].kind, TRIAGE["qramm"].surface) == ("partial", "/qramm")
    assert (TRIAGE["compliance"].kind, TRIAGE["compliance"].surface) == ("partial", "/health")
    assert TRIAGE["scheduler"].kind == "cli-only" and TRIAGE["scheduler"].ledger_id
    assert (TRIAGE["schedule"].kind, TRIAGE["schedule"].surface) == ("partial", "/schedules")
    assert (TRIAGE["sensor"].kind, TRIAGE["sensor"].surface) == ("partial", "/sensors")
    assert TRIAGE["sensor"].ledger_id == "261205-sensor-enroll-dashboard"


# ---- mutation legs: one per guard -----------------------------------------

def test_undispositioned_name_is_rejected():
    registry = dict(TRIAGE)
    del registry["doctor"]
    assert any("doctor" in p and "undispositioned" in p for p in _problems(registry=registry))


def test_planted_live_subcommand_is_rejected():
    assert any("no-such-cmd" in p and "undispositioned" in p
               for p in _problems(names=NAMES + ["no-such-cmd"]))


def test_stale_entry_is_rejected():
    registry = dict(TRIAGE)
    registry["no-such-cmd"] = Disposition("cli-only", "", "a reason")
    assert any("no-such-cmd" in p and "stale" in p for p in _problems(registry=registry))


def test_blank_reason_is_rejected():
    registry = dict(TRIAGE)
    registry["errors"] = Disposition("cli-only", "", "   ")
    assert any("errors" in p and "reason" in p for p in _problems(registry=registry))


def test_bogus_surface_is_rejected():
    registry = dict(TRIAGE)
    registry["qramm"] = Disposition("partial", "/no-such-page", "reason")
    assert any("qramm" in p and "/no-such-page" in p for p in _problems(registry=registry))


def test_unknown_kind_is_rejected():
    registry = dict(TRIAGE)
    registry["errors"] = Disposition("gui", "", "reason")
    assert any("errors" in p and "kind" in p for p in _problems(registry=registry))


def test_missing_doc_row_is_rejected():
    docs = _docs_for({k: v for k, v in TRIAGE.items() if k != "token"})
    assert any("token" in p and "operators-guide" in p for p in _problems(docs_text=docs))


def test_missing_ledger_id_is_rejected():
    ledger = LEDGER.replace("261205-sensor-enroll-dashboard", "261205-x")
    assert any("261205-sensor-enroll-dashboard" in p for p in _problems(ledger_text=ledger))
