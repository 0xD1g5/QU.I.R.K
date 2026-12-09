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
from pathlib import Path

import pytest
import yaml

from tests.cli_helpers import run_fork_safe
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.scoring import compute_readiness_score
from quirk.models import CryptoEndpoint, MergeRun, Sensor

# The child changes into argv[1] itself, then runs argv[2] as __main__: a cwd= kwarg
# defeats posix_spawn on macOS (tests/test_cli_helper_usage.py), but these tests need
# the merge to run from a given directory (the ./config.yaml pairing rule).
_CHDIR_AND_RUN = (
    "import os, runpy, sys; os.chdir(sys.argv[1]); sys.argv = sys.argv[2:]; "
    "sys.path.insert(0, os.path.dirname(sys.argv[0])); "
    "runpy.run_path(sys.argv[0], run_name='__main__')"
)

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


def test_merge_without_console_config_is_balanced_and_not_recorded(tmp_path, console):
    """258 review WR-03: no console config file -> scored balanced, but the
    MergeRun records NO calibration, so the merged view discloses the D-03
    "not recorded" note instead of claiming balanced was configured."""
    from quirk.intelligence.calibration import resolve_merge_calibration

    db_path = _seed_db(tmp_path)
    _run_cli_merge(db_path)
    row = _latest_merge_run(db_path)
    assert row.calibration_profile is None
    assert row.calibration_overrides_json is None
    assert row.score == _report_score(_union(db_path), "balanced", None)
    assert resolve_merge_calibration(None, row) == ("balanced", None, False)


def test_merge_with_unreadable_console_config_is_not_recorded(tmp_path, console, monkeypatch):
    """WR-03: a console config that fails to load is never recorded as balanced."""
    bad = tmp_path / "bad-console.yaml"
    bad.write_text("scan: [unclosed\n", encoding="utf-8")
    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(bad))
    db_path = _seed_db(tmp_path)
    _run_cli_merge(db_path)
    assert _latest_merge_run(db_path).calibration_profile is None


def test_auto_merge_with_missing_console_config_is_not_recorded(tmp_path, console):
    """WR-03: the auto-merge path discloses a missing config the same way."""
    from quirk.dashboard.api.routes.sensor import run_auto_merge

    db_path = _seed_db(tmp_path)
    run_auto_merge(db_path, str(tmp_path / "absent.yaml"))
    row = _latest_merge_run(db_path)
    assert row.calibration_profile is None
    assert row.score == _report_score(_union(db_path), "balanced", None)


def test_default_cli_merge_resolves_config_exactly_like_the_console(tmp_path, console, monkeypatch):
    """258 review-2 WR-03: with no flags `quirk sensor merge` resolves the
    console's DB and config the way the console server does: the DB from
    QUIRK_DB_PATH else ./quirk-output/quirk.db, the config from
    QUIRK_CONFIG_PATH else ./config.yaml. A single-host operator who runs the
    merge from the console's directory records the console's calibration,
    never "not recorded"."""
    from quirk.cli.sensor_cmd import _cmd_merge

    monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
    monkeypatch.delenv("QUIRK_DB_PATH", raising=False)
    cwd = Path(os.getcwd())
    (cwd / "quirk-output").mkdir()
    db_path = _seed_db(cwd / "quirk-output", name="quirk.db")
    _write_console_config(cwd / "config.yaml", "strict", O)
    with pytest.raises(SystemExit) as exc:
        _cmd_merge(argparse.Namespace(db=None, stale_days=30, config=None))
    assert exc.value.code == 0
    row = _latest_merge_run(db_path)
    assert row.calibration_profile == "strict"
    assert row.calibration_overrides_json == json.dumps(O, sort_keys=True)
    assert row.score == _report_score(_union(db_path), "strict", O)


def test_cli_merge_prefers_quirk_config_path_over_cwd_config_yaml(tmp_path, console, monkeypatch):
    """WR-03: same precedence as the server: QUIRK_CONFIG_PATH beats ./config.yaml."""
    console("strict", O)
    _write_console_config(Path(os.getcwd()) / "config.yaml", "lenient", None)
    db_path = _seed_db(tmp_path)
    _run_cli_merge(db_path)
    assert _latest_merge_run(db_path).calibration_profile == "strict"


def test_cli_merge_config_flag_selects_the_console_config(tmp_path, console, monkeypatch):
    """WR-03: `quirk sensor merge --config <console config.yaml>` is the explicit
    path, ahead of QUIRK_CONFIG_PATH, exactly like the console's own readers."""
    from quirk.cli.sensor_cmd import _cmd_merge

    console("lenient", None)  # QUIRK_CONFIG_PATH points at a lenient config
    explicit = _write_console_config(tmp_path / "explicit.yaml", "strict", O)
    db_path = _seed_db(tmp_path)
    with pytest.raises(SystemExit) as exc:
        _cmd_merge(argparse.Namespace(db=db_path, stale_days=30, config=explicit))
    assert exc.value.code == 0
    row = _latest_merge_run(db_path)
    assert row.calibration_profile == "strict"
    assert row.calibration_overrides_json == json.dumps(O, sort_keys=True)


@pytest.mark.parametrize("kind", ["missing", "yaml_error", "sensor_yaml"])
def test_cli_merge_explicit_config_that_fails_to_load_exits_nonzero(
    tmp_path, console, capsys, kind,
):
    """258 review-2 WR-04: an explicit --config that is missing, is not YAML,
    or is not a console config (a sensor.yaml passed by habit) exits non-zero
    and writes no MergeRun, so a typo never replaces the console's recorded
    calibration (A-05 makes the latest MergeRun every sensor surface's)."""
    from quirk.cli.sensor_cmd import _cmd_merge
    from quirk.db import get_session

    console("strict", O)  # a valid implicit config must not rescue a bad flag
    bad = tmp_path / f"bad-{kind}.yaml"
    if kind == "yaml_error":
        bad.write_text("intelligence: [unclosed\n", encoding="utf-8")
    elif kind == "sensor_yaml":
        # 258 review-3 WR-01: the real shipped sensor.yaml, not an invented
        # shape that only failed because it lacked an assessment: block.
        bad.write_text(_SENSOR_SAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    db_path = _seed_db(tmp_path)
    with pytest.raises(SystemExit) as exc:
        _cmd_merge(argparse.Namespace(db=db_path, stale_days=30, config=str(bad)))
    assert exc.value.code == 2
    assert str(bad) in capsys.readouterr().err
    with get_session(db_path) as db:
        assert db.query(MergeRun).count() == 0


_SENSOR_SAMPLE = Path(__file__).resolve().parents[1] / "packaging" / "windows" / "sensor.sample.yaml"

# What a push-only console needs in its config.yaml: no assessment:, scan:,
# targets: or output: block (258 review-3 WR-01).
_MINIMAL_CONSOLE = {
    "intelligence": {"profile": "strict", "calibration_overrides": O},
    "security": {"api_token": ""},
    "console": {"auto_merge": {"enabled": True, "trigger_condition": "all-sensors-in"}},
}


def _enrolled_sensor_yaml(path):
    """A sensor.yaml written by `quirk sensor enroll`'s own writer and keys."""
    from quirk.cli.sensor_cmd import _write_sensor_config

    _write_sensor_config(str(path), {
        "console_url": "https://console.example",
        "sensor_id": "00000000-0000-0000-0000-000000000001",
        "segment": "dmz",
        "engagement": None,
        "sensor_version": "5.32.0",
        "hmac_key": "ab" * 32,
        "console_api_token": "tok",
        "allow_internal_console": False,
        "allow_insecure_console": False,
    })
    return str(path)


def test_minimal_console_config_records_its_calibration_on_both_merge_paths(tmp_path, console):
    """258 review-3 WR-01: a real console config.yaml holding only
    intelligence/security/console.auto_merge (a push-only console needs no
    assessment: block) is the console's calibration. The CLI with --config and
    the auto-merge both record strict + O, never "not recorded"."""
    from quirk.cli.sensor_cmd import _cmd_merge
    from quirk.dashboard.api.routes.sensor import run_auto_merge
    from quirk.intelligence.calibration import load_console_calibration

    console("lenient", None)  # QUIRK_CONFIG_PATH elsewhere: --config must win
    cfg = tmp_path / "console-min.yaml"
    cfg.write_text(yaml.safe_dump(_MINIMAL_CONSOLE), encoding="utf-8")
    assert load_console_calibration(str(cfg)) == ("strict", O, True)

    cli_dir, auto_dir = tmp_path / "cli", tmp_path / "auto"
    cli_dir.mkdir()
    auto_dir.mkdir()
    cli_db, auto_db = _seed_db(cli_dir), _seed_db(auto_dir)
    with pytest.raises(SystemExit) as exc:
        _cmd_merge(argparse.Namespace(db=cli_db, stale_days=30, config=str(cfg)))
    assert exc.value.code == 0
    run_auto_merge(auto_db, str(cfg))

    expected = _report_score(_union(cli_db), "strict", O)
    assert expected != _report_score(_union(cli_db), "balanced", None)
    for row in (_latest_merge_run(cli_db), _latest_merge_run(auto_db)):
        assert row.calibration_profile == "strict"
        assert row.calibration_overrides_json == json.dumps(O, sort_keys=True)
        assert row.score == expected


def test_explicit_config_tells_a_sensor_yaml_from_a_minimal_console_config(
    tmp_path, console, capsys,
):
    """258 review-3 WR-01: the "not a console config" refusal is decided on
    content a sensor.yaml has and a console config never has (the enrolment
    credentials), not on scanner-config completeness. Same DB, same flags:
    the minimal console config merges (exit 0, strict recorded); the shipped
    sensor.yaml sample and an enrolment-written sensor.yaml exit 2 and add no
    MergeRun."""
    from quirk.cli.sensor_cmd import _cmd_merge
    from quirk.db import get_session

    db_path = _seed_db(tmp_path)
    good = tmp_path / "console-min.yaml"
    good.write_text(yaml.safe_dump(_MINIMAL_CONSOLE), encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        _cmd_merge(argparse.Namespace(db=db_path, stale_days=30, config=str(good)))
    assert exc.value.code == 0
    assert _latest_merge_run(db_path).calibration_profile == "strict"

    sample = tmp_path / "sensor.yaml"
    sample.write_text(_SENSOR_SAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    enrolled = _enrolled_sensor_yaml(tmp_path / "enrolled-sensor.yaml")
    for bad in (str(sample), enrolled):
        capsys.readouterr()
        with pytest.raises(SystemExit) as exc:
            _cmd_merge(argparse.Namespace(db=db_path, stale_days=30, config=bad))
        assert exc.value.code == 2, bad
        assert bad in capsys.readouterr().err
        with get_session(db_path) as db:
            assert db.query(MergeRun).count() == 1, bad


def test_documented_cloud_console_merge_form_runs_on_a_minimal_config(tmp_path):
    """258 review-3 WR-01, real-file probe of docs/deployment-cloud-console.md:
    `QUIRK_DB_PATH=<db> quirk sensor merge --config <config.yaml>` run as a
    real process from an unrelated directory against a minimal console
    config.yaml records that config's calibration."""
    import sys

    db_path = _seed_db(tmp_path)
    cfg = tmp_path / "etc-quirk-config.yaml"
    cfg.write_text(yaml.safe_dump(_MINIMAL_CONSOLE), encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    env = {k: v for k, v in os.environ.items()
           if k not in ("QUIRK_CONFIG_PATH", "QUIRK_DB_PATH")}
    env["QUIRK_DB_PATH"] = db_path
    run_scan = Path(__file__).resolve().parents[1] / "run_scan.py"
    proc = run_fork_safe(
        [sys.executable, "-c", _CHDIR_AND_RUN, str(elsewhere), str(run_scan),
         "sensor", "merge", "--config", str(cfg)],
        env=env, timeout=300,
    )
    assert proc.returncode == 0, proc.stderr
    row = _latest_merge_run(db_path)
    assert row.calibration_profile == "strict"
    assert row.calibration_overrides_json == json.dumps(O, sort_keys=True)


def test_empty_union_merge_run_records_calibration(tmp_path, console):
    """D-04 / M4: the empty-union MergeRun row records the calibration too."""
    from quirk.db import get_session
    from quirk.merge.scan import merge_scan

    db_path = _seed_db(tmp_path, endpoints=[], sensors=[])
    with get_session(db_path) as db:
        result = merge_scan(db, profile="strict", weights=O, calibration_recorded=True)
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
        merge_scan(
            db, stale_days=30, profile="lenient", weights=None, calibration_recorded=True,
        )
    row = _latest_merge_run(db_path)
    assert row.calibration_profile == "lenient"
    assert row.calibration_overrides_json is None
    assert row.score == _report_score(_union(db_path), "lenient", None)


# ---------------------------------------------------------------- Task 2: /api/merge/latest


def _client(db_path):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db

    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app, headers={"X-Quirk-Request": "1"})


def _dashboard_score(rows, profile, weights):
    from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings

    ev = build_evidence_summary(rows, derive_dashboard_scoring_findings(rows))
    return compute_readiness_score(ev, profile=profile, weights=weights)["score"]


def _expected_view(db_path, profile, weights):
    union = _union(db_path)
    segs = {}
    for ep in union:
        segs.setdefault(ep.segment, []).append(ep)
    return (
        _dashboard_score(union, profile, weights),
        {seg: _dashboard_score(rows, profile, weights) for seg, rows in segs.items()},
    )


def _add_merge_run(db_path, *, merged_at, profile, overrides_json):
    from quirk.db import get_session

    with get_session(db_path) as db:
        db.add(MergeRun(
            scan_id=merged_at.isoformat(sep=" "), merged_at=merged_at,
            endpoint_count=4, sensor_count=2, score=1,
            calibration_profile=profile, calibration_overrides_json=overrides_json,
        ))


def test_merge_latest_scores_overall_and_segments_with_recorded_calibration(tmp_path, console):
    """D-04 / M3: overall and every per-segment score use the latest MergeRun's
    recorded strict + O, not balanced, not an older run's, not the config now."""
    config_path = console("strict", O)
    db_path = _seed_db(tmp_path)
    _run_cli_merge(db_path)
    latest = _latest_merge_run(db_path)
    # An OLDER run recorded lenient, inserted AFTER the latest one, so its row id
    # is higher: a lookup by id instead of merged_at would pick it.
    _add_merge_run(db_path, merged_at=latest.merged_at - timedelta(days=1),
                   profile="lenient", overrides_json=None)

    overall, per_seg = _expected_view(db_path, "strict", O)
    bal_overall, bal_seg = _expected_view(db_path, "balanced", None)
    len_overall, len_seg = _expected_view(db_path, "lenient", None)
    # Non-vacuity: every leg differs under the three calibrations, and the two
    # segments differ from each other.
    assert set(per_seg) == {"dmz", "corp"}
    assert per_seg["dmz"] != per_seg["corp"]
    for seg in per_seg:
        assert per_seg[seg] not in (bal_seg[seg], len_seg[seg])
    assert overall not in (bal_overall, len_overall)

    client = _client(db_path)
    body = client.get("/api/merge/latest").json()["merge"]
    assert body["scan_id"] == latest.scan_id
    assert body["score"] == overall
    assert body["per_segment_scores"] == per_seg
    assert body["calibration_profile"] == "strict"
    assert body["calibration_recorded"] is True
    assert body["calibration_note"] is None

    # A later change of the console config does not rescore the existing merge.
    _write_console_config(tmp_path / "console-config.yaml", "lenient", None)
    assert os.environ["QUIRK_CONFIG_PATH"] == config_path
    again = client.get("/api/merge/latest").json()["merge"]
    assert again == body


def test_merge_latest_pre_258_run_scores_balanced_with_note(tmp_path, console):
    """D-03 style: a MergeRun with NULL calibration columns scores balanced and says so."""
    console("strict", O)  # the console config must NOT be borrowed for an old run
    db_path = _seed_db(tmp_path)
    _add_merge_run(db_path, merged_at=datetime(2026, 5, 26), profile=None,
                   overrides_json=None)

    overall, per_seg = _expected_view(db_path, "balanced", None)
    strict_overall, _ = _expected_view(db_path, "strict", O)
    assert overall != strict_overall

    body = _client(db_path).get("/api/merge/latest").json()["merge"]
    assert body["score"] == overall
    assert body["per_segment_scores"] == per_seg
    assert body["calibration_profile"] == "balanced"
    assert body["calibration_recorded"] is False
    assert body["calibration_note"] == (
        "Calibration not recorded for this scan; scored as balanced."
    )


def test_merge_latest_malformed_overrides_never_500(tmp_path, console):
    """T-258-19: junk calibration_overrides_json -> profile without overrides + note."""
    db_path = _seed_db(tmp_path)
    _add_merge_run(db_path, merged_at=datetime(2026, 5, 26), profile="strict",
                   overrides_json="{not json")

    resp = _client(db_path).get("/api/merge/latest")
    assert resp.status_code == 200
    body = resp.json()["merge"]
    overall, per_seg = _expected_view(db_path, "strict", None)
    assert body["score"] == overall
    assert body["per_segment_scores"] == per_seg
    assert body["calibration_profile"] == "strict"
    assert body["calibration_recorded"] is False
    assert body["calibration_note"] == (
        "Calibration not recorded for this scan; scored as strict."
    )


def test_merge_scan_omitting_the_recorded_flag_records_nothing_and_scores_balanced(tmp_path, console):
    """258 review-2 IN-01: calibration_recorded defaults to False, and an
    unrecorded merge scores balanced, the number /api/merge/latest gives it."""
    from quirk.db import get_session
    from quirk.merge.scan import merge_scan

    db_path = _seed_db(tmp_path)
    with get_session(db_path) as db:
        result = merge_scan(db, profile="strict", weights=O)
    row = _latest_merge_run(db_path)
    assert row.calibration_profile is None and row.calibration_overrides_json is None
    expected = _report_score(_union(db_path), "balanced", None)
    assert expected != _report_score(_union(db_path), "strict", O)
    assert result["score"] == row.score == expected


# ------------------------------------------- 258 review-3 WR-02: DB/config pairing


def _lenient_cwd_config():
    """A scanning project's ./config.yaml in the cwd, unrelated to the console."""
    return _write_console_config(Path(os.getcwd()) / "config.yaml", "lenient", None)


@pytest.mark.parametrize("db_from", ["flag", "env"])
def test_cli_merge_never_pairs_a_named_db_with_the_cwd_config_yaml(
    tmp_path, console, monkeypatch, capsys, db_from,
):
    """258 review-3 WR-02: the console server reads its DB and ./config.yaml
    from one working directory. When `quirk sensor merge` is given the DB by
    --db or QUIRK_DB_PATH and no --config / QUIRK_CONFIG_PATH, the cwd's
    config.yaml belongs to whatever project the analyst is in, not to that
    console: the merge records "not recorded", scores balanced and warns how to
    pass --config. It never records the cwd file's lenient."""
    from quirk.cli.sensor_cmd import _cmd_merge
    from quirk.intelligence.calibration import resolve_merge_calibration

    monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
    _lenient_cwd_config()
    console_dir = tmp_path / "var-lib-quirk"
    console_dir.mkdir()
    db_path = _seed_db(console_dir)
    if db_from == "env":
        monkeypatch.setenv("QUIRK_DB_PATH", db_path)
        ns = argparse.Namespace(db=None, stale_days=30, config=None)
    else:
        monkeypatch.delenv("QUIRK_DB_PATH", raising=False)
        ns = argparse.Namespace(db=db_path, stale_days=30, config=None)
    with pytest.raises(SystemExit) as exc:
        _cmd_merge(ns)
    assert exc.value.code == 0
    err = capsys.readouterr().err
    assert "--config" in err and "QUIRK_CONFIG_PATH" in err
    row = _latest_merge_run(db_path)
    assert row.calibration_profile is None
    assert row.calibration_overrides_json is None
    assert row.score == _report_score(_union(db_path), "balanced", None)
    assert row.score != _report_score(_union(db_path), "lenient", None)
    assert resolve_merge_calibration(None, row) == ("balanced", None, False)


def test_cli_merge_pairs_an_explicit_db_that_is_the_cwd_default(tmp_path, console, monkeypatch):
    """WR-02: pairing is by which database it is, not by how it was named:
    `--db ./quirk-output/quirk.db` in the console's directory is the database
    the console server there uses with ./config.yaml, so that config records."""
    from quirk.cli.sensor_cmd import _cmd_merge

    monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
    monkeypatch.delenv("QUIRK_DB_PATH", raising=False)
    cwd = Path(os.getcwd())
    (cwd / "quirk-output").mkdir()
    db_path = _seed_db(cwd / "quirk-output", name="quirk.db")
    _write_console_config(cwd / "config.yaml", "strict", O)
    with pytest.raises(SystemExit) as exc:
        _cmd_merge(argparse.Namespace(db="./quirk-output/quirk.db", stale_days=30, config=None))
    assert exc.value.code == 0
    assert _latest_merge_run(db_path).calibration_profile == "strict"


def test_named_db_with_quirk_config_path_still_records(tmp_path, console, monkeypatch):
    """WR-02: QUIRK_CONFIG_PATH names the console config on purpose, so a DB
    from QUIRK_DB_PATH with it set records that config (the console.env form)."""
    from quirk.cli.sensor_cmd import _cmd_merge

    console("strict", O)
    _lenient_cwd_config()
    db_path = _seed_db(tmp_path)
    monkeypatch.setenv("QUIRK_DB_PATH", db_path)
    with pytest.raises(SystemExit) as exc:
        _cmd_merge(argparse.Namespace(db=None, stale_days=30, config=None))
    assert exc.value.code == 0
    assert _latest_merge_run(db_path).calibration_profile == "strict"


def test_pre_phase_documented_merge_form_does_not_borrow_the_cwd_config(tmp_path):
    """WR-02 real-process probe: `QUIRK_DB_PATH=<console db> quirk sensor merge`
    run from a project directory holding a lenient config.yaml exits 0, warns
    on stderr, and records "not recorded", not lenient."""
    import sys

    console_dir = tmp_path / "console"
    console_dir.mkdir()
    db_path = _seed_db(console_dir)
    project = tmp_path / "project"
    project.mkdir()
    _write_console_config(project / "config.yaml", "lenient", None)
    env = {k: v for k, v in os.environ.items()
           if k not in ("QUIRK_CONFIG_PATH", "QUIRK_DB_PATH")}
    env["QUIRK_DB_PATH"] = db_path
    run_scan = Path(__file__).resolve().parents[1] / "run_scan.py"
    proc = run_fork_safe(
        [sys.executable, "-c", _CHDIR_AND_RUN, str(project), str(run_scan), "sensor", "merge"],
        env=env, timeout=300,
    )
    assert proc.returncode == 0, proc.stderr
    assert "--config" in proc.stderr
    assert _latest_merge_run(db_path).calibration_profile is None


@pytest.mark.parametrize("kind", ["missing", "sensor_yaml"])
def test_bad_explicit_config_creates_no_database(tmp_path, console, kind):
    """258 review-3 IN-01: a bad --config is refused before init_db, so "no
    merge was run" leaves no new (or migrated) database on disk."""
    from quirk.cli.sensor_cmd import _cmd_merge

    bad = tmp_path / f"bad-{kind}.yaml"
    if kind == "sensor_yaml":
        bad.write_text(_SENSOR_SAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    db_path = tmp_path / "never" / "probe.db"
    db_path.parent.mkdir()
    with pytest.raises(SystemExit) as exc:
        _cmd_merge(argparse.Namespace(db=str(db_path), stale_days=30, config=str(bad)))
    assert exc.value.code == 2
    assert not db_path.exists()
    assert list(db_path.parent.iterdir()) == []
