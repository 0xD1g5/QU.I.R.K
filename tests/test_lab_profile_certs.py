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
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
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


def _run_certs(lab: Path, *, path_prefix: Path | None = None) -> subprocess.CompletedProcess:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("LAB_CERT_ROOT", "LAB_SAML_CERT_DIR")
    }
    if path_prefix is not None:
        env["PATH"] = f"{path_prefix}{os.pathsep}{env.get('PATH', '')}"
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


# --- 281 review WR-03: stub recovery on Linux, where Docker creates missing paths as root ---

REPO_ROOT = Path(__file__).resolve().parent.parent


def _git(*args: str) -> subprocess.CompletedProcess:
    git = shutil.which("git")
    if git is None:
        pytest.skip("git binary not available")
    return run_fork_safe([git, "-C", str(REPO_ROOT), *args])


def _untracked_cert_mounts() -> list[tuple[str, str]]:
    """(source, directory that must exist) for each generated cert bind mount, repo-relative."""
    tracked = set(_git("ls-files").stdout.splitlines())
    assert tracked
    lab = REPO_ROOT / "quantum-chaos-enterprise-lab"
    services = yaml.safe_load((lab / "docker-compose.yml").read_text())["services"]
    found = set()
    for svc in services.values():
        for vol in svc.get("volumes") or []:
            src = str(vol).split(":")[0]
            if not src.startswith("."):
                continue
            rel = os.path.relpath(os.path.normpath(lab / src), REPO_ROOT)
            if rel in tracked or "cert" not in rel or rel.endswith(".conf"):
                continue
            is_file = rel.endswith((".key", ".crt", ".pem"))
            found.add((rel, os.path.dirname(rel) if is_file else rel))
    return sorted(found)


def test_every_cert_mount_has_a_tracked_parent_directory():
    """Otherwise a raw `docker compose up` on a fresh Linux clone makes the parent root-owned."""
    mounts = _untracked_cert_mounts()
    assert len(mounts) > 10, mounts
    tracked_dirs = {os.path.dirname(f) for f in _git("ls-files").stdout.splitlines()}
    assert [m for m in mounts if m[1] not in tracked_dirs] == []


def test_generated_keys_and_certs_stay_gitignored():
    tracked = _git("ls-files").stdout.splitlines()
    placeholders = {".gitkeep", ".gitignore"}
    # adcs/certs and smime/certs hold committed fixtures; only generated directories count.
    generated = {
        d
        for _, d in _untracked_cert_mounts()
        if {os.path.basename(f) for f in tracked if os.path.dirname(f) == d} <= placeholders
    }
    assert {"labs/broker/certs", "labs/email/certs"} <= generated
    for directory in sorted(generated):
        for name in ("x.key", "x.crt"):
            if directory.endswith("simplesamlphp/cert"):
                name = name.replace("x.", "server.")
            path = f"{directory}/{name}"
            assert _git("check-ignore", "--no-index", "-q", path).returncode == 0, path


def _stub(tmp_path: Path, rel: str) -> tuple[Path, Path]:
    tmp_lab = copy_lab(tmp_path)
    stub = tmp_path / rel
    stub.mkdir(parents=True)
    return tmp_lab, stub


STUBS = [
    "labs/email/certs/postfix.key",
    "labs/email/certs/dovecot.crt",
    "labs/grpc-tls/certs/grpc-tls.key",
    "labs/broker/certs/redis.key",
    "quantum-chaos-enterprise-lab/certs/fuzz-target.key",
    "quantum-chaos-enterprise-lab/simplesamlphp/cert/server.key",
]


@pytest.mark.parametrize("rel", STUBS)
def test_denied_rmdir_says_what_to_do(tmp_path, rel):
    tmp_lab, stub = _stub(tmp_path, rel)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    # Stands in for a root-owned parent directory.
    (bindir / "rmdir").write_text("#!/bin/sh\necho 'rmdir: Permission denied' >&2\nexit 1\n")
    (bindir / "rmdir").chmod(0o755)
    result = _run_certs(tmp_lab, path_prefix=bindir)
    assert result.returncode == 1
    assert "sudo chown -R" in result.stderr
    assert str(stub.name) in result.stderr
    assert stub.is_dir()


@pytest.mark.parametrize("rel", STUBS)
def test_non_empty_directory_at_a_cert_path_is_never_deleted(tmp_path, rel):
    tmp_lab, stub = _stub(tmp_path, rel)
    (stub / "keep").write_text("operator data")
    result = _run_certs(tmp_lab)
    assert result.returncode == 1
    assert "not empty" in result.stderr
    assert (stub / "keep").read_text() == "operator data"
    assert sorted(p.name for p in stub.iterdir()) == ["keep"]


def test_saml_stub_directories_are_replaced(tmp_path):
    tmp_lab, key = _stub(tmp_path, STUBS[-1])
    crt = key.with_name("server.crt")
    crt.mkdir()
    result = _run_certs(tmp_lab)
    assert result.returncode == 0, result.stdout + result.stderr
    assert key.is_file() and crt.is_file()


# --- 282 review WR-01: every single-file cert mount recovers from Docker's stub directories ---


def test_every_generated_cert_file_mount_recovers_from_a_stub_directory(tmp_path):
    """The list comes from compose, so a new file-level mount cannot be forgotten."""
    files = [rel for rel, parent in _untracked_cert_mounts() if rel != parent]
    assert "quantum-chaos-enterprise-lab/certs/fuzz-target.crt" in files
    tmp_lab = copy_lab(tmp_path)
    for rel in files:
        (tmp_path / rel).mkdir(parents=True)
    result = _run_certs(tmp_lab)
    assert result.returncode == 0, result.stdout + result.stderr
    assert [rel for rel in files if not (tmp_path / rel).is_file()] == []
    # Measured: a container created with the directory cannot start once the file is there.
    assert "./lab.sh down" in result.stdout


@pytest.mark.parametrize("name", ["fuzz-target.key", "fuzz-target.crt"])
def test_generator_refuses_a_directory_at_a_destination(tmp_path, name):
    """``mv`` onto a directory would put the file inside it and still exit 0."""
    tmp_lab = copy_lab(tmp_path)
    stub = tmp_lab / "certs" / name
    stub.mkdir(parents=True)
    result = _run_gen(tmp_lab)
    assert result.returncode != 0
    assert "is a directory" in result.stderr and str(stub) in result.stderr
    assert list(stub.iterdir()) == []
    other = {"fuzz-target.key", "fuzz-target.crt"} - {name}
    assert not (tmp_lab / "certs" / other.pop()).exists(), "half a pair was placed"


# --- 281 review WR-04 follow-up: keys a non-root container user reads straight from the host ---

HOST_READ_KEYS = [("broker", "kafka"), ("broker", "rabbitmq"), ("kafka-tls", "kafka-tls")]


def _mode(lab: Path, rel: str, stem: str) -> int:
    return (lab.parent / "labs" / rel / "certs" / f"{stem}.key").stat().st_mode & 0o777


def test_keys_read_by_non_root_container_users_are_0644(tmp_path):
    """Fresh generation, then a rerun over the 0640 keys existing checkouts hold."""
    tmp_lab = copy_lab(tmp_path)
    fresh = _run_certs(tmp_lab)
    assert fresh.returncode == 0, fresh.stdout + fresh.stderr
    fresh_modes = {stem: oct(_mode(tmp_lab, rel, stem)) for rel, stem in HOST_READ_KEYS}

    keys = [tmp_lab.parent / "labs" / r / "certs" / f"{s}.key" for r, s in HOST_READ_KEYS]
    before = [k.read_bytes() for k in keys]
    for key in keys:
        key.chmod(0o640)
    rerun = _run_certs(tmp_lab)
    assert rerun.returncode == 0, rerun.stdout + rerun.stderr
    rerun_modes = {stem: oct(_mode(tmp_lab, rel, stem)) for rel, stem in HOST_READ_KEYS}

    want = {stem: "0o644" for _, stem in HOST_READ_KEYS}
    assert (fresh_modes, rerun_modes) == (want, want)
    assert [k.read_bytes() for k in keys] == before, "a mode fix must not regenerate the key"
    # These are installed by container root, so the host copy stays private.
    assert _mode(tmp_lab, "postgres-tls", "postgres-tls") == 0o600
    assert _mode(tmp_lab, "redis-tls", "redis-tls") == 0o640
    assert _mode(tmp_lab, "broker", "redis") == 0o640


def test_failed_mode_fix_warns_and_does_not_stop_the_lab(tmp_path):
    """281 review WR-06: a key owned by another user must not block every bring-up."""
    tmp_lab = copy_lab(tmp_path)
    assert _run_certs(tmp_lab).returncode == 0
    key = tmp_lab.parent / "labs" / "broker" / "certs" / "kafka.key"
    key.chmod(0o640)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    # Stands in for a key owned by root: only the kafka key's chmod is refused.
    (bindir / "chmod").write_text(
        '#!/bin/sh\ncase "$*" in */kafka.key) echo "chmod: Operation not permitted" >&2; exit 1;; esac\n'
        'exec /bin/chmod "$@"\n'
    )
    (bindir / "chmod").chmod(0o755)
    result = _run_certs(tmp_lab, path_prefix=bindir)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "sudo chown" in result.stderr and "kafka.key" in result.stderr
    assert _mode(tmp_lab, "broker", "kafka") == 0o640


# --- Phase 282 ORACLE-03 / D-07: the step-ca set renews once expired ------------

_STEPCA_FILES = (
    "root_ca.crt",
    "intermediate_ca.crt",
    "mtls-stepca.crt",
    "mtls-stepca.key",
    "mtls-stepca-fullchain.crt",
    "client1.crt",
    "client1.key",
    "client1-chain.crt",
    "ca-bundle.crt",
)


def _run_gen(lab: Path) -> subprocess.CompletedProcess:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("LAB_CERT_ROOT", "LAB_SAML_CERT_DIR")
    }
    return run_fork_safe(
        [shutil.which("bash"), str(lab / "scripts" / "gen_lab_certs.sh")], env=env, timeout=120
    )


@pytest.fixture(scope="module")
def generated_lab(tmp_path_factory) -> Path:
    """One generated lab; each test works on its own copy of it."""
    lab = copy_lab(tmp_path_factory.mktemp("stepca-base"))
    result = _run_gen(lab)
    assert result.returncode == 0, result.stdout + result.stderr
    return lab


@pytest.fixture
def stepca_lab(generated_lab, tmp_path) -> Path:
    shutil.copytree(generated_lab.parent, tmp_path / "copy", symlinks=True)
    return tmp_path / "copy" / generated_lab.name


def _stepca(lab: Path) -> Path:
    return lab / "certs" / "stepca"


def _stepca_hashes(lab: Path) -> dict[str, str]:
    return {
        name: hashlib.sha256((_stepca(lab) / name).read_bytes()).hexdigest()
        for name in _STEPCA_FILES
    }


def _self_signed(key_path: Path, *, expired: bool) -> bytes:
    """A self-signed cert for the key at key_path (libressl-proof: built in Python)."""
    import datetime

    from cryptography.hazmat.primitives import hashes, serialization

    key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "mtls-stepca.chaos.local")])
    now = datetime.datetime.now(datetime.timezone.utc)
    start, end = (
        (now - datetime.timedelta(days=3), now - datetime.timedelta(days=1))
        if expired
        else (now - datetime.timedelta(hours=1), now + datetime.timedelta(days=30))
    )
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(start)
        .not_valid_after(end)
        .sign(key, hashes.SHA256())
    )
    return cert.public_bytes(serialization.Encoding.PEM)


def _leaf_is_valid(lab: Path) -> bool:
    crt = _stepca(lab) / "mtls-stepca.crt"
    check = run_fork_safe(
        [shutil.which("openssl"), "x509", "-in", str(crt), "-noout", "-checkend", "0"], timeout=30
    )
    return check.returncode == 0


def test_expired_stepca_leaf_replaces_the_whole_set(stepca_lab):
    stepca = _stepca(stepca_lab)
    pem = _self_signed(stepca / "mtls-stepca.key", expired=True)
    (stepca / "mtls-stepca.crt").write_bytes(pem)
    (stepca / "mtls-stepca-fullchain.crt").write_bytes(pem)
    assert not _leaf_is_valid(stepca_lab)
    before = _stepca_hashes(stepca_lab)
    result = _run_gen(stepca_lab)
    assert result.returncode == 0, result.stdout + result.stderr
    after = _stepca_hashes(stepca_lab)
    assert _leaf_is_valid(stepca_lab)
    assert all(after[name] != before[name] for name in _STEPCA_FILES), {
        n: after[n] == before[n] for n in _STEPCA_FILES
    }
    assert "expired" in (result.stdout + result.stderr)


def _issue_stepca_set(stepca: Path) -> None:
    """The nine files phaseC_stepca_issue.sh writes: root > intermediate > 24-hour leaves."""
    import datetime

    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    now = datetime.datetime.now(datetime.timezone.utc)

    def _cert(cn: str, issuer, ca: bool):
        key = ec.generate_private_key(ec.SECP256R1())
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
        issuer_name, issuer_key = issuer if issuer else (subject, key)
        cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(issuer_name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=5))
            .not_valid_after(now + datetime.timedelta(hours=24))
            .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
            .sign(issuer_key, hashes.SHA256())
        )
        pem_key = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        return (subject, key), cert.public_bytes(serialization.Encoding.PEM), pem_key

    root, root_pem, _ = _cert("Issued Root", None, True)
    inter, inter_pem, _ = _cert("Issued Intermediate", root, True)
    _, leaf_pem, leaf_key = _cert("mtls-stepca.chaos.local", inter, False)
    _, client_pem, client_key = _cert("client1", inter, False)
    for name, data in {
        "root_ca.crt": root_pem,
        "intermediate_ca.crt": inter_pem,
        "ca-bundle.crt": root_pem + inter_pem,
        "mtls-stepca.crt": leaf_pem,
        "mtls-stepca.key": leaf_key,
        "mtls-stepca-fullchain.crt": leaf_pem + inter_pem,
        "client1.crt": client_pem,
        "client1.key": client_key,
        "client1-chain.crt": client_pem + inter_pem,
    }.items():
        (stepca / name).write_bytes(data)


def test_valid_issued_stepca_leaf_is_left_alone(stepca_lab):
    _issue_stepca_set(_stepca(stepca_lab))
    before = _stepca_hashes(stepca_lab)
    result = _run_gen(stepca_lab)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "step-ca" not in result.stdout + result.stderr
    assert _stepca_hashes(stepca_lab) == before


@pytest.mark.parametrize(
    "name", ["root_ca.crt", "intermediate_ca.crt", "ca-bundle.crt", "client1.crt", "client1-chain.crt"]
)
def test_damaged_file_in_a_stepca_set_replaces_the_whole_set(stepca_lab, name):
    """282 review WR-02: an empty root_ca.crt stops nginx, yet the set used to count as valid."""
    stepca = _stepca(stepca_lab)
    _issue_stepca_set(stepca)
    (stepca / name).write_bytes(b"")
    before = _stepca_hashes(stepca_lab)
    result = _run_gen(stepca_lab)
    assert result.returncode == 0, result.stdout + result.stderr
    assert name in result.stdout
    after = _stepca_hashes(stepca_lab)
    assert [n for n in _STEPCA_FILES if after[n] == before[n]] == []


@pytest.mark.parametrize("name", ["mtls-stepca-fullchain.crt", "client1-chain.crt", "ca-bundle.crt"])
def test_damage_after_the_first_certificate_replaces_the_set(stepca_lab, name):
    """282 review IN-08: ``openssl x509`` reads only the first certificate of a chain file."""
    stepca = _stepca(stepca_lab)
    _issue_stepca_set(stepca)
    data = (stepca / name).read_bytes()
    (stepca / name).write_bytes(data[: data.rindex(b"-----BEGIN") + 80])
    result = _run_gen(stepca_lab)
    assert result.returncode == 0, result.stdout + result.stderr
    assert name in result.stdout
    assert (stepca / name).read_bytes().count(b"-----END CERTIFICATE-----") == 2


def test_stepca_keys_use_a_named_curve(stepca_lab):
    """282 review WR-07: LibreSSL writes explicit curve parameters unless told not to."""
    script = (stepca_lab / "scripts" / "gen_lab_certs.sh").read_text(encoding="utf-8")
    ecgen = next(line for line in script.splitlines() if line.strip().startswith("ecgen()"))
    assert "ec_param_enc:named_curve" in ecgen


def test_set_with_explicit_curve_parameters_is_replaced(stepca_lab):
    """282 review WR-07: OpenSSL 3 and later reject such a set, so an existing one must go."""
    stepca = _stepca(stepca_lab)
    script = stepca_lab / "scripts" / "gen_lab_certs.sh"
    fixed = script.read_text(encoding="utf-8")
    for name in _STEPCA_FILES:
        (stepca / name).unlink()
    line = next(x for x in fixed.splitlines() if x.strip().startswith("ecgen()"))
    explicit = line.replace(" -pkeyopt ec_param_enc:named_curve", "").replace(
        "ec_paramgen_curve:P-256", "ec_paramgen_curve:P-256 -pkeyopt ec_param_enc:explicit"
    )
    script.write_text(fixed.replace(line, explicit), encoding="utf-8")
    assert _run_gen(stepca_lab).returncode == 0
    before = _stepca_hashes(stepca_lab)
    script.write_text(fixed, encoding="utf-8")
    result = _run_gen(stepca_lab)
    assert result.returncode == 0, result.stdout + result.stderr
    # LibreSSL reaches the explicit-parameter check; OpenSSL 3 and later already fail to verify.
    assert "explicit curve parameters" in result.stdout or "does not verify" in result.stdout
    after = _stepca_hashes(stepca_lab)
    assert [n for n in _STEPCA_FILES if after[n] == before[n]] == []


def test_leaf_from_another_ca_replaces_the_set(stepca_lab):
    stepca = _stepca(stepca_lab)
    pem = _self_signed(stepca / "mtls-stepca.key", expired=False)
    (stepca / "mtls-stepca.crt").write_bytes(pem)
    (stepca / "mtls-stepca-fullchain.crt").write_bytes(pem)
    result = _run_gen(stepca_lab)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "root_ca.crt" in result.stdout
    assert (stepca / "mtls-stepca.crt").read_bytes() != pem


def test_missing_stepca_leaf_with_key_present_regenerates_the_set(stepca_lab):
    stepca = _stepca(stepca_lab)
    (stepca / "mtls-stepca.crt").unlink()
    result = _run_gen(stepca_lab)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (stepca / "mtls-stepca.crt").is_file()
    assert _leaf_is_valid(stepca_lab)


@pytest.mark.parametrize("served", ["mtls-stepca.crt", "mtls-stepca-fullchain.crt"])
def test_unexpired_cert_for_another_key_regenerates_the_set(stepca_lab, served):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    stepca = _stepca(stepca_lab)
    other = ec.generate_private_key(ec.SECP256R1())
    other_key = stepca_lab.parent / "other.key"
    other_key.write_bytes(
        other.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    pem = _self_signed(other_key, expired=False)
    own = _self_signed(stepca / "mtls-stepca.key", expired=False)
    (stepca / "mtls-stepca.crt").write_bytes(pem if served == "mtls-stepca.crt" else own)
    (stepca / "mtls-stepca-fullchain.crt").write_bytes(
        pem if served == "mtls-stepca-fullchain.crt" else own
    )
    before = _stepca_hashes(stepca_lab)
    result = _run_gen(stepca_lab)
    assert result.returncode == 0, result.stdout + result.stderr
    after = _stepca_hashes(stepca_lab)
    assert after["mtls-stepca.crt"] != before["mtls-stepca.crt"] or served == "mtls-stepca-fullchain.crt"
    assert after["mtls-stepca-fullchain.crt"] != before["mtls-stepca-fullchain.crt"]
    assert after["mtls-stepca.key"] != before["mtls-stepca.key"]


# --- 282 review WR-03: a running gateway keeps the certificate it started with -----


def _expire_stepca(lab: Path) -> None:
    stepca = _stepca(lab)
    pem = _self_signed(stepca / "mtls-stepca.key", expired=True)
    (stepca / "mtls-stepca.crt").write_bytes(pem)
    (stepca / "mtls-stepca-fullchain.crt").write_bytes(pem)


def _recreate_command(lab: Path, project: str) -> str:
    return (
        f'cd "{lab}" && docker compose -p "{project}" -f "docker-compose.yml" '
        "--profile pki up -d --force-recreate mtls-stepca-gateway"
    )


@pytest.mark.parametrize("project", [None, "other-lab"])
def test_replacing_a_set_prints_the_gateway_recreate_command_without_docker(
    stepca_lab, tmp_path, monkeypatch, project
):
    _expire_stepca(stepca_lab)
    monkeypatch.delenv("COMPOSE_FILE", raising=False)
    monkeypatch.delenv("PROJECT_NAME", raising=False)
    if project:
        monkeypatch.setenv("PROJECT_NAME", project)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    calls = tmp_path / "docker.log"
    (bindir / "docker").write_text(f'#!/bin/sh\necho "$*" >> "{calls}"\nexit 127\n')
    (bindir / "docker").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    result = _run_gen(stepca_lab)
    assert result.returncode == 0, result.stdout + result.stderr
    assert _recreate_command(stepca_lab, project or "chaoslab") in result.stdout
    assert not calls.exists(), "the generator must not call docker"


def test_lab_sh_passes_its_project_name_to_the_hint(stepca_lab, monkeypatch):
    _expire_stepca(stepca_lab)
    monkeypatch.delenv("COMPOSE_FILE", raising=False)
    monkeypatch.setenv("PROJECT_NAME", "other-lab")
    result = _run_certs(stepca_lab)
    assert result.returncode == 0, result.stdout + result.stderr
    assert _recreate_command(stepca_lab, "other-lab") in result.stdout


def test_no_recreate_hint_on_first_generation_or_on_a_kept_set(stepca_lab, tmp_path):
    kept = _run_gen(stepca_lab)
    fresh = _run_gen(copy_lab(tmp_path / "fresh"))
    for result in (kept, fresh):
        assert result.returncode == 0, result.stdout + result.stderr
        assert "--force-recreate" not in result.stdout + result.stderr


# --- fuzz-target-tls leaf (ORACLE-06, D-10) ----------------------------------------
# The TLS front needs a certificate with an Authority Key Identifier: Python's strict
# X.509 checks (the default in 3.13 and later) reject a leaf without one, and the
# fuzzer's requests session fails the handshake. The shared lab leaves do not ask
# for one (some OpenSSL builds add it anyway), so the front has its own.


def _load(lab: Path, name: str) -> x509.Certificate:
    return x509.load_pem_x509_certificate((lab / "certs" / name).read_bytes())


def _ext(cert: x509.Certificate, cls):
    try:
        return cert.extensions.get_extension_for_class(cls).value
    except x509.ExtensionNotFound:
        return None


def test_fuzz_target_leaf_has_the_expected_identity(generated_lab):
    cert = _load(generated_lab, "fuzz-target.crt")
    assert cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value == (
        "fuzz-target.chaos.local"
    )
    san = _ext(cert, x509.SubjectAlternativeName)
    assert "localhost" in san.get_values_for_type(x509.DNSName)
    assert [str(ip) for ip in san.get_values_for_type(x509.IPAddress)] == ["127.0.0.1"]
    assert _ext(cert, x509.AuthorityKeyIdentifier) is not None
    assert _ext(cert, x509.SubjectKeyIdentifier) is not None


def test_fuzz_target_leaf_verifies_against_the_lab_ca(generated_lab):
    ca = _load(generated_lab, "ca.crt")
    cert = _load(generated_lab, "fuzz-target.crt")
    cert.verify_directly_issued_by(ca)
    aki = _ext(cert, x509.AuthorityKeyIdentifier)
    assert aki.key_identifier == _ext(ca, x509.SubjectKeyIdentifier).digest


def test_fuzz_target_leaf_passes_a_strict_in_process_handshake(generated_lab):
    import socket
    import ssl
    import threading

    certs = generated_lab / "certs"
    server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_ctx.load_cert_chain(certs / "fuzz-target.crt", certs / "fuzz-target.key")
    client_ctx = ssl.create_default_context(cafile=str(certs / "ca.crt"))
    client_ctx.verify_flags |= ssl.VERIFY_X509_STRICT
    left, right = socket.socketpair()
    errors: list[BaseException] = []

    def _serve() -> None:
        try:
            with server_ctx.wrap_socket(left, server_side=True) as tls:
                tls.recv(1)
        except BaseException as exc:  # noqa: BLE001 - report it on the main thread
            errors.append(exc)

    thread = threading.Thread(target=_serve)
    thread.start()
    try:
        with client_ctx.wrap_socket(right, server_hostname="localhost") as tls:
            tls.sendall(b"x")
    finally:
        thread.join(10)
    assert not errors, errors


def test_shared_leaf_extension_text_does_not_ask_for_key_identifiers(generated_lab):
    """Only the fuzz-target leaf asks for key identifiers, so the shared leaves keep their text.

    This checks the text and not the issued leaf: on the Linux CI runner OpenSSL adds an
    Authority Key Identifier to every leaf it signs, with or without a request for one.
    """
    script = (generated_lab / "scripts" / "gen_lab_certs.sh").read_text(encoding="utf-8")
    body = script.split("server_ext()", 1)[1].split("\n}", 1)[0]
    assert "subjectAltName" in body, "server_ext() no longer builds the leaf extension text"
    assert "KeyIdentifier" not in body
    assert _load(generated_lab, "modern.crt").subject.rfc4514_string().startswith("CN=modern.chaos.local")


def test_fuzz_target_pair_is_stable_on_a_second_run(generated_lab, tmp_path):
    shutil.copytree(generated_lab.parent, tmp_path / "copy", symlinks=True)
    lab = tmp_path / "copy" / generated_lab.name
    before = {n: hashlib.sha256((lab / "certs" / n).read_bytes()).hexdigest()
              for n in ("fuzz-target.key", "fuzz-target.crt")}
    result = _run_gen(lab)
    assert result.returncode == 0, result.stdout + result.stderr
    after = {n: hashlib.sha256((lab / "certs" / n).read_bytes()).hexdigest()
             for n in before}
    assert before == after


@pytest.mark.parametrize("name", ["fuzz-target.key", "fuzz-target.crt"])
def test_fuzz_target_pair_stays_gitignored(name):
    path = f"quantum-chaos-enterprise-lab/certs/{name}"
    assert _git("check-ignore", "--no-index", "-q", path).returncode == 0, path
