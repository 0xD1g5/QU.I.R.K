"""Phase 257 SCORE-18 (D-04, D-20, D-21, D-22): burndown key establishment.

Retires the Phase 180 D-34 under-claim for key exchange. Until Phase 257 the
burndown read only three columns of a matched ``CryptoEndpoint``
(``cert_pubkey_alg``, ``cert_sig_alg``, ``cipher_suite``). A TLS cipher suite
name such as ``TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256`` classifies UNKNOWN as a
whole, a TLS 1.3 suite names no key exchange, and the SSH marker
``cipher_suite="SSH"`` resolves to nothing, so classical key exchange never
reached the ``key_establishment`` bucket (EO 14412's earlier date).

D-21 adds key-exchange candidates, each bucketed only when the classifier
rates the name quantum level 0:

- TLS 1.2 and below: the key-exchange token of the decomposed IANA suite name
  (never the auth ``RSA`` token, RESEARCH F6).
- TLS 1.3 with no terminal scan error: the implied classical group
  ``X25519`` (no stored column records the negotiated group, RESEARCH R18),
  unless the PQC probe confirmed a hybrid group at the same host:port.
- SSH: every offered kex name from ssh-audit; no ssh-audit JSON means the
  key exchange was not observed and nothing is inferred.

D-20 / RESEARCH F11: the probe row is never a bucket source (it used to win
the last-row-wins host:port map and bucket every fingerprint there as a KEM).

Every case seeds a ``RemediationItemFingerprint`` and asserts on the bucket
counts ``compute_burndown`` returns (in-memory pattern of
``tests/test_closure_burndown.py``).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from quirk.db import get_session, init_db
from quirk.models import CryptoEndpoint, RemediationItemFingerprint

SCAN_RUN_ID = "scan-burndown-kex-257"
PROBE_DETAIL = "pqc-hybrid-detected|group=X25519MLKEM768"


def _seed_fingerprint(session, *, host, port, finding_fingerprint="fp-0001", state="open"):
    fp = RemediationItemFingerprint(
        remediation_item_id=None,
        slug="weak-key-exchange",
        scan_run_id=SCAN_RUN_ID,
        finding_fingerprint=finding_fingerprint,
        host=host,
        port=port,
        finding_title="Quantum-vulnerable key exchange",
        state=state,
        observed_at=datetime.now(timezone.utc),
    )
    session.add(fp)
    return fp


def _seed_endpoint(session, *, host, port, protocol="TLS", **columns):
    ep = CryptoEndpoint(
        scan_run_id=SCAN_RUN_ID,
        host=host,
        port=port,
        protocol=protocol,
        **columns,
    )
    session.add(ep)
    return ep


def _ssh_json(*kex_names):
    return json.dumps({"kex": [{"algorithm": name} for name in kex_names]})


def _burndown(tmp_path, seed):
    from quirk.intelligence.burndown import compute_burndown

    db_path = str(tmp_path / "quirk.db")
    init_db(db_path)
    with get_session(db_path) as session:
        seed(session)
        session.commit()
    with get_session(db_path) as session:
        return compute_burndown(session, scan_run_id=SCAN_RUN_ID)


def _counts(result):
    return {name: bucket["fingerprints"] for name, bucket in result.items()}


# ---------------------------------------------------------------------------
# TLS 1.2 and below: the decomposed suite's key-exchange token
# ---------------------------------------------------------------------------


def test_tls12_ecdhe_rsa_counts_key_establishment_and_digital_signature(tmp_path):
    def seed(session):
        _seed_endpoint(
            session,
            host="10.0.0.1",
            port=443,
            tls_version="TLSv1.2",
            cipher_suite="TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256",
            cert_sig_alg="sha256WithRSAEncryption",
        )
        _seed_fingerprint(session, host="10.0.0.1", port=443)

    assert _counts(_burndown(tmp_path, seed)) == {
        "key_establishment": 1,
        "digital_signature": 1,
        "unmapped": 0,
    }


def test_tls12_auth_rsa_token_is_not_a_signature_candidate(tmp_path):
    """F6: only the kex token is a candidate; the auth RSA token is not."""

    def seed(session):
        _seed_endpoint(
            session,
            host="10.0.0.2",
            port=443,
            tls_version="TLSv1.2",
            cipher_suite="TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256",
        )
        _seed_fingerprint(session, host="10.0.0.2", port=443)

    assert _counts(_burndown(tmp_path, seed)) == {
        "key_establishment": 1,
        "digital_signature": 0,
        "unmapped": 0,
    }


def test_tls12_rsa_key_transport_counts_key_establishment(tmp_path):
    def seed(session):
        _seed_endpoint(
            session,
            host="10.0.0.3",
            port=443,
            tls_version="TLSv1.2",
            cipher_suite="TLS_RSA_WITH_AES_128_GCM_SHA256",
        )
        _seed_fingerprint(session, host="10.0.0.3", port=443)

    assert _counts(_burndown(tmp_path, seed))["key_establishment"] == 1


# ---------------------------------------------------------------------------
# TLS 1.3: implied classical group unless the probe confirmed a hybrid
# ---------------------------------------------------------------------------


def test_tls13_endpoint_counts_key_establishment(tmp_path):
    def seed(session):
        _seed_endpoint(
            session,
            host="10.0.0.4",
            port=443,
            tls_version="TLSv1.3",
            cipher_suite="TLS_AES_256_GCM_SHA384",
        )
        _seed_fingerprint(session, host="10.0.0.4", port=443)

    assert _counts(_burndown(tmp_path, seed)) == {
        "key_establishment": 1,
        "digital_signature": 0,
        "unmapped": 0,
    }


def test_tls13_terminal_scan_error_implies_no_key_exchange(tmp_path):
    """A handshake that did not complete observed no key exchange."""

    def seed(session):
        _seed_endpoint(
            session,
            host="10.0.0.5",
            port=443,
            tls_version="TLSv1.3",
            scan_error="MTLS_REQUIRED: client certificate required",
        )
        _seed_fingerprint(session, host="10.0.0.5", port=443)

    assert _counts(_burndown(tmp_path, seed)) == {
        "key_establishment": 0,
        "digital_signature": 0,
        "unmapped": 1,
    }


def test_tls13_with_hybrid_probe_row_implies_no_classical_group(tmp_path):
    """The probe confirmed X25519MLKEM768: no implied X25519, and the
    fingerprint is bucketed from the real row (its RSA certificate), not
    from the probe row's KEM cipher_suite."""

    def seed(session):
        _seed_endpoint(
            session,
            host="10.0.0.6",
            port=443,
            tls_version="TLSv1.3",
            cipher_suite="TLS_AES_256_GCM_SHA384",
            cert_pubkey_alg="RSA",
            cert_subject="CN=hybrid.example",
        )
        _seed_endpoint(
            session,
            host="10.0.0.6",
            port=443,
            tls_version="TLSv1.3",
            cipher_suite="X25519MLKEM768",
            service_detail=PROBE_DETAIL,
        )
        _seed_fingerprint(session, host="10.0.0.6", port=443)

    assert _counts(_burndown(tmp_path, seed)) == {
        "key_establishment": 0,
        "digital_signature": 1,
        "unmapped": 0,
    }


# ---------------------------------------------------------------------------
# SSH: offered kex from ssh-audit, never inferred
# ---------------------------------------------------------------------------


def test_ssh_classical_kex_counts_key_establishment(tmp_path):
    def seed(session):
        _seed_endpoint(
            session,
            host="10.0.0.7",
            port=22,
            protocol="SSH",
            cipher_suite="SSH",
            ssh_audit_json=_ssh_json(
                "kex-strict-s-v00@openssh.com",
                "curve25519-sha256",
                "diffie-hellman-group14-sha256",
            ),
        )
        _seed_fingerprint(session, host="10.0.0.7", port=22)

    assert _counts(_burndown(tmp_path, seed)) == {
        "key_establishment": 1,
        "digital_signature": 0,
        "unmapped": 0,
    }


def test_ssh_mlkem_only_is_not_key_establishment(tmp_path):
    def seed(session):
        _seed_endpoint(
            session,
            host="10.0.0.8",
            port=22,
            protocol="SSH",
            cipher_suite="SSH",
            ssh_audit_json=_ssh_json("mlkem768x25519-sha256"),
        )
        _seed_fingerprint(session, host="10.0.0.8", port=22)

    assert _counts(_burndown(tmp_path, seed)) == {
        "key_establishment": 0,
        "digital_signature": 0,
        "unmapped": 1,
    }


def test_ssh_without_ssh_audit_json_stays_unmapped(tmp_path):
    def seed(session):
        _seed_endpoint(
            session,
            host="10.0.0.9",
            port=22,
            protocol="SSH",
            cipher_suite="SSH",
            ssh_audit_json=None,
        )
        _seed_fingerprint(session, host="10.0.0.9", port=22)

    assert _counts(_burndown(tmp_path, seed)) == {
        "key_establishment": 0,
        "digital_signature": 0,
        "unmapped": 1,
    }


# ---------------------------------------------------------------------------
# D-20 / RESEARCH F11: bucket sources are the union of the real rows
# ---------------------------------------------------------------------------


def test_jwt_row_at_same_host_port_does_not_override_tls_row(tmp_path):
    """A JWT row persisted after the TLS row at host:443 used to replace it
    (last row wins). The buckets are now the union of both rows."""

    def seed(session):
        _seed_endpoint(
            session,
            host="10.0.1.1",
            port=443,
            tls_version="TLSv1.2",
            cipher_suite="TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256",
        )
        _seed_endpoint(session, host="10.0.1.1", port=443, protocol="JWT", cipher_suite="HS256")
        _seed_fingerprint(session, host="10.0.1.1", port=443)

    assert _counts(_burndown(tmp_path, seed)) == {
        "key_establishment": 1,
        "digital_signature": 0,
        "unmapped": 0,
    }


def test_advisory_and_closed_rows_are_not_bucket_sources(tmp_path):
    def seed(session):
        _seed_endpoint(
            session,
            host="10.0.1.2",
            port=443,
            protocol="ADVISORY",
            cipher_suite="rsa-kex",
            scan_error="coverage_skip: advisory",
        )
        _seed_endpoint(session, host="10.0.1.2", port=443, protocol="CLOSED", cert_sig_alg="rsasha256")
        _seed_fingerprint(session, host="10.0.1.2", port=443)

    assert _counts(_burndown(tmp_path, seed)) == {
        "key_establishment": 0,
        "digital_signature": 0,
        "unmapped": 1,
    }
