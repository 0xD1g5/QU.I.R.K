"""Regression test for TRIAGE-176-01 (Phase 186, plan 186-01).

`quantum-chaos-enterprise-lab/certs/keycloak.crt` was a byte-identical hand-copy of
`certs/modern.crt`, serving `CN=modern.chaos.local` instead of the Keycloak-specific
subject that `nginx/identity/keycloak/nginx.conf` declares as its `server_name`. The
defect had no generator provenance in `scripts/gen-certs.sh` at all.

Per D-04, this test asserts behaviour on the artifact directly -- it does not
grep for a generator line (a line can exist and still emit the wrong subject) and does
not probe a live container (that would require a `live_infra` skip-registry entry and
Docker health is known to move this suite's collected node count). It needs no Docker
and runs unconditionally in the `Linux Full Suite` CI job.

Per D-05, this test asserts the subject CN only -- no byte-identity/digest-uniqueness
assertion against sibling fixtures. The one-shot duplicate sweep (D-03) is separate,
recorded evidence, not a standing test.

Phase 246 (SECH-06): the lab certs are no longer committed. The same CN regression
now runs `scripts/gen_lab_certs.sh` into tmp_path (via LAB_CERT_ROOT) and asserts the
CN on the generated certificate. Still Docker-free and still in the Linux Full Suite.
"""
import os
import shlex
import shutil
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.x509.oid import NameOID

from tests.cli_helpers import run_fork_safe

GENERATOR = (
    Path(__file__).resolve().parent.parent
    / "quantum-chaos-enterprise-lab"
    / "scripts"
    / "gen_lab_certs.sh"
)


@pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl not on PATH")
def test_keycloak_cert_subject_cn_is_keycloak_chaos_local(tmp_path):
    env = dict(os.environ)
    env["LAB_CERT_ROOT"] = str(tmp_path / "certs")
    env["LAB_SAML_CERT_DIR"] = str(tmp_path / "saml")
    bash = shutil.which("bash")
    assert bash is not None
    cmd = f"cd {shlex.quote(str(tmp_path))} && exec {shlex.quote(bash)} {shlex.quote(str(GENERATOR))}"
    run_fork_safe([bash, "-c", cmd], timeout=120, env=env, check=True)

    cert_path = tmp_path / "certs" / "keycloak.crt"
    cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    cn_attrs = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    assert cn_attrs, f"{cert_path} has no CN attribute"
    assert cn_attrs[0].value == "keycloak.chaos.local"
