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


def resolve_cli_db_path_or_raise(explicit: Optional[str] = None) -> str:
    """Same priority as :func:`resolve_cli_db_path`, but raise instead of exit.

    The scheduler daemon (Phase 260 SECG-07, D-17) resolves the database once
    per dispatch.  ``resolve_cli_db_path`` calls ``sys.exit(2)`` on an ambiguous
    multi-DB working directory, which inside the daemon's loop would stop every
    schedule over one bad dispatch.  This variant lets the resolver's
    ``ValueError`` propagate so the daemon can record the failure on that run
    and move on, without having to catch ``SystemExit``.

    Raises:
        ValueError: several QU.I.R.K. databases exist and QUIRK_DB_PATH is unset.
    """
    if explicit:
        return explicit
    from quirk.dashboard.api.deps import _default_db_path

    return _default_db_path()
