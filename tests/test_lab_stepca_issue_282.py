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


def _run(tmp_path: Path, *args: str, running: str, fail_on: str | None = None):
    lab = tmp_path / "lab"
    (lab / "scripts").mkdir(parents=True)
    shutil.copy2(_SCRIPT, lab / "scripts" / "phaseC_stepca_issue.sh")
    ca = tmp_path / "ca"
    _write_ca(ca)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "docker.log"
    _stub_docker(bindir, ca, log, fail_on=fail_on)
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
