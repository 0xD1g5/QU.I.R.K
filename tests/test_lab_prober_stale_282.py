"""lab.sh warns when a locally built prober image is older than the scanner code (ORACLE-05, D-11).

Phase 282 decision D-11. A prober built from ``sensor.Dockerfile`` carries
QU.I.R.K.'s own scanner code, so an old image scans with old code and says
nothing. ``lab.sh`` warns for ``mh-prober`` (multihost) and, since Phase 282,
for ``dnssec-prober`` (dnssec). ``segnet-prober`` is left to Phase 283 (DIST-02).

These tests need no Docker daemon: ``docker`` is a stub that reports an image
creation date. The lab runs from a copy under ``tmp_path`` that is made a small
git repo with one commit touching ``quirk/``, because the warning reads
``git log`` from the script's own repository.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
import yaml

from tests.chaos_lab_state import copy_lab
from tests.cli_helpers import run_fork_safe

REPO = Path(__file__).resolve().parent.parent
LAB = REPO / "quantum-chaos-enterprise-lab"
COMPOSE = LAB / "docker-compose.yml"
LAB_SH = LAB / "lab.sh"

OLD = "2000-01-01T00:00:00.000000000Z"
FUTURE = "2100-01-01T00:00:00.000000000Z"
# Prober services built from sensor.Dockerfile that lab.sh deliberately does not check yet.
UNCHECKED_WITH_REASON = {"segnet-prober": "Phase 283 (DIST-02)"}


def _run_up(tmp_path: Path, profile_args: str, created: str, *args: str):
    lab = copy_lab(tmp_path)
    (lab / "scripts" / "gen_lab_certs.sh").write_text("exit 0\n")
    repo = tmp_path
    (repo / "quirk").mkdir()
    (repo / "quirk" / "x.py").write_text("x = 1\n")
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(git + ["init", "-q"], check=True, close_fds=False)
    subprocess.run(git + ["add", "quirk/x.py"], check=True, close_fds=False)
    subprocess.run(git + ["commit", "-q", "-m", "x"], check=True, close_fds=False)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    dlog = tmp_path / "docker.log"
    (bindir / "docker").write_text(
        "#!/bin/sh\n"
        f'echo "$*" >> "{dlog}"\n'
        'case "$1 $2" in "image inspect") echo "' + created + '";; esac\n'
        "exit 0\n"
    )
    (bindir / "openssl").write_text(
        "#!/bin/sh\n"
        'while [ $# -gt 0 ]; do case "$1" in -keyout|-out) : > "$2" ;; esac; shift; done\n'
    )
    for name in ("docker", "openssl"):
        (bindir / name).chmod(0o755)
    env = {
        "PATH": f"{bindir}:/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
        "HOME": str(tmp_path),
        "COMPOSE_FILE": str(lab / "docker-compose.yml"),
        "PROFILE_ARGS": profile_args,
    }
    return run_fork_safe([str(lab / "lab.sh"), "up", *args], env=env, timeout=120)


def _warned(result) -> set[str]:
    assert result.returncode == 0, result.stderr
    return set(re.findall(r"Image '([^']+)' was built BEFORE", result.stderr))


@pytest.mark.parametrize(
    ("profile_args", "created", "expected"),
    [
        ("--profile multihost", OLD, {"chaoslab-mh-prober"}),
        ("--profile dnssec", OLD, {"chaoslab-dnssec-prober"}),
        ("--profile multihost --profile dnssec", OLD, {"chaoslab-mh-prober", "chaoslab-dnssec-prober"}),
        ("--profile storage-s3", OLD, set()),
        ("--profile dnssec", FUTURE, set()),
        ("--profile multihost --profile dnssec", FUTURE, set()),
    ],
    ids=["multihost", "dnssec", "both", "neither", "dnssec-fresh", "both-fresh"],
)
def test_warning_names_each_stale_prober(tmp_path, profile_args, created, expected):
    assert _warned(_run_up(tmp_path, profile_args, created)) == expected


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        (["dnssec-prober"], {"chaoslab-dnssec-prober"}),
        (["mh-prober"], {"chaoslab-mh-prober"}),
        (["bind9-dnssec", "dnssec-prober"], {"chaoslab-dnssec-prober"}),
        (["dnssec-parent"], set()),
        ([], set()),
    ],
    ids=["dnssec-prober", "mh-prober", "two-words", "other-service", "no-word"],
)
def test_warning_fires_when_the_prober_is_started_by_name(tmp_path, words, expected):
    """282 review IN-03: a service name enables its own profile, so PROFILE_ARGS can be empty."""
    result = _run_up(tmp_path, "", OLD, *words)
    assert _warned(result) == expected
    if expected:  # the printed rebuild command must reach the same services
        assert f'PROFILE_ARGS="" ./lab.sh up --build {" ".join(words)}\n' in result.stderr


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        (["mh-dovecot"], set()),
        (["mh-dovecot", "mh-prober"], {"chaoslab-mh-prober"}),
        (["--timeout", "10"], {"chaoslab-mh-prober"}),
    ],
    ids=["other-service", "with-prober", "flag-value"],
)
def test_naming_only_other_services_skips_the_warning(tmp_path, words, expected):
    """282 review WR-08: that `up` does not start the prober, and its --build would not rebuild it."""
    assert _warned(_run_up(tmp_path, "--profile multihost", OLD, *words)) == expected


def test_up_build_skips_the_warning(tmp_path):
    result = _run_up(tmp_path, "--profile dnssec --profile multihost", OLD, "--build")
    assert _warned(result) == set()


def _pairs() -> list[tuple[str, str]]:
    text = LAB_SH.read_text(encoding="utf-8")
    m = re.search(r"^_PROBER_STALE_CHECKS=\(([^)]*)\)", text, re.M)
    assert m, "lab.sh has no _PROBER_STALE_CHECKS array"
    pairs = [tuple(w.strip('"').split(":")) for w in m.group(1).split()]
    assert pairs
    return pairs  # type: ignore[return-value]


def test_every_checked_pair_exists_in_compose():
    services = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]
    for profile, service in _pairs():
        assert service in services, service
        assert profile in services[service].get("profiles", []), (profile, service)
        assert services[service]["build"]["dockerfile"].endswith("sensor.Dockerfile"), service


def test_every_sensor_built_service_is_checked_or_excused():
    services = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]
    built = {
        name
        for name, svc in services.items()
        if isinstance(svc.get("build"), dict)
        and str(svc["build"].get("dockerfile", "")).endswith("sensor.Dockerfile")
    }
    checked = {service for _profile, service in _pairs()}
    assert built == checked | set(UNCHECKED_WITH_REASON), built ^ (checked | set(UNCHECKED_WITH_REASON))
    text = LAB_SH.read_text(encoding="utf-8")
    for service in UNCHECKED_WITH_REASON:
        assert service in text and "Phase 283" in text


def test_usage_does_not_say_build_only_affects_one_prober():
    text = LAB_SH.read_text(encoding="utf-8")
    assert "only affects the prober" not in text
    assert "dnssec-prober" in text
