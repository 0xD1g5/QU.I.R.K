"""Phase 278 SCORE-31 (D-16, D-17, D-32): a score that could not be computed
is reported as not computed, never as 0 / POOR.

Three failure points of ``GET /api/scan/latest`` are driven through the real
route with the real database layer (in-memory SQLite): evidence building,
scoring and confidence each raise an exception whose message holds a marker.
The marker (stands in for a path, host or SQL text) must never reach the
response body and must reach the log.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from quirk.dashboard.api.app import create_app
from quirk.dashboard.api.deps import get_db
from quirk.dashboard.api.routes import scan as scan_routes
from quirk.models import Base, CryptoEndpoint, RemediationItemFingerprint
from quirk.reports.content_model import SCORE_FAILED_STATEMENT
from quirk.ticketing.base import TicketingChannel

MARKER = "SECRET-MARKER-278 /etc/shadow sqlite:///private.db"
REASON = "Score not computed: scoring failed on the server; see the server log."
SLUG = "high-impact-findings"
CLI_TITLE = "TLS certificate uses undersized RSA key"
TS = datetime(2026, 12, 7, 10, 0, 0)
LOGGER = "quirk.dashboard.api.routes.scan"


def _boom(*_a, **_k):
    raise RuntimeError(MARKER)


def _build(rows):
    engine = create_engine(
        f"sqlite:///file:nc278_{uuid.uuid4().hex}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = Session()
    for row in rows:
        db.add(row)
    db.commit()
    db.close()

    def _override_get_db():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    return TestClient(app, headers={"X-Quirk-Request": "1"}), Session, engine


def _rsa_rows():
    return [
        CryptoEndpoint(
            host="a.example.com", port=443, protocol="TLS", cert_pubkey_alg="RSA",
            cert_pubkey_size=1024, cert_subject="CN=a.example.com",
            scan_run_id=None, scanned_at=TS,
            segment="s1", sensor_id="sensor-1",
        ),
        RemediationItemFingerprint(
            slug=SLUG, scan_run_id=None,
            finding_fingerprint=TicketingChannel.compute_fingerprint(
                {"host": "a.example.com", "port": 443, "title": CLI_TITLE}
            ),
            host="a.example.com", port=443, finding_title=CLI_TITLE, state="open",
        ),
    ]


@pytest.fixture()
def env(monkeypatch, tmp_path):
    monkeypatch.setattr(scan_routes, "_resolve_output_dir", lambda: tmp_path)
    client, Session, engine = _build(_rsa_rows())
    yield client, Session
    client.close()
    engine.dispose()


def _latest(client):
    resp = client.get("/api/scan/latest")
    assert resp.status_code == 200, resp.text
    return resp


def _assert_no_leak(resp, caplog):
    assert MARKER not in resp.text
    assert "SECRET-MARKER" not in resp.text
    assert "RuntimeError" not in resp.text


def _assert_logged(caplog):
    assert "SECRET-MARKER-278" in caplog.text, "the exception must reach the log"


def _fail_evidence(monkeypatch):
    # get_latest_scan imports it at call time; the module-level name feeds the
    # storyline's lift context and the other callers.
    monkeypatch.setattr("quirk.intelligence.evidence.build_evidence_summary", _boom)
    monkeypatch.setattr(scan_routes, "build_evidence_summary", _boom)


def _fail_scoring(monkeypatch):
    monkeypatch.setattr("quirk.intelligence.scoring.compute_readiness_score", _boom)
    monkeypatch.setattr(scan_routes, "compute_readiness_score", _boom)


def _fail_confidence(monkeypatch):
    monkeypatch.setattr("quirk.intelligence.confidence.compute_confidence", _boom)


def test_reason_text_is_the_fixed_string():
    assert SCORE_FAILED_STATEMENT == REASON


def test_normal_response_has_a_score_and_no_reason(env):
    client, _ = env
    body = _latest(client).json()
    assert isinstance(body["score"]["score"], int)
    assert body["score"]["rating"] in {"EXCELLENT", "GOOD", "MODERATE", "FAIR", "POOR"}
    assert body["score"]["not_computed_reason"] is None
    assert body["confidence"]["confidence_score"] is not None
    assert body["roadmap"]["not_computed_reason"] is None
    assert body["roadmap"]["nodes"], "fixture must give roadmap items (non-vacuity)"
    node = next(n for n in body["roadmap"]["nodes"] if n["slug"] == SLUG)
    assert node["score_lift"] is not None
    assert body["projected_score"] is not None


def test_evidence_failure(env, monkeypatch, caplog):
    client, Session = env
    _fail_evidence(monkeypatch)
    with caplog.at_level(logging.ERROR, logger=LOGGER):
        resp = _latest(client)
    _assert_no_leak(resp, caplog)
    body = resp.json()
    assert body["score"]["score"] is None
    assert body["score"]["rating"] is None
    assert body["score"]["not_computed_reason"] == REASON
    assert all(v is None for v in body["score"]["subscores"].values())
    assert body["score"]["drivers"] == []
    # "scored as balanced" would be false for a score that was not computed.
    assert body["score"]["calibration_note"] is None
    assert body["confidence"]["confidence_score"] is None
    assert body["confidence"]["confidence_rating"] == "NO_DATA"
    assert body["roadmap"]["nodes"] == []
    assert body["roadmap"]["edges"] == []
    assert body["roadmap"]["not_computed_reason"] == REASON
    assert body["projected_score"] is None
    assert "POOR" not in resp.text
    # Findings come from the endpoints, not from evidence.
    assert body["findings"], "findings and certificates stay on an evidence failure"
    assert body["certificates"]
    # The storyline shows no lift (an empty estate is not scored instead).
    db = Session()
    try:
        ep_id = db.query(CryptoEndpoint).one().id
    finally:
        db.close()
    story = client.get(f"/api/findings/{ep_id}/storyline", params={"title": CLI_TITLE})
    assert story.status_code == 200, story.text
    assert story.json()["theme_score_lift"] is None
    assert MARKER not in story.text
    _assert_logged(caplog)


def test_scoring_failure(env, monkeypatch, caplog):
    client, Session = env
    normal = _latest(client).json()
    normal_slugs = [n["slug"] for n in normal["roadmap"]["nodes"]]
    _fail_scoring(monkeypatch)
    with caplog.at_level(logging.ERROR, logger=LOGGER):
        resp = _latest(client)
    _assert_no_leak(resp, caplog)
    body = resp.json()
    assert body["score"]["score"] is None
    assert body["score"]["rating"] is None
    assert body["score"]["not_computed_reason"] == REASON
    assert body["projected_score"] is None
    assert "POOR" not in resp.text
    # The evidence is good: the roadmap stays, without any lift.
    assert body["roadmap"]["not_computed_reason"] is None
    assert [n["slug"] for n in body["roadmap"]["nodes"]] == normal_slugs
    assert body["roadmap"]["nodes"]
    assert all(n["score_lift"] is None for n in body["roadmap"]["nodes"])
    # Confidence is computed from evidence alone and is as in a normal response.
    assert body["confidence"] == normal["confidence"]
    # The storyline shows no lift either.
    db = Session()
    try:
        ep_id = db.query(CryptoEndpoint).one().id
    finally:
        db.close()
    story = client.get(f"/api/findings/{ep_id}/storyline", params={"title": CLI_TITLE})
    assert story.status_code == 200, story.text
    assert story.json()["theme_score_lift"] is None
    _assert_logged(caplog)


def test_confidence_failure(env, monkeypatch, caplog):
    client, _ = env
    normal = _latest(client).json()
    _fail_confidence(monkeypatch)
    with caplog.at_level(logging.ERROR, logger=LOGGER):
        resp = _latest(client)
    _assert_no_leak(resp, caplog)
    body = resp.json()
    assert body["confidence"]["confidence_score"] is None
    assert body["confidence"]["confidence_rating"] == "NO_DATA"
    assert body["score"]["not_computed_reason"] is None
    assert "scoring failed" not in resp.text
    # Everything but confidence equals the normal response.
    normal.pop("confidence")
    body.pop("confidence")
    assert body == normal
    _assert_logged(caplog)


def test_lift_context_with_failing_evidence_never_calls_the_scorer(monkeypatch, caplog):
    called = []
    monkeypatch.setattr(scan_routes, "build_evidence_summary", _boom)
    monkeypatch.setattr(
        scan_routes, "compute_readiness_score",
        lambda *a, **k: called.append(1) or {},
    )
    eps = [
        CryptoEndpoint(
            host="a.example.com", port=443, protocol="TLS", cert_pubkey_alg="RSA",
            cert_pubkey_size=1024, scanned_at=TS,
        )
    ]
    with caplog.at_level(logging.ERROR, logger=LOGGER):
        out = scan_routes.lift_context_for_endpoints(None, eps, None)
    assert out == {}
    assert called == []
    assert "SECRET-MARKER-278" in caplog.text


def test_zero_domains_assessed_keeps_its_own_state(monkeypatch, tmp_path):
    monkeypatch.setattr(scan_routes, "_resolve_output_dir", lambda: tmp_path)
    client, _, engine = _build([
        CryptoEndpoint(
            host=f"dead{i}.example.com", port=443, protocol="CLOSED",
            scan_run_id=None, scanned_at=TS, segment="s1", sensor_id="sensor-1",
        )
        for i in range(3)
    ])
    try:
        body = _latest(client).json()
    finally:
        client.close()
        engine.dispose()
    assert body["score"]["score"] is None
    assert body["score"]["rating"] == "NOT_ASSESSED"
    assert body["score"]["not_computed_reason"] is None
    assert body["confidence"]["confidence_score"] is not None


def test_compare_route_with_a_failing_side_still_compares(monkeypatch, tmp_path, caplog):
    """/api/compare used to 500 when a side failed to score."""
    monkeypatch.setattr(scan_routes, "_resolve_output_dir", lambda: tmp_path)
    t1, t2 = datetime(2026, 12, 7, 10, 0, 0), datetime(2026, 12, 8, 10, 0, 0)
    rows = []
    for ts, host in ((t1, "a.example.com"), (t2, "b.example.com")):
        rows.append(CryptoEndpoint(
            host=host, port=443, protocol="TLS", cert_pubkey_alg="RSA",
            cert_pubkey_size=1024, scan_run_id=ts.isoformat(), scanned_at=ts,
        ))
    client, _, engine = _build(rows)
    try:
        monkeypatch.setattr(scan_routes, "compute_readiness_score", _boom)
        with caplog.at_level(logging.ERROR, logger=LOGGER):
            resp = client.get(
                "/api/compare", params={"a": t2.isoformat(), "b": t1.isoformat()},
            )
    finally:
        client.close()
        engine.dispose()
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["scan_a"]["score"] is None and body["scan_b"]["score"] is None
    assert body["scan_a"]["rating"] == ""
    # "scored as balanced" is false for a side that was not scored
    assert body["scan_a"]["calibration_note"] is None and body["scan_b"]["calibration_note"] is None
    assert MARKER not in resp.text
    assert "SECRET-MARKER-278" in caplog.text
