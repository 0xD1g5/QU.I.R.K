"""Phase 81 CMVP-03/05: `quirk compliance cmvp refresh|status` CLI dispatcher.

Mirrors quirk/cli/qramm_cmd.py shape. The refresh action fetches NIST CMVP
data via quirk.compliance.cmvp.refresh_cache and routes failures through the
CMVP-REFRESH-* error codes in quirk/errors.py. The status action prints
cache freshness (text or JSON) and exits 0 (FRESH) / 1 (STALE).

v4.10-D-01: no code path here ever emits ``certified: True``. Coverage is
informational; the CMVP-07 AST gate (Plan 81-04) enforces this at CI.
"""
from __future__ import annotations

import datetime
import json
import logging
import sys

from quirk.errors import error_for
from quirk.util.staleness import resolve_today

logger = logging.getLogger(__name__)


def _resolve_today() -> datetime.date:
    """Return datetime.date.today(), or the override date when
    QUIRK_CI_STALENESS_OVERRIDE_DATE is set.

    Override semantics mirror quirk/cli/qramm_cmd.py:_resolve_today so the CLI
    and pytest gate agree on the verdict.
    """
    return resolve_today("CMVP cmd", logger)


def _emit_error(code: str, detail: str) -> None:
    """Print a formatted error line to stderr using quirk.errors registry.

    Phase 243 D-02a: looks the code up with ``error_for``. The previous body
    imported a registry name that does not exist and swallowed the ImportError, so
    the registry's Fix text was never printed.
    """
    entry = error_for(code)
    if entry is not None:
        sys.stderr.write(
            f"[{entry.code}] {entry.cause}\n"
            f"  Detail: {detail}\n"
            f"  Fix: {entry.fix}\n"
        )
        return
    sys.stderr.write(f"[{code}] {detail}\n")


def _run_refresh(comp_args) -> None:
    from quirk.compliance.cmvp import (
        refresh_cache,
        CMVPRefreshEmptyError,
        CMVPRefreshNetworkError,
        CMVPRefreshParseError,
    )
    try:
        result = refresh_cache(dry_run=getattr(comp_args, "dry_run", False))
    except CMVPRefreshNetworkError as e:
        _emit_error("CMVP-REFRESH-NETWORK", str(e))
        sys.exit(1)
    except CMVPRefreshParseError as e:
        _emit_error("CMVP-REFRESH-PARSE", str(e))
        sys.exit(1)
    except CMVPRefreshEmptyError as e:
        # Phase 243 CR-01: refresh_cache refused to write an empty cache.
        _emit_error("CMVP-REFRESH-NO-CHANGES", str(e))
        sys.exit(1)

    if getattr(comp_args, "dry_run", False):
        # result is a diff dict
        added = result.get("added", [])
        removed = result.get("removed", [])
        changed = result.get("changed", [])
        print("CMVP refresh DRY-RUN — no files written")
        print(f"  Added   ({len(added):>3}): {', '.join(added) if added else '(none)'}")
        print(f"  Removed ({len(removed):>3}): {', '.join(removed) if removed else '(none)'}")
        print(f"  Changed ({len(changed):>3}): {', '.join(changed) if changed else '(none)'}")
        kept = result.get("status_preserved", [])
        if kept:
            # 263 review WR-02: status/sunset kept from the prior cache, not re-read.
            print(f"  Status kept from prior cache, not re-read ({len(kept):>3}): {', '.join(kept)}")
        sys.exit(0)

    # result is the new cache dict
    mod_count = len(result.get("modules", []))
    last_verified = result.get("last_verified", "?")
    print(f"CMVP cache refreshed: {mod_count} modules, last_verified={last_verified}")
    sys.exit(0)


def _run_status(comp_args) -> None:
    """Print CMVP cache freshness table or JSON; exit 0 FRESH / 1 STALE."""
    from quirk.compliance.cmvp import (
        _load_cache,
        lapsed_active_certificates,
        STALENESS_THRESHOLD_DAYS,
    )
    cache = _load_cache()
    today = _resolve_today()
    last_verified = datetime.date.fromisoformat(cache["last_verified"])
    age = (today - last_verified).days
    days_remaining = STALENESS_THRESHOLD_DAYS - age
    # 263 review WR-04: an Active certificate past its sunset date is no longer
    # current. It is not counted as Active, it is named, and it makes the verdict
    # STALE until the cache is re-verified by hand on CSRC (same exit code 1).
    lapsed = lapsed_active_certificates(today)
    fresh = age <= STALENESS_THRESHOLD_DAYS and not lapsed
    verdict = "FRESH" if fresh else "STALE"
    modules = cache.get("modules", [])
    module_count = len(modules)
    # D-17: CSRC status is the attestation; a module without one counts as neither.
    active_module_count = sum(
        1 for m in modules
        if m.get("status") == "Active" and m.get("certificate_number") not in lapsed
    )
    historical_module_count = sum(1 for m in modules if m.get("status") == "Historical")

    fmt = getattr(comp_args, "format", "text")
    if fmt == "json":
        payload = {
            "schema_version": cache.get("schema_version", "1.0"),
            "last_verified": cache["last_verified"],
            "source_url": cache.get("source_url", ""),
            "module_count": module_count,
            "active_module_count": active_module_count,
            "historical_module_count": historical_module_count,
            "lapsed_active_count": len(lapsed),
            "lapsed_active_certificates": lapsed,
            "age_days": age,
            "days_remaining": days_remaining,
            "threshold_days": STALENESS_THRESHOLD_DAYS,
            "status": verdict,
        }
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"{'Last Verified':<14} {'Active':<8} {'Historical':<12} "
            f"{'Days Remaining':<16} Status"
        )
        print("-" * 60)
        print(
            f"{cache['last_verified']:<14} "
            f"{active_module_count:<8} "
            f"{historical_module_count:<12} "
            f"{days_remaining:<16} "
            f"{verdict}"
        )
        print(f"Source: {cache.get('source_url', '')}")
        if lapsed:
            print(
                f"Active certificates past their sunset date ({len(lapsed)}): "
                f"{', '.join(lapsed)}. Re-verify them by hand on CSRC."
            )

    sys.exit(0 if fresh else 1)


def run_cmvp(comp_args) -> None:
    """Dispatch `compliance cmvp <action>` to refresh or status branch."""
    action = getattr(comp_args, "cmvp_action", None)
    if action == "refresh":
        _run_refresh(comp_args)
    elif action == "status":
        _run_status(comp_args)
    else:
        sys.stderr.write(f"Unknown cmvp action: {action!r}\n")
        sys.exit(2)
