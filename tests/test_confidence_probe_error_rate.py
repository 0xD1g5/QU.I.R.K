"""Phase 245 SCORE-12: the confidence high-error-rate ceiling counts probe failures.

Audit W2 (v5.29): one assessed TLS endpoint plus two refused-connector skip rows
(ADVISORY, scan_error_category "internal_target_refused") read scan_error.rate
0.6667 and were capped at 59 LOW, although nothing failed to answer. D-05..D-08:

- evidence gains ``probe_error {count, rate}``: scan_error rows whose category is
  not in the advisory-only set Trends already uses, over the probe rows (all rows
  minus advisory-only error rows, D-06 amended).
- the ceiling reads ``probe_error.rate`` and falls back to ``scan_error.rate``
  for evidence stored before schema 1.5.0 (D-07).
- ``scan_error.count`` / ``scan_error.rate`` and the readiness score do not move.
- CONFIDENCE_FORMULA_VERSION 2.3.0 (2.2.0 before 5.30.1), EVIDENCE_SCHEMA_VERSION 1.5.0 (D-08); 1.6.0
  since Phase 246 (motion_broker_scan_error_count), before 5.30 shipped.
- Phase 257 SCORE-15 (D-12): ``scan_error`` now excludes ADVISORY/CLOSED rows and
  divides by ``assessable_endpoint_count``, so the ADVISORY fixtures below read
  scan_error 0 and the 0.30 scan-error factor scores full; CONFIDENCE_FORMULA_VERSION
  2.4.0. probe_error, and so the ceiling, is unchanged.

Every fixture except the D-07 fallback node is built from real CryptoEndpoint
rows through build_evidence_summary. Constants are imported inside test bodies so
a missing name fails one node instead of hiding the file behind a collection error.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from quirk.intelligence.confidence import compute_confidence
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.scoring import compute_readiness_score
from quirk.models import CryptoEndpoint

REFUSED = "internal_target_refused"
UNREACHABLE = "targets_unreachable"


def _tls_row(host: str = "assessed.example.com") -> CryptoEndpoint:
    return CryptoEndpoint(
        host=host, port=443, protocol="TLS",
        tls_version="TLSv1.3", tls_supported_versions="TLSv1.2,TLSv1.3",
        cert_pubkey_alg="RSA", cert_pubkey_size=2048,
    )


def _advisory_row(category, i: int, detail: str = "1 of 1 targets did not answer") -> CryptoEndpoint:
    return CryptoEndpoint(
        host=f"connector-{i}", port=0, protocol="ADVISORY",
        scan_error=detail, scan_error_category=category,
    )


def _rows(category, n: int = 2):
    return [_tls_row()] + [_advisory_row(category, i) for i in range(n)]


def _evidence(rows):
    return build_evidence_summary(rows, [])


def _ceiling(conf):
    return conf["factor_breakdown"]["high_error_rate_ceiling"]


# ---------------------------------------------------------------------------
# Criterion 2: skip rows no longer cap, outages still do
# ---------------------------------------------------------------------------

def test_refused_skip_rows_do_not_cap():
    conf = compute_confidence(_evidence(_rows(REFUSED)))
    # inverted by Phase 257 SCORE-15 (D-12): the two ADVISORY rows no longer
    # cost the 0.30 scan-error factor (was 80 MEDIUM).
    assert conf["confidence_score"] == 100, conf
    assert conf["confidence_rating"] == "HIGH"
    assert _ceiling(conf)["applied"] is False


def test_unreachable_outages_still_cap():
    conf = compute_confidence(_evidence(_rows(UNREACHABLE)))
    assert conf["confidence_score"] == 59
    assert conf["confidence_rating"] == "LOW"
    ceiling = _ceiling(conf)
    assert ceiling["applied"] is True
    # Phase 257 SCORE-15 (D-12): the outage rows still cap through probe_error;
    # only the uncapped figure rises, because scan_error no longer counts them
    # (was 80).
    assert ceiling["uncapped_score"] == 100


def test_scan_error_block_and_score_unchanged():
    ev = _evidence(_rows(REFUSED))
    # D-05: scoring 4.0 reads the count and the roadmap reads the rate; probe_error
    # does not move them. Phase 257 SCORE-15 (D-12): ADVISORY rows are out of
    # scan_error, so the block is zero (was {"count": 2, "rate": 0.6667}).
    assert ev["scan_error"] == {"count": 0, "rate": 0.0}
    without_probe = {k: v for k, v in ev.items() if k != "probe_error"}
    assert compute_readiness_score(ev) == compute_readiness_score(without_probe)


def test_probe_error_block_shape():
    assert _evidence(_rows(REFUSED))["probe_error"] == {"count": 0, "rate": 0.0}
    assert _evidence(_rows(UNREACHABLE))["probe_error"] == {"count": 2, "rate": 0.6667}
    # A NULL category is a probe failure (matches Trends' _error_weight).
    null_cat = [_tls_row(), _advisory_row(None, 0)]
    assert _evidence(null_cat)["probe_error"] == {"count": 1, "rate": 0.5}


def test_probe_error_equals_scan_error_without_advisory_rows():
    # Ledger 261119 (unanswered-email dilution) must not get worse: with no
    # ADVISORY rows the two blocks are identical. Phase 257 SCORE-15 (D-12): an
    # ADVISORY outage row now counts in probe_error only, so the identity holds
    # on scanned-asset rows and the outage row splits the two blocks.
    rows = [
        _tls_row("a.example.com"),
        _tls_row("b.example.com"),
        CryptoEndpoint(host="mail.example.com", port=25, protocol="SMTP",
                       scan_error="target did not answer", scan_error_category="target_unanswered"),
        CryptoEndpoint(host="c.example.com", port=443, protocol="TLS",
                       scan_error="TIMEOUT: handshake", scan_error_category="timeout"),
    ]
    ev = _evidence(rows)
    assert ev["probe_error"] == ev["scan_error"]
    assert ev["probe_error"] == {"count": 2, "rate": 0.5}
    ev = _evidence(rows + [_advisory_row(UNREACHABLE, 9)])
    assert ev["probe_error"] == {"count": 3, "rate": 0.6}
    assert ev["scan_error"] == {"count": 2, "rate": 0.5}


def test_advisory_set_is_one_object():
    from quirk.intelligence import evidence, trends
    from quirk.scanner import target_outcome

    shared = target_outcome.ADVISORY_ONLY_ERROR_CATEGORIES
    assert trends._ADVISORY_ONLY_CATEGORIES is shared
    assert evidence.ADVISORY_ONLY_ERROR_CATEGORIES is shared
    # Phase 247 SCORE-13: one predicate decides both counters.
    assert (
        evidence.is_advisory_only_error_row
        is trends.is_advisory_only_error_row
        is target_outcome.is_advisory_only_error_row
    )
    assert shared == frozenset(
        {
            "missing_extra", "missing_binary", REFUSED, "coverage_gap",
            "privilege_fallback",
            "invalid_input",  # Phase 247 D-13
            "email_hosts_not_probed",  # Phase 265 D-09
            "broker_hosts_not_probed",  # Phase 277 D-02
        }
    )


def test_old_evidence_falls_back_to_scan_error():
    # D-07: evidence stored before schema 1.5.0 has no probe_error. Hand-built on
    # purpose: no current build_evidence_summary call can produce this shape.
    ev = _evidence(_rows(REFUSED))
    old = {k: v for k, v in ev.items() if k != "probe_error"}
    old["evidence_schema_version"] = "1.4.0"
    # Phase 257 SCORE-15 (D-12): evidence stored before 1.5.0 was also stored
    # before 257, so it carries the old scan_error block for these rows; a live
    # build_evidence_summary now reports {"count": 0, "rate": 0.0} for them.
    old["scan_error"] = {"count": 2, "rate": 0.6667}
    conf = compute_confidence(old)
    assert conf["confidence_score"] == 59
    assert conf["confidence_rating"] == "LOW"
    ceiling = _ceiling(conf)
    assert ceiling["applied"] is True
    assert ceiling["rate_source"] == "scan_error"
    assert ceiling["rate"] == 0.6667


def test_ceiling_block_explains_its_rate():
    ceiling = _ceiling(compute_confidence(_evidence(_rows(REFUSED))))
    assert ceiling["rate"] == 0.0
    assert ceiling["rate_source"] == "probe_error"


def test_mixed_rows_pin_the_denominator():
    # D-06 amended: denominator = all rows minus advisory-only error rows
    # (6 - 3 = 3), so 2 outages read 2/3, not 2/6.
    rows = (
        [_tls_row()]
        + [_advisory_row(UNREACHABLE, i) for i in range(2)]
        + [_advisory_row(REFUSED, 10 + i) for i in range(3)]
    )
    ev = _evidence(rows)
    assert ev["probe_error"] == {"count": 2, "rate": 0.6667}
    # inverted by Phase 257 SCORE-15 (D-12): all five error rows are ADVISORY
    # (was {"count": 5, "rate": 0.8333}).
    assert ev["scan_error"] == {"count": 0, "rate": 0.0}
    ceiling = _ceiling(compute_confidence(ev))
    assert ceiling["applied"] is True
    assert ceiling["rate_source"] == "probe_error"
    assert ceiling["rate"] == 0.6667


def test_scanning_host_limit_rows_do_not_cap():
    """Code review WR-01: rows that record a limit of the scanning host, not a
    failed probe, must not cap confidence.

    A non-root scan of one modern TLS host on a machine with OpenSSL < 3.5
    emits one ``coverage_gap`` ADVISORY row per TLS target (run_scan.py PQC
    advisory fallback) and one ``privilege_fallback`` row (liveness SYN
    pre-pass degraded to TCP connect). Every probe answered, so probe_error is
    0 and the ceiling stays off; the score does not move. Since Phase 257
    SCORE-15 (D-12) both rows are also out of scan_error.
    """
    host_limit_rows = [
        CryptoEndpoint(
            host="assessed.example.com", port=443, protocol="ADVISORY",
            scan_error="PQC-hybrid detection requires host OpenSSL >= 3.5",
            scan_error_category="coverage_gap",
            service_detail="pqc-hybrid-detected|advisory=openssl-too-old",
        ),
        CryptoEndpoint(
            host="liveness-prepass", port=0, protocol="ADVISORY",
            scan_error="liveness pre-pass SYN probe may have degraded to TCP connect",
            scan_error_category="privilege_fallback",
        ),
    ]
    ev = _evidence([_tls_row()] + host_limit_rows)
    assert ev["probe_error"] == {"count": 0, "rate": 0.0}
    # inverted by Phase 257 SCORE-15 (D-12): was {"count": 2, "rate": 0.6667}.
    assert ev["scan_error"] == {"count": 0, "rate": 0.0}
    without_probe = {k: v for k, v in ev.items() if k != "probe_error"}
    assert compute_readiness_score(ev) == compute_readiness_score(without_probe)
    conf = compute_confidence(ev)
    assert _ceiling(conf)["applied"] is False, conf
    assert conf["confidence_rating"] != "LOW", conf


def test_versions():
    from quirk.intelligence.confidence import CONFIDENCE_FORMULA_VERSION

    # Phase 257 SCORE-15 (D-12): scan_error excludes ADVISORY/CLOSED rows (2.4.0).
    assert CONFIDENCE_FORMULA_VERSION == "2.4.0"
    # Phase 246 code review CR-01 added motion_broker_scan_error_count (1.6.0);
    # Phase 257 SCORE-19 added pqc_probe_inconclusive_count (1.7.0).
    assert _evidence(_rows(REFUSED))["evidence_schema_version"] == "1.7.0"


def _api_client():
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db
    from quirk.models import Base

    engine = create_engine(
        f"sqlite:///file:test_probe_error_{uuid.uuid4().hex}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    return TestClient(app), Session


def test_api_scan_reports_evidence_schema_1_5_0(monkeypatch):
    """/api/scan/latest carries the 2.4.0 (2.3.0 before Phase 257, 2.2.0 before 5.30.1) confidence on the refused fixture.

    Narrowed (plan 245-02 allowance): the /api/scan response has no evidence
    summary and no evidence_schema_version field (ScanResponse never exposes
    the evidence dict), so the evidence-version truth (1.7.0 since Phase 257, 1.6.0 since Phase 246) is asserted on
    build_evidence_summary in test_versions, and this node asserts the field is
    absent so a future exposure is noticed rather than assumed.
    """
    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)
    client, Session = _api_client()
    ts = datetime.now(timezone.utc).replace(tzinfo=None)
    db = Session()
    try:
        for row in _rows(REFUSED):
            row.scanned_at = ts
            db.add(row)
        db.commit()
    finally:
        db.close()

    resp = client.get("/api/scan/latest")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    conf = body["confidence"]
    # Phase 257 SCORE-15 (D-12): 2.4.0; the refused ADVISORY rows no longer
    # cost the scan-error factor (was 2.3.0, 80 MEDIUM).
    assert conf["confidence_formula_version"] == "2.4.0"
    assert conf["confidence_score"] == 100
    assert conf["confidence_rating"] == "HIGH"
    assert conf["factor_breakdown"]["high_error_rate_ceiling"]["rate_source"] == "probe_error"
    assert "evidence_schema_version" not in body
