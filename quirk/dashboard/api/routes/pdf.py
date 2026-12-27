"""POST /api/export/pdf — generates a PDF from the /print route using Playwright headless.

Design:
- Phase 268 D-05: a named scan is resolved with the same function /print's fetch uses
  BEFORE the Playwright check or any launch, so an unknown id answers 404 (400 for a
  non-ISO id) immediately, never "Playwright not installed".
- Phase 268 D-06: the route waits for body[data-ready] (any value) and maps the
  error status /print publishes (400/404/409/other) to the real 4xx/500.
- Requires `playwright install chromium` (one-time ~150MB, user runs manually).
- On success: returns PDF bytes as application/pdf response.
- On missing chromium: returns HTTP 503 with actionable error message.
- Playwright navigates to http://127.0.0.1:{port}/print on the same server.
  Port is read from the QUIRK_SERVE_PORT environment variable (set by server.py),
  defaulting to 8512.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Optional
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from quirk.errors import format_error

from quirk.dashboard.api.deps import get_db
from quirk.dashboard.api.routes.scan import _resolve_scan_endpoints
from quirk.dashboard.api.middleware.auth import require_auth
from quirk.dashboard.api.middleware.csrf import require_csrf

router = APIRouter(dependencies=[Depends(require_auth), Depends(require_csrf)])

logger = logging.getLogger(__name__)

# Phase 222 WR-01: images must SETTLE (loaded or errored), not decode. A broken
# image is `complete` with naturalWidth 0, so it cannot stall the export.
IMAGE_SETTLE_PREDICATE = "() => Array.from(document.images).every(i => i.complete)"

# Module-level import allows test mocking via patch("quirk.dashboard.api.routes.pdf.sync_playwright")
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None  # type: ignore[assignment]


class ExportPdfRequest(BaseModel):
    """Optional body: the scan selected in the dashboard (omit or null for the latest)."""

    # 261120: scan ids are ISO timestamps ("2026-11-19 23:42:32.617768") or scan_run_ids.
    # The allowlist keeps the value from adding a path, query or fragment to the /print URL.
    scan_id: Optional[str] = Field(default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9 .:+_-]+$")
    # Phase 268 D-03: for a NULL-key scan the page has no run id to pin, so it sends the
    # scan it displayed; /print compares it with the latest and publishes 409 on a mismatch.
    # Same allowlist as scan_id. When both are present scan_id wins (A-01).
    expected_scan_id: Optional[str] = Field(default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9 .:+_-]+$")


def _json(status: int, detail: str) -> Response:
    return Response(
        content=json.dumps({"detail": detail}).encode(),
        status_code=status,
        media_type="application/json",
    )


def _map_print_error(status: int, had_scan_id: bool) -> Response:
    """Map the terminal error /print published (data-error-status) to the request's answer.

    Phase 268 D-06/D-07. Never DASHBOARD-012: that code stays for import failure and
    real driver/browser/timeout failures. A server-side failure (5xx, 0, unknown) is 500.
    """
    if status == 400:
        return _json(400, format_error("DASHBOARD-004"))
    if status == 404:
        return _json(404, format_error("DASHBOARD-005" if had_scan_id else "DASHBOARD-006"))
    if status == 409:
        return _json(409, format_error("DASHBOARD-016"))
    return _json(500, format_error("DASHBOARD-013"))


@router.post("/export/pdf")
def export_pdf(
    body: Optional[ExportPdfRequest] = Body(default=None),
    db: Session = Depends(get_db),
) -> Response:
    """POST /api/export/pdf — renders the /print route with Playwright and returns a PDF.

    The selected scan lives in the dashboard tab's React state, so the request names it
    (`{"scan_id": ...}`) and /print loads it from its URL; without it /print loads the latest.

    Returns:
        200: PDF binary (application/pdf)
        400: scan_id is not an ISO timestamp (DASHBOARD-004)
        404: no such scan (DASHBOARD-005), decided before any browser launch
        409: the latest scan changed after the page loaded (DASHBOARD-016)
        500: /print failed server-side (DASHBOARD-013)
        503: JSON error when Playwright chromium is not installed
    """
    had_scan_id = body is not None and body.scan_id is not None
    # D-05: existence only, before the Playwright check; the same rule /print's fetch uses.
    if had_scan_id:
        try:
            _resolve_scan_endpoints(db, body.scan_id)
        except HTTPException as exc:
            return _json(exc.status_code, exc.detail)
    # IN-08: the request session is not used again, and the render below can take a
    # minute or more. Release its connection and identity map now; /print opens its own.
    db.close()

    if sync_playwright is None:
        return Response(
            content=json.dumps({"detail": format_error("DASHBOARD-012")}).encode(),
            status_code=503,
            media_type="application/json",
        )

    try:
        port = int(os.environ.get("QUIRK_SERVE_PORT", "8512"))
    except ValueError:
        return Response(
            content=json.dumps({"detail": "QUIRK_SERVE_PORT is not a valid integer."}).encode(),
            status_code=500,
            media_type="application/json",
        )

    # D-11 / CR-02: port range clamp — reject values outside safe ephemeral range
    if not (1024 <= port <= 65535):
        return Response(
            content=json.dumps(
                {"detail": "QUIRK_SERVE_PORT is out of allowed range (1024–65535)."}
            ).encode(),
            status_code=500,
            media_type="application/json",
        )

    print_url = f"http://127.0.0.1:{port}/print"
    if had_scan_id:
        print_url += "?" + urlencode({"scan_id": body.scan_id}, quote_via=quote)
    elif body is not None and body.expected_scan_id is not None:
        print_url += "?" + urlencode({"expect": body.expected_scan_id}, quote_via=quote)

    mapped: Optional[Response] = None
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                context = browser.new_context()
                page = context.new_page()

                # D-12 / CR-02: abort navigations that resolve to non-loopback hosts.
                _LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}

                def _abort_non_loopback(route):
                    from urllib.parse import urlparse
                    host = urlparse(route.request.url).hostname or ""
                    if host not in _LOOPBACK_HOSTS:
                        route.abort()
                    else:
                        route.continue_()

                page.route("**/*", _abort_non_loopback)

                page.goto(print_url, wait_until="networkidle", timeout=30_000)
                # D-06: any data-ready value ends the wait; "error" carries /print's status.
                # (An auth-enabled /print login shell still times out to DASHBOARD-012: out of scope.)
                page.wait_for_selector("body[data-ready]", timeout=15_000)
                state = page.get_attribute("body", "data-ready")
                if state == "error":
                    raw = page.get_attribute("body", "data-error-status") or "0"
                    mapped = _map_print_error(
                        int(raw) if raw.isascii() and raw.isdigit() else 0, had_scan_id
                    )
                # Phase 222 D-18: wait for in-flight images (the colophon logo) to
                # settle before printing. A broken image is also `complete`, so a 404
                # or aborted decorative asset neither stalls nor fails the export (WR-01).
                if mapped is None:
                    try:
                        page.wait_for_function(IMAGE_SETTLE_PREDICATE, timeout=15_000)
                    except Exception:  # noqa: BLE001 - decorative; never gate the export
                        pass

                    pdf_bytes = page.pdf(
                        format="A4",
                        print_background=True,
                        margin={"top": "16mm", "bottom": "16mm", "left": "12mm", "right": "12mm"},
                    )
            finally:
                # IN-07: a dead Chromium can raise here; that must not replace the
                # response already decided above (mapped error or the PDF bytes).
                try:
                    browser.close()
                except Exception as close_exc:  # noqa: BLE001
                    logger.warning("PDF export: browser.close() failed (ignored): %s", close_exc)

        # Returned after the browser closed so the outer except cannot rewrite it.
        if mapped is not None:
            return mapped

        return Response(
            content=pdf_bytes,
            status_code=200,
            media_type="application/pdf",
            headers={"Content-Disposition": "attachment; filename=quirk-report.pdf"},
        )

    except Exception as exc:
        msg = str(exc).lower()
        # Chromium not installed → render service unavailable (503).
        _UNAVAILABLE_SIGNATURES = (
            "chromium", "executable", "no such file",
            # Render target unreachable / slow: the PDF service can't reach the /print
            # view right now — a Service-Unavailable condition, not a code fault (500).
            "net::err", "err_connection", "connection refused", "timeout", "timed out",
        )
        if any(sig in msg for sig in _UNAVAILABLE_SIGNATURES):
            return Response(
                content=json.dumps({"detail": format_error("DASHBOARD-012")}).encode(),
                status_code=503,
                media_type="application/json",
            )
        return Response(
            content=json.dumps({"detail": format_error("DASHBOARD-013")}).encode(),
            status_code=500,
            media_type="application/json",
        )
