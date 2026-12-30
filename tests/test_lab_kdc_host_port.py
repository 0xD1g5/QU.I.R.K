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

import os
from pathlib import Path

import yaml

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


def _observed_kdc_port(tmp_path: Path, uname: str, operator_value: str | None) -> str:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "docker.log"
    (bindir / "uname").write_text(f"#!/bin/sh\necho {uname}\n")
    (bindir / "docker").write_text(
        "#!/bin/sh\n"
        f'echo "KDC_HOST_PORT=${{KDC_HOST_PORT:-<unset>}}" >> "{log}"\n'
    )
    for stub in ("uname", "docker"):
        (bindir / stub).chmod(0o755)
    env = {
        "PATH": f"{bindir}:/usr/bin:/bin",
        "HOME": str(tmp_path),
        "COMPOSE_FILE": str(COMPOSE),
    }
    if operator_value is not None:
        env["KDC_HOST_PORT"] = operator_value
    result = run_fork_safe([str(LAB_SH), "status"], env=env)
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
