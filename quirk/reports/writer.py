import json
import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from rich.console import Console
from rich.table import Table

from quirk.reports.executive import build_exec_markdown, resolve_identity_pairs
from quirk.reports.technical import build_tech_markdown
from quirk.reports._md_escape import md_cell  # Phase 78 / HARDEN-01: scanner-cell escape
from quirk.reports.content_model import build_exec_content, ReportCongruenceError, NOT_COMPUTED_STATEMENT, effective_score_divisor  # D-03 / D-06 / Phase 188 SCORE-06
from quirk.reports.content_model import rollup_computed_score  # 2026-09-14: capped rollup must still divide correctly
from quirk.reports.content_model import computed_score_of, format_rollup_sum, rollup_sum_of  # Phase 257 SCORE-24 prep
from quirk.reports.coverage import load_scan_coverage  # Phase 192 Plan 07 (OBS-02)

from quirk import __version__ as PLATFORM_VERSION  # closes cbom-intel-reports/IN-01 (Phase 77 D-07)
from quirk.build_stamp import scanner_build_stamp
from quirk.intelligence.scoring import SCORING_VERSION
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.scoring import compute_readiness_score
from quirk.intelligence.confidence import compute_confidence
from quirk.intelligence.roadmap import build_phased_roadmap, _TIMEFRAME_BY_PHASE
from quirk.intelligence.remediation import slug_for_title  # Phase 201 Plan 05 (LIFT-01)
from quirk.intelligence.score_lift import compute_item_lifts, compute_projected_score  # Phase 201 Plan 05
from quirk.cbom import build_cbom, write_cbom_files
from quirk.cbom.bridge import _detect_crypto_bridges, _confirm_upstream_mitigation  # Phase 129 HWCOMPAT-03 / Phase 140 BRIDGE-01
from quirk.scanner import hw_cve  # Phase 142 CVE-01: firmware CVE correlation
from quirk.reports.html_renderer import render_html_report, render_pdf_report
from quirk.reports.docx_renderer import render_docx_report


def _compute_undetermined_hosts(endpoints) -> tuple:
    """Phase 146 D-08/D-09 (DISC-07): pure count of hosts that could not be determined.

    Filters `endpoints` to rows where `port == 0` AND `scan_error_category` is one of
    ("discovery_exception", "liveness_skip") — the two Phase 144/145 discovery-stage
    advisory categories. Returns `(count, breakdown)` where breakdown always carries
    both keys, even when zero.

    Pitfall-3 invariant: `error_endpoints` (which feeds `endpoints`) accumulates
    advisory rows from EVERY scan stage, not just discovery — a bare
    `len(error_endpoints)` would overcount. The `port == 0` conjunct is load-bearing:
    a TLS/SSH/API handshake error on a live, fully-scanned host (port != 0) must NOT
    be counted as undetermined.

    CR-01: `scan_error_category` MUST NOT be the generic `"exception"` value that
    `_wrapped_phase()` in run_scan.py uses for uncaught exceptions in every other
    scanner stage (TLS, SSH, JWT, container, ...) — that value's `port=0` rows use
    a scanner-name label (e.g. "tls_scanner"), not a target host, and filtering on
    it here would conflate an unrelated scanner crash with host unreachability.
    Discovery-batch failures use the dedicated "discovery_exception" category
    instead (see run_scan.py's discovery batch loop).
    """
    breakdown = {"discovery_exception": 0, "liveness_skip": 0}
    count = 0
    for ep in (endpoints or []):
        if getattr(ep, "port", None) != 0:
            continue
        category = getattr(ep, "scan_error_category", None)
        if category not in ("discovery_exception", "liveness_skip"):
            continue
        breakdown[category] += 1
        count += 1
    return count, breakdown


def _compute_liveness_privilege_fallback(endpoints) -> bool:
    """Phase 257 SCORE-15 D-13 (RESEARCH F8): did the liveness pre-pass lose privilege?

    True when `endpoints` carries the `privilege_fallback` ADVISORY row that
    run_scan.py's _emit_privilege_fallback_advisory() persists (host
    `liveness-prepass`, port 0). A separate flag rather than a third key of
    _compute_undetermined_hosts()'s breakdown: the row's host is a sentinel,
    not a target, so counting it would overstate "Hosts undetermined" by one.
    """
    for ep in (endpoints or []):
        if (
            getattr(ep, "protocol", None) == "ADVISORY"
            and getattr(ep, "scan_error_category", None) == "privilege_fallback"
        ):
            return True
    return False


def _load_vendor_pqc_trends(db_path, limit: int = 50) -> list:
    """Phase 161 HWLC-19: load the newest vendor-scoped PQC status trend rows.

    Mirrors `quirk/dashboard/api/routes/hardware_drift.py::get_vendor_pqc_trends`'s
    ordering (detected_at desc, id desc) and default limit (50). Wraps all
    database access in a broad try/except — a missing/corrupt database path
    (or any other failure) returns `[]` and logs a warning; this function
    must never raise, since it feeds report generation directly.
    """
    try:
        from quirk.db import get_session as _get_session
        from quirk.models import VendorPqcTrendEvent as _VendorPqcTrendEvent

        with _get_session(db_path) as _trend_sess:
            _rows = (
                _trend_sess.query(_VendorPqcTrendEvent)
                .order_by(_VendorPqcTrendEvent.detected_at.desc(), _VendorPqcTrendEvent.id.desc())
                .limit(limit)
                .all()
            )
            return [
                {
                    "vendor": _row.vendor,
                    "event_type": _row.event_type,
                    "old_value": _row.old_value,
                    "new_value": _row.new_value,
                    "detected_at": _row.detected_at.isoformat() if _row.detected_at else None,
                    "confirmed_at": _row.confirmed_at.isoformat() if _row.confirmed_at else None,
                }
                for _row in _rows
            ]
    except Exception:
        import logging as _log
        _log.getLogger(__name__).warning(
            "vendor PQC trend section skipped (non-fatal)", exc_info=True
        )
        return []


# Phase 181 SURF-01: these five closure_counters keys are set to 1 for the
# WHOLE scan when comparability fails (no prior scan, missing/version-gapped
# signature, missing target-set digest, or scope mismatch) — see
# quirk/intelligence/closure.py::COMPARABILITY_REASONS / compute_closure.
# `refused_probe` and `refused_absent_endpoint` are deliberately NOT included
# here: those are per-item increments that already resolve to `not_observed`
# (published as IN_TRIAGE), not scan-level refusals.
_SCAN_LEVEL_REFUSAL_KEYS: tuple = (
    "refused_no_prior",
    "refused_missing_signature",
    "refused_signature_version_gap",
    "refused_missing_target_set_digest",
    "refused_scope_mismatch",
)

# Phase 181 Plan 05 (SURF-02): one axis phrase per _SCAN_LEVEL_REFUSAL_KEYS
# entry, naming the dimension that differed. Adding a sixth scan-level
# refusal reason to quirk/intelligence/closure.py::_COUNTER_KEYS requires a
# phrase here — Plan 181-02's parametrized
# test_refusal_names_the_differing_axis will fail loudly if one is missing,
# rather than the report silently rendering an empty axis.
_REFUSAL_AXIS: Dict[str, str] = {
    "refused_no_prior": "no comparable prior scan exists",
    "refused_missing_signature": (
        "a scope signature is missing on one side of the comparison"
    ),
    "refused_signature_version_gap": (
        "the scope signature version differs between the two scans"
    ),
    "refused_missing_target_set_digest": "the target-set digest is absent",
    "refused_scope_mismatch": "scan scope differs from the prior scan",
}


def _closure_refusal_from_counters(closure_counters: Optional[Dict[str, Any]]) -> dict:
    """Phase 181 Plan 05 (SURF-02): build the closure-refusal disclosure from the
    pipeline's already-computed `closure_counters` — NEVER from a second
    comparability evaluation. writer.py must never call `scans_are_comparable`
    or `compute_closure`; a second derivation could diverge from the one the
    pipeline already computed, which is the defect class this milestone has
    corrected repeatedly.

    Returns `{}` when `closure_counters` is falsy, or when none of the five
    `_SCAN_LEVEL_REFUSAL_KEYS` counters are non-zero (per-item refusals such
    as `refused_probe` already resolve to `not_observed` and are not a
    scan-level refusal). Otherwise resolves the FIRST non-zero scan-level key
    in `_SCAN_LEVEL_REFUSAL_KEYS` order and returns
    `{"refused": True, "reason_key": <key>, "axis": <phrase>, "statement": <sentence>}`
    where the sentence is built here, in exactly one place, so it cannot
    drift between the three renderers that will print it verbatim (Plan
    181-06).
    """
    if not closure_counters:
        return {}

    for key in _SCAN_LEVEL_REFUSAL_KEYS:
        if closure_counters.get(key):
            axis = _REFUSAL_AXIS[key]
            return {
                "refused": True,
                "reason_key": key,
                "axis": axis,
                "statement": f"Closure not computed: {axis}.",
            }

    return {}


def _load_closure_burndown(db_path, scan_run_id) -> dict:
    """Phase 181 Plan 05 (SURF-02): one non-fatal read of `compute_burndown()`'s
    per-deadline bucket aggregate, unmodified — never a closure recomputation.

    Returns `{}` immediately when either argument is falsy, and `{}` on any
    read failure (broad except-log-return-{} guard, mirroring
    `_load_vendor_pqc_trends`'s idiom). Callers are responsible for forcing
    this to `{}` when the scan was refused (a refused scan renders its
    refusal, never a table) — this function itself does not know about
    refusal state.
    """
    if not db_path or not scan_run_id:
        return {}

    try:
        from quirk.db import get_session as _get_session
        from quirk.intelligence.burndown import compute_burndown as _compute_burndown

        with _get_session(db_path) as _burndown_sess:
            return _compute_burndown(_burndown_sess, scan_run_id=scan_run_id)
    except Exception:
        import logging as _log
        _log.getLogger(__name__).warning(
            "remediation burndown section skipped (non-fatal)", exc_info=True
        )
        return {}


def _load_key_reuse(db_path) -> dict:
    """Phase 191 Plan 04 (SPKI-02, D-02/D-03): one non-fatal read of
    `compute_key_reuse_clusters()`'s cross-scan cluster aggregate, unmodified.

    Returns `{}` immediately when `db_path` is falsy, and `{}` on any read
    failure (broad except-log-return-{} guard, mirroring
    `_load_closure_burndown`'s idiom). Unlike `_load_closure_burndown`, this
    takes no `scan_run_id` — D-03 makes key reuse a global, cross-scan query
    rather than a scan-scoped one.
    """
    if not db_path:
        return {}

    try:
        from quirk.db import get_session as _get_session
        from quirk.intelligence.key_reuse import compute_key_reuse_clusters as _compute_key_reuse_clusters

        with _get_session(db_path) as _key_reuse_sess:
            return _compute_key_reuse_clusters(_key_reuse_sess)
    except Exception:
        import logging as _log
        _log.getLogger(__name__).warning(
            "key-reuse section skipped (non-fatal)", exc_info=True
        )
        return {}


def _load_remediation_items(db_path, scan_run_id, closure_counters=None) -> list:
    """Phase 181 SURF-01: load current-scan RemediationItem rows for VEX emission.

    Returns `[]` (never raises) when: `scan_run_id` is falsy, `db_path` is
    missing, any `_SCAN_LEVEL_REFUSAL_KEYS` counter in `closure_counters` is
    non-zero, or the database read fails for any reason. A scan whose closure
    was refused has no verified state to publish — the refusal belongs in the
    report, not the CBOM.

    Mirrors `_load_vendor_pqc_trends`'s structure: lazy imports, one
    `get_session` block, broad except-log-return-[] guard.
    """
    if not scan_run_id or not db_path:
        return []

    if closure_counters:
        for key in _SCAN_LEVEL_REFUSAL_KEYS:
            if closure_counters.get(key):
                return []

    try:
        from quirk.db import get_session as _get_session
        from quirk.models import RemediationItem as _RemediationItem

        with _get_session(db_path) as _sess:
            _rows = (
                _sess.query(_RemediationItem)
                .filter(_RemediationItem.scan_run_id == scan_run_id)
                .all()
            )
            items = []
            for _row in _rows:
                if _row.state == "resurfaced":
                    detail = (
                        f"Previously closed; re-detected as of scan {scan_run_id}"
                    )
                else:
                    detail = None
                items.append(
                    {
                        "slug": _row.slug,
                        "title": _row.title,
                        "state": _row.state,
                        "first_seen": _row.created_at,
                        "last_updated": _row.created_at,
                        "detail": detail,
                    }
                )
            return items
    except Exception:
        import logging as _log
        _log.getLogger(__name__).warning(
            "remediation VEX items skipped (non-fatal)", exc_info=True
        )
        return []


def _unique_hosts(hosts) -> set:
    """Deduplicate hosts, filtering falsy entries (None, '').

    Phase 77 D-14 / cbom-intel-reports/IN-08: previously the set construction
    `{h for h in hosts}` collapsed None and "" into a single "" member which
    inflated hosts_count by 1 when any endpoint lacked a host. Filter falsy
    entries before deduplicating.
    """
    return {h for h in (hosts or []) if h}


SCHEMA_VERSION = 2
# v4.10 D-02 / Phase 84-01: derive from pyproject.toml SoT via quirk.__version__
INTELLIGENCE_VERSION = PLATFORM_VERSION


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


# SCORE-03 / D-16b (Phase 184.3): the shared "unknown scan instant" marker. A
# report must never silently substitute the render time for a missing scan
# instant — every renderer that formats scan_completed_at uses this ONE
# literal so "unknown" reads identically across CLI/HTML/DOCX rather than
# "Unknown" in one path and blank in another.
SCAN_COMPLETED_AT_UNKNOWN = "Unknown (no scan instant available)"


def format_scan_completed_at(value: Optional[datetime]) -> str:
    """Format a naive-UTC scan instant with the existing labeled-UTC convention.

    Per D-01, `CryptoEndpoint.scanned_at` is stored naive UTC, so it is
    stamped with an explicit "UTC" label at render time exactly as
    `generated_at` already is — no new timestamp format is introduced
    (SC-3 / D-06: one convention per field kind). Returns the shared
    SCAN_COMPLETED_AT_UNKNOWN marker when no scan instant is available;
    never falls back to the render time (T-184.3-30).
    """
    if value is None:
        return SCAN_COMPLETED_AT_UNKNOWN
    return value.strftime("%Y-%m-%d %H:%M UTC")


def _json_dump(path: str, obj: Any) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, sort_keys=True, default=str)



def _scorecard_markdown(cfg, score: Dict[str, Any], conf: Dict[str, Any], drivers: List[str], roadmap: List[Dict[str, Any]]) -> str:
    now_actions = [r for r in roadmap if r.get("timeframe") == "NOW" or r.get("phase") == "NOW"][:3]
    lines = []
    lines.append("# Quantum Crypto Readiness — Scorecard\n")
    lines.append(f"- **Owner:** {cfg.assessment.report_owner}")
    lines.append(f"- **Data classification:** {cfg.assessment.data_classification}")
    # Phase 200 Plan 04 / RPT-01: identity lines, each individually conditional —
    # absent branding must produce byte-identical output to today.
    # Phase 200 review IN-02: no per-line "\n" terminator — a single ""
    # block terminator keeps the identity bullets a tight list contiguous
    # with Owner/Data-classification (mirrors executive.py's idiom). With
    # no branding, ["...classification", ""] joins to the same bytes the
    # old "...classification\n" element produced.
    for _label, _value in resolve_identity_pairs(cfg):
        lines.append(f"- **{_label}:** {_value}")
    lines.append("")
    _score_total = score.get("total")
    _coverage_disclosure = score.get("coverage_disclosure") or ""
    if _score_total is None:
        # Phase 188 SCORE-06 / 188-03: not-computed state — never a fabricated
        # "None / 100" or "0 / 100". Disclosure + statement composed once
        # (scoring.py), rendered verbatim.
        lines.append(f"## Score\n- **{_coverage_disclosure}**\n- {NOT_COMPUTED_STATEMENT}\n")
    else:
        lines.append(f"## Score\n- **Readiness Score:** **{_score_total} / 100**\n- **Confidence:** **{conf.get('confidence')} / 100**\n")
        if _coverage_disclosure:
            lines.append(f"- **Coverage:** {_coverage_disclosure}\n")
    # D-09 / D-10 (184.4-06): scorecard headline surface — conditional, beside
    # the score headline, matching the CLI/HTML/DOCX idiom. None when uncapped.
    _rating_cap_reason = score.get("rating_cap_reason")
    if _rating_cap_reason:
        lines.append(f"- **Cap reason:** {_rating_cap_reason}\n")
    _scoring_version = score.get("scoring_version")
    if _scoring_version:
        lines.append(f"- *Scoring version: {_scoring_version}*\n")

    # D-07 / SCORE-XPARENCY-01: subscore decomposition block
    _SUBSCORE_LABELS = [
        ("hygiene",         "Hygiene"),
        ("modern_tls",      "Modern TLS"),
        ("identity_trust",  "Identity"),
        ("agility_signals", "Agility"),
        ("data_at_rest",    "Data at Rest"),
        ("data_in_motion",  "Data in Motion"),
    ]
    subscores = score.get("subscores") or {}
    lines.append("## Score Decomposition\n")
    lines.append("| Category | Score | Budget |")
    lines.append("|----------|-------|--------|")
    for key, label in _SUBSCORE_LABELS:
        # 188 review CR-01: the subscore key is always present with value None
        # for an unassessed category — dict.get's default never fires. Branch
        # on None explicitly so the cell renders "—", never the string "None".
        _v = subscores.get(key)
        lines.append(f"| {label} | {'—' if _v is None else _v} | /25 |")
    # Phase 188 SCORE-06: subscores.get(k) is None for an unassessed category
    # (exclude-and-rescale) -- `or 0` prevents a TypeError here.
    raw_sum = sum((subscores.get(k) or 0) for k, _ in _SUBSCORE_LABELS)
    # Phase 257 SCORE-24 prep (F2, Q2): the scorer's rollup_sum/computed_score
    # win when present; the subscore sum is the fallback for older dicts.
    raw_sum = rollup_sum_of(score, raw_sum)
    _raw_sum_text = format_rollup_sum(raw_sum)
    # Phase 188 SCORE-06 / 188-03: dynamic divisor (never the retired fixed rollup literal) —
    # rollup arithmetic only rendered when a score was actually computed. Falls back
    # to the legacy fixed divisor for a pre-188 compat dict with no score_divisor key.
    _divisor = effective_score_divisor(_score_total, score.get("score_divisor"))
    if _divisor:
        # The right-hand side must be what the division ACTUALLY produces. Until
        # 2026-09-14 this substituted the capped score, so a capped estate
        # rendered "76 ÷ 1.25 = 15 / 100" (the division gives 61). See
        # rollup_computed_score()'s docstring and
        # tests/test_rollup_arithmetic_is_true.py.
        _computed = rollup_computed_score(raw_sum, _divisor, computed_score_of(score))
        if _computed is not None and _computed != _score_total:
            lines.append(
                f"\n**Rollup:** {_raw_sum_text} ÷ {_divisor:g} = **{_computed}**, "
                f"capped to **{_score_total} / 100**\n"
            )
        else:
            lines.append(f"\n**Rollup:** {_raw_sum_text} ÷ {_divisor:g} = **{_score_total} / 100**\n")

    lines.append("## Why this score\n")
    for d in (drivers or []):
        lines.append(f"- {md_cell(d)}")
    if not drivers:
        lines.append("- Evidence was limited; expand scope and reduce scan errors to improve confidence.")
    lines.append("\n## Next 30–60 days\n")
    if now_actions:
        for a in now_actions:
            # Phase 201 Plan 05 (LIFT-01, RESEARCH Open Question 1 — ADOPTED):
            # the scorecard's top-3 NOW actions carry the same (+N pts)
            # parenthetical as the roadmap markdown, built the same way
            # (server-computed int, appended outside md_cell).
            _lift = a.get("score_lift")
            _lift_txt = f" (+{int(_lift)} pts)" if _lift is not None else ""
            lines.append(f"- **{md_cell(a.get('title'))}** — {md_cell(a.get('why'))}{_lift_txt}")
    else:
        lines.append("- Establish ownership + inventory closure for crypto endpoints.\n")
    return "\n".join(lines).rstrip() + "\n"


# Phase 201 Plan 05 (LIFT-03): verbatim advisory disclaimer — locked copy,
# character for character, on every projected-number surface.
_LIFT_DISCLAIMER = (
    "Advisory — this projection is a simulation and does not affect the readiness score."
)


def _roadmap_markdown(roadmap: List[Dict[str, Any]], projected_score: Optional[float] = None) -> str:
    def section(tf: str) -> List[Dict[str, Any]]:
        return [r for r in roadmap if r.get("timeframe") == tf or r.get("phase") == tf]

    lines = ["# Quantum Crypto Transition Roadmap\n"]
    # Phase 201 Plan 05 (LIFT-03): projected-score line + disclaimer, directly
    # after the heading, only when a projection exists (SCORE-06 honest
    # absence — never a fabricated number for an unassessed scan).
    if projected_score is not None:
        lines.append(f"Projected score if all items resolved: {int(projected_score)}\n")
        lines.append(f"{_LIFT_DISCLAIMER}\n")
    for tf in ("NOW", "NEXT", "LATER"):
        lines.append(f"## {tf}\n")
        for r in section(tf):
            deps = r.get("dependencies") or []
            # Phase 78 / HARDEN-01: wrap each scanner-derived dep title in md_cell
            # before joining, then build the parenthetical wrapper from literals.
            dep_txt = (
                f" _(deps: {', '.join(md_cell(d) for d in deps)})_" if deps else ""
            )
            # Phase 201 Plan 05 (LIFT-01): the (+N pts) parenthetical is built
            # from a server-computed int and appended OUTSIDE md_cell, exactly
            # like dep_txt (HARDEN-01) — never wrapped around scanner text.
            # Absence (no score_lift key, or None) renders nothing at all —
            # never "(+0 pts)", never a dash (SCORE-06 house style).
            _lift = r.get("score_lift")
            lift_txt = f" (+{int(_lift)} pts)" if _lift is not None else ""
            lines.append(f"- **{md_cell(r.get('title'))}** — {md_cell(r.get('why'))}{dep_txt}{lift_txt}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def write_reports(cfg, endpoints, findings, run_stats=None, *, error_endpoints=None, closure_counters=None):
    # D-15 (Phase 47 / Plan 03): error_endpoints is passed through to write_cbom_files
    # so schema-validation failures can be recorded as coverage_gap WARN findings.
    outdir = cfg.output.directory
    os.makedirs(outdir, exist_ok=True)

    stamp = _utc_stamp()
    report_start = time.perf_counter()

    # Phase 181 SURF-01/SURF-02: write_reports has never carried a scan_run_id
    # parameter, so it is derived once here from the endpoints already in
    # hand rather than recomputed from the database — reused below by both
    # the burndown loader and the CBOM VEX remediation-items loader.
    _scan_run_id = next(
        (getattr(e, "scan_run_id", None) for e in (endpoints or []) if getattr(e, "scan_run_id", None)),
        None,
    )
    # Phase 192 Plan 07 (OBS-02): when no endpoint carries a scan_run_id (e.g.
    # a scan with zero endpoints), fall back to run_stats["started_utc"] — per
    # run_scan.py's own comment, scan_run_id IS the run's started_utc value.
    if not _scan_run_id:
        _scan_run_id = (run_stats or {}).get("started_utc")

    # SCORE-03 / D-16b (Phase 184.3): the scan instant is derived once here,
    # following the same "derive once, reuse" idiom as _scan_run_id above,
    # and threaded to all four renderers below. MAX (not first) of every
    # non-None scanned_at — the scan instant is when collection FINISHED,
    # and endpoints are not guaranteed ordered. None when no endpoint carries
    # a scanned_at; format_scan_completed_at() renders the explicit unknown
    # marker rather than ever falling back to the render (generated_at) time.
    _scanned_at_values = [
        getattr(e, "scanned_at", None) for e in (endpoints or []) if getattr(e, "scanned_at", None)
    ]
    _scan_completed_at = max(_scanned_at_values) if _scanned_at_values else None

    # 1) Findings JSON (raw)
    findings_path = os.path.join(outdir, f"findings-{stamp}.json")
    _json_dump(findings_path, findings)

    # 2) Technical markdown (no score dependency — compute first)
    # Phase 161 HWLC-19: single non-fatal DB read here feeds both the CLI
    # markdown (built pre-score, below) and exec_content (populated
    # post-score, further down) — exactly one database read per run, and the
    # CLI report keeps its documented no-score-dependency property.
    vendor_pqc_trends = _load_vendor_pqc_trends(getattr(cfg.output, "db_path", None))
    # Phase 191 Plan 04 (SPKI-02): key reuse has no score dependency either —
    # loaded here alongside vendor_pqc_trends, single DB read feeding both
    # the CLI markdown (below) and exec_content (further down).
    _key_reuse = _load_key_reuse(getattr(cfg.output, "db_path", None))
    # Phase 192 Plan 07 (OBS-02): one load feeding both the CLI markdown
    # (below) and exec_content (further down) — no second loader call.
    # Review WR-02: run_scan.py threads the SAME resolved db_path it flushed
    # the phase records to (args.db_path or cfg.output.db_path) via
    # run_stats["coverage_db_path"], so a --db-path override never yields a
    # false "not recorded (pre-v5.21)" claim about the scan that just recorded.
    _coverage_db_path = (run_stats or {}).get("coverage_db_path") or getattr(
        cfg.output, "db_path", None
    )
    _coverage = load_scan_coverage(_coverage_db_path, _scan_run_id)
    tech_md = build_tech_markdown(
        cfg,
        endpoints,
        findings,
        vendor_pqc_trends=vendor_pqc_trends,
        scan_completed_at=_scan_completed_at,
        key_reuse=_key_reuse,
        coverage=_coverage,
    )
    tech_path = os.path.join(outdir, f"technical-findings-{stamp}.md")
    with open(tech_path, "w", encoding="utf-8") as f:
        f.write(tech_md)

    # 3) Intelligence outputs — single authoritative scoring path
    evidence = build_evidence_summary(endpoints, findings)
    score_raw = compute_readiness_score(
        evidence,
        profile=cfg.intelligence.profile,
        weights=cfg.intelligence.calibration_overrides or None,
    )
    conf_raw = compute_confidence(evidence)
    roadmap_raw = build_phased_roadmap(evidence, score_raw)

    # Phase 201 Plan 05 (LIFT-01/02/03): forward-projection lifts, computed with
    # the IDENTICAL profile/weights pair the compute_readiness_score call above
    # used for this report's own headline score (Pitfall 4/T-201-18). Attached
    # to roadmap_raw's item dicts OUTSIDE build_phased_roadmap() (structural
    # constraint (a) — that function's return keys must stay exactly the 6
    # tests/test_intelligence_roadmap.py asserts). T-201-19: a lift-computation
    # failure must never abort report generation — degrade to no lifts/no
    # projection, never a stale or fabricated number.
    _roadmap_items_raw = roadmap_raw.get("items", [])
    try:
        _lifts_by_slug = compute_item_lifts(
            evidence,
            _roadmap_items_raw,
            profile=cfg.intelligence.profile,
            weights=cfg.intelligence.calibration_overrides or None,
        )
    except Exception:
        import logging as _log
        _log.getLogger(__name__).warning("score-lift computation skipped (non-fatal)", exc_info=True)
        _lifts_by_slug = {}
    try:
        projected_score = compute_projected_score(
            evidence,
            _roadmap_items_raw,
            profile=cfg.intelligence.profile,
            weights=cfg.intelligence.calibration_overrides or None,
        )
    except Exception:
        import logging as _log
        _log.getLogger(__name__).warning("projected-score computation skipped (non-fatal)", exc_info=True)
        projected_score = None
    for _item in _roadmap_items_raw:
        _slug = slug_for_title(_item.get("title"))
        if _slug is not None and _slug in _lifts_by_slug:
            _item["score_lift"] = _lifts_by_slug[_slug]

    # D-03 / D-06: build shared content object BEFORE compat wrapper — score_raw uses
    # canonical keys ("score", "rating", "subscores"), not the writer compat wrapper keys
    # ("total"). ReportCongruenceError propagates to CLI before any exec report is written.
    exec_content = build_exec_content(
        score_raw=score_raw,
        findings=findings,
        roadmap_items=roadmap_raw.get("items", []),
        projected_score=projected_score,
    )

    # Compat wrappers: map intelligence schema to writer's internal format
    # NOTE (184.4-06 / D-09 / D-10): the compat dict's band-carrying key is
    # "total" while the canonical producer key is "score" — that historic
    # divergence (Pitfall 1 / WR-06, html_renderer.py:835) is exactly why an
    # added key like rating_cap_reason is easy to drop here silently. Any
    # future key added to score_raw that must reach DOCX/scorecard has to be
    # added to this dict explicitly — nothing here is derived automatically.
    #
    # 184.4 WR-01: `rating_cap_reason` is now fed FROM exec_content rather than
    # re-read from score_raw. The trap named above is real and unchanged for
    # other keys, but this key is no longer a second, parallel derivation: the
    # scorecard and intelligence-JSON surfaces that read it off this dict are
    # now strictly downstream of the shared model's single value.
    score = {
        "total": score_raw["score"],
        "subscores": score_raw["subscores"],
        "drivers": [d["reason"] for d in score_raw.get("drivers", [])],
        "rating_cap_reason": exec_content.rating_cap_reason,
        # Phase 188 SCORE-06 / 188-03 / checker WR-1: threaded through from the
        # shared model (same seam as rating_cap_reason above) so the scorecard,
        # DOCX-legacy paths, and intelligence-{stamp}.json's "score" allowlist
        # below don't silently drop these new keys.
        "domains_assessed": exec_content.domains_assessed,
        "domains_total": exec_content.domains_total,
        "score_divisor": exec_content.score_divisor,
        "coverage_disclosure": exec_content.coverage_disclosure,
        "scoring_version": exec_content.scoring_version,
        # Phase 257 SCORE-24 prep (F2, Q2): the scorer's structured rollup keys,
        # from the shared model, so the scorecard prints the same equation as
        # every other surface. None for a score dict without them.
        "computed_score": exec_content.computed_score,
        "rollup_sum": exec_content.rollup_sum,
    }
    conf = {
        "confidence": conf_raw.get("confidence_score", 0),
        "confidence_factors": conf_raw.get("factor_breakdown", {}),
        # 184.1-06 / SC-3 / D-12 / D-15: thread the formula-version marker through
        # the compat dict. D-15's documented absence-means-pre-184.1 rule is only
        # true if the marker actually reaches intelligence-{stamp}.json — dropping
        # it here (as the compat wrapper did before this fix) makes that rule false
        # against every report QUIRK ships. Uses the canonical key name so a client
        # reading the JSON sees the exact field name the docs describe.
        "confidence_formula_version": conf_raw.get("confidence_formula_version"),
    }
    # roadmap_raw["items"] is a list of dicts; keep the list for markdown helpers
    roadmap_items = roadmap_raw.get("items", [])

    intelligence = {
        "intelligence_version": INTELLIGENCE_VERSION,
        "assessment": {
            "name": cfg.assessment.name,
            "owner": cfg.assessment.report_owner,
            "data_classification": cfg.assessment.data_classification,
            "timezone": cfg.assessment.timezone,
        },
        "evidence_summary": evidence,
        "score": {
            "total": score.get("total"),
            "subscores": score.get("subscores"),
            "drivers": score.get("drivers"),
            # D-09 / D-10 (184.4-06): threaded through so intelligence-{stamp}.json
            # does not silently drop the key another consumer of `score` carries.
            "rating_cap_reason": score.get("rating_cap_reason"),
            # Phase 188 SCORE-06 / 188-03 / checker WR-1: intelligence-{stamp}.json
            # is a headline-bearing surface too (docx_renderer.py names it) — this
            # allowlist does NOT auto-flow new compat-dict keys, so they must be
            # added explicitly here, same trap as rating_cap_reason above.
            "domains_assessed": score.get("domains_assessed"),
            "domains_total": score.get("domains_total"),
            # 188 review WR-07: score_divisor completes the five SCORE-06 keys —
            # without it a consumer of intelligence-{stamp}.json cannot verify
            # the rollup arithmetic (domains_assessed * 25 / 100) that every
            # other headline surface (CLI/HTML/DOCX/scorecard/ScoreData) exposes.
            "score_divisor": score.get("score_divisor"),
            # Phase 257 SCORE-24 (same reason as WR-07 above): under neutral
            # entry the subscore sum no longer divides to the headline, so a
            # consumer needs the scorer's own rollup numerator and pre-ceiling
            # score to check `rollup_sum / score_divisor = computed_score`.
            "computed_score": score.get("computed_score"),
            "rollup_sum": score.get("rollup_sum"),
            "coverage_disclosure": score.get("coverage_disclosure"),
            "scoring_version": score.get("scoring_version"),
        },
        "confidence": conf,
        "roadmap": roadmap_raw,
        "calibration": {
            "profile": cfg.intelligence.profile,
            "overrides_applied": bool(cfg.intelligence.calibration_overrides),
        },
    }
    intelligence_path = os.path.join(outdir, f"intelligence-{stamp}.json")
    _json_dump(intelligence_path, intelligence)

    # Phase 128 D-08: load HardwareDevice rows for hardware advisory section.
    # Phase 154 D-13/D-14: per-(host, port) latest probe_status="success" row
    # — a failed re-probe never displaces a device's last-known-good state, so
    # the device stays present in the CLI/PDF/DOCX advisory instead of
    # vanishing. Pre-Phase-154 rows (probe_status IS NULL) are excluded until
    # re-scanned (D-06 append-only; no backfill). This is one of four
    # identical projection sites (D-14); see quirk/dashboard/api/routes/scan.py
    # and quirk/merge/scan.py for the dashboard/merge-path twins.
    # Advisory-only — non-fatal; uses advisory path (NOT _build_finding / findings_evaluator).
    hardware_devices: list = []
    try:
        from quirk.db import get_session as _get_session
        # Phase 154 WR-02: shared helper — see quirk/models_util.py for the
        # subquery/join/tie-break-dedupe contract every projection site relies on.
        from quirk.models_util import latest_successful_hardware_devices as _latest_hw_devices

        with _get_session(cfg.output.db_path) as _hw_sess:
            _hw_rows = _latest_hw_devices(_hw_sess)
            if _hw_rows:
                for _d in _hw_rows:
                    _tier = getattr(_d, "remediation_tier", "Tier N/A") or "Tier N/A"
                    # Phase 142 CVE-01/D-03: skip correlation entirely for
                    # unidentified vendors — no cve_* keys are set, so the
                    # renderer emits no CVE cell (call-site gate, D-03/Pitfall 4).
                    _cve_matches = None
                    _cve_confidence = None
                    _cve_attempted = None
                    if _d.vendor and _d.vendor != "Unknown":
                        _cve_firmware = hw_cve.firmware_for_correlation(_d)
                        _cve_result = hw_cve.correlate_device(_d.vendor, _d.model, _cve_firmware)
                        _cve_matches = _cve_result.matches
                        _cve_confidence = _cve_result.confidence
                        _cve_attempted = _cve_result.attempted
                    hardware_devices.append({
                        "vendor":             _d.vendor,
                        "model":              _d.model,
                        "host":               _d.host,
                        "port":               _d.port,
                        "pqc_status":         _d.pqc_status,
                        "remediation_tier":   _tier,
                        "confidence":         _d.confidence,
                        "fingerprint_method": _d.fingerprint_method,
                        "eol_date":           _d.eol_date.isoformat() if _d.eol_date else None,
                        # SNMP-02 / Phase 133: nullable SNMP fingerprint fields
                        "snmp_sysdescr":      getattr(_d, "snmp_sysdescr", None),
                        "snmp_sysname":       getattr(_d, "snmp_sysname", None),
                        "snmp_sysobjectid":   getattr(_d, "snmp_sysobjectid", None),
                        "snmp_vendor":        getattr(_d, "snmp_vendor", None),
                        # SNMPV3-02 / Phase 139: nullable SNMPv3 negotiation fields
                        "snmp_version":       getattr(_d, "snmp_version", None),
                        "snmp_auth_protocol": getattr(_d, "snmp_auth_protocol", None),
                        "snmp_priv_protocol": getattr(_d, "snmp_priv_protocol", None),
                        "bridge_evidence_json": getattr(_d, "bridge_evidence_json", None),
                        "bridge_confirmed_at": getattr(_d, "bridge_confirmed_at", None),
                        # OTICS-06 / Phase 141: nullable Modbus/BACnet fingerprint fields
                        "modbus_vendor":       getattr(_d, "modbus_vendor", None),
                        "modbus_model":        getattr(_d, "modbus_model", None),
                        "modbus_firmware":     getattr(_d, "modbus_firmware", None),
                        "modbus_probe_state":  getattr(_d, "modbus_probe_state", None),
                        "bacnet_vendor":       getattr(_d, "bacnet_vendor", None),
                        "bacnet_model":        getattr(_d, "bacnet_model", None),
                        "bacnet_firmware":     getattr(_d, "bacnet_firmware", None),
                        "bacnet_probe_state":  getattr(_d, "bacnet_probe_state", None),
                        # Phase 142 CVE-01: per-device curated CVE correlation
                        "cve_matches":         _cve_matches,
                        "cve_confidence":      _cve_confidence,
                        "cve_attempted":       _cve_attempted,
                        # Phase 159 HWLC-13/D-159-M: check-in re-probe marker. The column
                        # is nullable with no DDL default, so NULL must read as False —
                        # bool(getattr(...)) is mandatory, never a bare attribute read.
                        "is_partial_scan":     bool(getattr(_d, "is_partial_scan", False)),
                    })
    except Exception:
        import logging as _log
        _log.getLogger(__name__).warning("hardware advisory section skipped (non-fatal)", exc_info=True)
    exec_content.hardware_devices = _confirm_upstream_mitigation(_detect_crypto_bridges(hardware_devices))
    # Phase 142 D-11: snapshot-stale flag for renderers' staleness caveat.
    exec_content.cve_snapshot_stale = hw_cve.is_cve_table_stale()

    # Phase 157 HWLC-18 / D-01: advisory-only forward-looking EOL/tier forecast.
    # Consumes the FINAL exec_content.hardware_devices list (post bridge-detection/
    # mitigation enrichment) so the forecast and the hardware table can never
    # disagree about the device set. No new DB session — build_eol_forecast never
    # reads hardware_drift_events, which is the structural half of D-01's
    # forward-only guarantee. Non-fatal: eol_forecast stays {} on failure.
    eol_forecast: dict = {}
    try:
        from quirk.scanner.hardware_forecast import build_eol_forecast as _build_eol_forecast

        eol_forecast = _build_eol_forecast(exec_content.hardware_devices)
    except Exception:
        import logging as _log
        _log.getLogger(__name__).warning(
            "hardware EOL/tier forecast section skipped (non-fatal)", exc_info=True
        )
    exec_content.eol_forecast = eol_forecast

    # Phase 156 D-11/HWLC-10: hardware lifecycle drift events — read-and-serialize block
    # only; Phase 155 owns drift computation. Scoped to the latest-scan slice (Pitfall 5) —
    # the bounded historical disclosure (D-09/D-10) is a dashboard-only affordance, not
    # reproduced in the report. Advisory-only — non-fatal on read failure.
    hardware_drift_events: list = []
    try:
        from sqlalchemy import func as _func
        from quirk.models import HardwareDevice as _HardwareDevice, HardwareDriftEvent as _HardwareDriftEvent
        from quirk.scanner import hardware_drift as _hardware_drift

        with _get_session(cfg.output.db_path) as _drift_sess:
            # Phase 159 WR-01: scope to successful probes only — see matching
            # rationale in quirk/dashboard/api/routes/hardware_drift.py.
            _latest_ts = (
                _drift_sess.query(_func.max(_HardwareDevice.scanned_at))
                .filter(_HardwareDevice.probe_status == "success")
                .scalar()
            )
            if _latest_ts is not None:
                # Phase 159 WR-04: is_partial_scan is read directly off each
                # HardwareDriftEvent row (set at insert time in
                # reconcile_device_history()), not joined from current device
                # state — a later scan must never flip an older event's badge.
                _drift_lookup = {
                    (_d.host, _d.port): (_d.vendor, _d.model)
                    for _d in _latest_hw_devices(_drift_sess)
                }
                _drift_rows = (
                    _drift_sess.query(_HardwareDriftEvent)
                    .filter(_HardwareDriftEvent.detected_at == _latest_ts)
                    .order_by(
                        _HardwareDriftEvent.host,
                        _HardwareDriftEvent.port,
                        _HardwareDriftEvent.event_type,
                    )
                    .all()
                )
                for _row in _drift_rows:
                    if _row.event_type == "tier_crossing":
                        _raw_direction = _hardware_drift.tier_direction(_row.old_value, _row.new_value)
                        _direction = _raw_direction if _raw_direction in ("improved", "worsened") else "neutral"
                    else:
                        _direction = "neutral"
                    _vendor, _model = _drift_lookup.get((_row.host, _row.port), (None, None))
                    _is_partial = bool(getattr(_row, "is_partial_scan", False))
                    hardware_drift_events.append({
                        "host":         _row.host,
                        "port":         _row.port,
                        "event_type":   _row.event_type,
                        "old_value":    _row.old_value,
                        "new_value":    _row.new_value,
                        "direction":    _direction,
                        "detected_at":  _row.detected_at.isoformat(),
                        "vendor":       _vendor,
                        "model":        _model,
                        "is_partial_scan": _is_partial,
                    })
    except Exception:
        import logging as _log
        _log.getLogger(__name__).warning(
            "hardware lifecycle drift section skipped (non-fatal)", exc_info=True
        )
    exec_content.hardware_drift_events = hardware_drift_events

    # Phase 161 HWLC-19: same list already loaded above feeds exec_content —
    # no second database read.
    exec_content.vendor_pqc_trends = vendor_pqc_trends

    # Phase 181 Plan 05 (SURF-02): the refusal disclosure is derived from the
    # pipeline's already-computed closure_counters — never a second
    # comparability evaluation. A refused scan renders its refusal, never a
    # burndown table, so the loader is only invoked when closure was NOT
    # refused (mutually exclusive payloads).
    _closure_refusal = _closure_refusal_from_counters(closure_counters)
    _burndown = (
        {}
        if _closure_refusal
        else _load_closure_burndown(getattr(cfg.output, "db_path", None), _scan_run_id)
    )
    exec_content.closure_refusal = _closure_refusal
    exec_content.burndown = _burndown

    # Phase 191 Plan 04 (SPKI-02): same value already loaded above by
    # _load_key_reuse feeds exec_content here — no second loader call, no
    # second database read.
    exec_content.key_reuse = _key_reuse

    # Phase 192 Plan 07 (OBS-02): same value already loaded above by
    # load_scan_coverage feeds exec_content here — no second loader call, no
    # second database read.
    exec_content.coverage = _coverage

    # Phase 146 D-08/D-09 (DISC-07): undetermined-host disclosure — one shared computation
    # feeds markdown/HTML/DOCX/terminal summary; no renderer recomputes this.
    _undetermined_count, _undetermined_breakdown = _compute_undetermined_hosts(endpoints)
    exec_content.undetermined_hosts_count = _undetermined_count
    exec_content.undetermined_hosts_breakdown = _undetermined_breakdown
    # Phase 257 SCORE-15 D-13: privilege-fallback disclosure flag, computed from
    # the same endpoints list (F8: never a breakdown key).
    exec_content.liveness_privilege_fallback = _compute_liveness_privilege_fallback(endpoints)

    # 3a) Executive markdown — built here (after score_raw/exec_content) with shared model
    exec_md = build_exec_markdown(
        cfg,
        endpoints,
        findings,
        exec_content=exec_content,
        scan_completed_at=_scan_completed_at,
        coverage=_coverage,
    )
    exec_path = os.path.join(outdir, f"executive-summary-{stamp}.md")
    with open(exec_path, "w", encoding="utf-8") as f:
        f.write(exec_md)

    scorecard_path = os.path.join(outdir, f"scorecard-{stamp}.md")
    with open(scorecard_path, "w", encoding="utf-8") as f:
        f.write(_scorecard_markdown(cfg, score, conf, score.get("drivers", []), roadmap_items))

    roadmap_path = os.path.join(outdir, f"roadmap-{stamp}.md")
    with open(roadmap_path, "w", encoding="utf-8") as f:
        f.write(_roadmap_markdown(roadmap_items, exec_content.projected_score))

    # 3b) Standalone HTML report (D-08) + PDF via Playwright (D-11)
    html_path = os.path.join(outdir, f"report-{stamp}.html")
    render_html_report(
        path=html_path,
        cfg=cfg,
        endpoints=endpoints,
        findings=findings,
        score=score,
        conf=conf,
        roadmap_items=roadmap_items,
        exec_content=exec_content,  # D-03: shared content for narrative/risks/roadmap/subscores
        scan_completed_at=_scan_completed_at,  # SCORE-03 / D-16b
    )

    pdf_path = os.path.join(outdir, f"report-{stamp}.pdf")
    pdf_ok = render_pdf_report(html_path=html_path, pdf_path=pdf_path)
    if not pdf_ok:
        pdf_path = None  # Playwright unavailable — HTML report still written

    # Phase 100 / FMT-03 / D-11: DOCX auto-emit every run; skip gracefully if python-docx absent.
    # CR-02: belt-and-suspenders outer guard — any exception that escapes render_docx_report
    # (e.g. from future changes above the doc.save call) cannot abort CBOM or run-stats flush.
    docx_path = os.path.join(outdir, f"report-{stamp}.docx")
    try:
        docx_ok = render_docx_report(
            path=docx_path,
            cfg=cfg,
            findings=findings,
            exec_content=exec_content,
            scan_completed_at=_scan_completed_at,  # SCORE-03 / D-16b
            # 184.4 WR-01: no rating_cap_reason kwarg — render_docx_report now
            # reads it off exec_content like every other score-derived value.
        )
    except Exception as e:
        import sys as _sys
        print(f"DOCX export failed unexpectedly: {e}", file=_sys.stderr)
        docx_ok = False
    if not docx_ok:
        docx_path = None

    # 4) Ensure reporting timing exists BEFORE writing run-stats file
    if run_stats is not None:
        run_stats.setdefault("timings_sec", {})
        run_stats["timings_sec"].setdefault("reporting", round(time.perf_counter() - report_start, 3))
        # Phase 67 RESUME-02: ensure partial_failures key present even for clean scans
        run_stats.setdefault("partial_failures", [])

    stats_path = None
    if run_stats:
        stats_path = os.path.join(outdir, f"run-stats-{stamp}.json")
        _json_dump(stats_path, run_stats)

    # 5) CBOM artifacts
    # WR-03 (Phase 129): guard against AttributeError if ExecContent was constructed
    # without hardware_devices (e.g. unit tests or future backward-compat paths).
    _hw_for_cbom = getattr(exec_content, "hardware_devices", None) or []
    # Phase 181 SURF-01: _scan_run_id derived once at the top of write_reports
    # (see above) and reused here — never recomputed.
    cbom = build_cbom(
        endpoints,
        hw_devices=_confirm_upstream_mitigation(_detect_crypto_bridges(_hw_for_cbom)),
        remediation_items=_load_remediation_items(
            getattr(cfg.output, "db_path", None), _scan_run_id, closure_counters
        ),
    )
    cbom_json_path, cbom_xml_path = write_cbom_files(
        cbom, outdir, stamp, error_endpoints=error_endpoints
    )

    # Rich scan summary table (D-05)
    _console = Console()

    # Migration waves summary (kept as before, but using rich)
    #
    # BACK-51 / LIFT-04 (Phase 201): the second, independently-derived
    # severity-bucketed migration-wave categorizer that used to live in this
    # module has been deleted outright (no adapter, no deprecated stub).
    # build_phased_roadmap() (roadmap_raw, built above) is now the single
    # categorization system across every surface (CLI, HTML, DOCX, dashboard).
    # This table's second column therefore now counts roadmap ITEMS per
    # NOW/NEXT/LATER phase, not findings per severity bucket — a deliberate
    # semantic change, recorded here rather than left implicit.
    _timeframe_to_phase = {v: k for k, v in _TIMEFRAME_BY_PHASE.items()}
    wave_counts = {"NOW": 0, "NEXT": 0, "LATER": 0}
    for item in roadmap_raw.get("items", []):
        phase = item.get("phase")
        if phase not in wave_counts:
            timeframe = item.get("timeframe")
            phase = timeframe if timeframe in wave_counts else _timeframe_to_phase.get(timeframe)
        if phase in wave_counts:
            wave_counts[phase] += 1
    wave_table = Table(title="Migration Waves", show_header=True, header_style="bold #3b9dff")
    wave_table.add_column("Wave", style="bold cyan")
    wave_table.add_column("Items", justify="right")
    for wave, count in wave_counts.items():
        wave_table.add_row(str(wave), str(count))
    _console.print(wave_table)

    # Scan summary table
    summary_table = Table(title="[bold #3b9dff]QU.I.R.K. Scan Summary[/]", show_header=True, header_style="bold")
    summary_table.add_column("Metric", style="bold cyan", min_width=24)
    summary_table.add_column("Value", justify="right", min_width=16)

    hosts_count = len(
        _unique_hosts(getattr(ep, "host", None) or getattr(ep, "target", "") for ep in (endpoints or []))
    )  # closes cbom-intel-reports/IN-08 (Phase 77 D-14)
    crit_count = sum(1 for f in (findings or []) if str(f.get("severity", "")).upper() == "CRITICAL")
    high_count = sum(1 for f in (findings or []) if str(f.get("severity", "")).upper() == "HIGH")
    medium_count = sum(1 for f in (findings or []) if str(f.get("severity", "")).upper() == "MEDIUM")
    # 188 review CR-01: the "total" key is present with value None for a
    # not-computed score — dict.get's default never fires, and rendering the
    # raw value would print "None/100". Branch on None the same way
    # _scorecard_markdown does.
    total_score = score.get("total")
    total_conf = conf.get("confidence", 0)

    summary_table.add_row("Hosts scanned", str(hosts_count))
    summary_table.add_row("Hosts undetermined", str(exec_content.undetermined_hosts_count))
    summary_table.add_row("CRITICAL findings", f"[red]{crit_count}[/red]" if crit_count else "0")
    summary_table.add_row("HIGH findings", f"[orange1]{high_count}[/orange1]" if high_count else "0")
    summary_table.add_row("MEDIUM findings", f"[yellow]{medium_count}[/yellow]" if medium_count else "0")
    summary_table.add_row(
        "Readiness score",
        "[bold]—[/bold] (not computed)" if total_score is None else f"[bold]{total_score}/100[/bold]",
    )
    # D-09 / D-10 (184.4-06): conditional row, absent when the band was not
    # capped. 184.4 WR-01: read from the shared model rather than the compat
    # `score` dict — this function already uses exec_content for the
    # undetermined-hosts row above, so both come from the same seam.
    _cap_reason_row = exec_content.rating_cap_reason
    if _cap_reason_row:
        summary_table.add_row("Cap reason", _cap_reason_row)
    summary_table.add_row("Confidence", f"{total_conf}/100")
    summary_table.add_row("Platform version", PLATFORM_VERSION)
    # Stale-scanner identification (2026-09-20). A chaos-lab scan once reported
    # 91/100 from a prober image built before the v3 scoring change; the same
    # evidence scores 15/100 under v3. It exited 0 and warned about nothing,
    # and "Platform version" read 5.21.0 in BOTH cases because pyproject.toml
    # had not bumped since the PyPI release -- a released version string names
    # the release, not the code running. These two rows make the score
    # self-identifying: the scoring model is the decisive datum (always
    # knowable, and alone sufficient to have caught that scan), the build SHA
    # the corroborating one.
    summary_table.add_row("Scoring model", f"v{SCORING_VERSION}")
    summary_table.add_row("Scanner build", scanner_build_stamp())
    # Phase 200 Plan 04 / RPT-01: identity rows, each individually conditional —
    # a cfg with no report.branding section emits no rows, matching the
    # executive/scorecard byte-identical contract for this table's text.
    for _label, _value in resolve_identity_pairs(cfg):
        summary_table.add_row(_label, str(_value))
    _console.print(summary_table)

    # Output files list
    output_files = [p for p in [
        findings_path, stats_path, exec_path, tech_path,
        scorecard_path, roadmap_path, intelligence_path,
        cbom_json_path, cbom_xml_path,
        html_path, pdf_path, docx_path,  # Phase 100 / FMT-03: DOCX joins output files
    ] if p]
    _console.print(f"\n[bold #3b9dff]Output files ({len(output_files)}):[/]")
    for p in output_files:
        _console.print(f"  [dim]{p}[/dim]")
