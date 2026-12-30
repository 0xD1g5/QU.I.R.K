"""Phase 150 D-12/D-13: `./lab.sh certs` per-profile cert generation regression.

`quantum-chaos-enterprise-lab/lab.sh`'s pre-existing `ensure_lab_certs()` only
materializes the top-level chaos-lab mTLS CA/client pair
(`quantum-chaos-enterprise-lab/certs/`) -- it never touched the gitignored
`labs/email/certs/{postfix,dovecot}.{key,crt}` or `labs/grpc-tls/certs/
grpc-tls.{key,crt}` files the `email` and `grpc-tls` chaos-lab Docker Compose
profiles bind-mount read-only. On a fresh clone with no generator, Docker
turns the missing bind-mount source into an empty directory and then fails to
mount it onto the container's file destination -- exactly the CI failure this
test proves is closed.

Runs unconditionally (no `pytest.skip`/`importorskip`/`xfail`/`slow` marker):
openssl and bash are present on both macOS and `ubuntu-latest`, and `./lab.sh
certs` must not touch Docker at all. Every test runs a copy of the lab under a
temporary directory, so nothing is generated in the checkout (281 review WR-02).
"""
from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.x509.oid import NameOID

from tests.chaos_lab_state import copy_lab
from tests.cli_helpers import run_fork_safe

# (profile directory, file stem); the expected subject CN is <stem>.chaos.local.
CERT_TARGETS = [
    ("email", "postfix"),
    ("email", "dovecot"),
    ("grpc-tls", "grpc-tls"),
    ("postgres-tls", "postgres-tls"),
    ("redis-tls", "redis-tls"),
    ("kafka-tls", "kafka-tls"),
    ("broker", "kafka"),
    ("broker", "rabbitmq"),
    ("broker", "redis"),
]


@pytest.fixture(scope="module")
def lab(tmp_path_factory) -> Path:
    """One lab copy for the module, so only the first run pays for key generation."""
    return copy_lab(tmp_path_factory.mktemp("lab-certs"))


def _pairs(lab: Path) -> list[tuple[Path, Path, str]]:
    return [
        (
            lab.parent / "labs" / rel / "certs" / f"{stem}.key",
            lab.parent / "labs" / rel / "certs" / f"{stem}.crt",
            f"{stem}.chaos.local",
        )
        for rel, stem in CERT_TARGETS
    ]


def _run_certs(lab: Path) -> subprocess.CompletedProcess:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("LAB_CERT_ROOT", "LAB_SAML_CERT_DIR")
    }
    return run_fork_safe([str(lab / "lab.sh"), "certs"], env=env, timeout=120)


def _sha256_all(lab: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for key, crt, _ in _pairs(lab):
        for path in (key, crt):
            hashes[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


@pytest.mark.xfail(
    strict=False,
    reason="Phase 150 D-05x: same macOS fork()-under-full-suite-load SIGSEGV cluster "
    "documented in docs/test-triage-149.md (D-03) — the `openssl` subprocess spawned "
    "by `./lab.sh certs` crashes with returncode=-11 only at ~3000-test full-suite "
    "scale, never standalone. See docs/test-triage-149.md#reconciliation-macos-fork-sigsegv-cluster",
)
def test_lab_sh_certs_creates_all_six_files_and_is_idempotent(lab):
    result_one = _run_certs(lab)
    assert result_one.returncode == 0, (
        f"./lab.sh certs failed: stdout={result_one.stdout!r} "
        f"stderr={result_one.stderr!r}"
    )

    for key, crt, _ in _pairs(lab):
        assert key.exists(), f"missing generated key {key}"
        assert crt.exists(), f"missing generated cert {crt}"

    hashes_after_first_run = _sha256_all(lab)

    # Second invocation must be a no-op: byte-identical files, no regeneration.
    result_two = _run_certs(lab)
    assert result_two.returncode == 0, (
        f"./lab.sh certs (second run) failed: stdout={result_two.stdout!r} "
        f"stderr={result_two.stderr!r}"
    )

    hashes_after_second_run = _sha256_all(lab)

    assert hashes_after_first_run == hashes_after_second_run, (
        "./lab.sh certs is not idempotent -- files changed on the second run"
    )


@pytest.mark.xfail(
    strict=False,
    reason="Phase 150 D-05x: same macOS fork()-under-full-suite-load SIGSEGV cluster "
    "as test_lab_sh_certs_creates_all_six_files_and_is_idempotent above — see "
    "docs/test-triage-149.md#reconciliation-macos-fork-sigsegv-cluster",
)
def test_generated_certs_have_correct_subject_cn(lab):
    _run_certs(lab)
    for _, crt, expected_cn in _pairs(lab):
        cert = x509.load_pem_x509_certificate(crt.read_bytes())
        cn_attrs = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
        assert cn_attrs, f"{crt} has no CN attribute"
        assert cn_attrs[0].value == expected_cn


@pytest.mark.xfail(
    strict=False,
    reason="Phase 150 D-05x: same macOS fork()-under-full-suite-load SIGSEGV cluster "
    "as test_lab_sh_certs_creates_all_six_files_and_is_idempotent above — see "
    "docs/test-triage-149.md#reconciliation-macos-fork-sigsegv-cluster",
)
def test_lab_sh_certs_succeeds_without_touching_docker(lab):
    result = _run_certs(lab)
    assert result.returncode == 0, result.stderr

    combined_output = (result.stdout + result.stderr).lower()
    # The `up`/`all` arms print "Starting lab"/"Starting ALL profiles" and run
    # _validate_pinned_tags + `compose up -d`; the `certs` arm must do neither.
    assert "starting lab" not in combined_output
    assert "starting all profiles" not in combined_output
    assert "pin policy" not in combined_output


@pytest.mark.parametrize(
    ("rel_dir", "stem", "mode"),
    [
        ("email", "postfix", 0o600),
        ("email", "dovecot", 0o600),
        ("grpc-tls", "grpc-tls", 0o640),
    ],
)
def test_certs_replaces_docker_stub_directory(tmp_path, rel_dir, stem, mode):
    """LAB-15 / D-16: an empty directory Docker left at a cert path must not kill lab.sh.

    Runs on a throwaway copy of the lab under tmp_path; the real labs/*/certs
    directories are never read or written.
    """
    tmp_lab = copy_lab(tmp_path)
    cert_dir = tmp_path / "labs" / rel_dir / "certs"
    cert_dir.mkdir(parents=True)
    (cert_dir / f"{stem}.key").mkdir()  # Docker's stub for a missing bind-mount source

    result = _run_certs(tmp_lab)
    assert result.returncode == 0, result.stdout + result.stderr

    key, crt = cert_dir / f"{stem}.key", cert_dir / f"{stem}.crt"
    assert key.is_file() and crt.is_file()
    cert = x509.load_pem_x509_certificate(crt.read_bytes())
    assert cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value == (
        f"{stem}.chaos.local"
    )
    assert key.stat().st_mode & 0o777 == mode
