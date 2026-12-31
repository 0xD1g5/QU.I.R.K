"""``lab.sh up`` refuses profile-only positional words; plain ``up`` is the core (LAB-12, LAB-13).

Ledger rows 261206-uat-lab-sh-up-positional-profile-is-a-service-name and
261110-lab-env-makes-plain-up-start-35-services; Phase 281 decisions D-08 to D-12.

``docker compose up -d identity`` treats ``identity`` as a SERVICE name, so a
profile word on the command line fails after side effects (cert generation).
``lab.sh up`` now refuses a word that is a compose profile and not a service
(exit 2, before any cert work), says ``core`` is the default, and still passes
service names and flag values through. The tracked ``.env`` no longer sets
``PROFILE_ARGS``, so plain ``up`` starts exactly the profile-less services.
These tests need no Docker daemon (``docker`` is a stub) and run a copy of the
lab under ``tmp_path``, so no certificate is generated in the checkout.
"""
from __future__ import annotations

import re
import shlex
from pathlib import Path

import pytest
import yaml

from tests.chaos_lab_state import copy_lab
from tests.cli_helpers import run_fork_safe

REPO = Path(__file__).resolve().parent.parent
LAB = REPO / "quantum-chaos-enterprise-lab"
COMPOSE = LAB / "docker-compose.yml"
LAB_SH = LAB / "lab.sh"
ENV_FILE = LAB / ".env"


def _run_up(tmp_path: Path, *args: str, stub_openssl: bool = False):
    lab = copy_lab(tmp_path)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    dlog = tmp_path / "docker.log"
    olog = tmp_path / "openssl.log"
    stubs = {"docker": dlog}
    if stub_openssl:
        # Otherwise the pass-through cases run the real cert generation.
        stubs["openssl"] = olog
    for name, log in stubs.items():
        (bindir / name).write_text(f'#!/bin/sh\necho "$*" >> "{log}"\nexit 0\n')
        (bindir / name).chmod(0o755)
    env = {
        "PATH": f"{bindir}:/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
        "HOME": str(tmp_path),
        "COMPOSE_FILE": str(lab / "docker-compose.yml"),
    }
    result = run_fork_safe([str(lab / "lab.sh"), "up", *args], env=env, timeout=120)
    docker = dlog.read_text().splitlines() if dlog.exists() else []
    openssl = olog.read_text().splitlines() if olog.exists() else []
    return result, docker, openssl


def _run_lab_copy(tmp_path: Path, *args: str, yq: str | None = None, compose: str | None = None):
    """Run a throwaway copy of the lab with stub docker/openssl and an optional stub yq.

    Certificates are stubbed as non-empty files, so nothing is generated and
    nothing is written outside tmp_path.
    """
    lab = copy_lab(tmp_path)
    (lab / "scripts" / "gen_lab_certs.sh").write_text("exit 0\n")
    compose_path = lab / "docker-compose.yml"
    if compose is not None:
        compose_path.write_text(compose, encoding="utf-8")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    dlog = tmp_path / "docker.log"
    stubs = {
        "docker": f'echo "$*" >> "{dlog}"\nexit 0\n',
        # Creates the -keyout/-out files, so lab.sh's chmod calls succeed.
        "openssl": 'while [ $# -gt 0 ]; do case "$1" in -keyout|-out) : > "$2" ;; esac; shift; done\n',
    }
    if yq is not None:
        stubs["yq"] = yq
    for name, body in stubs.items():
        (bindir / name).write_text("#!/bin/sh\n" + body)
        (bindir / name).chmod(0o755)
    env = {
        "PATH": f"{bindir}:/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
        "HOME": str(tmp_path),
        "COMPOSE_FILE": str(compose_path),
    }
    result = run_fork_safe([str(lab / "lab.sh"), *args], env=env)
    return result, dlog.read_text().splitlines() if dlog.exists() else []


# 281 review CR-01. "fails" is the Python yq (kislyuk; the Debian/Ubuntu `yq`
# package) or mikefarah v3, neither of which has a working `yq eval`.
BROKEN_YQ = {
    "fails": "echo 'unknown command eval' >&2\nexit 3\n",
    "empty-output": "exit 0\n",
    "fails-after-partial-output": "echo identity\nexit 3\n",
}


@pytest.mark.parametrize("yq", BROKEN_YQ.values(), ids=BROKEN_YQ.keys())
def test_unusable_yq_falls_back_to_grep(tmp_path, yq):
    expected = sorted({p for s in _services().values() for p in s.get("profiles") or []})

    (tmp_path / "profiles").mkdir()
    result, _ = _run_lab_copy(tmp_path / "profiles", "profiles", yq=yq)
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == expected

    (tmp_path / "up").mkdir()
    result, docker = _run_lab_copy(tmp_path / "up", "up", yq=yq)
    assert result.returncode == 0, result.stdout + result.stderr
    assert any(line.endswith("up -d") for line in docker), docker

    (tmp_path / "refuse").mkdir()
    result, docker = _run_lab_copy(tmp_path / "refuse", "up", "identity", yq=yq)
    assert result.returncode == 2
    assert docker == []

    (tmp_path / "all").mkdir()
    result, docker = _run_lab_copy(tmp_path / "all", "all", yq=yq)
    assert result.returncode == 0, result.stdout + result.stderr
    assert any("--profile identity" in line and "up -d" in line for line in docker), docker


def test_up_continues_with_a_warning_when_no_profiles_can_be_derived(tmp_path):
    compose = "services:\n  web:\n    image: nginx:1.28.0\n"
    result, docker = _run_lab_copy(tmp_path, "up", "web", yq="exit 3\n", compose=compose)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Could not derive" in result.stderr
    assert any(line.endswith("up -d web") for line in docker), docker


@pytest.mark.parametrize("command", ["all", "profiles"])
def test_other_callers_say_why_when_no_profiles_can_be_derived(tmp_path, command):
    compose = "services:\n  web:\n    image: nginx:1.28.0\n"
    result, docker = _run_lab_copy(tmp_path, command, yq="exit 3\n", compose=compose)
    assert result.returncode == 1
    assert "Could not derive profiles" in result.stderr
    assert docker == []


def test_profile_only_word_is_refused_before_side_effects(tmp_path):
    result, docker, openssl = _run_up(tmp_path, "identity", stub_openssl=True)
    assert result.returncode == 2
    assert 'PROFILE_ARGS="--profile identity" ./lab.sh up' in result.stdout + result.stderr
    assert docker == []
    assert openssl == []


def test_several_profile_words_get_one_message(tmp_path):
    result, docker, openssl = _run_up(tmp_path, "kerberos", "saml", stub_openssl=True)
    assert result.returncode == 2
    out = result.stdout + result.stderr
    assert 'PROFILE_ARGS="--profile kerberos --profile saml" ./lab.sh up' in out
    assert out.count("PROFILE_ARGS=") == 1
    assert docker == [] and openssl == []


def test_core_is_not_a_profile(tmp_path):
    result, docker, openssl = _run_up(tmp_path, "core", stub_openssl=True)
    assert result.returncode == 2
    out = result.stdout + result.stderr
    assert "core" in out and "default" in out and "./lab.sh up" in out
    assert docker == [] and openssl == []


def test_service_name_passes_through(tmp_path):
    result, docker, _ = _run_up(tmp_path, "tls-modern")
    assert result.returncode == 0, result.stderr
    assert any("up -d tls-modern" in line for line in docker), docker


def test_word_that_is_profile_and_service_passes_through(tmp_path):
    result, docker, _ = _run_up(tmp_path, "postgres-tls")
    assert result.returncode == 0, result.stderr
    assert any("up -d postgres-tls" in line for line in docker), docker


def test_flags_and_flag_values_pass_through(tmp_path):
    result, docker, _ = _run_up(tmp_path, "--build", "--pull", "always")
    assert result.returncode == 0, result.stderr
    assert any("up -d --build --pull always" in line for line in docker), docker


def _services() -> dict:
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]


def test_env_has_no_active_profile_args():
    text = ENV_FILE.read_text(encoding="utf-8")
    assert not re.search(r"^\s*PROFILE_ARGS=", text, re.M)
    assert re.search(r"^\s*#.*PROFILE_ARGS=", text, re.M)


def test_core_services_match_readme_core_row():
    core = {n for n, s in _services().items() if not s.get("profiles")}
    assert len(core) == 10
    row = next(
        line for line in (LAB / "README.md").read_text(encoding="utf-8").splitlines()
        if line.startswith("| core |")
    )
    listed = {s.strip() for s in row.split("|")[2].split(",")}
    assert listed == core


def test_lab_sh_does_not_offer_profile_core():
    assert "--profile core" not in LAB_SH.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("shell", "expected"),
    [
        ({}, "compose -p chaoslab -f docker-compose.yml"),
        ({"PROJECT_NAME": "otherlab"}, "compose -p otherlab -f docker-compose.yml"),
        ({"COMPOSE_FILE": "other.yml"}, "compose -p chaoslab -f other.yml"),
        ({"PROJECT_NAME": ""}, "compose -p chaoslab -f docker-compose.yml"),
    ],
)
def test_shell_project_and_compose_file_beat_env_file(tmp_path, shell, expected):
    """281 review WR-07: `reset` deletes volumes, so it must act on the project asked for."""
    lab = copy_lab(tmp_path)
    (lab / ".env").write_text("PROJECT_NAME=chaoslab\nCOMPOSE_FILE=docker-compose.yml\n")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "docker.log"
    (bindir / "docker").write_text(f'#!/bin/sh\necho "$*" >> "{log}"\n')
    (bindir / "docker").chmod(0o755)
    env = {"PATH": f"{bindir}:/usr/bin:/bin", "HOME": str(tmp_path), **shell}
    result = run_fork_safe(
        ["/bin/bash", "-c", f"cd {shlex.quote(str(lab))} && exec ./lab.sh down"], env=env, timeout=60
    )
    assert result.returncode == 0, result.stdout + result.stderr
    calls = log.read_text().splitlines()
    assert calls and all(c.startswith(expected) for c in calls if c.startswith("compose")), calls
    assert any(c.startswith("compose") for c in calls), calls
