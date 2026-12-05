"""Phase 251-04 (D-13, D-14, A-01): ``GET /api/doctor``.

Routes
------
GET /api/doctor  -- runs the same checks as ``quirk doctor`` server-side and
                    returns plain-text rows plus a UTC ``checked_at``.

Auth (D-14): the router is gated by ``require_auth``. Read-only diagnostics are
never served unauthenticated because the detail strings expose server internals
(paths, versions, binary locations). GET, so no CSRF; no admin token needed.
The route reads the server's own ``QUIRK_CONFIG_PATH`` (never ``./config.yaml``
when it is set) and skips the dashboard self-probe (``in_server=True``).
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from quirk.cli.doctor_cmd import collect_checks
from quirk.dashboard.api.middleware.auth import require_auth
from quirk.dashboard.api.schemas import DoctorCheckOut, DoctorResponse

router = APIRouter(dependencies=[Depends(require_auth)])


@router.get("/doctor", response_model=DoctorResponse)
def get_doctor() -> DoctorResponse:
    """GET /api/doctor -- structured health checks (sync: runs in the threadpool)."""
    rows = collect_checks(os.environ.get("QUIRK_CONFIG_PATH", "./config.yaml"), in_server=True)
    return DoctorResponse(
        checks=[
            DoctorCheckOut(
                name=r.name,
                status=r.status,
                detail=r.detail,
                remediation=r.remediation,
                informational=r.informational,
            )
            for r in rows
        ],
        checked_at=datetime.now(timezone.utc),
    )
