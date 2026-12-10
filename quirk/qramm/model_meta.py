"""QRAMM model staleness metadata — Phase 51.

Mirrors quirk/compliance/__init__.py staleness pattern (Phase 49 COMPLY-08).
STALENESS_THRESHOLD_DAYS is 90 (shorter than compliance's 365) because the
CSNP QRAMM toolkit is an active open-source project and the catalog should
be re-verified quarterly.

Source: github.com/csnp/qramm (MIT License).
The CLI surface (quirk qramm status) is Phase 55 (QRAMM-07) — not built here.
"""
from __future__ import annotations

import datetime

# Per QRAMM-06 — quarterly re-verification cadence for an active open-source model.
# See CLAUDE.md "Staleness Review Cadence" for the bump procedure.
STALENESS_THRESHOLD_DAYS: int = 90

# Re-verified 2026-10-29 (235-11): qramm.org lists 4 dimensions (CVI, SGRM, DPE,
# ITR), 12 practices and 120 questions; csnp/qramm
# framework/Complete_QRAMM_Questions.md carries the same 120 question texts
# (2 differ only in a curly apostrophe / a missing '?').
# 2026-12-09: re-verified against qramm.org and csnp/qramm (261-01): still 4
# dimensions, 12 practices, 120 questions; same 2 punctuation-only
# differences; no corrections.
QRAMM_MODEL = {
    "qramm_version": "1.0",
    "last_verified": "2026-12-09",
    "source_url": "https://qramm.org",
    "github_url": "https://github.com/csnp/qramm",
    "license": "MIT",
}


def is_qramm_model_stale(today: datetime.date | None = None) -> bool:
    """Phase 74-03 D-11 (WR-12): public helper centralizing QRAMM catalog
    staleness math.

    Returns True when the catalog has not been re-verified within
    ``STALENESS_THRESHOLD_DAYS`` (90) days of ``today`` (default: ``today()``).
    Boundary: ``age > STALENESS_THRESHOLD_DAYS`` (strict greater-than), so
    exactly 90 days is NOT stale.

    Uses nested ``QRAMM_MODEL["last_verified"]`` access (no module-level
    ``LAST_VERIFIED`` constant) per RESEARCH C-6 + user input override.

    Phase 75 (QWARN-04) wires this into ``quirk doctor``.
    """
    reference = today or datetime.date.today()
    last_verified = datetime.date.fromisoformat(QRAMM_MODEL["last_verified"])
    age = (reference - last_verified).days
    return age > STALENESS_THRESHOLD_DAYS
