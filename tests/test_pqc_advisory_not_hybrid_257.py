"""Phase 257 SCORE-19 (D-05, D-23, D-24): the old-OpenSSL advisory is not a hybrid detection.

When the scanning host's OpenSSL cannot offer X25519MLKEM768, run_scan.py
writes an ADVISORY row whose service_detail still carries the
``pqc-hybrid-detected`` sentinel (``|advisory=openssl-too-old``). Until 257
evidence.py counted that substring, so an untested target lifted the
"no post-quantum key exchange observed" ceiling and earned the +8 agility
credit. The advisory says the target could not be tested; nothing
post-quantum was observed. It now counts in ``pqc_probe_inconclusive_count``
(the scorer does not read it), and only a non-ADVISORY row carrying the
sentinel counts in ``pqc_hybrid_endpoint_count``.
"""
from __future__ import annotations

import pytest

from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.intelligence.evidence import EVIDENCE_SCHEMA_VERSION, build_evidence_summary
from quirk.intelligence.scoring import compute_readiness_score
from tests.fixtures.divergence_rows import _ep, _fam_host, _tls

DERIVERS = {
    "report": derive_report_findings,
    "dashboard": derive_dashboard_scoring_findings,
}

NO_PQC_REASON = "no post-quantum key exchange observed"
PQC_BONUS_LABEL = "Post-quantum key exchange or certificate key"


def _advisory_row():
    # Shape copied from the run_scan.py advisory-fallback writer.
    return _ep(_fam_host(3), port=443, protocol="ADVISORY",
               scan_error=("PQC-hybrid detection requires host OpenSSL >= 3.5 "
                           "/ OQS-compiled tooling"),
               scan_error_category="coverage_gap",
               service_detail="pqc-hybrid-detected|advisory=openssl-too-old")


def _genuine_row():
    # Shape copied from the run_scan.py genuine-component writer.
    return _tls(_fam_host(3), tls_version="TLSv1.3", cipher_suite="X25519MLKEM768",
                service_detail="pqc-hybrid-detected|group=X25519MLKEM768")


def _companion():
    return [_tls(_fam_host(1)), _tls(_fam_host(2))]


def _evaluate(rows, deriver):
    findings = deriver(rows)
    ev = build_evidence_summary(rows, findings)
    return ev, compute_readiness_score(ev, profile=None)


def _no_pqc_capped(score):
    return (score["rating_cap_reason"] or "").startswith(NO_PQC_REASON)


def _bonus_applied(score):
    return any(PQC_BONUS_LABEL in str(d) for d in score.get("drivers") or [])


@pytest.mark.parametrize("surface", sorted(DERIVERS))
def test_advisory_row_is_not_a_hybrid_detection(surface):
    ev, score = _evaluate(_companion() + [_advisory_row()], DERIVERS[surface])
    assert ev["pqc_hybrid_endpoint_count"] == 0
    assert ev["pqc_probe_inconclusive_count"] == 1
    assert _no_pqc_capped(score)
    assert not _bonus_applied(score)


@pytest.mark.parametrize("surface", sorted(DERIVERS))
def test_advisory_row_scores_as_no_pqc_estate(surface):
    deriver = DERIVERS[surface]
    _, base = _evaluate(_companion(), deriver)
    _, adv = _evaluate(_companion() + [_advisory_row()], deriver)
    assert adv["score"] == base["score"]
    assert adv["rating_cap_reason"] == base["rating_cap_reason"]
    assert _no_pqc_capped(adv)


@pytest.mark.parametrize("surface", sorted(DERIVERS))
def test_genuine_probe_row_still_counts_and_lifts_the_ceiling(surface):
    deriver = DERIVERS[surface]
    ev, score = _evaluate(_companion() + [_genuine_row()], deriver)
    assert ev["pqc_hybrid_endpoint_count"] == 1
    assert ev["pqc_probe_inconclusive_count"] == 0
    assert not _no_pqc_capped(score)
    assert _bonus_applied(score)
    _, base = _evaluate(_companion(), deriver)
    assert score["score"] > base["score"]


def test_evidence_schema_version_is_1_7_0():
    ev = build_evidence_summary(_companion(), [])
    assert EVIDENCE_SCHEMA_VERSION == "1.7.0"
    assert ev["evidence_schema_version"] == "1.7.0"
    assert ev["pqc_probe_inconclusive_count"] == 0
