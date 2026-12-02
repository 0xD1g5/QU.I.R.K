"""Phase 246 SECH-06: the chaos-lab key/cert generator, exercised in tmp_path.

`quantum-chaos-enterprise-lab/scripts/gen_lab_certs.sh` is the single generator
that makes the committed lab keys unnecessary. These tests run it from an
unrelated working directory with LAB_CERT_ROOT / LAB_SAML_CERT_DIR pointing at
tmp_path, then assert the properties the lab oracles depend on (RSA-1024, SHA-1,
expired, untrusted root, missing intermediate, SAML RSA-1024, step-ca placeholder).
"""
from __future__ import annotations

import hashlib
import os
import shlex
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from tests.cli_helpers import run_fork_safe

REPO_ROOT = Path(__file__).resolve().parent.parent
LAB_DIR = REPO_ROOT / "quantum-chaos-enterprise-lab"
GENERATOR = LAB_DIR / "scripts" / "gen_lab_certs.sh"

class GeneratorSignalCrash(RuntimeError):
    """The generator subprocess died on a signal (returncode < 0)."""


pytestmark = [
    pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl not on PATH"),
    # Phase 246 code review WR-07: tolerate ONLY the documented crash, and only
    # where it happens. Any assertion failure, and any non-signal generator
    # failure, stays a failure on every platform (including Linux CI).
    pytest.mark.xfail(
        sys.platform == "darwin",
        raises=GeneratorSignalCrash,
        strict=False,
        reason="Phase 150 D-05x: same macOS fork()-under-full-suite-load SIGSEGV cluster "
        "documented in docs/test-triage-149.md (D-03) — the `openssl` subprocess spawned "
        "by the generator crashes with returncode=-11 only at ~3000-test full-suite "
        "scale, never standalone. See docs/test-triage-149.md#reconciliation-macos-fork-sigsegv-cluster",
    ),
]


def _generate(workdir: Path, cert_root: Path, saml_dir: Path, *, path_prefix: str = "",
              expect_ok: bool = True):
    env = dict(os.environ)
    env["LAB_CERT_ROOT"] = str(cert_root)
    env["LAB_SAML_CERT_DIR"] = str(saml_dir)
    if path_prefix:
        env["PATH"] = path_prefix + os.pathsep + env.get("PATH", "")
    bash = shutil.which("bash")
    assert bash is not None
    cmd = f"cd {shlex.quote(str(workdir))} && exec {shlex.quote(bash)} {shlex.quote(str(GENERATOR))}"
    proc = run_fork_safe([bash, "-c", cmd], timeout=120, env=env, check=False)
    if proc.returncode < 0:
        raise GeneratorSignalCrash(f"generator died on signal {-proc.returncode}")
    if expect_ok:
        assert proc.returncode == 0, (
            f"generator exited {proc.returncode}\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
        )
    return proc


def _hashes(*roots: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for root in roots:
        for p in sorted(root.rglob("*")):
            if p.is_file():
                out[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    base = tmp_path_factory.mktemp("labcerts")
    work = base / "cwd"
    work.mkdir()
    certs = base / "certs"
    saml = base / "saml"
    stray_before = (LAB_DIR / "scripts" / "certs").exists()
    _generate(work, certs, saml)
    return {
        "base": base, "work": work, "certs": certs, "saml": saml,
        "stray_before": stray_before,
    }


def _cert(path: Path) -> x509.Certificate:
    return x509.load_pem_x509_certificate(path.read_bytes())


def _cn(name: x509.Name) -> str:
    return name.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value


def test_rsa1024_leaf_key_size(generated):
    c = _cert(generated["certs"] / "scenarios" / "rsa1024" / "leaf.crt")
    pub = c.public_key()
    assert isinstance(pub, rsa.RSAPublicKey)
    assert pub.key_size == 1024


def test_sha1_leaf_signature(generated):
    c = _cert(generated["certs"] / "scenarios" / "sha1" / "leaf.crt")
    assert isinstance(c.signature_hash_algorithm, hashes.SHA1)


def test_expired_leaf_is_expired(generated):
    c = _cert(generated["certs"] / "expired.crt")
    assert c.not_valid_after_utc < datetime.now(timezone.utc)
    assert _cn(c.subject) == "expired.chaos.local"


def test_untrusted_ca_issuer(generated):
    c = _cert(generated["certs"] / "scenarios" / "untrusted-ca" / "leaf.crt")
    assert _cn(c.issuer) == "scenario-root-CA"


def test_missing_intermediate_chain(generated):
    mi = generated["certs"] / "scenarios" / "missing-intermediate"
    leaf, ica = _cert(mi / "leaf.crt"), _cert(mi / "intermediate.crt")
    assert _cn(leaf.issuer) == "MissingIntermediate-ICA"
    assert _cn(ica.issuer) == "scenario-root-CA"
    root = _cert(generated["certs"] / "scenarios" / "scenario-root" / "ca.crt")
    ica.verify_directly_issued_by(root)
    leaf.verify_directly_issued_by(ica)
    bc = ica.extensions.get_extension_for_class(x509.BasicConstraints).value
    assert bc.ca is True


def test_selfsigned_subject_equals_issuer(generated):
    c = _cert(generated["certs"] / "selfsigned.crt")
    assert c.subject == c.issuer


def test_keycloak_cn(generated):
    assert _cn(_cert(generated["certs"] / "keycloak.crt").subject) == "keycloak.chaos.local"


@pytest.mark.parametrize("name", ["modern", "legacy", "keycloak", "mtls", "client"])
def test_lab_ca_signs_leaf(generated, name):
    ca = _cert(generated["certs"] / "ca.crt")
    assert _cn(ca.subject) == "ChaosLab-RootCA"
    leaf = _cert(generated["certs"] / f"{name}.crt")
    assert _cn(leaf.issuer) == "ChaosLab-RootCA"
    leaf.verify_directly_issued_by(ca)


def test_mtls_cn(generated):
    assert _cn(_cert(generated["certs"] / "mtls.crt").subject) == "mtls.chaos.local"


def test_saml_cert_rsa1024_idp(generated):
    c = _cert(generated["saml"] / "server.crt")
    assert c.public_key().key_size == 1024
    assert _cn(c.subject) == "idp.chaos.local"
    assert (generated["saml"] / "server.key").is_file()


def test_stepca_placeholder_set(generated):
    sc = generated["certs"] / "stepca"
    for f in ("root_ca.crt", "intermediate_ca.crt", "mtls-stepca.key", "mtls-stepca.crt",
              "mtls-stepca-fullchain.crt", "ca-bundle.crt", "client1.key", "client1.crt",
              "client1-chain.crt"):
        assert (sc / f).is_file(), f
    _cert(sc / "mtls-stepca.crt").verify_directly_issued_by(_cert(sc / "intermediate_ca.crt"))
    _cert(sc / "intermediate_ca.crt").verify_directly_issued_by(_cert(sc / "root_ca.crt"))


def test_generator_is_cwd_independent(generated):
    assert not (generated["work"] / "certs").exists()
    assert not (generated["work"] / "scripts").exists()
    assert (LAB_DIR / "scripts" / "certs").exists() == generated["stray_before"]


def test_second_run_is_noop_and_partial_reissue(generated):
    certs, saml = generated["certs"], generated["saml"]
    before = _hashes(certs, saml)
    _generate(generated["work"], certs, saml)
    assert _hashes(certs, saml) == before

    (certs / "modern.crt").unlink()
    _generate(generated["work"], certs, saml)
    after = _hashes(certs, saml)
    changed = {k for k in before if before[k] != after.get(k)}
    assert changed == {str(certs / "modern.crt"), str(certs / "modern.key")}


def _key_matches(key: Path, crt: Path) -> bool:
    from cryptography.hazmat.primitives import serialization

    priv = serialization.load_pem_private_key(key.read_bytes(), password=None)
    fmt = serialization.PublicFormat.SubjectPublicKeyInfo
    enc = serialization.Encoding.DER
    return priv.public_key().public_bytes(enc, fmt) == _cert(crt).public_key().public_bytes(enc, fmt)


def _openssl_flavours() -> list[tuple[str, str]]:
    """(id, PATH prefix) for each distinct openssl to run the generator with.

    Always the one on PATH. Phase 246 code review CR-02: also stock macOS
    /usr/bin/openssl when it is LibreSSL and is not already first on PATH,
    since D-21 requires LibreSSL portability and CI only has OpenSSL.
    """
    out = [("path", "")]
    libre = Path("/usr/bin/openssl")
    on_path = shutil.which("openssl")
    if libre.is_file() and on_path and Path(on_path).resolve() != libre.resolve():
        ver = run_fork_safe([str(libre), "version"], timeout=30).stdout
        if "LibreSSL" in ver:
            out.append(("usr-bin-libressl", "/usr/bin"))
    return out


@pytest.mark.parametrize("prefix", [p for _i, p in _openssl_flavours()],
                         ids=[i for i, _p in _openssl_flavours()])
def test_generator_portable_and_idempotent_per_openssl(tmp_path, prefix):
    """CR-02 / WR-05: every available openssl flavour produces the oracle
    properties, and a second run changes no file (the expired cert used to
    be reissued on every LibreSSL run)."""
    work, certs, saml = tmp_path / "cwd", tmp_path / "certs", tmp_path / "saml"
    work.mkdir()
    _generate(work, certs, saml, path_prefix=prefix)
    before = _hashes(certs, saml)
    _generate(work, certs, saml, path_prefix=prefix)
    assert _hashes(certs, saml) == before
    ca = _cert(certs / "ca.crt")
    assert _cn(ca.subject) == "ChaosLab-RootCA"
    exp = _cert(certs / "expired.crt")
    assert _cn(exp.subject) == "expired.chaos.local"
    assert exp.not_valid_after_utc < datetime.now(timezone.utc)
    exp.verify_directly_issued_by(ca)
    assert _cert(certs / "scenarios" / "rsa1024" / "leaf.crt").public_key().key_size == 1024
    assert isinstance(_cert(certs / "scenarios" / "sha1" / "leaf.crt").signature_hash_algorithm,
                      hashes.SHA1)


def test_key_cert_mismatch_is_reissued(generated, tmp_path):
    """WR-04: a key that no longer matches its cert is reissued, not kept."""
    certs, saml = tmp_path / "certs", tmp_path / "saml"
    shutil.copytree(generated["certs"], certs)
    shutil.copytree(generated["saml"], saml)
    shutil.copyfile(certs / "legacy.key", certs / "modern.key")
    assert not _key_matches(certs / "modern.key", certs / "modern.crt")
    _generate(generated["work"], certs, saml)
    assert _key_matches(certs / "modern.key", certs / "modern.crt")
    assert _key_matches(certs / "legacy.key", certs / "legacy.crt")


def test_ca_key_mismatch_reissues_ca_and_leaves(generated, tmp_path):
    """WR-04: a CA key that no longer matches ca.crt reissues the CA and the
    leaves it signed, instead of aborting on every run."""
    certs, saml = tmp_path / "certs", tmp_path / "saml"
    shutil.copytree(generated["certs"], certs)
    shutil.copytree(generated["saml"], saml)
    old_ca = (certs / "ca.crt").read_bytes()
    shutil.copyfile(certs / "legacy.key", certs / "ca.key")
    _generate(generated["work"], certs, saml)
    assert (certs / "ca.crt").read_bytes() != old_ca
    assert _key_matches(certs / "ca.key", certs / "ca.crt")
    ca = _cert(certs / "ca.crt")
    for name in ("modern", "legacy", "keycloak", "mtls", "client", "expired"):
        _cert(certs / f"{name}.crt").verify_directly_issued_by(ca)
        assert _key_matches(certs / f"{name}.key", certs / f"{name}.crt")


def test_openssl_failure_is_reported_and_leaves_no_half_pair(tmp_path):
    """CR-02: an openssl failure prints openssl's own error and exits
    non-zero; nothing is half-written (the key used to be written first)."""
    real = shutil.which("openssl")
    fake_dir = tmp_path / "fakebin"
    fake_dir.mkdir()
    fake = fake_dir / "openssl"
    fake.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = req ]; then echo "simulated: problems making Certificate Request" >&2; '
        "exit 1; fi\n"
        f'exec {shlex.quote(real)} "$@"\n'
    )
    fake.chmod(0o755)
    work, certs, saml = tmp_path / "cwd", tmp_path / "certs", tmp_path / "saml"
    work.mkdir()
    proc = _generate(work, certs, saml, path_prefix=str(fake_dir), expect_ok=False)
    assert proc.returncode == 1
    assert "FATAL: openssl req failed" in proc.stderr
    assert "simulated: problems making Certificate Request" in proc.stderr
    assert not (certs / "ca.key").exists()
    assert not (certs / "ca.crt").exists()
