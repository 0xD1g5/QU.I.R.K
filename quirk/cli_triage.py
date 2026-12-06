"""CLI-to-dashboard triage registry and gate (Phase 251, GUIFIRST-02; D-12).

Every live top-level subcommand has exactly one disposition:

* ``dashboard`` -- the dashboard page named in ``surface`` does the job
* ``partial``   -- ``surface`` covers part of it; ``reason`` says what is left
* ``cli-only``  -- no page, with a written ``reason``

Names are passed in by the caller (the gate enumerates them at run time from
``run_scan.main``), so a subcommand added later with no entry here fails the
gate. Each ``surface`` is checked against the literal ``<Route path=...>`` in
``App.tsx``, each ``ledger_id`` against ``.planning/LEDGER.md``, and each name
against the triage table in ``docs/operators-guide.md``. The gate prints its
own counts; there is no hand-written expected total.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Optional

KINDS = ("dashboard", "partial", "cli-only")

_REPO_ROOT = Path(__file__).resolve().parent.parent
APP_TSX = _REPO_ROOT / "src" / "dashboard" / "src" / "App.tsx"
OPERATORS_GUIDE = _REPO_ROOT / "docs" / "operators-guide.md"
LEDGER_MD = _REPO_ROOT / ".planning" / "LEDGER.md"
DOCS_START = "<!-- cli-triage:start -->"
DOCS_END = "<!-- cli-triage:end -->"


@dataclass(frozen=True)
class Disposition:
    kind: str
    surface: str  # dashboard route, or "" for cli-only
    reason: str
    ledger_id: Optional[str] = None


def _d(surface: str, reason: str) -> Disposition:
    return Disposition("dashboard", surface, reason)


TRIAGE: dict[str, Disposition] = {
    "serve": _d("/", "It starts the dashboard itself."),
    "wizard": _d("/scan/new", "The New Scan page is the graphical counterpart of the guided terminal setup."),
    "doctor": _d("/health", "The Health Check page runs the same checks (Phase 251, D-16)."),
    "schedule": Disposition(
        "partial", "/schedules",
        "The Schedules page lists, enables, disables and deletes schedules but cannot create one: "
        "its Add Schedule sheet prints `quirk schedule add`.",
        "261205-schedule-create-dashboard"),
    "qramm": Disposition(
        "partial", "/qramm",
        "The QRAMM pages run the assessment; `quirk qramm status` (model catalog freshness) has no page.",
        "261205-qramm-status-dashboard"),
    "sensor": Disposition(
        "partial", "/sensors",
        "The Sensors page lists enrolled sensors; `enroll`, `push` and `export-results` run on the sensor host.",
        "261205-sensor-enroll-dashboard"),
    "compliance": Disposition(
        "partial", "/health",
        "The Health Check page shows compliance freshness; `status` detail and `cmvp` have no page "
        "(`cmvp refresh` is maintainer-only and has corrupted the cache).",
        "261205-compliance-dashboard"),
    "scheduler": Disposition(
        "cli-only", "",
        "A long-running dispatch daemon that the dashboard does not run; the Schedules page cannot "
        "tell whether it is running.",
        "261205-scheduler-status-dashboard"),
    "cve": Disposition(
        "cli-only", "",
        "`cve status` reports firmware CVE catalog freshness for operators; no page shows it.",
        "261205-cve-status-dashboard"),
    "token": Disposition(
        "cli-only", "",
        "Mints and rotates the API token the dashboard itself requires (bootstrap); the server "
        "refuses a non-loopback bind without it.",
        "261205-token-dashboard"),
    "export": Disposition(
        "cli-only", "", "SIEM CEF push from a findings file.", "261205-export-dashboard"),
    "ticket": Disposition(
        "cli-only", "", "Jira or ServiceNow ticket creation from a findings file.",
        "261205-ticket-dashboard"),
    "report": Disposition(
        "cli-only", "",
        "Report branding and template profiles; RPT-03 forbids dashboard path fields "
        "(logo_path, template_dir).",
        "261205-report-profiles-dashboard"),
    "console": Disposition(
        "cli-only", "",
        "Console-side sensor provisioning (enroll, revoke, import-results) on the console host.",
        "261205-console-dashboard"),
    "analyze-token": Disposition(
        "cli-only", "",
        "Takes a live bearer token; a web form would add a secret-handling surface. The CLI is "
        "passive and never persists the token."),
    "init": Disposition(
        "cli-only", "",
        "Writes a starter config.yaml into the operator's working directory; the dashboard "
        "configures scans per job and server keys on Settings."),
    "errors": Disposition(
        "cli-only", "", "Error-code reference, also published as docs/error-codes.md."),
    "db": Disposition(
        "cli-only", "",
        "`db migrate` alters the schema of a database a running server holds open; it must run "
        "with the server stopped."),
}


def count_by_kind(registry: Optional[Mapping[str, Disposition]] = None) -> dict[str, int]:
    reg = TRIAGE if registry is None else registry
    c = Counter(d.kind for d in reg.values())
    return {k: c.get(k, 0) for k in KINDS}


def _routes(app_tsx_text: str) -> set[str]:
    return set(re.findall(r'<Route\s+path="([^"]+)"', app_tsx_text))


def _docs_section(docs_text: str) -> Optional[str]:
    i, j = docs_text.find(DOCS_START), docs_text.find(DOCS_END)
    if i < 0 or j < i:
        return None
    return docs_text[i:j]


def check_triage(
    names: Iterable[str],
    registry: Optional[Mapping[str, Disposition]] = None,
    app_tsx_text: Optional[str] = None,
    docs_text: Optional[str] = None,
    ledger_text: Optional[str] = None,
) -> list[str]:
    """Problems found; empty means every live name is verified-dispositioned."""
    reg = TRIAGE if registry is None else registry
    live = set(names)
    app = APP_TSX.read_text(encoding="utf-8") if app_tsx_text is None else app_tsx_text
    docs = OPERATORS_GUIDE.read_text(encoding="utf-8") if docs_text is None else docs_text
    ledger = LEDGER_MD.read_text(encoding="utf-8") if ledger_text is None else ledger_text
    routes = _routes(app)
    section = _docs_section(docs)
    problems: list[str] = []

    for n in sorted(live - set(reg)):
        problems.append(f"{n}: undispositioned subcommand (add it to quirk/cli_triage.TRIAGE)")
    for n in sorted(set(reg) - live):
        problems.append(f"{n}: stale triage entry (no such live subcommand)")
    for n, d in sorted(reg.items()):
        if d.kind not in KINDS:
            problems.append(f"{n}: unknown kind {d.kind!r}")
            continue
        if d.kind in ("partial", "cli-only") and not d.reason.strip():
            problems.append(f"{n}: {d.kind} entry needs a written reason")
        if d.kind in ("dashboard", "partial"):
            if d.surface not in routes:
                problems.append(f"{n}: surface {d.surface!r} is not a <Route path> in App.tsx")
        elif d.surface:
            problems.append(f"{n}: cli-only entry must not name a surface")
        if d.ledger_id and f"| {d.ledger_id} |" not in ledger:
            problems.append(f"{n}: ledger id {d.ledger_id} is missing from .planning/LEDGER.md")
        if n in live:
            if section is None:
                problems.append(
                    f"{n}: docs/operators-guide.md has no triage table between "
                    f"{DOCS_START} and {DOCS_END}")
            elif f"| `quirk {n}` |" not in section:
                problems.append(f"{n}: no row in the operators-guide triage table")
    return problems
