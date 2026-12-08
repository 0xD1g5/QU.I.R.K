"""Phase 86 Plan 01 — Scoring normalization boundary tests (RED gate).

Tests assert the correct post-fix behavior for SCORE-FIX-01 / SCORE-FIX-03:
  - All subscores at 25  → overall = 100 (int(round(150/1.5))), EXCELLENT
  - All subscores at 0   → overall = 0 (int(round(0/1.5))),     POOR
  - Canonical 25+25+23+3+25+19 = 120 → overall = 80 (int(round(120/1.5))), GOOD

D-09: These tests MUST initially fail against the unmodified scoring.py because
the clamp at 100 returns 100 for the canonical example (sum=120 → clamped 100)
instead of the correct normalized value of 80.

Cite: CONTEXT.md D-09, D-01.
"""
from __future__ import annotations

import pytest

from quirk.intelligence.scoring import compute_readiness_score, _rating


# ---------------------------------------------------------------------------
# Evidence fixtures
# ---------------------------------------------------------------------------

def _max_subscore_evidence() -> dict:
    """All counters default to zero, all ratios zero, no negative impacts ⇒
    _apply_weighted_impacts returns score_cap=25 per category.
    Result: all six subscores = 25, sum = 150 → int(round(150/1.5)) = 100, EXCELLENT.

    Phase 188 SCORE-06: truly empty evidence ({}) now hits the zero-assessed
    "not computed" branch (domains_assessed == 0), which is NOT what this test
    is verifying. protocol_counts gains one representative literal per
    predicate this evidence needs to be considered "fully assessed"
    (POSTGRESQL for data_at_rest, KAFKA-PLAIN for data_in_motion, KERBEROS for
    identity_trust; hygiene/modern_tls/agility are assessed by endpoints > 0
    alone) while leaving every impact counter at its zero default, so all six
    subscores are still cleanly 25 with domains_assessed == 6.

    999.115 P7a: also PQC-ready. This fixture exists to exercise the
    NORMALIZATION formula (sum / divisor), and the new "no PQC, no 100"
    ceiling was capping its result at 84 for a reason that has nothing to do
    with normalization — the arithmetic under test was still correct, it was
    just no longer the last thing to touch the number. Marking it PQC-ready
    keeps every ceiling except the mechanism under test out of the fixture
    (43480cbd precedent). Reachable: endpoints == 1, so one hybrid-KEX
    endpoint is a state the real evidence builder can produce.
    """
    return {
        "totals": {"endpoints": 1, "findings": 0},
        "protocol_counts": {"POSTGRESQL": 1, "KAFKA-PLAIN": 1, "KERBEROS": 1},
        "pqc_hybrid_endpoint_count": 1,   # 999.115, see docstring
    }


def _zero_subscore_evidence() -> dict:
    """Evidence that drives every subscore to 0.

    Each category's negative impacts must exceed score_cap=25. Phase 234
    (scoring 4.0, O-3): maximum penalty is an absolute count, not a share, so
    every weakness counter (and `scan_error.count`) is set to N_REF = 40,
    where `min(1, count / 40) ** 0.5` reaches 1 and each term costs its full
    weight, sinking every subscore below 0 (then clamped to 0 by
    _apply_weighted_impacts). On 3.0 a count of 1 over 1 endpoint did the
    same job as a share of 1.0.
    """
    return {
        "totals": {"endpoints": 40, "findings": 100},
        "scan_error": {"rate": 1.0, "count": 40},
        "plaintext_http_count": 40,
        "http_on_tls_port_count": 40,
        # Phase 188 SCORE-06: one representative protocol_counts literal per
        # assessed-predicate (KERBEROS/SAML/DNSSEC for identity_trust,
        # POSTGRESQL for data_at_rest, KAFKA-PLAIN for data_in_motion) so all
        # six categories are assessed and their negative impacts (set below)
        # actually reach the returned subscore instead of being excluded as
        # unassessed.
        "protocol_counts": {
            "UNKNOWN": 100,
            "KERBEROS": 1, "SAML": 1, "DNSSEC": 1,
            "POSTGRESQL": 1,
            "KAFKA-PLAIN": 1,
        },
        "finding_severity_counts": {"HIGH": 100, "CRITICAL": 100, "LOW": 100},
        "certificate_observations": {
            "expired_count": 40,
            "expiring_count": 40,
            "self_signed_count": 40,
        },
        "mtls_present_count": 0,
        "cert_key_type_counts": {"RSA": 1, "ECDSA": 0},
        # Phase 234: on 3.0 the unknown share (100 of 1 endpoint) was unbounded
        # and sank agility alone; the 4.0 curve saturates at N_REF, so the
        # remaining agility counters are driven to N_REF as well
        # (6 unknown + 8 classical key + 6 + 4 + 6 + 4 = 34 > 25).
        "bearer_token_weak_alg_count": 40,
        "openapi_plaintext_server_count": 40,
        "codesign_weak_algo_count": 40,
        "fuzz_finding_count": 40,
        "identity_weak_etype_count": 40,
        "saml_weak_signing_count": 40,
        "dnssec_weak_algo_count": 40,
        "smime_weak_signing_count": 40,
        "smime_expired_count": 40,
        "smime_weak_key_count": 40,
        "adcs_weak_template_count": 40,
        "adcs_misconfig_count": 40,
        "adcs_weak_signing_count": 40,
        "adcs_coverage_gap_count": 40,
        "dar_db_plaintext_count": 40,
        "dar_db_weak_ssl_count": 40,
        "dar_storage_unencrypted_count": 40,
        "dar_storage_aws_managed_count": 40,
        "dar_k8s_unencrypted_count": 40,
        "dar_k8s_inaccessible_count": 40,
        "dar_vault_weak_count": 40,
        "motion_email_plaintext_count": 40,
        "motion_email_starttls_missing_count": 40,
        "motion_email_weak_cipher_count": 40,
        "motion_broker_plaintext_count": 40,
        "motion_broker_weak_tls_count": 40,
        "motion_broker_weak_cipher_count": 40,
    }


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_overall_score_max_when_all_subscores_at_25():
    """All six subscores at 25 → overall must be exactly 100, rating EXCELLENT.

    With no negative evidence, _apply_weighted_impacts returns score_cap=25 for
    each category.  Under the normalized formula int(round(150/1.5)) = 100.
    """
    result = compute_readiness_score(_max_subscore_evidence())
    subscores = result["subscores"]

    # Verify the premise: all subscores really are 25
    for category, val in subscores.items():
        assert val == 25, (
            f"Expected subscore {category}=25 for empty evidence, got {val}"
        )

    assert result["score"] == 100, (
        f"Expected overall=100 when all subscores=25 (sum=150 → int(round(150/1.5))), "
        f"got {result['score']}"
    )
    assert result["rating"] == "EXCELLENT", (
        f"Expected EXCELLENT for score 100, got {result['rating']}"
    )


def test_overall_score_zero_when_all_subscores_zero():
    """All six subscores at 0 → overall must be exactly 0, rating POOR.

    Under the normalized formula int(round(0/1.5)) = 0.
    """
    result = compute_readiness_score(_zero_subscore_evidence())
    subscores = result["subscores"]

    # Verify the premise: all subscores really are 0
    for category, val in subscores.items():
        assert val == 0, (
            f"Expected subscore {category}=0 for max-penalty evidence, got {val}"
        )

    assert result["score"] == 0, (
        f"Expected overall=0 when all subscores=0, got {result['score']}"
    )
    assert result["rating"] == "POOR", (
        f"Expected POOR for score 0, got {result['rating']}"
    )


def test_overall_score_canonical_example_aggregates_not_clamps(monkeypatch):
    """Canonical live-dashboard subscores 25+25+23+3+25+19 → overall=65, MODERATE.

    Phase 257 SCORE-24 (neutral entry, CONTEXT D-31 as amended by A-01): this
    test was ``test_overall_score_canonical_example_120_to_80`` and pinned the
    plain mean 120 / 1.5 = 80, GOOD. The headline now anchors on the endpoint
    base (hygiene, modern_tls, agility_signals: mean 53 / 3) and each other
    domain subtracts its shortfall over all six domains:
    53/3/25*100 - (2 + 0 + 6) / 150 * 100 = 70.67 - 5.33 = 65.33 -> 65.
    With all six domains assessed that is D-31's literal formula too.

    D-09: This test exercises the REAL compute_readiness_score aggregator end-to-end
    by monkeypatching quirk.intelligence.scoring._apply_weighted_impacts to return
    the exact canonical (subscore, drivers) tuples, confirming the aggregation
    formula — NOT just arithmetic identity.

    Before the fix (clamp): int(min(120, 100)) = 100, EXCELLENT  ← FAILS this test
    After the fix (normalize): int(round(120 / 1.5)) = 80, GOOD (until Phase 257)

    Canonical source: 2026-05-22 live dashboard scan (CONTEXT.md D-01).
    """
    # The canonical subscores from the live bug report (in call order within
    # compute_readiness_score): hygiene=25, modern_tls=25, identity_trust=23,
    # agility=3, dar=25, data_in_motion=19.
    canonical_subscores = [25, 25, 23, 3, 25, 19]
    call_index = [0]  # mutable cell for closure

    def _patched_apply(impacts, score_cap=25.0):
        idx = call_index[0]
        call_index[0] += 1
        return (canonical_subscores[idx], [])

    import quirk.intelligence.scoring as scoring_module
    monkeypatch.setattr(scoring_module, "_apply_weighted_impacts", _patched_apply)

    # Phase 188 SCORE-06: compute_readiness_score({}) now hits the
    # zero-assessed "not computed" branch (domains_assessed == 0), which
    # would make this test vacuous. Supply the same minimal
    # fully-assessed evidence as _max_subscore_evidence() so all six
    # categories are assessed (domains_assessed == 6, divisor == 1.5,
    # identical to the pre-188 fixed-divisor formula this test locks).
    #
    # 999.115 P7a: PQC-ready for the same reason as _max_subscore_evidence() —
    # this test locks the AGGREGATION FORMULA, and the "no PQC, no 100" ceiling
    # would otherwise compress 80 -> 67 for a reason that has nothing to do with
    # aggregation. Kept inline rather than switched to _max_subscore_evidence()
    # so the divisor this test pins stays visible at the call site.
    result = compute_readiness_score({
        "totals": {"endpoints": 1, "findings": 0},
        "protocol_counts": {"POSTGRESQL": 1, "KAFKA-PLAIN": 1, "KERBEROS": 1},
        "pqc_hybrid_endpoint_count": 1,   # 999.115, see above
    })

    assert result["score"] == 65, (
        f"Canonical subscores 25,25,23,3,25,19: expected base-anchored "
        f"int(round(53/3/25*100 - 8/150*100))=65 (Phase 257 SCORE-24; was 80), "
        f"got {result['score']}. "
        f"If this returns 100, the broken clamp is still in effect."
    )
    assert result["rating"] == "MODERATE", (
        f"Expected MODERATE for score 65, got {result['rating']}"
    )
