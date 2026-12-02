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

pytestmark = [
    pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl not on PATH"),
    pytest.mark.xfail(
        strict=False,
        reason="Phase 150 D-05x: same macOS fork()-under-full-suite-load SIGSEGV cluster "
        "documented in docs/test-triage-149.md (D-03) — the `openssl` subprocess spawned "
        "by the generator crashes with returncode=-11 only at ~3000-test full-suite "
        "scale, never standalone. See docs/test-triage-149.md#reconciliation-macos-fork-sigsegv-cluster",
    ),
]


def _generate(workdir: Path, cert_root: Path, saml_dir: Path):
    env = dict(os.environ)
    env["LAB_CERT_ROOT"] = str(cert_root)
    env["LAB_SAML_CERT_DIR"] = str(saml_dir)
    bash = shutil.which("bash")
    assert bash is not None
    cmd = f"cd {shlex.quote(str(workdir))} && exec {shlex.quote(bash)} {shlex.quote(str(GENERATOR))}"
    return run_fork_safe([bash, "-c", cmd], timeout=120, env=env, check=True)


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
