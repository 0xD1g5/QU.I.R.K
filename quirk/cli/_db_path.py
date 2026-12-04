"""Shared CLI database-path resolution (PKG-07, Phase 247).

``schedule``, ``scheduler``, ``export`` and ``ticket`` used to carry private
``./quirk.db`` fallbacks, so a read-only ``quirk schedule list`` created a stray
``./quirk.db`` beside ``./quirk-output/quirk.db`` and made ``db migrate`` and the
dashboard refuse with "Multiple QU.I.R.K. DBs found".  They now resolve through
the same resolver as ``run_scan.py db migrate`` (Phase 244 PKG-02):
``quirk.dashboard.api.deps._default_db_path``.
"""
from __future__ import annotations

import sys
from typing import Optional


def resolve_cli_db_path(explicit: Optional[str] = None) -> str:
    """Return the database path a CLI command should use.

    Priority: an explicit argument (a path or ``:memory:``) beats
    ``_default_db_path()`` (QUIRK_DB_PATH, a single existing legacy DB, else the
    canonical ``./quirk-output/quirk.db``).  When several legacy DBs exist the
    resolver's message goes to stderr and the process exits 2 (no traceback).
    """
    if explicit:
        return explicit
    from quirk.dashboard.api.deps import _default_db_path
    from quirk.util.safe_exc import safe_str

    try:
        return _default_db_path()
    except ValueError as exc:
        print(f"error: {safe_str(exc)}", file=sys.stderr)
        sys.exit(2)
