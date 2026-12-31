"""The kerberos profile's host ports and healthchecks (LAB-11).

Ledger 261023-chaos-lab-kerberos-profile-healthcheck-and-port-88; Phase 281
decisions D-03, D-04, D-05.

macOS runs its own KDC on ``*:88``, so ``samba-dc`` could not publish ``88:88``
there. ``samba-dc`` now publishes ``${KDC_HOST_PORT:-88}:88`` and
``${KDC_LDAP_HOST_PORT:-389}:389``; ``lab.sh`` exports ``KDC_HOST_PORT=10088``
on Darwin only when the operator has not set it. The samba image has no
``smbclient`` and its ``/bin/sh`` is dash (no ``/dev/tcp``), so the health probe
is an exec-form ``bash`` TCP connect. These tests need no Docker daemon: the
lab.sh behaviour is observed through stub ``uname`` and ``docker`` scripts.
"""
from __future__ import annotations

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

HEALTH_TEST = ["CMD", "bash", "-c", "echo > /dev/tcp/127.0.0.1/88"]


def _services() -> dict:
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]


def test_samba_dc_ports_are_parameterised():
    ports = [str(p) for p in _services()["samba-dc"]["ports"]]
    assert ports == ["${KDC_HOST_PORT:-88}:88", "${KDC_LDAP_HOST_PORT:-389}:389"]


def test_kdc_healthchecks_use_a_command_the_image_has():
    services = _services()
    for name in ("samba-dc", "mh-kdc"):
        assert services[name]["healthcheck"]["test"] == HEALTH_TEST, name


def test_no_service_healthcheck_uses_smbclient():
    for name, svc in _services().items():
        test = (svc.get("healthcheck") or {}).get("test")
        assert "smbclient" not in str(test), name


def test_lab_sh_usage_documents_both_variables():
    text = LAB_SH.read_text(encoding="utf-8")
    assert "KDC_HOST_PORT" in text
    assert "KDC_LDAP_HOST_PORT" in text


def test_lab_sh_no_longer_cites_the_stale_backlog_id():
    assert "see BACK-89" not in LAB_SH.read_text(encoding="utf-8")


def _observed_kdc_port(
    tmp_path: Path,
    uname: str,
    operator_value: str | None,
    *,
    env_file: str | None = None,
    var: str = "KDC_HOST_PORT",
) -> str:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "docker.log"
    (bindir / "uname").write_text(f"#!/bin/sh\necho {uname}\n")
    (bindir / "docker").write_text(
        "#!/bin/sh\n"
        f'echo "{var}=${{{var}:-<unset>}}" >> "{log}"\n'
    )
    for stub in ("uname", "docker"):
        (bindir / stub).chmod(0o755)
    env = {
        "PATH": f"{bindir}:/usr/bin:/bin",
        "HOME": str(tmp_path),
        "COMPOSE_FILE": str(COMPOSE),
    }
    if operator_value is not None:
        env[var] = operator_value
    argv = [str(LAB_SH), "status"]
    if env_file is not None:
        # lab.sh reads .env from its working directory; run_fork_safe takes no cwd.
        (tmp_path / ".env").write_text(env_file, encoding="utf-8")
        argv = [
            "/bin/bash",
            "-c",
            f"cd {shlex.quote(str(tmp_path))} && exec {shlex.quote(str(LAB_SH))} status",
        ]
    result = run_fork_safe(argv, env=env)
    assert result.returncode == 0, result.stderr
    lines = log.read_text().splitlines()
    assert lines, "stub docker was never invoked"
    return lines[0]


def test_darwin_defaults_kdc_host_port_to_10088(tmp_path):
    assert _observed_kdc_port(tmp_path, "Darwin", None) == "KDC_HOST_PORT=10088"


def test_linux_leaves_kdc_host_port_unset(tmp_path):
    assert _observed_kdc_port(tmp_path, "Linux", None) == "KDC_HOST_PORT=<unset>"


def test_darwin_operator_value_wins(tmp_path):
    assert _observed_kdc_port(tmp_path, "Darwin", "12088") == "KDC_HOST_PORT=12088"


# 281 review WR-01: the shell beats .env for both KDC variables.


@pytest.mark.parametrize("uname", ["Darwin", "Linux"])
@pytest.mark.parametrize("var", ["KDC_HOST_PORT", "KDC_LDAP_HOST_PORT"])
def test_shell_value_beats_env_file(tmp_path, uname, var):
    got = _observed_kdc_port(tmp_path, uname, "12088", env_file=f"{var}=20088\n", var=var)
    assert got == f"{var}=12088"


@pytest.mark.parametrize("uname", ["Darwin", "Linux"])
@pytest.mark.parametrize("var", ["KDC_HOST_PORT", "KDC_LDAP_HOST_PORT"])
def test_env_file_value_is_used_when_the_shell_sets_none(tmp_path, uname, var):
    got = _observed_kdc_port(tmp_path, uname, None, env_file=f"{var}=20088\n", var=var)
    assert got == f"{var}=20088"


@pytest.mark.parametrize(
    ("uname", "var", "expected"),
    [
        ("Darwin", "KDC_HOST_PORT", "10088"),
        ("Linux", "KDC_HOST_PORT", "<unset>"),  # compose's :-88 default applies
        ("Darwin", "KDC_LDAP_HOST_PORT", "<unset>"),
        ("Linux", "KDC_LDAP_HOST_PORT", "<unset>"),
    ],
)
def test_empty_shell_value_falls_to_the_default(tmp_path, uname, var, expected):
    got = _observed_kdc_port(tmp_path, uname, "", env_file=f"{var}=20088\n", var=var)
    assert got == f"{var}={expected}"


# 281 review IN-02: D-05 says lab.sh prints a line whenever it remaps the KDC port.


@pytest.fixture(scope="module")
def lab(tmp_path_factory) -> Path:
    """One lab copy for the module, so only the first run generates certificates."""
    return copy_lab(tmp_path_factory.mktemp("kdc-notice"))


@pytest.mark.parametrize(
    ("uname", "profile_args", "args", "expected"),
    [
        ("Darwin", "--profile kerberos", ["up"], True),
        ("Darwin", "--profile kerberos", ["reset"], True),
        ("Darwin", "", ["up", "samba-dc"], True),
        ("Darwin", "", ["up", "--build", "samba-dc", "tls-modern"], True),
        ("Darwin", "", ["up", "tls-modern"], False),
        ("Darwin", "", ["reset"], False),
        ("Linux", "--profile kerberos", ["reset"], False),
        ("Linux", "", ["up", "samba-dc"], False),
    ],
)
def test_remap_notice_is_printed_when_the_kdc_starts(
    lab, tmp_path, uname, profile_args, args, expected
):
    for name, body in {"uname": f"echo {uname}", "docker": "exit 0"}.items():
        (tmp_path / name).write_text(f"#!/bin/sh\n{body}\n")
        (tmp_path / name).chmod(0o755)
    env = {
        "PATH": f"{tmp_path}:/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
        "HOME": str(tmp_path),
        "COMPOSE_FILE": str(lab / "docker-compose.yml"),
        "PROFILE_ARGS": profile_args,
    }
    result = run_fork_safe([str(lab / "lab.sh"), *args], env=env, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("published on host port 10088") == int(expected)
