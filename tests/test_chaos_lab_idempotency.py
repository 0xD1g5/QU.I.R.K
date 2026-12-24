"""CHAOS-04: Chaos-lab per-profile idempotency regression.

Exercises every Docker Compose profile twice via `./lab.sh up` and asserts
both cycles exit 0 — proves seed sidecars are idempotent and long-running
services survive a re-up against persisted volumes.

Marked `@pytest.mark.slow` and skipped cleanly when the Docker daemon is
unreachable. To run explicitly:

    pytest -m slow tests/test_chaos_lab_idempotency.py
"""
from __future__ import annotations

import os
import platform
import shutil
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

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
        timeout=300,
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
    # macOS *:88 collides with system KDC; mirror lab.sh's exclusion.
    if (
        profile == "kerberos"
        and platform.system() == "Darwin"
        and os.environ.get("LAB_INCLUDE_KERBEROS") != "1"
    ):
        pytest.skip(
            "macOS *:88 collides with system KDC; set LAB_INCLUDE_KERBEROS=1 to include (BACK-89)"
        )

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
        r2 = _up(profile)
        assert r2.returncode == 0, (
            f"{profile} second up failed (rc={r2.returncode}):\n"
            f"STDOUT:\n{r2.stdout}\nSTDERR:\n{r2.stderr}"
        )
    finally:
        _down()
