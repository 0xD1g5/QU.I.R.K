"""Phase 258 Plan 05 (CAL-01, D-01 / A-04): run_scan records each scan's calibration.

The record is written once, in run_scan.main() right after the scope
signature, from ``calibration_from_cfg(cfg)``. CLI, dashboard job, scheduled
and sensor-local scans all execute run_scan.main(), so this one write point
covers all four. These tests run a real in-process scan through the shared
hermetic harness (tmp DB, tmp output, loopback closed port only).
"""
from __future__ import annotations

import inspect
import json
import os
import sys

import pytest

from quirk.config import load_config
from quirk.db import get_session
from quirk.models import ScanCalibration, ScanScopeSignature
from tests import connector_coverage_harness as h

_OVERRIDES = {"hygiene_plaintext_http_ratio": 7.5}


def _config(tmp_path, monkeypatch, intelligence=None):
    h.scrub_cloud_env(monkeypatch)
    url = f"http://127.0.0.1:{h.closed_port()}"
    overrides = {
        "connectors": {"enable_jwt": True, "jwt_targets": [url]},
        "security": {"allow_internal_targets": True},
    }
    if intelligence is not None:
        overrides["intelligence"] = intelligence
    path = h.build_config(tmp_path, overrides)
    return path, load_config(path)


def _run(cfg_path, db_path, extra_argv=()):
    import run_scan

    mp = pytest.MonkeyPatch()
    try:
        mp.chdir(os.path.dirname(os.path.abspath(cfg_path)))
        mp.setattr(sys, "argv", [
            "run_scan.py", "--config", str(cfg_path), "--db-path", str(db_path),
            *extra_argv,
        ])
        run_scan.main()
    finally:
        mp.undo()


def _rows(db_path):
    with get_session(db_path) as s:
        return [
            (r.scan_run_id, r.profile, r.overrides_json)
            for r in s.query(ScanCalibration).all()
        ]


def _signature_ids(db_path):
    with get_session(db_path) as s:
        return [r.scan_run_id for r in s.query(ScanScopeSignature).all()]


@pytest.mark.slow
def test_strict_with_overrides_is_recorded_and_equals_what_the_writer_scores_with(
    tmp_path, monkeypatch,
):
    """D-01: one row for the scan, with the profile and overrides the report
    writer passed to compute_readiness_score for the same scan."""
    import quirk.reports.writer as writer

    seen = []
    real = writer.compute_readiness_score

    def _spy(evidence, *, profile=None, weights=None):
        seen.append((profile, dict(weights) if weights else None))
        return real(evidence, profile=profile, weights=weights)

    monkeypatch.setattr(writer, "compute_readiness_score", _spy)

    cfg_path, cfg = _config(
        tmp_path, monkeypatch,
        {"profile": "strict", "calibration_overrides": _OVERRIDES},
    )
    _run(cfg_path, cfg.output.db_path)

    rows = _rows(cfg.output.db_path)
    assert len(rows) == 1
    scan_run_id, profile, overrides_json = rows[0]
    assert scan_run_id in _signature_ids(cfg.output.db_path)
    assert profile == "strict"
    assert json.loads(overrides_json) == _OVERRIDES

    assert seen, "write_reports never scored this scan"
    assert seen[0] == (profile, json.loads(overrides_json))


@pytest.mark.slow
def test_score_profile_flag_is_what_is_recorded(tmp_path, monkeypatch):
    cfg_path, cfg = _config(tmp_path, monkeypatch, {"profile": "strict"})
    _run(cfg_path, cfg.output.db_path, ("--score-profile", "lenient"))

    rows = _rows(cfg.output.db_path)
    assert [(p, o) for _, p, o in rows] == [("lenient", None)]


@pytest.mark.slow
def test_record_failure_is_logged_and_the_scan_continues(tmp_path, monkeypatch, capsys):
    """T-258-10: an exception in the record step never fails a scan; closure
    and reporting still run."""
    import quirk.intelligence.calibration as calibration
    import quirk.intelligence.closure as closure

    def _boom(*a, **k):
        raise RuntimeError("calibration write exploded")

    closure_calls = []
    real_closure = closure.compute_closure

    def _closure_spy(*a, **k):
        closure_calls.append(a[1])
        return real_closure(*a, **k)

    monkeypatch.setattr(calibration, "record_scan_calibration", _boom)
    monkeypatch.setattr(closure, "compute_closure", _closure_spy)

    cfg_path, cfg = _config(tmp_path, monkeypatch)
    _run(cfg_path, cfg.output.db_path)
    out = capsys.readouterr().out

    assert _rows(cfg.output.db_path) == []
    assert closure_calls == _signature_ids(cfg.output.db_path)
    reports = os.listdir(cfg.output.directory)
    assert any(n.startswith("technical-findings-") for n in reports)
    assert "ERROR: calibration_record: failed to record" in out


def test_record_block_is_guarded_and_sits_between_scope_signature_and_closure():
    """No scan_run_id or no db_path writes nothing and marks the timer skipped;
    the block sits after the scope signature and before closure_verify."""
    import run_scan

    src = inspect.getsource(run_scan.main)
    start = src.index('_phase_timer(run_stats, "calibration_record")')
    assert src.index('_phase_timer(run_stats, "scope_signature")') < start
    assert start < src.index('_phase_timer(run_stats, "closure_verify")')
    block = src[start:src.index('_phase_timer(run_stats, "closure_verify")')]
    guard = block.index("if not scan_run_id or not cfg.output.db_path:")
    assert block.index(".mark_skipped()") > guard
    assert "calibration_from_cfg(cfg)" in block
    assert "get_session(cfg.output.db_path)" in block
    assert "record_scan_calibration" in block
