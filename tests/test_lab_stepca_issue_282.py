"""phaseC_stepca_issue.sh honours --project and leaves no _tmp (D-17, Phase 282).

A stub ``docker`` stands in for the daemon. It hands the script a throwaway CA
built in the test (never committed), records every call, and can fail midway.
"""
from __future__ import annotations

import datetime
import os
import shutil
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from tests.cli_helpers import run_fork_safe

_LAB = Path(__file__).resolve().parent.parent / "quantum-chaos-enterprise-lab"
_SCRIPT = _LAB / "scripts" / "phaseC_stepca_issue.sh"


def _pem_key(key) -> bytes:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


def _write_ca(dest: Path) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test step ca")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    dest.mkdir()
    (dest / "root_ca.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (dest / "intermediate_ca.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (dest / "intermediate_ca_key").write_bytes(_pem_key(key))
    (dest / "password").write_text("unused\n")


def _stub_docker(bindir: Path, ca: Path, log: Path, *, fail_on: str | None) -> None:
    fail = f'case "$*" in *{fail_on}*) echo stub-failure >&2; exit 1;; esac' if fail_on else ""
    script = f"""#!/bin/sh
echo "$*" >> "{log}"
case "$1" in
  ps) echo "$STUB_RUNNING"; exit 0;;
  exec)
    {fail}
    case "$*" in
      *root_ca.crt*) cat "{ca}/root_ca.crt";;
      *intermediate_ca.crt*) cat "{ca}/intermediate_ca.crt";;
      *intermediate_ca_key*) cat "{ca}/intermediate_ca_key";;
      *password*) cat "{ca}/password";;
    esac;;
esac
exit 0
"""
    path = bindir / "docker"
    path.write_text(script)
    path.chmod(0o755)


def _run(
    tmp_path: Path,
    *args: str,
    running: str,
    fail_on: str | None = None,
    existing: dict[str, bytes] | None = None,
    stub_dir: str | None = None,
    fail_mv: str | None = None,
):
    lab = tmp_path / "lab"
    (lab / "scripts").mkdir(parents=True)
    if existing or stub_dir:
        (lab / "certs" / "stepca").mkdir(parents=True)
    for name, data in (existing or {}).items():
        (lab / "certs" / "stepca" / name).write_bytes(data)
    if stub_dir:
        (lab / "certs" / "stepca" / stub_dir).unlink(missing_ok=True)
        (lab / "certs" / "stepca" / stub_dir).mkdir()
    shutil.copy2(_SCRIPT, lab / "scripts" / "phaseC_stepca_issue.sh")
    ca = tmp_path / "ca"
    _write_ca(ca)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "docker.log"
    _stub_docker(bindir, ca, log, fail_on=fail_on)
    if fail_mv:
        (bindir / "mv").write_text(
            f'#!/bin/sh\ncase "$*" in *{fail_mv}*) echo stub-mv-failure >&2; exit 1;; esac\n'
            'exec /bin/mv "$@"\n'
        )
        (bindir / "mv").chmod(0o755)
    env = {
        "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "STUB_RUNNING": running,
    }
    argv = [
        "/bin/bash",
        "-c",
        f'cd "{lab}" && exec ./scripts/phaseC_stepca_issue.sh "$@"',
        "x",
        *args,
    ]
    result = run_fork_safe(argv, env=env, timeout=120)
    calls = log.read_text().splitlines() if log.exists() else []
    return lab, result, calls


def test_project_flag_sets_the_container_name(tmp_path):
    lab, result, calls = _run(
        tmp_path, "--project", "foo", "--recreate", "0", running="foo-step-ca-1"
    )
    assert result.returncode == 0, result.stdout + result.stderr
    exec_calls = [c for c in calls if c.startswith("exec ")]
    assert exec_calls and all(" foo-step-ca-1 " in f" {c} " for c in exec_calls), calls
    assert not any("chaoslab-step-ca-1" in c for c in calls), calls


def test_default_project_keeps_the_chaoslab_container_name(tmp_path):
    lab, result, calls = _run(tmp_path, "--recreate", "0", running="chaoslab-step-ca-1")
    assert result.returncode == 0, result.stdout + result.stderr
    assert any("chaoslab-step-ca-1" in c for c in calls if c.startswith("exec ")), calls


def test_successful_run_leaves_no_tmp_directory(tmp_path):
    lab, result, _ = _run(tmp_path, "--recreate", "0", running="chaoslab-step-ca-1")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (lab / "certs" / "stepca" / "mtls-stepca.crt").is_file()
    assert not (lab / "certs" / "stepca" / "_tmp").exists()


def test_failed_run_leaves_no_tmp_directory(tmp_path):
    lab, result, _ = _run(
        tmp_path,
        "--recreate",
        "0",
        running="chaoslab-step-ca-1",
        fail_on="intermediate_ca_key",
    )
    assert result.returncode != 0
    assert not (lab / "certs" / "stepca" / "_tmp").exists()


def test_gateway_restart_needs_only_the_pki_profile(tmp_path):
    lab, result, calls = _run(tmp_path, running="chaoslab-step-ca-1")
    compose = [c for c in calls if c.startswith("compose ")]
    assert compose, calls
    assert all("--profile identity" not in c for c in compose), compose
    assert all("--profile pki" in c for c in compose), compose


# --- 282 review WR-02: the set is replaced whole or not at all -------------------

SET = (
    "root_ca.crt",
    "intermediate_ca.crt",
    "ca-bundle.crt",
    "client1.crt",
    "client1.key",
    "client1-chain.crt",
    "mtls-stepca.crt",
    "mtls-stepca-fullchain.crt",
    "mtls-stepca.key",
)
OLD_SET = {name: f"old {name}\n".encode() for name in SET}


def _read_set(lab: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in (lab / "certs" / "stepca").iterdir() if p.is_file()}


@pytest.mark.parametrize(
    "fail_on", ["root_ca.crt", "intermediate_ca.crt", "intermediate_ca_key", "password"]
)
def test_failed_run_leaves_the_existing_set_byte_identical(tmp_path, fail_on):
    lab, result, _ = _run(
        tmp_path, "--recreate", "0", running="chaoslab-step-ca-1", fail_on=fail_on, existing=OLD_SET
    )
    assert result.returncode != 0
    assert _read_set(lab) == OLD_SET
    assert not (lab / "certs" / "stepca" / "_tmp").exists()


def test_ca_that_does_not_sign_the_leaf_changes_nothing(tmp_path, monkeypatch):
    """The root handed over is unrelated to the issuing CA, so the new leaf does not chain."""
    real = _write_ca

    def _mixed(dest: Path) -> None:
        real(dest)
        real(dest.with_name("ca-other"))
        shutil.copy2(dest.with_name("ca-other") / "root_ca.crt", dest / "root_ca.crt")

    monkeypatch.setitem(globals(), "_write_ca", _mixed)
    lab, result, _ = _run(
        tmp_path, "--recreate", "0", running="chaoslab-step-ca-1", existing=OLD_SET
    )
    assert result.returncode != 0
    assert "does not verify" in result.stderr
    assert _read_set(lab) == OLD_SET
    assert not (lab / "certs" / "stepca" / "_tmp").exists()


def test_directory_at_a_destination_changes_nothing(tmp_path):
    lab, result, _ = _run(
        tmp_path,
        "--recreate",
        "0",
        running="chaoslab-step-ca-1",
        existing=OLD_SET,
        stub_dir="client1.crt",
    )
    assert result.returncode != 0
    assert "is a directory" in result.stderr
    assert _read_set(lab) == {k: v for k, v in OLD_SET.items() if k != "client1.crt"}


def test_successful_run_replaces_every_file(tmp_path):
    lab, result, _ = _run(
        tmp_path, "--recreate", "0", running="chaoslab-step-ca-1", existing=OLD_SET
    )
    assert result.returncode == 0, result.stdout + result.stderr
    got = _read_set(lab)
    assert set(got) == set(SET)
    assert [n for n in SET if got[n] == OLD_SET[n]] == []
    modes = {n: (lab / "certs" / "stepca" / n).stat().st_mode & 0o777 for n in SET}
    assert set(modes.values()) == {0o644}, modes  # as gen_lab_certs.sh writes them


def test_interrupted_move_leaves_no_key_so_the_set_is_not_taken_for_whole(tmp_path):
    """mtls-stepca.key is the "set exists" marker of gen_lab_certs.sh and moves last."""
    lab, result, _ = _run(
        tmp_path,
        "--recreate",
        "0",
        running="chaoslab-step-ca-1",
        existing=OLD_SET,
        fail_mv="client1.crt",
    )
    assert result.returncode != 0
    assert not (lab / "certs" / "stepca" / "mtls-stepca.key").exists()
    assert not (lab / "certs" / "stepca" / "_tmp").exists()


@pytest.mark.parametrize(
    "name",
    ["intermediate_ca_key", "intermediate_ca_key_plain", "password", "server.key", "set/client1.key"],
)
def test_leftover_temp_secrets_are_gitignored(name):
    """282 review IN-02: a SIGKILL skips the cleanup trap and leaves the plain CA key behind."""
    repo = _LAB.parent
    path = f"quantum-chaos-enterprise-lab/certs/stepca/_tmp/{name}"
    check = run_fork_safe([shutil.which("git"), "-C", str(repo), "check-ignore", "--no-index", "-q", path])
    assert check.returncode == 0, path
