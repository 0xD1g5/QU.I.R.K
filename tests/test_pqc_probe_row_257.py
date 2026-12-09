"""Phase 257 SCORE-20 (D-20, D-25): the PQC probe's extra TLS row.

When the PQC probe detects X25519MLKEM768 it writes a second ``protocol="TLS"``
row at the same host:port as the real TLS row (``run_scan.py``, the genuine
component path): ``service_detail="pqc-hybrid-detected|group=X25519MLKEM768"``,
no certificate fields, no ``scan_error``. Before Phase 257 that row was counted
as "N TLS endpoints failed handshake" on the Certificates and print pages and
as a member of the key-reuse population M.

One predicate defines the row, ``quirk.util.tls_rows.is_pqc_probe_row``, and
one constant defines its SQL form, ``PQC_PROBE_SERVICE_DETAIL_PREFIX``. This
file proves the predicate, the ``/api/scan/latest`` ``excluded_cert_count``
call site (API boundary), the key-reuse ``total`` call site, and that the
Python predicate and the SQL filter select the same rows.

The burndown leg (D-22) is appended by plan 257-09 and the evidence/executive
TLS-count legs by plan 257-10.
"""
from __future__ import annotations

import datetime
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from quirk.intelligence.key_reuse import compute_key_reuse_clusters
from quirk.models import Base, CryptoEndpoint
from quirk.util.tls_rows import PQC_PROBE_SERVICE_DETAIL_PREFIX, is_pqc_probe_row

PROBE_DETAIL = "pqc-hybrid-detected|group=X25519MLKEM768"
ADVISORY_DETAIL = "pqc-hybrid-detected|advisory=openssl-too-old"
FINGERPRINT = "a" * 64


def _ns(**kwargs):
    defaults = dict(protocol="TLS", service_detail=None, scan_error=None, cert_subject=None)
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


# ---------------------------------------------------------------------------
# Predicate
# ---------------------------------------------------------------------------


def test_predicate_constant_is_the_scanner_sentinel():
    assert PQC_PROBE_SERVICE_DETAIL_PREFIX == "pqc-hybrid-detected"
    assert PROBE_DETAIL.startswith(PQC_PROBE_SERVICE_DETAIL_PREFIX)


def test_predicate_true_for_probe_row_shape():
    ep = _ns(
        protocol="TLS",
        service_detail=PROBE_DETAIL,
        tls_version="TLSv1.3",
        cipher_suite="X25519MLKEM768",
    )
    assert is_pqc_probe_row(ep) is True


@pytest.mark.parametrize(
    "ep",
    [
        pytest.param(
            _ns(protocol="TLS", service_detail="nginx", cert_subject="CN=example.com"),
            id="real-tls-row",
        ),
        pytest.param(
            _ns(protocol="ADVISORY", service_detail=ADVISORY_DETAIL, scan_error="old openssl"),
            id="old-openssl-advisory-row",
        ),
        pytest.param(_ns(protocol="TLS", service_detail=None), id="tls-service-detail-none"),
        pytest.param(_ns(protocol="tls", service_detail=PROBE_DETAIL), id="lowercase-protocol"),
    ],
)
def test_predicate_false_for_non_probe_rows(ep):
    assert is_pqc_probe_row(ep) is False


# ---------------------------------------------------------------------------
# Seeding helpers (shape mirrors tests/test_cert_phantom_filter.py)
# ---------------------------------------------------------------------------


def _make_session_factory():
    db_name = f"test_pqc_probe_row_257_{uuid.uuid4().hex}"
    engine = create_engine(
        f"sqlite:///file:{db_name}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine, autoflush=False, autocommit=False)


def _client_and_session():
    from fastapi.testclient import TestClient

    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db

    engine, TestingSession = _make_session_factory()

    def _override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app, headers={"X-Quirk-Request": "1"})
    return client, TestingSession, engine


SCANNED_AT = datetime.datetime(2026, 12, 8, 12, 0, 0)
SCAN_RUN_ID = SCANNED_AT.isoformat()


def _real_row(host="10.0.0.1", port=443):
    return CryptoEndpoint(
        host=host,
        port=port,
        protocol="TLS",
        scanned_at=SCANNED_AT,
        scan_run_id=SCAN_RUN_ID,
        tls_version="TLSv1.3",
        cipher_suite="TLS_AES_256_GCM_SHA384",
        cert_subject="CN=example.com",
        cert_pubkey_alg="RSA",
        cert_pubkey_size=2048,
        cert_spki_fingerprint=FINGERPRINT,
    )


def _probe_row(host="10.0.0.1", port=443):
    """The exact shape run_scan.py writes on the genuine-detection path."""
    return CryptoEndpoint(
        host=host,
        port=port,
        protocol="TLS",
        scanned_at=SCANNED_AT,
        scan_run_id=SCAN_RUN_ID,
        service_detail=PROBE_DETAIL,
        tls_version="TLSv1.3",
        cipher_suite="X25519MLKEM768",
    )


def _seed(TestingSession, rows):
    db = TestingSession()
    try:
        for row in rows:
            db.add(row)
        db.commit()
    finally:
        db.close()


# ---------------------------------------------------------------------------
# API boundary: /api/scan/latest excluded_cert_count (D-06, D-25)
# ---------------------------------------------------------------------------


def test_probe_row_is_not_a_failed_handshake_on_scan_latest():
    client, TestingSession, engine = _client_and_session()
    try:
        _seed(TestingSession, [_real_row(), _probe_row()])
        resp = client.get("/api/scan/latest")
        assert resp.status_code == 200
        data = resp.json()
        assert data["excluded_cert_count"] == 0
        assert len(data["certificates"]) == 1
    finally:
        client.close()
        engine.dispose()


def test_genuine_failed_handshake_still_counts_beside_probe_row():
    """T-257-06: only probe rows are dropped; a real failure still counts."""
    client, TestingSession, engine = _client_and_session()
    try:
        failed = CryptoEndpoint(
            host="10.0.0.2",
            port=443,
            protocol="TLS",
            scanned_at=SCANNED_AT,
            scan_run_id=SCAN_RUN_ID,
            scan_error="handshake_failed: connection reset",
        )
        _seed(TestingSession, [_real_row(), _probe_row(), failed])
        resp = client.get("/api/scan/latest")
        assert resp.status_code == 200
        assert resp.json()["excluded_cert_count"] == 1
    finally:
        client.close()
        engine.dispose()


# ---------------------------------------------------------------------------
# Key reuse population (D-20, D-25)
# ---------------------------------------------------------------------------


def test_probe_row_is_not_a_key_reuse_member():
    engine, TestingSession = _make_session_factory()
    session = TestingSession()
    try:
        session.add_all([_real_row(), _probe_row()])
        session.commit()
        result = compute_key_reuse_clusters(session, SCAN_RUN_ID)
        assert result["total"] == 1
        assert result["fingerprinted"] == 1
        assert result["clusters"] == []
        # Unscoped (the report's cross-scan call) agrees.
        assert compute_key_reuse_clusters(session)["total"] == 1
    finally:
        session.close()
        engine.dispose()


def test_python_and_sql_probe_filters_select_the_same_rows():
    """Parity: the SQL filter keeps exactly the rows the predicate rejects.

    Includes a NULL ``service_detail`` TLS row (the NULL-safe branch) and a
    non-probe ``service_detail`` row.
    """
    from quirk.intelligence.key_reuse import _not_pqc_probe_row

    engine, TestingSession = _make_session_factory()
    session = TestingSession()
    try:
        rows = [
            _real_row(host="10.0.0.1"),
            _probe_row(host="10.0.0.1"),
            _real_row(host="10.0.0.2"),
            _probe_row(host="10.0.0.2"),
            CryptoEndpoint(host="10.0.0.3", port=443, protocol="TLS", service_detail="nginx"),
            CryptoEndpoint(host="10.0.0.4", port=443, protocol="TLS", service_detail=None),
        ]
        session.add_all(rows)
        session.commit()

        all_tls = session.query(CryptoEndpoint).filter(CryptoEndpoint.protocol == "TLS").all()
        python_kept = {ep.id for ep in all_tls if not is_pqc_probe_row(ep)}
        sql_kept = {
            ep.id
            for ep in _not_pqc_probe_row(
                session.query(CryptoEndpoint).filter(CryptoEndpoint.protocol == "TLS")
            ).all()
        }
        assert len(all_tls) == 6
        assert len(python_kept) == 4
        assert sql_kept == python_kept
    finally:
        session.close()
        engine.dispose()


# ---------------------------------------------------------------------------
# Burndown bucket source (D-20, D-22, D-25; plan 257-09)
# ---------------------------------------------------------------------------


def test_burndown_buckets_from_the_real_row_not_the_probe_row():
    """Real row + its probe row at one host:port: fingerprints there are
    bucketed from the real row (RSA certificate -> digital_signature), never
    from the probe row's X25519MLKEM768 (a KEM -> key_establishment), and the
    confirmed hybrid suppresses the implied TLS 1.3 classical group."""
    from quirk.intelligence.burndown import compute_burndown
    from quirk.models import RemediationItemFingerprint

    engine, TestingSession = _make_session_factory()
    session = TestingSession()
    try:
        # Probe row persisted AFTER the real row, as run_scan.py does.
        session.add_all([_real_row(), _probe_row()])
        session.add(
            RemediationItemFingerprint(
                remediation_item_id=None,
                slug="weak-tls-cipher",
                scan_run_id=SCAN_RUN_ID,
                finding_fingerprint="fp-probe-host",
                host="10.0.0.1",
                port=443,
                finding_title="RSA certificate key",
                state="open",
                observed_at=SCANNED_AT,
            )
        )
        session.commit()
        result = compute_burndown(session, scan_run_id=SCAN_RUN_ID)
        assert result["digital_signature"]["fingerprints"] == 1
        assert result["key_establishment"]["fingerprints"] == 0
        assert result["unmapped"]["fingerprints"] == 0
    finally:
        session.close()
        engine.dispose()


# ---------------------------------------------------------------------------
# Evidence TLS enumeration and coverage counters (F5, RESEARCH Q4; plan 257-10)
# ---------------------------------------------------------------------------

from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings  # noqa: E402
from quirk.engine.findings_evaluator import derive_report_findings  # noqa: E402
from quirk.intelligence.confidence import compute_confidence  # noqa: E402
from quirk.intelligence.evidence import build_evidence_summary  # noqa: E402
from quirk.intelligence.roadmap import build_phased_roadmap  # noqa: E402
from quirk.intelligence.scoring import compute_readiness_score  # noqa: E402
from tests.fixtures.divergence_rows import _fam_host, _tls  # noqa: E402

DERIVERS = {
    "report": derive_report_findings,
    "dashboard": derive_dashboard_scoring_findings,
}
ENUM_ROADMAP_TITLE = "Increase TLS enumeration coverage"
EVIDENCE_HOST = _fam_host(40)


def _ev_real(host=EVIDENCE_HOST, **kw):
    return _tls(host, **kw)


def _ev_probe(host=EVIDENCE_HOST):
    """The run_scan.py genuine-detection row: no certificate, no enumeration."""
    return _tls(
        host,
        cert_subject=None, cert_issuer=None, cert_pubkey_alg=None,
        cert_pubkey_size=None, cert_not_before=None, cert_not_after=None,
        chain_verified=None, tls_supported_versions=None,
        cipher_suite="X25519MLKEM768", service_detail=PROBE_DETAIL,
    )


def _evaluate(rows, deriver):
    findings = deriver(rows)
    ev = build_evidence_summary(rows, findings)
    score = compute_readiness_score(ev, profile=None)
    return ev, score, compute_confidence(ev), build_phased_roadmap(ev, score)


def _roadmap_titles(roadmap):
    return ENUM_ROADMAP_TITLE in str(roadmap)


@pytest.mark.parametrize("surface", sorted(DERIVERS))
def test_probe_row_does_not_dilute_tls_enumeration_coverage(surface):
    ev, score, conf, roadmap = _evaluate([_ev_real(), _ev_probe()], DERIVERS[surface])
    assert ev["tls_enum_coverage_ratio"] == 1.0
    assert ev["assessable_endpoint_count"] == 1
    assert ev["assessed_crypto_count"] == 1
    # Kept on purpose: protocol_counts is a row count (reports, CBOM, dashboard).
    assert ev["protocol_counts"]["TLS"] == 2
    assert ev["pqc_hybrid_endpoint_count"] == 1
    assert not _roadmap_titles(roadmap)
    # Measured at 30d5e9e0 with the probe row present: 100 (the coverage
    # terms are a boolean gate in the scorer, so the score does not move).
    # 258 D-12: open MEDIUM clamps to 95. The real row's RSA key derives one
    # MEDIUM, so the emitted score is 100 -> 95; the computed score, which is
    # what this test is about (the probe row does not dilute it), stays 100.
    assert score["computed_score"] == 100
    assert score["score"] == 95


@pytest.mark.parametrize("surface", sorted(DERIVERS))
def test_probe_row_leaves_confidence_as_without_it(surface):
    deriver = DERIVERS[surface]
    _, _, with_probe, _ = _evaluate([_ev_real(), _ev_probe()], deriver)
    _, _, without, _ = _evaluate([_ev_real()], deriver)
    assert with_probe["confidence_score"] == without["confidence_score"] == 100
    assert with_probe["factor_breakdown"] == without["factor_breakdown"]


def test_real_unenumerated_tls_row_still_lowers_enum_coverage():
    """T-257-24: only probe rows leave tls_total; a real TLS row whose
    enumeration failed still counts against the ratio."""
    rows = [
        _ev_real(),
        _ev_real(host=_fam_host(41), tls_supported_versions=None),
        _ev_probe(),
    ]
    ev = build_evidence_summary(rows, derive_report_findings(rows))
    assert ev["tls_enum_coverage_ratio"] == 0.5
    assert ev["assessable_endpoint_count"] == 2


# ---------------------------------------------------------------------------
# Executive report TLS counts (F5; plan 257-10)
# ---------------------------------------------------------------------------


def _exec_cfg():
    return SimpleNamespace(
        assessment=SimpleNamespace(
            name="t", report_owner="o", data_classification="c", timezone="UTC"
        ),
        intelligence=SimpleNamespace(profile="balanced", calibration_overrides={}),
    )


def _exec_md(rows):
    from quirk.reports.executive import build_exec_markdown

    return build_exec_markdown(_exec_cfg(), rows, derive_report_findings(rows), exec_content=None)


def test_executive_discovery_counts_a_hybrid_server_once():
    md = _exec_md([_ev_real(), _ev_probe()])
    assert "- **TLS endpoints successfully scanned:** 1" in md.splitlines()
    assert md.count("TLS endpoints successfully scanned:") == 1


def test_executive_interpretation_counts_a_hybrid_server_once():
    md = _exec_md([_ev_real(), _ev_probe()])
    assert "Successfully profiled **1 TLS** and **0 SSH**" in md
    alone = _exec_md([_ev_real()])
    assert "Successfully profiled **1 TLS** and **0 SSH**" in alone
