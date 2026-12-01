"""235.1-11 (HARNESS-04): the release smoke harness must not print PASS after
a failed, skipped, stale, foreign-port or hung step.

Everything here is CI-safe: no real docker (a stub ``docker`` is first on
PATH), no network, no chaos lab.  ``--out`` cannot be a pytest ``tmp_path``
(the driver refuses /tmp and /var/folders), so driver cases use a temp dir
under ``$HOME`` with ``--allow-out-anywhere``.

``SMOKE_DRIVER`` (env) points the driver tests at another copy of
release_smoke.sh so the "red on the defect" proof can be re-run against the
pre-fix driver; it is unset in normal runs.
"""
from __future__ import annotations

import os
import re
import shutil
import signal
import socket
import tempfile
import time
import uuid
from pathlib import Path

import pytest

from tests.cli_helpers import run_fork_safe

BASH = shutil.which("bash") or "/bin/bash"
ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
INNER = SCRIPTS / "release_smoke_inner.sh"
DRIVER = Path(os.environ.get("SMOKE_DRIVER", str(SCRIPTS / "release_smoke.sh")))

PASS_TRANSCRIPT = "QUIRK release smoke - leg linux-3.11\n\nSUMMARY\n  PASS  1. x\n\nRESULT: PASS\n"
MIXED_TRANSCRIPT = "RESULT: PASS\nlater things went wrong\n  FAIL 9. y\n\nRESULT: FAIL\n"

STUB_DOCKER = r"""#!/bin/bash
# stub docker: STUB_EXEC_RC = rc of the inner run; STUB_CP_OUT = fail|file;
# STUB_EXEC_ARGS = optional file every `docker exec` argv is appended to
case "$1" in
  info|pull|rm|run) exit 0 ;;
  image) echo "python@sha256:stub"; exit 0 ;;
  exec)
    [ -n "${STUB_EXEC_ARGS:-}" ] && printf '%s\n' "$@" >>"${STUB_EXEC_ARGS}"
    for a in "$@"; do [ "$a" = "mkdir" ] && exit 0; done
    echo "stub inner stdout"; exit "${STUB_EXEC_RC:-0}" ;;
  cp)
    case "$2" in
      q235-*:/smoke/out/.)
        [ "${STUB_CP_OUT:-fail}" = "fail" ] && { echo "stub: cp failed" >&2; exit 1; }
        mkdir -p "$3"; cp "${STUB_TRANSCRIPT}" "$3/transcript.txt"; exit 0 ;;
    esac
    exit 0 ;;
esac
echo "stub docker: unhandled: $*" >&2; exit 99
"""


@pytest.fixture()
def home_out():
    d = Path(tempfile.mkdtemp(dir=str(Path.home()), prefix="qsmoke-test-"))
    try:
        yield d
    finally:
        shutil.rmtree(d, ignore_errors=True)


@pytest.fixture()
def stub_env(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    dk = bindir / "docker"
    dk.write_text(STUB_DOCKER, encoding="utf-8")
    dk.chmod(0o755)
    env = dict(os.environ)
    env["PATH"] = f"{bindir}{os.pathsep}{env['PATH']}"
    return env, tmp_path


def _driver(out: Path, env: dict, *extra: str):
    return run_fork_safe(
        [BASH, str(DRIVER), "--leg", "linux-3.11", "--source", "pypi:5.28.0",
         "--out", str(out), "--allow-out-anywhere", *extra],
        env=env, timeout=120,
    )


def _last(out: Path) -> str:
    return (out / "transcript.txt").read_text(encoding="utf-8").splitlines()[-1]


def _seed_stale(out: Path):
    (out / "inner").mkdir(parents=True)
    (out / "inner" / "transcript.txt").write_text(PASS_TRANSCRIPT, encoding="utf-8")
    (out / "inner-stdout.txt").write_text("old run\n", encoding="utf-8")


def _diag(r) -> str:
    return f"rc={r.returncode}\nstdout={r.stdout}\nstderr={r.stderr}"


# ---------------------------------------------------------------- inner script

def test_inner_self_check():
    r = run_fork_safe([BASH, str(INNER), "--self-check"], timeout=120)
    assert r.returncode == 0, _diag(r)
    assert "inner self-check: ok" in r.stdout


def test_inner_self_check_without_timeout_binary():
    """The background-watchdog fallback (no `timeout` on PATH) also stops a hang."""
    env = dict(os.environ, Q_NO_TIMEOUT_BIN="1")
    r = run_fork_safe([BASH, str(INNER), "--self-check"], env=env, timeout=120)
    assert r.returncode == 0, _diag(r)
    assert "run_bounded times out a hung command" in r.stdout


# The anchored needs_inshell case line (244-07): cd/source/./export only as a
# command word, never inside another word (`abcd x`, WR-07(1)).
INSHELL_CASE_ANCHORED = (
    '"cd "*|*"&& cd "*|*"; cd "*|*"| cd "*|"source "*|*"&& source "*|*"; source "*|*"| source "*|'
    '". "*|*"&& . "*|*"; . "*|*"| . "*|"export "*|*"&& export "*|*"; export "*|*"| export "*) return 0 ;;')

MUTATIONS = {
    # name: (old text in the inner script, replacement)
    "verdict_always_pass": ('  if [ "$1" -eq 0 ] && [ "$2" -eq 0 ] && [ "$3" -gt 0 ]; then',
                            "  if true; then"),
    "skip_ignored": ('[ "$1" -eq 0 ] && [ "$2" -eq 0 ] && [ "$3" -gt 0 ]',
                     '[ "$1" -eq 0 ] && [ "$3" -gt 0 ]'),
    "zero_checks_ignored": ('[ "$1" -eq 0 ] && [ "$2" -eq 0 ] && [ "$3" -gt 0 ]',
                            '[ "$1" -eq 0 ] && [ "$2" -eq 0 ]'),
    "unpinned_assertion_disabled": (
        'python3 "${PV}" --report "${d}/u.json" --output "${d}/u.txt" --rc 0 --expected 5.28.1 >/dev/null',
        "true"),
    "watchdog_removed": ('timeout -k 5 "${secs}" bash -c "${text}" </dev/null',
                         'bash -c "${text}" </dev/null'),
    "port_check_blind": ("sys.exit(0 if s.connect_ex((\"127.0.0.1\", int(sys.argv[1]))) == 0 else 1)",
                         "sys.exit(1)"),
    "timeout_rc_ignored": ('timed_out() { [ "$1" -eq 124 ] || [ "$1" -eq 137 ]; }',
                           'timed_out() { false; }'),
    "everything_runs_bounded": ('*"cd "*|*"source "*|". "*|*"&& . "*|*"; . "*|*"export "*) return 0 ;;',
                                '*"zzzz"*) return 0 ;;'),
    # 244-07 (PKG-06, D-09): one entry per new self-check line.
    "inshell_unanchored": (INSHELL_CASE_ANCHORED,
                           '*"cd "*|*"source "*|". "*|*"&& . "*|*"; . "*|*"export "*) return 0 ;;'),
    "group_kill_removed": ('kill -TERM -- "-${pid}" 2>/dev/null; sleep 2; kill -KILL -- "-${pid}" 2>/dev/null',
                           'kill -TERM "${pid}" 2>/dev/null; sleep 2; kill -KILL "${pid}" 2>/dev/null'),
    "timeout_note_124_only": ('if timed_out "$1"; then echo "timed out',
                              'if [ "$1" -eq 124 ]; then echo "timed out'),
    "inshell_restore_not_posix": ("set -o posix; export -p", "export -p"),
    "inshell_state_dropped": ('eval "$(cat "${st}/env")"', "true"),
}


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_inner_self_check_goes_red_on_mutation(name, tmp_path):
    old, new = MUTATIONS[name]
    src = INNER.read_text(encoding="utf-8")
    assert old in src, f"mutation anchor for {name} no longer in the script"
    d = tmp_path / "mut"
    d.mkdir()
    (d / "release_smoke_inner.sh").write_text(src.replace(old, new), encoding="utf-8")
    shutil.copy(SCRIPTS / "pip_unpinned_verdict.py", d / "pip_unpinned_verdict.py")
    r = run_fork_safe([BASH, str(d / "release_smoke_inner.sh"), "--self-check"], timeout=120)
    assert r.returncode == 1, f"mutation {name} stayed green\n{_diag(r)}"
    assert "inner self-check: FAILED" in r.stdout


def test_python315_leg_pip_calls_are_bounded():
    """Both 3.15-leg pip calls run under the watchdog, and a watchdog expiry is a
    FAIL before any verdict reads the killed command's partial output (235.1
    verification gap: the CHANGELOG says a stalled install fails after
    Q_CMD_TIMEOUT)."""
    src = INNER.read_text(encoding="utf-8")
    assert 'run_bounded "${Q_CMD_TIMEOUT:-900}" "${AS_RUN}" >"${Q_OUT}/pip-negative.txt"' in src
    assert 'eval "${AS_RUN}" >"${Q_OUT}/pip-negative.txt"' not in src
    n2 = src.index('check "N2. unpinned resolve selects no older quirk-scanner"')
    n2_block = src[n2:src.index("ABORT=1", n2)]
    assert 'run_bounded "${Q_CMD_TIMEOUT:-900}"' in n2_block
    assert n2_block.index('timed_out "${PIP_U_RC}"') < n2_block.index('"${Q_PIP_VERDICT}" --report')
    n1 = src.index('check "N. Python 3.15 is refused by Requires-Python"')
    n1_block = src[n1:n2]
    assert n1_block.index('timed_out "${PIP_RC}"') < n1_block.index("neg_verdict")


def _listener():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(1)
    return s


def test_port_collision_is_refused():
    s = _listener()
    try:
        port = s.getsockname()[1]
        r = run_fork_safe([BASH, str(INNER), "--probe-port", str(port)], timeout=30)
        assert r.returncode == 1, _diag(r)
        assert "already in use" in r.stdout
    finally:
        s.close()
    r = run_fork_safe([BASH, str(INNER), "--probe-port", str(port)], timeout=30)
    assert r.returncode == 0, _diag(r)


# ------------------------------------------- 244-07 (PKG-06, D-09): bounding
def test_bounded_inshell_persists_state(tmp_path):
    """WR-07(1): an in-shell command runs bounded in a child, and its working
    directory and exported variables come back to the PARENT shell.  The hook
    prints from top level after the restore function returned, which is where
    a function-local restore (`declare -x` eval'd in a function) would lose them."""
    sub = tmp_path / "sub"
    sub.mkdir()
    r = run_fork_safe(
        [BASH, str(INNER), "--bounded-inshell", "10",
         f"cd {sub} && export FOO=bar && export PATH=/opt/x/bin:$PATH && echo ok"],
        timeout=60)
    assert r.returncode == 0, _diag(r)
    lines = dict(ln.split("=", 1) for ln in r.stdout.splitlines() if "=" in ln)
    assert os.path.realpath(lines.get("pwd", "")) == os.path.realpath(str(sub)), _diag(r)
    assert lines.get("FOO") == "bar", _diag(r)
    assert lines.get("PATH", "").startswith("/opt/x/bin:"), _diag(r)


def _readme_seq(tmp_path, *cmds: str):
    out = tmp_path / "out"
    env = dict(os.environ, Q_LEG="linux-3.11", Q_SOURCE_KIND="pypi",
               Q_SOURCE_VALUE="5.28.0", Q_OUT=str(out))
    env.pop("FOO", None)
    env.pop("VIRTUAL_ENV", None)
    return run_fork_safe([BASH, str(INNER), "--readme-cmd-seq", "20", *cmds], env=env, timeout=90)


def test_readme_inshell_state_persists_across_consecutive_commands(tmp_path):
    """The real use site: run_readme_cmd, one README command after another."""
    r = _readme_seq(tmp_path, "export FOO=bar", 'echo "seen=$FOO"')
    assert r.returncode == 0, _diag(r)
    assert "seen=bar" in r.stdout, _diag(r)
    assert "FOO=bar" in r.stdout.splitlines(), _diag(r)

    venv = tmp_path / "venv"
    (venv / "bin").mkdir(parents=True)
    (venv / "bin" / "activate").write_text(
        f'VIRTUAL_ENV="{venv}"\nexport VIRTUAL_ENV\n'
        'PATH="$VIRTUAL_ENV/bin:$PATH"\nexport PATH\n', encoding="utf-8")
    r = _readme_seq(tmp_path, f"source {venv}/bin/activate", 'echo "ve=$VIRTUAL_ENV"')
    assert r.returncode == 0, _diag(r)
    assert f"ve={venv}" in r.stdout, _diag(r)
    assert f"VE={venv}" in r.stdout.splitlines(), _diag(r)


def test_bounded_inshell_hang_is_killed(tmp_path):
    t0 = time.monotonic()
    r = run_fork_safe([BASH, str(INNER), "--bounded-inshell", "1", f"cd {tmp_path} && sleep 30"],
                      timeout=60)
    took = time.monotonic() - t0
    assert r.returncode in (124, 137), _diag(r)
    assert took < 10, f"in-shell hang not bounded: {took:.1f}s\n{_diag(r)}"


def _needs_inshell(text: str) -> str:
    r = run_fork_safe([BASH, str(INNER), "--needs-inshell", text], timeout=30)
    assert r.returncode == 0, _diag(r)
    return r.stdout.strip()


@pytest.mark.parametrize("text,want", [
    ("abcd x", "bounded"),
    ("echo source-code", "bounded"),
    ("pip install x", "bounded"),
    ("cd x", "inshell"),
    ("source a", "inshell"),
    (". a", "inshell"),
    ("export A=1", "inshell"),
    ("python3 -m venv .venv && source .venv/bin/activate", "inshell"),
])
def test_needs_inshell_is_anchored(text, want):
    assert _needs_inshell(text) == want


def test_fallback_watchdog_kills_grandchild(tmp_path):
    """WR-07(2): with no `timeout` binary the watchdog kills the whole child
    process group, so a grandchild is dead after expiry."""
    gc = tmp_path / "gc"
    env = dict(os.environ, Q_NO_TIMEOUT_BIN="1")
    cmd = f"bash -c 'sleep 30 >/dev/null 2>&1 & echo $! > {gc}; wait'"
    r = run_fork_safe([BASH, str(INNER), "--run-bounded", "1", cmd], env=env, timeout=60)
    pid = int(gc.read_text(encoding="utf-8").strip()) if gc.exists() else 0
    try:
        assert r.returncode == 124, _diag(r)
        assert pid > 0, "the grandchild never wrote its pid"
        deadline = time.monotonic() + 5
        alive = True
        while time.monotonic() < deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                alive = False
                break
            time.sleep(0.2)
        assert not alive, f"grandchild {pid} still alive after the watchdog expired"
    finally:
        if pid > 0:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


@pytest.mark.parametrize("rc,noted", [("124", True), ("137", True), ("1", False), ("0", False)])
def test_timeout_note_recognises_137(rc, noted):
    r = run_fork_safe([BASH, str(INNER), "--timeout-note", rc], timeout=30)
    assert r.returncode == 0, _diag(r)
    assert ("timed out" in r.stdout) is noted, _diag(r)


def _function_body(src: str, name: str) -> str:
    start = src.index(f"{name}() {{")
    return src[start:src.index("\n}\n", start)]


def test_run_readme_cmd_labels_137_timed_out():
    """IN-03: a watchdog expiry of 137 is labelled timed out in run_readme_cmd too."""
    body = _function_body(INNER.read_text(encoding="utf-8"), "run_readme_cmd")
    assert '-eq 124' not in body
    assert 'timed_out "${rc}"' in body or "timeout_note" in body


# Unbounded quirk/python calls after the outcome-checks banner that are allowed,
# keyed by a fragment of the line.  Every entry must still match a line.
OUTCOME_ALLOW = {
    'quirk serve --port "${PORT}" >"${Q_OUT}/serve.log" 2>&1 &':
        "background server: polled for 30 s, then killed by cleanup()",
    'if python - "${PORT}" <<\'PY\' >/dev/null 2>&1':
        "readiness poll: urlopen(timeout=3) inside a 30-iteration loop",
    'python - "${PORT}" "${Q_OUT}" <<\'PY\' >"${Q_OUT}/fonts.txt" 2>&1':
        "font probe: every urlopen has timeout=10 against our own server",
    'python - "${PORT}" "${Q_OUT}/scan-latest.json" <<\'PY\'':
        "scan-latest fetch: urlopen(timeout=20) against our own server",
    'HSCORE="$(python - "${HTML}" <<\'PY\'':
        "local regex over a report file; no network, no subprocess",
    'python "${Q_SCORE_ATTR}" "${ARGS[@]}"':
        "local JSON comparison; no network, no subprocess",
}
_CMD_POS = re.compile(r"(?:^\s*|\$\(|\bif\s+|\bthen\s+|&&\s*|\|\|\s*|;\s*|!\s+)(quirk|python3?)\s")


def test_outcome_checks_run_bounded():
    """D-09: every quirk/python invocation after the outcome-checks banner runs
    under run_bounded or run_readme_cmd, or is allow-listed with a reason.  The
    invocation set is derived from the script text at run time."""
    src = INNER.read_text(encoding="utf-8")
    tail = src[src.index("# Outcome checks"):]
    hits = [ln for ln in tail.splitlines() if _CMD_POS.search(ln)]
    assert hits, "the scan found no quirk/python invocation at all; the regex is broken"
    unbounded = [ln.strip() for ln in hits if not any(frag in ln for frag in OUTCOME_ALLOW)]
    assert not unbounded, "unbounded outcome-check invocations:\n" + "\n".join(unbounded)
    stale = [frag for frag in OUTCOME_ALLOW if not any(frag in ln for ln in hits)]
    assert not stale, f"allow-list entries match no invocation line: {stale}"


def test_driver_passes_q_cmd_timeout_into_container(stub_env, home_out):
    env, tmp = stub_env
    t = tmp / "t.txt"
    t.write_text(PASS_TRANSCRIPT, encoding="utf-8")
    rec = tmp / "exec-args.txt"
    env.update(STUB_CP_OUT="file", STUB_TRANSCRIPT=str(t), STUB_EXEC_RC="0",
               STUB_EXEC_ARGS=str(rec), Q_CMD_TIMEOUT="7")
    r = _driver(home_out / "o", env)
    assert r.returncode == 0, _diag(r)
    args = rec.read_text(encoding="utf-8").splitlines()
    pairs = {args[i + 1] for i, a in enumerate(args[:-1]) if a == "-e"}
    assert "Q_CMD_TIMEOUT=7" in pairs or "-e Q_CMD_TIMEOUT=7" in args, args


def _q_names(block: str, prefix: str) -> set[str]:
    return set(re.findall(prefix + r"(Q_[A-Z0-9_]+)=", block))


def test_host_leg_env_matches_container_env():
    src = DRIVER.read_text(encoding="utf-8")
    d0 = src.index("docker exec \\\n")
    dock = src[d0:src.index("bash /smoke/release_smoke_inner.sh", d0)]
    h0 = src.index("env -i \\\n")
    host = src[h0:src.index('release_smoke_inner.sh" )', h0)]
    dq = _q_names(dock, r"-e\s+")
    hq = _q_names(host, r"(?:^|\s)")
    assert "Q_CMD_TIMEOUT" in dq, sorted(dq)
    assert "Q_CMD_TIMEOUT" in hq, sorted(hq)
    assert dq == hq - {"Q_PORT", "Q_START_DIR"}, (sorted(dq), sorted(hq))


def test_host_leg_copies_are_recorded():
    """IN-05: every host-leg cp records its failure or returns."""
    body = _function_body(DRIVER.read_text(encoding="utf-8"), "run_host")
    stmts = []
    for ln in body.splitlines():
        for m in re.finditer(r"(?:^|;)\s*cp\s", ln):
            # the statement runs to the next "; " (a guard's message may hold one later)
            stmts.append(ln[m.end():].split("; ", 1)[0])
    assert stmts, "no cp found in run_host"
    bad = [st for st in stmts if not re.search(r"\|\|\s*(COPY_FAILED=|return\b)", st)]
    assert not bad, "unguarded cp in run_host:\n" + "\n".join(bad)


# ---------------------------------------------------------------------- driver

def test_stub_control_clean_pass(stub_env, home_out):
    """Positive control: the stub can produce a genuine PASS, so the FAIL cases mean something."""
    env, tmp = stub_env
    t = tmp / "t.txt"
    t.write_text(PASS_TRANSCRIPT, encoding="utf-8")
    env.update(STUB_CP_OUT="file", STUB_TRANSCRIPT=str(t), STUB_EXEC_RC="0")
    out = home_out / "o"
    r = _driver(out, env)
    assert r.returncode == 0, _diag(r)
    assert _last(out) == "RESULT: PASS"


def test_stale_transcript_dead_container(stub_env, home_out):
    """CR-03a/c: container dies and the copy-out fails; the old PASS must not be reused."""
    env, _ = stub_env
    env.update(STUB_CP_OUT="fail", STUB_EXEC_RC="1")
    out = home_out / "o"
    _seed_stale(out)
    r = _driver(out, env)
    assert r.returncode == 1, _diag(r)
    assert _last(out) == "RESULT: FAIL", _diag(r)
    assert not (out / "inner" / "transcript.txt").exists()


def test_stale_transcript_copy_failure_only(stub_env, home_out):
    """CR-03c: the leg 'succeeded' but the copy-out failed -- stale PASS must not win."""
    env, _ = stub_env
    env.update(STUB_CP_OUT="fail", STUB_EXEC_RC="0")
    out = home_out / "o"
    _seed_stale(out)
    r = _driver(out, env)
    assert r.returncode == 1, _diag(r)
    assert _last(out) == "RESULT: FAIL"


def test_pass_mid_file_fail_last(stub_env, home_out):
    """CR-03b: a PASS line mid-file with FAIL last is a FAIL."""
    env, tmp = stub_env
    t = tmp / "t.txt"
    t.write_text(MIXED_TRANSCRIPT, encoding="utf-8")
    env.update(STUB_CP_OUT="file", STUB_TRANSCRIPT=str(t), STUB_EXEC_RC="0")
    out = home_out / "o"
    r = _driver(out, env)
    assert r.returncode == 1, _diag(r)
    assert _last(out) == "RESULT: FAIL"


def test_nonzero_leg_rc_with_pass_transcript_is_fail(stub_env, home_out):
    """CR-03b: RUN_RC != 0 beats a transcript that ends in PASS."""
    env, tmp = stub_env
    t = tmp / "t.txt"
    t.write_text(PASS_TRANSCRIPT, encoding="utf-8")
    env.update(STUB_CP_OUT="file", STUB_TRANSCRIPT=str(t), STUB_EXEC_RC="1")
    out = home_out / "o"
    r = _driver(out, env)
    assert r.returncode == 1, _diag(r)
    assert _last(out) == "RESULT: FAIL"


def test_refused_out_creates_nothing():
    """IN-05: a refused --out (inside the repo) leaves no directory behind."""
    victim = ROOT / f"does-not-exist-{uuid.uuid4().hex[:8]}" / "deeper"
    try:
        r = run_fork_safe(
            [BASH, str(DRIVER), "--leg", "linux-3.11", "--source", "pypi:5.28.0",
             "--out", str(victim), "--allow-out-anywhere"], timeout=60)
        assert r.returncode != 0, _diag(r)
        assert not victim.exists() and not victim.parent.exists(), "refused --out left a directory"
    finally:
        shutil.rmtree(victim.parent, ignore_errors=True)


def test_refused_out_off_volume_creates_nothing(home_out):
    """IN-05: refusal for 'not on the volume' also creates no ancestors."""
    victim = home_out / "a" / "b"
    r = run_fork_safe(
        [BASH, str(DRIVER), "--leg", "linux-3.11", "--source", "pypi:5.28.0",
         "--out", str(victim)], timeout=60)
    assert r.returncode != 0, _diag(r)
    assert not (home_out / "a").exists(), "refused --out created an ancestor"


def test_driver_has_no_dead_run_env():
    assert "run_env" not in DRIVER.read_text(encoding="utf-8")


# ------------------------------------------------- README Linux apt prerequisite
APT_TEXT = "sudo apt-get update && sudo apt-get install -y libatomic1    # Linux (Debian/Ubuntu) only"


def _apt_plan(uname: str, euid: str, has_sudo: str, text: str = APT_TEXT) -> str:
    r = run_fork_safe([BASH, str(INNER), "--apt-plan", uname, euid, has_sudo, text], timeout=60)
    assert r.returncode == 0, _diag(r)
    return r.stdout.strip()


def test_apt_step_is_not_applicable_off_linux():
    assert _apt_plan("Darwin", "501", "yes").startswith("NA|")


def test_apt_step_strips_sudo_for_root_without_sudo():
    out = _apt_plan("Linux", "0", "no")
    assert out == ("STRIP|apt-get update && apt-get install -y libatomic1    # Linux (Debian/Ubuntu) only")
    assert "sudo " not in out.split("|", 1)[1]


def test_apt_step_runs_as_written_for_non_root():
    assert _apt_plan("Linux", "1000", "yes") == "ASIS|" + APT_TEXT


def test_apt_step_runs_as_written_for_root_with_sudo():
    assert _apt_plan("Linux", "0", "yes") == "ASIS|" + APT_TEXT


def test_inner_script_routes_apt_steps_to_the_arm():
    src = INNER.read_text(encoding="utf-8")
    assert r"sudo\ apt-get*|apt-get*)" in src
    assert "Linux-only system package step" in src
