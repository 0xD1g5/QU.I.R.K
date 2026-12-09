"""Phase 142 CVE-02: `quirk cve status` CLI entrypoint.

Mirrors `quirk qramm status` (quirk/cli/qramm_cmd.py) and `quirk compliance
status` (quirk/compliance/__init__.py:status_report) — third instance of the
one-catalog-one-command precedent. Reads CVE_TABLE_META from
quirk.scanner.hw_cve, computes days remaining against
STALENESS_THRESHOLD_DAYS, prints a table whose header includes "CVE", and
exits 0 if FRESH or 1 if STALE. The reference date (real clock or
QUIRK_CI_STALENESS_OVERRIDE_DATE) is resolved once and drives both the printed
verdict and the exit code, in text and JSON format alike (Phase 253 HWSURF-03).

Per Phase 51 DEBT-01, no datetime.utcnow() — use datetime.date.today() for
date-only arithmetic.
"""
from __future__ import annotations

import datetime
import logging
import sys

from quirk.scanner.hw_cve import (
    CVE_TABLE_META,
    STALENESS_THRESHOLD_DAYS,
    print_entry_table,
    status_report,
)
from quirk.util.staleness import resolve_today

logger = logging.getLogger(__name__)


def _resolve_today() -> datetime.date:
    """Return datetime.date.today(), or the override date when
    QUIRK_CI_STALENESS_OVERRIDE_DATE is set in the environment.

    Override semantics match the pytest gate (tests/test_cve_staleness.py)
    so `QUIRK_CI_STALENESS_OVERRIDE_DATE=2026-09-01 quirk cve status` and the
    corresponding pytest run agree on the verdict.

    Malformed override values are logged and the function falls back to
    datetime.date.today() rather than raising (mirrors qramm_cmd._resolve_today,
    T-142-05).
    """
    return resolve_today("CVE cmd", logger)


def run_cve_status(fmt: str = "text") -> None:
    """Print CVE snapshot staleness and exit 0 (FRESH) or 1 (STALE).

    ``fmt`` is ``"text"`` (the staleness table, then the per-entry table with
    one row per affected branch, Phase 259 D-06) or ``"json"`` (delegates to
    ``hw_cve.status_report`` with the resolved date). Argument parsing lives in
    ``run_scan.py`` (Phase 231 QRAMM-20): argparse validates ``--format``
    against ``{text,json}`` and accepts both ``--format json`` and
    ``--format=json``.

    The date is resolved once, before anything is printed, and the same value
    feeds the JSON verdict and the exit code (Phase 253 HWSURF-03: the JSON
    verdict used to read the real clock while the exit honoured the override).
    """
    today = _resolve_today()
    if fmt == "json":
        status_report("json", today=today)
        last_verified = datetime.date.fromisoformat(
            CVE_TABLE_META["last_verified"]
        )
        age = (today - last_verified).days
        fresh = age <= STALENESS_THRESHOLD_DAYS
        sys.exit(0 if fresh else 1)

    last_verified = datetime.date.fromisoformat(CVE_TABLE_META["last_verified"])
    age = (today - last_verified).days
    days_remaining = STALENESS_THRESHOLD_DAYS - age
    fresh = age <= STALENESS_THRESHOLD_DAYS
    verdict = "FRESH" if fresh else "STALE"

    print(
        f"{'CVE Source':<16} {'Last Verified':<14} "
        f"{'Days Remaining':<16} Status"
    )
    print("-" * 70)
    print(
        f"{CVE_TABLE_META['source']:<16} "
        f"{CVE_TABLE_META['last_verified']:<14} "
        f"{days_remaining:<16} "
        f"{verdict}"
    )
    # Phase 259 D-06: list each catalog entry, one row per affected branch
    # (the same table ``status_report("text")`` prints).
    print()
    print_entry_table()

    sys.exit(0 if fresh else 1)
