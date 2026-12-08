"""Phase 257 SCORE-16 (D-02, D-16..D-18): a post-quantum bearer token is not weak.

``bearer_token_weak_alg_count`` used to count every BEARER_TOKEN row whose
declared algorithm was anything other than ``none``, so an ML-DSA-65 token
cost the same agility penalty as RS256. The counter now asks one predicate,
``quirk.util.weak_crypto.is_weak_bearer_alg``, which defers to the CBOM
classifier: level 0 is weak, level >= 1 is not, an unclassified name is weak
(an unrecognised algorithm is never assumed quantum-safe), and empty or
``none`` is never counted (the unsigned-token CRITICAL owns those, D-15 of 230).

HS256 stays weak because the classifier rates it level 0 (D-17); that policy
belongs to ledger row 261206-classifier-symmetric-hash-level-inconsistencies.
"""
from __future__ import annotations

import pytest

from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.scoring import compute_readiness_score
from quirk.util.weak_crypto import is_weak_bearer_alg
from tests.fixtures.divergence_rows import _ep, _fam_host, _tls

DERIVERS = {
    "report": derive_report_findings,
    "dashboard": derive_dashboard_scoring_findings,
}

NOT_WEAK = ["ML-DSA-44", "ML-DSA-65", "ML-DSA-87", "SLH-DSA-SHA2-128s"]
WEAK_CLASSIFIED = ["RS256", "PS256", "ES256", "EdDSA", "HS256"]
WEAK_UNCLASSIFIED = ["MLDSA65", "XYZ"]
NOT_COUNTED = ["none", "None", "NONE", "", None]


@pytest.mark.parametrize("alg", NOT_WEAK)
def test_post_quantum_alg_is_not_weak(alg):
    assert is_weak_bearer_alg(alg) is False


@pytest.mark.parametrize("alg", WEAK_CLASSIFIED)
def test_quantum_vulnerable_alg_is_weak(alg):
    assert is_weak_bearer_alg(alg) is True


@pytest.mark.parametrize("alg", WEAK_UNCLASSIFIED)
def test_unclassified_alg_is_weak(alg):
    assert is_weak_bearer_alg(alg) is True


@pytest.mark.parametrize("alg", NOT_COUNTED, ids=repr)
def test_empty_or_none_is_not_counted(alg):
    assert is_weak_bearer_alg(alg) is False


def _bearer(alg):
    return _ep(_fam_host(33), port=0, protocol="BEARER_TOKEN",
               cert_pubkey_alg=alg, service_detail="bearer")


def _estate(alg):
    return [_tls(_fam_host(1)), _bearer(alg)]


def _evaluate(rows, deriver):
    findings = deriver(rows)
    ev = build_evidence_summary(rows, findings)
    return ev, compute_readiness_score(ev, profile=None)


def _view(score):
    return (score["score"], score["rating"], score["rating_cap_reason"],
            dict(score["subscores"]))


@pytest.mark.parametrize(
    "alg,expected",
    [(a, 0) for a in NOT_WEAK] + [(a, 1) for a in WEAK_CLASSIFIED + WEAK_UNCLASSIFIED],
)
def test_evidence_counter_uses_the_predicate(alg, expected):
    rows = [_bearer(alg)]
    ev = build_evidence_summary(rows, derive_report_findings(rows))
    assert ev["bearer_token_weak_alg_count"] == expected


@pytest.mark.parametrize("surface", sorted(DERIVERS))
def test_ml_dsa_bearer_estate_scores_as_without_the_weakness_driver(surface):
    deriver = DERIVERS[surface]
    # Baseline: the same bearer row with no declared alg and no absence marker:
    # no unsigned-token finding and no weak-alg count, i.e. no weakness driver.
    _, base = _evaluate(_estate(None), deriver)
    ev_pq, pq = _evaluate(_estate("ML-DSA-65"), deriver)
    assert ev_pq["bearer_token_weak_alg_count"] == 0
    assert _view(pq) == _view(base)
    # Not vacuous: an RS256 token in the same estate does cost the score.
    ev_rs, rs = _evaluate(_estate("RS256"), deriver)
    assert ev_rs["bearer_token_weak_alg_count"] == 1
    assert rs["score"] < base["score"]
