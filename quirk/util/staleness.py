"""Reference-date resolution for the catalog status commands.

``QUIRK_CI_STALENESS_OVERRIDE_DATE`` moves "today" for ``quirk qramm status``,
``quirk cve status``, ``quirk compliance cmvp status`` and ``quirk compliance
status`` so they all report the verdict that date would give (Phase 243
GUIDE-03, D-08). The CI staleness gates do not read it.

Dependency-free on purpose (stdlib only).
"""
from __future__ import annotations

import datetime
import logging
import os

OVERRIDE_ENV = "QUIRK_CI_STALENESS_OVERRIDE_DATE"

logger = logging.getLogger(__name__)


def resolve_today(
    label: str, log: logging.Logger | None = None,
) -> datetime.date:
    """Return the override date when set and valid, else datetime.date.today().

    A malformed override is logged as ``"<label> env override invalid: <err>"``
    on ``log`` (default: this module's logger) and falls back to the real
    date rather than raising (Phase 75 WR-14 / D-15 semantics).
    """
    override = os.environ.get(OVERRIDE_ENV)
    if override:
        try:
            return datetime.date.fromisoformat(override)
        except (ValueError, KeyError) as e:
            (log or logger).warning("%s env override invalid: %s", label, e)
    return datetime.date.today()
