"""Phase 142 (CVE-02) — CVE snapshot staleness gate, override, and CLI smoke tests.

Mirrors tests/test_qramm_staleness.py 1:1 with cve names substituted (D-09/D-10/D-12).
This file fails RED until quirk.scanner.hw_cve exists (Wave 1).
"""
from __future__ import annotations

import datetime
import os

import pytest

from tests.cli_helpers import run_cli


# ---------------- CVE-02: table shape ----------------

def test_cve_table_meta_shape() -> None:
    from quirk.scanner.hw_cve import CVE_TABLE_META, STALENESS_THRESHOLD_DAYS

    required_keys = {"last_verified", "source"}
    assert required_keys.issubset(CVE_TABLE_META.keys()), (
        f"CVE_TABLE_META missing required keys: "
        f"{required_keys - set(CVE_TABLE_META.keys())}"
    )

    # last_verified must be a parseable ISO date.
    datetime.date.fromisoformat(CVE_TABLE_META["last_verified"])

    assert isinstance(STALENESS_THRESHOLD_DAYS, int)
    assert STALENESS_THRESHOLD_DAYS == 30  # D-09: shorter than QRAMM's 90


# ---------------- CVE-02: staleness gate + boundary math ----------------

def _check_staleness(today: datetime.date) -> int:
    from quirk.scanner.hw_cve import CVE_TABLE_META
    last_verified = datetime.date.fromisoformat(CVE_TABLE_META["last_verified"])
    return (today - last_verified).days


def test_cve_table_not_stale() -> None:
    """Production gate: with no override, current CVE_TABLE_META must be FRESH."""
    from quirk.scanner.hw_cve import CVE_TABLE_META, STALENESS_THRESHOLD_DAYS

    override = os.environ.get("QUIRK_CI_STALENESS_OVERRIDE_DATE")
    today = (
        datetime.date.fromisoformat(override)
        if override
        else datetime.date.today()
    )
    age = _check_staleness(today)
    assert age <= STALENESS_THRESHOLD_DAYS, (
        f"CVE_TABLE_META.last_verified is {age} days old "
        f"(>{STALENESS_THRESHOLD_DAYS}). Re-verify against NVD and bump "
        f"last_verified in quirk/scanner/hw_cve.py."
    )


def test_cve_staleness_boundary_30_days_not_stale() -> None:
    """Exactly 30 days old is NOT stale (strict `>`)."""
    from quirk.scanner.hw_cve import (
        CVE_TABLE_META, STALENESS_THRESHOLD_DAYS, is_cve_table_stale,
    )
    last_verified = datetime.date.fromisoformat(CVE_TABLE_META["last_verified"])
    fake_today = last_verified + datetime.timedelta(days=STALENESS_THRESHOLD_DAYS)
    assert is_cve_table_stale(today=fake_today) is False


def test_cve_staleness_boundary_31_days_is_stale() -> None:
    """31 days old IS stale."""
    from quirk.scanner.hw_cve import (
        CVE_TABLE_META, STALENESS_THRESHOLD_DAYS, is_cve_table_stale,
    )
    last_verified = datetime.date.fromisoformat(CVE_TABLE_META["last_verified"])
    fake_today = last_verified + datetime.timedelta(days=STALENESS_THRESHOLD_DAYS + 1)
    assert is_cve_table_stale(today=fake_today) is True


# ---------------- CVE-02/D-10: CLI smoke tests ----------------

def test_cve_status_cli_smoke_fresh() -> None:
    """Subprocess `python run_scan.py cve status` exits 0 (FRESH) with the
    current CVE_TABLE_META, when not overridden."""
    env = dict(os.environ)
    env.pop("QUIRK_CI_STALENESS_OVERRIDE_DATE", None)
    result = run_cli(["cve", "status"], timeout=15, env=env)
    assert result.returncode == 0, (
        f"exit={result.returncode} stdout={result.stdout!r} "
        f"stderr={result.stderr!r}"
    )
    assert "FRESH" in result.stdout


def test_cve_status_cli_smoke_stale_via_override() -> None:
    """OVERRIDE_DATE forces STALE -> CLI exits 1, stdout contains 'STALE'."""
    from quirk.scanner.hw_cve import CVE_TABLE_META
    last_verified = datetime.date.fromisoformat(CVE_TABLE_META["last_verified"])
    fake_today = (
        last_verified + datetime.timedelta(days=100)
    ).isoformat()

    env = dict(os.environ)
    env["QUIRK_CI_STALENESS_OVERRIDE_DATE"] = fake_today
    result = run_cli(["cve", "status"], timeout=15, env=env)
    assert result.returncode == 1, (
        f"expected exit=1 (STALE), got exit={result.returncode}; "
        f"stdout={result.stdout!r} stderr={result.stderr!r}"
    )
    assert "STALE" in result.stdout


# ---------------- Phase 253 HWSURF-03 (D-09, A-08): JSON verdict == exit ----------------
#
# Both dates derive from CVE_TABLE_META, never the real clock. Two legs are
# needed: a STALE leg alone only catches the defect while the real catalog is
# fresh, a FRESH leg alone only while it is stale (253-RESEARCH Pitfall 7).


def _cve_override_dates() -> tuple[datetime.date, datetime.date]:
    from quirk.scanner.hw_cve import CVE_TABLE_META, STALENESS_THRESHOLD_DAYS
    last_verified = datetime.date.fromisoformat(CVE_TABLE_META["last_verified"])
    stale_day = last_verified + datetime.timedelta(days=STALENESS_THRESHOLD_DAYS + 1)
    return last_verified, stale_day


def _run_cve_status_json(override: datetime.date):
    import json

    env = dict(os.environ)
    env["QUIRK_CI_STALENESS_OVERRIDE_DATE"] = override.isoformat()
    result = run_cli(["cve", "status", "--format", "json"], timeout=15, env=env)
    payload = json.loads(result.stdout)
    return result, payload


def test_cve_status_json_verdict_matches_exit_when_override_stale() -> None:
    _, stale_day = _cve_override_dates()
    result, payload = _run_cve_status_json(stale_day)
    assert payload["verdict"] == "STALE", (
        f"override={stale_day} should be STALE; JSON said {payload['verdict']!r}"
    )
    assert result.returncode == 1, (
        f"exit={result.returncode} stderr={result.stderr!r}"
    )


def test_cve_status_json_verdict_matches_exit_when_override_fresh() -> None:
    fresh_day, _ = _cve_override_dates()
    result, payload = _run_cve_status_json(fresh_day)
    assert payload["verdict"] == "FRESH", (
        f"override={fresh_day} should be FRESH; JSON said {payload['verdict']!r}"
    )
    assert result.returncode == 0, (
        f"exit={result.returncode} stderr={result.stderr!r}"
    )


def test_status_report_json_uses_given_today(capsys) -> None:
    import json

    from quirk.scanner.hw_cve import status_report

    fresh_day, stale_day = _cve_override_dates()
    status_report("json", today=stale_day)
    assert json.loads(capsys.readouterr().out)["verdict"] == "STALE"
    status_report("json", today=fresh_day)
    assert json.loads(capsys.readouterr().out)["verdict"] == "FRESH"


# ---------------- Phase 259 D-11: per-entry dates, table date = min() ----------------


def test_cve_table_meta_last_verified_is_min_of_entries() -> None:
    """``CVE_TABLE_META["last_verified"]`` is COMPUTED as the oldest per-entry
    attestation (mirrors tests/test_hardware_staleness.py's min() rule) and
    stays a literal in hw_cve.py. One entry's re-verification can never make
    the gate read greener than the weakest unverified entry."""
    from quirk.scanner.hw_cve import CVE_TABLE, CVE_TABLE_META

    entry_dates = {
        entry["cve_id"]: datetime.date.fromisoformat(entry["last_verified"])
        for entries in CVE_TABLE.values()
        for entry in entries
    }
    expected = min(entry_dates.values())
    observed = datetime.date.fromisoformat(CVE_TABLE_META["last_verified"])
    weakest = sorted(k for k, d in entry_dates.items() if d == expected)
    assert observed == expected, (
        f"CVE_TABLE_META['last_verified'] is {observed.isoformat()} but the "
        f"oldest per-entry attestation is {expected.isoformat()} (held by: "
        f"{', '.join(weakest)}). The table date is min() of the entries' own "
        f"last_verified and is never bumped independently (Phase 259 D-11)."
    )
