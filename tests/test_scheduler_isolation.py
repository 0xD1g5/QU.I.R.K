"""Phase 260 SECG-07 (SC6, D-16, D-17, A-03, A-04): one bad schedule cannot stop
the scheduler daemon.

How SC6 maps onto the code (G17):

* The scan config (``--scan-config``) and the DB path (``--config``) are
  daemon-wide, not per schedule: ``ScheduledScan`` has no config column. So
  "one partial-config schedule and one resolver-exit schedule" cannot be two
  rows of one real daemon run. SC6 is proven in two parts.
* (1) Unit proof, ``test_one_bad_schedule_does_not_stop_the_others``: three
  schedules due on one tick, with failures injected per schedule (keyed on the
  schedule name): ``load_config`` raises ``KeyError('assessment')`` for A, the
  DB-path resolver raises ``ValueError`` for B. A and B each record a failed
  run with a reason; C is dispatched on that tick and again on the next.
* (2) Real-shape proof, two legs:
  (a) a real partial YAML on disk and a real file DB: the daemon records a
      failed run, and after the YAML is fixed it dispatches;
  (b) a real two-DB working directory (``./quirk.db`` + ``./quirk-output/
      quirk.db``) with ``--config :memory:``, the only configuration that
      resolves the DB per dispatch. A plain ``:memory:`` daemon opens a fresh,
      empty database for every session and cannot hold ``scheduled_runs``
      (260-RESEARCH Pitfall 7), so the daemon's own session store here is an
      injected shared in-memory engine (StaticPool, patched ``get_engine``,
      A-03). The two DB files are real and the real resolver reads them.

Every node runs in ``tmp_path`` with QUIRK_DB_PATH unset; ``subprocess.Popen``
is always stubbed, so no scan is launched; the clock is frozen and advanced by
the test.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

import quirk.cli.scheduler_cmd as sc
import quirk.db as qdb
from quirk.db import get_session, init_db
from quirk.models import ScheduledRun, ScheduledScan

REPO_ROOT = Path(__file__).resolve().parent.parent
T0 = datetime(2026, 12, 9, 10, 30)  # one hourly slot (10:00) is due at T0
HOURLY = "0 * * * *"
PARTIAL_YAML = "scan:\n  concurrency: 5\n"  # no `assessment` key


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def cwd(tmp_path, monkeypatch):
    """tmp cwd, QUIRK_DB_PATH unset, no server config, output under tmp."""
    root_db = REPO_ROOT / "quirk.db"
    existed = root_db.exists()
    monkeypatch.delenv("QUIRK_DB_PATH", raising=False)
    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(tmp_path / "absent-server.yaml"))
    monkeypatch.setenv("QUIRK_OUTPUT_DIR", str(tmp_path / "output"))
    monkeypatch.chdir(tmp_path)
    assert Path.cwd().resolve() != REPO_ROOT
    yield tmp_path
    assert root_db.exists() == existed, "node created ./quirk.db in the repo root"


class _Clock:
    def __init__(self, now: datetime):
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture(autouse=True)
def _no_pending_records(monkeypatch):
    """R2-WR-01: the daemon's in-memory record of unrecorded failures starts empty."""
    if hasattr(sc, "_PENDING_FAILURE_RECORDS"):
        monkeypatch.setattr(sc, "_PENDING_FAILURE_RECORDS", {})


@pytest.fixture
def clock(monkeypatch):
    c = _Clock(T0)
    monkeypatch.setattr(sc, "_utcnow_naive", c)
    return c


class FakePopen:
    def __init__(self, returncode: int = 0):
        self.returncode = returncode
        self.stdout = None
        self.stderr = None

    def communicate(self):
        return b"", b""


@pytest.fixture
def popen(monkeypatch):
    """Stub Popen; record every argv. Set ``.returncode`` / ``.raises``."""

    class _Recorder:
        def __init__(self):
            self.calls: list[list[str]] = []
            self.returncode = 0
            self.raises: BaseException | None = None

        def __call__(self, cmd, **kwargs):
            if self.raises is not None:
                raise self.raises
            self.calls.append(list(cmd))
            return FakePopen(self.returncode)

    rec = _Recorder()
    monkeypatch.setattr(sc.subprocess, "Popen", rec)
    return rec


@pytest.fixture
def shared_memory_engine(monkeypatch):
    """One in-memory SQLite DB shared by every session opened on ':memory:'.

    A-03: the daemon's ``get_session(':memory:')`` otherwise builds a new
    engine, and so a new empty database, per call.
    """
    engine = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    real_get_engine = qdb.get_engine

    def _get_engine(db_path):
        if db_path == ":memory:":
            return engine
        return real_get_engine(db_path)

    monkeypatch.setattr(qdb, "get_engine", _get_engine)
    yield engine
    engine.dispose()


@pytest.fixture
def current(monkeypatch):
    """Record the name of the schedule being dispatched (real dispatch runs)."""
    holder = {"name": None}
    real = sc._dispatch_schedule

    def spy(schedule, db, config_path, scan_config_path=None):
        holder["name"] = schedule.name
        return real(schedule, db, config_path, scan_config_path=scan_config_path)

    monkeypatch.setattr(sc, "_dispatch_schedule", spy)
    return holder


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _file_db(root: Path, name: str = "daemon.db") -> str:
    path = str(root / name)
    init_db(path).dispose()
    return path


LAST_RUN = T0 - timedelta(hours=1, minutes=30)  # 09:00: the 10:00 slot is due at T0


def _add(db_path: str, name: str, *, target: str = "127.0.0.1",
         cron: str = HOURLY, last_run_at: datetime | None = LAST_RUN) -> int:
    with get_session(db_path) as db:
        row = ScheduledScan(
            name=name, cron_expr=cron, target=target, profile=None, enabled=True,
            last_run_at=last_run_at, created_at=T0 - timedelta(days=1),
        )
        db.add(row)
        db.flush()
        return row.id


def _runs(db_path: str, sid: int | None = None) -> list[ScheduledRun]:
    with get_session(db_path) as db:
        q = db.query(ScheduledRun)
        if sid is not None:
            q = q.filter(ScheduledRun.schedule_id == sid)
        return q.order_by(ScheduledRun.id).all()


def _full_yaml(path: Path) -> str:
    path.write_text(yaml.safe_dump(sc._MINIMAL_SCAN_CONFIG), encoding="utf-8")
    return str(path)


def _tick(db_path: str, config_path: str, scan_config_path: str | None = None) -> None:
    with get_session(db_path) as db:
        sc._check_and_dispatch_due(db, config_path, scan_config_path=scan_config_path)


# ---------------------------------------------------------------------------
# SC6 (1): unit proof
# ---------------------------------------------------------------------------


def test_one_bad_schedule_does_not_stop_the_others(cwd, clock, popen, current, monkeypatch):
    db_path = _file_db(cwd)
    a = _add(db_path, "sched-a")
    b = _add(db_path, "sched-b")
    c = _add(db_path, "sched-c")
    scan_cfg = _full_yaml(cwd / "scan.yaml")

    real_load = sc.load_config

    def fake_load(path):
        if current["name"] == "sched-a":
            raise KeyError("assessment")
        return real_load(path)

    def fake_default_db_path():
        if current["name"] == "sched-b":
            raise ValueError("Multiple QU.I.R.K. DBs found; set QUIRK_DB_PATH explicitly")
        return str(cwd / "scan-target.db")

    monkeypatch.setattr(sc, "load_config", fake_load)
    monkeypatch.setattr("quirk.dashboard.api.deps._default_db_path", fake_default_db_path)

    # ":memory:" is the daemon DB argument that resolves the DB per dispatch.
    _tick(db_path, ":memory:", scan_cfg)

    ra, rb, rc = _runs(db_path, a), _runs(db_path, b), _runs(db_path, c)
    assert [r.status for r in ra] == ["failed"]
    assert ra[0].failure_reason.startswith("scan-config-unreadable")
    assert [r.status for r in rb] == ["failed"]
    assert rb[0].failure_reason.startswith("db-path-ambiguous")
    assert [r.status for r in rc] == ["completed"]
    assert len(popen.calls) == 1

    # Next tick, past C's next hourly slot: C dispatches again.
    clock.now = T0 + timedelta(minutes=31)
    _tick(db_path, ":memory:", scan_cfg)
    assert [r.status for r in _runs(db_path, c)] == ["completed", "completed"]
    assert len(popen.calls) == 2


# ---------------------------------------------------------------------------
# A-04: a boundary failure fails once per scheduled occurrence
# ---------------------------------------------------------------------------


def test_failed_dispatch_records_one_row_per_cadence_window(cwd, clock, popen):
    db_path = _file_db(cwd)
    sid = _add(db_path, "partial")
    partial = cwd / "partial.yaml"
    partial.write_text(PARTIAL_YAML, encoding="utf-8")

    _tick(db_path, db_path, str(partial))
    clock.now = T0 + timedelta(minutes=15)  # same hourly window (next slot 11:00)
    _tick(db_path, db_path, str(partial))

    runs = _runs(db_path, sid)
    assert [r.status for r in runs] == ["failed"]
    assert runs[0].failure_reason.startswith("scan-config-unreadable")

    clock.now = T0 + timedelta(minutes=31)  # next window: fails once more
    _tick(db_path, db_path, str(partial))
    assert len(_runs(db_path, sid)) == 2
    assert popen.calls == []


@pytest.mark.parametrize("path", ["no-target", "server-config-unreadable"])
def test_early_failure_paths_record_one_row_per_cadence_window(cwd, clock, popen, monkeypatch, path):
    """WR-03: A-04's advance also covers these two in-function paths (only
    CONFIG-005 is left out by A-04)."""
    db_path = _file_db(cwd)
    if path == "no-target":
        sid = _add(db_path, "no-target", target="")
    else:
        bad = cwd / "server.yaml"
        bad.write_text("security: [unclosed\n", encoding="utf-8")
        monkeypatch.setenv("QUIRK_CONFIG_PATH", str(bad))
        sid = _add(db_path, "server-bad")

    _tick(db_path, db_path)
    clock.now = T0 + timedelta(minutes=15)  # same hourly window (next slot 11:00)
    _tick(db_path, db_path)

    runs = _runs(db_path, sid)
    assert [r.status for r in runs] == ["failed"]
    assert runs[0].failure_reason.startswith(path)

    clock.now = T0 + timedelta(minutes=31)  # next window: fails once more
    _tick(db_path, db_path)
    assert len(_runs(db_path, sid)) == 2
    assert popen.calls == []


# ---------------------------------------------------------------------------
# WR-01: a failure after the "running" commit finishes that same row
# ---------------------------------------------------------------------------


def _bad_resolve_path(monkeypatch):
    """Make ``output_dir.resolve()`` (after the "running" commit) raise."""

    class _BadPath(type(Path())):
        def resolve(self, strict=False):
            raise OSError("output dir unavailable")

    monkeypatch.setattr(sc, "Path", _BadPath)


@pytest.mark.parametrize("returncode, status, reason_start", [
    (0, "completed", None),
    (3, "failed", "scan-exit-3"),
], ids=["scan-exit-0", "scan-exit-3"])
def test_failure_after_running_commit_finishes_the_same_row(
    cwd, clock, popen, monkeypatch, returncode, status, reason_start,
):
    from quirk.dashboard.api.routes.schedules import _last_run_fields

    db_path = _file_db(cwd)
    sid = _add(db_path, "late-fail")
    popen.returncode = returncode
    _bad_resolve_path(monkeypatch)

    _tick(db_path, db_path)

    runs = _runs(db_path, sid)
    assert len(runs) == 1, [(r.status, r.failure_reason) for r in runs]
    assert runs[0].status == status
    assert runs[0].completed_at is not None
    if reason_start is None:
        assert runs[0].failure_reason is None
    else:
        assert runs[0].failure_reason.startswith(reason_start)
    assert len(popen.calls) == 1

    # The dashboard's latest-run read shows the outcome, not a stuck "running".
    with get_session(db_path) as db:
        assert _last_run_fields(db, sid) == (status, runs[0].failure_reason)
        assert db.get(ScheduledScan, sid).last_run_at == T0


@pytest.mark.parametrize("returncode, status", [(0, "completed"), (3, "failed")],
                         ids=["scan-exit-0", "scan-exit-3"])
def test_boundary_finished_scan_keeps_output_path_and_fires_hooks(
    cwd, clock, popen, monkeypatch, caplog, returncode, status,
):
    """R2-IN-01: a scan finished by the boundary keeps its output path, its
    notification and SIEM hooks still run, and an exit-0 scan is not logged as
    an ERROR."""
    import quirk.notify.dispatcher as notify
    import quirk.siem.dispatcher as siem

    db_path = _file_db(cwd)
    sid = _add(db_path, "late-fail")
    popen.returncode = returncode
    _bad_resolve_path(monkeypatch)
    hooks = []
    monkeypatch.setattr(notify, "dispatch_notifications",
                        lambda run, schedule, db: hooks.append(("notify", run.status)))
    monkeypatch.setattr(siem, "export_after_scan_hook",
                        lambda run, schedule, db: hooks.append(("siem", run.status)))
    caplog.set_level(logging.WARNING, logger="quirk.cli.scheduler_cmd")

    _tick(db_path, db_path)

    runs = _runs(db_path, sid)
    assert [r.status for r in runs] == [status]
    assert runs[0].scan_output_path, "boundary-finished run lost its output path"
    assert "scheduled" in runs[0].scan_output_path and "late-fail" in runs[0].scan_output_path
    assert hooks == [("notify", status), ("siem", status)]
    errors = [r for r in caplog.records if r.levelno >= logging.ERROR and "late-fail" in r.getMessage()]
    if returncode == 0:
        assert errors == [], [r.getMessage() for r in errors]


def test_failure_after_running_commit_without_scan_outcome_reads_failed(cwd, clock):
    """A failure with no scan outcome marks the committed running row failed."""
    from quirk.dashboard.api.routes.schedules import _last_run_fields

    db_path = _file_db(cwd)
    sid = _add(db_path, "late-fail")
    with get_session(db_path) as db:
        row = ScheduledRun(schedule_id=sid, dispatched_at=T0, status="running")
        db.add(row)
        db.flush()
        run_id = row.id

    with get_session(db_path) as db:
        sc._record_dispatch_failure(
            db, sid, "late-fail", T0 - timedelta(seconds=1),
            sc.ScheduleDispatchError("dispatch-error", OSError("disk full"), run_id=run_id),
        )
        status, reason = _last_run_fields(db, sid)

    runs = _runs(db_path, sid)
    assert [(r.id, r.status) for r in runs] == [(run_id, "failed")]
    assert status == "failed"
    assert reason == "dispatch-error: OSError: disk full"


def test_schedule_deleted_mid_dispatch_adds_no_row(cwd, clock, monkeypatch):
    db_path = _file_db(cwd)
    sid = _add(db_path, "deleted")

    class _DeletingPopen(FakePopen):
        def communicate(self):
            # The dashboard's DELETE /api/schedules/{id} while the scan runs.
            with get_session(db_path) as other:
                other.query(ScheduledRun).filter(
                    ScheduledRun.schedule_id == sid
                ).delete(synchronize_session=False)
                other.delete(other.get(ScheduledScan, sid))
            return b"", b""

    monkeypatch.setattr(sc.subprocess, "Popen", lambda cmd, **k: _DeletingPopen(0))

    _tick(db_path, db_path)

    assert _runs(db_path) == []


def test_completed_run_clears_a_reason_written_by_another_process(cwd, clock, monkeypatch):
    """IN-02: another daemon's stale-run recovery can mark the row failed while
    this scan runs; when the scan then exits 0 the row reads completed with no
    reason."""
    db_path = _file_db(cwd)
    sid = _add(db_path, "long-scan")

    class _RecoveredPopen(FakePopen):
        def communicate(self):
            with get_session(db_path) as other:
                row = other.query(ScheduledRun).filter(ScheduledRun.schedule_id == sid).one()
                row.status = "failed"
                row.failure_reason = "interrupted: the scheduler stopped"
            return b"", b""

    monkeypatch.setattr(sc.subprocess, "Popen", lambda cmd, **k: _RecoveredPopen(0))

    _tick(db_path, db_path)

    runs = _runs(db_path, sid)
    assert [(r.status, r.failure_reason) for r in runs] == [("completed", None)]


# ---------------------------------------------------------------------------
# WR-02: a DB error while recording the failure does not stop the daemon
# ---------------------------------------------------------------------------


def test_recording_failure_does_not_stop_the_tick(cwd, clock, popen, monkeypatch, caplog):
    db_path = _file_db(cwd)
    a = _add(db_path, "sched-a")
    b = _add(db_path, "sched-b")
    calls = []

    def boom_dispatch(schedule, db, config_path, scan_config_path=None):
        calls.append(schedule.name)
        raise RuntimeError("database is locked")

    def boom_reason(*args, **kwargs):  # first step of recording the failure
        raise RuntimeError("database is locked")

    monkeypatch.setattr(sc, "_dispatch_schedule", boom_dispatch)
    monkeypatch.setattr(sc, "_failure_reason", boom_reason)
    caplog.set_level(logging.ERROR, logger="quirk.cli.scheduler_cmd")

    _tick(db_path, db_path)  # must not raise

    assert calls == ["sched-a", "sched-b"]
    assert any("could not be recorded" in r.getMessage() for r in caplog.records)
    assert _runs(db_path, a) == [] and _runs(db_path, b) == []


def test_recording_guard_does_not_swallow_keyboardinterrupt(cwd, clock, popen, monkeypatch):
    db_path = _file_db(cwd)
    _add(db_path, "sched-a")

    def boom_dispatch(schedule, db, config_path, scan_config_path=None):
        raise RuntimeError("database is locked")

    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt()

    monkeypatch.setattr(sc, "_dispatch_schedule", boom_dispatch)
    monkeypatch.setattr(sc, "_failure_reason", interrupt)

    with pytest.raises(KeyboardInterrupt):
        _tick(db_path, db_path)


def test_daemon_loop_survives_a_failing_tick(cwd, clock, popen, monkeypatch, caplog):
    db_path = _file_db(cwd)
    ticks = []

    def flaky_tick(db, config_path, scan_config_path=None):
        ticks.append(1)
        if len(ticks) == 1:
            raise RuntimeError("database is locked")
        sc._stop_flag = True
        return 0

    monkeypatch.setattr(sc, "_stop_flag", False)
    monkeypatch.setattr(sc, "_check_and_dispatch_due", flaky_tick)
    monkeypatch.setattr(sc.time, "sleep", lambda s: None)
    monkeypatch.setattr(sc.signal, "signal", lambda *a: None)
    caplog.set_level(logging.ERROR, logger="quirk.cli.scheduler_cmd")

    sc.run_scheduler(["run", "--config", db_path])

    assert ticks == [1, 1]
    assert any("Scheduler tick failed" in r.getMessage() for r in caplog.records)


def test_daemon_loop_still_stops_on_systemexit(cwd, clock, popen, monkeypatch):
    db_path = _file_db(cwd)

    calls = []

    def stop_tick(db, config_path, scan_config_path=None):
        calls.append(1)
        if len(calls) > 1:  # a swallowed SystemExit must not loop forever here
            sc._stop_flag = True
            return 0
        raise SystemExit(0)

    monkeypatch.setattr(sc, "_stop_flag", False)
    monkeypatch.setattr(sc, "_check_and_dispatch_due", stop_tick)
    monkeypatch.setattr(sc.time, "sleep", lambda s: None)
    monkeypatch.setattr(sc.signal, "signal", lambda *a: None)

    with pytest.raises(SystemExit):
        sc.run_scheduler(["run", "--config", db_path])


# ---------------------------------------------------------------------------
# R2-WR-01: the late write AND its recording fail (a locked database)
# ---------------------------------------------------------------------------


@pytest.fixture
def locked_commits(monkeypatch):
    """Make the next ``n`` Session.commit() calls raise "database is locked"."""
    import sqlite3

    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session

    state = {"left": 0, "raised": 0}
    real_commit = Session.commit

    def commit(self):
        if state["left"] > 0:
            state["left"] -= 1
            state["raised"] += 1
            raise OperationalError("COMMIT", {}, sqlite3.OperationalError("database is locked"))
        return real_commit(self)

    monkeypatch.setattr(Session, "commit", commit)
    return state


def test_unrecordable_late_failure_is_finished_later_and_not_rerun(
    cwd, clock, monkeypatch, locked_commits,
):
    from quirk.dashboard.api.routes.schedules import _last_run_fields

    db_path = _file_db(cwd)
    sid = _add(db_path, "locked")
    launches = []

    class _LockingPopen(FakePopen):
        def communicate(self):
            # The scan ran; the database is now locked for the outcome write,
            # the boundary's recording, and its best-effort advance.
            locked_commits["left"] = 3
            return b"", b""

    def spawn(cmd, **kwargs):
        launches.append(cmd)
        return _LockingPopen(0)

    monkeypatch.setattr(sc.subprocess, "Popen", spawn)

    _tick(db_path, db_path)  # must not raise
    assert locked_commits["raised"] == 3
    assert [r.status for r in _runs(db_path, sid)] == ["running"]

    clock.now = T0 + timedelta(minutes=1)  # same window; the lock has cleared
    _tick(db_path, db_path)

    assert len(launches) == 1, "the scan was started again inside its window"
    runs = _runs(db_path, sid)
    assert [(r.status, r.failure_reason) for r in runs] == [("completed", None)]
    with get_session(db_path) as db:
        assert db.get(ScheduledScan, sid).last_run_at == T0
        assert _last_run_fields(db, sid) == ("completed", None)

    clock.now = T0 + timedelta(minutes=31)  # next window: runs again
    _tick(db_path, db_path)
    assert len(launches) == 2


def test_unrecordable_failure_does_not_rerun_while_the_retry_still_fails(
    cwd, clock, monkeypatch, locked_commits,
):
    """While the earlier failure still cannot be written, the schedule is not
    started again before its next scheduled time, even though the database
    accepts the new run itself."""
    db_path = _file_db(cwd)
    sid = _add(db_path, "locked")
    launches = []

    class _LockingPopen(FakePopen):
        def communicate(self):
            locked_commits["left"] = 3
            return b"", b""

    def spawn(cmd, **kwargs):
        launches.append(cmd)
        return _LockingPopen(0)

    monkeypatch.setattr(sc.subprocess, "Popen", spawn)

    _tick(db_path, db_path)
    clock.now = T0 + timedelta(minutes=1)
    locked_commits["left"] = 1  # only the retried write is locked this time
    _tick(db_path, db_path)

    assert len(launches) == 1
    assert [r.status for r in _runs(db_path, sid)] == ["running"]
    assert sid in sc._PENDING_FAILURE_RECORDS

    clock.now = T0 + timedelta(minutes=2)
    _tick(db_path, db_path)
    assert len(launches) == 1
    assert [r.status for r in _runs(db_path, sid)] == ["completed"]
    assert sc._PENDING_FAILURE_RECORDS == {}


# ---------------------------------------------------------------------------
# R3-IN-02 / R3-IN-01: what a waiting failure record holds, and how many
# ---------------------------------------------------------------------------


class _Output:
    """Stand-in for captured scan output, so a test can see whether it is freed."""


def test_waiting_failure_record_does_not_retain_the_scan_output(
    cwd, clock, monkeypatch, locked_commits,
):
    import gc
    import weakref

    db_path = _file_db(cwd)
    _add(db_path, "locked")
    refs = []

    class _LockingPopen(FakePopen):
        def communicate(self):
            out = _Output()
            refs.append(weakref.ref(out))
            locked_commits["left"] = 3
            return out, b""

    monkeypatch.setattr(sc.subprocess, "Popen", lambda cmd, **k: _LockingPopen(0))

    _tick(db_path, db_path)
    assert sc._PENDING_FAILURE_RECORDS, "expected a waiting record"
    gc.collect()
    assert refs[0]() is None, "the waiting record still holds the scan's frames"
    for records in sc._PENDING_FAILURE_RECORDS.values():
        for record in records:
            assert not any(isinstance(v, BaseException) for v in vars(record).values())


def test_a_second_waiting_failure_does_not_replace_the_first(
    cwd, clock, monkeypatch, locked_commits,
):
    """Every-minute schedule: the database stays unwritable across two cron
    times, so two dispatches fail and neither can be recorded. Both runs are
    finished once the database accepts writes."""
    db_path = _file_db(cwd)
    sid = _add(db_path, "minutely", cron="* * * * *", last_run_at=None)

    class _LockingPopen(FakePopen):
        def communicate(self):
            locked_commits["left"] = 3
            return b"", b""

    monkeypatch.setattr(sc.subprocess, "Popen", lambda cmd, **k: _LockingPopen(0))

    _tick(db_path, db_path)                     # dispatch 1: unrecorded
    clock.now = T0 + timedelta(minutes=2)
    locked_commits["left"] = 1                  # the retry of record 1 fails
    _tick(db_path, db_path)                     # dispatch 2: unrecorded too
    assert [r.status for r in _runs(db_path, sid)] == ["running", "running"]

    clock.now = T0 + timedelta(minutes=2, seconds=30)
    _tick(db_path, db_path)                     # database writable again
    assert [r.status for r in _runs(db_path, sid)] == ["completed", "completed"]
    assert sc._PENDING_FAILURE_RECORDS == {}


def test_daemon_loop_recovers_stale_runs_at_every_check(cwd, clock, popen, monkeypatch):
    """A stale running row that appears after start-up is marked interrupted
    by the loop itself, without a restart."""
    db_path = _file_db(cwd)
    sid = _add(db_path, "stale")
    seen = []

    def tick(db, config_path, scan_config_path=None):
        seen.append(1)
        if len(seen) == 1:
            db.add(ScheduledRun(schedule_id=sid, dispatched_at=T0 - timedelta(hours=3),
                                status="running"))
            db.commit()
            return 0
        sc._stop_flag = True
        return 0

    monkeypatch.setattr(sc, "_stop_flag", False)
    monkeypatch.setattr(sc, "_check_and_dispatch_due", tick)
    monkeypatch.setattr(sc.time, "sleep", lambda s: None)
    monkeypatch.setattr(sc.signal, "signal", lambda *a: None)

    sc.run_scheduler(["run", "--config", db_path])

    runs = _runs(db_path, sid)
    assert [(r.status, r.scan_output_path) for r in runs] == [("failed", "INTERRUPTED")]


# ---------------------------------------------------------------------------
# SC6 (2): real-shape legs
# ---------------------------------------------------------------------------


def test_real_partial_yaml_daemon_survives_and_recovers(cwd, clock, popen):
    db_path = _file_db(cwd)
    sid = _add(db_path, "nightly")
    scan_cfg = cwd / "scan.yaml"
    scan_cfg.write_text(PARTIAL_YAML, encoding="utf-8")

    sc.run_scheduler(["run", "--config", db_path, "--scan-config", str(scan_cfg), "--once"])

    runs = _runs(db_path, sid)
    assert [r.status for r in runs] == ["failed"]
    assert runs[0].failure_reason.startswith("scan-config-unreadable")
    assert "assessment" in runs[0].failure_reason
    assert popen.calls == []

    _full_yaml(scan_cfg)
    clock.now = T0 + timedelta(hours=1)
    sc.run_scheduler(["run", "--config", db_path, "--scan-config", str(scan_cfg), "--once"])

    assert [r.status for r in _runs(db_path, sid)] == ["failed", "completed"]
    assert len(popen.calls) == 1


def test_real_two_db_resolver_daemon_survives_and_recovers(cwd, clock, popen, shared_memory_engine):
    # Two real databases in the working directory: the resolver refuses.
    init_db("quirk.db").dispose()
    os.makedirs("quirk-output", exist_ok=True)
    init_db("quirk-output/quirk.db").dispose()
    assert Path("quirk.db").is_file() and Path("quirk-output/quirk.db").is_file()

    init_db(":memory:")
    sid = _add(":memory:", "nightly")

    sc.run_scheduler(["run", "--config", ":memory:", "--once"])

    runs = _runs(":memory:", sid)
    assert [r.status for r in runs] == ["failed"]
    assert runs[0].failure_reason.startswith("db-path-ambiguous")
    assert popen.calls == []

    os.remove("quirk.db")
    clock.now = T0 + timedelta(hours=1)
    sc.run_scheduler(["run", "--config", ":memory:", "--once"])

    assert [r.status for r in _runs(":memory:", sid)] == ["failed", "completed"]
    assert len(popen.calls) == 1
    generated = popen.calls[0][popen.calls[0].index("--config") + 1]
    data = yaml.safe_load(Path(generated).read_text(encoding="utf-8"))
    assert data["output"]["db_path"] == "./quirk-output/quirk.db"


# ---------------------------------------------------------------------------
# Shutdown signals are never swallowed
# ---------------------------------------------------------------------------


def test_daemon_still_stops_on_systemexit_and_keyboardinterrupt(cwd, clock, popen, monkeypatch):
    db_path = _file_db(cwd)
    _add(db_path, "stopper")
    scan_cfg = _full_yaml(cwd / "scan.yaml")

    for exc_type in (SystemExit, KeyboardInterrupt):
        def boom(path, _t=exc_type):
            raise _t()

        monkeypatch.setattr(sc, "load_config", boom)
        with pytest.raises(exc_type):
            _tick(db_path, db_path, scan_cfg)


# ---------------------------------------------------------------------------
# D-16: partial config at startup warns, daemon still starts
# ---------------------------------------------------------------------------


def test_partial_scan_config_at_startup_logs_warning(cwd, clock, popen, monkeypatch, caplog):
    db_path = _file_db(cwd)
    scan_cfg = cwd / "scan.yaml"
    scan_cfg.write_text(PARTIAL_YAML, encoding="utf-8")

    ticks = []
    real_tick = sc._check_and_dispatch_due

    def spy(*a, **k):
        ticks.append(1)
        return real_tick(*a, **k)

    monkeypatch.setattr(sc, "_check_and_dispatch_due", spy)
    caplog.set_level(logging.WARNING, logger="quirk.cli.scheduler_cmd")

    sc.run_scheduler(["run", "--config", db_path, "--scan-config", str(scan_cfg), "--once"])

    warnings = [
        r.getMessage() for r in caplog.records
        if r.levelno == logging.WARNING and r.name == "quirk.cli.scheduler_cmd"
    ]
    assert any("--scan-config" in m and "KeyError" in m for m in warnings), warnings
    assert ticks == [1]


# ---------------------------------------------------------------------------
# T-260-25: the stored reason is credential-safe and bounded
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("message, check", [
    ("bad value near AKIAABCDEFGHIJKLMNOP in the file", "secret"),
    ("word " * 400, "length"),
], ids=["aws-key-id", "2000-chars"])
def test_failure_reason_is_safe_and_bounded(cwd, clock, popen, monkeypatch, message, check):
    db_path = _file_db(cwd)
    sid = _add(db_path, "leaky")
    scan_cfg = _full_yaml(cwd / "scan.yaml")

    def boom(path):
        raise ValueError(message)

    monkeypatch.setattr(sc, "load_config", boom)
    _tick(db_path, db_path, scan_cfg)

    reason = _runs(db_path, sid)[0].failure_reason
    assert reason.startswith("scan-config-unreadable")
    if check == "secret":
        assert "AKIA" not in reason
        assert reason == "scan-config-unreadable: ValueError"
    else:
        assert len(message) == 2000
        assert len(reason) <= 500


# ---------------------------------------------------------------------------
# B3: every pre-existing failure path records its reason key
# ---------------------------------------------------------------------------


FAILURE_PATHS = [
    "no-target", "config-005", "server-config-unreadable",
    "launch-failed", "scan-exit", "interrupted",
]


@pytest.mark.parametrize("path", FAILURE_PATHS, ids=FAILURE_PATHS)
def test_every_failure_path_records_its_reason_key(cwd, clock, popen, monkeypatch, path):
    db_path = _file_db(cwd)
    expected = path
    scan_cfg = None

    if path == "no-target":
        sid = _add(db_path, "no-target", target="")
    elif path == "config-005":
        sid = _add(db_path, "dup-key")
        dup = cwd / "dup.yaml"
        dup.write_text("scan:\n  concurrency: 5\nscan:\n  concurrency: 6\n", encoding="utf-8")
        scan_cfg = str(dup)
    elif path == "server-config-unreadable":
        bad = cwd / "server.yaml"
        bad.write_text("security: [unclosed\n", encoding="utf-8")
        monkeypatch.setenv("QUIRK_CONFIG_PATH", str(bad))
        sid = _add(db_path, "server-bad")
    elif path == "launch-failed":
        popen.raises = OSError("exec format error")
        sid = _add(db_path, "launch")
    elif path == "scan-exit":
        popen.returncode = 3
        sid = _add(db_path, "exit-3")
        expected = "scan-exit-3"
    else:  # interrupted
        sid = _add(db_path, "stale")
        with get_session(db_path) as db:
            db.add(ScheduledRun(
                schedule_id=sid, dispatched_at=T0 - timedelta(hours=3), status="running",
            ))

    if path == "interrupted":
        with get_session(db_path) as db:
            sc._recover_stale_runs(db)
    else:
        _tick(db_path, db_path, scan_cfg)

    runs = _runs(db_path, sid)
    assert len(runs) == 1
    assert runs[0].status == "failed"
    assert runs[0].failure_reason, f"{path}: failed run with a blank reason"
    assert runs[0].failure_reason.startswith(expected), runs[0].failure_reason
