"""273 WR-04 (LEDGER 261225-resume-scan-id-reads-checkpoints-only-from-config-db).

Phase 237 D-14 writes stage checkpoints to `args.db_path or
cfg.output.db_path` (`_ckpt_db`), and `--list-resumable` reads
`args.db_path` first too. `--resume-scan-id` used to read checkpoints only
from `cfg.output.db_path`, so a scan run with a `--db-path` different from
the config's DB was listed as resumable but resumed from scratch with no
error: every stage re-ran under the old run id.

These tests drive the real `run_scan.main()` against two temporary SQLite
files. No scan runs: the checkpoint read is the last thing reached before
`TokenBucket` (forced on with `--rate-limit 1`), which is patched to stop
main() there, and subprocess spawning and outbound sockets are patched to
fail loudly if anything before that point tried them.
"""
from __future__ import annotations

import socket
import subprocess
import sys
from datetime import datetime

import pytest

import run_scan
from quirk.cli.job_progress import write_scan_checkpoint
from quirk.db import get_session, init_db

RUN_ID = "2026-12-25T10:00:00+00:00"

_CONFIG = """\
assessment:
  name: resume-db-test
  data_classification: internal
  report_owner: tester
  timezone: UTC
targets:
  fqdns: []
  cidrs: []
  include_ips: []
  exclude_ips: []
output:
  directory: "{out}"
  db_path: "{db}"
scan:
  concurrency: 1
  ports_tls: [443]
"""


class _Stop(BaseException):
    """Raised where main() would start building the scan pipeline."""


@pytest.fixture
def harness(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    config_db = tmp_path / "config.db"
    job_db = tmp_path / "job.db"
    cfg = tmp_path / "config.yaml"
    cfg.write_text(_CONFIG.format(out=out.as_posix(), db=config_db.as_posix()), encoding="utf-8")
    init_db(str(config_db))
    init_db(str(job_db))

    def _no_spawn(*a, **k):
        raise AssertionError("main() tried to spawn a process before the stop point")

    def _no_net(*a, **k):
        raise AssertionError("main() tried a network call before the stop point")

    def _stop(*a, **k):
        raise _Stop()

    monkeypatch.setattr(subprocess, "Popen", _no_spawn)
    monkeypatch.setattr(socket, "create_connection", _no_net)
    monkeypatch.setattr(run_scan, "TokenBucket", _stop)
    monkeypatch.setenv("QUIRK_DB_PATH", str(tmp_path / "env.db"))

    def run(*extra: str):
        argv = ["quirk", "--quiet", "--config", str(cfg), "--rate-limit", "1",
                "--resume-scan-id", RUN_ID, *extra]
        monkeypatch.setattr(sys, "argv", argv)
        run_scan.main()

    return {"run": run, "config_db": str(config_db), "job_db": str(job_db)}


def _checkpoint(db: str, stage: str) -> None:
    write_scan_checkpoint(db, RUN_ID, stage, "completed")


def _count(db: str) -> int:
    from quirk.models import ScanCheckpoint

    with get_session(db) as s:
        return s.query(ScanCheckpoint).count()


def test_resume_reads_checkpoints_from_db_path(harness, capsys):
    """Checkpoints written under --db-path are found when resuming with it."""
    for stage in ("inventory", "tls", "reports"):
        _checkpoint(harness["job_db"], stage)
    assert _count(harness["job_db"]) == 3
    with pytest.raises(SystemExit) as exc:
        harness["run"]("--db-path", harness["job_db"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert RUN_ID in out and "already complete" in out
    assert _count(harness["job_db"]) == 3
    assert _count(harness["config_db"]) == 0


def test_in_progress_resume_counts_db_path_stages(harness, capsys):
    _checkpoint(harness["job_db"], "inventory")
    _checkpoint(harness["job_db"], "tls")
    with pytest.raises(_Stop):
        harness["run"]("--db-path", harness["job_db"])
    out = capsys.readouterr().out
    assert f"Resuming scan {RUN_ID}: 2 stages complete" in out


def test_resume_without_db_path_still_reads_config_db(harness, capsys):
    """No --db-path: checkpoints live in output.db_path (D-14) and are read there."""
    for stage in ("inventory", "reports"):
        _checkpoint(harness["config_db"], stage)
    with pytest.raises(SystemExit) as exc:
        harness["run"]()
    assert exc.value.code == 0
    assert "already complete" in capsys.readouterr().out


def test_resume_endpoints_still_come_from_output_db(harness, capsys):
    """Endpoints are flushed to output.db_path, so they are still read there."""
    from quirk.models import CryptoEndpoint

    _checkpoint(harness["job_db"], "inventory")
    with get_session(harness["config_db"]) as s:
        s.add(CryptoEndpoint(host="h", port=443, protocol="TLS",
                             scanned_at=datetime(2026, 12, 25, 10, 0, 0), scan_run_id=RUN_ID))
        s.commit()
    with pytest.raises(_Stop):
        harness["run"]("--db-path", harness["job_db"])
    out = capsys.readouterr().out
    assert f"Resuming scan {RUN_ID}: 1 stages complete, 1 endpoints loaded" in out
