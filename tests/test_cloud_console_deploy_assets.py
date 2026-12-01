"""PKG-05 (D-07): cloud console deploy assets and deployment guide parity gate.

The cloud console is installed into a virtual environment that
``deploy/cloud-init.yaml`` creates, and the systemd unit starts the console
from that venv. Every expected command below is derived from
``deploy/cloud-init.yaml`` AT TEST RUN TIME (the venv directory is parsed out
of the ``python3 -m venv <dir>`` runcmd entry, and every runcmd entry that
mentions that directory is required in the guide) -- never hand-listed. See
CLAUDE.md's TOOL-04 lesson: a hand-derived list of sites is not a safeguard.

Two copies of the unit exist (the one embedded in cloud-init's
``write_files`` and ``deploy/systemd/quirk-console.service``), and the guide
(``docs/deployment-cloud-console.md``) shows the commands an operator runs on
the manual path. This file pins all three together.

Pure file parse (yaml.safe_load + configparser); no subprocess, no network.
A real VM boot is not CI-testable (244-RESEARCH A6); the structural proof is
that ExecStart's binary lives in the venv runcmd creates before the service
is enabled.
"""
import configparser
import re
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
CLOUD_INIT = REPO_ROOT / "deploy" / "cloud-init.yaml"
UNIT_FILE = REPO_ROOT / "deploy" / "systemd" / "quirk-console.service"
GUIDE = REPO_ROOT / "docs" / "deployment-cloud-console.md"
DEPLOY_DIR = REPO_ROOT / "deploy"

UNIT_PATH_ON_HOST = "/etc/systemd/system/quirk-console.service"
VENV_RE = re.compile(r"^python3 -m venv (\S+)$")
FLAG = "--break-system-packages"


def _cloud_init():
    return yaml.safe_load(CLOUD_INIT.read_text(encoding="utf-8"))


def _runcmd():
    """runcmd entries as strings (list entries are joined with spaces)."""
    out = []
    for entry in _cloud_init().get("runcmd") or []:
        if isinstance(entry, list):
            entry = " ".join(str(part) for part in entry)
        out.append(str(entry).strip())
    return out


def _venv_dir():
    """The venv directory cloud-init creates, parsed from runcmd."""
    for cmd in _runcmd():
        m = VENV_RE.match(cmd)
        if m:
            return m.group(1).rstrip("/")
    raise AssertionError(
        "deploy/cloud-init.yaml runcmd has no `python3 -m venv <dir>` entry; "
        "the console must be installed into a virtual environment (D-07)"
    )


def _exec_start(unit_text):
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    parser.optionxform = str
    parser.read_string(unit_text)
    return parser["Service"]["ExecStart"].strip()


def _embedded_unit_text():
    for entry in _cloud_init().get("write_files") or []:
        if entry.get("path") == UNIT_PATH_ON_HOST:
            return entry["content"]
    raise AssertionError(
        f"deploy/cloud-init.yaml write_files has no {UNIT_PATH_ON_HOST} entry"
    )


def _repo_unit_text():
    return UNIT_FILE.read_text(encoding="utf-8")


def _guide():
    return GUIDE.read_text(encoding="utf-8")


def _index_of(cmds, predicate, what):
    for i, cmd in enumerate(cmds):
        if predicate(cmd):
            return i
    raise AssertionError(f"deploy/cloud-init.yaml runcmd has no {what}")


def test_unit_copies_have_identical_exec_start():
    assert _exec_start(_embedded_unit_text()) == _exec_start(_repo_unit_text())


def test_exec_start_runs_from_the_venv_cloud_init_creates():
    venv = _venv_dir()
    for label, text in (
        ("cloud-init.yaml (embedded)", _embedded_unit_text()),
        ("quirk-console.service", _repo_unit_text()),
    ):
        exec_start = _exec_start(text)
        assert exec_start.startswith(f"{venv}/bin/quirk "), (
            f"{label}: ExecStart {exec_start!r} does not start from the "
            f"venv cloud-init creates ({venv})"
        )


def test_venv_created_and_installed_before_service_enabled():
    cmds = _runcmd()
    venv = _venv_dir()
    i_venv = _index_of(cmds, lambda c: VENV_RE.match(c), "venv creation")
    i_pip = _index_of(
        cmds,
        lambda c: c.startswith(f"{venv}/bin/pip install")
        and "quirk-scanner[all]" in c,
        f"`{venv}/bin/pip install` of quirk-scanner[all]",
    )
    i_enable = _index_of(
        cmds,
        lambda c: c == "systemctl enable --now quirk-console",
        "`systemctl enable --now quirk-console`",
    )
    assert i_venv < i_pip < i_enable, (i_venv, i_pip, i_enable)


def test_no_break_system_packages_anywhere():
    offenders = [
        str(p.relative_to(REPO_ROOT))
        for p in sorted(DEPLOY_DIR.rglob("*"))
        if p.is_file() and FLAG in p.read_text(encoding="utf-8", errors="replace")
    ]
    if FLAG in _guide():
        offenders.append(str(GUIDE.relative_to(REPO_ROOT)))
    assert not offenders, f"{FLAG} still present in: {offenders}"


def test_guide_shows_every_venv_command():
    venv = _venv_dir()
    guide = _guide()
    venv_cmds = [c for c in _runcmd() if venv in c]
    assert venv_cmds
    missing = [c for c in venv_cmds if c not in guide]
    assert not missing, f"guide does not show these cloud-init commands: {missing}"


def test_guide_unit_text_matches_unit_file():
    expected = _exec_start(_repo_unit_text())
    lines = [
        ln.strip()
        for ln in _guide().splitlines()
        if ln.strip().startswith("ExecStart=")
    ]
    assert lines, "guide shows no ExecStart= line for the systemd unit"
    for ln in lines:
        assert ln == f"ExecStart={expected}", ln


def test_quirk_symlink_for_operator_commands():
    venv = _venv_dir()
    link = f"ln -sf {venv}/bin/quirk /usr/local/bin/quirk"
    assert link in _runcmd(), f"cloud-init runcmd lacks `{link}`"
    assert link in _guide(), f"guide does not show `{link}`"


def test_guide_upgrade_command_uses_the_venv_pip():
    venv = _venv_dir()
    expected = f'sudo {venv}/bin/pip install -U "quirk-scanner[all]"'
    assert expected in _guide(), f"guide upgrade command is not `{expected}`"
