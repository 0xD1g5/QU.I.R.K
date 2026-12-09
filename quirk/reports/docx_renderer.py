"""python-docx DOCX report renderer for QU.I.R.K. (Phase 100, FMT-03 / D-09..D-12).

Derives from the shared ExecContent + findings content model (D-10) — NOT an
HTML-to-DOCX conversion and NOT a parallel hand-built document.

python-docx is an optional extra ([docx]); when absent the function prints a
stderr advisory and returns False — mirrors the Playwright graceful-skip pattern
from render_pdf_report in html_renderer.py.

D-11: render_docx_report is called from write_reports on every report run.
D-12: structural fidelity (cover / exec / findings / roadmap / score sections,
       Word Heading 1/2 styles, native tables, editable default styles) and a
       clearly-marked logo placeholder paragraph for consultant editing.
"""
import logging
import os
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from quirk.scanner import hw_cve  # Phase 142 CVE-01: staleness caveat metadata
from quirk.reports.content_model import NOT_COMPUTED_STATEMENT, effective_score_divisor  # Phase 188 SCORE-06 / 188-03
from quirk.reports.content_model import rollup_computed_score  # 2026-09-14: capped rollup must still divide correctly
from quirk.reports.content_model import LIVENESS_PRIVILEGE_FALLBACK_LINE  # Phase 257 SCORE-15 D-13
from quirk.reports.content_model import format_rollup_sum  # Phase 257 SCORE-24 prep
# Phase 200 / RPT-01: shared logo size cap (T-200-10) — reused, not re-defined.
# Not a docx import, safe at module level.
from quirk.reports.html_renderer import _MAX_LOGO_BYTES

logger = logging.getLogger(__name__)

# Phase 222 / BRAND-05 D-13: packaged Ink brand PNG for the end-of-document colophon.
_COLOPHON_PNG = os.path.join(os.path.dirname(__file__), "assets", "quirk-logo.png")


# ---------------------------------------------------------------------------
# SNMP badge label map — mirrors html_renderer.py verbatim (UI-SPEC Copywriting
# Contract, Phase 139 SNMPV3-02). No report-only synonyms across surfaces.
# ---------------------------------------------------------------------------

_SNMP_LABEL_MAP = {
    "v3 auth+priv": "v3 auth+priv",
    "v3 authNoPriv": "v3 authNoPriv",
    "v3 noAuthNoPriv": "v3 noAuthNoPriv",
    "v2c": "v2c",
    "v3-failed-fell-back": "v3 failed → v2c",
    "none": "No SNMP",
    "v3-protocol-mismatch": "v3-protocol-mismatch",
}


def _snmp_badge_label(d: Dict[str, Any]) -> str:
    """Map the projected snmp_version field to the verbatim UI-SPEC label.

    Returns "—" (em dash) when snmp_version is absent/null (SNMP never
    attempted for this device), reserving "No SNMP" for attempted-no-response.
    """
    raw = d.get("snmp_version")
    if not raw:
        return "—"
    return _SNMP_LABEL_MAP.get(raw, str(raw))


# ---------------------------------------------------------------------------
# Bridge status badge label map — independent copy mirroring html_renderer.py
# verbatim (UI-SPEC Copywriting Contract, Phase 140 BRIDGE-03). Renderers keep
# independent copies by established convention (see _snmp_badge_label above).
# ---------------------------------------------------------------------------

_BRIDGE_LABEL_MAP = {
    "upstream_mitigated": "SNMP-confirmed",
    "partial_only": "Partial (assumed)",
}

# DOCX cell-shading fill colors (hex, no '#') matching the UI-SPEC hsl() hues:
# amber = hsl(38 92% 50%), blue = hsl(213 94% 68%). NEVER green for confirmed.
_BRIDGE_SHADING = {
    "upstream_mitigated": "60A5FA",  # blue
    "partial_only": "F59E0B",  # amber
}

_BRIDGE_CAVEAT = (
    "Based on SNMP-derived network-path evidence; not independently confirmed"
    " by traffic inspection."
)

# Phase 142 CVE-01/D-13/D-15 — curated firmware CVE advisory caveat.
_CVE_CAVEAT = (
    "CVE correlation is advisory — not a severity finding or score input."
    " Verify each CVE at https://nvd.nist.gov/vuln/detail/<id> before acting on it."
)

_CVE_STALENESS_CAVEAT = (
    "CVE snapshot last verified {last_verified} — may be outdated (re-verified"
    " every {threshold} days)."
)


# ---------------------------------------------------------------------------
# Phase 156 D-11/D-13/HWLC-10/HWLC-11: "Recent Lifecycle Changes" drift section.
# _DRIFT_ADVISORY_CAPTION and the label maps below duplicate the HTML renderer's
# verbatim strings — the SNMP/Modbus/BACnet label maps above are already
# duplicated verbatim across html_renderer.py and docx_renderer.py per this
# repo's documented per-renderer-helper precedent; this follows the same shape.
# ---------------------------------------------------------------------------

_DRIFT_ADVISORY_CAPTION = (
    "Advisory — hardware lifecycle changes do not affect the readiness score."
)

# Phase 159 HWLC-13/D-159-M/D-159-Q: locked banner copy, mirrored from
# html_renderer.py's PARTIAL_SCAN_BANNER per this file's documented deliberate-
# duplication convention (see the module-level comment above). Always-visible —
# a plain paragraph, never collapsible.
_PARTIAL_SCAN_BANNER = "Partial re-probe — check-in scan; not a full assessment."

_DRIFT_EVENT_TYPE_LABELS = {
    "tier_crossing": "Tier crossing",
    "upstream_mitigated_change": "Bridge mitigation change",
    "cve_delta": "CVE correlation change",
    "eol_state_change": "EOL/EOS state change",
}

# ---------------------------------------------------------------------------
# Phase 161 HWLC-19: "Vendor PQC Status Trends" section. Caption is byte-
# identical to html_renderer.VENDOR_TREND_ADVISORY_CAPTION and to
# technical.py's constant — kept as a per-renderer duplicate per the
# convention documented above, with a parity test that fails loudly on drift.
# ---------------------------------------------------------------------------

_VENDOR_TREND_ADVISORY_CAPTION = (
    "Advisory — vendor PQC status trends do not affect the readiness score."
)

_VENDOR_TREND_EVENT_TYPE_LABELS = {
    "pqc_status_change": "PQC status change",
}

# ---------------------------------------------------------------------------
# Phase 181 SURF-02: "Remediation Burndown" subsection. Caption is byte-
# identical to html_renderer.BURNDOWN_ADVISORY_CAPTION and to technical.py's
# BURNDOWN_ADVISORY_CAPTION — kept as a per-renderer duplicate per the
# convention documented above, with a parity test that fails loudly on
# drift (test_advisory_caption_is_identical_across_all_three_surfaces).
# ---------------------------------------------------------------------------

_BURNDOWN_ADVISORY_CAPTION = (
    "Advisory - remediation burndown does not affect the readiness score."
)

# D-35/D-36: fixed bucket iteration order so unmapped is always rendered,
# never omitted.
_BURNDOWN_BUCKET_ORDER = ("key_establishment", "digital_signature", "unmapped")

# ---------------------------------------------------------------------------
# Phase 191 Plan 05 (SPKI-02 / D-01): "Key Reuse" subsection. Caption is byte-
# identical to html_renderer.KEY_REUSE_ADVISORY_CAPTION and to technical.py's
# KEY_REUSE_ADVISORY_CAPTION — kept as a per-renderer duplicate per the
# convention documented above, with a parity test that fails loudly on drift
# (tests/test_key_reuse_render_parity.py).
# ---------------------------------------------------------------------------

KEY_REUSE_ADVISORY_CAPTION = "Advisory - key reuse does not affect the readiness score."

# ---------------------------------------------------------------------------
# Phase 157 D-04/D-05/HWLC-18: forward-looking EOL/tier forecast subsection,
# a sibling of the drift section above, one heading level down (level 3 vs the
# drift section's level 2). Guarded independently of hardware_drift_events so
# it still renders on a run with EOL data but zero drift events.
# ---------------------------------------------------------------------------

_FORECAST_ADVISORY_CAPTION = "Advisory only — not included in the readiness score."

_FORECAST_STALE_CAVEAT = (
    "The curated EOL/EOS catalog (last verified {last_verified}) has not been"
    " re-verified within its review cadence; treat this projection accordingly."
)

_DRIFT_DIRECTION_LABELS = {
    "improved": "Improved",
    "worsened": "Worsened",
    "neutral": "Changed",
}


def _bridge_badge_label(d: Dict[str, Any]) -> str:
    """Map the projected bridge_status field to the verbatim UI-SPEC label.

    Returns "—" (em dash) when bridge_status is absent/null (device is not
    part of a detected bridge pair). Never surfaces the raw enum string.
    """
    raw = d.get("bridge_status")
    if not raw:
        return "—"
    return _BRIDGE_LABEL_MAP.get(raw, "—")


# ---------------------------------------------------------------------------
# Modbus/BACnet probe-state badge label map — Phase 141 OTICS-05. Independent
# copy mirroring html_renderer.py verbatim (UI-SPEC Copywriting Contract),
# by the same established per-renderer-copy convention as SNMP/bridge above.
# ---------------------------------------------------------------------------

# Phase 253 D-03: every one-strike abort state. Modbus records
# "aborted_error_response" for an exception PDU as well as
# "aborted_anomalous_response"; both render "Probe aborted" and both trigger
# the abort caveat. One set feeds the label map and the caveat condition.
_ABORTED_PROBE_STATES: frozenset[str] = frozenset(
    {"aborted_anomalous_response", "aborted_error_response"}
)

_PROBE_STATE_LABEL_MAP = {
    "no_response": "No response",
    "no_match": "No match",
    **{state: "Probe aborted" for state in sorted(_ABORTED_PROBE_STATES)},
}

# Phase 253 A-05: widened from the Phase 141 UI-SPEC copy ("anomalous
# response" only) so it also covers a Modbus error response.
_OTICS_ABORT_CAVEAT = (
    "Modbus/BACnet probe aborted — error or anomalous response. The device"
    " returned an error response or a malformed frame, reset the connection,"
    " or timed out; QU.I.R.K. stopped probing this host after one request per"
    " its one-strike safety policy. Worth a closer manual look."
)

# Phase 253 D-01: CVE cell text after a lookup that matched nothing.
_CVE_NO_MATCH_TEXT = "no CVE match in curated catalog"
# 259 review WR-05: the version could not be compared with any entry.
_CVE_NOT_COMPARED_TEXT = "version not compared with curated catalog"


def _probe_state_label(raw: Any, identified_label: str) -> str:
    """Map a raw modbus_probe_state/bacnet_probe_state value to its UI-SPEC label.

    Returns "—" (em dash) when the probe was never attempted for this device
    (null/absent).
    """
    if not raw:
        return "—"
    if raw == "identified":
        return identified_label
    return _PROBE_STATE_LABEL_MAP.get(raw, str(raw))


def _modbus_badge_label(d: Dict[str, Any]) -> str:
    return _probe_state_label(d.get("modbus_probe_state"), "Modbus")


def _bacnet_badge_label(d: Dict[str, Any]) -> str:
    return _probe_state_label(d.get("bacnet_probe_state"), "BACnet")


def _set_cell_shading(cell, hex_color: str) -> None:
    """Best-effort DOCX cell background shading via raw oxml.

    python-docx has no native cell-shading API; mirrors the graceful,
    never-crash contract used by _set_table_style/_set_col_widths above —
    any failure leaves the default (unshaded) cell background in place.
    """
    try:
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        shd = OxmlElement("w:shd")
        shd.set(qn("w:fill"), hex_color)
        cell._tc.get_or_add_tcPr().append(shd)
    except Exception:
        logger.warning(
            "Failed to apply cell shading — using default cell background.",
            exc_info=True,
        )


# ---------------------------------------------------------------------------
# Subscore label order — mirrors writer.py / html_renderer.py
# ---------------------------------------------------------------------------

_SUBSCORE_LABELS = [
    ("hygiene",         "Hygiene"),
    ("modern_tls",      "Modern TLS"),
    ("identity_trust",  "Identity"),
    ("agility_signals", "Agility"),
    ("data_at_rest",    "Data at Rest"),
    ("data_in_motion",  "Data in Motion"),
]


def _set_table_style(tbl, style_name: str = "Table Grid") -> None:
    """Assign a named style to a python-docx table, ignoring unknown-style errors.

    Research note A3: 'Table Grid' is a standard Word style but may be absent in
    some minimal document contexts. On any style-assignment error, leave the
    default table style in place — never crash on a missing style.
    """
    try:
        tbl.style = style_name
    except Exception:
        logger.warning(
            "Failed to apply table style %r — using default table style.",
            style_name,
            exc_info=True,
        )


def _set_col_widths(tbl, inches_list) -> None:
    """Pin explicit column widths (inches) so short headers like "Severity" / "Port"
    are not squeezed by long text columns and broken mid-word (FMT-02 — no truncation).

    python-docx requires width to be set on every cell in a column and autofit
    disabled for the widths to hold across Word and Google Docs. Best-effort:
    any failure (missing docx.shared, etc.) leaves the default sizing in place
    and never crashes the render (D-11 graceful contract).
    """
    try:
        from docx.shared import Inches
        tbl.autofit = False
        tbl.allow_autofit = False
        for row in tbl.rows:
            for idx, w in enumerate(inches_list):
                if idx < len(row.cells):
                    row.cells[idx].width = Inches(w)
    except Exception:
        logger.warning(
            "Failed to set column widths on table — using default sizing.",
            exc_info=True,
        )


def render_docx_report(
    path: str,
    cfg: Any,
    findings: List[dict],
    exec_content: "Any | None" = None,
    *,
    scan_completed_at: "datetime | None" = None,
) -> bool:
    """Write a structural Word DOCX report to *path*.

    Returns True on success, False if python-docx is not installed.

    Parameters
    ----------
    path : str
        Destination file path (e.g. /output/report-20260524-120000.docx).
    cfg : Any
        Config object with cfg.assessment.{name, report_owner, data_classification}.
    findings : list[dict]
        Finding dicts (keys: severity, title, host, port, description,
        recommendation, quantum_risk).
    exec_content : ExecContent | None
        Shared content model built by build_exec_content(). When None, falls back
        to empty narrative/roadmap/score sections (D-10 single pipeline).
    scan_completed_at : datetime | None
        SCORE-03 / D-16b (Phase 184.3): naive-UTC scan instant (CryptoEndpoint.
        scanned_at, derived once in writer.py). `render_docx_report` receives no
        `endpoints`, so this is the ONLY way the scan instant reaches the DOCX
        path — it cannot be derived locally. Rendered in the cover metadata
        paragraph via the shared `format_scan_completed_at` helper, which never
        falls back to `generated_at`.

    Notes
    -----
    D-09/D-10 (Phase 184.4): the structured cap-reason sentence is read from
    `exec_content.rating_cap_reason`. It used to arrive as its own
    `rating_cap_reason` keyword parameter threaded from writer.py's compat
    dict; 184.4 WR-01 removed that parameter because `ExecContent` now carries
    the field, making this function consistent with how it already sources
    score_total/score_band/subscores. Unlike `scan_completed_at` — which
    genuinely has no other route into this function — the cap reason always
    had one. `None`/absent means the band was not capped and nothing renders.
    """
    # T-100-DEP: lazy import — MUST stay inside the function body.
    # Never import docx at module level (optional-extra import trap).
    try:
        from docx import Document
    except ImportError:
        print(
            "DOCX export skipped: python-docx is not installed. "
            "Install with: pip install 'quirk-scanner[docx]'",
            file=sys.stderr,
        )
        return False

    # ---------------------------------------------------------------------------
    # D-10: route content through exec_content when present; fall back gracefully.
    # ---------------------------------------------------------------------------
    if exec_content is not None:
        narrative_lead = exec_content.narrative_lead
        narrative_drivers = exec_content.narrative_drivers or []
        top_risks = exec_content.top_risks or []
        roadmap_now = [r for r in exec_content.roadmap_items if r.phase == "NOW"]
        roadmap_next = [r for r in exec_content.roadmap_items if r.phase == "NEXT"]
        roadmap_later = [r for r in exec_content.roadmap_items if r.phase == "LATER"]
        subscores = exec_content.subscores or {}
        score_total = getattr(exec_content, "score_total", 0)
        raw_sum = getattr(exec_content, "raw_sum", 0)
    else:
        narrative_lead = None
        narrative_drivers = []
        top_risks = []
        roadmap_now = roadmap_next = roadmap_later = []
        subscores = {}
        score_total = 0
        raw_sum = 0

    # Phase 128 D-10: hardware advisory devices list — advisory-only, not scored
    hardware_devices = getattr(exec_content, "hardware_devices", []) if exec_content else []

    # Phase 146 D-08/D-09 (DISC-07): undetermined-host disclosure — same shared field
    # read by markdown/HTML; DOCX never recomputes it.
    undetermined_hosts_count = (
        getattr(exec_content, "undetermined_hosts_count", 0) if exec_content else 0
    )
    undetermined_hosts_breakdown = (
        getattr(exec_content, "undetermined_hosts_breakdown", {}) if exec_content else {}
    )
    # Phase 257 SCORE-15 D-13: privilege-fallback disclosure flag (shared field).
    liveness_privilege_fallback = (
        bool(getattr(exec_content, "liveness_privilege_fallback", False)) if exec_content else False
    )

    # ---------------------------------------------------------------------------
    # cfg access — double-getattr pattern (mirrors html_renderer.py lines 236-238)
    # ---------------------------------------------------------------------------
    org_name = getattr(getattr(cfg, "assessment", None), "name", "Unknown")
    report_owner = getattr(getattr(cfg, "assessment", None), "report_owner", "")
    data_classification = getattr(getattr(cfg, "assessment", None), "data_classification", "")
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    # ---------------------------------------------------------------------------
    # Phase 200 / RPT-01: branding resolution — same double-getattr shape and
    # same report.branding -> assessment.logo_path -> None precedence as
    # html_renderer.py. A cfg with no `report` attribute renders unchanged.
    # ---------------------------------------------------------------------------
    _branding_ns = getattr(getattr(cfg, "report", None), "branding", None)
    branding_logo_path = getattr(_branding_ns, "logo_path", None)
    branding_client_name = getattr(_branding_ns, "client_name", None)
    branding_engagement_name = getattr(_branding_ns, "engagement_name", None)
    branding_prepared_by = getattr(_branding_ns, "prepared_by", None)
    branding_cover_date = getattr(_branding_ns, "cover_date", None)
    branding_confidentiality_line = getattr(_branding_ns, "confidentiality_line", None)
    branding_logo_resolved = branding_logo_path or getattr(
        getattr(cfg, "assessment", None), "logo_path", None
    )
    # SCORE-03 / D-16b (Phase 184.3): local import avoids a circular import
    # (writer.py imports this module at load time).
    from quirk.reports.writer import format_scan_completed_at

    scan_completed_label = format_scan_completed_at(scan_completed_at)

    # ---------------------------------------------------------------------------
    # Build Document
    # ---------------------------------------------------------------------------
    doc = Document()

    # FMT-02: the findings table is 7 columns wide — portrait Letter (~6.5" usable)
    # cannot give long headers ("Recommendation", "Severity") a full line once Word
    # cell margins are subtracted, forcing ugly mid-word wraps ("Recommendati on").
    # Landscape (~9.5" usable) gives every column room. Best-effort: never crash the
    # render if the section API is unavailable (D-11 graceful contract).
    try:
        from docx.enum.section import WD_ORIENT
        section = doc.sections[0]
        if section.page_width < section.page_height:
            section.orientation = WD_ORIENT.LANDSCAPE
            section.page_width, section.page_height = section.page_height, section.page_width
    except Exception:
        logger.warning(
            "Failed to set landscape orientation — using default page orientation.",
            exc_info=True,
        )

    # ---- Cover block ----
    # 1. Logo: embed a picture when a readable, size-capped logo path resolves
    #    (report.branding.logo_path -> assessment.logo_path -> None); otherwise
    #    fall back to the existing placeholder paragraph verbatim (D-12). Never
    #    crash the render over branding (D-11) — same try/except-and-warn shape
    #    the orientation block above uses.
    _logo_embedded = False
    if branding_logo_resolved:
        try:
            from docx.shared import Inches
            if os.path.getsize(branding_logo_resolved) <= _MAX_LOGO_BYTES:
                doc.add_picture(branding_logo_resolved, width=Inches(2.0))
                _logo_embedded = True
        except Exception:
            logger.warning(
                "Failed to embed logo at %r — using placeholder text.",
                branding_logo_resolved,
                exc_info=True,
            )
    if not _logo_embedded:
        doc.add_paragraph("[ Insert organization logo here ]", style="Normal")

    # 2. Report title — Heading 1
    doc.add_heading("QU.I.R.K. Cryptographic Readiness Report", level=1)

    # 3. Organization sub-heading — Heading 2
    doc.add_heading(org_name, level=2)

    # 4. Metadata line — Normal
    doc.add_paragraph(
        f"Report Owner: {report_owner}  |  Scan Completed: {scan_completed_label}"
        f"  |  Generated: {generated_at}"
        f"  |  Classification: {data_classification}",
        style="Normal",
    )

    # 4b. Branding identity block (Phase 200 / RPT-01) — each paragraph only
    #     when its field is set; an absent field emits nothing (today's
    #     rendering when report.branding is unset).
    if branding_client_name:
        doc.add_paragraph(f"Client: {branding_client_name}", style="Normal")
    if branding_engagement_name:
        doc.add_paragraph(f"Engagement: {branding_engagement_name}", style="Normal")
    if branding_prepared_by:
        doc.add_paragraph(f"Prepared By: {branding_prepared_by}", style="Normal")
    if branding_cover_date:
        doc.add_paragraph(f"Cover Date: {branding_cover_date}", style="Normal")
    if branding_confidentiality_line:
        doc.add_paragraph(branding_confidentiality_line, style="Normal")

    # ---- Executive Summary section ----
    doc.add_heading("Executive Summary", level=1)

    if narrative_lead:
        doc.add_paragraph(narrative_lead, style="Normal")

    # Phase 146 D-08/D-09/D-10 (DISC-07): undetermined-host disclosure paragraph
    doc.add_paragraph(
        f"Hosts undetermined (unreachable/filtered): {undetermined_hosts_count}",
        style="Normal",
    )
    if undetermined_hosts_count > 0:
        _liveness_skip_n = undetermined_hosts_breakdown.get("liveness_skip", 0)
        _exception_n = undetermined_hosts_breakdown.get("discovery_exception", 0)
        doc.add_paragraph(
            f"  no response to liveness pre-pass: {_liveness_skip_n}; "
            f"discovery batch errors: {_exception_n}",
            style="Normal",
        )
    # Phase 257 SCORE-15 D-13: independent of the undetermined count (F8).
    if liveness_privilege_fallback:
        doc.add_paragraph(LIVENESS_PRIVILEGE_FALLBACK_LINE, style="Normal")

    # ---- Scan Coverage (Phase 192 Plan 08 / OBS-02, D-13/D-15) ----
    # UNCONDITIONAL heading — only the body branches. Placed directly under
    # Executive Summary (D-13: "coverage before findings"), not down at the
    # Key Reuse position, which is deep in the document.
    _coverage = getattr(exec_content, "coverage", {}) if exec_content else {}
    doc.add_heading("Scan Coverage", level=2)
    if not _coverage.get("recorded"):
        from quirk.reports.coverage import COVERAGE_NOT_RECORDED_NOTICE

        doc.add_paragraph(COVERAGE_NOT_RECORDED_NOTICE, style="Normal")
    else:
        _cov_ran = _coverage.get("ran", 0)
        _cov_skipped = _coverage.get("skipped", 0)
        doc.add_paragraph(f"{_cov_ran} ran / {_cov_skipped} skipped", style="Normal")
        coverage_tbl = doc.add_table(rows=1, cols=3)
        _set_table_style(coverage_tbl)
        coverage_hdr = coverage_tbl.rows[0].cells
        coverage_hdr[0].text = "Phase"
        coverage_hdr[1].text = "Status"
        coverage_hdr[2].text = "Detail"
        for _entry in _coverage.get("phases") or []:
            _label = _entry.get("label") or _entry.get("phase_name", "")
            _status = _entry.get("status", "")
            if _status == "ran":
                # Review WR-01: NULL duration must not render "Nones" —
                # mirror technical.py/executive.py's `is not None` guard.
                _dur = _entry.get("duration_sec")
                _detail_text = f"{_dur}s" if _dur is not None else ""
            else:
                _reason = _entry.get("reason") or ""
                _detail = _entry.get("detail")
                _detail_text = f"{_reason} ({_detail})" if _detail else _reason
            _row = coverage_tbl.add_row().cells
            _row[0].text = str(_label)
            _row[1].text = str(_status)
            _row[2].text = str(_detail_text)
        _set_col_widths(coverage_tbl, [2.0, 1.2, 4.5])

    # Readiness Assessment sub-section
    doc.add_heading("Readiness Assessment", level=2)
    if narrative_drivers:
        for driver in narrative_drivers:
            doc.add_paragraph(str(driver), style="Normal")
    else:
        doc.add_paragraph("No readiness assessment drivers available.", style="Normal")

    # Score Decomposition sub-section (3-col table)
    doc.add_heading("Score Decomposition", level=2)
    score_decomp_tbl = doc.add_table(rows=1, cols=3)
    _set_table_style(score_decomp_tbl)
    hdr = score_decomp_tbl.rows[0].cells
    hdr[0].text = "Category"
    hdr[1].text = "Score"
    hdr[2].text = "Budget"
    for key, label in _SUBSCORE_LABELS:
        row_cells = score_decomp_tbl.add_row().cells
        row_cells[0].text = label
        # 188 review CR-01: key is always present with value None for an
        # unassessed category — dict.get's default never fires; str(None)
        # would render the literal "None". Branch on None explicitly.
        _v = subscores.get(key)
        row_cells[1].text = "—" if _v is None else str(_v)
        row_cells[2].text = "/25"

    # Priority Business Risks sub-section (2-col table)
    doc.add_heading("Priority Business Risks", level=2)
    risks_tbl = doc.add_table(rows=1, cols=2)
    _set_table_style(risks_tbl)
    risk_hdr = risks_tbl.rows[0].cells
    risk_hdr[0].text = "Risk"
    risk_hdr[1].text = "Business Impact"
    if top_risks:
        for risk in top_risks:
            row_cells = risks_tbl.add_row().cells
            row_cells[0].text = str(risk.risk_label)
            row_cells[1].text = str(risk.impact_sentence)
    else:
        row_cells = risks_tbl.add_row().cells
        row_cells[0].text = "No high-priority risks identified."
        row_cells[1].text = ""

    # Cross-surface parity (D-10 / EXEC-04): exclude advisory coverage_gap rows from
    # the findings tables, exactly as report.html.j2 does (rejectattr coverage_gap),
    # so a CISO-facing DOCX never shows scanner-advisory rows like "X scanner not
    # installed". Top Findings is capped at 10 to match the HTML [:10] limit.
    report_findings = [f for f in findings if f.get("category") != "coverage_gap"]

    # Top Findings sub-section (4-col table: Severity | Title | Host | Description)
    doc.add_heading("Top Findings", level=2)
    top_findings_tbl = doc.add_table(rows=1, cols=4)
    _set_table_style(top_findings_tbl)
    tf_hdr = top_findings_tbl.rows[0].cells
    tf_hdr[0].text = "Severity"
    tf_hdr[1].text = "Title"
    tf_hdr[2].text = "Host"
    tf_hdr[3].text = "Description"
    if report_findings:
        for f in report_findings[:10]:  # top 10 (parity with HTML)
            row_cells = top_findings_tbl.add_row().cells
            row_cells[0].text = str(f.get("severity", ""))
            row_cells[1].text = str(f.get("title", ""))
            row_cells[2].text = str(f.get("host", ""))
            row_cells[3].text = str(f.get("description", ""))
    else:
        row_cells = top_findings_tbl.add_row().cells
        row_cells[0].text = "No findings recorded for this scan."
        row_cells[1].text = ""
        row_cells[2].text = ""
        row_cells[3].text = ""

    # Pin widths so Severity/Host headers are not broken mid-word (FMT-02). 4 cols,
    # landscape Letter usable width ~9.5".
    _set_col_widths(top_findings_tbl, [0.9, 2.6, 1.4, 4.6])

    # ---- TLS Capabilities skip note (D-14 / Phase 192 Plan 08) ----
    # Mirrors technical.py / html_renderer.py's renderer-side TLS skip note.
    # Invisible unless tls_scanning was recorded skipped; the Findings table
    # below already has an honest D-12 empty-state row.
    from quirk.reports.coverage import format_skip_note, get_phase_entry

    _tls_skip_entry = get_phase_entry(_coverage, "tls_scanning")
    if _tls_skip_entry is not None and _tls_skip_entry.get("status") == "skipped":
        doc.add_heading("TLS Capabilities", level=2)
        doc.add_paragraph(format_skip_note(_tls_skip_entry), style="Normal")

    # ---- Findings section — 7-col table (100-UI-SPEC.md Word Table Column Contracts) ----
    doc.add_heading("Findings", level=1)
    findings_tbl = doc.add_table(rows=1, cols=7)
    _set_table_style(findings_tbl)
    f_hdr = findings_tbl.rows[0].cells
    for i, col_name in enumerate([
        "Severity", "Title", "Host", "Port",
        "Description", "Recommendation", "Quantum Risk",
    ]):
        f_hdr[i].text = col_name

    if report_findings:
        for f in report_findings:
            row_cells = findings_tbl.add_row().cells
            row_cells[0].text = str(f.get("severity", ""))
            row_cells[1].text = str(f.get("title", ""))
            row_cells[2].text = str(f.get("host", ""))
            row_cells[3].text = str(f.get("port", ""))
            row_cells[4].text = str(f.get("description", ""))
            row_cells[5].text = str(f.get("recommendation", ""))
            row_cells[6].text = str(f.get("quantum_risk", ""))
    else:
        # D-12 / 100-UI-SPEC.md §D: always write header + single empty-state data row
        row_cells = findings_tbl.add_row().cells
        row_cells[0].text = "No findings recorded for this scan."
        for i in range(1, 7):
            row_cells[i].text = ""

    # Pin widths: every header (incl. "Recommendation"/"Severity"/"Port") stays on
    # one line (FMT-02). Sums to ~9.5" (landscape Letter usable); long text columns
    # (Description/Recommendation/Quantum Risk) wrap their data internally.
    _set_col_widths(findings_tbl, [0.8, 1.5, 1.0, 0.6, 2.3, 1.6, 1.7])

    # ---- Remediation Roadmap section ----
    doc.add_heading("Remediation Roadmap", level=1)
    # Phase 201 Plan 07 (LIFT-02/LIFT-05): advisory-only projected-score line +
    # verbatim disclaimer, directly after the heading, gated on presence so an
    # unassessed/failed-projection scan renders neither line. Value is read
    # via getattr — never computed here.
    _projected_score = getattr(exec_content, "projected_score", None) if exec_content is not None else None
    if _projected_score is not None:
        doc.add_paragraph(
            f"Projected score if all items resolved: {int(_projected_score)}", style="Normal"
        )
        doc.add_paragraph(
            "Advisory — this projection is a simulation and does not affect the readiness score.",
            style="Normal",
        )
    for phase_label, phase_items in [("NOW", roadmap_now), ("NEXT", roadmap_next), ("LATER", roadmap_later)]:
        doc.add_heading(phase_label, level=2)
        roadmap_tbl = doc.add_table(rows=1, cols=4)
        _set_table_style(roadmap_tbl)
        rm_hdr = roadmap_tbl.rows[0].cells
        rm_hdr[0].text = "Phase"
        rm_hdr[1].text = "Action"
        rm_hdr[2].text = "Rationale"
        rm_hdr[3].text = "Effort / Impact"
        if phase_items:
            for item in phase_items:
                row_cells = roadmap_tbl.add_row().cells
                row_cells[0].text = str(getattr(item, "phase", phase_label))
                # Phase 201 Plan 07 (LIFT-02/LIFT-05): per-item forward-projection
                # lift, appended to the Action cell text. `getattr(..., None)` is
                # None for honest absence (never 0) — no parenthetical then.
                _lift = getattr(item, "score_lift", None)
                _lift_txt = f" (+{int(_lift)} pts)" if _lift is not None else ""
                row_cells[1].text = str(getattr(item, "title", "")) + _lift_txt
                row_cells[2].text = str(getattr(item, "why", ""))
                effort = getattr(item, "effort", "")
                impact = getattr(item, "impact", "")
                row_cells[3].text = f"{effort} / {impact}" if (effort or impact) else ""
        else:
            row_cells = roadmap_tbl.add_row().cells
            row_cells[0].text = phase_label
            row_cells[1].text = f"No {phase_label} actions."
            row_cells[2].text = ""
            row_cells[3].text = ""

    # ---- Score Breakdown section ----
    doc.add_heading("Score Breakdown", level=1)
    # IN-02 (184.4 review): state the readiness band as its own field. Until now
    # the DOCX was the only one of the six surfaces (CLI markdown, HTML/PDF,
    # dashboard, scorecard, intelligence JSON, DOCX) that never named the band:
    # an UNCAPPED DOCX report reported the raw rollup arithmetic and nothing
    # else, so the same scan read as e.g. "GOOD" everywhere but here. A CAPPED
    # report only named it incidentally, inside the cap-reason sentence.
    #
    # Sourced from the shared model's score_band, the same value the CLI's
    # "**Rating:** **{band}**" and the HTML template's <div class="score-band">
    # render, so this is a new surface for an existing value and not a seventh
    # derivation (D-03 / 184.4 WR-01). getattr keeps the exec_content=None
    # legacy path working, where no band exists to state.
    score_band = getattr(exec_content, "score_band", None)
    if score_band:
        doc.add_paragraph(f"Rating: {score_band}", style="Normal")
    # Phase 188 SCORE-06 / 188-03: coverage disclosure paragraph, sourced from the
    # shared model verbatim (never re-derived). getattr keeps the exec_content=None
    # legacy path alive (score 590's adjacent score_band paragraph uses the same
    # idiom).
    coverage_disclosure = getattr(exec_content, "coverage_disclosure", "") if exec_content else ""
    if coverage_disclosure:
        doc.add_paragraph(coverage_disclosure, style="Normal")
    # Rollup formula sentence — dynamic divisor (never the retired fixed rollup literal). Phase 188
    # SCORE-06 / 188-03: a not-computed score (score_total is None) or an
    # unavailable divisor has no meaningful rollup arithmetic — render the
    # once-composed not-computed statement instead of fabricating "0 / 100".
    score_divisor = effective_score_divisor(
        score_total, getattr(exec_content, "score_divisor", None) if exec_content else None
    )
    if score_divisor:
        # 2026-09-14: render what the division actually produces. Substituting
        # the capped score printed false arithmetic into client DOCX reports on
        # every capped estate. The Cap reason paragraph below carries the WHY.
        # Phase 257 SCORE-24 prep (F2, Q2): raw_sum is the scorer's
        # rollup_sum and computed_score its pre-cap value when present.
        _computed = rollup_computed_score(
            raw_sum, score_divisor,
            getattr(exec_content, "computed_score", None) if exec_content else None,
        )
        _raw_sum_text = format_rollup_sum(raw_sum)
        if _computed is not None and _computed != score_total:
            doc.add_paragraph(
                f"{_raw_sum_text} ÷ {score_divisor:g} = {_computed}, "
                f"capped to {score_total} / 100",
                style="Normal",
            )
        else:
            doc.add_paragraph(
                f"{_raw_sum_text} ÷ {score_divisor:g} = {score_total} / 100",
                style="Normal",
            )
    elif score_total is None:
        doc.add_paragraph(NOT_COMPUTED_STATEMENT, style="Normal")
    scoring_version = getattr(exec_content, "scoring_version", None) if exec_content else None
    if scoring_version:
        doc.add_paragraph(f"Scoring version: {scoring_version}", style="Normal")
    # D-09/D-10 (Phase 184.4): cap-reason annotation beside the rollup, matching
    # the CLI/HTML surfaces (quirk/reports/executive.py, report.html.j2). Renders
    # nothing when the band was not capped.
    # 184.4 WR-01: getattr keeps the exec_content=None fallback path (and any
    # pre-184.4 ExecContent-shaped stub) working — absent means uncapped.
    rating_cap_reason = getattr(exec_content, "rating_cap_reason", None)
    if rating_cap_reason:
        doc.add_paragraph(f"Cap reason: {rating_cap_reason}", style="Normal")
    # Score Decomposition table (same as executive summary decomp)
    score_breakdown_tbl = doc.add_table(rows=1, cols=3)
    _set_table_style(score_breakdown_tbl)
    sb_hdr = score_breakdown_tbl.rows[0].cells
    sb_hdr[0].text = "Category"
    sb_hdr[1].text = "Score"
    sb_hdr[2].text = "Budget"
    for key, label in _SUBSCORE_LABELS:
        row_cells = score_breakdown_tbl.add_row().cells
        row_cells[0].text = label
        # 188 review CR-01: same explicit None branch as the executive-summary
        # decomposition table above — never render the literal "None".
        _v = subscores.get(key)
        row_cells[1].text = "—" if _v is None else str(_v)
        row_cells[2].text = "/25"

    # ---- Hardware PQC Advisory section (Phase 128 D-10, Phase 140 BRIDGE-03,
    #      Phase 141 OTICS-05) ----
    # Advisory-only — hardware findings do not affect the readiness score.
    # 12 columns: Tier | Vendor | Model | Host:Port | PQC Status | Confidence
    #             | EOL Date | SNMP | Modbus | BACnet | Bridge Status | CVEs
    if hardware_devices:
        doc.add_heading("Hardware PQC Advisory (Not Scored)", level=2)
        doc.add_paragraph(
            "Advisory only — hardware findings do not affect the readiness score."
            " Listed for post-quantum migration planning only. Planning windows are"
            " QU.I.R.K. targets, not NSA CNSA 2.0 deadlines.",
            style="Normal",
        )
        # Phase 159 HWLC-13/D-159-P: independently gated on this section's own list.
        if any(_d.get("is_partial_scan") for _d in hardware_devices):
            doc.add_paragraph(_PARTIAL_SCAN_BANNER, style="Normal")
        hw_tbl = doc.add_table(rows=1, cols=12)
        _set_table_style(hw_tbl)
        hw_hdr = hw_tbl.rows[0].cells
        for _i, _h in enumerate(
            [
                "Tier", "Vendor", "Model", "Host:Port", "PQC Status",
                "Confidence", "EOL Date", "SNMP", "Modbus", "BACnet",
                "Bridge Status", "CVEs",
            ]
        ):
            hw_hdr[_i].text = _h
        for _d in hardware_devices:
            _row = hw_tbl.add_row().cells
            _row[0].text = _d.get("remediation_tier", "")
            _row[1].text = _d.get("vendor", "")
            _row[2].text = _d.get("model") or "Unknown"
            _row[3].text = f"{_d.get('host', '')}:{_d.get('port', '')}"
            _row[4].text = _d.get("pqc_status", "")
            _row[5].text = _d.get("confidence", "")
            _row[6].text = _d.get("eol_date") or "—"
            _row[7].text = _snmp_badge_label(_d)
            _row[8].text = _modbus_badge_label(_d)
            _row[9].text = _bacnet_badge_label(_d)
            _bridge_status = _d.get("bridge_status")
            _row[10].text = _bridge_badge_label(_d)
            if _bridge_status in _BRIDGE_SHADING:
                _set_cell_shading(_row[10], _BRIDGE_SHADING[_bridge_status])
            if _d.get("cve_matches"):
                _row[11].text = ", ".join(
                    m["cve_id"] for m in _d.get("cve_matches", []) or []
                )
            elif _d.get("cve_attempted"):
                _row[11].text = (
                    _CVE_NOT_COMPARED_TEXT
                    if (_d.get("cve_not_compared") or 0) > 0
                    else _CVE_NO_MATCH_TEXT
                )
            else:
                _row[11].text = "—"
        _set_col_widths(
            hw_tbl, [0.7, 1.0, 1.0, 1.1, 0.9, 0.9, 0.7, 0.8, 0.8, 0.8, 1.0, 1.0]
        )
        if any(_d.get("bridge_status") == "upstream_mitigated" for _d in hardware_devices):
            doc.add_paragraph(_BRIDGE_CAVEAT, style="Normal")
        if any(
            _d.get("modbus_probe_state") in _ABORTED_PROBE_STATES
            or _d.get("bacnet_probe_state") in _ABORTED_PROBE_STATES
            for _d in hardware_devices
        ):
            doc.add_paragraph(_OTICS_ABORT_CAVEAT, style="Normal")
        if any(_d.get("cve_attempted") for _d in hardware_devices):
            doc.add_paragraph(_CVE_CAVEAT, style="Normal")
        if any(_d.get("cve_snapshot_stale") for _d in hardware_devices) or getattr(
            exec_content, "cve_snapshot_stale", False
        ):
            doc.add_paragraph(
                _CVE_STALENESS_CAVEAT.format(
                    last_verified=hw_cve.CVE_TABLE_META["last_verified"],
                    threshold=hw_cve.STALENESS_THRESHOLD_DAYS,
                ),
                style="Normal",
            )

    # ---- Recent Lifecycle Changes drift section (Phase 156 D-11/D-13, HWLC-10/11) ----
    hardware_drift_events = getattr(exec_content, "hardware_drift_events", []) if exec_content else []
    if hardware_drift_events:
        doc.add_heading("Recent Lifecycle Changes", level=2)
        # UNCONDITIONAL — D-13 requires this qualifier in every rendered format,
        # regardless of which optional caveats above happen to fire.
        doc.add_paragraph(_DRIFT_ADVISORY_CAPTION, style="Normal")
        # Phase 159 HWLC-13/D-159-P: independently gated on this section's own list, so
        # a report showing only drift events (no devices) still shows the banner.
        if any(_e.get("is_partial_scan") for _e in hardware_drift_events):
            doc.add_paragraph(_PARTIAL_SCAN_BANNER, style="Normal")
        drift_tbl = doc.add_table(rows=1, cols=5)
        _set_table_style(drift_tbl)
        drift_hdr = drift_tbl.rows[0].cells
        for _i, _h in enumerate(["Device", "Change", "Transition", "Direction", "Detected"]):
            drift_hdr[_i].text = _h
        for _e in hardware_drift_events:
            _row = drift_tbl.add_row().cells
            _vendor = _e.get("vendor") or ""
            _model = _e.get("model") or ""
            _device_meta = f" ({_vendor} {_model})".strip() if (_vendor or _model) else ""
            _row[0].text = f"{_e.get('host', '')}:{_e.get('port', '')}{_device_meta}"
            _row[1].text = _DRIFT_EVENT_TYPE_LABELS.get(_e.get("event_type", ""), _e.get("event_type", ""))
            _old = _e.get("old_value") if _e.get("old_value") is not None else "—"
            _new = _e.get("new_value") if _e.get("new_value") is not None else "—"
            _row[2].text = f"{_old} → {_new}"
            _row[3].text = _DRIFT_DIRECTION_LABELS.get(_e.get("direction", "neutral"), "Changed")
            _row[4].text = str(_e.get("detected_at", ""))
        # D-07 layer 2: no cell shading on the drift table — carries no severity color.
        _set_col_widths(drift_tbl, [1.4, 1.2, 1.6, 0.9, 0.9])

    # ---- EOL/tier forecast subsection (Phase 157 D-04/D-05, HWLC-18) ----
    # SEPARATE guard from the drift block above — a run with EOL data but zero
    # drift events still renders the forecast.
    eol_forecast = getattr(exec_content, "eol_forecast", {}) if exec_content else {}
    if eol_forecast and eol_forecast.get("buckets"):
        doc.add_heading("EOL/Tier Forecast", level=3)
        doc.add_paragraph(_FORECAST_ADVISORY_CAPTION, style="Normal")
        for _bucket in eol_forecast["buckets"]:
            doc.add_paragraph(_bucket.get("sentence", ""), style="Normal")
        if eol_forecast.get("catalog_stale"):
            doc.add_paragraph(
                _FORECAST_STALE_CAVEAT.format(
                    last_verified=eol_forecast.get("catalog_last_verified", "")
                ),
                style="Normal",
            )

    # ---- Vendor PQC status trends (Phase 161 HWLC-19) ----
    # SEPARATE guard from the drift and forecast blocks above — vendor trends are
    # catalog-level, so a run with zero device drift events still renders them.
    # Vendor-scoped data carries no host/port/direction, so this table has four
    # columns, not the drift table's five; the Device and Direction columns are
    # omitted outright rather than filled with blanks.
    vendor_pqc_trends = getattr(exec_content, "vendor_pqc_trends", []) if exec_content else []
    if vendor_pqc_trends:
        doc.add_heading("Vendor PQC Status Trends", level=2)
        # UNCONDITIONAL — the advisory qualifier appears in every rendered
        # format, never conditional on which other caveats happen to fire.
        doc.add_paragraph(_VENDOR_TREND_ADVISORY_CAPTION, style="Normal")
        trend_tbl = doc.add_table(rows=1, cols=4)
        _set_table_style(trend_tbl)
        trend_hdr = trend_tbl.rows[0].cells
        for _i, _h in enumerate(["Vendor", "Change", "Transition", "Detected"]):
            trend_hdr[_i].text = _h
        for _e in vendor_pqc_trends:
            _row = trend_tbl.add_row().cells
            _row[0].text = str(_e.get("vendor") or "")
            _row[1].text = _VENDOR_TREND_EVENT_TYPE_LABELS.get(
                _e.get("event_type", ""), _e.get("event_type", "")
            )
            _old = _e.get("old_value") if _e.get("old_value") is not None else "—"
            _new = _e.get("new_value") if _e.get("new_value") is not None else "—"
            _row[2].text = f"{_old} → {_new}"
            _row[3].text = str(_e.get("detected_at", ""))
        # Advisory-only: no cell shading — this table carries no severity color.
        _set_col_widths(trend_tbl, [1.6, 1.4, 1.6, 1.4])

    # ---- Remediation burndown (Phase 181 SURF-02) ----
    # SEPARATE guard from the drift, forecast, and vendor-trend blocks above —
    # a run with no hardware data at all still renders the burndown.
    _burndown = getattr(exec_content, "burndown", {}) if exec_content else {}
    _closure_refusal = getattr(exec_content, "closure_refusal", {}) if exec_content else {}
    if _burndown or _closure_refusal:
        doc.add_heading("Remediation Burndown", level=2)
        # UNCONDITIONAL — the advisory qualifier appears in every rendered
        # format, never conditional on which other caveats happen to fire.
        doc.add_paragraph(_BURNDOWN_ADVISORY_CAPTION, style="Normal")
        if _closure_refusal:
            # Refusal branch emitted FIRST — a refused scan is never
            # presented as a measured (e.g. "zero closed") result, and
            # emits no table at all.
            doc.add_paragraph(str(_closure_refusal.get("statement", "")), style="Normal")
        else:
            burndown_tbl = doc.add_table(rows=1, cols=7)
            _set_table_style(burndown_tbl)
            burndown_hdr = burndown_tbl.rows[0].cells
            for _i, _h in enumerate(
                ["Bucket", "Deadline", "Standard", "Open", "Closed", "Not Observed", "Resurfaced"]
            ):
                burndown_hdr[_i].text = _h
            for _bucket_key in _BURNDOWN_BUCKET_ORDER:
                _bucket = _burndown.get(_bucket_key)
                if _bucket is None:
                    continue
                _row = burndown_tbl.add_row().cells
                _row[0].text = _bucket_key
                _row[1].text = str(_bucket.get("date") or "No deadline mapped")
                _row[2].text = str(_bucket.get("standard") or "—")
                _row[3].text = str(_bucket.get("open", 0))
                _row[4].text = str(_bucket.get("closed", 0))
                _row[5].text = str(_bucket.get("not_observed", 0))
                _row[6].text = str(_bucket.get("resurfaced", 0))
            # D-36 / CLOSE-03: buckets overlap by design and are NEVER summed
            # — no total row, no percentage, no sum across buckets.
            # Advisory-only: no cell shading — this table carries no severity color.
            _set_col_widths(burndown_tbl, [1.4, 1.0, 1.3, 0.7, 0.7, 1.0, 1.0])

    # ---- Key Reuse (Phase 191 Plan 05 / SPKI-02 / D-01) ----
    # SEPARATE guard from every block above — a run with no hardware/drift/
    # forecast/vendor-trend/burndown data at all still renders key reuse.
    _key_reuse = getattr(exec_content, "key_reuse", {}) if exec_content else {}
    if _key_reuse:
        _kr_clusters = _key_reuse.get("clusters") or []
        _kr_fingerprinted = _key_reuse.get("fingerprinted", 0)
        _kr_total = _key_reuse.get("total", 0)
        doc.add_heading("Key Reuse", level=2)
        # UNCONDITIONAL — the advisory qualifier appears in every rendered
        # format, never conditional on which other caveats happen to fire.
        doc.add_paragraph(KEY_REUSE_ADVISORY_CAPTION, style="Normal")
        doc.add_paragraph(
            f"{_kr_fingerprinted} of {_kr_total} TLS endpoints have SPKI fingerprints.",
            style="Normal",
        )
        if not _kr_clusters:
            # D-06: honest-absence sentence, never a silent omission and
            # never an empty table.
            doc.add_paragraph(
                f"No shared keys detected across {_kr_fingerprinted} fingerprinted endpoints.",
                style="Normal",
            )
        else:
            key_reuse_tbl = doc.add_table(rows=1, cols=5)
            _set_table_style(key_reuse_tbl)
            key_reuse_hdr = key_reuse_tbl.rows[0].cells
            for _i, _h in enumerate(
                ["Shared Key", "Public Key", "Members", "Endpoints", "Leverage"]
            ):
                key_reuse_hdr[_i].text = _h
            # D-04: preserve incoming cluster order (already member-count descending).
            for _cluster in _kr_clusters:
                _member_count = _cluster.get(
                    "member_count", len(_cluster.get("members") or [])
                )
                _fingerprint = _cluster.get("fingerprint") or ""
                _fingerprint_display = (
                    _fingerprint[:16] + "..." if len(_fingerprint) > 16 else _fingerprint
                )
                _members_text = ", ".join(
                    f"{m.get('host', '')}:{m.get('port', '')}"
                    for m in (_cluster.get("members") or [])
                )
                _row = key_reuse_tbl.add_row().cells
                _row[0].text = (
                    f"{_cluster.get('cert_subject', '')} ({_fingerprint_display})"
                )
                _row[1].text = (
                    f"{_cluster.get('cert_pubkey_alg', '')} "
                    f"{_cluster.get('cert_pubkey_size', '')}"
                ).strip()
                _row[2].text = str(_member_count)
                _row[3].text = _members_text
                _row[4].text = f"Re-keying this certificate remediates {_member_count} endpoints."
            # Advisory-only: no cell shading — this table carries no severity color.
            _set_col_widths(key_reuse_tbl, [2.0, 1.4, 0.8, 3.0, 2.3])

    # ---------------------------------------------------------------------------
    # Phase 200 / RPT-01: header/footer identity block. Guarded the same way
    # as the orientation block above — never crash the render over branding.
    # ---------------------------------------------------------------------------
    if branding_client_name or branding_engagement_name or branding_confidentiality_line:
        try:
            _section = doc.sections[0]
            _identity_parts = [
                v for v in (branding_client_name, branding_engagement_name) if v
            ]
            if _identity_parts:
                _identity_line = "  |  ".join(_identity_parts)
                _header_para = _section.header.paragraphs[0]
                _header_para.text = _identity_line
                _footer_para = _section.footer.paragraphs[0]
                _footer_para.text = _identity_line
                if branding_confidentiality_line:
                    _footer_para.text = f"{_identity_line}  |  {branding_confidentiality_line}"
            elif branding_confidentiality_line:
                _section.footer.paragraphs[0].text = branding_confidentiality_line
        except Exception:
            logger.warning(
                "Failed to write branding identity into header/footer.",
                exc_info=True,
            )

    # Phase 222 / BRAND-05 D-13: end-of-document colophon; section footer untouched
    try:
        from docx.shared import Inches

        _colophon = doc.add_paragraph("Generated by ")
        try:
            _colophon.add_run().add_picture(_COLOPHON_PNG, height=Inches(0.25))
        except Exception:
            logger.warning("Failed to embed colophon logo.", exc_info=True)
            # Text fallback (mirrors the HTML path) so the sentence is never left dangling.
            _colophon.add_run("QU.I.R.K.").bold = True
        _colophon.add_run(" Quantum Infrastructure Readiness Kit")
    except Exception:
        logger.warning("Failed to write colophon.", exc_info=True)

    # ---------------------------------------------------------------------------
    # Save document
    # ---------------------------------------------------------------------------
    os.makedirs(os.path.dirname(path) if os.path.dirname(path) else ".", exist_ok=True)
    try:
        doc.save(path)
    except Exception as e:
        logger.warning(
            "DOCX export failed while writing to output path.",
            exc_info=True,
        )
        print(
            f"DOCX export failed while writing {path}: {e}",
            file=sys.stderr,
        )
        return False
    print(f"DOCX report written to {path}", file=sys.stderr)
    return True
