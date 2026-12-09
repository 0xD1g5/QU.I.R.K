"""Phase 258 CAL-01 / CAL-02: one per-scan calibration resolver.

D-01: every scan records the calibration it was scored under in
``scan_calibration``. D-02: ``resolve_scan_calibration`` is the only way a
surface learns a scan's calibration. D-03: no stored row falls back to
``ScanJob.calibration`` (name only), then balanced, and the surface says
"Calibration not recorded for this scan; scored as <profile>." It never
borrows another scan's profile. D-04 / A-03: the merged view uses the
console's calibration recorded on ``MergeRun``. No new CLI flag is added.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import yaml
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from quirk.config import config_from_dict
from quirk.intelligence.calibration import (
    CALIBRATION_NOT_RECORDED_NOTE,
    VALID_PROFILES,
    calibration_from_cfg,
    calibration_note,
    load_console_calibration,
    record_scan_calibration,
    resolve_merge_calibration,
    resolve_scan_calibration,
)
from quirk.models import Base, MergeRun, ScanCalibration, ScanJob

_MINIMAL_RAW = {
    "assessment": {
        "name": "test",
        "data_classification": "internal",
        "report_owner": "tester",
        "timezone": "UTC",
    },
    "scan": {"timeout_seconds": 5, "concurrency": 200, "ports_tls": [443]},
    "targets": {"fqdns": [], "cidrs": [], "include_ips": [], "exclude_ips": []},
    "output": {"directory": "/tmp/quirk-test", "db_path": "/tmp/quirk-test.db"},
}


def _session():
    engine = create_engine(
        f"sqlite:///file:cal258_{uuid.uuid4().hex}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _now():
    return datetime.now(timezone.utc)


def _row(s, scan_run_id, profile, overrides_json):
    s.add(ScanCalibration(
        scan_run_id=scan_run_id, profile=profile,
        overrides_json=overrides_json, recorded_at=_now(),
    ))
    s.commit()


def _job(s, scan_run_id, calibration):
    s.add(ScanJob(
        job_id=str(uuid.uuid4()), status="completed", target="t", profile="standard",
        calibration=calibration, scan_run_id=scan_run_id,
    ))
    s.commit()


# ---------------------------------------------------------------- resolver


def test_stored_row_wins_and_is_recorded():
    s = _session()
    _row(s, "scan-A", "strict", json.dumps({"some_weight": 2.5}))
    _job(s, "scan-A", "lenient")  # the stored row beats the job's name (M1)
    assert resolve_scan_calibration(s, "scan-A") == ("strict", {"some_weight": 2.5}, True)
    assert calibration_note("strict", True) is None


def test_no_row_falls_back_to_scanjob_name_only():
    s = _session()
    _job(s, "scan-B", "lenient")
    assert resolve_scan_calibration(s, "scan-B") == ("lenient", None, False)
    assert calibration_note("lenient", False) == (
        "Calibration not recorded for this scan; scored as lenient."
    )


def test_no_row_no_job_or_none_id_is_balanced():
    s = _session()
    assert resolve_scan_calibration(s, "scan-missing") == ("balanced", None, False)
    assert resolve_scan_calibration(s, None) == ("balanced", None, False)


def test_invalid_scanjob_calibration_is_balanced():
    s = _session()
    _job(s, "scan-X", "extreme")
    assert resolve_scan_calibration(s, "scan-X") == ("balanced", None, False)


def test_one_scans_row_never_answers_for_another():
    s = _session()
    _row(s, "scan-A", "strict", json.dumps({"w": 1}))
    assert resolve_scan_calibration(s, "scan-B") == ("balanced", None, False)


def test_malformed_overrides_json_falls_back_without_raising():
    s = _session()
    _row(s, "scan-M", "strict", "{not json")
    assert resolve_scan_calibration(s, "scan-M") == ("strict", None, False)
    _row(s, "scan-L", "strict", json.dumps([1, 2]))  # valid JSON, not an object
    assert resolve_scan_calibration(s, "scan-L") == ("strict", None, False)


def test_corrupt_stored_profile_is_not_recorded_and_drops_its_overrides():
    """258 review IN-04: a stored row whose profile is not a valid profile is a
    corrupt record. It is treated as not recorded: balanced, NO overrides (the
    note says only "scored as balanced", so the score must be exactly that)."""
    s = _session()
    _row(s, "scan-Q", "extreme", json.dumps({"identity_expired_ratio": 40.0}))
    profile, overrides, recorded = resolve_scan_calibration(s, "scan-Q")
    assert (profile, overrides, recorded) == ("balanced", None, False)
    assert calibration_note(profile, recorded) == (
        "Calibration not recorded for this scan; scored as balanced."
    )


def test_corrupt_stored_profile_falls_through_to_the_scan_job_step():
    """258 review-2 IN-02: D-03's order is stored row -> ScanJob.calibration
    (exact scan_run_id) -> balanced. A corrupt stored row is not a record, so
    the resolver continues to the job step rather than jumping to balanced."""
    s = _session()
    _row(s, "scan-Q2", "extreme", json.dumps({"identity_expired_ratio": 40.0}))
    _job(s, "scan-Q2", "strict")
    # A prefix-sharing job for another run is never matched.
    _job(s, "scan-Q2-other", "lenient")
    s.commit()
    profile, overrides, recorded = resolve_scan_calibration(s, "scan-Q2")
    assert (profile, overrides, recorded) == ("strict", None, False)
    assert calibration_note(profile, recorded) == (
        "Calibration not recorded for this scan; scored as strict."
    )


def test_note_template_constant():
    assert CALIBRATION_NOT_RECORDED_NOTE == (
        "Calibration not recorded for this scan; scored as {profile}."
    )
    assert VALID_PROFILES == ("strict", "balanced", "lenient")


# ---------------------------------------------------------------- recorder


def test_record_upserts_one_row_with_sorted_keys():
    s = _session()
    record_scan_calibration(s, "scan-R", "strict", {"b": 1, "a": 2})
    s.commit()
    record_scan_calibration(s, "scan-R", "lenient", {"z": 1, "c": 3})
    s.commit()
    rows = s.query(ScanCalibration).filter_by(scan_run_id="scan-R").all()
    assert len(rows) == 1
    assert rows[0].profile == "lenient"
    assert rows[0].overrides_json == '{"c": 3, "z": 1}'
    assert rows[0].recorded_at is not None
    assert resolve_scan_calibration(s, "scan-R") == ("lenient", {"c": 3, "z": 1}, True)


def test_record_empty_or_none_overrides_store_null():
    s = _session()
    record_scan_calibration(s, "scan-E", "balanced", {})
    record_scan_calibration(s, "scan-N", "balanced", None)
    s.commit()
    for sid in ("scan-E", "scan-N"):
        assert s.get(ScanCalibration, sid).overrides_json is None
        assert resolve_scan_calibration(s, sid) == ("balanced", None, True)


def test_calibration_from_cfg():
    raw = dict(_MINIMAL_RAW, intelligence={
        "profile": "strict", "calibration_overrides": {"w": 3},
    })
    assert calibration_from_cfg(config_from_dict(raw)) == ("strict", {"w": 3})
    assert calibration_from_cfg(config_from_dict(dict(_MINIMAL_RAW))) == ("balanced", None)
    assert calibration_from_cfg(SimpleNamespace()) == ("balanced", None)
    assert calibration_from_cfg(None) == ("balanced", None)


# ---------------------------------------------------------------- merged view


def _merge(s, merged_at, profile=None, overrides_json=None):
    s.add(MergeRun(
        scan_id=merged_at.isoformat(), merged_at=merged_at, endpoint_count=1,
        sensor_count=1, calibration_profile=profile,
        calibration_overrides_json=overrides_json,
    ))
    s.commit()


def test_merge_resolver_uses_latest_recorded_merge_run():
    s = _session()
    _merge(s, datetime(2026, 12, 1), "lenient", None)
    _merge(s, datetime(2026, 12, 2), "strict", json.dumps({"w": 1}))
    assert resolve_merge_calibration(s) == ("strict", {"w": 1}, True)
    first = s.query(MergeRun).order_by(MergeRun.merged_at).first()
    assert resolve_merge_calibration(s, first) == ("lenient", None, True)


def test_merge_resolver_null_columns_or_no_row_is_balanced():
    s = _session()
    assert resolve_merge_calibration(s) == ("balanced", None, False)
    _merge(s, datetime(2026, 12, 3))
    assert resolve_merge_calibration(s) == ("balanced", None, False)


# ---------------------------------------------------------------- console config


def test_console_calibration_reads_quirk_config_path(tmp_path, monkeypatch):
    raw = dict(_MINIMAL_RAW, intelligence={
        "profile": "lenient", "calibration_overrides": {"w": 4},
    })
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(path))
    assert load_console_calibration() == ("lenient", {"w": 4}, True)
    assert load_console_calibration(str(path)) == ("lenient", {"w": 4}, True)


def test_console_calibration_unreadable_is_balanced(tmp_path, monkeypatch):
    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(tmp_path / "missing.yaml"))
    monkeypatch.chdir(tmp_path)
    # 258 review WR-03: a fallback is reported as not from the config.
    assert load_console_calibration() == ("balanced", None, False)
    bad = tmp_path / "bad.yaml"
    bad.write_text("scan: [unclosed\n", encoding="utf-8")
    assert load_console_calibration(str(bad)) == ("balanced", None, False)
    listy = tmp_path / "list.yaml"
    listy.write_text("- a\n- b\n", encoding="utf-8")
    assert load_console_calibration(str(listy)) == ("balanced", None, False)
