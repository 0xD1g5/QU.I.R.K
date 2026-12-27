"""GET /api/findings/{finding_id}/storyline — Phase 202 / Plan 03 (STORY-01).

Auth-gated (T-202-07), matching the identical router construction
`connectors.py` (Phase 193) already uses. Returns the narrative section of
one finding's storyline, assembled server-side from the existing Phase-99
`ALGO_IMPACT_MAP` / `REMEDIATION_CATALOG` catalogs (D-05) — no fourth
narrative generator, no new catalog content written here or anywhere in the
dashboard layer.

D-06: `FindingItem.id` IS `CryptoEndpoint.id`, reused across every finding
`findings_for_endpoint` derives from that one endpoint row — so `id` alone
would silently return the wrong finding's storyline. `title` is therefore a
REQUIRED query parameter and the (id, title) pair is the real lookup key,
resolved via `finding_by_id_and_title`.

D-07: a finding whose text carries no catalog keyword returns `narrative`,
`quantum_impact`, and `remediation_guidance` all `None` with a 200 — this is
the COMMON case (most TLS finding classes carry no algorithm keyword), not
an error.

Phase 202 / Plan 05 (STORY-02, D-06/D-08/D-09) fills in the six
`theme_*`/`finding_position` fields via the fingerprint join described in
`_theme_attribution_for_finding` below: `canonical_cli_title()` (202-01) ->
`TicketingChannel.compute_fingerprint` -> `RemediationItemFingerprint` rows
-> D-08 tie-break -> `item_progress()` / `lift_context_for_endpoints()`
over the scan `_resolve_scan_endpoints()` resolves (Phase 264 D-13). The join
is READ-ONLY — no row is ever added or persisted here — and degrades to honest
`None` (never a 500) when the fingerprint table is absent or empty.
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from quirk.dashboard.api.deps import get_db
from quirk.dashboard.api.finding_title_bridge import (
    UNBRIDGED_DASHBOARD_TITLES,
    canonical_cli_title,
)
from quirk.dashboard.api.middleware.auth import require_auth
from quirk.dashboard.api.finding_derivation import (
    FINDING_KEY_RE,
    base_finding_key,
    derive_dashboard_finding_items,
    finding_by_id_and_title,
)
from quirk.dashboard.api.routes.scan import (
    _resolve_scan_endpoints,
    lift_context_for_endpoints,
)
from quirk.dashboard.api.schemas import FindingStoryline
from quirk.errors import format_error
from quirk.intelligence.remediation import (
    REMEDIATION_CONSTITUENCY,
    REMEDIATION_KIND_SLUGS,
    item_progress,
)
from quirk.intelligence.remediation_persist import _select_constituent_findings
from quirk.models import RemediationItem, RemediationItemFingerprint
from quirk.reports.content_model import ALGO_IMPACT_MAP, REMEDIATION_CATALOG, _classify_finding
from quirk.ticketing.base import TicketingChannel

# D-08: the severity catch-all slug — never preferred over a specific
# title-based theme when both match the same finding (see
# _theme_attribution_for_finding). D-09 governs the opposite case: when this
# IS the finding's only matching slug, it is the finding's real theme and it
# renders.
_CATCHALL_SLUG = "high-impact-findings"

# slug -> display title, the reverse of REMEDIATION_KIND_SLUGS (interfaces
# item 5: "Do NOT synthesize a title from the slug"). Built once at import
# time from the single source of truth in quirk/intelligence/remediation.py.
_TITLE_FOR_SLUG: Dict[str, str] = {slug: title for title, slug in REMEDIATION_KIND_SLUGS.items()}

logger = logging.getLogger(__name__)

router = APIRouter(dependencies=[Depends(require_auth)])

# T-202-08: fixed detail strings only. Never the exception's own message,
# never the submitted title, never a filesystem path — the connectors.py:38-44
# (T-193-15) precedent this whole pattern is copied from.
_DETAIL_NO_SUCH_ENDPOINT = "Finding not found"
_DETAIL_NO_SUCH_TITLE = "Finding not found for the given title"
_DETAIL_INTERNAL_ERROR = "Storyline lookup failed"
# 272 A-03: the by-key route validates the key by hand and never echoes it.
_DETAIL_INVALID_KEY = "Invalid finding key"


def _theme_lift_for_scan(db: Session, ep: Any, slug: str, scan_id: Optional[str]) -> Optional[int]:
    """Phase 264 D-13: the roadmap's lift for `slug` in the selected scan.

    The scan is resolved exactly as the roadmap resolves it
    (`_resolve_scan_endpoints`; latest when `scan_id` is None) and scored with
    `lift_context_for_endpoints`, so the drawer and the roadmap agree for
    keyed, legacy (NULL `scan_run_id`) and sensor rows. Unsegmented, like the
    roadmap's lift (the Findings page filters segments client-side).

    Returns None (A2, honest absence) when the scan cannot be resolved (a
    stale or malformed `scan_id`, or no rows), or when the finding's own row
    is not in the resolved set: the drawer never shows another session's
    lift. The `scan_id` value is never logged or echoed (T-202-09).
    """
    try:
        endpoints, _latest_ts, coverage_run_id = _resolve_scan_endpoints(db, scan_id)
    except HTTPException:
        logger.debug("Storyline lift: selected scan did not resolve (lift omitted)")
        return None
    except Exception:
        logger.warning("Storyline lift: scan resolution failed (lift omitted)")
        return None
    if ep.id not in {row.id for row in endpoints}:
        return None
    return lift_context_for_endpoints(db, endpoints, coverage_run_id).get(slug)


def _theme_attribution_for_finding(
    db: Session, ep: Any, finding: Any, scan_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Legacy wrapper: the theme join for one (endpoint row, finding) pair.

    Passes the row's own host/port/scan_run_id and the 264 lift rule
    (`_theme_lift_for_scan`: None when the row is not in the resolved set).
    """
    return _theme_attribution(
        db,
        host=ep.host,
        port=ep.port,
        title=finding.title,
        severity=finding.severity,
        category=finding.category,
        run_id=ep.scan_run_id,
        lift_for_slug=lambda slug: _theme_lift_for_scan(db, ep, slug, scan_id),
        log_id=ep.id if ep is not None else None,
    )


def _no_theme_claims(
    db: Session, run_id: Optional[str], title: str, severity: Any, category: Any,
) -> bool:
    """Whether it is TRUE that no theme claims a finding with no stored link.

    Phase 275. True when the finding's type maps to no theme, or when this
    scan's stored roadmap raised none of the themes it maps to. False when a
    link should exist but does not: the scan stored no roadmap (a legacy scan, a
    sensor push, a failed snapshot write), or stored the theme without this
    finding (a scan stored under an older title). The type rule is the snapshot
    writer's own selector, never a copy of it.
    """
    finding = {"title": title, "severity": severity, "category": category}
    themes = {
        slug
        for slug, (kind, titles) in REMEDIATION_CONSTITUENCY.items()
        if _select_constituent_findings(kind, titles, [finding])
    }
    if not themes:
        return True
    raised = {
        slug
        for (slug,) in db.query(RemediationItem.slug).filter(
            RemediationItem.scan_run_id == run_id
        )
    }
    return bool(raised) and not raised & themes


def _theme_attribution(
    db: Session,
    *,
    host: Any,
    port: Any,
    title: str,
    severity: Any,
    category: Any,
    run_id: Optional[str],
    lift_for_slug: Callable[[str], Optional[int]],
    log_id: Any = None,
) -> Dict[str, Any]:
    """The D-08/D-09 theme join, per <interfaces> in 202-05-PLAN.md.

    Read-only. Returns a dict of the seven theme_*/finding_position fields.
    The six value fields are `None` on any absence branch (A1: no CLI title,
    no fingerprint match, or no theme; A2: no modelable lift; A3:
    item_progress total is 0) or on ANY internal failure (missing/empty
    `remediation_item_fingerprints` table, including a pre-Phase-179 DB
    raising `OperationalError: no such table`). The seventh,
    `theme_status` (Phase 269 D-08), is never `None`: it is `themed`,
    `no_theme`, or `undeterminable`. `no_theme` means no theme claims the
    finding in this scan; a link that should be stored but is not reads
    `undeterminable` (`_no_theme_claims`; Phase 275, amending 269 D-08). The whole block is wrapped
    in the same advisory try/except posture `_derive_roadmap` uses, so a
    fingerprint-join failure never turns a 200 into a 500 and never blanks
    the narrative section assembled independently by the caller.

    `finding_position` is ALWAYS None (UI-SPEC Assumption A4): `ORDER BY
    finding_fingerprint` is a real, deterministic, re-scan-stable ordering,
    but a hash-lexicographic "1 of 8" tells an operator nothing about
    sequence, severity, or priority and invites reading a meaningless
    ordinal as a rank. The blocker is semantic meaninglessness, not
    technical impossibility — nothing is computed here and then discarded;
    computing it and shipping it as null would still be it "wiring up the
    value" the UI-SPEC deliberately declined. What would change this
    decision: the constituent rows gaining a genuine severity, priority, or
    first-seen ordering key.
    """
    result: Dict[str, Any] = {
        "theme_slug": None,
        "theme_title": None,
        "theme_score_lift": None,
        "theme_finding_count": None,
        "theme_closed_count": None,
        "finding_position": None,  # UI-SPEC A4 — see docstring; never computed, always null.
        # Phase 269 / D-08: undeterminable until a branch below proves otherwise.
        "theme_status": "undeterminable",
    }

    try:
        if title in UNBRIDGED_DASHBOARD_TITLES:
            return result  # A1 — declared to have no report counterpart.
        # Phase 275: None from the bridge means "nothing to translate", as in
        # finding_derivation, trends and evidence. The stored rows hash the
        # report's title, so a title with no counterpart simply matches nothing.
        cli_title = canonical_cli_title(title) or title

        fingerprint = TicketingChannel.compute_fingerprint(
            {"host": host, "port": port, "title": cli_title}
        )

        rows = (
            db.query(RemediationItemFingerprint)
            .filter(
                RemediationItemFingerprint.scan_run_id == run_id,
                RemediationItemFingerprint.finding_fingerprint == fingerprint,
            )
            .all()
        )
        slugs = sorted({row.slug for row in rows if row.slug})

        if not slugs:
            if _no_theme_claims(db, run_id, cli_title, severity, category):
                result["theme_status"] = "no_theme"
            return result  # A1 — no theme (e.g. untrusted CA), or none stored.

        if len(slugs) == 1:
            slug = slugs[0]
            # D-09: whether or not it is the catch-all, a SINGLE matching
            # slug is this finding's real theme and it renders. The
            # catch-all-only branch (undersized-RSA class) is exactly this
            # path with slug == _CATCHALL_SLUG.
        else:
            # D-08: 2+ slugs — drop the severity catch-all, keep the
            # specific theme(s). SQLite row order is not a stable API
            # contract, so the remaining set is sorted before selection.
            specific = [s for s in slugs if s != _CATCHALL_SLUG]
            if not specific:
                # All matched slugs were the catch-all (not possible given
                # set semantics above, but fenced for completeness).
                slug = _CATCHALL_SLUG
            elif len(specific) == 1:
                slug = specific[0]
            else:
                # Not observed in live data (28/28 multi-theme cases pair
                # the catch-all with exactly one specific slug) — pick
                # deterministically and log loudly, per <interfaces> item 4.
                slug = specific[0]
                logger.warning(
                    "Finding fingerprint %s matched multiple SPECIFIC slugs %s "
                    "(deterministically chose %r) — D-08's tie-break assumes "
                    "at most one specific slug per fingerprint; this is the "
                    "documented trigger to revisit D-08.",
                    fingerprint,
                    specific,
                    slug,
                )

        result["theme_slug"] = slug
        result["theme_status"] = "themed"
        result["theme_title"] = _TITLE_FOR_SLUG.get(slug)

        closed_count, total_count = item_progress(db, scan_run_id=run_id, slug=slug)
        if total_count > 0:
            # Never write 0 for a genuinely-zero total (A3's territory) —
            # `0 of 0` / `1 of 0` / `1 of null` are all UI-SPEC-forbidden.
            result["theme_finding_count"] = total_count
            result["theme_closed_count"] = closed_count

        result["theme_score_lift"] = lift_for_slug(slug)

        return result
    except Exception:
        logger.exception(
            "Theme attribution join failed for finding_id=%s (advisory-only, "
            "degrading to honest absence)",
            log_id,
        )
        return {
            "theme_slug": None,
            "theme_title": None,
            "theme_score_lift": None,
            "theme_finding_count": None,
            "theme_closed_count": None,
            "finding_position": None,
            "theme_status": "undeterminable",
        }


def _narrative_fields(finding: Any) -> Dict[str, Optional[str]]:
    """Catalog-sourced narrative, quantum impact and remediation for one finding.

    Shared by the legacy (id, title) route and the by-key route (272 D-07).
    """
    narrative: Optional[str] = None
    quantum_impact: Optional[str] = None
    remediation_guidance: Optional[str] = None

    # _classify_finding reads severity/title/description/category/
    # check_id (quirk/reports/content_model.py:690-710). FindingItem has
    # no `category` or `check_id` counterpart, so only the three fields
    # it actually carries are supplied.
    classify_input: Dict[str, Any] = {
        "severity": finding.severity,
        "title": finding.title,
        "description": finding.description or "",
    }
    crypto_class = _classify_finding(classify_input)

    if crypto_class is not None:
        # ALGO_IMPACT_MAP[key] is a 3-tuple:
        # (risk_label, impact_sentence, quantum_risk_sentence)
        # (quirk/reports/content_model.py:230-232).
        #
        # narrative: composed the same way the executive report composes
        # risk_label + impact_sentence — mirrors the markdown join at
        # quirk/reports/executive.py:432
        # (f"- **{risk.risk_label}** — {risk.impact_sentence}"), minus
        # the markdown emphasis since this is a plain-text API field.
        #
        # quantum_impact: index [2] verbatim — the same composition
        # findings_evaluator._build_finding uses for its own
        # `quantum_risk` field (quirk/engine/findings_evaluator.py:122-125).
        #
        # remediation_guidance: REMEDIATION_CATALOG[key] verbatim — the
        # same composition findings_evaluator._build_finding uses for its
        # own `recommendation` field when a catalog entry exists
        # (quirk/engine/findings_evaluator.py:115-116). No fallback
        # boilerplate (NIST_IR_8547_DEPRECATION) is appended here: that
        # branch only fires in _build_finding when there is NO catalog
        # match, which is exactly the case this route leaves as honest
        # `None` per D-07 rather than authoring new text.
        if crypto_class in ALGO_IMPACT_MAP:
            risk_label, impact_sentence, quantum_risk_sentence = ALGO_IMPACT_MAP[crypto_class]
            narrative = f"{risk_label} — {impact_sentence}"
            quantum_impact = quantum_risk_sentence
        if crypto_class in REMEDIATION_CATALOG:
            remediation_guidance = REMEDIATION_CATALOG[crypto_class]
    return {
        "narrative": narrative,
        "quantum_impact": quantum_impact,
        "remediation_guidance": remediation_guidance,
    }


@router.get(
    "/findings/{finding_id}/storyline",
    response_model=FindingStoryline,
)
def get_finding_storyline(
    finding_id: int,
    title: str = Query(..., min_length=1, max_length=512),
    scan_id: Optional[str] = Query(
        default=None,
        max_length=64,
        description="scan_id of the selected scan; omit for latest",
    ),
    db: Session = Depends(get_db),
) -> FindingStoryline:
    """Return one finding's catalog-sourced storyline, keyed by (id, title).

    FastAPI's own `int` path coercion yields 422 on a non-numeric
    `finding_id`; the required `Query(...)` yields 422 on an omitted
    `title`. Neither is hand-validated here — no custom validator that
    would risk echoing the value back into an error message.

    Phase 264 D-13: optional `scan_id` (max 64 chars, 422 beyond) is the
    scan the dashboard has selected, the same value the roadmap request
    sends. The theme lift is computed over that scan's resolved endpoint
    set; an unresolvable or stale `scan_id` gives a None lift with a 200.

    Phase 272 D-08: the response carries `finding_key`, the BASE key
    (`base_finding_key`, no `-N` suffix). It needs no scan derivation, so for
    a finding that collided with another in the scan's list it may differ from
    the list's key by that suffix. Use the by-key route for exact resolution.
    """
    try:
        ep, finding = finding_by_id_and_title(db, finding_id, title)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 — deliberate catch-all, see T-202-08
        logger.exception("Storyline lookup failed for finding_id=%s", finding_id)
        raise HTTPException(status_code=500, detail=_DETAIL_INTERNAL_ERROR) from exc

    if ep is None:
        # No such CryptoEndpoint.id at all.
        raise HTTPException(status_code=404, detail=_DETAIL_NO_SUCH_ENDPOINT)
    if finding is None:
        # Endpoint exists, but no finding on it matches the given title —
        # a DIFFERENT fixed detail, distinguishable in logs/tests, still
        # containing neither the submitted title nor a path (T-202-09).
        raise HTTPException(status_code=404, detail=_DETAIL_NO_SUCH_TITLE)

    try:
        narrative_fields = _narrative_fields(finding)

        # 202-05 (STORY-02, D-06/D-08/D-09): the theme-attribution join is
        # independent of the narrative assembly above — its own advisory
        # try/except means a fingerprint-join failure degrades ONLY the six
        # theme_*/finding_position fields to None, never the narrative
        # fields already computed (UI-SPEC S6: the two data paths must not
        # take each other down).
        theme_fields = _theme_attribution_for_finding(db, ep, finding, scan_id)

        return FindingStoryline(
            finding_id=finding_id,
            finding_key=base_finding_key(
                ep.host, ep.port, finding.title, getattr(finding, "instance", None)
            ),
            **narrative_fields,
            **theme_fields,
        )
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 — deliberate catch-all, see T-202-08
        logger.exception("Storyline narrative assembly failed for finding_id=%s", finding_id)
        raise HTTPException(status_code=500, detail=_DETAIL_INTERNAL_ERROR) from exc


@router.get(
    "/findings/by-key/{finding_key}/storyline",
    response_model=FindingStoryline,
)
def get_finding_storyline_by_key(
    finding_key: str,
    scan_id: Optional[str] = Query(
        default=None,
        max_length=64,
        description="scan_id of the selected scan; omit for latest",
    ),
    segment: Optional[str] = Query(
        default=None,
        min_length=1,
        description="Filter by segment label, as /api/scan/latest; omit for all",
    ),
    db: Session = Depends(get_db),
) -> FindingStoryline:
    """Phase 272 D-07: one finding's storyline, resolved by `finding_key`.

    The scan is resolved with `_resolve_scan_endpoints` and the segment filter
    is applied exactly as `/api/scan/latest` applies it, then the same
    `derive_dashboard_finding_items` recipe runs and the item whose
    `finding_key` matches is returned. So a finding with no row id (identity,
    container) and the email, broker, code-signing and bearer findings open
    like any TLS finding.

    Resolution is within ONE derived list: a segment-filtered derivation can
    suffix a collided key differently from the unfiltered one (Pitfall 1). The
    dashboard sends no segment (D-09). No caching (D-10).

    The key is untrusted path input: it is a plain `str`, validated by hand
    against `FINDING_KEY_RE` (A-03) so a malformed value gets a fixed 422 that
    never echoes it, and it is only ever compared in Python, never put in SQL.
    The theme join hashes the canonical CLI title through
    `TicketingChannel.compute_fingerprint` (never the key) and takes its lift
    from the UNFILTERED resolved endpoints (A-08).
    """
    if not FINDING_KEY_RE.fullmatch(finding_key):
        raise HTTPException(status_code=422, detail=_DETAIL_INVALID_KEY)

    # Resolver errors (400 bad scan_id, 404 no such scan) propagate as-is.
    all_eps, _latest_ts, coverage_run_id = _resolve_scan_endpoints(db, scan_id)
    endpoints = all_eps
    if segment is not None:
        endpoints = [ep for ep in endpoints if ep.segment == segment]
        if not endpoints:
            raise HTTPException(status_code=404, detail=format_error("DASHBOARD-006"))

    try:
        match = None
        for item in derive_dashboard_finding_items(endpoints):
            if item.finding_key == finding_key:
                match = item
                break
        if match is None:
            raise HTTPException(status_code=404, detail=_DETAIL_NO_SUCH_ENDPOINT)

        lift_cache: Dict[str, Dict[str, Any]] = {}

        def _lift(slug: str) -> Optional[int]:
            if "ctx" not in lift_cache:
                lift_cache["ctx"] = lift_context_for_endpoints(db, all_eps, coverage_run_id)
            return lift_cache["ctx"].get(slug)

        theme_fields = _theme_attribution(
            db,
            host=match.host,
            port=match.port,
            title=match.title,
            severity=match.severity,
            category=match.category,
            run_id=coverage_run_id,
            lift_for_slug=_lift,
            log_id=match.id,
        )
        return FindingStoryline(
            finding_id=match.id,
            finding_key=match.finding_key,
            **_narrative_fields(match),
            **theme_fields,
        )
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 — deliberate catch-all, see T-202-08
        # Constant message: never the key, scan_id or title (A-03).
        logger.exception("Storyline by-key lookup failed")
        raise HTTPException(status_code=500, detail=_DETAIL_INTERNAL_ERROR) from exc
