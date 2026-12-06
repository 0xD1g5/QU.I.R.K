"""Unit tests for quirk.dashboard.api.report_index (Phase 251-01, D-02/D-03/A-02/A-03).

The resolver maps a scan id to the directory and stamp of its report files using
only DB rows and a cached run-stats index. Every test chdirs into tmp_path and
uses an isolated in-memory engine so the developer's real ./quirk-output and
output/jobs are never read.
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import sessionmaker

from quirk.dashboard.api import report_index
from quirk.dashboard.api.routes.reports import _FORMAT_FILENAME_TEMPLATES
from quirk.models import Base, CryptoEndpoint, ScanJob, ScheduledRun
from tests.conftest import make_isolated_memory_engine

ID = "2026-12-05T12:00:00.000000+00:00"
ID2 = "2026-12-04T09:00:00.000000+00:00"
ID3 = "2026-12-03T08:00:00.000000+00:00"


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    report_index.clear_cache()
    engine = make_isolated_memory_engine()
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = Session()
    outdir = tmp_path / "quirk-output"
    outdir.mkdir()
    yield db, outdir, tmp_path
    db.close()
    report_index.clear_cache()


def _stamp_group(directory: Path, stamp: str, started: str, ended: str = "2026-12-05T12:30:00+00:00"):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"run-stats-{stamp}.json").write_text(
        json.dumps({"started_utc": started, "ended_utc": ended})
    )
    for tpl in _FORMAT_FILENAME_TEMPLATES.values():
        (directory / tpl.format(stamp=stamp)).write_text("x")


def _known(db, scan_id):
    db.add(CryptoEndpoint(host="h", port=443, scan_run_id=scan_id))
    db.commit()


def _job(db, job_id, scan_id, status="completed"):
    db.add(ScanJob(job_id=job_id, status=status, target="t", profile="quick",
                   calibration="balanced", scan_run_id=scan_id,
                   completed_at=datetime(2026, 12, 5, 12, 30)))
    db.commit()


def test_job_dir_hit(env):
    db, outdir, tmp = env
    jid = str(uuid.uuid4())
    _stamp_group(tmp / "output" / "jobs" / jid, "20261205-120000", ID)
    _job(db, jid, ID)
    _known(db, ID)
    hit = report_index.resolve_scan(ID, db, outdir)
    assert hit is not None and not hit.running
    assert hit.stamp == "20261205-120000"
    assert hit.scan_time == "2026-12-05T12:30:00+00:00"
    assert Path(hit.directory).resolve() == (tmp / "output" / "jobs" / jid).resolve()


def test_cli_outdir_hit(env):
    db, outdir, _ = env
    _stamp_group(outdir, "20261205-120000", ID)
    _known(db, ID)
    hit = report_index.resolve_scan(ID, db, outdir)
    assert hit is not None
    assert Path(hit.directory).resolve() == outdir.resolve()


def test_scheduled_run_row_outside_outdir(env):
    db, outdir, tmp = env
    sdir = tmp / "output" / "scheduled" / "n" / "ts"
    _stamp_group(sdir, "20261205-120000", ID)
    _known(db, ID)
    db.add(ScheduledRun(schedule_id=1, dispatched_at=datetime(2026, 12, 5), status="completed",
                        scan_output_path=str(sdir)))
    db.add(ScheduledRun(schedule_id=1, dispatched_at=datetime(2026, 12, 5), status="completed",
                        scan_output_path="INTERRUPTED"))
    db.add(ScheduledRun(schedule_id=1, dispatched_at=datetime(2026, 12, 5), status="completed",
                        scan_output_path=None))
    db.add(ScheduledRun(schedule_id=1, dispatched_at=datetime(2026, 12, 5), status="completed",
                        scan_output_path=str(tmp / "not-a-dir.txt")))
    db.commit()
    hit = report_index.resolve_scan(ID, db, outdir)
    assert hit is not None
    assert Path(hit.directory).resolve() == sdir.resolve()


def test_scheduled_under_outdir(env):
    db, outdir, _ = env
    sdir = outdir / "scheduled" / "n" / "ts"
    _stamp_group(sdir, "20261205-120000", ID)
    _known(db, ID)
    hit = report_index.resolve_scan(ID, db, outdir)
    assert hit is not None
    assert Path(hit.directory).resolve() == sdir.resolve()


def test_resume_newest_stamp_wins_across_sources(env):
    db, outdir, tmp = env
    jid = str(uuid.uuid4())
    _stamp_group(tmp / "output" / "jobs" / jid, "20261205-120000", ID)
    _stamp_group(outdir, "20261205-130000", ID)
    _job(db, jid, ID)
    _known(db, ID)
    hit = report_index.resolve_scan(ID, db, outdir)
    assert hit is not None and hit.stamp == "20261205-130000"
    assert Path(hit.directory).resolve() == outdir.resolve()


def test_same_dir_resume_newest_stamp(env):
    db, outdir, _ = env
    _stamp_group(outdir, "20261205-120000", ID)
    _stamp_group(outdir, "20261205-140000", ID)
    _known(db, ID)
    assert report_index.resolve_scan(ID, db, outdir).stamp == "20261205-140000"


def test_a02_unknown_to_db_is_dropped(env):
    db, outdir, _ = env
    _stamp_group(outdir, "20261205-120000", "2026-01-01T00:00:00+00:00")
    assert report_index.resolve_scan("2026-01-01T00:00:00+00:00", db, outdir) is None
    assert report_index.resolve_latest(db, outdir) is None


@pytest.mark.parametrize("bad", [
    "", "unknown", "2026-05-14 11:51:54", "../../etc/passwd", "..%2F..", "/etc/passwd",
])
def test_bad_ids_return_none(env, bad):
    db, outdir, tmp = env
    # Plant a run-stats at the traversal target; it must never be returned.
    _stamp_group(outdir, "20261205-120000", ID)
    _known(db, ID)
    planted = tmp / "etc"
    _stamp_group(planted, "20261205-120000", bad or "x")
    assert report_index.resolve_scan(bad, db, outdir) is None


def test_non_uuid_job_id_ignored(env):
    db, outdir, tmp = env
    _stamp_group(tmp / "output" / "jobs" / "evil", "20261205-120000", ID)
    _job(db, "evil", ID)
    _known(db, ID)
    assert report_index.resolve_scan(ID, db, outdir) is None


def test_running_job(env):
    db, outdir, _ = env
    jid = str(uuid.uuid4())
    _job(db, jid, ID, status="running")
    hit = report_index.resolve_scan(ID, db, outdir)
    assert hit is not None and hit.running is True and hit.directory is None


def test_latest_picks_newest_across_sources(env):
    db, outdir, tmp = env
    jid = str(uuid.uuid4())
    _stamp_group(tmp / "output" / "jobs" / jid, "20261205-120000", ID)
    _stamp_group(outdir, "20261204-090000", ID2)
    _stamp_group(outdir / "scheduled" / "n" / "ts", "20261203-080000", ID3)
    _job(db, jid, ID)
    for i in (ID, ID2, ID3):
        _known(db, i)
    hit = report_index.resolve_latest(db, outdir)
    assert hit is not None and hit.stamp == "20261205-120000"
    assert Path(hit.directory).resolve() == (tmp / "output" / "jobs" / jid).resolve()


def test_latest_none_when_empty(env):
    db, outdir, _ = env
    assert report_index.resolve_latest(db, outdir) is None


def test_cache_invalidates_and_avoids_rereads(env, monkeypatch):
    db, outdir, _ = env
    _stamp_group(outdir, "20261204-090000", ID2)
    _known(db, ID2)
    _known(db, ID)
    assert report_index.resolve_scan(ID, db, outdir) is None

    reads = []
    real_loads = json.loads

    def counting(*a, **k):
        reads.append(1)
        return real_loads(*a, **k)

    monkeypatch.setattr(report_index.json, "loads", counting)
    report_index.resolve_scan(ID2, db, outdir)
    report_index.resolve_scan(ID2, db, outdir)
    assert reads == []  # unchanged dir: served from cache, no re-read

    _stamp_group(outdir, "20261205-120000", ID)
    st = os.stat(outdir)
    os.utime(outdir, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    hit = report_index.resolve_scan(ID, db, outdir)
    assert hit is not None and hit.stamp == "20261205-120000"
    assert reads  # re-indexed after the dir changed


# ------------------------------------------------- 251 review WR-04: in-place rewrites

def _pin_dir_mtime(directory: Path, st) -> None:
    os.utime(directory, ns=(st.st_atime_ns, st.st_mtime_ns))


def test_wr04_truncated_run_stats_is_retried_after_completion(env):
    db, outdir, _ = env
    _known(db, ID)
    rs = outdir / "run-stats-20261205-120000.json"
    rs.write_text('{"started_utc": "2026-12')  # create, half-written
    st = os.stat(outdir)
    assert report_index.resolve_scan(ID, db, outdir) is None
    # json.dump finishes in place: the directory mtime does not move.
    rs.write_text(json.dumps({"started_utc": ID, "ended_utc": "2026-12-05T12:30:00+00:00"}))
    _pin_dir_mtime(outdir, st)
    assert os.stat(outdir).st_mtime_ns == st.st_mtime_ns
    hit = report_index.resolve_scan(ID, db, outdir)
    assert hit is not None and hit.stamp == "20261205-120000"


def test_wr04_in_place_rewrite_of_valid_run_stats_is_seen(env):
    db, outdir, _ = env
    _known(db, ID)
    _known(db, ID2)
    rs = outdir / "run-stats-20261205-120000.json"
    rs.write_text(json.dumps({"started_utc": ID2}))
    st = os.stat(outdir)
    assert report_index.resolve_scan(ID2, db, outdir) is not None
    rs.write_text(json.dumps({"started_utc": ID, "ended_utc": "2026-12-05T12:30:00+00:00"}))
    fst = os.stat(rs)
    os.utime(rs, ns=(fst.st_atime_ns, fst.st_mtime_ns + 2_000_000_000))
    _pin_dir_mtime(outdir, st)
    assert report_index.resolve_scan(ID, db, outdir) is not None
    assert report_index.resolve_scan(ID2, db, outdir) is None


# ------------------------------------------------- 251 review WR-05: scheduled lookup

def _sched_run(db, path, *, dispatched, completed):
    db.add(ScheduledRun(schedule_id=1, dispatched_at=dispatched, completed_at=completed,
                        status="completed", scan_output_path=path))


def test_wr05_older_scheduled_run_beyond_newest_200_resolves(env):
    db, outdir, tmp = env
    sdir = tmp / "elsewhere" / "scheduled" / "n" / "old"
    _stamp_group(sdir, "20261205-120000", ID)
    _known(db, ID)
    # The matching run is the OLDEST row; 250 newer runs point elsewhere.
    _sched_run(db, str(sdir), dispatched=datetime(2026, 12, 5, 11, 59, 58),
               completed=datetime(2026, 12, 5, 12, 31))
    for i in range(250):
        _sched_run(db, str(tmp / "missing" / str(i)),
                   dispatched=datetime(2026, 12, 6, 0, 0), completed=datetime(2026, 12, 6, 0, 1))
    db.commit()
    hit = report_index.resolve_scan(ID, db, outdir)
    assert hit is not None
    assert Path(hit.directory).resolve() == sdir.resolve()


def test_wr05_scheduled_run_matched_by_scan_id_column(env):
    db, outdir, tmp = env
    sdir = tmp / "elsewhere" / "by-id"
    _stamp_group(sdir, "20261205-120000", ID)
    _known(db, ID)
    db.add(ScheduledRun(schedule_id=1, dispatched_at=datetime(2020, 1, 1), status="completed",
                        completed_at=datetime(2020, 1, 1), scan_output_path=str(sdir), scan_id=ID))
    for i in range(250):
        _sched_run(db, str(tmp / "missing" / str(i)),
                   dispatched=datetime(2026, 12, 6, 0, 0), completed=datetime(2026, 12, 6, 0, 1))
    db.commit()
    assert report_index.resolve_scan(ID, db, outdir) is not None


def test_wr05_relative_scheduled_path_resolves_against_server_cwd_and_warns(env, caplog):
    db, outdir, tmp = env
    sdir = tmp / "output" / "scheduled" / "n" / "rel"
    _stamp_group(sdir, "20261205-120000", ID)
    _known(db, ID)
    _sched_run(db, "output/scheduled/n/rel", dispatched=datetime(2026, 12, 5, 11, 59),
               completed=datetime(2026, 12, 5, 12, 31))
    _sched_run(db, "nowhere/scheduled/n/gone", dispatched=datetime(2026, 12, 5, 11, 59),
               completed=datetime(2026, 12, 5, 12, 31))
    db.commit()
    with caplog.at_level("WARNING", logger="quirk.dashboard.api.report_index"):
        hit = report_index.resolve_scan(ID, db, outdir)
    assert hit is not None
    assert Path(hit.directory).resolve() == sdir.resolve()
    assert any("nowhere/scheduled/n/gone" in r.getMessage() for r in caplog.records)


# ------------------------------------------------- 251 review WR-07: latest == shown scan

def _endpoint(db, scan_id, scanned_at):
    db.add(CryptoEndpoint(host="h", port=443, scan_run_id=scan_id, scanned_at=scanned_at))
    db.commit()


def test_wr07_latest_is_the_scan_the_executive_page_shows(env):
    """Scan A has the newest endpoints (what /api/scan/latest shows); scan B
    started earlier but finished rendering later. Latest must be A's report."""
    db, outdir, tmp = env
    ja, jb = str(uuid.uuid4()), str(uuid.uuid4())
    _stamp_group(tmp / "output" / "jobs" / ja, "20261205-123000", ID)
    _stamp_group(tmp / "output" / "jobs" / jb, "20261205-130000", ID2)
    _job(db, ja, ID)
    _job(db, jb, ID2)
    _endpoint(db, ID2, datetime(2026, 12, 5, 11, 0))
    _endpoint(db, ID, datetime(2026, 12, 5, 12, 5))
    hit = report_index.resolve_latest(db, outdir)
    assert hit is not None and hit.directory is not None
    assert hit.stamp == "20261205-123000"
    assert Path(hit.directory).resolve() == (tmp / "output" / "jobs" / ja).resolve()


def test_wr07_shown_scan_without_files_never_serves_another_scan(env):
    db, outdir, _ = env
    _stamp_group(outdir, "20261205-130000", ID2)
    _endpoint(db, ID2, datetime(2026, 12, 5, 11, 0))
    _endpoint(db, ID, datetime(2026, 12, 5, 12, 5))  # shown, but no report files
    hit = report_index.resolve_latest(db, outdir)
    assert hit is not None
    assert hit.directory is None and hit.stamp is None
    assert hit.shown_scan_id == ID


def test_wr07_shown_scan_excludes_incomplete_runs(env):
    from quirk.models import ScanCheckpoint

    db, outdir, _ = env
    _stamp_group(outdir, "20261205-130000", ID2)
    _endpoint(db, ID2, datetime(2026, 12, 5, 11, 0))
    _endpoint(db, ID, datetime(2026, 12, 5, 12, 5))
    db.add(ScanCheckpoint(scan_run_id=ID, stage="tls", status="completed",
                          completed_at=datetime(2026, 12, 5, 12, 6)))
    db.commit()
    hit = report_index.resolve_latest(db, outdir)
    assert hit is not None and hit.stamp == "20261205-130000"
