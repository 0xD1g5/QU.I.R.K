"""Phase 263-01 (CBOM-06, D-02) - FIPS 140-3 approved-algorithm table staleness gate.

Mirrors tests/test_pqc_deadline_staleness.py. Every test function name here
MUST contain the substring "staleness": CI's gate step filters with
``-k "staleness or freshness"``, so a differently-named test would be listed in
the workflow and then silently never run.
"""
from __future__ import annotations

import datetime


def test_fips_approved_table_meta_shape_staleness() -> None:
    from quirk.compliance.fips_approved import FIPS_APPROVED_TABLE_META

    required_keys = {"version", "source", "source_url", "last_verified"}
    assert required_keys.issubset(FIPS_APPROVED_TABLE_META.keys()), (
        f"FIPS_APPROVED_TABLE_META missing required keys: "
        f"{required_keys - set(FIPS_APPROVED_TABLE_META.keys())}"
    )
    datetime.date.fromisoformat(FIPS_APPROVED_TABLE_META["last_verified"])
    assert FIPS_APPROVED_TABLE_META["source_url"].startswith("https://csrc.nist.gov/")


def test_fips_approved_table_not_stale_staleness() -> None:
    """Production gate: with no override, the table must be FRESH."""
    from quirk.compliance.fips_approved import (
        FIPS_APPROVED_TABLE_META,
        STALENESS_THRESHOLD_DAYS,
    )
    from quirk.util.staleness import resolve_today

    today = resolve_today("fips_approved staleness gate")
    last_verified = datetime.date.fromisoformat(FIPS_APPROVED_TABLE_META["last_verified"])
    age = (today - last_verified).days
    assert age <= STALENESS_THRESHOLD_DAYS, (
        f"FIPS_APPROVED_TABLE_META.last_verified is {age} days old "
        f"(>{STALENESS_THRESHOLD_DAYS}). Re-verify every row's basis against "
        f"{FIPS_APPROVED_TABLE_META['source_url']} (SP 800-140C/D, FIPS 140-3 IG, "
        f"SP 800-131A) and only then set last_verified in "
        f"quirk/compliance/fips_approved.py. Re-verify, never just bump "
        f"(CLAUDE.md Staleness Review Cadence)."
    )


def test_fips_approved_staleness_boundary_is_strict() -> None:
    """Exactly 365 days old is NOT stale; 366 days old IS stale (strict `>`)."""
    from quirk.compliance.fips_approved import (
        FIPS_APPROVED_TABLE_META,
        STALENESS_THRESHOLD_DAYS,
        is_fips_approved_table_stale,
    )

    last_verified = datetime.date.fromisoformat(FIPS_APPROVED_TABLE_META["last_verified"])
    fresh_boundary = last_verified + datetime.timedelta(days=STALENESS_THRESHOLD_DAYS)
    stale_boundary = last_verified + datetime.timedelta(days=STALENESS_THRESHOLD_DAYS + 1)
    assert is_fips_approved_table_stale(today=fresh_boundary) is False
    assert is_fips_approved_table_stale(today=stale_boundary) is True


def test_fips_approved_threshold_is_365_staleness() -> None:
    from quirk.compliance.fips_approved import STALENESS_THRESHOLD_DAYS

    assert isinstance(STALENESS_THRESHOLD_DAYS, int)
    assert STALENESS_THRESHOLD_DAYS == 365
