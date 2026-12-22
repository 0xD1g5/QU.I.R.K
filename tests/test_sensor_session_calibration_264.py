"""Phase 264 SENSOR-09 (D-01..D-05): each sensor session is scored with the
calibration of the FIRST MergeRun whose ``merged_at`` is on or after the
session's last sensor ``scanned_at``, never the newest run.

Before 264 every sensor session on History, Compare, the Trends timeline,
the trends report and the headline was re-scored with the newest MergeRun's
calibration, so changing the console calibration rewrote past scores
(ledger 261208-a05). The merged view (``/api/merge/latest``) keeps the
newest run (D-04).
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from quirk.intelligence.calibration import (
    resolve_merge_calibration,
    resolve_sensor_session_calibration,
)
from quirk.models import Base, MergeRun

O_R3 = {"agility_rsa_only_penalty": 30.0}


def _session():
    engine = create_engine(
        f"sqlite:///file:cal264_{uuid.uuid4().hex}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _merge(s, merged_at, profile=None, overrides=None):
    run = MergeRun(
        scan_id=merged_at.isoformat(), merged_at=merged_at, endpoint_count=1,
        sensor_count=1, calibration_profile=profile,
        calibration_overrides_json=(
            json.dumps(overrides, sort_keys=True) if overrides is not None else None
        ),
    )
    s.add(run)
    s.commit()
    return run


def _three_runs(s):
    _merge(s, datetime(2026, 12, 1, 11, 0), "strict")
    _merge(s, datetime(2026, 12, 5, 11, 0), "lenient")
    _merge(s, datetime(2026, 12, 9, 11, 0), "balanced", O_R3)


def _sensor_row(scanned_at, sensor_id="sensor-1", scan_run_id=None):
    return SimpleNamespace(
        sensor_id=sensor_id, scan_run_id=scan_run_id, scanned_at=scanned_at,
    )


# ---------------------------------------------------------------- resolver


def test_resolver_as_of_selects_first_eligible_run_not_newest():
    s = _session()
    _three_runs(s)
    assert resolve_merge_calibration(s, as_of=datetime(2026, 12, 3)) == (
        "lenient", None, True,
    )


def test_resolver_as_of_boundary_is_inclusive():
    s = _session()
    boundary = datetime(2026, 12, 5, 11, 0, 0, 123456)
    _merge(s, datetime(2026, 12, 1, 11, 0), "strict")
    _merge(s, boundary, "lenient")
    _merge(s, datetime(2026, 12, 9, 11, 0), "balanced", O_R3)
    assert resolve_merge_calibration(s, as_of=boundary) == ("lenient", None, True)


def test_resolver_as_of_equal_merged_at_goes_to_lower_id():
    s = _session()
    same = datetime(2026, 12, 5, 11, 0)
    first = _merge(s, same, "strict")
    second = _merge(s, same, "lenient")
    assert first.id < second.id
    assert resolve_merge_calibration(s, as_of=datetime(2026, 12, 4)) == (
        "strict", None, True,
    )


def test_resolver_as_of_null_first_run_never_moves_to_a_later_run():
    s = _session()
    _merge(s, datetime(2026, 12, 5, 11, 0), None)
    _merge(s, datetime(2026, 12, 9, 11, 0), "strict", O_R3)
    assert resolve_merge_calibration(s, as_of=datetime(2026, 12, 3)) == (
        "balanced", None, False,
    )


def test_resolver_as_of_after_newest_run_is_balanced_not_newest():
    s = _session()
    _three_runs(s)
    assert resolve_merge_calibration(s, as_of=datetime(2026, 12, 10)) == (
        "balanced", None, False,
    )


def test_resolver_without_as_of_keeps_newest_and_explicit_run():
    s = _session()
    _three_runs(s)
    assert resolve_merge_calibration(s) == ("balanced", O_R3, True)
    oldest = s.query(MergeRun).order_by(MergeRun.merged_at).first()
    assert resolve_merge_calibration(s, oldest) == ("strict", None, True)
    assert resolve_merge_calibration(s, merge_run=oldest) == ("strict", None, True)


# ---------------------------------------------------------------- session helper


def test_resolver_helper_takes_as_of_from_sensor_rows_only():
    s = _session()
    _three_runs(s)
    eps = [
        _sensor_row(datetime(2026, 12, 3, 10, 0)),
        # A local scan's rows in the same set: later, but not sensor-origin.
        _sensor_row(datetime(2026, 12, 8, 10, 0), sensor_id=None,
                    scan_run_id="2026-12-08T09:59:00+00:00"),
        # A row with both ids is a local row too (is_sensor_origin predicate).
        _sensor_row(datetime(2026, 12, 8, 10, 0), scan_run_id="r"),
    ]
    assert resolve_sensor_session_calibration(s, eps) == ("lenient", None, True)


def test_resolver_helper_uses_max_sensor_scanned_at():
    s = _session()
    _three_runs(s)
    eps = [
        _sensor_row(datetime(2026, 11, 30, 10, 0)),
        _sensor_row(datetime(2026, 12, 6, 10, 0), sensor_id="sensor-2"),
    ]
    # min would pick strict (12-01); max picks the 12-09 run.
    assert resolve_sensor_session_calibration(s, eps) == ("balanced", O_R3, True)


def test_resolver_helper_normalises_aware_datetime():
    s = _session()
    _three_runs(s)
    # 12-05 13:00 at +03:00 is 12-05 10:00 UTC: before the 12-05 11:00 run.
    aware = datetime(2026, 12, 5, 13, 0, tzinfo=timezone(timedelta(hours=3)))
    assert resolve_sensor_session_calibration(s, [_sensor_row(aware)]) == (
        "lenient", None, True,
    )


def test_resolver_helper_parses_iso_strings():
    s = _session()
    _three_runs(s)
    for raw in ("2026-12-05T10:00:00Z", "2026-12-05T10:00:00+00:00",
                "2026-12-05 10:00:00"):
        assert resolve_sensor_session_calibration(s, [_sensor_row(raw)]) == (
            "lenient", None, True,
        ), raw
    # An unparseable value is skipped, never raised.
    assert resolve_sensor_session_calibration(
        s, [_sensor_row("not-a-time"), _sensor_row(datetime(2026, 12, 2))],
    ) == ("lenient", None, True)


def test_resolver_helper_null_scanned_at_is_balanced():
    s = _session()
    _three_runs(s)
    assert resolve_sensor_session_calibration(s, [_sensor_row(None)]) == (
        "balanced", None, False,
    )


def test_resolver_helper_without_sensor_rows_is_balanced():
    s = _session()
    _three_runs(s)
    local = [_sensor_row(datetime(2026, 12, 3), sensor_id=None, scan_run_id="r")]
    assert resolve_sensor_session_calibration(s, local) == ("balanced", None, False)
    assert resolve_sensor_session_calibration(s, []) == ("balanced", None, False)
