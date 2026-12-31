"""Opt-in host ports for hwcompat-http and the email profile (ORACLE-05, Phase 282 D-08).

QUIRK probes fixed ports (HTTP management on 80, mail on 25/465/587/143/993/110/995), so
the lab's high default ports can never produce the findings the oracle lists. Eight
variables move those services onto the probed ports without changing any default. Like
``KDC_HOST_PORT``, a value from the shell beats ``.env``, even an empty one. These tests
need no Docker daemon: lab.sh is observed through stub ``uname`` and ``docker`` scripts.
"""
from __future__ import annotations

import re
import shlex
from pathlib import Path

import pytest
import yaml

from tests.cli_helpers import run_fork_safe

REPO = Path(__file__).resolve().parent.parent
LAB = REPO / "quantum-chaos-enterprise-lab"
COMPOSE = LAB / "docker-compose.yml"
LAB_SH = LAB / "lab.sh"
GUIDE = REPO / "docs" / "chaos-lab.md"

# variable -> (service, default host port, container port)
VARS = {
    "HWCOMPAT_HTTP_HOST_PORT": ("hwcompat-http", "20222", "80"),
    "EMAIL_SMTP_HOST_PORT": ("postfix-email", "30025", "25"),
    "EMAIL_SMTPS_HOST_PORT": ("postfix-email", "30465", "465"),
    "EMAIL_SUBMISSION_HOST_PORT": ("postfix-email", "30587", "587"),
    "EMAIL_IMAP_HOST_PORT": ("dovecot-email", "30143", "143"),
    "EMAIL_IMAPS_HOST_PORT": ("dovecot-email", "30993", "993"),
    "EMAIL_POP3_HOST_PORT": ("dovecot-email", "30110", "110"),
    "EMAIL_POP3S_HOST_PORT": ("dovecot-email", "30995", "995"),
}


def _services() -> dict:
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]


@pytest.mark.parametrize("var", sorted(VARS))
def test_compose_port_is_parameterised(var):
    service, default, container = VARS[var]
    ports = [str(p) for p in _services()[service]["ports"]]
    assert f"${{{var}:-{default}}}:{container}" in ports


def test_defaults_resolve_to_todays_published_ports():
    default_re = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*:-([^}]*)\}")
    services = _services()
    published = {
        name: sorted(default_re.sub(r"\1", str(p)) for p in services[name]["ports"])
        for name in ("hwcompat-http", "postfix-email", "dovecot-email")
    }
    assert published == {
        "hwcompat-http": ["20222:80"],
        "postfix-email": ["30025:25", "30465:465", "30587:587"],
        "dovecot-email": ["30110:110", "30143:143", "30993:993", "30995:995"],
    }


def _observed(
    tmp_path: Path, var: str, shell_value: str | None, env_file: str | None = None
) -> str:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "docker.log"
    (bindir / "uname").write_text("#!/bin/sh\necho Linux\n")
    (bindir / "docker").write_text(
        "#!/bin/sh\n" f'echo "{var}=${{{var}-<unset>}}" >> "{log}"\n'
    )
    for stub in ("uname", "docker"):
        (bindir / stub).chmod(0o755)
    env = {
        "PATH": f"{bindir}:/usr/bin:/bin",
        "HOME": str(tmp_path),
        "COMPOSE_FILE": str(COMPOSE),
    }
    if shell_value is not None:
        env[var] = shell_value
    argv = [str(LAB_SH), "status"]
    if env_file is not None:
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


@pytest.mark.parametrize("var", sorted(VARS))
def test_shell_value_reaches_docker(tmp_path, var):
    assert _observed(tmp_path, var, "127.0.0.1:12345") == f"{var}=127.0.0.1:12345"


@pytest.mark.parametrize("var", sorted(VARS))
def test_shell_value_beats_env_file(tmp_path, var):
    got = _observed(tmp_path, var, "12345", env_file=f"{var}=54321\n")
    assert got == f"{var}=12345"


@pytest.mark.parametrize("var", sorted(VARS))
def test_empty_shell_value_beats_env_file_and_stays_empty(tmp_path, var):
    got = _observed(tmp_path, var, "", env_file=f"{var}=54321\n")
    assert got == f"{var}="


@pytest.mark.parametrize("var", sorted(VARS))
def test_env_file_value_is_used_when_the_shell_sets_none(tmp_path, var):
    got = _observed(tmp_path, var, None, env_file=f"{var}=54321\n")
    assert got == f"{var}=54321"


def test_usage_names_all_eight_variables_and_the_loopback_form(tmp_path):
    result = run_fork_safe([str(LAB_SH), "help"], env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)})
    assert result.returncode == 0, result.stderr
    for var in VARS:
        assert var in result.stdout, var
    assert "HWCOMPAT_HTTP_HOST_PORT=127.0.0.1:80" in result.stdout


# The documented scans (guide sections 3.22 and 3.18) must name the ports QUIRK probes.


def _section(heading_prefix: str) -> str:
    text = GUIDE.read_text(encoding="utf-8")
    start = text.index(heading_prefix)
    end = text.find("\n### ", start + 1)
    return text[start:end if end != -1 else len(text)]


def _config_block(section: str, anchor: str) -> str:
    match = re.search(r"```yaml\n# " + re.escape(anchor) + r"\n(.*?)```", section, re.DOTALL)
    assert match, f"section has no `# {anchor}` yaml block"
    return match.group(1)


def test_hwcompat_guide_config_lists_port_80_and_the_ssh_port(tmp_path):
    from quirk.config import load_config

    section = _section("### 3.22 hwcompat Profile")
    block = _config_block(section, "config-hwcompat-http.yaml")
    path = tmp_path / "c.yaml"
    path.write_text(block, encoding="utf-8")
    cfg = load_config(str(path))
    assert 80 in cfg.scan.ports_tls and 20221 in cfg.scan.ports_tls
    command = re.search(r"```bash\n(quirk --config config-hwcompat-http\.yaml[^\n]*)\n```", section)
    assert command, "section 3.22 has no documented HPE scan command"
    assert "enable-snmp" not in command.group(1)
    assert "HWCOMPAT_HTTP_HOST_PORT=127.0.0.1:80" in section


def test_email_guide_config_lists_993_and_enables_email(tmp_path):
    from quirk.config import load_config

    section = _section("### 3.18 email Profile")
    path = tmp_path / "c.yaml"
    path.write_text(_config_block(section, "config-email.yaml"), encoding="utf-8")
    cfg = load_config(str(path))
    assert 993 in cfg.scan.ports_tls
    assert cfg.connectors.enable_email is True
    for var in VARS:
        if var.startswith("EMAIL_"):
            assert f"{var}=127.0.0.1:" in section, var
