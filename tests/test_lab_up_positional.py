"""``lab.sh up`` refuses profile-only positional words; plain ``up`` is the core (LAB-12, LAB-13).

Ledger rows 261206-uat-lab-sh-up-positional-profile-is-a-service-name and
261110-lab-env-makes-plain-up-start-35-services; Phase 281 decisions D-08 to D-12.

``docker compose up -d identity`` treats ``identity`` as a SERVICE name, so a
profile word on the command line fails after side effects (cert generation).
``lab.sh up`` now refuses a word that is a compose profile and not a service
(exit 2, before any cert work), says ``core`` is the default, and still passes
service names and flag values through. The tracked ``.env`` no longer sets
``PROFILE_ARGS``, so plain ``up`` starts exactly the profile-less services.
These tests need no Docker daemon: ``docker`` and ``openssl`` are stubs.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from tests.cli_helpers import run_fork_safe

REPO = Path(__file__).resolve().parent.parent
LAB = REPO / "quantum-chaos-enterprise-lab"
COMPOSE = LAB / "docker-compose.yml"
LAB_SH = LAB / "lab.sh"
ENV_FILE = LAB / ".env"


def _run_up(tmp_path: Path, *args: str, stub_openssl: bool = False):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    dlog = tmp_path / "docker.log"
    olog = tmp_path / "openssl.log"
    (bindir / "docker").write_text(f'#!/bin/sh\necho "$*" >> "{dlog}"\nexit 0\n')
    (bindir / "openssl").write_text(f'#!/bin/sh\necho "$*" >> "{olog}"\nexit 0\n')
    if not stub_openssl:
        # Pass-through cases run the real, idempotent cert generation.
        (bindir / "openssl").unlink()
    for stub in ("docker", "openssl"):
        if (bindir / stub).exists():
            (bindir / stub).chmod(0o755)
    env = {
        "PATH": f"{bindir}:/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
        "HOME": str(tmp_path),
        "COMPOSE_FILE": str(COMPOSE),
    }
    result = run_fork_safe([str(LAB_SH), "up", *args], env=env)
    docker = dlog.read_text().splitlines() if dlog.exists() else []
    openssl = olog.read_text().splitlines() if olog.exists() else []
    return result, docker, openssl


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
