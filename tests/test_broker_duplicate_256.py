"""Phase 256 plan 12 (AGREE-06, D-20..D-22): one weak-cipher broker endpoint is
one finding, History and Trends report the same HIGH count, and every broker
finding carries a ``protocol``.

The 5.29.0 walkthrough's duplicates came from the three broker drivers sharing
one ``port_overrides`` map. This pins the fix at the evaluator, the run_scan
dedupe, the evidence counter, the TS/Python drift and the API boundary.
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings
from quirk.engine.findings_evaluator import (
    derive_report_findings,
    evaluate_broker_endpoints,
)
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.scoring import compute_readiness_score
from quirk.intelligence.trends import finding_key
from tests.fixtures.divergence_rows import FAMILY_ROWS

WEAK_TITLE = "Weak cipher suite on broker TLS endpoint"
ROOT = Path(__file__).resolve().parent.parent


def _high_weak(findings):
    return [f for f in findings
            if f["title"] == WEAK_TITLE and str(f["severity"]).upper() == "HIGH"]


def _score(findings, rows):
    return compute_readiness_score(build_evidence_summary(rows, findings))["score"]


# ---------------------------------------------------------------- evaluator


def test_duplicate_rows_one_finding_on_both_surfaces():
    rows = FAMILY_ROWS["broker_duplicate_rows"]()
    assert len(rows) == 2
    rep = _high_weak(derive_report_findings(rows))
    dash = _high_weak(derive_dashboard_scoring_findings(rows))
    assert len(rep) == 1, rep
    assert len(dash) == 1, dash
    assert dash[0]["protocol"] == rows[0].protocol


def test_two_endpoints_duplicated_two_high_and_same_score_as_deduped():
    rows = FAMILY_ROWS["broker_two_endpoints_duplicated"]()
    deduped = [r for i, r in enumerate(rows) if i % 2 == 0]
    for derive in (derive_report_findings, derive_dashboard_scoring_findings):
        assert len(_high_weak(derive(rows))) == 2
    assert _score(derive_dashboard_scoring_findings(rows), rows) == _score(
        derive_dashboard_scoring_findings(deduped), deduped)
    assert _score(derive_report_findings(rows), rows) == _score(
        derive_report_findings(deduped), deduped)


def test_distinct_endpoints_never_merge():
    rows = FAMILY_ROWS["broker_two_endpoints_duplicated"]()
    got = {(f["host"], f["port"]) for f in evaluate_broker_endpoints(rows)}
    assert len(got) == 2


def test_every_broker_finding_has_protocol():
    rows = FAMILY_ROWS["broker_duplicate_rows"]()
    plain = SimpleNamespace(host="h", port=9092, protocol="KAFKA-PLAIN",
                            cipher_suite="", tls_version="")
    amqp = SimpleNamespace(host="h", port=5672, protocol="AMQP-PLAIN",
                           cipher_suite="", tls_version="")
    redis = SimpleNamespace(host="h", port=6379, protocol="REDIS-PLAIN",
                            cipher_suite="", tls_version="")
    out = evaluate_broker_endpoints(list(rows) + [plain, amqp, redis])
    assert len(out) == 4
    for f in out:
        assert f.get("protocol"), f


# ------------------------------------------------------------ scanner dedupe


def _row(host, port, proto, tls="TLSv1.2", **kw):
    return SimpleNamespace(host=host, port=port, protocol=proto,
                           tls_version=tls, scan_error=None,
                           sslyze_fallback=None, **kw)


def test_run_scan_keeps_every_successful_broker_tls_row():
    """256 review WR-04: the Kafka/RabbitMQ rows store sslyze's first accepted
    suite and the Redis row the negotiated one, so two successful rows at one
    host:port are not duplicates. The scan keeps both (the CBOM and inventory
    see both observations); the evaluator's (host, port, title) seen-set and
    the evidence counter make them one finding and one count."""
    import run_scan

    k = [_row("h", 9093, "KAFKA-TLS", cipher_suite="TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256")]
    r = [_row("h", 9093, "AMQPS"), _row("h", 5671, "AMQPS")]
    rd = [_row("h", 9093, "REDIS-TLS", cipher_suite="TLS_RSA_WITH_AES_128_CBC_SHA"),
          _row("h", 6380, "REDIS-TLS")]
    k2, r2, rd2 = run_scan._dedupe_broker_api_error_rows(k, r, rd)
    assert (k2, r2, rd2) == (k, r, rd)
    again = run_scan._dedupe_broker_api_error_rows(k2, r2, rd2)
    assert again == (k2, r2, rd2)


@pytest.mark.parametrize("reverse", [False, True], ids=["kafka_first", "redis_first"])
def test_distinct_cipher_evidence_gives_one_weak_finding_either_order(reverse):
    rows = FAMILY_ROWS["broker_duplicate_distinct_ciphers"]()
    if reverse:
        rows.reverse()
    for derive in (derive_report_findings, derive_dashboard_scoring_findings):
        assert len(_high_weak(derive(rows))) == 1
    ev = build_evidence_summary(rows, derive_report_findings(rows))
    assert ev["motion_broker_weak_cipher_count"] == 1


def test_evidence_counts_legacy_tls_broker_once_per_host_port():
    """Kept duplicate rows must not double a per-endpoint counter."""
    rows = [_row("h", 9093, proto, tls="TLSv1", cipher_suite="")
            for proto in ("KAFKA-TLS", "AMQPS")]
    ev = build_evidence_summary(rows, [])
    assert ev["motion_broker_weak_tls_count"] == 1


def test_run_scan_dedupe_leaves_plaintext_and_other_ports_alone():
    import run_scan

    k = [_row("h", 9092, "KAFKA-PLAIN", tls=None)]
    r = [_row("h", 9092, "AMQP-PLAIN", tls=None)]
    rd = [_row("h", 9093, "REDIS-TLS")]
    k2, r2, rd2 = run_scan._dedupe_broker_api_error_rows(k, r, rd)
    assert (k2, r2, rd2) == (k, r, rd)


def test_run_scan_dedupe_api_error_behaviour_unchanged():
    import run_scan
    from quirk.scanner.tls_scanner import FALLBACK_API_ERROR

    def err(proto):
        e = _row("h", 9093, proto, tls=None)
        e.sslyze_fallback = FALLBACK_API_ERROR
        return e

    k2, r2, rd2 = run_scan._dedupe_broker_api_error_rows(
        [err("KAFKA-TLS")], [err("AMQPS")], [err("REDIS-TLS")])
    assert (len(k2), len(r2), len(rd2)) == (1, 0, 0)


# ------------------------------------------------------------------ evidence


def test_evidence_counts_weak_cipher_broker_once_per_host_port():
    rows = FAMILY_ROWS["broker_duplicate_rows"]()
    ev = build_evidence_summary(rows, derive_dashboard_scoring_findings(rows))
    assert ev["motion_broker_weak_cipher_count"] == 1


# --------------------------------------------------------------------- drift


def test_broker_protocols_python_equals_typescript():
    from quirk.engine.findings_evaluator import BROKER_PROTOCOLS

    src = (ROOT / "src/dashboard/src/pages/findings.tsx").read_text(encoding="utf-8")
    block = re.search(r"export const BROKER_PROTOCOLS = \[(.*?)\] as const", src, re.S)
    assert block, "BROKER_PROTOCOLS not found in findings.tsx"
    ts = set(re.findall(r'"([^"]+)"', block.group(1)))
    assert ts and ts == set(BROKER_PROTOCOLS)


# -------------------------------------------------------------- API boundary


def test_history_findings_trends_agree_on_duplicated_broker_rows():
    from quirk.models import CryptoEndpoint
    from tests.test_dashboard_scan_history import (
        _make_client_and_session,
    )

    client, Session = _make_client_and_session()
    run = "2026-11-10T10:00:00"
    ts = datetime(2026, 11, 10, 10, 0, 0)
    db = Session()
    try:
        for proto in ("KAFKA-TLS", "AMQPS"):
            db.add(CryptoEndpoint(
                host="10.9.9.9", port=9093, protocol=proto, scanned_at=ts,
                scan_run_id=run, tls_version="TLSv1.2",
                cipher_suite="TLS_RSA_WITH_AES_128_CBC_SHA", severity=None,
            ))
        db.commit()
        eps = db.query(CryptoEndpoint).all()
        unique_keys = {finding_key(f)
                       for f in derive_dashboard_scoring_findings(eps)
                       if str(f["severity"]).upper() in ("HIGH", "CRITICAL")}
    finally:
        db.close()

    history = next(s for s in client.get("/api/scans").json()
                   if s["scan_id"] == run)
    latest = client.get("/api/scan/latest", params={"scan_id": run}).json()
    page_high = sum(1 for f in latest["findings"]
                    if f["severity"] in ("CRITICAL", "HIGH"))
    timeline = client.get("/api/trends/timeline?n=30").json()["sessions"]
    assert len(timeline) == 1
    weak = [f for f in latest["findings"] if f["title"] == WEAK_TITLE]
    assert len(weak) == 1
    assert weak[0]["protocol"] in ("KAFKA-TLS", "AMQPS")
    counts = {
        history["finding_counts"]["high"],
        page_high,
        timeline[0]["finding_counts"]["high"],
        len(unique_keys),
    }
    assert counts == {1}, counts
