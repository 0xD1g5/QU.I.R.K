"""PKG-07 (Phase 247): schedule / scheduler / export / ticket resolve the database
through ``deps._default_db_path`` (via ``quirk.cli._db_path``), never a private
``./quirk.db`` fallback.

Every node runs in a tmp dir with QUIRK_DB_PATH unset; ``repo_root_guard`` fails
a node that created ./quirk.db in the repository root.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
CANONICAL = "./quirk-output/quirk.db"


@pytest.fixture
def repo_root_guard():
    """Fail if the node created ./quirk.db in the repository root."""
    root_db = REPO_ROOT / "quirk.db"
    existed = root_db.exists()
    yield
    assert root_db.exists() == existed, "node created ./quirk.db in the repo root"


@pytest.fixture
def cwd(tmp_path, monkeypatch, repo_root_guard):
    monkeypatch.delenv("QUIRK_DB_PATH", raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _seed(db_path: Path) -> None:
    from quirk.db import init_db

    db_path.parent.mkdir(parents=True, exist_ok=True)
    init_db(str(db_path)).dispose()


def _seed_canonical(root: Path) -> None:
    _seed(root / "quirk-output" / "quirk.db")


def _seed_two_legacy(root: Path) -> None:
    _seed(root / "quirk.db")
    _seed(root / "output" / "quirk.db")


def _assert_multi_db(exc_info, capsys) -> None:
    assert exc_info.value.code == 2
    err = capsys.readouterr().err
    assert "Multiple QU.I.R.K. DBs" in err
    assert "Traceback" not in err
    assert "SIEM export failed" not in err


# ---------------------------------------------------------------------------
# schedule
# ---------------------------------------------------------------------------

_ADD = ["add", "--name", "n1", "--cron", "0 2 * * 1", "--target", "prod.example.com"]


@pytest.mark.parametrize("verb", ["list", "add", "enable", "disable", "remove"])
def test_schedule_verbs_create_no_stray_db(cwd, verb, capsys):
    from quirk.cli.schedule_cmd import run_schedule
    from quirk.dashboard.api.deps import _default_db_path

    _seed_canonical(cwd)
    if verb != "add":
        run_schedule(list(_ADD))
    argv = list(_ADD) if verb == "add" else [verb] + (["n1"] if verb != "list" else [])
    if verb == "add":
        argv[argv.index("n1")] = "n2"
    try:
        run_schedule(argv)
    except SystemExit as exc:  # a verb may exit non-zero on arg shape; not a DB issue
        assert exc.code in (0, None), capsys.readouterr()
    assert not (cwd / "quirk.db").exists()
    assert _default_db_path() == CANONICAL


def test_schedule_empty_dir_creates_canonical_only(cwd):
    from quirk.cli.schedule_cmd import run_schedule

    run_schedule(["list"])
    assert (cwd / "quirk-output" / "quirk.db").exists()
    assert not (cwd / "quirk.db").exists()


def test_schedule_then_db_migrate_dry_run_succeeds(cwd, monkeypatch):
    import run_scan
    from quirk.cli.schedule_cmd import run_schedule

    _seed_canonical(cwd)
    run_schedule(["list"])
    monkeypatch.setattr(sys, "argv", ["run_scan.py", "db", "migrate", "--dry-run"])
    try:
        run_scan.main()
    except SystemExit as exc:
        assert exc.code in (0, None)
    assert not (cwd / "quirk.db").exists()


def test_schedule_explicit_config_wins(cwd):
    from quirk.cli.schedule_cmd import run_schedule

    explicit = cwd / "custom" / "x.db"
    _seed(explicit)
    run_schedule(["list", "--config", str(explicit)])
    assert not (cwd / "quirk-output").exists()
    assert not (cwd / "quirk.db").exists()


def test_schedule_quirk_db_path_env_wins(cwd, monkeypatch):
    from quirk.cli.schedule_cmd import _resolve_db_path

    monkeypatch.setenv("QUIRK_DB_PATH", "/x/env.db")
    assert _resolve_db_path(None) == "/x/env.db"


def test_schedule_multi_db_exits_2(cwd, capsys):
    from quirk.cli.schedule_cmd import run_schedule

    _seed_two_legacy(cwd)
    with pytest.raises(SystemExit) as exc_info:
        run_schedule(["list"])
    _assert_multi_db(exc_info, capsys)


# ---------------------------------------------------------------------------
# scheduler
# ---------------------------------------------------------------------------


def test_scheduler_once_creates_no_stray_db(cwd):
    from quirk.cli.scheduler_cmd import run_scheduler
    from quirk.dashboard.api.deps import _default_db_path

    _seed_canonical(cwd)
    run_scheduler(["run", "--once"])
    assert not (cwd / "quirk.db").exists()
    assert _default_db_path() == CANONICAL


def test_scheduler_multi_db_exits_2(cwd, capsys):
    from quirk.cli.scheduler_cmd import run_scheduler

    _seed_two_legacy(cwd)
    with pytest.raises(SystemExit) as exc_info:
        run_scheduler(["run", "--once"])
    _assert_multi_db(exc_info, capsys)


# ---------------------------------------------------------------------------
# export
# ---------------------------------------------------------------------------


def _findings_file(root: Path) -> Path:
    p = root / "findings-20260101-000000.json"
    p.write_text(json.dumps([{"host": "h", "port": 443}]), encoding="utf-8")
    return p


def _recording_session(paths: list):
    ctx = MagicMock()
    ctx.__enter__ = MagicMock(return_value=MagicMock())
    ctx.__exit__ = MagicMock(return_value=False)

    def _fake(path, *a, **k):
        paths.append(path)
        return ctx

    return _fake


def _run_export(root: Path, paths: list):
    import quirk.cli.export_cmd as export_mod

    # Phase 270 (D-13/D-14): the command calls init_db(db_path) before
    # get_session. Record it too, so the resolved path is proven at both calls
    # and an unwritable test path such as /x/env.db never reaches the disk.
    init_paths: list = []
    with patch.object(export_mod, "load_siem_config", return_value=MagicMock()), \
         patch("quirk.db.init_db", side_effect=init_paths.append), \
         patch("quirk.db.get_session", side_effect=_recording_session(paths)), \
         patch("quirk.siem.dispatcher.export_findings", return_value=1):
        export_mod.run_export(["--siem", "--input", str(_findings_file(root))])
    assert init_paths == paths


def test_export_resolves_canonical_db(cwd):
    _seed_canonical(cwd)
    paths: list = []
    _run_export(cwd, paths)
    assert paths == [CANONICAL]
    assert not (cwd / "quirk.db").exists()


def test_export_honours_quirk_db_path(cwd, monkeypatch):
    monkeypatch.setenv("QUIRK_DB_PATH", "/x/env.db")
    paths: list = []
    _run_export(cwd, paths)
    assert paths == ["/x/env.db"]


def test_export_multi_db_exits_2(cwd, capsys):
    _seed_two_legacy(cwd)
    with pytest.raises(SystemExit) as exc_info:
        _run_export(cwd, [])
    _assert_multi_db(exc_info, capsys)


# ---------------------------------------------------------------------------
# ticket
# ---------------------------------------------------------------------------


def _run_ticket(root: Path, paths: list):
    from quirk.cli.ticket_cmd import run_ticket

    cfg = MagicMock()
    cfg.jira = MagicMock()
    # Phase 270: init_db(db_path) runs before get_session (D-13), and
    # dispatch_finding returns "ok"/"failed" with the exit code following the
    # outcomes (D-11), so the stub channel reports "ok".
    init_paths: list = []
    channel = MagicMock()
    channel.return_value.dispatch_finding.return_value = "ok"
    with patch("quirk.cli.ticket_cmd.is_extra_available", return_value=True), \
         patch("quirk.cli.ticket_cmd.load_ticketing_config", return_value=cfg), \
         patch("quirk.db.init_db", side_effect=init_paths.append), \
         patch("quirk.db.get_session", side_effect=_recording_session(paths)), \
         patch("quirk.ticketing.jira.JiraChannel", channel):
        run_ticket(["create", "--input", str(_findings_file(root))])
    assert init_paths == paths


def test_ticket_resolves_canonical_db(cwd):
    _seed_canonical(cwd)
    paths: list = []
    _run_ticket(cwd, paths)
    assert paths == [CANONICAL]
    assert not (cwd / "quirk.db").exists()


def test_ticket_honours_quirk_db_path(cwd, monkeypatch):
    monkeypatch.setenv("QUIRK_DB_PATH", "/x/env.db")
    paths: list = []
    _run_ticket(cwd, paths)
    assert paths == ["/x/env.db"]


def test_ticket_multi_db_exits_2(cwd, capsys):
    _seed_two_legacy(cwd)
    with pytest.raises(SystemExit) as exc_info:
        _run_ticket(cwd, [])
    _assert_multi_db(exc_info, capsys)


# ---------------------------------------------------------------------------
# standing inventory gate (D-01)
# ---------------------------------------------------------------------------

_HARD_CODE = re.compile(r"""['"](\./)?quirk\.db['"]""")


def test_no_cli_module_hard_codes_quirk_db():
    """No quirk/cli module may hard-code a quirk.db path.

    The one allowed exception is the ``_MINIMAL_SCAN_CONFIG`` skeleton literal in
    scheduler_cmd.py, which every dispatch overrides (pinned by
    tests/test_scheduler_cmd.py's db_path nodes).
    """
    offenders = []
    for path in sorted((REPO_ROOT / "quirk" / "cli").glob("*.py")):
        for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith("#") or not _HARD_CODE.search(line):
                continue
            if path.name == "scheduler_cmd.py" and '"db_path": "quirk.db"' in line:
                continue
            offenders.append(f"{path.name}:{no}: {line.strip()}")
    assert not offenders, "hard-coded quirk.db in quirk/cli:\n" + "\n".join(offenders)


# ---------------------------------------------------------------------------
# Phase 260 SECG-07 (D-17): the scheduler daemon resolves its DB per dispatch
# with a variant that raises the resolver's ValueError rather than exiting, so
# one bad dispatch cannot kill the daemon. The CLI resolver keeps exit 2.
# ---------------------------------------------------------------------------


def _seed_canonical_and_root(root: Path) -> None:
    _seed(root / "quirk.db")
    _seed_canonical(root)


def test_resolver_or_raise_raises_value_error_on_two_dbs(cwd, capsys):
    from quirk.cli._db_path import resolve_cli_db_path_or_raise

    _seed_canonical_and_root(cwd)
    with pytest.raises(ValueError, match="Multiple QU.I.R.K. DBs"):
        resolve_cli_db_path_or_raise()
    assert capsys.readouterr().err == ""


def test_resolver_or_raise_returns_explicit_path(cwd):
    from quirk.cli._db_path import resolve_cli_db_path_or_raise

    _seed_canonical_and_root(cwd)
    assert resolve_cli_db_path_or_raise("/x/y.db") == "/x/y.db"


def test_cli_resolver_still_exits_2_on_two_dbs(cwd, capsys):
    from quirk.cli._db_path import resolve_cli_db_path

    _seed_canonical_and_root(cwd)
    with pytest.raises(SystemExit) as exc_info:
        resolve_cli_db_path()
    assert exc_info.value.code == 2
    assert "Multiple QU.I.R.K. DBs" in capsys.readouterr().err
