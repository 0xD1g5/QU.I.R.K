"""Phase 263-05 (CBOM-06, D-08): FIPS status is independent of the NIST level.

The classifier is patched where each consumer actually looks it up: the
builder binds ``classify_algorithm`` at import (``quirk.cbom.builder``) and the
report inventory imports it lazily from ``quirk.cbom.classifier``. Both are
patched, a call counter proves the fake was consulted, and the emitted
``nistQuantumSecurityLevel`` is shown to move, so the test cannot pass
vacuously. If FIPS status ever consults the level again this goes red.
"""
from __future__ import annotations

import pytest

import quirk.cbom.builder as builder
import quirk.cbom.classifier as classifier
from quirk.cbom.builder import _decompose_cipher_suite, build_cbom
from quirk.compliance.fips_approved import fips_status
from quirk.models import CryptoEndpoint
from quirk.reports.html_renderer import build_algorithm_inventory

LEVELS = (0, 1, 3, 5, None)
AES_SUITE = "TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384"
CHACHA_SUITE = "TLS_ECDHE_ECDSA_WITH_CHACHA20_POLY1305_SHA256"
# (component name, key_size used at registration)
EXPECTED = [("RSA-2048", 2048), ("ECDSA-256", 256), ("AES-256-GCM", None), ("ChaCha20-Poly1305", None)]


def _ep(suite, alg, size):
    return CryptoEndpoint(
        host="example.com", port=443, protocol=None, tls_version="TLSv1.2",
        cipher_suite=suite, cert_pubkey_alg=alg, cert_pubkey_size=size,
        cert_sig_alg="sha256WithRSAEncryption", cert_subject="CN=example.com",
        cert_issuer="CN=Example CA", cert_not_before=None, cert_not_after=None,
        tls_capabilities_json=None, ssh_audit_json=None,
    )


def _endpoints():
    return [_ep(AES_SUITE, "RSA", 2048), _ep(CHACHA_SUITE, "ECDSA", 256)]


def _patch(monkeypatch, level):
    real = classifier.classify_algorithm
    calls = {"n": 0}

    def fake(name):
        calls["n"] += 1
        primitive, _lvl, classical = real(name)
        return primitive, level, classical

    monkeypatch.setattr(builder, "classify_algorithm", fake)
    monkeypatch.setattr(classifier, "classify_algorithm", fake)
    return calls


def _algo_components(bom):
    return {
        c.name: c for c in bom.components
        if c.crypto_properties is not None
        and c.crypto_properties.asset_type is not None
        and c.crypto_properties.asset_type.value == "algorithm"
    }


def _status(comp):
    return next(p.value for p in comp.properties if p.name == "quirk:fips140-3-status")


def test_decomposition_really_contains_the_names_under_test():
    assert "AES-256-GCM" in _decompose_cipher_suite(AES_SUITE)
    assert "ChaCha20-Poly1305" in _decompose_cipher_suite(CHACHA_SUITE)


def test_cbom_fips_status_identical_across_levels(monkeypatch):
    seen_levels = {}
    per_level = {}
    for level in LEVELS:
        calls = _patch(monkeypatch, level)
        comps = _algo_components(build_cbom(_endpoints()))
        assert calls["n"] > 0, f"fake classifier never consulted at level {level}"
        statuses = {}
        for name, size in EXPECTED:
            assert name in comps, f"{name} missing from CBOM at level {level}"
            statuses[name] = _status(comps[name])
            assert statuses[name] == fips_status(name, size), (name, level)
        per_level[level] = statuses
        seen_levels[level] = comps["RSA-2048"].crypto_properties.algorithm_properties.nist_quantum_security_level
    baseline = per_level[LEVELS[0]]
    for level in LEVELS:
        assert per_level[level] == baseline, f"FIPS status moved with level {level}"
    # the patch reached the builder: the emitted level really changed
    assert seen_levels[0] != seen_levels[5]
    assert seen_levels[5] == 5 and seen_levels[0] == 0


def test_report_inventory_fips_status_identical_across_levels(monkeypatch):
    fips_by_level = {}
    nist_by_level = {}
    for level in LEVELS:
        calls = _patch(monkeypatch, level)
        rows = {r["name"]: r for r in build_algorithm_inventory(_endpoints())}
        assert calls["n"] > 0, f"fake classifier never consulted at level {level}"
        fips_by_level[level] = {n: r["fips_status"] for n, r in rows.items()}
        nist_by_level[level] = rows["RSA-2048"]["nist_level"]
    for level in LEVELS:
        assert fips_by_level[level] == fips_by_level[LEVELS[0]]
    assert fips_by_level[0]["RSA-2048"] == "approved"
    assert nist_by_level[0] == 0 and nist_by_level[5] == 5 and nist_by_level[None] == "—"
