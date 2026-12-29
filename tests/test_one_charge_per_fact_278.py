"""Phase 278 plan 08 Task 1 (SCORE-29, D-09, D-10, D-31): each OPENAPI and fuzz fact is charged once.

The severity ceiling is the one path. The two agility terms that charged the same fact a second time
(``agility_openapi_plaintext_ratio``, ``agility_fuzz_crypto_posture_ratio``) are gone from the weights
and the score, and a stored fuzz row that raises no finding moves the score by nothing. Every number
asserted here is a real score: a failure inside scoring would show as "not computed" on the API, so
each test reads ``score`` and ``computed_score`` as integers.
"""
import json
import logging
import warnings
from datetime import datetime

import pytest

import tests.fixtures.divergence_rows as D
from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.scoring import (
    SCORE_WEIGHTS,
    _consequence_ceiling,
    _pqc_readiness_ceiling,
    compute_readiness_score,
)
from quirk.models import CryptoEndpoint
from quirk.score_strings import MEDIUM_CEILING

REF = datetime(2026, 12, 28)
NB = datetime(2026, 6, 1)
NA = datetime(2035, 6, 1)
MARK = D._REST_FUZZ_MARKER
REMOVED = ("agility_openapi_plaintext_ratio", "agility_fuzz_crypto_posture_ratio")
DERIVERS = [
    pytest.param(derive_report_findings, id="report"),
    pytest.param(derive_dashboard_scoring_findings, id="dashboard"),
]


def _clean():
    """A TLS 1.3 / RSA-2048 estate, chain verified: 75 (computed 89, no PQC key exchange)."""
    return [CryptoEndpoint(
        id=1, host="h.example", port=443, protocol="TLS", tls_version="TLSv1.3",
        cipher_suite="TLS_AES_256_GCM_SHA384", tls_supported_versions="TLSv1.3",
        cert_pubkey_alg="RSA", cert_pubkey_size=2048, cert_sig_alg="sha256",
        cert_subject="CN=h.example", cert_issuer="CN=Example CA", cert_not_before=NB,
        cert_not_after=NA, chain_verified=True, scanned_at=REF)]


def _pqc_clean():
    """A PQC-hybrid estate with an ML-DSA leaf: no finding, no ceiling, computed 100."""
    leaf = D._ep("q.example", port=443, protocol="TLS", tls_version="TLSv1.3",
                 cipher_suite="TLS_AES_256_GCM_SHA384", tls_supported_versions="TLSv1.3",
                 cert_pubkey_alg="ML-DSA-65", cert_pubkey_size=None, cert_sig_alg="ML-DSA-65",
                 cert_subject="CN=q.example", cert_issuer="CN=Example CA",
                 cert_not_before=NB, cert_not_after=NA, chain_verified=True, scanned_at=REF)
    hybrid = D._ep("q.example", port=443, protocol="TLS",
                   service_detail="pqc-hybrid-detected|group=X25519MLKEM768",
                   tls_version="TLSv1.3", cipher_suite="X25519MLKEM768", scanned_at=REF)
    return [leaf, hybrid]


def _fuzz(kind, severity, notes=None, host="api.example.com", **kw):
    kw.setdefault("scanned_at", REF)
    return D._fuzz(host, kind, severity, notes, **kw)


def _oa(host, port, detail, severity, notes=None, **kw):
    kw.setdefault("scanned_at", REF)
    return D._oa(host, port, detail, severity, notes, **kw)


def _score(rows, derive, weights=None):
    findings = derive(rows)
    evidence = build_evidence_summary(rows, findings, reference_utc=REF)
    result = compute_readiness_score(evidence, weights=weights)
    assert isinstance(result["score"], int), result
    assert isinstance(result["computed_score"], int), result
    return result, evidence, findings


def _expected_after_ceilings(computed, evidence):
    """What the ceilings alone make of a computed value: the lowest applicable ceiling compresses it,
    then an open MEDIUM clamps it (the same order the scorer documents)."""
    sev = evidence["scored_finding_severity_counts"]
    candidates = [
        _consequence_ceiling(int(sev.get("CRITICAL", 0)), int(sev.get("HIGH", 0))),
        _pqc_readiness_ceiling(int(evidence["pqc_hybrid_endpoint_count"])),
    ]
    applicable = [c for c, _r in candidates if c is not None]
    value = computed if not applicable else int(round(min(applicable) * computed / 100))
    if int(sev.get("MEDIUM", 0)) >= 1 and value > MEDIUM_CEILING:
        value = MEDIUM_CEILING
    return value


# ---------------------------------------------------------------- the weights are gone (D-09, D-31)

def test_removed_weights_are_not_in_score_weights():
    for key in REMOVED:
        assert key not in SCORE_WEIGHTS
    assert len(SCORE_WEIGHTS) == 38
    assert abs(sum(SCORE_WEIGHTS.values()) - 285.0) < 1e-9


@pytest.mark.parametrize("derive", DERIVERS)
def test_removed_weights_in_a_config_change_nothing_and_say_nothing(derive, caplog):
    """A config that still sets a removed weight loads silently and scores as without it (D-31)."""
    rows = lambda: _clean() + [_oa("api.example.com", 8080, "plaintext_server", "HIGH"),
                               _fuzz("cipher_weak", "HIGH", MARK + "negotiated=ECDHE-RSA-NULL-SHA")]
    base, _ev, _f = _score(rows(), derive)
    caplog.set_level(logging.DEBUG)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        again, _ev2, _f2 = _score(rows(), derive, weights={k: 50 for k in REMOVED})
    assert again["score"] == base["score"]
    assert again["computed_score"] == base["computed_score"]
    assert again["subscores"] == base["subscores"]
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_a_yaml_config_with_the_removed_weights_loads_without_a_warning(caplog):
    """The config reader keeps overrides as given; the scorer ignores a key it has no term for."""
    from quirk.config import intelligence_from_dict
    caplog.set_level(logging.DEBUG)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        cfg = intelligence_from_dict({"profile": "balanced",
                                      "calibration_overrides": {k: 50 for k in REMOVED}})
    assert cfg.calibration_overrides == {k: 50 for k in REMOVED}
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


# ---------------------------------------------------------------- a finding costs its ceiling, once

CEILING_CASES = [
    pytest.param(lambda: [_oa("api.example.com", 8080, "plaintext_server", "HIGH")], id="openapi-plaintext-HIGH"),
    pytest.param(lambda: [_oa("api.example.com", 443, "unauthenticated_operations", "MEDIUM", D._OA_OPS3)],
                 id="openapi-operations-MEDIUM"),
    pytest.param(lambda: [_fuzz("alg_confusion", "CRITICAL", MARK + "control=401;forged=200")],
                 id="fuzz-alg_confusion-CRITICAL"),
    pytest.param(lambda: [_fuzz("cipher_weak", "HIGH", MARK + "negotiated=ECDHE-RSA-NULL-SHA")],
                 id="fuzz-cipher_weak-HIGH"),
    pytest.param(lambda: [_fuzz("hsts_missing", "MEDIUM", MARK + "https")], id="fuzz-hsts_missing-MEDIUM"),
    pytest.param(lambda: [_fuzz("tls_downgrade_accepted", "LOW", MARK + "accepted=TLSv1")],
                 id="fuzz-tls_downgrade-LOW"),
    pytest.param(lambda: [_fuzz("http_creds", "MEDIUM")], id="fuzz-http_creds-MEDIUM"),
]


@pytest.mark.parametrize("base", [pytest.param(_pqc_clean, id="pqc-estate"),
                                  pytest.param(_clean, id="clean-estate")])
@pytest.mark.parametrize("derive", DERIVERS)
@pytest.mark.parametrize("extra", CEILING_CASES)
def test_a_finding_costs_exactly_its_severity_ceiling(extra, derive, base):
    """With the row the score is the ceiling's compression of the SAME computed value: no term moves.
    The clean RSA estate has agility headroom (17 of 25), so a second term would show there."""
    without, _e0, _f0 = _score(base(), derive)
    with_row, evidence, findings = _score(base() + extra(), derive)
    assert [f for f in findings if f.get("severity") not in ("INFO",) and f.get("category") != "coverage_gap"], (
        "the row must raise a finding for this test to mean anything")
    assert with_row["subscores"] == without["subscores"]
    assert with_row["subscores"]["agility_signals"] == without["subscores"]["agility_signals"]
    assert with_row["computed_score"] == without["computed_score"]
    assert with_row["score"] == _expected_after_ceilings(without["computed_score"], evidence)


# ---------------------------------------------------------------- D-10: no finding, no cost

NO_FINDING_CASES = [
    pytest.param(lambda: [_fuzz("alg_confusion", "CRITICAL")], id="G2b-alg_confusion-CRITICAL-unmarked"),
    pytest.param(lambda: [_fuzz("hsts_missing", "HIGH")], id="G4b-hsts_missing-HIGH-unmarked"),
    pytest.param(lambda: [_fuzz("tls_downgrade_accepted", "HIGH")], id="G5b-tls_downgrade-HIGH-unmarked"),
    pytest.param(lambda: [_fuzz("cipher_weak", "HIGH")], id="G6-cipher_weak-HIGH-unmarked"),
    pytest.param(lambda: [_fuzz("alg_confusion", "CRITICAL") for _ in range(3)], id="G10a-3x-alg_confusion-unmarked"),
    pytest.param(lambda: [_fuzz("probe_skipped", "INFO"),
                          _fuzz("schemathesis not installed", "INFO", scan_error_category="missing_extra")],
                 id="G8-info-rows"),
    pytest.param(lambda: [D._oa("127.0.0.1", 3000, "plaintext_server", "INFO", scanned_at=REF)],
                 id="openapi-loopback-development-entry"),
]


@pytest.mark.parametrize("base", [pytest.param(_clean, id="clean-estate"),
                                  pytest.param(_pqc_clean, id="pqc-estate")])
@pytest.mark.parametrize("derive", DERIVERS)
@pytest.mark.parametrize("extra", NO_FINDING_CASES)
def test_a_stored_row_that_raises_no_finding_moves_the_score_by_nothing(extra, derive, base):
    without, _e0, _f0 = _score(base(), derive)
    rows = base() + extra()
    with_row, _e1, findings = _score(rows, derive)
    assert not [f for f in findings if f.get("severity") in ("CRITICAL", "HIGH", "MEDIUM")
                and f.get("protocol") in ("REST_FUZZ", "OPENAPI")]
    assert with_row["score"] == without["score"]
    assert with_row["computed_score"] == without["computed_score"]
    assert with_row["subscores"] == without["subscores"]


# ---------------------------------------------------------------- the counter equals the HIGH findings

def _openapi_high_titles(findings):
    return [f for f in findings if f.get("title") == "API spec declares a plaintext HTTP server"]


COUNTER_ESTATES = [
    pytest.param(lambda: [_oa("a.example", 8080, "plaintext_server", "HIGH")], 1, id="one-server"),
    pytest.param(lambda: [_oa("a.example", 8080, "plaintext_server", "HIGH"),
                          _oa("a.example", 80, "plaintext_server", "HIGH")], 2, id="two-ports"),
    pytest.param(lambda: [_oa("a.example", 8080, "plaintext_server", "HIGH", scan_run_id="s1"),
                          _oa("a.example", 8080, "plaintext_server", "HIGH", scan_run_id="s2")], 1,
                 id="same-server-two-scans-one-finding"),
    pytest.param(lambda: [_oa("a.example:8080", 80, "plaintext_server", "HIGH")], 1, id="old-row-host-colon-port"),
    pytest.param(lambda: [_oa("127.0.0.1", 3000, "plaintext_server", "INFO"),
                          _oa("localhost", 3000, "plaintext_server", "INFO")], 0, id="loopback-left-out"),
    pytest.param(lambda: [_oa("a.example", 80, "plaintext_server", "HIGH", scan_error="TIMEOUT: timed out")], 0,
                 id="scan-error-row-is-not-evidence"),
    pytest.param(lambda: [_oa("a.example", 443, "unauthenticated_operations", "MEDIUM", D._OA_OPS3)], 0,
                 id="operations-only"),
]


@pytest.mark.parametrize("derive", DERIVERS)
@pytest.mark.parametrize("build,expected", COUNTER_ESTATES)
def test_the_plaintext_counter_equals_the_high_findings(build, expected, derive):
    rows = _clean() + build()
    _result, evidence, findings = _score(rows, derive)
    assert len(_openapi_high_titles(findings)) == expected
    assert evidence["openapi_plaintext_server_count"] == expected


def test_the_two_removed_ratios_are_no_longer_in_the_evidence():
    _r, evidence, _f = _score(_clean(), derive_report_findings)
    for key in REMOVED:
        assert key not in evidence
    assert "openapi_plaintext_server_count" in evidence and "fuzz_finding_count" in evidence


# ---------------------------------------------------------------- an OPENAPI row and the assessable endpoints

def test_an_openapi_row_beside_a_clean_estate_moves_no_subscore():
    """The row is an assessable endpoint today. With the ratios gone nothing divides by it: a
    MEDIUM operations row on a clean estate leaves every subscore and the computed value alone."""
    base, _e0, _f0 = _score(_clean(), derive_report_findings)
    rows = _clean() + [_oa("api.example.com", 443, "unauthenticated_operations", "MEDIUM", D._OA_OPS3)]
    with_row, _e1, _f1 = _score(rows, derive_report_findings)
    assert with_row["subscores"] == base["subscores"]
    assert with_row["computed_score"] == base["computed_score"]
    assert with_row["score"] == base["score"]


def test_fixture_json_is_unchanged_by_the_test_helpers():
    """Guard for the helpers themselves: the operations note is valid JSON after its prefix."""
    prefix = "openapi_operations:"
    assert D._OA_OPS3.startswith(prefix)
    assert json.loads(D._OA_OPS3[len(prefix):])["total"] == 3
