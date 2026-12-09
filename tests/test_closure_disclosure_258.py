"""Phase 258 CAL-05 D-10 / A-04: one closure-refusal sentence builder.

The refusal sentence moves from quirk/reports/writer.py into the
stdlib-and-sqlalchemy-only module quirk/intelligence/closure_disclosure.py so
the report (from closure counters) and the dashboard Roadmap (from the
persisted ``scan_closure_state.reason_key``) print byte-identical text. The
writer keeps ``_closure_refusal_from_counters`` importable. Also proves the
Phase 258 API fields are additive: today's payloads still validate.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from quirk.intelligence.closure_disclosure import (
    CLOSURE_NOT_RECORDED,
    _REFUSAL_AXIS,
    _SCAN_LEVEL_REFUSAL_KEYS,
    closure_refusal_from_counters,
    closure_refusal_from_reason_key,
    record_closure_state,
)
from quirk.models import Base, ScanClosureState


def _session():
    engine = create_engine(
        f"sqlite:///file:cd258_{uuid.uuid4().hex}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


@pytest.mark.parametrize("key", _SCAN_LEVEL_REFUSAL_KEYS)
def test_reason_key_path_matches_counters_path(key):
    from_key = closure_refusal_from_reason_key(key)
    assert from_key == closure_refusal_from_counters({key: 1})
    assert from_key["statement"] == f"Closure not computed: {_REFUSAL_AXIS[key]}."
    assert from_key["reason_key"] == key


def test_every_scan_level_key_has_an_axis():
    assert set(_REFUSAL_AXIS) == set(_SCAN_LEVEL_REFUSAL_KEYS)
    assert len(_SCAN_LEVEL_REFUSAL_KEYS) == 5


def test_none_or_unknown_key_never_invents_a_sentence():
    assert closure_refusal_from_reason_key(None) == {}
    assert closure_refusal_from_reason_key("") == {}
    assert closure_refusal_from_reason_key("refused_probe") == {}
    assert closure_refusal_from_reason_key("made_up") == {}


def test_not_recorded_constant():
    assert CLOSURE_NOT_RECORDED == "Closure state was not recorded for this scan."


def test_record_closure_state_upserts_one_row():
    s = _session()
    record_closure_state(s, "scan-1", "refused_no_prior")
    s.commit()
    record_closure_state(s, "scan-1", None)
    record_closure_state(s, "scan-2", "refused_scope_mismatch")
    s.commit()
    rows = s.query(ScanClosureState).order_by(ScanClosureState.scan_run_id).all()
    assert [(r.scan_run_id, r.reason_key) for r in rows] == [
        ("scan-1", None),
        ("scan-2", "refused_scope_mismatch"),
    ]
    assert all(r.computed_at is not None for r in rows)


def test_record_closure_state_does_not_commit():
    s = _session()
    record_closure_state(s, "scan-9", "refused_no_prior")
    s.rollback()
    assert s.get(ScanClosureState, "scan-9") is None


def test_writer_reexports_the_same_function():
    from quirk.reports import writer

    assert writer._closure_refusal_from_counters is closure_refusal_from_counters
    assert writer._SCAN_LEVEL_REFUSAL_KEYS is _SCAN_LEVEL_REFUSAL_KEYS
    assert writer._REFUSAL_AXIS is _REFUSAL_AXIS


def test_closure_disclosure_module_is_framework_free():
    import pathlib

    import quirk.intelligence.closure_disclosure as mod

    src = pathlib.Path(mod.__file__).read_text(encoding="utf-8")
    assert "fastapi" not in src
    assert "quirk.dashboard" not in src
    assert "quirk.reports" not in src


# ---------------------------------------------------------------- API fields


def test_258_api_fields_are_additive_and_default():
    from quirk.dashboard.api import schemas as sc

    sub_fields = set(sc.SubScores.model_fields)
    subs = {k: 0 for k in sub_fields}

    score = sc.ScoreData(score=70, rating="GOOD", subscores=subs, drivers=[])
    # 258 review-2 IN-01: the recorded flag defaults to False (fail closed).
    assert (score.calibration_profile, score.calibration_recorded, score.calibration_note) == (
        None, False, None,
    )
    sess = sc.ScanSession(scan_id="s", scanned_at="2026-12-01T00:00:00Z", total_endpoints=1)
    assert sess.calibration_profile is None and sess.calibration_note is None
    cmp_ = sc.CompareScanSummary(scan_id="s", scanned_at="2026-12-01T00:00:00Z")
    assert cmp_.calibration_recorded is False
    point = sc.TrendSessionPoint(
        session_ts="2026-12-01T00:00:00Z", subscores=subs, finding_counts=sc.FindingCounts(),
    )
    assert point.calibration_profile is None
    trend = sc.TrendReportResponse()
    assert trend.calibration_note is None
    burndown = sc.ClosureBurndown()
    assert burndown.refusal_reason_key is None

    merge = sc.MergeLatestData(scan_id="m", score=80.0)
    assert merge.calibration_profile is None
    assert merge.calibration_recorded is False
    assert merge.calibration_note is None
    assert merge.coverage_skips == []
    assert merge.sensors_without_skip_reporting == []
    skip = sc.MergeCoverageSkip(category="liveness_skip")
    assert (skip.sensor_id, skip.segment, skip.host) == (None, None, None)
    merge2 = sc.MergeLatestData(coverage_skips=[skip], sensors_without_skip_reporting=["s1"])
    assert merge2.coverage_skips[0].category == "liveness_skip"
