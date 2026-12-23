"""Phase 258 D-02 gate: every score call takes its calibration from the resolver.

D-02 (258-CONTEXT.md) says one resolver, ``resolve_scan_calibration`` (and its
merge variant ``resolve_merge_calibration``), is the only way a surface gets a
scan's calibration, and that a run-time source scan enforces it. This module is
that scan. It does NOT carry a hand-written list of call sites as the
guarantee: ``_sites()`` walks the AST of every ``quirk/**/*.py`` file and
``run_scan.py`` on every run and yields each call of a score entry point as
``(relpath, enclosing qualname, entry)``. That set must equal
``DISPOSITIONS`` exactly, in both directions:

* a call site with no ledger row fails (a new, unrouted score call);
* a ledger row with no call site fails (a stale row, which is how a gate
  quietly stops gating anything).

Each disposition is then checked structurally, not just listed:

``resolver``
    The call passes both ``profile=`` and ``weights=``, and the root name of
    each value is bound in the enclosing function from a call to
    ``resolve_scan_calibration``, ``resolve_merge_calibration`` or a resolver
    helper (``_session_calibration``, ``resolve_sensor_session_calibration``)
    whose own body calls one of them. Phase 264 D-02: a
    ``resolve_merge_calibration`` call that passes neither a run nor
    ``as_of=`` (the newest-run path) is red outside calibration.py.
``recorder``
    ``reports/writer.py`` / ``reports/executive.py``: values bound from
    ``calibration_from_cfg``, the same function ``run_scan.py`` records the
    scan's calibration with (``record_scan_calibration``), so the report and
    the later resolver read agree.
``console``
    ``merge_scan`` callers: values bound from ``load_console_calibration``
    (D-04, the console's configured calibration), and ``calibration_recorded=``
    bound from the same call (258 review-2 IN-01: a fallback calibration is
    never recorded as configured).
``pass-through``
    ``score_lift.py``, ``trends.py`` private helpers, ``merge_scan``'s own
    scoring, ``routes/scan.py::_derive_roadmap``: each keyword value is a
    parameter of the enclosing def, or a local whose first binding reads one.
    When the enclosing def is not itself a score entry point, every call of it
    under ``quirk/`` must pass ``profile=`` and ``weights=`` too, so a
    pass-through cannot be reached with the defaults.
``resolver-internal``
    ``compute_trend_report`` callers (Trends route, scheduled-notification
    dispatcher): the call passes no ``profile=`` / ``weights=`` (which would
    override the per-session resolution) and ``compute_trend_report``'s own
    body resolves through ``_session_calibration``.

The recorded flag is threaded too (258 review-2 IN-01): at every ``resolver``
site, each ``calibration_recorded=`` keyword (and ``"...calibration_recorded"``
dict key) in the enclosing function is bound from a resolver, so a surface
cannot claim ``recorded=True`` for a calibration the resolver did not
confirm; and every ``calibration_recorded`` parameter or field default under
``quirk/`` is ``False`` (fail closed), never ``True``.

A second test fails on any read of a ``"calibration"`` key under
``quirk/dashboard/`` (the pre-258 pattern
``_intel_data.get("calibration", {})`` read the latest intelligence JSON, not
the scan's record). A third asserts every disposition bucket and the total
are non-zero, so a scan that matches nothing can never report green (memory:
a zero-match selector reports success).

Mutation proofs (D-15) run in-process against the parsed source: dropping
``weights=`` at a resolver site, adding a bare ``compute_readiness_score(ev)``
module, and adding a stale ledger row each turn the gate red.

Out of scope: QRAMM's ``compute_overall_score`` (quirk/qramm/) scores a
maturity questionnaire, not crypto posture; it takes no calibration profile.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

REPO = Path(__file__).resolve().parent.parent

ENTRY_POINTS = frozenset(
    {
        "compute_readiness_score",
        "compute_item_lifts",
        "compute_projected_score",
        "merge_scan",
        "_score_from_findings",
        "_score_for_session",
        "compute_trend_report",
    }
)

RESOLVERS = frozenset({"resolve_scan_calibration", "resolve_merge_calibration"})
# Resolver helpers: accepted only if their own body calls a RESOLVERS name
# (checked in _check_resolver_helpers, not trusted from this set).
RESOLVER_HELPERS = frozenset({"_session_calibration", "resolve_sensor_session_calibration"})
RECORDER_SOURCE = "calibration_from_cfg"
CONSOLE_SOURCE = "load_console_calibration"

Site = Tuple[str, str, str]

DISPOSITIONS: Dict[Site, str] = {
    ("quirk/cli/sensor_cmd.py", "_cmd_merge", "merge_scan"): "console",
    ("quirk/dashboard/api/routes/sensor.py", "run_auto_merge", "merge_scan"): "console",
    ("quirk/dashboard/api/routes/merge.py", "get_merge_latest", "compute_readiness_score"): "resolver",
    ("quirk/dashboard/api/routes/scan.py", "_derive_roadmap", "compute_item_lifts"): "pass-through",
    ("quirk/dashboard/api/routes/scan.py", "lift_context_for_endpoints", "compute_readiness_score"): "resolver",
    ("quirk/dashboard/api/routes/scan.py", "lift_context_for_endpoints", "compute_item_lifts"): "resolver",
    ("quirk/dashboard/api/routes/scan.py", "list_scans", "compute_readiness_score"): "resolver",
    ("quirk/dashboard/api/routes/scan.py", "get_latest_scan", "compute_readiness_score"): "resolver",
    ("quirk/dashboard/api/routes/scan.py", "get_latest_scan", "compute_projected_score"): "resolver",
    ("quirk/dashboard/api/routes/scan.py", "compare_scans", "compute_readiness_score"): "resolver",
    ("quirk/dashboard/api/routes/trends.py", "get_trends", "compute_trend_report"): "resolver-internal",
    ("quirk/dashboard/api/routes/trends.py", "get_trends_timeline", "compute_readiness_score"): "resolver",
    ("quirk/notify/dispatcher.py", "dispatch_notifications", "compute_trend_report"): "resolver-internal",
    ("quirk/intelligence/score_lift.py", "compute_item_lifts", "compute_readiness_score"): "pass-through",
    ("quirk/intelligence/score_lift.py", "compute_projected_score", "compute_readiness_score"): "pass-through",
    ("quirk/intelligence/trends.py", "_score_for_session", "_score_from_findings"): "pass-through",
    ("quirk/intelligence/trends.py", "_score_from_findings", "compute_readiness_score"): "pass-through",
    ("quirk/intelligence/trends.py", "compute_trend_report", "_score_from_findings"): "resolver",
    ("quirk/merge/scan.py", "merge_scan", "compute_readiness_score"): "pass-through",
    ("quirk/reports/executive.py", "build_exec_markdown", "compute_readiness_score"): "recorder",
    ("quirk/reports/writer.py", "write_reports", "compute_readiness_score"): "recorder",
    ("quirk/reports/writer.py", "write_reports", "compute_item_lifts"): "recorder",
    ("quirk/reports/writer.py", "write_reports", "compute_projected_score"): "recorder",
}

KINDS = ("resolver", "recorder", "console", "pass-through", "resolver-internal")


# ---------------------------------------------------------------------------
# Source loading and AST enumeration
# ---------------------------------------------------------------------------


def _load_sources() -> Dict[str, str]:
    """relpath -> source for every quirk/**/*.py plus run_scan.py, read now."""
    files = [
        p for p in (REPO / "quirk").rglob("*.py") if "__pycache__" not in p.parts
    ]
    files.append(REPO / "run_scan.py")
    # utf-8-sig: at least one module carries a BOM.
    return {
        p.relative_to(REPO).as_posix(): p.read_text(encoding="utf-8-sig")
        for p in sorted(files)
    }


def _call_name(call: ast.Call) -> Optional[str]:
    fn = call.func
    if isinstance(fn, ast.Name):
        return fn.id
    if isinstance(fn, ast.Attribute):
        return fn.attr
    return None


class _Collector(ast.NodeVisitor):
    """Collect entry-point calls with their enclosing def, and all defs."""

    def __init__(self, relpath: str) -> None:
        self.relpath = relpath
        self.stack: List[ast.AST] = []
        self.calls: List[Tuple[Site, ast.Call, Optional[ast.AST]]] = []
        self.all_calls: List[Tuple[str, ast.Call]] = []
        self.defs: Dict[str, ast.AST] = {}

    def _scope(self, node: ast.AST) -> None:
        self.stack.append(node)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            self.defs.setdefault(node.name, node)
        self.generic_visit(node)
        self.stack.pop()

    visit_FunctionDef = _scope
    visit_AsyncFunctionDef = _scope
    visit_ClassDef = _scope

    def visit_Call(self, node: ast.Call) -> None:
        name = _call_name(node)
        if name is not None:
            self.all_calls.append((name, node))
        if name in ENTRY_POINTS:
            qual = ".".join(n.name for n in self.stack) or "<module>"
            func = next(
                (
                    n
                    for n in reversed(self.stack)
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                ),
                None,
            )
            self.calls.append(((self.relpath, qual, name), node, func))
        self.generic_visit(node)


class _Tree:
    def __init__(self, sources: Dict[str, str]) -> None:
        self.collectors: Dict[str, _Collector] = {}
        for rel, src in sources.items():
            c = _Collector(rel)
            c.visit(ast.parse(src, filename=rel))
            self.collectors[rel] = c

    def sites(self) -> Iterable[Tuple[Site, ast.Call, Optional[ast.AST]]]:
        for c in self.collectors.values():
            yield from c.calls

    def find_def(self, name: str) -> List[ast.AST]:
        return [c.defs[name] for c in self.collectors.values() if name in c.defs]

    def calls_of(self, name: str) -> List[Tuple[str, ast.Call]]:
        return [
            (c.relpath, call)
            for c in self.collectors.values()
            for n, call in c.all_calls
            if n == name
        ]


def _sites(sources: Optional[Dict[str, str]] = None) -> Set[Site]:
    return {s for s, _c, _f in _Tree(sources or _load_sources()).sites()}


# ---------------------------------------------------------------------------
# Structural checks
# ---------------------------------------------------------------------------


def _kw(call: ast.Call, name: str) -> Optional[ast.expr]:
    for k in call.keywords:
        if k.arg == name:
            return k.value
    return None


def _root_name(expr: ast.expr) -> Optional[str]:
    while isinstance(expr, (ast.Subscript, ast.Attribute)):
        expr = expr.value
    return expr.id if isinstance(expr, ast.Name) else None


def _target_names(target: ast.expr) -> Set[str]:
    if isinstance(target, ast.Name):
        return {target.id}
    if isinstance(target, (ast.Tuple, ast.List)):
        out: Set[str] = set()
        for e in target.elts:
            out |= _target_names(e)
        return out
    return set()


def _bindings(func: ast.AST, name: str) -> List[ast.expr]:
    """RHS expressions of every plain assignment to ``name`` inside ``func``."""
    out = []
    for node in ast.walk(func):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if name in _target_names(t):
                    out.append(node.value)
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            if name in _target_names(node.target):
                out.append(node.value)
    return out


def _bound_from(func: ast.AST, name: str, sources: Set[str]) -> bool:
    return any(
        isinstance(rhs, ast.Call) and _call_name(rhs) in sources
        for rhs in _bindings(func, name)
    )


def _params(func: ast.AST) -> Set[str]:
    a = func.args  # type: ignore[attr-defined]
    return {
        p.arg for p in (*a.posonlyargs, *a.args, *a.kwonlyargs)
    }


def _calls_any(func: ast.AST, names: Set[str]) -> bool:
    return any(
        isinstance(n, ast.Call) and _call_name(n) in names for n in ast.walk(func)
    )


def _sourced_kwargs(
    call: ast.Call, func: Optional[ast.AST], sources: Set[str], label: str
) -> List[str]:
    errs = []
    if func is None:
        return [f"module-level call cannot be {label}"]
    for kw in ("profile", "weights"):
        val = _kw(call, kw)
        if val is None:
            errs.append(f"missing {kw}=")
            continue
        root = _root_name(val)
        if root is None or not _bound_from(func, root, sources):
            errs.append(
                f"{kw}={ast.unparse(val)} is not bound from {sorted(sources)}"
            )
    return errs


def _resolver_names(tree: _Tree) -> Set[str]:
    """RESOLVERS plus every helper in RESOLVER_HELPERS that really resolves."""
    names = set(RESOLVERS)
    for helper in RESOLVER_HELPERS:
        defs = tree.find_def(helper)
        if defs and all(_calls_any(d, set(RESOLVERS)) for d in defs):
            names.add(helper)
    return names


RECORDED_FLAG = "calibration_recorded"


def _recorded_threads(func: ast.AST) -> List[Tuple[int, Optional[ast.expr]]]:
    """(lineno, value) of every recorded-flag keyword / dict key in ``func``."""
    out: List[Tuple[int, Optional[ast.expr]]] = []
    for node in ast.walk(func):
        if isinstance(node, ast.Call):
            for k in node.keywords:
                if k.arg and k.arg.endswith(RECORDED_FLAG):
                    out.append((k.value.lineno, k.value))
        elif isinstance(node, ast.Dict):
            for key, val in zip(node.keys, node.values):
                if (
                    isinstance(key, ast.Constant)
                    and isinstance(key.value, str)
                    and key.value.endswith(RECORDED_FLAG)
                ):
                    out.append((val.lineno, val))
    return out


def _check_recorded_threads(func: Optional[ast.AST], sources: Set[str]) -> List[str]:
    if func is None:
        return []
    errs = []
    for lineno, val in _recorded_threads(func):
        root = _root_name(val) if val is not None else None
        if root is None or not _bound_from(func, root, sources):
            errs.append(
                f"line {lineno}: {RECORDED_FLAG} value "
                f"{ast.unparse(val) if val is not None else '?'} is not bound "
                f"from {sorted(sources)}"
            )
    return errs


def _check(tree: _Tree, site: Site, call: ast.Call, func, kind: str) -> List[str]:
    if kind == "resolver":
        names = _resolver_names(tree)
        return _sourced_kwargs(call, func, names, kind) + _check_recorded_threads(func, names)
    if kind == "recorder":
        errs = _sourced_kwargs(call, func, {RECORDER_SOURCE}, kind)
        # The value the report scores with must be the value run_scan records:
        # some run_scan.py function feeds calibration_from_cfg's result to
        # record_scan_calibration.
        rs = tree.collectors.get("run_scan.py")
        records = rs is not None and any(
            _calls_any(d, {RECORDER_SOURCE})
            and _calls_any(d, {"record_scan_calibration"})
            for d in rs.defs.values()
        )
        if not records:
            errs.append(
                "run_scan.py no longer records calibration_from_cfg's value "
                "with record_scan_calibration"
            )
        return errs
    if kind == "console":
        errs = _sourced_kwargs(call, func, {CONSOLE_SOURCE}, kind)
        flag = _kw(call, RECORDED_FLAG)
        if flag is None:
            errs.append(f"missing {RECORDED_FLAG}= (the default records nothing)")
        else:
            root = _root_name(flag)
            if root is None or not _bound_from(func, root, {CONSOLE_SOURCE}):
                errs.append(
                    f"{RECORDED_FLAG}={ast.unparse(flag)} is not bound from "
                    f"{CONSOLE_SOURCE}"
                )
        return errs
    if kind == "pass-through":
        if func is None:
            return ["module-level call cannot be pass-through"]
        params = _params(func)
        errs = []
        for kw in ("profile", "weights"):
            val = _kw(call, kw)
            if not isinstance(val, ast.Name):
                errs.append(f"{kw}= is not a plain name")
                continue
            if val.id in params:
                continue
            first = _bindings(func, val.id)
            if not first or not (
                {n.id for n in ast.walk(first[0]) if isinstance(n, ast.Name)}
                & params
            ):
                errs.append(f"{kw}={val.id} is neither a parameter nor derived from one")
        # A pass-through helper that is not itself an entry point must be
        # called with the calibration at every call site.
        if func.name not in ENTRY_POINTS:  # type: ignore[attr-defined]
            callers = tree.calls_of(func.name)  # type: ignore[attr-defined]
            if not callers:
                errs.append(f"pass-through helper {func.name} has no callers")  # type: ignore[attr-defined]
            for rel, c in callers:
                for kw in ("profile", "weights"):
                    if _kw(c, kw) is None:
                        errs.append(
                            f"caller {rel}:{c.lineno} of {func.name} omits {kw}="  # type: ignore[attr-defined]
                        )
        return errs
    if kind == "resolver-internal":
        errs = [
            f"passes {kw}=, overriding the per-session resolution"
            for kw in ("profile", "weights")
            if _kw(call, kw) is not None
        ]
        callee = tree.find_def(site[2])
        helpers = _resolver_names(tree)
        if not callee or not all(_calls_any(d, helpers) for d in callee):
            errs.append(f"{site[2]} does not resolve through {sorted(helpers)}")
        return errs
    return [f"unknown disposition {kind!r}"]


def _violations(
    sources: Optional[Dict[str, str]] = None,
    ledger: Optional[Dict[Site, str]] = None,
) -> List[str]:
    sources = sources if sources is not None else _load_sources()
    ledger = ledger if ledger is not None else DISPOSITIONS
    tree = _Tree(sources)
    found: Dict[Site, List[Tuple[ast.Call, Optional[ast.AST]]]] = {}
    for site, call, func in tree.sites():
        found.setdefault(site, []).append((call, func))

    errs: List[str] = []
    for site in sorted(set(found) - set(ledger)):
        lines = ",".join(str(c.lineno) for c, _f in found[site])
        errs.append(f"UNDISPOSITIONED score call {site} (line {lines})")
    for site in sorted(set(ledger) - set(found)):
        errs.append(f"STALE ledger row {site}: no such call in the source")
    for site in sorted(set(found) & set(ledger)):
        for call, func in found[site]:
            for e in _check(tree, site, call, func, ledger[site]):
                errs.append(f"{site} [{ledger[site]}] line {call.lineno}: {e}")
    return errs


# ---------------------------------------------------------------------------
# The gate
# ---------------------------------------------------------------------------


def test_every_score_call_is_dispositioned_and_routed() -> None:
    errs = _violations()
    assert not errs, "D-02 gate:\n  " + "\n  ".join(errs)


def _recorded_defaults(sources: Optional[Dict[str, str]] = None) -> List[str]:
    """Every ``calibration_recorded`` default under quirk/ that is not False."""
    bad = []
    for rel, src in (sources if sources is not None else _load_sources()).items():
        if not rel.startswith("quirk/"):
            continue
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                a = node.args
                pos = [*a.posonlyargs, *a.args]
                pairs = list(zip(pos[len(pos) - len(a.defaults):], a.defaults))
                pairs += [(p, d) for p, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None]
                for p, d in pairs:
                    if p.arg == RECORDED_FLAG and not (
                        isinstance(d, ast.Constant) and d.value is False
                    ):
                        bad.append(f"{rel}:{d.lineno} def {node.name}({p.arg}={ast.unparse(d)})")
            elif isinstance(node, ast.ClassDef):
                for stmt in node.body:
                    if (
                        isinstance(stmt, ast.AnnAssign)
                        and isinstance(stmt.target, ast.Name)
                        and stmt.target.id == RECORDED_FLAG
                        and stmt.value is not None
                        and not (isinstance(stmt.value, ast.Constant) and stmt.value.value is False)
                    ):
                        bad.append(
                            f"{rel}:{stmt.lineno} {node.name}.{RECORDED_FLAG} = "
                            f"{ast.unparse(stmt.value)}"
                        )
    return bad


def test_recorded_flag_defaults_fail_closed() -> None:
    """258 review-2 IN-01: a caller or response that omits the flag reads as
    not recorded, never as recorded."""
    bad = _recorded_defaults()
    assert not bad, "calibration_recorded defaults that are not False:\n" + "\n".join(bad)


def test_recorded_flag_checks_are_not_vacuous() -> None:
    tree = _Tree(_load_sources())
    threaded = sum(
        len(_recorded_threads(func))
        for site, _call, func in tree.sites()
        if func is not None and DISPOSITIONS.get(site) == "resolver"
    )
    assert threaded >= 5, threaded
    defaults = 0
    for rel, src in _load_sources().items():
        if rel.startswith("quirk/"):
            defaults += src.count(f"{RECORDED_FLAG}: bool = False")
            defaults += src.count(f"{RECORDED_FLAG}: Optional[bool] = False")
    assert defaults >= 3, defaults


def test_dashboard_never_reads_calibration_from_intelligence_json() -> None:
    """Pre-258 the dashboard read ``_intel_data.get("calibration", {})`` from
    the latest intelligence file: the newest scan's calibration, applied to
    whatever scan was being shown. Any read of a "calibration" key under
    quirk/dashboard/ is that pattern coming back."""
    hits = []
    for rel, src in _load_sources().items():
        if not rel.startswith("quirk/dashboard/"):
            continue
        for node in ast.walk(ast.parse(src)):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "get"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and node.args[0].value == "calibration"
            ):
                hits.append(f"{rel}:{node.lineno} .get('calibration')")
            if (
                isinstance(node, ast.Subscript)
                and isinstance(node.ctx, ast.Load)
                and isinstance(node.slice, ast.Constant)
                and node.slice.value == "calibration"
            ):
                hits.append(f"{rel}:{node.lineno} ['calibration']")
            if isinstance(node, ast.Call) and _call_name(node) == "_latest_intelligence":
                hits.append(f"{rel}:{node.lineno} _latest_intelligence()")
    assert not hits, "dashboard reads calibration from intelligence JSON:\n" + "\n".join(hits)


def test_gate_is_not_vacuous() -> None:
    sites = _sites()
    assert len(sites) >= 20, f"only {len(sites)} score call sites found"
    kinds = {k: 0 for k in KINDS}
    for site in sites:
        if site in DISPOSITIONS:
            kinds[DISPOSITIONS[site]] += 1
    empty = [k for k, n in kinds.items() if n == 0]
    assert not empty, f"disposition buckets matched zero sites: {empty}"
    # Every entry point is called somewhere, except _score_for_session (a
    # public-ish helper with no current caller) — counted, not assumed.
    called = {s[2] for s in sites}
    assert called >= ENTRY_POINTS - {"_score_for_session"}, ENTRY_POINTS - called
    # The resolver helper really resolves (otherwise resolver checks of
    # trends sites would be vacuous).
    assert "_session_calibration" in _resolver_names(_Tree(_load_sources()))


# ---------------------------------------------------------------------------
# Mutation proofs (D-15): the gate goes red on each defect shape
# ---------------------------------------------------------------------------


def _mutated(rel: str, old: str, new: str) -> Dict[str, str]:
    sources = dict(_load_sources())
    assert old in sources[rel], f"mutation anchor gone from {rel}: {old!r}"
    sources[rel] = sources[rel].replace(old, new, 1)
    return sources


def test_mutation_dropped_weights_at_resolver_site_is_red() -> None:
    sources = _mutated(
        "quirk/dashboard/api/routes/scan.py",
        "sd_b = compute_readiness_score(evidence_b, profile=cal_b[0], weights=cal_b[1])",
        "sd_b = compute_readiness_score(evidence_b, profile=cal_b[0])",
    )
    errs = _violations(sources)
    assert any("compare_scans" in e and "missing weights=" in e for e in errs), errs


def test_mutation_balanced_literal_at_resolver_site_is_red() -> None:
    sources = _mutated(
        "quirk/dashboard/api/routes/scan.py",
        "sd_b = compute_readiness_score(evidence_b, profile=cal_b[0], weights=cal_b[1])",
        'sd_b = compute_readiness_score(evidence_b, profile="balanced", weights=None)',
    )
    errs = _violations(sources)
    assert any("compare_scans" in e and "profile=" in e for e in errs), errs


def test_mutation_new_bare_call_is_red() -> None:
    sources = dict(_load_sources())
    sources["quirk/_gate_scratch_258.py"] = (
        "from quirk.intelligence.scoring import compute_readiness_score\n\n"
        "def headline(evidence):\n"
        "    return compute_readiness_score(evidence)\n"
    )
    errs = _violations(sources)
    assert any(
        "UNDISPOSITIONED" in e and "quirk/_gate_scratch_258.py" in e for e in errs
    ), errs


def test_mutation_stale_ledger_row_is_red() -> None:
    ledger = dict(DISPOSITIONS)
    ledger[("quirk/dashboard/api/routes/scan.py", "gone_route", "compute_readiness_score")] = "resolver"
    errs = _violations(ledger=ledger)
    assert any("STALE" in e and "gone_route" in e for e in errs), errs


def test_mutation_removed_disposition_is_red() -> None:
    ledger = dict(DISPOSITIONS)
    del ledger[("quirk/notify/dispatcher.py", "dispatch_notifications", "compute_trend_report")]
    errs = _violations(ledger=ledger)
    assert any("UNDISPOSITIONED" in e and "dispatcher" in e for e in errs), errs


def test_mutation_pass_through_caller_dropping_calibration_is_red() -> None:
    src = _load_sources()["quirk/dashboard/api/routes/scan.py"]
    tree = ast.parse(src)
    call = next(
        n for n in ast.walk(tree)
        if isinstance(n, ast.Call) and _call_name(n) == "_derive_roadmap"
    )
    call.keywords = [k for k in call.keywords if k.arg != "weights"]
    sources = dict(_load_sources())
    sources["quirk/dashboard/api/routes/scan.py"] = ast.unparse(tree)
    errs = _violations(sources)
    assert any("_derive_roadmap omits weights=" in e for e in errs), errs


def test_mutation_trend_report_override_is_red() -> None:
    sources = _mutated(
        "quirk/notify/dispatcher.py",
        "findings_deriver=derive_dashboard_scoring_findings\n    )",
        'findings_deriver=derive_dashboard_scoring_findings, profile="balanced"\n    )',
    )
    errs = _violations(sources)
    assert any("dispatch_notifications" in e and "overriding" in e for e in errs), errs


def test_mutation_recorded_true_literal_at_resolver_site_is_red() -> None:
    sources = _mutated(
        "quirk/dashboard/api/routes/trends.py",
        "calibration_recorded=cal_recorded,",
        "calibration_recorded=True,",
    )
    errs = _violations(sources)
    assert any("get_trends_timeline" in e and RECORDED_FLAG in e for e in errs), errs


def test_mutation_console_merge_without_recorded_flag_is_red() -> None:
    sources = _mutated(
        "quirk/dashboard/api/routes/sensor.py",
        "                calibration_recorded=cal_from_config,\n",
        "",
    )
    errs = _violations(sources)
    assert any("run_auto_merge" in e and "missing calibration_recorded=" in e for e in errs), errs


def test_mutation_recorded_default_true_is_red() -> None:
    sources = _mutated(
        "quirk/merge/scan.py",
        "calibration_recorded: bool = False,",
        "calibration_recorded: bool = True,",
    )
    assert any("merge_scan" in b for b in _recorded_defaults(sources))


# ---------------------------------------------------------------------------
# Phase 264 D-02: no bare newest-run merge calibration outside the resolver
# ---------------------------------------------------------------------------

CALIBRATION_MODULE = "quirk/intelligence/calibration.py"


def _bare_merge_calibration_calls(sources: Dict[str, str]) -> List[str]:
    """``path:line`` of every ``resolve_merge_calibration`` call in quirk/,
    outside calibration.py, that passes neither a run (second positional or
    ``merge_run=``) nor ``as_of=``. Such a call scores with the newest
    MergeRun, which is right only for the merged view (D-04), and that view
    passes its run explicitly. A sensor session goes through
    resolve_sensor_session_calibration."""
    out: List[str] = []
    for rel, src in sorted(sources.items()):
        if not rel.startswith("quirk/") or rel == CALIBRATION_MODULE:
            continue
        for node in ast.walk(ast.parse(src, filename=rel)):
            if not isinstance(node, ast.Call):
                continue
            if _call_name(node) != "resolve_merge_calibration":
                continue
            if len(node.args) >= 2:
                continue
            if any(kw.arg in ("merge_run", "as_of") for kw in node.keywords):
                continue
            out.append(f"{rel}:{node.lineno}")
    return out


def test_no_bare_merge_calibration_call() -> None:
    sources = _load_sources()
    bare = _bare_merge_calibration_calls(sources)
    assert not bare, (
        "resolve_merge_calibration called with neither a run nor as_of "
        f"(scores a sensor session with the newest merge): {bare}"
    )
    # The session helper is a real resolver helper (its body calls a resolver).
    assert "resolve_sensor_session_calibration" in _resolver_names(_Tree(sources))
    # Non-vacuity: the scan sees the live, allowed calls.
    calls = [
        rel for rel, src in sources.items() if rel.startswith("quirk/")
        for node in ast.walk(ast.parse(src, filename=rel))
        if isinstance(node, ast.Call)
        and _call_name(node) == "resolve_merge_calibration"
    ]
    assert "quirk/dashboard/api/routes/merge.py" in calls, calls


def test_mutation_bare_merge_calibration_call_is_red() -> None:
    sources = dict(_load_sources())
    sources["quirk/_gate_scratch_264.py"] = (
        "from quirk.intelligence import calibration as cal\n"
        "from quirk.intelligence.calibration import resolve_merge_calibration\n\n"
        "def history(db):\n"
        "    a = resolve_merge_calibration(db)\n"
        "    return a, cal.resolve_merge_calibration(db)\n"
    )
    bare = _bare_merge_calibration_calls(sources)
    assert bare == ["quirk/_gate_scratch_264.py:5", "quirk/_gate_scratch_264.py:6"], bare
    # A reintroduced bare call at a live site is red too.
    live = _mutated(
        "quirk/intelligence/trends.py",
        "return resolve_sensor_session_calibration(db, endpoints)",
        "return resolve_merge_calibration(db)",
    )
    assert any(b.startswith("quirk/intelligence/trends.py:") for b in
               _bare_merge_calibration_calls(live))


def test_mutation_bare_call_with_merge_run_kw_is_green() -> None:
    sources = dict(_load_sources())
    sources["quirk/_gate_scratch_264.py"] = (
        "from quirk.intelligence.calibration import resolve_merge_calibration\n\n"
        "def view(db, r, t):\n"
        "    resolve_merge_calibration(db, r)\n"
        "    resolve_merge_calibration(db, merge_run=r)\n"
        "    return resolve_merge_calibration(db, as_of=t)\n"
    )
    assert _bare_merge_calibration_calls(sources) == []
