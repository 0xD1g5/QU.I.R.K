"""Phase 249 D-10: CLI-side loaders refuse duplicate YAML keys (CONFIG-005)."""

from __future__ import annotations

import argparse
import logging

import pytest

from quirk.util.yaml_strict import DuplicateKeyError

DUP = "connectors:\n  enable_tls: true\nconnectors:\n  enable_ssh: true\n"


@pytest.fixture
def dup_yaml(tmp_path):
    p = tmp_path / "dup.yaml"
    p.write_text(DUP, encoding="utf-8")
    return p


def test_doctor_reports_duplicate(dup_yaml):
    from quirk.cli.doctor_cmd import _check_config

    failed, _info, status = _check_config(str(dup_yaml))
    assert failed is True
    assert "CONFIG-005" in status and "connectors" in status


def test_token_cmd_refuses_duplicate_before_rewrite(tmp_path):
    from quirk.cli.token_cmd import _write_token_to_config

    p = tmp_path / "config.yaml"
    p.write_text("security:\n  a: 1\nsecurity:\n  b: 2\n", encoding="utf-8")
    before = p.read_bytes()
    with pytest.raises(DuplicateKeyError):
        _write_token_to_config(str(p), "tok")
    assert p.read_bytes() == before


def test_report_profiles_duplicate_named(tmp_path, monkeypatch):
    from quirk import report_profiles

    pdir = tmp_path / "profiles"
    pdir.mkdir()
    (pdir / "p1.yaml").write_text("branding:\n  a: 1\nbranding:\n  b: 2\n", encoding="utf-8")
    monkeypatch.setattr(report_profiles, "profiles_dir", lambda: pdir)
    with pytest.raises(DuplicateKeyError) as ei:
        report_profiles.load_profile("p1")
    assert "branding" in str(ei.value)


def _make_db(tmp_path):
    from quirk.db import init_db

    db_path = str(tmp_path / "quirk_test.db")
    init_db(db_path)
    return db_path


def test_scheduler_scan_config_duplicate_exits_coded(tmp_path, dup_yaml, capsys):
    from quirk.cli.scheduler_cmd import run_scheduler

    db_path = _make_db(tmp_path)
    with pytest.raises(SystemExit) as ei:
        run_scheduler(["run", "--once", "--config", db_path, "--scan-config", str(dup_yaml)])
    assert ei.value.code not in (0, None)
    err = capsys.readouterr().err
    assert "CONFIG-005" in err and "connectors" in err
    assert "SCHED-AUTH-001" not in err and "Traceback" not in err
    assert len(err.strip().splitlines()) == 1


def test_schedule_add_duplicate_key_exits_coded(tmp_path, dup_yaml, capsys):
    from rich.console import Console

    from quirk.cli.schedule_cmd import _cmd_add

    args = argparse.Namespace(
        name="nightly", cron="0 2 * * 1", target="127.0.0.1", profile="balanced",
        config=str(dup_yaml), check_in=False,
    )
    with pytest.raises(SystemExit) as ei:
        _cmd_add(args, Console())
    assert ei.value.code not in (0, None)
    out = capsys.readouterr().out
    assert "CONFIG-005" in out and "connectors" in out
    assert "SCHED-AUTH-001" not in out


def test_auth_mode_check_reraises_duplicate_only(tmp_path, dup_yaml):
    from quirk.cli.schedule_cmd import _config_has_authenticated_mode

    with pytest.raises(DuplicateKeyError):
        _config_has_authenticated_mode(str(dup_yaml))
    bad = tmp_path / "bad.yaml"
    bad.write_text("connectors: [unclosed", encoding="utf-8")
    assert _config_has_authenticated_mode(str(bad)) is True


def test_scheduler_dispatch_marks_failed_on_duplicate(tmp_path, dup_yaml, caplog):
    from quirk.cli.scheduler_cmd import _dispatch_schedule, _utcnow_naive
    from quirk.db import get_session
    from quirk.models import ScheduledScan

    db_path = _make_db(tmp_path)
    with get_session(db_path) as db:
        row = ScheduledScan(
            name="s1", cron_expr="* * * * *", target="127.0.0.1", profile=None,
            enabled=True, last_run_at=None, created_at=_utcnow_naive(),
        )
        db.add(row)
        db.flush()
        with caplog.at_level(logging.ERROR):
            run = _dispatch_schedule(
                schedule=row, db=db, config_path=db_path, scan_config_path=str(dup_yaml)
            )
        assert run.status == "failed"
    assert any("CONFIG-005" in r.getMessage() and r.levelno == logging.ERROR for r in caplog.records)
