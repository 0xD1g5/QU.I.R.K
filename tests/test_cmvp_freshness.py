"""Phase 81 CMVP-02 — 90-day staleness CI gate for cmvp_cache.json.

Mirrors tests/test_qramm_staleness.py:41-81 verbatim, swapping QRAMM_MODEL for
the lazy ``quirk.compliance.cmvp._load_cache()`` accessor.

Boundary: strict greater-than 90 days = STALE (exactly 90 days = FRESH).
The CI fail message format is locked by CONTEXT Area 4:
``CMVP cache STALE: last_verified=YYYY-MM-DD ({N} days old). Re-verify by hand
against {source_url}, then edit last_verified and commit with message
"chore: re-verify CMVP catalog (YYYY-MM-DD)". Never run
`quirk compliance cmvp refresh` to re-verify.`` (Phase 243 D-02: refresh
corrupted this cache once, RVW-022.)

Honors ``QUIRK_CI_STALENESS_OVERRIDE_DATE`` for CI simulation (matches the
shared override semantics used by QRAMM / compliance / error-code gates).
"""
from __future__ import annotations

import datetime
import os


def _cache():
    from quirk.compliance.cmvp import _load_cache
    return _load_cache()


def _staleness_days(today: datetime.date) -> int:
    last_verified = datetime.date.fromisoformat(_cache()["last_verified"])
    return (today - last_verified).days


def _stale_message(cache: dict, age: int, today: datetime.date) -> str:
    """Return the CI gate's failure text (shared by the live gate and the
    reconstructed-message test so the two can never drift apart)."""
    return (
        f"CMVP cache STALE: last_verified={cache['last_verified']} "
        f"({age} days old). Re-verify by hand against "
        f"{cache['source_url']}, then edit last_verified and commit with "
        f"message \"chore: re-verify CMVP catalog "
        f"({today.isoformat()})\". Never run "
        f"`quirk compliance cmvp refresh` to re-verify."
    )


def test_cmvp_cache_shape() -> None:
    """CMVP cache must expose the keys the staleness gate cites in its message."""
    from quirk.compliance.cmvp import STALENESS_THRESHOLD_DAYS

    cache = _cache()
    for key in ("last_verified", "source_url", "modules"):
        assert key in cache, f"cmvp_cache.json missing required key {key!r}"
    # ISO date parseable
    datetime.date.fromisoformat(cache["last_verified"])
    assert isinstance(STALENESS_THRESHOLD_DAYS, int)
    assert STALENESS_THRESHOLD_DAYS == 90


def test_cmvp_cache_not_stale() -> None:
    """Production gate: with no override, current cmvp_cache.json must be FRESH.

    If this fails in CI:
        CMVP cache STALE: last_verified=YYYY-MM-DD (N days old).
        Re-verify by hand against {source_url}, then edit last_verified
        and commit with message "chore: re-verify CMVP catalog (YYYY-MM-DD)".
        Never run `quirk compliance cmvp refresh` to re-verify.
    """
    from quirk.compliance.cmvp import STALENESS_THRESHOLD_DAYS

    cache = _cache()
    override = os.environ.get("QUIRK_CI_STALENESS_OVERRIDE_DATE")
    today = (
        datetime.date.fromisoformat(override)
        if override
        else datetime.date.today()
    )
    age = _staleness_days(today)
    assert age <= STALENESS_THRESHOLD_DAYS, _stale_message(
        cache, age, datetime.date.today()
    )


def test_cmvp_staleness_override_fresh() -> None:
    """OVERRIDE_DATE = last_verified + 30 days → FRESH (age ≤ 90)."""
    from quirk.compliance.cmvp import STALENESS_THRESHOLD_DAYS

    last_verified = datetime.date.fromisoformat(_cache()["last_verified"])
    fake_today = last_verified + datetime.timedelta(days=30)
    age = (fake_today - last_verified).days
    assert age <= STALENESS_THRESHOLD_DAYS


def test_cmvp_staleness_override_stale() -> None:
    """OVERRIDE_DATE = last_verified + 95 days → STALE (age > 90)."""
    from quirk.compliance.cmvp import STALENESS_THRESHOLD_DAYS

    last_verified = datetime.date.fromisoformat(_cache()["last_verified"])
    fake_today = last_verified + datetime.timedelta(days=95)
    age = (fake_today - last_verified).days
    assert age > STALENESS_THRESHOLD_DAYS


def test_cmvp_fail_message_cites_source_url() -> None:
    """The remediation message MUST reference the cache's source_url so an
    operator hit by a CI failure can act without grep-spelunking."""
    from quirk.compliance.cmvp import STALENESS_THRESHOLD_DAYS

    cache = _cache()
    last_verified = datetime.date.fromisoformat(cache["last_verified"])
    fake_today = last_verified + datetime.timedelta(
        days=STALENESS_THRESHOLD_DAYS + 5
    )
    age = (fake_today - last_verified).days
    # Build the exact message the gate would emit.
    msg = _stale_message(cache, age, fake_today)
    assert "STALE" in msg
    assert cache["source_url"] in msg
    assert str(age) in msg
    # Phase 243 D-02: the gate must send maintainers to hand re-verification,
    # never to `cmvp refresh` (RVW-022 corrupted the cache that way).
    assert "quirk compliance cmvp refresh" not in msg.split("Never run")[0]
    assert "by hand" in msg
    assert "last_verified" in msg


# ---------------------------------------------------------------------------
# Phase 263 D-14: Active certificate sunset gate (names contain "freshness"
# so the staleness workflow's `-k "staleness or freshness"` selects them).
# ---------------------------------------------------------------------------

def _effective_today() -> datetime.date:
    from quirk.util.staleness import resolve_today
    return resolve_today("CMVP sunset")


def test_cmvp_active_sunset_not_passed_freshness() -> None:
    """No Active certificate may carry a sunset_date before today."""
    from quirk.compliance.cmvp import lapsed_active_certificates

    today = _effective_today()
    lapsed = lapsed_active_certificates(today)
    assert lapsed == [], (
        f"CMVP Active certificates past their sunset_date as of "
        f"{today.isoformat()}: {lapsed}. Re-verify each certificate on CSRC "
        f"by hand (status may now be Historical) and edit "
        f"quirk/compliance/cmvp_cache.json. Never run "
        f"`quirk compliance cmvp refresh` to re-verify."
    )


def test_cmvp_active_sunset_override_trips_freshness(monkeypatch) -> None:
    """The day after the earliest Active sunset, the gate list is non-empty."""
    from quirk.compliance.cmvp import lapsed_active_certificates

    sunsets = [
        datetime.date.fromisoformat(m["sunset_date"])
        for m in _cache()["modules"]
        if m.get("status") == "Active" and m.get("sunset_date")
    ]
    assert sunsets, "real cache has no Active certificate with a sunset_date"
    day_after = min(sunsets) + datetime.timedelta(days=1)
    monkeypatch.setenv("QUIRK_CI_STALENESS_OVERRIDE_DATE", day_after.isoformat())
    assert lapsed_active_certificates(_effective_today()) != []
