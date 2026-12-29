"""Phase 236 (XSURF-13, D-07/D-08): behaviour-derived severity-divergence gate.

Replaces the AST-literal ``_severity_divergence_keys`` gate that lived in
``tests/test_finding_title_bridge.py``. That gate read the literal ``severity=``
of every title-emission site inside ONE function; it was blind to a severity
that a helper, a map entry or a post-loop rewrite produces. This gate does not
read source to find severities. It RUNS both derivers
(``derive_report_findings`` and the dashboard deriver) on the same fixture rows
(``tests/fixtures/divergence_rows.py::FAMILY_ROWS``, one family at a time) and
diffs the per-(host, port) HIGH/CRITICAL multisets in both directions.

Keying (D-23, Phase 256) is (host, port, severity, canonical_title): the report
title as is, a dashboard title through ``canonical_cli_title`` falling back to
the raw title. A same-severity title substitution on one host:port is therefore
a residual (the pre-256 key was blind to it). Two legs:

* score leg: HIGH/CRITICAL, ``coverage_gap`` and score-neutral categories
  excluded; dispositioned by ``SEVERITY_DIVERGENCES``.
* population leg: every severity, ``coverage_gap`` excluded (D-16); a
  HIGH/CRITICAL residual is dispositioned by ``SEVERITY_DIVERGENCES`` (its count
  must hold on both legs), a below-HIGH one by ``POPULATION_DIVERGENCES``.

Disposition rule (WR-04): each residual is matched on its OWN title, by
longest-prefix against the ledger for its severity band, to an entry whose
``side`` equals the residual's side. The entry's ``residuals[family]`` is the
exact number of residuals it dispositions in that family: surplus residuals are
undispositioned, and a count that is not observed exactly is stale.

Fixture completeness is also derived at run time: every HIGH/CRITICAL (or
variable-severity) title prefix that the dashboard derivation module and
findings_evaluator.py emit, found with ``ast``, must be produced by at least
one family through the real derivers, or sit in ``_COVERAGE_EXEMPT`` with a
reason. The dashboard derivation file is located with
``inspect.getsourcefile`` so it follows the block when it moves.
"""
from __future__ import annotations

import ast
import importlib.util
import inspect
import itertools
import re
from collections import Counter
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import pytest

from quirk.dashboard.api.finding_title_bridge import (
    DASHBOARD_TITLE_BRIDGE,
    POPULATION_DIVERGENCES,
    SEVERITY_DIVERGENCES,
    UNBRIDGED_DASHBOARD_TITLES,
    canonical_cli_title,
)
from quirk.dashboard.api.routes.scan import (
    derive_dashboard_scoring_findings,
    findings_for_endpoint,
)
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.intelligence.evidence import SCORE_NEUTRAL_FINDING_CATEGORIES
from tests.fixtures.divergence_rows import FAMILY_ROWS

_REPO = Path(__file__).resolve().parent.parent
_SA_PATH = _REPO / "scripts" / "score_attribution.py"
_EVALUATOR_PY = _REPO / "quirk" / "engine" / "findings_evaluator.py"
_DERIVATION_PY = Path(inspect.getsourcefile(findings_for_endpoint))
_TODOS_PENDING = _REPO / ".planning" / "todos" / "pending"


def _load_attribution():
    spec = importlib.util.spec_from_file_location("score_attribution_236", _SA_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_SA = _load_attribution()

Key = Tuple[str, int, str, str]
Residual = Tuple[Key, str]

_HC = ("HIGH", "CRITICAL")
_LEDGER_MD = _REPO / ".planning" / "LEDGER.md"

# Titles that no endpoint row can produce (cfg-dependent or externally fed).
# Value is the reason. A key here that IS emitted by a family fails the gate.
# The four coverage_gap titles used to sit here; since the 256 review (CR-02)
# the advisory_* families emit them, so the gate sees those rows. They stay
# score- and population-neutral by D-16: the dashboard has no
# connector-skipped finding (ledger
# 261116-dashboard-connector-skipped-finding-parity, DEFERRED) and the
# populations exclude the category on both sides.
_COVERAGE_EXEMPT: Dict[str, str] = {}


# ---------------------------------------------------------------------------
# Core: run both derivers, diff the finding multisets
# ---------------------------------------------------------------------------
def _in_leg(f: dict, leg: str) -> bool:
    cat = f.get("category")
    if cat == "coverage_gap":
        return False
    if leg == "population":
        return True
    if cat in SCORE_NEUTRAL_FINDING_CATEGORIES:
        return False
    return str(f.get("severity", "")).upper() in _HC


def _items(rows: List[dict], dashboard: bool, leg: str) -> List[Tuple[Key, str]]:
    out = []
    for f in rows:
        if not _in_leg(f, leg):
            continue
        title = f["title"]
        # Phase 277 D-06: a report title may be an alias of its canonical form
        # ("Plaintext Redis listener" for "... (no auth)"), so BOTH sides are
        # folded through the bridge, exactly as trends.finding_key does.
        shown = canonical_cli_title(title) or title
        key = (f["host"], int(f.get("port") or 0), str(f["severity"]).upper(), shown)
        out.append((key, title))
    return out


def _all_titles(findings: List[dict]) -> List[str]:
    return [f["title"] for f in findings]


def residuals(rows, leg: str = "score", dash_deriver: Optional[Callable] = None
              ) -> Tuple[List[Residual], List[Residual], List[dict], List[dict]]:
    """(dashboard_only, report_only, dashboard_findings, report_findings)."""
    deriver = dash_deriver or derive_dashboard_scoring_findings
    dash = deriver(rows)
    rep = derive_report_findings(rows)
    d_only, r_only = _SA.severity_multiset_diff(
        _items(dash, True, leg), _items(rep, False, leg))
    return d_only, r_only, dash, rep


def _longest_prefix_entry(title: str, ledger) -> Optional[str]:
    for key in sorted(ledger, key=len, reverse=True):
        if title.startswith(key):
            return key
    return None


def _evaluate(family: str, leg: str, sev_ledger, pop_ledger, dash_deriver=None):
    """Returns (undispositioned, observed, all_residuals).

    ``observed`` counts, per (ledger_name, entry_key), every residual whose own
    title matched that entry on the entry's side; the first ``residuals[family]``
    are dispositioned and the surplus is undispositioned.
    """
    rows = FAMILY_ROWS[family]()
    d_only, r_only, _dash, _rep = residuals(rows, leg, dash_deriver)
    undisp: List[tuple] = []
    every: List[tuple] = []
    observed: Counter = Counter()
    for side, items in (("dashboard_only", d_only), ("report_only", r_only)):
        for key, title in items:
            every.append((side, key, title))
            name, ledger = (("sev", sev_ledger) if key[2] in _HC
                            else ("pop", pop_ledger))
            ek = _longest_prefix_entry(title, ledger)
            if ek is None or ledger[ek].get("side") != side:
                undisp.append((side, key, title))
                continue
            allowed = int((ledger[ek].get("residuals") or {}).get(family, 0))
            if observed[(name, ek)] >= allowed:
                undisp.append((side, key, title))
            observed[(name, ek)] += 1
    return undisp, observed, every


def _evaluate_family(family: str, ledger, dash_deriver=None):
    """Score-leg shorthand kept for the mutation tests."""
    undisp, _o, every = _evaluate(family, "score", ledger, {}, dash_deriver)
    return undisp, every


def _fmt(family, side, key, title) -> str:
    host, port, sev, canon = key
    return "%s: %s %s:%s %s %r (raw %r)" % (family, side, host, port, sev, canon, title)


def _stale_entries(leg: str, ledger_name: str, ledger) -> List[str]:
    sev_ledger = SEVERITY_DIVERGENCES
    pop_ledger = POPULATION_DIVERGENCES
    stale = []
    seen: Dict[str, Counter] = {}
    for family in FAMILY_ROWS:
        _u, observed, _e = _evaluate(family, leg, sev_ledger, pop_ledger)
        seen[family] = observed
    for ek, entry in ledger.items():
        for family, n in (entry.get("residuals") or {}).items():
            got = seen[family][(ledger_name, ek)]
            if got != n:
                stale.append("%r family %r: records %d, observed %d" % (ek, family, n, got))
    return stale


# ---------------------------------------------------------------------------
# (1)-(3) The gate proper
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("family", list(FAMILY_ROWS))
def test_every_residual_is_dispositioned(family):
    undisp, _o, _every = _evaluate(family, "score", SEVERITY_DIVERGENCES,
                                   POPULATION_DIVERGENCES)
    assert not undisp, (
        "undispositioned dashboard/report HIGH/CRITICAL divergence:\n  "
        + "\n  ".join(_fmt(family, s, k, t) for s, k, t in undisp)
        + "\nFix it, or file a todo and add a SEVERITY_DIVERGENCES entry "
        "(reason, todo|ledger, score_moving, side, residuals)."
    )


@pytest.mark.parametrize("family", list(FAMILY_ROWS))
def test_every_population_residual_is_dispositioned(family):
    undisp, _o, _every = _evaluate(family, "population", SEVERITY_DIVERGENCES,
                                   POPULATION_DIVERGENCES)
    assert not undisp, (
        "undispositioned dashboard/report finding-population divergence:\n  "
        + "\n  ".join(_fmt(family, s, k, t) for s, k, t in undisp)
        + "\nFix it, or add a POPULATION_DIVERGENCES entry (below HIGH) or a "
        "SEVERITY_DIVERGENCES entry (HIGH/CRITICAL) with exact residual counts."
    )


def _title_multiset(findings: List[dict]) -> Counter:
    return Counter((f["host"], int(f.get("port") or 0),
                    str(f["severity"]).upper(), f["title"]) for f in findings)


@pytest.mark.parametrize("family", [f for f in FAMILY_ROWS
                                    if len(FAMILY_ROWS[f]()) > 1])
def test_every_family_is_row_order_invariant(family):
    """256 review CR-01: neither surface may depend on row order. The
    dashboard reads rows in SQLite rowid order and the report in merge order,
    so an order-dependent cross-row rule gives both surfaces a wrong answer
    that agrees, which the residual legs above cannot see."""
    rows = FAMILY_ROWS[family]()
    for name, deriver in (("report", derive_report_findings),
                          ("dashboard", derive_dashboard_scoring_findings)):
        fwd = _title_multiset(deriver(rows))
        for order in _row_orders(rows):
            got = _title_multiset(deriver(order))
            assert got == fwd, "%s %s depends on row order: %r vs %r for order %r" % (
                family, name, fwd, got, [rows.index(r) for r in order])


def _row_orders(rows: list) -> list:
    """256 review iteration 2 IN-03: every permutation for families of four
    rows or fewer (forward and reversed alone share the middle row of a
    three-row family), forward and reversed otherwise."""
    if len(rows) <= 4:
        return [list(p) for p in itertools.permutations(rows)]
    return [list(rows), list(reversed(rows))]


def test_no_stale_disposition():
    stale = _stale_entries("score", "sev", SEVERITY_DIVERGENCES)
    assert not stale, (
        "stale SEVERITY_DIVERGENCES counts (score leg); a fixed divergence must "
        "delete its entry or lower its count:\n  " + "\n  ".join(stale))


def test_no_stale_population_disposition():
    stale = _stale_entries("population", "sev", SEVERITY_DIVERGENCES)
    stale += _stale_entries("population", "pop", POPULATION_DIVERGENCES)
    assert not stale, (
        "stale divergence counts (population leg); a fixed divergence must "
        "delete its entry or lower its count:\n  " + "\n  ".join(stale))


def _ledger_rows() -> Dict[str, str]:
    rows = {}
    for line in _LEDGER_MD.read_text().splitlines():
        m = re.match(r"^\|\s*([0-9]{6}-[A-Za-z0-9._-]+)\s*\|\s*([A-Z_]+)\s*\|", line)
        if m:
            rows[m.group(1)] = m.group(2)
    return rows


def test_disposition_entries_are_well_formed():
    # Non-vacuity comes from the mutation tests below, not from a non-empty
    # ledger: both dicts are expected to end Phase 256 empty.
    assert _TODOS_PENDING.is_dir(), "%s missing" % _TODOS_PENDING
    ledger_rows = _ledger_rows()
    assert ledger_rows, "LEDGER.md parse found no rows"
    for name, ledger in (("SEVERITY_DIVERGENCES", SEVERITY_DIVERGENCES),
                         ("POPULATION_DIVERGENCES", POPULATION_DIVERGENCES)):
        for key, entry in ledger.items():
            where = "%s[%r]" % (name, key)
            assert str(entry.get("reason", "")).strip(), "%s has no reason" % where
            has_todo, has_ledger = "todo" in entry, "ledger" in entry
            assert has_todo != has_ledger, "%s needs exactly one of todo/ledger" % where
            if has_todo:
                todo = str(entry["todo"])
                assert todo.endswith(".md") and (_TODOS_PENDING / todo).is_file(), (
                    "%s cites todo %r, not a file in .planning/todos/pending/" % (where, todo))
            else:
                lid = str(entry["ledger"])
                assert ledger_rows.get(lid) in ("OPEN", "DEFERRED"), (
                    "%s cites ledger %r with status %r, need OPEN or DEFERRED"
                    % (where, lid, ledger_rows.get(lid)))
            assert isinstance(entry.get("score_moving"), bool), "%s score_moving not bool" % where
            assert entry.get("side") in ("dashboard_only", "report_only"), "%s bad side" % where
            res = entry.get("residuals")
            assert isinstance(res, dict) and res, "%s has no residuals dict" % where
            for fam, n in res.items():
                assert fam in FAMILY_ROWS, "%s names unknown family %r" % (where, fam)
                assert isinstance(n, int) and not isinstance(n, bool) and n > 0, (
                    "%s family %r count %r is not a positive int" % (where, fam, n))


# ---------------------------------------------------------------------------
# (4) Fixture completeness, regenerated from source
# ---------------------------------------------------------------------------
def _prefix_of(node: ast.expr) -> Optional[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        prefix = ""
        for part in node.values:
            if isinstance(part, ast.Constant) and isinstance(part.value, str):
                prefix += part.value
            else:
                break
        return prefix
    return None


def _called_names(func: ast.AST) -> set:
    names = set()
    for n in ast.walk(func):
        if isinstance(n, ast.Call):
            if isinstance(n.func, ast.Name):
                names.add(n.func.id)
    return names


def _sites_in(root: ast.AST, all_severities: bool = False) -> set:
    """Title prefixes whose severity is HIGH/CRITICAL or not a literal
    (every severity when ``all_severities``)."""
    found = set()
    for node in ast.walk(root):
        if isinstance(node, ast.Call):
            kw = {k.arg: k.value for k in node.keywords if k.arg}
            if "title" not in kw:
                continue
            prefix = _prefix_of(kw["title"])
            if not prefix:
                continue
            if "severity" in kw:
                sev = kw["severity"]
                if (not all_severities and isinstance(sev, ast.Constant)
                        and isinstance(sev.value, str)
                        and sev.value.upper() not in ("HIGH", "CRITICAL")):
                    continue
            elif not any(k.arg is None for k in node.keywords):
                continue  # no severity and no **unpack: not a finding site
            found.add(prefix)
    # f["severity"] = "HIGH" / f["title"] = "..." in-place rewrites
    last_sev: Optional[str] = None
    assigns = sorted(
        (n for n in ast.walk(root) if isinstance(n, ast.Assign)
         and len(n.targets) == 1 and isinstance(n.targets[0], ast.Subscript)),
        key=lambda n: n.lineno)
    for n in assigns:
        sub = n.targets[0].slice
        if not (isinstance(sub, ast.Constant) and isinstance(n.value, ast.Constant)
                and isinstance(n.value.value, str)):
            continue
        if sub.value == "severity":
            last_sev = n.value.value.upper()
        elif sub.value == "title" and (all_severities or last_sev in ("HIGH", "CRITICAL")):
            found.add(n.value.value)
    return found


def _dashboard_sites(path: Path, all_severities: bool = False) -> set:
    """Sites in the functions reachable from the dashboard deriver entry points.

    Scoped to the call closure so motion/dar/hardware routes that live in the
    same file today (and are not part of the scored derivation) are not
    mistaken for scored sites; it keeps working once the block moves out.
    """
    tree = ast.parse(path.read_text())
    funcs = {n.name: n for n in tree.body
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    todo = ["derive_dashboard_finding_items", "derive_dashboard_scoring_findings"]
    seen = set()
    while todo:
        name = todo.pop()
        if name in seen or name not in funcs:
            continue
        seen.add(name)
        todo.extend(_called_names(funcs[name]))
    assert "findings_for_endpoint" in seen, "closure lost findings_for_endpoint"
    out = set()
    for name in seen:
        out |= _sites_in(funcs[name], all_severities)
    return out


def _evaluator_sites(path: Path, all_severities: bool = False) -> set:
    return _sites_in(ast.parse(path.read_text()), all_severities)


def _emitted_titles() -> set:
    titles = set()
    for build in FAMILY_ROWS.values():
        rows = build()
        titles |= set(_all_titles(derive_dashboard_scoring_findings(rows)))
        titles |= set(_all_titles(derive_report_findings(rows)))
    return titles


def _is_emitted(prefix: str, emitted: set) -> bool:
    return any(t.startswith(prefix) for t in emitted)


def test_fixture_families_cover_every_high_critical_title_site():
    sites = _dashboard_sites(_DERIVATION_PY) | _evaluator_sites(_EVALUATOR_PY)
    assert len(sites) >= 20, "AST extraction found only %d sites: vacuous" % len(sites)
    emitted = _emitted_titles()
    uncovered = sorted(p for p in sites
                       if not _is_emitted(p, emitted) and p not in _COVERAGE_EXEMPT)
    assert not uncovered, (
        "HIGH/CRITICAL (or variable-severity) title sites no FAMILY_ROWS family "
        "emits: %s. Add a family to tests/fixtures/divergence_rows.py, or an "
        "_COVERAGE_EXEMPT entry with a reason." % uncovered)


def test_fixture_families_cover_every_title_site():
    """Every title site at every severity, on both derivers' call closures."""
    sites = (_dashboard_sites(_DERIVATION_PY, True)
             | _evaluator_sites(_EVALUATOR_PY, True))
    assert len(sites) >= 40, "AST extraction found only %d sites: vacuous" % len(sites)
    emitted = _emitted_titles()
    uncovered = sorted(p for p in sites
                       if not _is_emitted(p, emitted) and p not in _COVERAGE_EXEMPT)
    assert not uncovered, (
        "title sites (any severity) no FAMILY_ROWS family emits: %s. Add a "
        "family to tests/fixtures/divergence_rows.py, or an _COVERAGE_EXEMPT "
        "entry with a reason." % uncovered)
    for prefix, reason in _COVERAGE_EXEMPT.items():
        assert reason.strip(), "exemption %r has no reason" % prefix
        assert not _is_emitted(prefix, emitted), "stale exemption: %r IS emitted" % prefix
        assert prefix in sites, "stale exemption: %r is no longer a title site" % prefix


# ---------------------------------------------------------------------------
# (5)-(7) Mutation proof (D-08)
# ---------------------------------------------------------------------------
_UNIQ = itertools.count()


def _mutate_drop_dnssec_from_identity_adapter(text: str) -> str:
    """M1 (retargeted in 256-06): drop the "DNSSEC" element from the identity
    adapter filter tuple in ``_derive_identity_findings`` so the dashboard no
    longer feeds DNSSEC rows to the shared evaluator. Located with ast (exactly
    one Tuple/Set node in that function holds the constant "DNSSEC"), so it does
    not depend on what else the tuple holds (256-07 appends SMIME/ADCS)."""
    tree = ast.parse(text)
    fn = [n for n in tree.body if isinstance(n, ast.FunctionDef)
          and n.name == "_derive_identity_findings"]
    assert len(fn) == 1, "_derive_identity_findings must exist exactly once"
    holders = [
        n for n in ast.walk(fn[0])
        if isinstance(n, (ast.Tuple, ast.Set))
        and any(isinstance(e, ast.Constant) and e.value == "DNSSEC" for e in n.elts)
    ]
    assert len(holders) == 1, "M1 anchor: exactly one container holds 'DNSSEC'"
    elts = holders[0].elts
    idx = next(i for i, e in enumerate(elts)
               if isinstance(e, ast.Constant) and e.value == "DNSSEC")
    el = elts[idx]
    assert el.lineno == el.end_lineno, "M1 anchor element must sit on one line"
    if idx + 1 < len(elts) and elts[idx + 1].lineno == el.lineno:
        start, end = el.col_offset, elts[idx + 1].col_offset
    elif idx > 0 and elts[idx - 1].end_lineno == el.lineno:
        start, end = elts[idx - 1].end_col_offset, el.end_col_offset
    else:
        start, end = el.col_offset, el.end_col_offset
    lines = text.splitlines(keepends=True)
    raw = lines[el.lineno - 1].encode("utf-8")
    lines[el.lineno - 1] = (raw[:start] + raw[end:]).decode("utf-8")
    return "".join(lines)


def _mutate_drop_scan_error_guard(text: str) -> str:
    """Remove the terminal scan-error guard (236-09, XSURF-09; retargeted
    256-10, pitfall 1): errored TLS rows then derive dashboard-only HIGH
    findings again. The anchor is the dashboard-only line that 256-11 does not
    rewrite (it changes only ``scan_error_is_terminal``'s body)."""
    anchor = "if scan_error_is_terminal(ep):"
    assert text.count(anchor) == 1, "M3 anchor must occur exactly once"
    return text.replace(anchor, "if False:")


def _mutate_untrusted_ca(text: str) -> str:
    """Post-loop rewrite of the untrusted-CA severity (a divergence no literal
    ``severity=`` reveals). Inserted before the last statement of
    findings_for_endpoint, located with ast so it survives block moves."""
    tree = ast.parse(text)
    fn = [n for n in tree.body if isinstance(n, ast.FunctionDef)
          and n.name == "findings_for_endpoint"]
    assert len(fn) == 1
    last = fn[0].body[-1]
    assert isinstance(last, ast.Return)
    lines = text.splitlines(keepends=True)
    indent = " " * last.col_offset
    inject = [
        indent + "for _f in findings:\n",
        indent + "    if _f.title == 'TLS certificate issued by untrusted CA':\n",
        indent + "        _f.severity = 'HIGH'\n",
    ]
    lines[last.lineno - 1:last.lineno - 1] = inject
    return "".join(lines)


def _load_deriver_from_text(text: str, tmp_path: Path) -> Callable:
    path = tmp_path / ("mutated_derivation_%d.py" % next(_UNIQ))
    path.write_text(text)
    name = "mutated_derivation_%d" % next(_UNIQ)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.derive_dashboard_scoring_findings


_MUTATIONS = (
    ("M1_dnssec_dropped_from_identity_adapter",
     _mutate_drop_dnssec_from_identity_adapter, "dnssec_none"),
    ("M2_untrusted_ca_to_high", _mutate_untrusted_ca, "tls_untrusted_ca"),
    ("M3_drop_scan_error_guard", _mutate_drop_scan_error_guard,
     "tls_handshake_failed"),
)


@pytest.mark.parametrize("label,mutate,family", _MUTATIONS, ids=[m[0] for m in _MUTATIONS])
def test_injected_mutations_turn_new_gate_red(label, mutate, family, tmp_path):
    original = _DERIVATION_PY.read_text()
    mutated = mutate(original)
    assert mutated != original, "mutation is vacuous"
    # Clean at HEAD for this family, so any residual is the mutation's.
    base_undisp, base_all = _evaluate_family(family, SEVERITY_DIVERGENCES)
    assert not base_undisp and not base_all, "family %s not clean at HEAD" % family
    deriver = _load_deriver_from_text(mutated, tmp_path)
    undisp, _all = _evaluate_family(family, SEVERITY_DIVERGENCES, deriver)
    assert undisp, "%s: the behaviour gate stayed green under the injection" % label


@pytest.mark.parametrize("label,mutate,family", _MUTATIONS, ids=[m[0] for m in _MUTATIONS])
def test_gate_is_red_with_empty_dispositions(label, mutate, family, tmp_path):
    """Non-vacuity leg (c): tied to the injected mutations, not to live divergences."""
    deriver = _load_deriver_from_text(mutate(_DERIVATION_PY.read_text()), tmp_path)
    undisp, _all = _evaluate_family(family, {}, deriver)
    assert undisp, "%s: empty ledger did not turn the gate red" % label
    clean, _all = _evaluate_family(family, {})
    assert not clean, "%s: family is not residual-free unmutated" % family


# -- M4-M6: title substitution, absorption, population-only (D-23) ----------
def _mutate_dashboard_title(text: str) -> str:
    """M4: same-severity dashboard title substitution (HIGH self-signed)."""
    anchor = 'title="TLS certificate is self-signed",'
    assert text.count(anchor) == 1, "M4 anchor must occur exactly once"
    return text.replace(anchor, 'title="TLS certificate carries its own signature",')


def _mutate_drop_untrusted_ca(text: str) -> str:
    """M6: drop the MEDIUM untrusted-CA finding, located with ast. Below HIGH,
    so only the population leg can see it. Permanent: that title and the final
    return both stay in findings_for_endpoint."""
    tree = ast.parse(text)
    fn = [n for n in tree.body if isinstance(n, ast.FunctionDef)
          and n.name == "findings_for_endpoint"]
    assert len(fn) == 1
    last = fn[0].body[-1]
    assert isinstance(last, ast.Return)
    lines = text.splitlines(keepends=True)
    indent = " " * last.col_offset
    lines[last.lineno - 1:last.lineno - 1] = [
        indent + "findings[:] = [_f for _f in findings "
                 "if _f.title != 'TLS certificate issued by untrusted CA']\n"]
    return "".join(lines)


_TITLE_MUTATIONS = (
    ("M4_dashboard_title_substitution", _mutate_dashboard_title, "tls_self_signed"),
)


def _severity_only_residuals(rows, dash_deriver) -> int:
    """The pre-256 key: (host, port, severity), titles ignored."""
    dash = dash_deriver(rows)
    rep = derive_report_findings(rows)
    d, r = _SA.severity_multiset_diff(
        [(k[:3], t) for k, t in _items(dash, True, "score")],
        [(k[:3], t) for k, t in _items(rep, False, "score")])
    return len(d) + len(r)


@pytest.mark.parametrize("label,mutate,family", _TITLE_MUTATIONS,
                         ids=[m[0] for m in _TITLE_MUTATIONS])
def test_title_substitution_is_red_on_new_gate_and_blind_on_old_key(
        label, mutate, family, tmp_path):
    original = _DERIVATION_PY.read_text()
    mutated = mutate(original)
    assert mutated != original, "mutation is vacuous"
    base_undisp, _b = _evaluate_family(family, SEVERITY_DIVERGENCES)
    assert not base_undisp and not _b, "family %s not clean at HEAD" % family
    deriver = _load_deriver_from_text(mutated, tmp_path)
    undisp, _all = _evaluate_family(family, SEVERITY_DIVERGENCES, deriver)
    assert undisp, "%s: the canonical-title gate stayed green" % label
    assert _severity_only_residuals(FAMILY_ROWS[family](), deriver) == 0, (
        "%s: the severity-only key saw the substitution, so it is not blind" % label)


def _old_any_title_undisp(family, ledger, dash_deriver) -> List[tuple]:
    """WR-04 as it was: a residual is dispositioned if ANY title at its
    (host, port, severity) maps to a matching entry."""
    rows = FAMILY_ROWS[family]()
    d_only, r_only, dash, rep = residuals(rows, "score", dash_deriver)
    out = []
    for side, items, findings in (("dashboard_only", d_only, dash),
                                  ("report_only", r_only, rep)):
        at_key = _items(findings, side == "dashboard_only", "score")
        for key, title in items:
            hit = False
            for k, t in at_key:
                if k[:3] != key[:3]:
                    continue
                ek = _longest_prefix_entry(t, ledger)
                if (ek and ledger[ek].get("side") == side
                        and family in (ledger[ek].get("residuals") or {})):
                    hit = True
            if not hit:
                out.append((side, key, title))
    return out


def test_m1_mutation_survives_tuple_additions():
    """The M1 anchor must not depend on the tuple's other members: 256-07
    appended "SMIME", "ADCS" and the anchor still finds "DNSSEC"."""
    original = _DERIVATION_PY.read_text()
    needle = ('"SAML", "JWT", "KERBEROS", "DNSSEC", "SMIME", "ADCS"')
    assert original.count(needle) == 1, "adapter tuple moved: update this test"
    out = _mutate_drop_dnssec_from_identity_adapter(original)
    body = out.split("def _derive_identity_findings")[1].split(
        "evaluate_identity_endpoints(")[0]
    assert '"DNSSEC"' not in body
    assert '"SMIME"' in out and '"ADCS"' in out
    first = original.replace(needle, '"DNSSEC", "SAML", "JWT", "KERBEROS"')
    out = _mutate_drop_dnssec_from_identity_adapter(first)
    assert '"SAML", "JWT", "KERBEROS"' in out and '"DNSSEC", "SAML"' not in out


_BASE_TITLE = "Injected base residual"
_SYNTHETIC = {_BASE_TITLE: {
    "reason": "synthetic", "todo": "x.md", "score_moving": True,
    "side": "dashboard_only", "residuals": {"dnssec_none": 1}}}


def _injecting(*titles: str) -> Callable:
    """Dashboard deriver that clones the (now shared) DNSSEC: NONE finding once
    per title: dashboard-only residuals injected by the test itself, so the
    M5 proof does not rely on any live product divergence (256-06)."""
    def deriver(rows):
        out = derive_dashboard_scoring_findings(rows)
        base = [f for f in out if f["title"] == "DNSSEC: NONE"]
        assert len(base) == 1
        extras = []
        for t in titles:
            extra = dict(base[0])
            extra["title"] = t
            extras.append(extra)
        return out + extras
    return deriver


@pytest.mark.parametrize("title", ["Injected second residual", _BASE_TITLE],
                         ids=["other_title", "same_title"])
def test_second_residual_at_a_dispositioned_key_is_red(title):
    """M5: a second residual at a dispositioned (host, port, severity)."""
    clean, _o, _e = _evaluate("dnssec_none", "score", _SYNTHETIC, {},
                              _injecting(_BASE_TITLE))
    assert not clean, "synthetic ledger does not disposition the base residual"
    deriver = _injecting(_BASE_TITLE, title)
    undisp, _o, every = _evaluate("dnssec_none", "score", _SYNTHETIC, {}, deriver)
    assert len(every) == 2 and undisp, "absorbed: %r" % (undisp,)
    if title != _BASE_TITLE:
        assert not _old_any_title_undisp("dnssec_none", _SYNTHETIC, deriver), (
            "the pre-WR-04 any-title-at-key rule did NOT absorb it, so M5 proves nothing")


def test_population_only_mutation_is_red_on_population_leg_blind_on_score_leg(tmp_path):
    """M6: dropping the dashboard's MEDIUM untrusted-CA finding is invisible
    to the HIGH/CRITICAL score leg, so a zero census below HIGH is not vacuous."""
    family = "tls_untrusted_ca"
    original = _DERIVATION_PY.read_text()
    mutated = _mutate_drop_untrusted_ca(original)
    assert mutated != original, "mutation is vacuous"
    deriver = _load_deriver_from_text(mutated, tmp_path)
    args = (SEVERITY_DIVERGENCES, POPULATION_DIVERGENCES)
    base_pop, _o, _e = _evaluate(family, "population", *args)
    base_score, _o, _e = _evaluate(family, "score", *args)
    assert not base_pop and not base_score, "family not clean at HEAD"
    pop, _o, _e = _evaluate(family, "population", *args, deriver)
    score, _o, _e = _evaluate(family, "score", *args, deriver)
    assert any(t.startswith("TLS certificate issued by untrusted CA")
               and side == "report_only" for side, _k, t in pop), (
        "population leg did not see the dropped finding: %r" % (pop,))
    assert score == base_score, "score leg reacted to a below-HIGH mutation"


# -- the retired AST-literal gate, copied verbatim (path constant aside) ------
def _old_title_prefix_of(node: ast.expr) -> Optional[str]:
    return _prefix_of(node)


def _old_ast_sites(source: str, func_name: Optional[str] = None):
    tree = ast.parse(source)
    roots: List[ast.AST] = [tree]
    if func_name is not None:
        roots = [n for n in tree.body
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                 and n.name == func_name]
        assert roots, "def %s not found" % func_name
    sites = []
    for root in roots:
        for node in ast.walk(root):
            if not isinstance(node, ast.Call):
                continue
            kw = {k.arg: k.value for k in node.keywords if k.arg}
            if "title" not in kw or "severity" not in kw:
                continue
            sev = kw["severity"]
            if not (isinstance(sev, ast.Constant) and isinstance(sev.value, str)):
                continue
            title = _old_title_prefix_of(kw["title"])
            if title is None:
                continue
            sites.append((node.lineno, title, sev.value.upper()))
    return sites


def _old_effective_report_severity(cli_title: str, severity: str) -> str:
    from quirk.engine.findings_evaluator import _normalize_finding
    return _normalize_finding({"title": cli_title, "severity": severity})["severity"]


def _old_severity_divergence_keys(dashboard_sites, report_sites) -> Dict[str, str]:
    found: Dict[str, str] = {}
    for key, cli_title in DASHBOARD_TITLE_BRIDGE.items():
        dash = {sev for _, t, sev in dashboard_sites if t == key}
        rep = {_old_effective_report_severity(cli_title, sev)
               for _, t, sev in report_sites if t == cli_title}
        if dash != rep:
            found[key] = "bridged: dashboard %s vs report %s" % (sorted(dash), sorted(rep))
    for key in UNBRIDGED_DASHBOARD_TITLES:
        dash = {sev for _, t, sev in dashboard_sites if t == key}
        if dash & {"HIGH", "CRITICAL"}:
            found[key] = "unbridged: dashboard %s, no report counterpart" % sorted(dash)
    return found


def _old_gate_keys(derivation_text: str) -> Dict[str, str]:
    dash = _old_ast_sites(derivation_text, "findings_for_endpoint")
    rep = _old_ast_sites(_EVALUATOR_PY.read_text())
    return _old_severity_divergence_keys(dash, rep)


@pytest.mark.parametrize("label,mutate,family", _MUTATIONS, ids=[m[0] for m in _MUTATIONS])
def test_old_ast_gate_is_blind_to_the_same_mutations(label, mutate, family):
    """Mutation leg (b): the retired gate's key set is unchanged by the injection."""
    original = _DERIVATION_PY.read_text()
    mutated = mutate(original)
    assert mutated != original, "mutation is vacuous"
    assert _old_gate_keys(mutated) == _old_gate_keys(original), (
        "%s: the old AST-literal gate DID react, so it is not blind to it" % label)


# ---------------------------------------------------------------------------
# Census
# ---------------------------------------------------------------------------
def _census(leg: str) -> List[Tuple[str, str, Key, str]]:
    out = []
    for family in FAMILY_ROWS:
        _u, _o, every = _evaluate(family, leg, SEVERITY_DIVERGENCES,
                                  POPULATION_DIVERGENCES)
        for side, key, title in every:
            out.append((family, side, key, title))
    return out


def test_census_report():
    for leg in ("score", "population"):
        rows = _census(leg)
        print("\nCENSUS %s leg (measured): %d residual(s) across %d families"
              % (leg, len(rows), len(FAMILY_ROWS)))
        for family, side, (host, port, sev, canon), title in rows:
            print("  %s | %s | %s:%s | %s | %s | canonical %s"
                  % (family, side, host, port, sev, title, canon))
