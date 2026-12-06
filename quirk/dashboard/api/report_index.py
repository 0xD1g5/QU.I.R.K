"""Scan id -> report directory/stamp lookup (Phase 251-01; D-02, D-03, A-02, A-03).

``scan_id`` (a run's ``started_utc`` string, also stored as ``scan_run_id``) is an
INDEX KEY ONLY. It is compared against dict keys and passed as a SQL bind
parameter; it is never joined into a filesystem path. Directories come from
three server-controlled candidate sources:

1. ``ScanJob`` rows (dashboard jobs). Each ``job_id`` is accepted only if it is a
   canonical lowercase uuid, then resolved through ``_job_output_dir``. The
   ``output/jobs/*`` tree is never walked.
2. ``ScheduledRun.scan_output_path`` rows with status ``completed`` (the
   ``INTERRUPTED`` sentinel, NULL and non-directory values are skipped).
3. The configured output directory and ``<outdir>/scheduled/*/*``.

The join key between a directory and a scan is the ``started_utc`` field inside
each ``run-stats-{stamp}.json``. A candidate counts only when its ``started_utc``
exists in the server DB (``CryptoEndpoint.scan_run_id`` or
``ScanJob.scan_run_id``), so run-stats left by test runs or other databases never
surface. When several stamp groups share one scan id (a resumed scan) the newest
stamp wins across all sources (stamps sort lexically == chronologically).

Per-directory run-stats indexes are cached by the directory mtime plus each
run-stats file's mtime and size (WR-04); an index with an unparseable file is
not cached.
No FastAPI import: this module is pure and unit-testable.
"""
from __future__ import annotations

import glob
import json
import logging
import os
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from quirk.models import CryptoEndpoint, ScanJob, ScheduledRun

logger = logging.getLogger(__name__)

_RUN_STATS_PREFIX = "run-stats-"
_SCHEDULED_SENTINEL = "INTERRUPTED"
_LATEST_JOB_LIMIT = 20
_SCHEDULED_ROW_LIMIT = 200
_SQL_CHUNK = 500

# dir -> ((dir st_mtime_ns, ((file, st_mtime_ns, st_size), ...)),
#         {started_utc: (stamp, ended_utc)})
_DIR_CACHE: dict[str, tuple[tuple, dict[str, tuple[str, Optional[str]]]]] = {}
_CACHE_LOCK = threading.Lock()


@dataclass(frozen=True)
class ReportHit:
    """Where one scan's report files live. ``running`` means no files yet."""

    directory: Optional[Path]
    stamp: Optional[str]
    scan_time: Optional[str]
    running: bool = False


def clear_cache() -> None:
    """Drop the per-directory run-stats cache (tests)."""
    with _CACHE_LOCK:
        _DIR_CACHE.clear()


def _index_dir(directory: Path) -> dict[str, tuple[str, Optional[str]]]:
    """Return ``{started_utc: (newest_stamp, ended_utc)}`` for one directory.

    The cache key is the directory mtime plus every run-stats file's
    ``(name, st_mtime_ns, st_size)``: ``writer._json_dump`` rewrites a file in
    place, which moves the file's mtime and size but not the directory's
    (251 review WR-04). An index built while any file failed to parse (a
    half-written file) is never cached, so the next request retries it.
    """
    key = str(directory)
    try:
        dir_mtime = os.stat(key).st_mtime_ns
    except OSError:
        return {}
    try:
        files = sorted(glob.glob(os.path.join(glob.escape(key), _RUN_STATS_PREFIX + "*.json")))
    except Exception:
        files = []
    stats: list[tuple[str, int, int]] = []
    for path in files:
        try:
            st = os.stat(path)
        except OSError:
            continue
        stats.append((path, st.st_mtime_ns, st.st_size))
    fingerprint = (dir_mtime, tuple(stats))
    with _CACHE_LOCK:
        cached = _DIR_CACHE.get(key)
        if cached is not None and cached[0] == fingerprint:
            return cached[1]

    index: dict[str, tuple[str, Optional[str]]] = {}
    had_error = False
    for path, _mtime, _size in stats:
        stamp = Path(path).stem[len(_RUN_STATS_PREFIX):]
        try:
            with open(path, encoding="utf-8") as fh:
                payload = json.loads(fh.read())
            started = payload.get("started_utc")
            ended = payload.get("ended_utc")
        except Exception:
            logger.debug("run-stats unreadable: %s", path, exc_info=True)
            had_error = True
            continue
        if not isinstance(started, str) or not started:
            continue
        prior = index.get(started)
        if prior is None or stamp > prior[0]:
            index[started] = (stamp, ended if isinstance(ended, str) else None)
    if not had_error:
        with _CACHE_LOCK:
            _DIR_CACHE[key] = (fingerprint, index)
    return index


def _valid_job_id(job_id: object) -> bool:
    if not isinstance(job_id, str):
        return False
    try:
        return str(uuid.UUID(job_id)) == job_id
    except (ValueError, AttributeError):
        return False


def _job_dir(job_id: str) -> Optional[Path]:
    if not _valid_job_id(job_id):
        return None
    from quirk.dashboard.api.routes.jobs import _job_output_dir

    path = _job_output_dir(job_id)
    return path if path.is_dir() else None


def _scheduled_dirs(db: Session, limit: int) -> list[Path]:
    rows = (
        db.query(ScheduledRun)
        .filter(ScheduledRun.status == "completed")
        .order_by(ScheduledRun.id.desc())
        .limit(limit)
        .all()
    )
    out: list[Path] = []
    for row in rows:
        raw = row.scan_output_path
        if not raw or raw == _SCHEDULED_SENTINEL:
            continue
        path = Path(raw)
        if path.is_dir():
            out.append(path)
    return out


def _outdir_dirs(outdir: Optional[Path]) -> list[Path]:
    if outdir is None:
        return []
    out = [Path(outdir)]
    try:
        pattern = os.path.join(glob.escape(str(outdir)), "scheduled", "*", "*")
        out.extend(Path(p) for p in sorted(glob.glob(pattern)) if os.path.isdir(p))
    except Exception:
        logger.debug("scheduled dir glob failed", exc_info=True)
    return out


def _known_ids(db: Session, ids: set[str]) -> set[str]:
    """A-02: the subset of ``ids`` present in CryptoEndpoint or ScanJob."""
    found: set[str] = set()
    pending = list(ids)
    for i in range(0, len(pending), _SQL_CHUNK):
        chunk = pending[i:i + _SQL_CHUNK]
        for model in (CryptoEndpoint, ScanJob):
            rows = (
                db.query(model.scan_run_id)
                .filter(model.scan_run_id.in_(chunk))
                .distinct()
                .all()
            )
            found.update(r[0] for r in rows)
    return found


def _best(
    dirs: list[Path], wanted: Optional[str]
) -> list[tuple[str, str, Path, Optional[str]]]:
    """Candidates ``(stamp, started, dir, ended)`` from ``dirs`` (deduped)."""
    seen: set[str] = set()
    cands: list[tuple[str, str, Path, Optional[str]]] = []
    for directory in dirs:
        key = str(directory)
        if key in seen:
            continue
        seen.add(key)
        for started, (stamp, ended) in _index_dir(directory).items():
            if wanted is None or started == wanted:
                cands.append((stamp, started, directory, ended))
    return cands


def resolve_scan(scan_id: str, db: Session, outdir: Optional[Path]) -> Optional[ReportHit]:
    """Find the newest stamp group for ``scan_id`` or report a running job."""
    if not isinstance(scan_id, str) or not scan_id:
        return None

    jobs = db.query(ScanJob).filter(ScanJob.scan_run_id == scan_id).all()
    dirs: list[Path] = []
    for job in jobs:
        jd = _job_dir(job.job_id)
        if jd is not None:
            dirs.append(jd)
    dirs.extend(_scheduled_dirs(db, _SCHEDULED_ROW_LIMIT))
    dirs.extend(_outdir_dirs(outdir))

    cands = _best(dirs, scan_id)
    if cands and scan_id in _known_ids(db, {scan_id}):
        stamp, _started, directory, ended = max(cands, key=lambda c: c[0])
        return ReportHit(directory=directory, stamp=stamp, scan_time=ended)

    if any(j.status in ("queued", "running") for j in jobs):
        return ReportHit(directory=None, stamp=None, scan_time=None, running=True)
    return None


def resolve_latest(db: Session, outdir: Optional[Path]) -> Optional[ReportHit]:
    """Newest DB-known stamp across dashboard jobs, the output dir and schedules."""
    dirs: list[Path] = []
    jobs = (
        db.query(ScanJob)
        .filter(ScanJob.status == "completed")
        .order_by(ScanJob.completed_at.desc())
        .limit(_LATEST_JOB_LIMIT)
        .all()
    )
    for job in jobs:
        jd = _job_dir(job.job_id)
        if jd is not None:
            dirs.append(jd)
    dirs.extend(_scheduled_dirs(db, _LATEST_JOB_LIMIT))
    dirs.extend(_outdir_dirs(outdir))

    cands = _best(dirs, None)
    if not cands:
        return None
    known = _known_ids(db, {c[1] for c in cands})
    cands = [c for c in cands if c[1] in known]
    if not cands:
        return None
    stamp, _started, directory, ended = max(cands, key=lambda c: c[0])
    return ReportHit(directory=directory, stamp=stamp, scan_time=ended)
