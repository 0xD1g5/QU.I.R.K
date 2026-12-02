"""PKG-04 (Phase 244 D-06, D-06a): strict sensor push / export and the frozen scan.

Two defects, both behind the required Windows Sensor E2E staying green on an
empty envelope (main run 46558431083 logs ``local scan exited with code 2``
then ``E2E_PASS``):

1. ``quirk sensor push`` and ``quirk sensor export-results`` treated a failed
   local scan as a warning and went on to flush the spool, push (or write a
   ``.qpush``) an envelope with zero findings, and exit 0. They must exit 5
   and push, spool or write nothing.
2. ``_run_local_scan`` always ran ``[sys.executable, "-m", "run_scan", ...]``.
   In the frozen (PyInstaller) build ``sys.executable`` is ``quirk.exe``, whose
   entry script IS run_scan, so ``-m run_scan`` is rejected with exit 2. The
   frozen form must call the exe with the scan arguments directly. The scan
   runs with ``cwd=output_dir`` (a temp dir), so the scan-config path must be
   made absolute first or a relative path resolves against the temp dir.

No real subprocess and no network: Popen is replaced with a recorder and the
push helpers with sentinels.

pytest -q tests/test_sensor_push_strict_scan.py
"""
from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path
from unittest.mock import patch

import pytest

from tests.test_sensor_cmd_push_id_revalidation import _build_args, _write_sensor_yaml


class _OkResult:
    ok = True
    allowed = True
    reason = "stubbed"


class _Resp:
    def __init__(self, status_code: int) -> None:
        self.status_code = status_code


class _FakeProc:
    returncode = 0

    def communicate(self):
        return (b"", b"")


def _run_and_capture_exit(fn, args):
    """Call ``fn(args)``; return the SystemExit code, or the string 'returned'."""
    try:
        fn(args)
    except SystemExit as exc:
        return exc.code
    return "returned"


def _record_popen(monkeypatch) -> list:
    calls: list = []

    def _fake_popen(cmd, *a, **kw):
        calls.append({"cmd": list(cmd), "kwargs": kw})
        return _FakeProc()

    monkeypatch.setattr("quirk.cli.sensor_cmd.subprocess.Popen", _fake_popen)
    return calls


def _scan_stub(rc: int, *, write_db: bool):
    """A ``_run_local_scan`` stand-in returning ``rc``; with ``write_db`` it
    creates a real (empty) scan DB in the output dir, as run_scan does when
    ``output.db_path`` is relative."""

    def _scan(scan_config, output_dir, allow_internal=False):
        if write_db:
            from quirk.db import init_db

            init_db(str(Path(output_dir) / "quirk.db"))
        return rc

    return _scan


def _push_with_scan_rc(tmp_path: Path, scan_rc: int, *, write_db: bool = True):
    """Run _cmd_push with the local scan stubbed to ``scan_rc``.

    Returns (exit_code, calls) where calls maps each sentinel name to its call count.
    """
    yaml_path = _write_sensor_yaml(tmp_path, sensor_id=str(uuid.uuid4()))
    args = _build_args(yaml_path)
    calls = {"flush": 0, "push": 0, "spool": 0}

    def _flush(*a, **kw):
        calls["flush"] += 1

    def _push(*a, **kw):
        calls["push"] += 1
        return _Resp(200)

    def _spool(*a, **kw):
        calls["spool"] += 1

    with patch(
        "quirk.cli.sensor_cmd._run_local_scan", side_effect=_scan_stub(scan_rc, write_db=write_db)
    ), \
         patch("quirk.cli.sensor_cmd._flush_spool", side_effect=_flush), \
         patch("quirk.cli.sensor_cmd._do_push", side_effect=_push), \
         patch("quirk.cli.sensor_cmd._spool_payload", side_effect=_spool), \
         patch("quirk.cli.sensor_cmd.validate_external_url", return_value=_OkResult()):
        from quirk.cli.sensor_cmd import _cmd_push

        code = _run_and_capture_exit(_cmd_push, args)
    return code, calls


def test_push_exits_5_and_pushes_nothing_when_local_scan_fails(tmp_path):
    """D-06: a failed local scan stops the push before flush, push or spool."""
    code, calls = _push_with_scan_rc(tmp_path, scan_rc=1)
    assert code == 5, f"expected exit 5 on a failed local scan, got {code!r}"
    assert calls == {"flush": 0, "push": 0, "spool": 0}, (
        f"a failed local scan still reached the console path: {calls}"
    )


def test_export_exits_5_and_writes_nothing_when_local_scan_fails(tmp_path):
    """D-06: a failed local scan writes no .qpush file and exits 5."""
    yaml_path = _write_sensor_yaml(tmp_path, sensor_id=str(uuid.uuid4()))
    args = _build_args(yaml_path)
    args.output = str(tmp_path / "out")

    with patch("quirk.cli.sensor_cmd._run_local_scan", return_value=2):
        from quirk.cli.sensor_cmd import _cmd_export_results

        code = _run_and_capture_exit(_cmd_export_results, args)

    assert code == 5, f"expected exit 5 on a failed local scan, got {code!r}"
    written = sorted(str(p) for p in tmp_path.rglob("*.qpush"))
    assert written == [], f"a failed local scan still exported: {written}"


def test_push_succeeds_path_unchanged_when_scan_exits_0(tmp_path):
    """Guard: a clean scan still pushes once and exits 0."""
    code, calls = _push_with_scan_rc(tmp_path, scan_rc=0)
    assert code == 0, f"expected exit 0 on a clean scan and HTTP 200, got {code!r}"
    assert calls["push"] == 1
    assert calls["flush"] == 1
    assert calls["spool"] == 0


def test_push_exits_5_when_a_clean_scan_left_no_db_in_its_output_dir(tmp_path, capsys):
    """244-REVIEW WR-02: a scan that exits 0 but wrote its DB elsewhere (an
    absolute ``output.db_path``) used to push a signed EMPTY envelope and exit
    0 -- the false-healthy sensor D-06 exists to prevent. It must exit 5 and
    reach neither flush, push nor spool."""
    code, calls = _push_with_scan_rc(tmp_path, scan_rc=0, write_db=False)
    assert code == 5, f"expected exit 5 when the scan left no DB, got {code!r}"
    assert calls == {"flush": 0, "push": 0, "spool": 0}, calls
    err = capsys.readouterr().err
    assert "output.db_path" in err
    assert "nothing was pushed" in err


def test_export_exits_5_when_a_clean_scan_left_no_db_in_its_output_dir(tmp_path, capsys):
    """244-REVIEW WR-02: same rule for export-results -- no .qpush is written."""
    yaml_path = _write_sensor_yaml(tmp_path, sensor_id=str(uuid.uuid4()))
    args = _build_args(yaml_path)
    args.output = str(tmp_path / "out")

    with patch(
        "quirk.cli.sensor_cmd._run_local_scan", side_effect=_scan_stub(0, write_db=False)
    ):
        from quirk.cli.sensor_cmd import _cmd_export_results

        code = _run_and_capture_exit(_cmd_export_results, args)

    assert code == 5, f"expected exit 5 when the scan left no DB, got {code!r}"
    assert sorted(str(p) for p in tmp_path.rglob("*.qpush")) == []
    err = capsys.readouterr().err
    assert "output.db_path" in err
    assert "nothing was exported" in err


def test_failed_scan_exit_5_carries_a_bounded_tail_of_the_scan_output(tmp_path, monkeypatch, capsys):
    """244-REVIEW WR-04: the scan's stdout/stderr used to be captured and
    dropped, so exit 5 said only 'local scan exited with code 2'. Under Task
    Scheduler there is no console, and a bad target, a config KeyError or an
    SSRF refusal all looked the same. The push must print the tail of the scan
    output (bounded, so a chatty scan cannot flood the log) before exiting 5."""
    lines = [f"scan line {i:02d}" for i in range(40)] + ["KeyError: 'assessment'"]

    class _FailingProc:
        returncode = 2

        def communicate(self):
            return (b"stdout progress\n", "\n".join(lines).encode())

    monkeypatch.setattr(
        "quirk.cli.sensor_cmd.subprocess.Popen", lambda *a, **kw: _FailingProc()
    )
    yaml_path = _write_sensor_yaml(tmp_path, sensor_id=str(uuid.uuid4()))
    args = _build_args(yaml_path)
    with patch("quirk.cli.sensor_cmd._do_push") as push, \
         patch("quirk.cli.sensor_cmd._flush_spool") as flush, \
         patch("quirk.cli.sensor_cmd.validate_external_url", return_value=_OkResult()):
        from quirk.cli.sensor_cmd import _cmd_push

        code = _run_and_capture_exit(_cmd_push, args)

    assert code == 5
    assert not push.called and not flush.called
    err = capsys.readouterr().err
    assert "KeyError: 'assessment'" in err
    assert "scan line 39" in err
    assert "scan line 00" not in err, "the scan output tail is not bounded"
    assert "local scan exited with code 2" in err


def test_frozen_local_scan_runs_exe_without_dash_m(tmp_path, monkeypatch):
    """D-06a: frozen, the exe IS run_scan, so argv carries no ``-m run_scan``."""
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    calls = _record_popen(monkeypatch)
    from quirk.cli.sensor_cmd import _run_local_scan

    rc = _run_local_scan(str(tmp_path / "scan.yaml"), tmp_path)

    assert rc == 0
    assert len(calls) == 1
    argv = calls[0]["cmd"]
    assert argv[0] == sys.executable
    assert "-m" not in argv, f"frozen argv still carries -m: {argv}"
    assert "run_scan" not in argv, f"frozen argv still names run_scan: {argv}"
    assert "--config" in argv


def test_unfrozen_local_scan_keeps_module_form(tmp_path, monkeypatch):
    """Guard: unfrozen, the module form is unchanged."""
    monkeypatch.delattr(sys, "frozen", raising=False)
    calls = _record_popen(monkeypatch)
    from quirk.cli.sensor_cmd import _run_local_scan

    _run_local_scan(str(tmp_path / "scan.yaml"), tmp_path)

    argv = calls[0]["cmd"]
    assert argv[:3] == [sys.executable, "-m", "run_scan"]
    assert "--config" in argv
    assert calls[0]["kwargs"].get("cwd") == str(tmp_path)


def test_local_scan_config_path_is_absolute(tmp_path, monkeypatch):
    """D-06: the scan runs with cwd=output_dir, so a relative config is absolutised."""
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.chdir(tmp_path)
    expected = os.path.abspath("scan.yaml")
    out_dir = tmp_path / "scan-out"
    out_dir.mkdir()
    calls = _record_popen(monkeypatch)
    from quirk.cli.sensor_cmd import _run_local_scan

    _run_local_scan("scan.yaml", out_dir)

    argv = calls[0]["cmd"]
    value = argv[argv.index("--config") + 1]
    assert os.path.isabs(value), f"scan config handed to the scan is relative: {value!r}"
    assert value == expected


@pytest.mark.parametrize("frozen", [False, True], ids=["unfrozen", "frozen"])
def test_allow_internal_flag_still_forwarded(tmp_path, monkeypatch, frozen):
    """Guard: allow_internal appends --allow-internal-targets in both forms."""
    if frozen:
        monkeypatch.setattr(sys, "frozen", True, raising=False)
    else:
        monkeypatch.delattr(sys, "frozen", raising=False)
    calls = _record_popen(monkeypatch)
    from quirk.cli.sensor_cmd import _run_local_scan

    _run_local_scan(str(tmp_path / "scan.yaml"), tmp_path, allow_internal=True)

    argv = calls[0]["cmd"]
    assert argv[-1] == "--allow-internal-targets"
