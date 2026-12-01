"""Phase 85-01 LAUNCH-04: tests for `run_additive_migration` helper and
`quirk db migrate` CLI subcommand.

Coverage:
    - Fresh DB → every additive column reports as `added`.
    - Second invocation against the same DB → every column reports
      `already-present`; no writes occur.
    - `dry_run=True` → returns the same diagnostic list but issues zero
      ALTER TABLE statements (verified by snapshotting PRAGMA table_info).
    - Returned objects expose `table`, `column`, `status`
      (`"added"` | `"already-present"`).
    - CLI: `quirk db migrate --db <path>` exits 0 with status lines.
    - CLI: `quirk db migrate --dry-run` does not modify the DB file.
    - CLI: `quirk db migrate --help` is informative.
    - CLI idempotence: double-run yields all-`already-present`.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import inspect as sa_inspect

from tests.cli_helpers import run_cli


# ---------------------------------------------------------------------------
# Helper-level tests (Task 1)
# ---------------------------------------------------------------------------


def _snapshot_columns(engine) -> dict[str, set[str]]:
    """Snapshot every table's columns for before/after diffing."""
    insp = sa_inspect(engine)
    return {t: {c["name"] for c in insp.get_columns(t)} for t in insp.get_table_names()}


def _create_legacy_schema(engine) -> None:
    """Simulate a pre-v4.x on-disk DB: create `crypto_endpoints` and
    `qramm_answers` with only their pre-additive-migration column sets.

    This is the surface `run_additive_migration` exists to upgrade. A "fresh
    DB" via `Base.metadata.create_all` would already contain every column
    declared on the ORM models — defeating the test."""
    from sqlalchemy import text

    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE crypto_endpoints (id INTEGER PRIMARY KEY)"))
        conn.execute(text("CREATE TABLE qramm_answers (id INTEGER PRIMARY KEY)"))


def test_fresh_db_reports_every_column_added(tmp_path: Path) -> None:
    """First migrate run against a legacy (pre-additive-columns) DB reports
    every additive column as `added`."""
    from quirk.db import get_engine, run_additive_migration

    db_path = tmp_path / "legacy.db"
    engine = get_engine(str(db_path))
    _create_legacy_schema(engine)

    results = run_additive_migration(engine, dry_run=False)

    assert len(results) > 0
    assert all(r.status == "added" for r in results), (
        f"Expected all 'added', got: {[(r.table, r.column, r.status) for r in results]}"
    )
    # Sanity: at least the well-known v4.x columns are present.
    cols_added = {(r.table, r.column) for r in results}
    assert ("crypto_endpoints", "kerberos_scan_json") in cols_added
    assert ("crypto_endpoints", "dat_scan_json") in cols_added
    assert ("crypto_endpoints", "chain_verified") in cols_added
    assert ("qramm_answers", "evidence_note") in cols_added


def test_second_run_reports_already_present(tmp_path: Path) -> None:
    """Re-running migrate after a successful migration reports every column
    as `already-present` and writes nothing."""
    from quirk.db import init_db, run_additive_migration, get_engine

    db_path = tmp_path / "twice.db"
    # init_db runs the full migration path on creation.
    init_db(str(db_path))

    engine = get_engine(str(db_path))
    before = _snapshot_columns(engine)

    results = run_additive_migration(engine, dry_run=False)

    assert len(results) > 0
    assert all(r.status == "already-present" for r in results), (
        f"Expected all 'already-present', got: {[(r.table, r.column, r.status) for r in results]}"
    )

    after = _snapshot_columns(engine)
    assert before == after, "Re-running migrate against a current DB modified columns"


def test_dry_run_does_not_write(tmp_path: Path) -> None:
    """`dry_run=True` returns the same diagnostic shape as a real run but
    issues zero ALTER TABLE statements."""
    from quirk.db import get_engine, run_additive_migration

    db_path = tmp_path / "dry.db"
    engine = get_engine(str(db_path))
    _create_legacy_schema(engine)

    before = _snapshot_columns(engine)

    results = run_additive_migration(engine, dry_run=True)

    after = _snapshot_columns(engine)
    assert before == after, "dry_run=True modified the schema"
    # Every column should report as `added` (i.e., what *would* be added).
    assert len(results) > 0
    assert all(r.status == "added" for r in results)


def test_result_shape(tmp_path: Path) -> None:
    """ColumnMigrationResult exposes table, column, status."""
    from quirk.db import get_engine, run_additive_migration

    db_path = tmp_path / "shape.db"
    engine = get_engine(str(db_path))
    _create_legacy_schema(engine)

    results = run_additive_migration(engine, dry_run=True)
    sample = results[0]
    assert isinstance(sample.table, str) and sample.table
    assert isinstance(sample.column, str) and sample.column
    assert sample.status in ("added", "already-present")


# ---------------------------------------------------------------------------
# CLI-level tests (Task 2)
# ---------------------------------------------------------------------------


REPO_ROOT = Path(__file__).resolve().parents[1]


def _ensure_run_scan_importable() -> None:
    """Skip CLI subprocess tests when the current interpreter cannot import
    `run_scan` (typically: optional reporting deps like `pypdf` are missing
    in a bare dev env). CI environments install `quirk[all]` so the gate
    is non-issue there. This avoids false failures in minimal local envs
    while still exercising the actual CLI path when it's available.

    166-03 note: this probe is NOT a "run run_scan.py with args" call, so it
    does not fit tests/cli_helpers.py::run_cli's contract, AND its `cwd`
    argument was load-bearing -- it put REPO_ROOT on `sys.path` so
    `import run_scan` could resolve. Since the fork-safety fix (see
    tests/cli_helpers.py) requires never passing `cwd` to subprocess.run in
    this file, PYTHONPATH is prepended via `env=` instead, achieving the
    same sys.path effect without a `cwd` keyword.
    """
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        filter(None, [str(REPO_ROOT), env.get("PYTHONPATH", "")])
    )
    probe = subprocess.run(
        [sys.executable, "-c", "import run_scan"],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        close_fds=False,
    )
    if probe.returncode != 0:
        pytest.skip(
            f"run_scan not importable in this interpreter "
            f"({sys.executable}): {probe.stderr.strip().splitlines()[-1] if probe.stderr else 'unknown'}"
        )


def test_cli_migrate_help_lists_flags(tmp_path: Path) -> None:
    _ensure_run_scan_importable()
    proc = run_cli(["db", "migrate", "--help"], timeout=60)
    assert proc.returncode == 0, proc.stderr
    out = proc.stdout
    assert "--db" in out
    assert "--dry-run" in out


def test_cli_migrate_fresh_db_exit_zero(tmp_path: Path) -> None:
    """`quirk db migrate --db PATH` on a fresh DB exits 0 and prints column
    status lines + a summary footer."""
    _ensure_run_scan_importable()
    db_path = tmp_path / "cli_fresh.db"
    # Phase 244 D-03a: a nonexistent --db is now refused; seed it first.
    from quirk.db import init_db

    init_db(str(db_path))
    proc = run_cli(["db", "migrate", "--db", str(db_path)], timeout=60)
    assert proc.returncode == 0, f"stderr: {proc.stderr}\nstdout: {proc.stdout}"
    # Status lines: `table.column: status`
    assert "crypto_endpoints.dat_scan_json" in proc.stdout
    # Summary footer
    assert "added" in proc.stdout.lower()


def test_cli_migrate_dry_run_no_write(tmp_path: Path) -> None:
    """`quirk db migrate --dry-run` does not modify the DB file mtime/size."""
    _ensure_run_scan_importable()
    db_path = tmp_path / "cli_dry.db"
    # Seed an empty DB the same way init_db would create the file path.
    # Use init_db so the DB exists at the current schema first, then dry-run
    # against it — both should yield all-`already-present` with no writes.
    from quirk.db import init_db

    init_db(str(db_path))
    mtime_before = os.path.getmtime(db_path)
    size_before = os.path.getsize(db_path)

    proc = run_cli(
        ["db", "migrate", "--db", str(db_path), "--dry-run"], timeout=60
    )
    assert proc.returncode == 0, f"stderr: {proc.stderr}\nstdout: {proc.stdout}"
    assert "dry-run" in proc.stdout.lower()

    mtime_after = os.path.getmtime(db_path)
    size_after = os.path.getsize(db_path)
    assert mtime_after == mtime_before, "dry-run modified DB mtime"
    assert size_after == size_before, "dry-run modified DB size"


def test_cli_migrate_idempotent_double_run(tmp_path: Path) -> None:
    """Re-running `quirk db migrate` without --dry-run yields all
    `already-present` status lines on the second run."""
    _ensure_run_scan_importable()
    db_path = tmp_path / "cli_idemp.db"
    # Phase 244 D-03a: a nonexistent --db is now refused; seed it first.
    from quirk.db import init_db

    init_db(str(db_path))
    first = run_cli(["db", "migrate", "--db", str(db_path)], timeout=60)
    assert first.returncode == 0, first.stderr

    second = run_cli(["db", "migrate", "--db", str(db_path)], timeout=60)
    assert second.returncode == 0, second.stderr
    # Second run must show every line as already-present; therefore zero
    # `added` status tokens in the per-column lines.
    # Be lenient about the summary footer — only check status-line tokens.
    column_lines = [
        ln for ln in second.stdout.splitlines() if ": " in ln and "." in ln.split(": ")[0]
    ]
    assert column_lines, f"No column status lines found in: {second.stdout!r}"
    assert all(": already-present" in ln for ln in column_lines), (
        f"Found non-already-present lines on second run: {column_lines}"
    )


# ---------------------------------------------------------------------------
# Phase 244 PKG-02 (D-01..D-04, D-02a, D-03): database resolution, refusal of a
# missing path, dry-run on an older database, real additions, loud --config.
#
# Nodes that rely on the DEFAULT resolution run main() in-process under
# monkeypatch.chdir(tmp_path): run_cli has no cwd, so a no-`--db` subprocess
# would resolve against (and could write into) the repository root.
# ---------------------------------------------------------------------------


_ADDITIVE_PROBE = ("crypto_endpoints", "kerberos_scan_json")


@pytest.fixture
def repo_root_guard():
    """Fail if the node created ./quirk.db in the repository root."""
    root_db = REPO_ROOT / "quirk.db"
    existed = root_db.exists()
    yield
    assert root_db.exists() == existed, "node created ./quirk.db in the repo root"


def _seed_legacy(db_path: Path) -> None:
    from quirk.db import get_engine

    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = get_engine(str(db_path))
    _create_legacy_schema(engine)
    engine.dispose()


def _columns(db_path: Path, table: str) -> set[str]:
    from quirk.db import get_engine

    engine = get_engine(str(db_path))
    try:
        insp = sa_inspect(engine)
        if not insp.has_table(table):
            return set()
        return {c["name"] for c in insp.get_columns(table)}
    finally:
        engine.dispose()


def _run_main_in(tmp_path: Path, monkeypatch, argv: list[str]) -> None:
    import run_scan

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["run_scan.py", *argv])
    run_scan.main()


def _write_unloadable_config(tmp_path: Path) -> Path:
    cfg = tmp_path / "bad.yaml"
    # Partial YAML that load_config rejects (no `assessment` section).
    cfg.write_text("scan:\n  timeout: 5\n", encoding="utf-8")
    return cfg


def test_default_resolves_canonical_db(tmp_path: Path, monkeypatch, repo_root_guard) -> None:
    """D-01: no --db, no --config -> the canonical ./quirk-output/quirk.db is
    migrated and ./quirk.db is never created."""
    monkeypatch.delenv("QUIRK_DB_PATH", raising=False)
    canonical = tmp_path / "quirk-output" / "quirk.db"
    _seed_legacy(canonical)
    assert _ADDITIVE_PROBE[1] not in _columns(canonical, _ADDITIVE_PROBE[0])

    _run_main_in(tmp_path, monkeypatch, ["db", "migrate"])

    assert _ADDITIVE_PROBE[1] in _columns(canonical, _ADDITIVE_PROBE[0]), (
        "canonical database was not migrated"
    )
    assert not (tmp_path / "quirk.db").exists(), "db migrate created ./quirk.db"


def test_default_honours_quirk_db_path(tmp_path: Path, monkeypatch, repo_root_guard) -> None:
    """D-01: QUIRK_DB_PATH wins over every on-disk default."""
    target = tmp_path / "elsewhere" / "custom.db"
    _seed_legacy(target)
    monkeypatch.setenv("QUIRK_DB_PATH", str(target))

    _run_main_in(tmp_path, monkeypatch, ["db", "migrate"])

    assert _ADDITIVE_PROBE[1] in _columns(target, _ADDITIVE_PROBE[0]), (
        "QUIRK_DB_PATH database was not migrated"
    )
    assert not (tmp_path / "quirk.db").exists(), "db migrate created ./quirk.db"


def test_default_with_several_legacy_dbs_exits_nonzero(
    tmp_path: Path, monkeypatch, capsys, repo_root_guard
) -> None:
    """D-01: several legacy databases and no QUIRK_DB_PATH -> non-zero exit
    with the resolver's message, never a silent pick."""
    monkeypatch.delenv("QUIRK_DB_PATH", raising=False)
    _seed_legacy(tmp_path / "quirk.db")
    _seed_legacy(tmp_path / "output" / "quirk.db")

    with pytest.raises(SystemExit) as exc_info:
        _run_main_in(tmp_path, monkeypatch, ["db", "migrate"])

    assert exc_info.value.code not in (0, None)
    err = capsys.readouterr().err
    assert "Multiple QU.I.R.K. DBs" in err
    assert "Traceback" not in err


def test_missing_db_path_is_refused(tmp_path: Path) -> None:
    """D-02/D-02a: a --db path that does not exist is refused with exit 2,
    nothing is created, and the message names what creates a database."""
    _ensure_run_scan_importable()
    db_path = tmp_path / "nope" / "missing.db"
    proc = run_cli(["db", "migrate", "--db", str(db_path)], timeout=60)
    assert proc.returncode == 2, f"stderr: {proc.stderr}\nstdout: {proc.stdout}"
    assert not db_path.exists(), "db migrate created the missing database"
    assert not db_path.parent.exists(), "db migrate created the parent directory"
    err = proc.stderr
    assert "quirk serve" in err or "scan" in err, err
    assert "quirk init" not in err, err
    assert "Traceback" not in err


def test_missing_default_db_is_refused(
    tmp_path: Path, monkeypatch, capsys, repo_root_guard
) -> None:
    """D-02: the resolved default that does not exist is refused, nothing
    is created anywhere under the working directory."""
    monkeypatch.delenv("QUIRK_DB_PATH", raising=False)

    with pytest.raises(SystemExit) as exc_info:
        _run_main_in(tmp_path, monkeypatch, ["db", "migrate"])

    assert exc_info.value.code == 2
    assert list(tmp_path.rglob("*")) == [], "db migrate created files"
    assert "quirk init" not in capsys.readouterr().err


def test_dry_run_on_older_db_reports_added_without_traceback(tmp_path: Path) -> None:
    """D-03: --dry-run on an older database that lacks whole tables reports
    their columns as added, prints no traceback and writes nothing."""
    _ensure_run_scan_importable()
    db_path = tmp_path / "older.db"
    _seed_legacy(db_path)
    before = db_path.read_bytes()

    proc = run_cli(["db", "migrate", "--db", str(db_path), "--dry-run"], timeout=60)

    assert proc.returncode == 0, f"stderr: {proc.stderr}\nstdout: {proc.stdout}"
    combined = proc.stdout + proc.stderr
    assert "Traceback" not in combined
    assert "NoSuchTableError" not in combined
    assert any(ln.endswith(": added") for ln in proc.stdout.splitlines())
    assert "sensor_tokens." in proc.stdout
    assert db_path.read_bytes() == before, "dry-run modified the database"


def _summary_added(stdout: str) -> int:
    import re

    m = re.search(r"Summary: (\d+) added, (\d+) already-present, (\d+) total", stdout)
    assert m, f"no Summary footer in {stdout!r}"
    return int(m.group(1))


def test_real_run_on_older_db_reports_real_additions(tmp_path: Path) -> None:
    """D-03: a real run reports the columns it actually added (N>0), and a
    second run reports every column already-present."""
    _ensure_run_scan_importable()
    db_path = tmp_path / "older_real.db"
    _seed_legacy(db_path)

    dry = run_cli(["db", "migrate", "--db", str(db_path), "--dry-run"], timeout=60)
    first = run_cli(["db", "migrate", "--db", str(db_path)], timeout=60)
    assert first.returncode == 0, f"stderr: {first.stderr}\nstdout: {first.stdout}"
    added = _summary_added(first.stdout)
    assert added > 0, f"real run reported 0 added: {first.stdout[-400:]}"
    assert dry.returncode == 0 and _summary_added(dry.stdout) == added, (
        "dry-run and real run disagree on the number of additions"
    )

    second = run_cli(["db", "migrate", "--db", str(db_path)], timeout=60)
    assert second.returncode == 0, second.stderr
    assert _summary_added(second.stdout) == 0
    column_lines = [
        ln for ln in second.stdout.splitlines() if ": " in ln and "." in ln.split(": ")[0]
    ]
    assert column_lines
    assert all(ln.endswith(": already-present") for ln in column_lines)


def test_unloadable_config_exits_nonzero_and_writes_no_db(
    tmp_path: Path, monkeypatch, capsys, repo_root_guard
) -> None:
    """D-04: a --config that cannot be loaded exits non-zero with the load
    error and never falls back to a default database."""
    monkeypatch.delenv("QUIRK_DB_PATH", raising=False)
    cfg = _write_unloadable_config(tmp_path)

    with pytest.raises(SystemExit) as exc_info:
        _run_main_in(tmp_path, monkeypatch, ["db", "migrate", "--config", str(cfg)])

    assert exc_info.value.code not in (0, None)
    err = capsys.readouterr().err
    assert "assessment" in err, err
    assert "Traceback" not in err
    assert not (tmp_path / "quirk.db").exists()
    assert not (tmp_path / "quirk-output" / "quirk.db").exists()


def test_list_resumable_with_unloadable_config_does_not_traceback(
    tmp_path: Path, monkeypatch, capsys, repo_root_guard
) -> None:
    """D-01/D-03a: list-resumable with an unloadable --config prints an error
    instead of a traceback and never creates a default database.

    244-REVIEW WR-06: D-04 says a --config that cannot be loaded exits
    non-zero; the caller used to sys.exit(0) unconditionally, so a script
    read success with no table. It must exit 2, like db migrate."""
    monkeypatch.delenv("QUIRK_DB_PATH", raising=False)
    cfg = _write_unloadable_config(tmp_path)

    with pytest.raises(SystemExit) as exc_info:
        _run_main_in(
            tmp_path, monkeypatch, ["--list-resumable", "--config", str(cfg)]
        )
    assert exc_info.value.code == 2

    err = capsys.readouterr().err
    assert "assessment" in err, err
    assert "Traceback" not in err
    assert not (tmp_path / "quirk.db").exists(), "list-resumable created ./quirk.db"
    assert not (tmp_path / "quirk-output" / "quirk.db").exists()


def test_migrate_help_names_canonical_resolution() -> None:
    """D-01: the --db help names the canonical resolution order."""
    _ensure_run_scan_importable()
    proc = run_cli(["db", "migrate", "--help"], timeout=60)
    assert proc.returncode == 0, proc.stderr
    flat = " ".join(proc.stdout.split())
    assert "QUIRK_DB_PATH" in flat
    assert "quirk-output/quirk.db" in flat
    assert "otherwise ./quirk.db" not in flat
