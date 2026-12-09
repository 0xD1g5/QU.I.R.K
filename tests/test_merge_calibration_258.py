"""Phase 258 CAL-02 D-04: the merged view is scored under ONE recorded calibration.

D-04: the console's configured ``intelligence.*`` (QUIRK_CONFIG_PATH, then
./config.yaml) is read at merge time by BOTH merge entry points
(``quirk sensor merge`` -> ``_cmd_merge`` and the dashboard auto-merge ->
``run_auto_merge``), used for MergeRun.score, and recorded on the MergeRun
row. ``/api/merge/latest`` recomputes the overall score AND every per-segment
score with that recorded calibration (never per-sensor profiles, never the
config file as it is now). A pre-258 MergeRun with NULL columns scores
balanced and carries the D-03 note.

The fixture union is chosen so strict + O, plain balanced and lenient all
give different scores overall and per segment, and the two segments score
differently from each other, so a profile mix-up cannot pass by coincidence.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timedelta

import pytest
import yaml

from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.scoring import compute_readiness_score
from quirk.models import CryptoEndpoint, MergeRun, Sensor

# O: the operator's calibration_overrides. Both keys move this union's score.
O = {"agility_rsa_only_penalty": 20.0, "modern_tls_legacy_versions_ratio": 30.0}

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

_TS = datetime(2026, 5, 25, 12, 0, 0)


def _ep(host, sensor_id, segment, tls):
    return CryptoEndpoint(
        host=host, port=443, protocol="TLS", tls_version=tls,
        cipher_suite="TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384",
        cert_pubkey_alg="RSA", cert_pubkey_size=2048,
        cert_sig_alg="sha256WithRSAEncryption", cert_subject=f"CN={host}",
        cert_issuer="CN=Example CA", sensor_id=sensor_id, segment=segment,
        scanned_at=_TS,
    )


def _endpoints():
    # dmz (sensor s1) is legacy TLS; corp (sensor s2) is TLS 1.3.
    return [
        _ep("a1.example", "s1", "dmz", "TLSv1.0"),
        _ep("a2.example", "s1", "dmz", "TLSv1.1"),
        _ep("b1.example", "s2", "corp", "TLSv1.3"),
        _ep("b2.example", "s2", "corp", "TLSv1.3"),
    ]


def _sensors():
    return [
        Sensor(sensor_id=sid, segment=seg, enrolled_at=datetime(2026, 1, 1),
               last_push_at=_TS, expected_cadence_minutes=60, sensor_version="test")
        for sid, seg in (("s1", "dmz"), ("s2", "corp"))
    ]


def _seed_db(tmp_path, endpoints=None, sensors=None, name="merge258.db"):
    from sqlalchemy.orm import sessionmaker

    from quirk.db import init_db

    db_path = str(tmp_path / name)
    engine = init_db(db_path)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as s:
        for row in (endpoints if endpoints is not None else _endpoints()):
            s.add(row)
        for row in (sensors if sensors is not None else _sensors()):
            s.add(row)
        s.commit()
    return db_path


def _write_console_config(path, profile, overrides):
    raw = dict(_MINIMAL_RAW)
    intel = {"profile": profile}
    if overrides is not None:
        intel["calibration_overrides"] = overrides
    raw["intelligence"] = intel
    raw["console"] = {"auto_merge": {"enabled": True, "trigger_condition": "all-sensors-in"}}
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    return str(path)


@pytest.fixture
def console(tmp_path, monkeypatch):
    """Isolated console: cwd is an empty dir so ./config.yaml cannot leak in."""
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)
    cfg = tmp_path / "console-config.yaml"

    def _set(profile, overrides):
        p = _write_console_config(cfg, profile, overrides)
        monkeypatch.setenv("QUIRK_CONFIG_PATH", p)
        return p

    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(tmp_path / "absent.yaml"))
    return _set


def _report_score(rows, profile, weights):
    from quirk.engine.findings_evaluator import derive_report_findings

    ev = build_evidence_summary(rows, derive_report_findings(rows))
    return compute_readiness_score(ev, profile=profile, weights=weights)["score"]


def _union(db_path):
    from quirk.db import get_session
    from quirk.merge.scan import _assemble_union

    with get_session(db_path) as db:
        rows = _assemble_union(db)
        db.expunge_all()
    return rows


def _latest_merge_run(db_path):
    from quirk.db import get_session

    with get_session(db_path) as db:
        row = db.query(MergeRun).order_by(MergeRun.merged_at.desc()).first()
        assert row is not None, "no MergeRun persisted"
        db.expunge(row)
    return row


def _run_cli_merge(db_path):
    from quirk.cli.sensor_cmd import _cmd_merge

    with pytest.raises(SystemExit) as exc:
        _cmd_merge(argparse.Namespace(db=db_path, stale_days=30))
    assert exc.value.code == 0


# ---------------------------------------------------------------- Task 1: merge pipeline


def test_cli_merge_scores_and_records_console_calibration(tmp_path, console):
    """D-04 / M1: `quirk sensor merge` scores with, and records, strict + O."""
    console("strict", O)
    db_path = _seed_db(tmp_path)
    union = _union(db_path)
    assert len(union) == 4
    expected = _report_score(union, "strict", O)
    # Non-vacuity: the console calibration must actually move the score.
    assert expected != _report_score(union, "balanced", None)

    _run_cli_merge(db_path)

    row = _latest_merge_run(db_path)
    assert row.score == expected
    assert row.calibration_profile == "strict"
    assert row.calibration_overrides_json == json.dumps(O, sort_keys=True)


def test_auto_merge_scores_and_records_console_calibration(tmp_path, console):
    """D-04 / M2: the dashboard auto-merge records the same values as the CLI."""
    config_path = console("strict", O)
    cli_dir, auto_dir = tmp_path / "cli", tmp_path / "auto"
    cli_dir.mkdir()
    auto_dir.mkdir()
    cli_db = _seed_db(cli_dir)
    auto_db = _seed_db(auto_dir)

    from quirk.dashboard.api.routes.sensor import run_auto_merge

    _run_cli_merge(cli_db)
    run_auto_merge(auto_db, config_path)

    expected = _report_score(_union(auto_db), "strict", O)
    assert expected != _report_score(_union(auto_db), "balanced", None)
    cli_row, auto_row = _latest_merge_run(cli_db), _latest_merge_run(auto_db)
    for row in (cli_row, auto_row):
        assert row.score == expected
        assert row.calibration_profile == "strict"
        assert row.calibration_overrides_json == json.dumps(O, sort_keys=True)


def test_merge_without_console_config_is_balanced(tmp_path, console):
    """No console config file anywhere -> balanced, NULL overrides, recorded."""
    db_path = _seed_db(tmp_path)
    _run_cli_merge(db_path)
    row = _latest_merge_run(db_path)
    assert row.calibration_profile == "balanced"
    assert row.calibration_overrides_json is None
    assert row.score == _report_score(_union(db_path), "balanced", None)


def test_empty_union_merge_run_records_calibration(tmp_path, console):
    """D-04 / M4: the empty-union MergeRun row records the calibration too."""
    from quirk.db import get_session
    from quirk.merge.scan import merge_scan

    db_path = _seed_db(tmp_path, endpoints=[], sensors=[])
    with get_session(db_path) as db:
        result = merge_scan(db, profile="strict", weights=O)
    assert result["score"] is None
    row = _latest_merge_run(db_path)
    assert row.endpoint_count == 0
    assert row.calibration_profile == "strict"
    assert row.calibration_overrides_json == json.dumps(O, sort_keys=True)


def test_merge_scan_records_profile_without_overrides(tmp_path, console):
    """D-04 / M4: the populated-union row records profile and NULL overrides."""
    from quirk.db import get_session
    from quirk.merge.scan import merge_scan

    db_path = _seed_db(tmp_path)
    with get_session(db_path) as db:
        merge_scan(db, stale_days=30, profile="lenient", weights=None)
    row = _latest_merge_run(db_path)
    assert row.calibration_profile == "lenient"
    assert row.calibration_overrides_json is None
    assert row.score == _report_score(_union(db_path), "lenient", None)
