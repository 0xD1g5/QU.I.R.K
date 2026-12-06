"""Read-only serving of report artifacts already on disk (Phase 209 DELIV-01,
extended per-scan in Phase 251 RPT-06/RPT-07).

Routes: ``/reports/latest/{manifest,fmt}`` (the report of the scan the Executive
page shows) and ``/scans/{scan_id}/reports/{manifest,fmt}`` (one specific scan).

This module introduces NO rendering path and never imports from
`quirk.reports.writer` — every artifact it serves already exists on disk by
the time a request reaches here. It re-derives availability independently
(existence checks + `importlib.util.find_spec`) rather than importing writer
internals: `write_reports()` and everything it calls are SHARED with the CLI
path, and this module must never change naming, stamping, or emission to make
serving easier.

Per-scan lookup (Phase 251 D-01..D-05). A report stamp is render time, not the
scan id, so the join key between a scan and its files is the ``started_utc``
field inside each ``run-stats-{stamp}.json`` (the same string stored as
``scan_run_id``). `quirk.dashboard.api.report_index` resolves a ``scan_id`` to
a directory and stamp from three server-controlled candidate sources:
dashboard job directories (ScanJob rows), scheduled-run output paths, and the
configured output directory. "Latest" means the scan ``/api/scan/latest``
shows (newest ``scanned_at``, complete runs only), so the Executive buttons
never serve another scan's report (251 review WR-07); only when no run-id scan
is shown does it fall back to the newest DB-known stamp across all three.

Containment (D-04, restated). ``scan_id`` is an INDEX KEY only: it is looked up
in the index and never becomes a path component. Filenames come solely from
`_FORMAT_FILENAME_TEMPLATES`, joined by `_resolve_artifact_path` onto a
directory the index chose. ``fmt`` stays the closed `ReportFormat` Literal.
The gates in `tests/test_reports_download_route.py` and
`tests/test_report_path_guard.py` allow exactly one bare-str path param,
``scan_id``, and only on ``/scans/{scan_id:path}/reports/*`` routes.

Naming hazard (209-PATTERNS.md): `quirk.reports` (the writer package,
`quirk/reports/writer.py`) and `quirk.dashboard.api.routes.reports` (this
module) share a tail name. Grep-based "find the reports module" searches will
hit both — always qualify by full path.
"""
from __future__ import annotations

import glob
import importlib.util
import json
import logging
import os
from pathlib import Path
from typing import Callable, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import Request
from starlette.responses import Response

from sqlalchemy.orm import Session

from quirk.dashboard.api import report_index
from quirk.dashboard.api.deps import get_db
from quirk.dashboard.api.middleware.auth import require_auth
from quirk.dashboard.api.schemas import ReportFormatAvailability, ReportManifestResponse

logger = logging.getLogger(__name__)


class _LiteralPathNotFoundRoute(APIRoute):
    """Converts a 422 raised by an invalid `ReportFormat` path segment into a
    404.

    D-04's containment guard treats enum membership as the routing rule
    itself — an unlisted `{fmt}` value is a routing MISS, not a malformed
    request body/query, so it must read as 404 to a client, not 422. FastAPI
    validates `Literal[...]`-typed path parameters via Pydantic AFTER the
    route already matched the URL pattern, raising `RequestValidationError`
    (-> 422) rather than failing the match itself — this route class is the
    mechanical fix for that gap, scoped to this router only.
    """

    def get_route_handler(self) -> Callable:
        original_route_handler = super().get_route_handler()

        async def custom_route_handler(request: Request) -> Response:
            try:
                return await original_route_handler(request)
            except RequestValidationError:
                raise StarletteHTTPException(status_code=404, detail="Not Found")

        return custom_route_handler


# NO require_csrf: both endpoints below are read-only GETs. pdf.py pairs
# require_csrf only because its endpoint is a state-mutating POST.
router = APIRouter(dependencies=[Depends(require_auth)], route_class=_LiteralPathNotFoundRoute)

# ---------------------------------------------------------------------------
# Module-level constants
# ---------------------------------------------------------------------------

REPORT_FORMATS: tuple[str, ...] = ("html", "pdf", "docx", "cbom-json", "cbom-xml")

ReportFormat = Literal["html", "pdf", "docx", "cbom-json", "cbom-xml"]

# Enum -> filename template (server-resolved only; the client never supplies
# a filename or path fragment — D-04/D-05).
_FORMAT_FILENAME_TEMPLATES: dict[str, str] = {
    "html": "report-{stamp}.html",
    "pdf": "report-{stamp}.pdf",
    "docx": "report-{stamp}.docx",
    "cbom-json": "cbom-{stamp}.cdx.json",
    "cbom-xml": "cbom-{stamp}.cdx.xml",
}

_FORMAT_MEDIA_TYPES: dict[str, str] = {
    "html": "text/html",
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "cbom-json": "application/json",
    "cbom-xml": "application/xml",
}

# D-09 verbatim reason strings (209-UI-SPEC.md Copywriting Contract). Named
# module constants so this is the one source of truth other plans/tests cite.
REASON_NO_SCAN = "No scan has run yet."
REASON_DOCX_EXTRA_MISSING = "DOCX requires the optional extra: pip install 'quirk-scanner[docx]'"
REASON_RENDER_FAILED = "This format failed to render for the latest scan. Check server logs."
# Phase 251 per-scan wording (Pitfall 7: never say "latest scan" for a specific scan).
REASON_NO_FILES_FOR_SCAN = "No report files were found for this scan on the server."
REASON_NO_FILES_FOR_LATEST = "No report files were found for the latest scan on the server."
REASON_SCAN_RUNNING = "This scan is still running. Reports appear here when it finishes."
REASON_RENDER_FAILED_FOR_SCAN = "This format failed to render for this scan. Check server logs."


# ---------------------------------------------------------------------------
# Config resolution (house idiom — copied from exposure_map.py:45-53)
# ---------------------------------------------------------------------------


def _output_directory() -> Optional[Path]:
    """Resolve `cfg.output.directory` from `QUIRK_CONFIG_PATH`, or None.

    Mirrors the lazy-import + QUIRK_CONFIG_PATH + broad-except idiom
    `exposure_map.py`/`jobs.py` already use. Fails to None on ANY error —
    an unreadable config must degrade to a safe "no artifacts" manifest,
    never a 500 and never a wrong directory.
    """
    try:
        from quirk.config import load_config  # lazy import — avoids cycles

        cfg_path = os.environ.get("QUIRK_CONFIG_PATH", "./config.yaml")
        cfg = load_config(cfg_path)
        return Path(cfg.output.directory)
    except ValueError as exc:
        if "CONFIG-005" in str(exc):
            logger.warning("%s; reports unavailable", exc)
        else:
            logger.debug("output.directory unreadable; reports unavailable", exc_info=True)
        return None
    except Exception:
        logger.debug("output.directory unreadable; reports unavailable", exc_info=True)
        return None


def _docx_extra_available() -> bool:
    """Whether the `python-docx` optional extra is installed.

    Evaluated per call (NOT cached at import time) so tests can monkeypatch
    `importlib.util.find_spec`. No reusable helper exists elsewhere in this
    codebase — `docx_renderer.py`'s ImportError catch is function-scoped.
    """
    try:
        return importlib.util.find_spec("docx") is not None
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Stamp-group selection (D-01 + D-03 fallback)
# ---------------------------------------------------------------------------


def _select_stamp(outdir: Path) -> tuple[Optional[str], Optional[str]]:
    """Select the stamp group to serve, returning (stamp, scan_time).

    D-01: prefer the newest `run-stats-{stamp}.json` group — it carries the
    real scan time and guarantees a coherent artifact set from one real run
    (never a mix of formats from two different runs).

    D-03 fallback: when no run-stats file exists, fall back to the newest
    complete stamp group and report scan time as explicitly unknown, never
    invented. `report-{stamp}.html` is the completeness signal because
    writer.py writes it unconditionally (writer.py:903-914) while
    pdf/docx/cbom are each independently skippable.
    """
    try:
        run_stats_files = sorted(_glob_in(outdir, "run-stats-*.json"))
    except Exception:
        run_stats_files = []

    if run_stats_files:
        newest = run_stats_files[-1]
        stamp = Path(newest).stem[len("run-stats-"):]
        scan_time: Optional[str] = None
        try:
            payload = json.loads(Path(newest).read_text())
            scan_time = payload.get("ended_utc")
        except Exception:
            logger.debug("run-stats file unreadable; scan_time unknown", exc_info=True)
        return stamp, scan_time

    try:
        html_files = sorted(_glob_in(outdir, "report-*.html"))
    except Exception:
        html_files = []

    if html_files:
        newest_html = html_files[-1]
        stamp = Path(newest_html).stem[len("report-"):]
        return stamp, None

    return None, None


def _glob_in(outdir: Path, pattern: str) -> list[str]:
    """``glob`` for ``pattern`` inside ``outdir`` with ``outdir`` escaped, so a
    ``[`` in the output path is literal (251 review IN-03)."""
    return glob.glob(os.path.join(glob.escape(str(outdir)), pattern))


def _format_availability(
    outdir: Path,
    stamp: Optional[str],
    fmt: str,
    *,
    no_scan_reason: str = REASON_NO_SCAN,
    render_failed_reason: str = REASON_RENDER_FAILED,
) -> tuple[bool, Optional[str]]:
    """D-09 three-way distinction: no scan / extra missing / render failed."""
    if stamp is None:
        return False, no_scan_reason

    path = _resolve_artifact_path(outdir, stamp, fmt)
    if path.is_file():
        return True, None

    if fmt == "docx" and not _docx_extra_available():
        return False, REASON_DOCX_EXTRA_MISSING

    return False, render_failed_reason


def _resolve_artifact_path(outdir: Path, stamp: str, fmt: str) -> Path:
    """Join ONLY a server-resolved filename template onto `outdir`.

    The client never supplies `fmt` as anything other than one of the 5
    Literal members (Starlette 404s anything else before the handler runs),
    and even so this function never joins the raw `fmt` value itself — only
    the filename string looked up from `_FORMAT_FILENAME_TEMPLATES` (D-04).
    """
    filename = _FORMAT_FILENAME_TEMPLATES[fmt].format(stamp=stamp)
    return outdir / filename


# ---------------------------------------------------------------------------
# Latest-stamp resolution (D-03: across every candidate source)
# ---------------------------------------------------------------------------


def _all_unavailable(reason: str) -> ReportManifestResponse:
    return ReportManifestResponse(
        scan_time=None,
        stamp=None,
        formats={
            fmt: ReportFormatAvailability(available=False, reason=reason)
            for fmt in REPORT_FORMATS
        },
    )


def _manifest_for(
    directory: Path,
    stamp: Optional[str],
    scan_time: Optional[str],
    *,
    no_scan_reason: str,
    render_failed_reason: str,
) -> ReportManifestResponse:
    """One availability loop shared by the latest and per-scan manifests."""
    formats = {}
    for fmt in REPORT_FORMATS:
        available, reason = _format_availability(
            directory,
            stamp,
            fmt,
            no_scan_reason=no_scan_reason,
            render_failed_reason=render_failed_reason,
        )
        formats[fmt] = ReportFormatAvailability(available=available, reason=reason)
    return ReportManifestResponse(scan_time=scan_time, stamp=stamp, formats=formats)


def _resolve_latest_location(
    db: Session, outdir: Optional[Path]
) -> tuple[Optional[Path], Optional[str], Optional[str], str]:
    """``(directory, stamp, scan_time, reason)`` of the latest report.

    Uses the report index. Latest is the scan the Executive page shows (251
    review WR-07); when that scan has no report files the location is empty
    with ``REASON_NO_FILES_FOR_LATEST`` and no other scan's report is used.
    The legacy no-run-stats ``report-*.html`` fallback applies to the
    configured directory only, only when no run-id scan is shown, and only
    when it holds no run-stats at all (a run-stats group unknown to the DB is
    not served).
    """
    hit = report_index.resolve_latest(db, outdir)
    if hit is not None and hit.directory is not None:
        return hit.directory, hit.stamp, hit.scan_time, REASON_NO_SCAN
    if hit is not None and hit.shown_scan_id is not None:
        return None, None, None, REASON_NO_FILES_FOR_LATEST
    if outdir is not None and outdir.is_dir():
        try:
            has_run_stats = bool(_glob_in(outdir, "run-stats-*.json"))
        except Exception:
            has_run_stats = True
        if not has_run_stats:
            stamp, scan_time = _select_stamp(outdir)
            if stamp is not None:
                return outdir, stamp, scan_time, REASON_NO_SCAN
    return None, None, None, REASON_NO_SCAN


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("/reports/latest/manifest", response_model=ReportManifestResponse)
def get_report_manifest(db: Session = Depends(get_db)) -> ReportManifestResponse:
    """GET /api/reports/latest/manifest — every format with available+reason.

    Auth: inherited from router-level require_auth (do NOT add per-route).

    Never returns an empty `formats` dict, never 404s, never 500s (D-10) — an
    unreadable config or missing output directory degrades to a manifest
    where every format is unavailable with REASON_NO_SCAN, exactly the
    fail-to-safe-empty-value discipline exposure_map.py's crown-jewel loader
    uses. "Latest" is the report of the scan the Executive page shows (251
    review WR-07); with no run-id scan shown it is the newest report across
    dashboard jobs, the configured output directory and scheduled runs (D-03).
    """
    try:
        directory, stamp, scan_time, reason = _resolve_latest_location(db, _output_directory())
        if directory is None or stamp is None:
            return _all_unavailable(reason)
        return _manifest_for(
            directory, stamp, scan_time,
            no_scan_reason=REASON_NO_SCAN, render_failed_reason=REASON_RENDER_FAILED,
        )
    except Exception:
        logger.exception("report manifest derivation failed; surfacing as unavailable")
        return _all_unavailable(REASON_NO_SCAN)


# IMPORTANT route ordering: /reports/latest/manifest is declared BEFORE
# /reports/latest/{fmt}. Not strictly necessary given the Literal constraint
# excludes "manifest", but the explicit ordering makes the intent legible and
# survives a future enum change.


@router.get("/reports/latest/{fmt:path}")
def download_report(fmt: ReportFormat, db: Session = Depends(get_db)) -> FileResponse:
    """GET /api/reports/latest/{fmt} — stream an on-disk artifact.

    `fmt` is `Literal`-typed, and the route uses Starlette's `:path`
    converter so the CAPTURED segment can contain `/` — this is what lets a
    single route intercept both a single unlisted string ("nonexistent")
    AND a multi-segment traversal payload ("../../../etc/passwd") with the
    exact same enum-membership check, rather than falling through to
    `app.py`'s SPA catch-all (which would otherwise return 200 with
    `index.html` for anything this router doesn't structurally claim).
    `_LiteralPathNotFoundRoute` (module-level, applied to this whole router)
    converts FastAPI's default 422-on-Literal-mismatch into an honest 404,
    since an unlisted `fmt` is a routing miss (D-04's enum IS the routing
    rule), not a malformed request. TRIPWIRE: if a future refactor replaces
    the `ReportFormat` annotation with a bare `str`, the containment
    property is lost; `tests/test_reports_download_route.py -k containment`
    is what catches that regression.

    Auth: inherited from router-level require_auth (do NOT add per-route).
    """
    directory, stamp, _scan_time, reason = _resolve_latest_location(db, _output_directory())
    if directory is None or stamp is None:
        detail = (
            reason if reason == REASON_NO_FILES_FOR_LATEST
            else "No report artifacts are available yet."
        )
        raise HTTPException(status_code=404, detail=detail)

    path = _resolve_artifact_path(directory, stamp, fmt)
    if not path.is_file():
        raise HTTPException(
            status_code=404, detail=f"The {fmt} report is not available for the latest scan."
        )

    return FileResponse(path, media_type=_FORMAT_MEDIA_TYPES[fmt], filename=path.name)


# Per-scan routes (Phase 251 D-01, A-07). ``{scan_id:path}`` so every shaped id
# (slashes, encoded dots, empty) reaches the handler and simply misses the
# index; scan_id is a lookup key only and never joins a filesystem path.
# manifest is declared BEFORE {fmt:path} so it is not swallowed by it.


@router.get("/scans/{scan_id:path}/reports/manifest", response_model=ReportManifestResponse)
def get_scan_report_manifest(
    scan_id: str, db: Session = Depends(get_db)
) -> ReportManifestResponse:
    """GET /api/scans/{scan_id}/reports/manifest — one scan's formats.

    Never 500s: an index miss, a legacy id, a running scan or an unreadable
    config all answer 200 with every format unavailable and a reason.
    """
    try:
        hit = report_index.resolve_scan(scan_id, db, _output_directory())
        if hit is None:
            return _all_unavailable(REASON_NO_FILES_FOR_SCAN)
        if hit.running or hit.directory is None or hit.stamp is None:
            return _all_unavailable(REASON_SCAN_RUNNING)
        return _manifest_for(
            hit.directory, hit.stamp, hit.scan_time,
            no_scan_reason=REASON_NO_FILES_FOR_SCAN,
            render_failed_reason=REASON_RENDER_FAILED_FOR_SCAN,
        )
    except Exception:
        logger.exception("per-scan report manifest failed; surfacing as unavailable")
        return _all_unavailable(REASON_NO_FILES_FOR_SCAN)


@router.get("/scans/{scan_id:path}/reports/{fmt:path}")
def download_scan_report(
    scan_id: str, fmt: ReportFormat, db: Session = Depends(get_db)
) -> FileResponse:
    """GET /api/scans/{scan_id}/reports/{fmt} — stream one scan's artifact.

    The file is found only through ``report_index.resolve_scan``; the filename
    comes only from ``_FORMAT_FILENAME_TEMPLATES``. Any miss is a 404.

    Auth: inherited from router-level require_auth (do NOT add per-route).
    """
    try:
        hit = report_index.resolve_scan(scan_id, db, _output_directory())
    except Exception:
        logger.exception("per-scan report lookup failed")
        hit = None
    if hit is None or hit.directory is None or hit.stamp is None:
        raise HTTPException(status_code=404, detail=REASON_NO_FILES_FOR_SCAN)

    path = _resolve_artifact_path(hit.directory, hit.stamp, fmt)
    if not path.is_file():
        raise HTTPException(
            status_code=404, detail=f"The {fmt} report is not available for this scan."
        )
    return FileResponse(path, media_type=_FORMAT_MEDIA_TYPES[fmt], filename=path.name)
