"""Phase 184.1 SCORE-01 D-03 non-movement boundary — end-to-end regression.

No existing test in the eleven-file scoring group constructs its evidence via
``build_evidence_summary`` from real endpoints — they all hand-build the evidence dict
directly. That makes the D-03 non-movement boundary (``protocol_counts`` and
``compute_readiness_score`` must not move) safe against direct edits to those files, but
UNPROVEN at the level where the new ``assessed_crypto_count`` / ``assessable_endpoint_count``
counters are actually computed: a hand-built dict cannot demonstrate that a real
``SMTP-STARTTLS`` (or any of the other five email/STARTTLS protocols ``_PROTOCOL_KEYS`` is
blind to) endpoint reaches the new coverage numerator while remaining invisible to
``protocol_counts`` and therefore to ``compute_readiness_score``.

This module closes that gap: it drives real ``quirk.models.CryptoEndpoint`` instances through
``build_evidence_summary`` once, then feeds the single resulting evidence dict into BOTH
``compute_confidence`` and ``compute_readiness_score``, and pins all three factors named in the
plan (coverage_ratio, the readiness score, and protocol_counts) as literals.

No Docker, no DB, no network — CryptoEndpoint is instantiated directly as a plain Python object
(SQLAlchemy declarative models do not require a session or engine to construct).
"""

import unittest

from quirk.models import CryptoEndpoint
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.confidence import compute_confidence
from quirk.intelligence.scoring import compute_readiness_score


def _build_endpoints() -> list:
    """Nine real CryptoEndpoint objects covering the full protocol spread required by the
    plan: at least one SMTP-STARTTLS (one of the six _PROTOCOL_KEYS-invisible protocols), one
    ADVISORY, one CLOSED, one UNKNOWN, one plaintext HTTP, and one endpoint with a truthy
    scan_error.

    Hand-derived arithmetic (re-derive from _NON_ASSET_PROTOCOLS = {ADVISORY, CLOSED} and the
    D-05/D-09 UNKNOWN/scan_error numerator exclusions in evidence.py — do not trust this
    comment blindly, re-check it against evidence.py on any future edit to this fixture):

        9 total endpoints
        - 1 ADVISORY (D-06) - 1 CLOSED (D-07)      => assessable_endpoint_count = 7
        - 1 UNKNOWN (D-09) - 1 scan_error TLS (D-05) from the 7 assessable
                                                    => assessed_crypto_count = 5
        coverage_ratio = 5 / 7 = 0.7142857142857143 -> rounds to 0.7143

    protocol_counts (_PROTOCOL_KEYS is blind to SMTP-STARTTLS, ADVISORY, and CLOSED):
        TLS=3 (2 healthy + 1 with scan_error), SSH=1, HTTP=1, UNKNOWN=1, all other keys 0.
    """
    return [
        CryptoEndpoint(
            host="host1.example.com", port=443, protocol="TLS",
            tls_version="TLSv1.3", tls_supported_versions="TLSv1.2,TLSv1.3",
            cert_pubkey_alg="RSA", cert_pubkey_size=2048,
        ),
        CryptoEndpoint(
            host="host2.example.com", port=443, protocol="TLS",
            tls_version="TLSv1.2", tls_supported_versions="TLSv1.2",
            cert_pubkey_alg="ECDSA", cert_pubkey_size=256,
        ),
        CryptoEndpoint(host="host3.example.com", port=22, protocol="SSH"),
        CryptoEndpoint(host="host4.example.com", port=80, protocol="HTTP"),
        # D-04: reached-but-no-crypto SMTP-STARTTLS endpoint — one of the six protocols
        # _PROTOCOL_KEYS cannot see. Stays in the numerator regardless of tls_version.
        # Phase 265 D-04: built the way the scanner now emits a server that answered
        # without offering STARTTLS (blocker STARTTLS_NOT_OFFERED, no scan_error).
        # Before 265 the scanner stored that server with a scan_error, which this
        # fixture (no scan_error) could not see.
        CryptoEndpoint(
            host="host5.example.com", port=587, protocol="SMTP-STARTTLS",
            tls_blocker_reason="STARTTLS_NOT_OFFERED", scan_error=None,
        ),
        # D-06: ADVISORY is a scanner self-report, not a scanned asset — excluded from
        # both numerator and denominator.
        CryptoEndpoint(
            host="host6.example.com", port=9999, protocol="ADVISORY",
            service_detail="liveness-prepass",
        ),
        # D-07: CLOSED (TIMEOUT/REFUSED/UNREACHABLE) — excluded from both numerator and
        # denominator, the largest correction this phase makes.
        CryptoEndpoint(
            host="host7.example.com", port=8443, protocol="CLOSED",
            scan_error_category="timeout",
        ),
        # D-09: UNKNOWN stays in the denominator, excluded from the numerator.
        CryptoEndpoint(host="host8.example.com", port=12345, protocol="UNKNOWN"),
        # D-05: a real scan target with a truthy scan_error stays in the denominator,
        # excluded from the numerator.
        CryptoEndpoint(
            host="host9.example.com", port=443, protocol="TLS",
            scan_error="connection reset by peer",
        ),
    ]


class EvidenceCoverageRegressionTests(unittest.TestCase):
    def test_coverage_ratio_reaches_numerator_for_protocol_keys_invisible_protocols(self) -> None:
        """The property no hand-built dict can prove: build_evidence_summary sees the raw
        ep.protocol string (SMTP-STARTTLS included) before _PROTOCOL_KEYS filtering, so
        assessed_crypto_count / assessable_endpoint_count correctly counts it even though
        protocol_counts never will.
        """
        evidence = build_evidence_summary(_build_endpoints(), [])
        self.assertEqual(evidence["assessed_crypto_count"], 5)
        self.assertEqual(evidence["assessable_endpoint_count"], 7)
        # Phase 265 D-03/D-04: the STARTTLS_NOT_OFFERED row is assessed, is not a
        # probe error (only host9's scan_error is), and still ticks the
        # STARTTLS-missing motion counter.
        self.assertEqual(evidence["probe_error"]["count"], 1)
        self.assertEqual(evidence["motion_email_starttls_missing_count"], 1)

        confidence = compute_confidence(evidence)
        self.assertEqual(
            confidence["factor_breakdown"]["coverage_ratio"]["value"], 0.7143
        )

    def test_readiness_score_and_protocol_counts_are_pinned_and_unmoved(self) -> None:
        """D-03: the readiness score and protocol_counts must not move except by a deliberate,
        recorded phase decision. Pinned literals here are the direct proof — a future accidental
        edit to _PROTOCOL_KEYS or the coverage counters that leaks into protocol_counts fails
        this test immediately.

        Phase 188 / SCORE-06 (RQ-1) made exactly that deliberate change: _PROTOCOL_KEYS was
        widened to count the email/broker data-in-motion protocol literals (SMTP-STARTTLS,
        SMTPS, IMAPS, IMAP-STARTTLS, POP3S, POP3-STARTTLS, KAFKA-PLAIN, KAFKA-TLS, AMQP-PLAIN,
        AMQPS, AMQPS/AZURE-SERVICEBUS, HTTPS/AWS-SQS, REDIS-PLAIN, REDIS-TLS) so that
        compute_readiness_score()'s data_in_motion assessed-predicate has an honest signal to
        read (previously documented here as deferred _PROTOCOL_KEYS blindness). This fixture's
        host5 endpoint is SMTP-STARTTLS, so it now shows up in protocol_counts as 1 instead of
        being invisible. The `score` assertion below carries its own derivation because Phase 188
        also changed the aggregation formula (exclude-and-rescale) — a second, unrelated cause of
        pin movement from the old 98.

        Score derivation (SCORE-06, not copied from a test run): this fixture has zero DAR
        protocol counts (no POSTGRESQL/MYSQL/etc.) and zero identity signals (certs_observed==0,
        no KERBEROS/SAML/DNSSEC), so data_at_rest and identity_trust are unassessed. The SMTP-
        STARTTLS endpoint now makes data_in_motion assessed (RQ-1 widening). That leaves 4 of 6
        domains assessed: hygiene=24, modern_tls=24, agility_signals=25, data_in_motion=24.
        sum(24, 24, 25, 24) = 97; 97 / (4 * 25) * 100 = 97.0 -> round() = 97. (Pre-188 this
        fixture scored 98 — sum of all six subscores including two fabricated full-25s for
        data_at_rest/identity_trust, divided by the fixed 1.5 — an expected rescale move per
        RESEARCH Pitfall 4, not a regression.)

        999.113 (D1/D2) moved the pin AGAIN, from 97 to 96 — a second, unrelated cause,
        recorded here rather than silently re-derived. `data_in_motion`'s
        `motion_email_plaintext_ratio` (and the other domain/connector ratios, D3) now divide by
        `assessable_endpoint_count` (7 in this fixture) instead of `totals.endpoints` (9) — a
        smaller, more honest denominator that makes the SAME real plaintext-email weakness
        register as a slightly larger penalty. `data_in_motion` moves 24 -> 23; hygiene/
        modern_tls/agility_signals are unaffected because this fixture carries no plaintext-HTTP,
        legacy-TLS, or high-impact-finding signal to divide. sum(24, 24, 25, 23) = 96;
        96 / (4 * 25) * 100 = 96.0 -> round() = 96.

        999.115 moved the pin a THIRD time, 96 -> 76, from two independent causes that
        compose. Recorded here rather than silently re-derived, as the two moves above were.

        Cause 1 — the prevalence curve (change D). Ratio-shaped impacts are now bent by
        `ratio ** PREVALENCE_CURVE_EXPONENT` (0.5) before being weighted, so a small-but-real
        prevalence registers a larger penalty than a straight-line ratio gave it. This fixture
        carries exactly that shape: `modern_tls` moves 24 -> 22 and `data_in_motion` 23 -> 20.
        `hygiene` (24) and `agility_signals` (25) are unmoved — hygiene's signal is already at
        a ratio the curve barely bends, and agility_signals was already a clean 25.
        sum(24, 22, 25, 20) = 91; 91 / (4 * 25) * 100 = 91.0 -> COMPUTED 91.

        Cause 2 — the PQC readiness ceiling (P7a, "no PQC, no 100"). This fixture observes no
        hybrid key exchange (`pqc_hybrid_endpoint_count == 0`), so its ceiling is the top of
        GOOD, 84. The ceiling COMPRESSES rather than clamps: round(84 * 91 / 100) = round(76.44)
        = 76, and `rating_cap_reason` discloses the pre-cap 91.

        The fixture is deliberately NOT marked PQC-ready to isolate it, unlike the fixtures in
        test_scoring_normalization.py and test_score_coverage_disclosure.py. Those exercise one
        named mechanism and want every other ceiling out of the way; this test is a DRIFT CANARY
        for _PROTOCOL_KEYS and the coverage counters, so it should pin whatever the real pipeline
        emits end-to-end, ceilings included. Isolating it would narrow exactly the surface it
        exists to watch.

        Phase 234 (scoring 4.0, a deliberate recorded decision) moved the pin a FOURTH time,
        76 -> 72. Two 4.0 changes reach this fixture. (1) The absolute-count curve
        (penalty = weight x min(1, count / 40) ** 0.5) replaces the share-of-endpoints ratio:
        a count of 1 on a 7-endpoint fixture is now a smaller penalty, so `modern_tls` moves
        22 -> 23 and `data_in_motion` 20 -> 23. (2) The classical-key rule (O-2): this fixture
        carries one RSA and one ECDSA certificate key, which on 3.0 earned the +4 has-ECDSA
        bonus; on 4.0 every classical key costs a flat -8, so `agility_signals` moves 25 -> 16
        (-8 classical, -1 unknown service). `hygiene` stays 24. sum(24, 23, 16, 23) = 86 ->
        COMPUTED 86; the PQC ceiling compresses it: round(84 * 86 / 100) = round(72.24) = 72.
        """
        evidence = build_evidence_summary(_build_endpoints(), [])

        self.assertEqual(
            evidence["protocol_counts"],
            {
                "TLS": 3, "HTTP": 1, "SSH": 1, "UNKNOWN": 1, "KERBEROS": 0, "SAML": 0,
                "DNSSEC": 0, "POSTGRESQL": 0, "MYSQL": 0, "RDS": 0, "S3": 0,
                "AZURE_BLOB": 0, "KUBERNETES": 0, "VAULT": 0, "CONTAINER": 0, "SOURCE": 0,
                "AWS": 0, "AZURE": 0, "GCP": 0, "CLOUD_SQL": 0, "BEARER_TOKEN": 0,
                "OPENAPI": 0, "CODE_SIGNING": 0, "REST_FUZZ": 0,
                "SMTP-STARTTLS": 1, "SMTPS": 0, "IMAPS": 0, "IMAP-STARTTLS": 0, "POP3S": 0,
                "POP3-STARTTLS": 0, "KAFKA-PLAIN": 0, "KAFKA-TLS": 0, "AMQP-PLAIN": 0,
                "AMQPS": 0, "AMQPS/AZURE-SERVICEBUS": 0, "HTTPS/AWS-SQS": 0,
                "REDIS-PLAIN": 0, "REDIS-TLS": 0,
                # 188 review WR-01 (deliberate, recorded change): SMIME/ADCS added
                # to _PROTOCOL_KEYS so identity_trust's assessed-predicate can see
                # SMIME/ADCS-only evidence (ADCS ESC rows carry no cert_not_after,
                # so certs_observed alone cannot register them). Zero in this
                # fixture — the score pin below is unmoved by this widening.
                "SMIME": 0, "ADCS": 0,
            },
        )

        score = compute_readiness_score(evidence)
        # Phase 234 scoring 4.0: was 76, see docstring; Phase 257 SCORE-24
        # neutral entry: 72 -> 70 (subscores below are unmoved).
        self.assertEqual(score["score"], 70)
        # Pin the per-domain subscores too, so a future move lands on the domain that
        # actually moved instead of only on the aggregate. This is what would have
        # localised the 96 -> 76 move to curve D without a probe.
        self.assertEqual(score["subscores"]["hygiene"], 24)
        self.assertEqual(score["subscores"]["modern_tls"], 23)
        self.assertEqual(score["subscores"]["agility_signals"], 16)
        self.assertEqual(score["subscores"]["data_in_motion"], 23)
        # And pin the disclosed pre-cap number, so a ceiling change is distinguishable
        # from a subscore change at the assertion site.
        self.assertEqual(
            score["rating_cap_reason"],
            # Phase 257 SCORE-24 neutral entry: was 72 (computed 86).
            "no post-quantum key exchange observed — score limited to 70 (computed 83)",
        )
        self.assertEqual(score["domains_assessed"], 4)
        self.assertEqual(score["domains_total"], 6)
        self.assertEqual(score["score_divisor"], 1.0)
        self.assertIsNone(score["subscores"]["data_at_rest"])
        self.assertIsNone(score["subscores"]["identity_trust"])

    def test_denominator_base_unchanged_from_totals_endpoints(self) -> None:
        """evidence['totals']['endpoints'] equals len(endpoints) exactly — the OLD denominator
        (used by unknown_ratio and scan_error_ratio, both in scoring.py and confidence.py) is
        untouched by this phase's coverage_ratio rewrite, so those two ratios keep being
        computed against the same base they always were.
        """
        endpoints = _build_endpoints()
        evidence = build_evidence_summary(endpoints, [])
        self.assertEqual(evidence["totals"]["endpoints"], len(endpoints))

    def test_build_evidence_summary_is_deterministic(self) -> None:
        """Mirrors test_intelligence_scoring.py's test_output_is_deterministic: calling
        build_evidence_summary twice on the same input produces two equal dicts.
        """
        endpoints = _build_endpoints()
        a = build_evidence_summary(endpoints, [])
        b = build_evidence_summary(endpoints, [])
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
