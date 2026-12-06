"""Phase 251-05 (GUIFIRST-01): bare ``quirk`` opens the dashboard on a TTY.

D-08 TTY -> serve with ``quirk serve`` defaults; D-10 non-TTY -> usage, exit 2;
D-09/A-05 ``quirk wizard`` is the old guided setup; A-04 missing uvicorn.

Safety: subprocess legs pass ``input=""`` so stdin is never a TTY; TTY legs run
in-process with ``run_scan._bare_quirk_is_tty`` / ``serve`` stubbed so no real
server is ever started.
"""
from __future__ import annotations

import sys

import pytest

from tests.cli_helpers import _RUN_SCAN, run_fork_safe

PREAMBLE = "No command given, so starting the dashboard."
NONTTY = "No command given and no terminal attached, so nothing was run."
WIZ_NONTTY = "quirk wizard needs a terminal."


class _Reached(Exception):
    pass


def _run(argv, monkeypatch, *, tty: bool):
    import run_scan

    serve_calls: list = []
    wizard_calls: list = []

    def _serve(**kwargs):
        serve_calls.append(kwargs)

    def _wizard(*a, **k):
        wizard_calls.append(1)
        raise _Reached

    monkeypatch.setattr("quirk.dashboard.server.serve", _serve)
    monkeypatch.setattr(run_scan, "interactive_config", _wizard)
    monkeypatch.setattr(run_scan, "_bare_quirk_is_tty", lambda is_tty=None: tty)
    monkeypatch.setattr(sys, "argv", ["run_scan.py", *argv])
    code = None
    try:
        run_scan.main()
    except SystemExit as exc:
        code = exc.code
    except _Reached:
        code = "wizard-reached"
    return code, serve_calls, wizard_calls


def test_bare_tty_starts_serve_with_defaults(monkeypatch, capsys):
    code, serve, wiz = _run([], monkeypatch, tty=True)
    out = capsys.readouterr().out
    assert code is None
    assert serve == [
        {"port": 8512, "host": "127.0.0.1", "no_open": False, "insecure": False}
    ]
    assert wiz == []
    assert PREAMBLE in out and "quirk wizard" in out


def test_bare_non_tty_exits_2(monkeypatch, capsys):
    code, serve, wiz = _run([], monkeypatch, tty=False)
    err = capsys.readouterr().err
    assert code == 2
    assert NONTTY in err and "quirk wizard" in err
    assert serve == [] and wiz == []


def test_bare_non_tty_subprocess_exits_2():
    result = run_fork_safe([sys.executable, str(_RUN_SCAN)], input="", timeout=60)
    assert result.returncode == 2, (result.stdout, result.stderr)
    assert NONTTY in result.stderr


def test_wizard_tty_reaches_interactive_config(monkeypatch):
    code, serve, wiz = _run(["wizard"], monkeypatch, tty=True)
    assert code == "wizard-reached"
    assert wiz == [1] and serve == []


def test_wizard_non_tty_exits_2(monkeypatch, capsys):
    code, serve, wiz = _run(["wizard"], monkeypatch, tty=False)
    assert code == 2
    assert WIZ_NONTTY in capsys.readouterr().err
    assert serve == [] and wiz == []


def test_wizard_with_config_is_usage_error(monkeypatch):
    code, serve, wiz = _run(["wizard", "--config", "x.yaml"], monkeypatch, tty=True)
    assert code == 2
    assert wiz == [] and serve == []


def test_wizard_help_without_tty_exits_0():
    result = run_fork_safe(
        [sys.executable, str(_RUN_SCAN), "wizard", "--help"], input="", timeout=60
    )
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert "quirk wizard" in result.stdout


def test_bare_tty_missing_uvicorn(monkeypatch, capsys):
    import importlib.util

    real = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name, *a, **k: None if name == "uvicorn" else real(name, *a, **k),
    )
    code, serve, wiz = _run([], monkeypatch, tty=True)
    err = capsys.readouterr().err
    assert code == 1
    assert "INSTALL-002" in err and "quirk wizard" in err
    assert serve == []


def test_serve_subcommand_unchanged(monkeypatch):
    code, serve, wiz = _run(["serve", "--port", "9000"], monkeypatch, tty=False)
    assert code is None
    assert serve and serve[0]["port"] == 9000


def test_help_has_epilog_line():
    result = run_fork_safe(
        [sys.executable, str(_RUN_SCAN), "--help"], input="", timeout=60
    )
    assert result.returncode == 0
    flat = " ".join(result.stdout.split())
    assert "Use quirk wizard for the guided terminal setup." in flat


def test_missing_config_does_not_reach_bare_or_wizard(monkeypatch, capsys, tmp_path):
    code, serve, wiz = _run(
        ["--config", str(tmp_path / "missing.yaml")], monkeypatch, tty=True
    )
    assert code == 1
    assert serve == [] and wiz == []


def test_wizard_in_top_level_names():
    from tests.test_operator_hint_resolver import top_level_names

    assert "wizard" in top_level_names()


# ------------------------------------------------- 251 review WR-06: no stdin object


class _NoIsatty:
    pass


class _ClosedStream:
    def isatty(self):
        raise ValueError("I/O operation on closed file")


@pytest.mark.parametrize("stream", [None, _NoIsatty(), _ClosedStream()])
def test_wr06_missing_or_closed_stdin_is_not_a_tty(monkeypatch, stream):
    import run_scan

    monkeypatch.setattr(sys, "stdin", stream)
    assert run_scan._bare_quirk_is_tty() is False
    assert run_scan._fuzz_requires_interactive_refusal() is True


def test_wr06_bare_quirk_with_stdin_none_exits_2(monkeypatch, capsys):
    import run_scan

    serve_calls: list = []
    monkeypatch.setattr("quirk.dashboard.server.serve", lambda **k: serve_calls.append(k))
    monkeypatch.setattr(sys, "stdin", None)
    monkeypatch.setattr(sys, "argv", ["run_scan.py"])
    with pytest.raises(SystemExit) as exc:
        run_scan.main()
    assert exc.value.code == 2
    assert NONTTY in capsys.readouterr().err
    assert serve_calls == []


# ------------------------------------------------- 251 review WR-08: flag-only, no TTY

FLAGONLY_NONTTY = "No --config given and no terminal attached, so nothing was run."


@pytest.mark.parametrize("argv", [
    ["--quiet"], ["--verbose"], ["--profile", "quick"], ["--targets-file", "t.txt"],
])
def test_wr08_flag_only_non_tty_exits_2_without_wizard(monkeypatch, capsys, tmp_path, argv):
    if "t.txt" in argv:
        targets = tmp_path / "t.txt"
        targets.write_text("127.0.0.1\n", encoding="utf-8")
        argv = [str(targets) if a == "t.txt" else a for a in argv]
    code, serve, wiz = _run(argv, monkeypatch, tty=False)
    err = capsys.readouterr().err
    assert code == 2
    assert wiz == [] and serve == []
    assert FLAGONLY_NONTTY in err and "usage: quirk" in err and "quirk --config FILE" in err


def test_wr08_flag_only_on_a_tty_still_runs_the_wizard(monkeypatch):
    code, serve, wiz = _run(["--quiet"], monkeypatch, tty=True)
    assert code == "wizard-reached"  # D-11: existing TTY invocations unchanged
    assert wiz == [1] and serve == []


_HARNESS = """
import sys
sys.path.insert(0, {root!r})
import run_scan
def _never(*a, **k):
    sys.stderr.write("WIZARD-REACHED\\n")
    raise SystemExit(99)
def _no_serve(**k):
    sys.stderr.write("SERVE-REACHED\\n")
    raise SystemExit(98)
run_scan.interactive_config = _never
import quirk.dashboard.server as _srv
_srv.serve = _no_serve
sys.argv = ["quirk", "--quiet"]
run_scan.main()
"""


def test_wr08_quiet_with_devnull_stdin_subprocess_exits_2():
    """`quirk --quiet </dev/null`: the wizard and the server are stubbed to
    exit 99/98 in the child, so even a regression can never start a scan or a
    server."""
    import subprocess

    root = str(_RUN_SCAN.parent)
    result = subprocess.run(
        [sys.executable, "-c", _HARNESS.format(root=root)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=120,
        close_fds=False,
    )
    assert result.returncode == 2, (result.returncode, result.stderr[-2000:])
    assert FLAGONLY_NONTTY in result.stderr
    assert "WIZARD-REACHED" not in result.stderr and "SERVE-REACHED" not in result.stderr


# ------------------------------------------------- 251 review IN-04: fastapi too


@pytest.mark.parametrize("missing", ["uvicorn", "fastapi"])
def test_in04_bare_tty_missing_dashboard_dependency(monkeypatch, capsys, missing):
    import importlib.util

    real = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name, *a, **k: None if name == missing else real(name, *a, **k),
    )
    code, serve, wiz = _run([], monkeypatch, tty=True)
    err = capsys.readouterr().err
    assert code == 1
    assert "INSTALL-002" in err and "quirk wizard" in err
    assert serve == []
