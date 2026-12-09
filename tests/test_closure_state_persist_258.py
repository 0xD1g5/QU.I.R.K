"""Phase 258 Plan 05 (CAL-05, D-10 / A-04): compute_closure persists the
scan-level closure outcome in scan_closure_state, inside its own session.

reason_key is the counter key the run returned (``refused_no_prior``,
``refused_<reason>`` from scans_are_comparable, ``refused_missing_snapshot``),
or NULL when closure ran comparably. The broad exception path writes no row:
an absent row reads "closure state was not recorded", never "comparable".
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from quirk.db import get_session, init_db
from quirk.intelligence import closure as closure_mod
from quirk.intelligence.closure import compute_closure
from quirk.intelligence.closure_disclosure import (
    _SCAN_LEVEL_REFUSAL_KEYS,
    closure_refusal_from_counters,
    closure_refusal_from_reason_key,
)
from quirk.models import (
    RemediationItem,
    RemediationItemFingerprint,
    ScanClosureState,
    ScanScopeSignature,
)
from tests.test_closure_verification import (
    CURRENT_SCAN_ID,
    HEALTHY_TLS,
    _seed_two_scans,
)


def _state(db_path, scan_run_id=CURRENT_SCAN_ID):
    """(row present, reason_key) for the scan."""
    with get_session(db_path) as s:
        row = s.get(ScanClosureState, scan_run_id)
        return (row is not None, row.reason_key if row is not None else None)


def _only_current_signature(tmp_path):
    db_path = str(tmp_path / "quirk.db")
    init_db(db_path)
    with get_session(db_path) as s:
        s.add(ScanScopeSignature(
            scan_run_id=CURRENT_SCAN_ID,
            signature_version="2.0.0",
            digest="digest-a",
            target_set_digest="tsd-a",
            probe_health_json=json.dumps(HEALTHY_TLS),
            created_at=datetime.now(timezone.utc),
        ))
        s.commit()
    return db_path


def _no_snapshot(tmp_path):
    db_path = _seed_two_scans(tmp_path)
    with get_session(db_path) as s:
        s.query(RemediationItemFingerprint).filter(
            RemediationItemFingerprint.scan_run_id == CURRENT_SCAN_ID
        ).delete()
        s.query(RemediationItem).filter(
            RemediationItem.scan_run_id == CURRENT_SCAN_ID
        ).delete()
        s.commit()
    return db_path


_CASES = {
    "refused_no_prior": _only_current_signature,
    "refused_scope_mismatch": lambda p: _seed_two_scans(p, current_digest="digest-b"),
    "refused_missing_signature": lambda p: _seed_two_scans(p, include_current_signature=False),
    "refused_signature_version_gap": lambda p: _seed_two_scans(
        p, prior_signature_version="1.0.0", prior_target_set_digest=None,
    ),
    "refused_missing_snapshot": _no_snapshot,
    # 258 review IN-05: a v2 prior signature with no target-set digest.
    "refused_missing_target_set_digest": lambda p: _seed_two_scans(
        p, prior_target_set_digest=None,
    ),
}


@pytest.mark.parametrize("expected_key", sorted(_CASES))
def test_each_refusal_persists_its_counter_key(tmp_path, expected_key):
    db_path = _CASES[expected_key](tmp_path)
    counters = compute_closure(db_path, CURRENT_SCAN_ID)

    assert counters[expected_key] == 1
    assert _state(db_path) == (True, expected_key)


def test_comparable_pair_persists_null_reason(tmp_path):
    db_path = _seed_two_scans(tmp_path)
    counters = compute_closure(db_path, CURRENT_SCAN_ID)

    assert counters["closed"] == 1
    assert _state(db_path) == (True, None)


def test_rerun_overwrites_one_row(tmp_path):
    db_path = _seed_two_scans(tmp_path)
    compute_closure(db_path, CURRENT_SCAN_ID)
    compute_closure(db_path, CURRENT_SCAN_ID)
    with get_session(db_path) as s:
        assert s.query(ScanClosureState).count() == 1


def test_exception_in_success_path_writes_no_row(tmp_path, monkeypatch):
    """T-258-11: a failed computation leaves no row (read as 'not recorded'),
    and the returned counters stay the zeroed ones, as before 258."""
    db_path = _seed_two_scans(tmp_path)

    def _boom(*a, **k):
        raise RuntimeError("closure exploded mid-computation")

    monkeypatch.setattr(closure_mod, "_load_probe_health", _boom)
    counters = compute_closure(db_path, CURRENT_SCAN_ID)

    assert counters == closure_mod._zero_counters()
    assert _state(db_path) == (False, None)


@pytest.mark.parametrize(
    "expected_key", [k for k in sorted(_CASES) if k in _SCAN_LEVEL_REFUSAL_KEYS]
)
def test_persisted_key_gives_the_same_statement_as_the_counters(tmp_path, expected_key):
    """D-10: the dashboard's sentence (from the stored key) equals the report's
    (from the returned counters) for each scan-level refusal."""
    db_path = _CASES[expected_key](tmp_path)
    counters = compute_closure(db_path, CURRENT_SCAN_ID)
    _, reason_key = _state(db_path)

    from_key = closure_refusal_from_reason_key(reason_key)
    assert from_key, "a scan-level refusal must produce a statement"
    assert from_key == closure_refusal_from_counters(counters)


def test_missing_snapshot_key_has_no_scan_level_statement(tmp_path):
    """refused_missing_snapshot is stored truthfully but is not one of the
    writer's scan-level refusal keys; both builders agree it gives no sentence."""
    db_path = _no_snapshot(tmp_path)
    counters = compute_closure(db_path, CURRENT_SCAN_ID)
    _, reason_key = _state(db_path)

    assert reason_key == "refused_missing_snapshot"
    assert closure_refusal_from_reason_key(reason_key) == {}
    assert closure_refusal_from_counters(counters) == {}


@pytest.mark.parametrize("expected_key", sorted(_CASES))
def test_refusal_survives_a_failed_state_write(tmp_path, monkeypatch, caplog, expected_key):
    """258 review WR-02: the scan_closure_state write is disclosure bookkeeping.

    If it fails (e.g. ``database is locked`` while the dashboard holds a write),
    the returned counters must still carry the refusal, so the CLI report prints
    the refusal sentence and never falls through to a burndown table (D-09).
    The failure is logged and no row is left behind ("not recorded")."""
    import sqlite3

    db_path = _CASES[expected_key](tmp_path)

    def _locked(*a, **k):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(closure_mod, "record_closure_state", _locked)
    with caplog.at_level("ERROR", logger=closure_mod.logger.name):
        counters = compute_closure(db_path, CURRENT_SCAN_ID)

    assert counters[expected_key] == 1
    assert counters != closure_mod._zero_counters()
    if expected_key in _SCAN_LEVEL_REFUSAL_KEYS:
        assert closure_refusal_from_counters(counters), "the report must print the refusal"
    assert any(
        "could not persist" in r.getMessage() and expected_key in r.getMessage()
        for r in caplog.records
    ), [r.getMessage() for r in caplog.records]
    assert _state(db_path) == (False, None)
