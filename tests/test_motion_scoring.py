"""RED tests for Phase 34 motion_ evidence counters and scoring weights.

Mirrors tests/test_dar_storage_scoring.py shape. Phase 34 adds 6 motion_ counters
in build_evidence_summary() and 5 motion_*_ratio entries + "motion_" profile
multiplier in scoring. data_in_motion appears as the 6th subscore key.
"""
from datetime import datetime, timezone
from unittest.mock import MagicMock


def _ep(protocol: str, *, tls_version: str = "", cipher_suite: str = "",
        service_detail: str = ""):
    """MagicMock endpoint stub. Mirrors tests/test_dar_storage_scoring.py:_ep()
    with two additional kwargs (tls_version, cipher_suite) that motion counters
    read."""
    ep = MagicMock()
    ep.protocol = protocol
    ep.service_detail = service_detail
    ep.tls_version = tls_version
    ep.cipher_suite = cipher_suite
    ep.scanned_at = datetime(2026, 4, 28, tzinfo=timezone.utc).replace(tzinfo=None)
    ep.scan_error = None
    ep.tls_blocker_reason = ""
    ep.cert_pubkey_alg = ""
    ep.cert_pubkey_size = None
    ep.cert_not_after = None
    ep.cert_subject = ""
    ep.cert_issuer = ""
    ep.tls_supported_versions = ""
    ep.host = "test-host"
    ep.port = 0
    return ep


# ---------- MOTION-01: counter keys present + tick correctly ----------

def test_motion_keys_present_in_summary():
    """All 6 motion_ count keys + 5 motion_ ratio keys appear in the summary
    dict, even with zero endpoints."""
    from quirk.intelligence.evidence import build_evidence_summary
    result = build_evidence_summary([])
    for key in (
        "motion_email_starttls_missing_count",
        "motion_email_plaintext_count",
        "motion_email_weak_cipher_count",
        "motion_broker_plaintext_count",
        "motion_broker_weak_tls_count",
        "motion_broker_weak_cipher_count",
        "motion_email_plaintext_ratio",
        "motion_email_weak_cipher_ratio",
        "motion_broker_plaintext_ratio",
        "motion_broker_weak_tls_ratio",
        "motion_broker_weak_cipher_ratio",
    ):
        assert key in result, f"missing key {key}"


def test_motion_broker_plaintext_count_kafka():
    from quirk.intelligence.evidence import build_evidence_summary
    result = build_evidence_summary([_ep("KAFKA-PLAIN")])
    assert result["motion_broker_plaintext_count"] == 1


def test_motion_broker_plaintext_count_amqp_and_redis():
    from quirk.intelligence.evidence import build_evidence_summary
    result = build_evidence_summary([
        _ep("AMQP-PLAIN"),
        _ep("REDIS-PLAIN"),
    ])
    assert result["motion_broker_plaintext_count"] == 2


def test_motion_broker_weak_tls_count():
    """TLS 1.0 / 1.1 / SSLv3 on a TLS-enabled broker protocol ticks the counter,
    once per endpoint (256 review WR-04: the stub's shared host:port is given
    distinct ports so the three rows are three endpoints)."""
    from quirk.intelligence.evidence import build_evidence_summary
    rows = [
        _ep("KAFKA-TLS", tls_version="TLSv1.0", cipher_suite="ECDHE-RSA-AES128-GCM-SHA256"),
        _ep("AMQPS",     tls_version="TLSv1.1", cipher_suite="ECDHE-RSA-AES128-GCM-SHA256"),
        _ep("REDIS-TLS", tls_version="TLSv1.2", cipher_suite="ECDHE-RSA-AES128-GCM-SHA256"),  # not weak
    ]
    for port, row in zip((9093, 5671, 6380), rows):
        row.port = port
    result = build_evidence_summary(rows)
    assert result["motion_broker_weak_tls_count"] == 2


def test_motion_broker_weak_cipher_count():
    """RSA-only / 3DES / RC4 / non-PFS AES-SHA on broker TLS ticks the counter
    (mirrors risk_engine.py:564–567)."""
    from quirk.intelligence.evidence import build_evidence_summary
    result = build_evidence_summary([
        _ep("KAFKA-TLS", tls_version="TLSv1.2", cipher_suite="TLS_RSA_WITH_AES_128_CBC_SHA"),
        _ep("AMQPS",     tls_version="TLSv1.2", cipher_suite="ECDHE-RSA-AES128-GCM-SHA256"),  # strong
    ])
    assert result["motion_broker_weak_cipher_count"] == 1


def test_motion_email_starttls_missing_count():
    """SMTP/IMAP/POP3 STARTTLS protocols with empty tls_version (handshake
    never completed) tick motion_email_starttls_missing_count."""
    from quirk.intelligence.evidence import build_evidence_summary
    result = build_evidence_summary([
        _ep("SMTP-STARTTLS"),  # tls_version=""
        _ep("IMAP-STARTTLS"),  # tls_version=""
        _ep("POP3-STARTTLS", tls_version="TLSv1.2", cipher_suite="ECDHE-RSA-AES128-GCM-SHA256"),  # OK, no tick
    ])
    assert result["motion_email_starttls_missing_count"] == 2


def test_motion_email_plaintext_count():
    """SMTPS/IMAPS/POP3S with empty tls_version (implicit TLS port answered
    but handshake never completed) ticks motion_email_plaintext_count."""
    from quirk.intelligence.evidence import build_evidence_summary
    result = build_evidence_summary([
        _ep("SMTPS"),  # tls_version=""
        _ep("IMAPS"),  # tls_version=""
        _ep("POP3S", tls_version="TLSv1.2", cipher_suite="ECDHE-RSA-AES128-GCM-SHA256"),  # OK
    ])
    assert result["motion_email_plaintext_count"] == 2


def test_motion_email_weak_cipher_count():
    """Per orchestrator decision A5: HIGH-only cipher predicate, mirrors
    risk_engine.py:483–489 — TLS_RSA_WITH_*, 3DES, RC4 on email TLS."""
    from quirk.intelligence.evidence import build_evidence_summary
    result = build_evidence_summary([
        _ep("SMTPS",          tls_version="TLSv1.2", cipher_suite="TLS_RSA_WITH_AES_128_CBC_SHA"),
        _ep("IMAP-STARTTLS",  tls_version="TLSv1.2", cipher_suite="ECDHE-RSA-AES128-GCM-SHA256"),  # strong
    ])
    assert result["motion_email_weak_cipher_count"] == 1


# ---------- MOTION-02: 5 weights + MOTION-03: profile multipliers ----------

def test_score_weights_motion_values():
    """All 5 motion_*_ratio weights LOCKED per D-03."""
    from quirk.intelligence.scoring import SCORE_WEIGHTS
    assert SCORE_WEIGHTS["motion_email_plaintext_ratio"] == 12.0
    assert SCORE_WEIGHTS["motion_email_weak_cipher_ratio"] == 6.0
    assert SCORE_WEIGHTS["motion_broker_plaintext_ratio"] == 14.0
    assert SCORE_WEIGHTS["motion_broker_weak_tls_ratio"] == 8.0
    assert SCORE_WEIGHTS["motion_broker_weak_cipher_ratio"] == 6.0


def test_profile_multipliers_motion():
    """PROFILE_MULTIPLIERS gains "motion_" prefix in all 3 profiles per D-08."""
    from quirk.intelligence.scoring import PROFILE_MULTIPLIERS
    assert PROFILE_MULTIPLIERS["strict"]["motion_"] == 1.4
    assert PROFILE_MULTIPLIERS["balanced"]["motion_"] == 1.0
    assert PROFILE_MULTIPLIERS["lenient"]["motion_"] == 0.7


# ---------- MOTION-04: data_in_motion subscore + measurable movement ----------

def test_subscores_includes_data_in_motion():
    """compute_readiness_score() returns data_in_motion as a named subscore key
    even with zero motion evidence."""
    from quirk.intelligence.scoring import compute_readiness_score
    result = compute_readiness_score({"totals": {"endpoints": 4, "findings": 0}})
    assert "data_in_motion" in result["subscores"]


def test_motion_subscore_lowers_with_findings():
    """SC-1 / D-09 — relative assertion only (no absolute equality per A3).

    Phase 188 SCORE-06: data_in_motion's assessed-predicate reads protocol_counts
    (KAFKA-PLAIN among other motion literals) -- both fixtures populate
    protocol_counts["KAFKA-PLAIN"] = 4 (4 broker endpoints actually scanned in both
    cases; only motion_broker_plaintext_count differs) so data_in_motion is assessed
    in both, matching how build_evidence_summary always populates protocol_counts
    alongside the derived counts in the real pipeline.
    """
    from quirk.intelligence.scoring import compute_readiness_score
    baseline = compute_readiness_score({
        "totals": {"endpoints": 4, "findings": 0},
        "protocol_counts": {"KAFKA-PLAIN": 4},
        "motion_broker_plaintext_count": 0,
    }, profile="balanced")
    bad = compute_readiness_score({
        "totals": {"endpoints": 4, "findings": 2},
        "protocol_counts": {"KAFKA-PLAIN": 4},
        "motion_broker_plaintext_count": 2,
    }, profile="balanced")
    assert bad["subscores"]["data_in_motion"] < baseline["subscores"]["data_in_motion"]
    assert bad["score"] < baseline["score"]


def test_top_drivers_surfaces_motion():
    """D-10 — when motion counters dominate, a motion driver appears in
    top drivers."""
    from quirk.intelligence.scoring import compute_readiness_score
    result = compute_readiness_score({
        "totals": {"endpoints": 4, "findings": 4},
        # 999.115 P5c: populate protocol_counts so data_in_motion is actually
        # ASSESSED. Drivers now come only from assessed domains, so a fixture
        # carrying motion counters without any motion protocol observed
        # describes a state the real evidence builder cannot produce — and this
        # test previously passed only because the driver list ignored the
        # assessed predicate entirely.
        "protocol_counts": {"KAFKA-PLAIN": 4},
        "motion_broker_plaintext_count": 4,
    }, profile="balanced")
    labels = [d["reason"] for d in result.get("drivers", [])]
    assert any(
        ("Plaintext broker" in lbl) or ("broker" in lbl.lower() and "plaintext" in lbl.lower())
        for lbl in labels
    ), f"no motion driver in top drivers: {labels}"


def test_legacy_evidence_no_motion_keys_full_credit():
    """D-12 — legacy scans without motion_ keys must not raise; relative
    assertion: data_in_motion equals the zero-motion baseline (no penalty)."""
    from quirk.intelligence.scoring import compute_readiness_score
    legacy = compute_readiness_score({
        "totals": {"endpoints": 4, "findings": 0},
    })
    explicit_zero = compute_readiness_score({
        "totals": {"endpoints": 4, "findings": 0},
        "motion_broker_plaintext_count": 0,
        "motion_broker_weak_tls_count": 0,
        "motion_broker_weak_cipher_count": 0,
        "motion_email_plaintext_count": 0,
        "motion_email_starttls_missing_count": 0,
        "motion_email_weak_cipher_count": 0,
    })
    assert legacy["subscores"]["data_in_motion"] == explicit_zero["subscores"]["data_in_motion"]


def test_profile_strict_increases_motion_penalty():
    """D-08 — strict profile (1.4×) lowers data_in_motion more than balanced
    when motion counters are present.

    Phase 188 SCORE-06: protocol_counts["KAFKA-PLAIN"] = 4 makes data_in_motion
    assessed (see test_motion_subscore_lowers_with_findings for the full rationale).
    """
    from quirk.intelligence.scoring import compute_readiness_score
    evidence = {
        "totals": {"endpoints": 4, "findings": 2},
        "protocol_counts": {"KAFKA-PLAIN": 4},
        "motion_broker_plaintext_count": 2,
    }
    balanced = compute_readiness_score(evidence, profile="balanced")
    strict = compute_readiness_score(evidence, profile="strict")
    assert strict["subscores"]["data_in_motion"] <= balanced["subscores"]["data_in_motion"]
    # And in the dominating-counter case strictly less:
    assert strict["score"] <= balanced["score"]


# ---------- Phase 228 XSURF-08: unanswered mail probes are not plaintext ----------

_FIXED_SCAN_TIME = datetime(2026, 10, 15)


def _tls_row(host, *, versions="TLSv1.2,TLSv1.3", version="TLSv1.3"):
    from quirk.models import CryptoEndpoint
    return CryptoEndpoint(
        host=host, port=443, protocol="TLS", scanned_at=_FIXED_SCAN_TIME,
        tls_version=version, cipher_suite="TLS_AES_256_GCM_SHA384",
        tls_supported_versions=versions,
    )


def _unanswered_rows(hosts, blocker):
    from quirk.models import CryptoEndpoint
    from quirk.scanner.email_scanner import EMAIL_PORTS
    return [
        CryptoEndpoint(
            host=h, port=port, protocol=label, scanned_at=_FIXED_SCAN_TIME,
            tls_blocker_reason=blocker, tls_version="",
            service_detail=f"{label}:{port}",
        )
        for h in hosts
        for (port, label, _sd, _enum) in EMAIL_PORTS
    ]


def _assert_unanswered_excluded(blocker):
    from quirk.intelligence.evidence import build_evidence_summary
    from quirk.intelligence.scoring import compute_readiness_score
    from quirk.scanner.email_scanner import EMAIL_PORTS
    rows = _unanswered_rows(["mail-host"], blocker) + [
        _tls_row("a.example"), _tls_row("b.example")]
    ev = build_evidence_summary(rows)
    assert ev["motion_email_starttls_missing_count"] == 0
    assert ev["motion_email_plaintext_count"] == 0
    for label in {row[1] for row in EMAIL_PORTS}:
        assert ev["protocol_counts"].get(label, 0) == 0
    assert compute_readiness_score(ev)["subscores"]["data_in_motion"] is None


def test_refused_email_rows_leave_data_in_motion_unassessed():
    _assert_unanswered_excluded("CONNECTION_REFUSED")


def test_timeout_email_rows_are_excluded_like_refused():
    _assert_unanswered_excluded("TIMEOUT")


def test_refused_email_rows_do_not_dilute_coverage():
    from quirk.intelligence.evidence import build_evidence_summary
    from quirk.intelligence.scoring import compute_readiness_score
    tls = [_tls_row("a.example"),
           _tls_row("b.example", versions="TLSv1.1,TLSv1.2,TLSv1.3")]
    refused = _unanswered_rows(["m1", "m2"], "CONNECTION_REFUSED")
    ev = build_evidence_summary(tls + refused)
    base = build_evidence_summary(tls)
    assert ev["assessable_endpoint_count"] == 2
    assert ev["assessed_crypto_count"] == 2
    assert compute_readiness_score(ev)["score"] == compute_readiness_score(base)["score"]
    assert compute_readiness_score(ev)["score"] == 81  # measured; scoring 4.0 (Phase 234): was 73 on 3.0


def test_scan_error_email_row_still_counts():
    """D-15 guard: a server that answered but errored is not 'unanswered'."""
    from quirk.intelligence.evidence import build_evidence_summary
    from quirk.models import CryptoEndpoint
    row = CryptoEndpoint(
        host="h", port=25, protocol="SMTP-STARTTLS", scanned_at=_FIXED_SCAN_TIME,
        scan_error="STARTTLS extension not supported by server",
        tls_blocker_reason="", tls_version="")
    assert build_evidence_summary([row])["motion_email_starttls_missing_count"] == 1


def test_timeout_blocker_with_tls_version_still_counts():
    from quirk.intelligence.evidence import build_evidence_summary
    from quirk.models import CryptoEndpoint
    row = CryptoEndpoint(
        host="h", port=465, protocol="SMTPS", scanned_at=_FIXED_SCAN_TIME,
        tls_blocker_reason="TIMEOUT", tls_version="TLSv1.2",
        cipher_suite="TLS_RSA_WITH_AES_128_CBC_SHA")
    ev = build_evidence_summary([row])
    assert ev["protocol_counts"]["SMTPS"] == 1
    assert ev["motion_email_weak_cipher_count"] == 1


def test_email_probe_protocols_match_scanner_table():
    from quirk.intelligence.evidence import _EMAIL_PROBE_PROTOCOLS
    from quirk.scanner.email_scanner import EMAIL_PORTS
    assert _EMAIL_PROBE_PROTOCOLS == {row[1] for row in EMAIL_PORTS}


# ---------- Phase 246 code review CR-01: broker sslyze API-error rows ----------

def _broker_api_error_row(protocol="KAFKA-TLS", port=9093):
    from quirk.scanner.broker_scanner import _sslyze_api_error_row
    return _sslyze_api_error_row("broker.example", port, protocol,
                                 "AttributeError", _FIXED_SCAN_TIME)


def test_broker_api_error_row_leaves_data_in_motion_unassessed():
    """CR-01: a D-20 error row assessed no TLS, so it must not turn
    data_in_motion from 'not assessed' into a clean 25/25 domain."""
    from quirk.intelligence.evidence import build_evidence_summary
    from quirk.intelligence.scoring import compute_readiness_score
    tls_only = build_evidence_summary([_tls_row("a.example")])
    with_err = build_evidence_summary([_tls_row("a.example"), _broker_api_error_row()])
    assert compute_readiness_score(tls_only)["subscores"]["data_in_motion"] is None
    assert with_err["motion_broker_scan_error_count"] == 1
    # protocol_counts is never edited (reports, CBOM and dashboard read it).
    assert with_err["protocol_counts"]["KAFKA-TLS"] == 1
    assert compute_readiness_score(with_err)["subscores"]["data_in_motion"] is None


def test_broker_api_error_row_does_not_hide_a_real_broker_row():
    """The subtraction is floored per row: a real KAFKA-TLS row beside an
    error row still makes data_in_motion assessed."""
    from quirk.intelligence.evidence import build_evidence_summary
    from quirk.intelligence.scoring import compute_readiness_score
    from quirk.models import CryptoEndpoint
    real = CryptoEndpoint(
        host="broker.example", port=9094, protocol="KAFKA-TLS",
        scanned_at=_FIXED_SCAN_TIME, tls_version="TLSv1.3",
        cipher_suite="TLS_AES_256_GCM_SHA384")
    ev = build_evidence_summary([_tls_row("a.example"), real, _broker_api_error_row()])
    assert ev["motion_broker_scan_error_count"] == 1
    assert compute_readiness_score(ev)["subscores"]["data_in_motion"] is not None


def test_broker_api_error_row_emits_no_motion_finding():
    """CR-01: the dashboard must not say an unassessed port 'is using TLS'."""
    from quirk.dashboard.api.routes.scan import _derive_motion_findings
    for proto, port in (("KAFKA-TLS", 9093), ("AMQPS", 5671)):
        assert _derive_motion_findings([_broker_api_error_row(proto, port)]) == []


def test_closed_form_matches_scorer_on_broker_api_error_row():
    """The written closed-form spec subtracts the same rows the scorer does."""
    import importlib
    from quirk.intelligence.evidence import build_evidence_summary
    cf = importlib.import_module("scripts.p2b_closed_form")
    ev = build_evidence_summary([_tls_row("a.example"), _broker_api_error_row()])
    assert cf._motion_protocol_sum(ev) == 0


def _redis_tls_timeout_row():
    """A pre-Phase-246 REDIS-TLS error row (broker_scanner._probe_redis_tls on
    a dropped-packet port): scan_error, no tls_version, NO sslyze marker."""
    from quirk.models import CryptoEndpoint
    return CryptoEndpoint(
        host="cache.example", port=6380, protocol="REDIS-TLS",
        service_detail="REDIS-TLS:6380", scan_error="timed out",
        scanned_at=_FIXED_SCAN_TIME)


def test_redis_tls_error_row_scores_as_before_phase_246():
    """Review iteration 2 CR-01: only the D-20 sslyze_fallback == "api_error"
    marker un-assesses data_in_motion. A REDIS-TLS timeout row (Redis does not
    use sslyze) must score exactly what base 4be74882 scored on this input:
    82, 4 domains, data_in_motion 25 (measured by running this input against
    `git archive 4be74882`; at eb655c97 it gave data_in_motion None). The
    review quoted 76 for its own TLS row fixture; the property locked here is
    "identical to base", on this file's _tls_row. Phase 257 SCORE-24 neutral
    entry moved the headline 82 -> 81 for every input of this shape (the base
    anchors it now); domains and subscores are unchanged."""
    from quirk.intelligence.evidence import build_evidence_summary
    from quirk.intelligence.scoring import compute_readiness_score
    ev = build_evidence_summary([_tls_row("a.example"), _redis_tls_timeout_row()])
    assert ev["motion_broker_scan_error_count"] == 0
    result = compute_readiness_score(ev)
    assert result["score"] == 81  # Phase 257 SCORE-24 neutral entry: was 82
    assert sum(1 for v in result["subscores"].values() if v is not None) == 4
    assert result["subscores"]["data_in_motion"] == 25


def test_redis_tls_error_row_keeps_its_motion_finding():
    """Review iteration 2 CR-01: the dashboard finding for a non-sslyze broker
    error row is unchanged from base 4be74882."""
    from quirk.dashboard.api.routes.scan import _derive_motion_findings
    out = _derive_motion_findings([_redis_tls_timeout_row()])
    assert len(out) == 1
    # Phase 279 D-26/D-29: still one row, now INFO "TLS not confirmed" (was LOW "is using TLS").
    assert (out[0].severity, out[0].title) == ("INFO", "REDIS-TLS TLS not confirmed")


def test_broker_marker_check_is_magicmock_safe():
    """A MagicMock endpoint auto-vivifies sslyze_fallback; it must not count."""
    from quirk.intelligence.evidence import build_evidence_summary
    ep = _ep("KAFKA-TLS")
    ep.scan_error = "boom"
    assert build_evidence_summary([ep])["motion_broker_scan_error_count"] == 0


def test_broker_api_error_row_does_not_move_the_score():
    """Review iteration 2 WR-01 (D-10): before Phase 246 the broker dropped an
    endpoint whose sslyze call raised, so the D-20 error row must leave the
    score and every subscore exactly where the healthy rows alone put them.
    It stays out of assessable_endpoint_count and scan_error {count, rate};
    it still shows in totals.endpoints, protocol_counts and probe_error."""
    from quirk.intelligence.evidence import build_evidence_summary
    from quirk.intelligence.scoring import compute_readiness_score
    healthy = [_tls_row("a.example"), _tls_row("b.example")]
    base_ev = build_evidence_summary(healthy)
    err_ev = build_evidence_summary(healthy + [_broker_api_error_row()])
    base, with_err = compute_readiness_score(base_ev), compute_readiness_score(err_ev)
    assert with_err["score"] == base["score"] == 84  # measured on this file's _tls_row
    assert with_err["subscores"] == base["subscores"]
    assert err_ev["assessable_endpoint_count"] == base_ev["assessable_endpoint_count"] == 2
    assert err_ev["scan_error"] == base_ev["scan_error"] == {"count": 0, "rate": 0.0}
    assert err_ev["totals"]["endpoints"] == 3
    assert err_ev["protocol_counts"]["KAFKA-TLS"] == 1
    assert err_ev["probe_error"]["count"] == 1


def test_redis_tls_error_row_still_counts_as_a_scan_error():
    """WR-01's exclusion is marker-keyed: a non-sslyze broker error row keeps
    its pre-Phase-246 scan_error and coverage counts."""
    from quirk.intelligence.evidence import build_evidence_summary
    ev = build_evidence_summary([_tls_row("a.example"), _redis_tls_timeout_row()])
    assert ev["scan_error"]["count"] == 1
    assert ev["assessable_endpoint_count"] == 2
