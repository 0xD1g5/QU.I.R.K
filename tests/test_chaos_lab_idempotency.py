"""CHAOS-04: Chaos-lab per-profile idempotency regression.

Exercises every Docker Compose profile twice via `./lab.sh up` and asserts
both cycles exit 0 — proves seed sidecars are idempotent and long-running
services survive a re-up against persisted volumes.

Marked `@pytest.mark.slow` and skipped cleanly when the Docker daemon is
unreachable. To run explicitly:

    pytest -m slow tests/test_chaos_lab_idempotency.py
"""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.chaos_lab_state import (
    EXPECTED_STATE,
    cert_bind_sources,
    state_ok,
    stub_dirs,
)
from tests.chaos_registry_probe import (
    classify_registry_refusal,
    control_probe,
    first_up_with_infra_retry,
    port_holder_snapshot,
    port_of,
    should_skip,
    skip_reason,
)
from tests.cli_helpers import run_fork_safe

LAB_DIR = (
    Path(__file__).resolve().parent.parent / "quantum-chaos-enterprise-lab"
)
COMPOSE = LAB_DIR / "docker-compose.yml"
REPO_ROOT = LAB_DIR.parent

# Phase 281 D-14: per-profile container state asserted after up (LAB-09/10/11/14).
_EXPECTED_STATE = EXPECTED_STATE

_DOCKER = shutil.which("docker")


def _docker_available() -> bool:
    if not _DOCKER:
        return False
    try:
        r = run_fork_safe([_DOCKER, "info"], timeout=5)
        return r.returncode == 0
    except Exception:
        return False


pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(
        not _docker_available(),
        reason="Docker daemon not available",
    ),
]


def _discover_profiles() -> list[str]:
    r = run_fork_safe(
        [_DOCKER, "compose", "-f", str(COMPOSE), "config", "--profiles"],
        check=True,
    )
    return sorted({line.strip() for line in r.stdout.splitlines() if line.strip()})


@pytest.fixture(scope="module")
def profiles() -> list[str]:
    return _discover_profiles()


# Seconds `lab.sh up` may take. The default covers an image pull or a small build. `dnssec` also
# builds the prober image from sensor.Dockerfile (Phase 282 D-11), the same build `multihost` and
# `segmented-network` do: 313.6 s cold, measured 2026-12-30 on Apple silicon Docker Desktop with
# `docker build --no-cache` (evidence 282-evidence/06-build-time.txt). 300 s is under that, so
# `dnssec` gets twice the default.
_UP_TIMEOUT_DEFAULT = 300
_UP_TIMEOUT = {"dnssec": 600}


def _up(profile: str):
    env = os.environ.copy()
    env["PROFILE_ARGS"] = f"--profile {profile}"
    # lab.sh's COMPOSE_FILE default ("docker-compose.yml") is relative and
    # was previously resolved against cwd=LAB_DIR. run_fork_safe never
    # passes cwd, so pin COMPOSE_FILE to an absolute path explicitly rather
    # than adding a `cd` inside lab.sh -- lab.sh's `.env` sourcing is
    # deliberately cwd-relative and load-bearing (tested by
    # tests/test_lab_profile_args_precedence.py's CLI-wins-over-.env
    # precedence check, which relies on invoking lab.sh from a cwd with no
    # `.env` present); anchoring the whole script to its own directory would
    # silently defeat that test by always sourcing quantum-chaos-enterprise-lab/.env.
    env["COMPOSE_FILE"] = str(COMPOSE)
    return run_fork_safe(
        [str(LAB_DIR / "lab.sh"), "up"],
        timeout=_UP_TIMEOUT.get(profile, _UP_TIMEOUT_DEFAULT),
        env=env,
    )


def _run_diag(argv: list[str]):
    """Run one snapshot command (ledger 261222-ci-chaos-lab-runner-port-443-held).

    run_fork_safe needs an absolute executable path, so resolve argv[0] here;
    a missing tool returns rc 127 rather than raising.
    """
    exe = shutil.which(argv[0])
    if exe is None:
        return SimpleNamespace(returncode=127, stdout="", stderr=f"{argv[0]}: not found")
    return run_fork_safe([exe, *argv[1:]], timeout=20)


def _port_snapshot(failure) -> str:
    port = port_of(failure.line)
    if port is None:
        return f"no port in matched line: {failure.line}"
    return port_holder_snapshot(port, _run_diag)


def _container_state(svc: str):
    """(status, restart_count, started_at, health) of chaoslab-<svc>-1, or None."""
    r = run_fork_safe(
        [
            _DOCKER,
            "inspect",
            "-f",
            "{{.State.Status}} {{.RestartCount}} {{.State.StartedAt}} "
            "{{if .State.Health}}{{.State.Health.Status}}{{end}}",
            f"chaoslab-{svc}-1",
        ],
        timeout=20,
    )
    if r.returncode != 0:
        return None
    parts = r.stdout.strip().split(" ")
    if len(parts) < 3:
        return None
    health = parts[3] if len(parts) > 3 else ""
    return parts[0], parts[1], parts[2], health


def _logs_tail(svc: str) -> str:
    r = run_fork_safe(
        [_DOCKER, "logs", "--tail", "40", f"chaoslab-{svc}-1"], timeout=20
    )
    return f"--- docker logs --tail 40 chaoslab-{svc}-1 ---\n{r.stdout}{r.stderr}"


def _await_state(profile: str) -> None:
    """Fail unless every expected container for the profile reaches its state.

    Fails at once on exited/dead; a "running" expectation must hold stable
    (same StartedAt and RestartCount) across a second sample 5 s later.
    """
    expected = _EXPECTED_STATE.get(profile)
    if not expected:
        return
    deadline = time.monotonic() + 180
    last: dict[str, object] = {}
    while True:
        all_ok = True
        for svc, want in expected.items():
            st = _container_state(svc)
            last[svc] = st
            if st is None:
                all_ok = False
                continue
            if st[0] in ("exited", "dead"):
                pytest.fail(
                    f"{profile}: {svc} is {st[0]} (expected {want}); state={st}\n"
                    + _logs_tail(svc)
                )
            if not state_ok(want, st[0], st[3]):
                all_ok = False
        if all_ok:
            break
        if time.monotonic() > deadline:
            logs = "\n".join(_logs_tail(s) for s in expected)
            pytest.fail(
                f"{profile}: containers did not reach {expected} within 180s; "
                f"last states={last}\n{logs}"
            )
        time.sleep(3)
    running = {s: w for s, w in expected.items() if w == "running"}
    if running:
        time.sleep(5)
        for svc in running:
            again = _container_state(svc)
            first = last[svc]
            if (
                again is None
                or again[0] != "running"
                or again[1] != first[1]
                or again[2] != first[2]
            ):
                pytest.fail(
                    f"{profile}: {svc} not stable (first={first}, second={again})\n"
                    + _logs_tail(svc)
                )


def _cert_bind_sources(profile: str) -> list[str]:
    r = run_fork_safe(
        [
            _DOCKER,
            "compose",
            "-f",
            str(COMPOSE),
            "--profile",
            profile,
            "config",
            "--format",
            "json",
        ],
        timeout=60,
    )
    assert r.returncode == 0, f"compose config failed for {profile}: {r.stderr}"
    return cert_bind_sources(json.loads(r.stdout), REPO_ROOT)


def _down() -> None:
    env = os.environ.copy()
    env["COMPOSE_FILE"] = str(COMPOSE)
    run_fork_safe(
        [str(LAB_DIR / "lab.sh"), "down"],
        timeout=120,
        env=env,
    )


def test_smime_and_adcs_profiles_discovered(profiles):
    """CHAOS-06 parity sanity — both new v4.10 profiles enumerate."""
    assert "smime" in profiles, f"smime missing from {profiles}"
    assert "adcs" in profiles, f"adcs missing from {profiles}"


# Parametrize via a module-level discovery so each profile produces a
# named test case (one row per profile) — failures localize cleanly.
def _profile_param_list() -> list[str]:
    if not _docker_available():
        return []
    try:
        return _discover_profiles()
    except Exception:
        return []


@pytest.mark.parametrize("profile", _profile_param_list())
def test_profile_re_up_is_idempotent(profile: str) -> None:
    try:
        r1 = _up(profile)
        if r1.returncode != 0:
            # Phase 220 D-04: skip ONLY when the failure is a registry pull
            # refusal naming a specific image AND an anonymous control probe
            # against a known-public repo on the same registry returns 200
            # (registry reachable; refusal is image-specific, not an
            # outage). Any other failure — including a refusal whose
            # control probe also fails — falls through to the assert below.
            refusal = classify_registry_refusal(r1.stdout + "\n" + r1.stderr)
            probe = control_probe(refusal.registry) if refusal else (None, None)
            if refusal is not None and should_skip(refusal, probe):
                pytest.skip(skip_reason(refusal, probe))
            # Phase 245 D-10..D-12: a first-up registry throttle, apt-mirror
            # outage or port bind gets one down + wait + retried up. Only a
            # retry that fails again with a skippable class skips; a port
            # bind is retried but never skipped, and anything unclassified
            # fails right here. This covers the FIRST up only: the second up
            # below is never classified (AST-guarded in
            # tests/test_chaos_registry_probe.py).
            outcome = first_up_with_infra_retry(
                r1,
                up=lambda: _up(profile),
                down=_down,
                sleep=time.sleep,
                snapshot=_port_snapshot,
            )
            if outcome.diagnostics:
                # Captured stdout is shown on failure; also kept when the
                # retry recovers, so a passing run still records the holder.
                print(outcome.diagnostics)
            if outcome.action == "skip":
                pytest.skip(outcome.reason)
            if outcome.action == "fail":
                retry = outcome.result
                retry_text = (
                    f"\nRETRY (rc={retry.returncode}) STDOUT:\n{retry.stdout}"
                    f"\nRETRY STDERR:\n{retry.stderr}"
                    if retry is not None
                    else ""
                )
                # 245 code review IN-05: pytest.fail, not `assert False`,
                # so `python -O` cannot strip the hard failure.
                pytest.fail(
                    f"{profile} first up failed (rc={r1.returncode}); "
                    f"registry_refusal={refusal!r} control_probe={probe!r}; "
                    f"infra_policy={outcome.reason}:\n"
                    f"PORT DIAGNOSTICS:\n{outcome.diagnostics or '(none)'}\n"
                    f"STDOUT:\n{r1.stdout}\nSTDERR:\n{r1.stderr}{retry_text}"
                )
        # Let seed sidecars settle before re-up.
        time.sleep(15)
        # D-14: check state BEFORE the second up -- a second up restarts an
        # exited gateway, so a check made only afterwards could pass on a
        # container that is about to die.
        _await_state(profile)
        r2 = _up(profile)
        assert r2.returncode == 0, (
            f"{profile} second up failed (rc={r2.returncode}):\n"
            f"STDOUT:\n{r2.stdout}\nSTDERR:\n{r2.stderr}"
        )
        _await_state(profile)
        # D-16: no bind-mounted cert/key source may be a Docker-created stub
        # directory (ledger 261110-pytest-suite-creates-lab-cert-stub-dirs).
        sources = _cert_bind_sources(profile)
        if profile == "postgres-tls":
            assert sources, "postgres-tls cert bind-source extraction found nothing"
        stubs = stub_dirs(sources)
        assert not stubs, (
            f"{profile}: cert/key bind sources are not regular files "
            f"(ledger 261110-pytest-suite-creates-lab-cert-stub-dirs): {stubs}"
        )
    finally:
        _down()
