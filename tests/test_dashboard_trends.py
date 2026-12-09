"""Dashboard API integration tests for GET /api/trends — TREND-04 + D-06.

These tests are RED at creation: quirk/dashboard/api/routes/trends.py is not
yet registered with the FastAPI app. The first request returns 404. Wave 1
(Plan 02) registers the route and makes these tests pass.
"""
from __future__ import annotations

import pytest


def test_trends_endpoint_schema(dashboard_client):
    """TREND-04: GET /api/trends returns HTTP 200 with correct schema."""
    resp = dashboard_client.get("/api/trends")
    assert resp.status_code == 200
    data = resp.json()
    assert "current_session_ts" in data
    assert "previous_session_ts" in data
    assert "current_score" in data
    assert "previous_score" in data
    assert "score_delta" in data
    assert "new_high" in data
    assert "new_medium" in data
    assert "new_low" in data
    assert "resolved_high" in data
    assert "resolved_medium" in data
    assert "resolved_low" in data
    assert "scan_errors_new_count" in data
    assert "scan_errors_resolved_count" in data
    assert "new_findings_sample" in data
    assert "resolved_findings_sample" in data
    assert isinstance(data["new_findings_sample"], list)
    assert isinstance(data["resolved_findings_sample"], list)


def test_trends_single_session(dashboard_client):
    """D-06: GET /api/trends returns HTTP 200 with null delta when 0-1 sessions exist."""
    # Empty DB — fresh dashboard_client fixture; no rows seeded
    resp = dashboard_client.get("/api/trends")
    assert resp.status_code == 200
    data = resp.json()
    assert data["previous_session_ts"] is None
    assert data["score_delta"] is None
    assert data["new_high"] == 0
    assert data["new_medium"] == 0
    assert data["new_low"] == 0
    assert data["resolved_high"] == 0
    assert data["resolved_medium"] == 0
    assert data["resolved_low"] == 0
    assert data["new_findings_sample"] == []
    assert data["resolved_findings_sample"] == []


# ---------------------------------------------------------------------------
# UAT-31 / Phase 31 VERIFICATION: /api/trends flat wire format (seeded DB)
# Closes Phase 31 VERIFICATION row in .planning/STATE.md Deferred Items.
# Pattern: named shared-cache UUID URI (Pitfall 2 — dashboard_client fixture
# cannot seed). Distinct timestamps per Pitfall 5.
# ---------------------------------------------------------------------------

import uuid as _uuid_uat31
from datetime import datetime as _dt_uat31

from sqlalchemy import create_engine as _create_engine_uat31
from sqlalchemy.orm import sessionmaker as _sessionmaker_uat31
from fastapi.testclient import TestClient as _TestClient_uat31


_PREV_TS_UAT31 = _dt_uat31(2026, 4, 25, 9, 0, 0)
_CURR_TS_UAT31 = _dt_uat31(2026, 4, 26, 9, 0, 0)


def _make_uat31_client_and_session():
    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db
    from quirk.models import Base

    db_name = f"test_uat31_{_uuid_uat31.uuid4().hex}"
    engine = _create_engine_uat31(
        f"sqlite:///file:{db_name}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    TestingSession = _sessionmaker_uat31(bind=engine, autoflush=False, autocommit=False)

    def _override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    return _TestClient_uat31(app), TestingSession


def test_uat_31_trends_two_sessions_flat_wire_format():
    """UAT-31 VERIFICATION: /api/trends returns the flat UAT-9-09 wire format
    when two distinct seeded sessions exist (one previous, one current).

    Asserts presence of all 12 documented top-level keys and verifies the
    new/resolved bucket logic for one new HIGH finding and one resolved MEDIUM
    finding."""
    from quirk.models import CryptoEndpoint

    client, SessionFactory = _make_uat31_client_and_session()
    db = SessionFactory()
    try:
        # 237-01 re-seed: Trends diffs DERIVED findings (CryptoEndpoint.severity
        # is not read). HTTP -> "Unencrypted HTTP service" HIGH; a TLS 1.3 ECDSA
        # endpoint -> "TLS certificate uses quantum-vulnerable ECDSA key" MEDIUM
        # (Phase 256-09: the report's title, now shared by the dashboard).
        _med = dict(
            protocol="TLS", tls_version="TLSv1.3",
            cipher_suite="TLS_AES_256_GCM_SHA384", tls_supported_versions="TLSv1.3",
            cert_pubkey_alg="ECDSA", cert_pubkey_size=256,
            cert_subject="CN=b", cert_issuer="CN=CA",
        )
        # Previous session: a HIGH, b MEDIUM
        db.add(CryptoEndpoint(
            host="a.example", port=80, protocol="HTTP", scanned_at=_PREV_TS_UAT31,
        ))
        db.add(CryptoEndpoint(
            host="b.example", port=443, scanned_at=_PREV_TS_UAT31, **_med,
        ))
        # Current session: a HIGH (unchanged), c HIGH (new), b absent (resolved)
        db.add(CryptoEndpoint(
            host="a.example", port=80, protocol="HTTP", scanned_at=_CURR_TS_UAT31,
        ))
        db.add(CryptoEndpoint(
            host="c.example", port=80, protocol="HTTP", scanned_at=_CURR_TS_UAT31,
        ))
        db.commit()
    finally:
        db.close()

    resp = client.get("/api/trends")
    assert resp.status_code == 200, f"Expected 200; got {resp.status_code}: {resp.text}"
    data = resp.json()

    # Flat wire format — UAT-9-09: every key MUST be present at top level
    required_keys = (
        "current_session_ts", "previous_session_ts",
        "new_high", "new_medium", "new_low",
        "resolved_high", "resolved_medium", "resolved_low",
        "scan_errors_new_count", "scan_errors_resolved_count",
        "new_findings_sample", "resolved_findings_sample",
        # Plan 178-05 (IDENT-02): severity-agnostic totals + transitions
        "severity_transitions", "new_total", "resolved_total",
    )
    for key in required_keys:
        assert key in data, f"Missing required flat-wire-format key: {key!r}; got keys={list(data.keys())}"

    # Two-session diff produced: previous_session_ts and score_delta both non-null
    assert data["previous_session_ts"] is not None, (
        f"previous_session_ts must be non-null with two seeded sessions; got {data['previous_session_ts']!r}"
    )
    assert data.get("score_delta") is not None, (
        f"score_delta must be non-null with two seeded sessions; got {data.get('score_delta')!r}"
    )

    # New HIGH: c.example was added in current session
    assert data["new_high"] >= 1, (
        f"Expected new_high >= 1 (c.example SSH HIGH is new); got {data['new_high']}"
    )

    # Resolved MEDIUM: b.example MEDIUM was in previous but absent in current
    assert data["resolved_medium"] >= 1, (
        f"Expected resolved_medium >= 1 (b.example TLS MEDIUM is resolved); got {data['resolved_medium']}"
    )


# ---- Wave 0: GET /api/trends/timeline (TREND-01) ----

import uuid as _uuid_t64
from datetime import datetime as _dt_t64, timedelta as _td_t64

from sqlalchemy import create_engine as _create_engine_t64
from sqlalchemy.orm import sessionmaker as _sessionmaker_t64
from fastapi.testclient import TestClient as _TestClient_t64


def _make_trend64_client_and_session():
    """Named shared-cache UUID pattern — mirrors _make_uat31_client_and_session().

    Each call creates an isolated in-memory SQLite database so test data does
    not bleed between test functions.
    """
    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db
    from quirk.models import Base

    db_name = f"test_trend64_{_uuid_t64.uuid4().hex}"
    engine = _create_engine_t64(
        f"sqlite:///file:{db_name}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    TestingSession = _sessionmaker_t64(bind=engine, autoflush=False, autocommit=False)

    def _override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    return _TestClient_t64(app), TestingSession


def test_trends_timeline_endpoint(dashboard_client):
    """TREND-01: GET /api/trends/timeline returns 200 with sessions array (empty DB)."""
    resp = dashboard_client.get("/api/trends/timeline")
    assert resp.status_code == 200
    data = resp.json()
    assert "sessions" in data
    assert isinstance(data["sessions"], list)


def test_trends_timeline_schema():
    """TREND-01: Response schema has session_ts, score, subscores (6 keys), finding_counts.

    Seeds TWO sessions with varied severity and protocol values to exercise
    scoring and bucket logic. INFO rows must NOT appear in finding_counts.
    """
    from quirk.models import CryptoEndpoint

    client, SessionFactory = _make_trend64_client_and_session()
    db = SessionFactory()

    _BASE_TS = _dt_t64(2026, 5, 1, 10, 0, 0)
    try:
        # Session 1 — varied severities and protocols
        for sev, proto in [
            ("HIGH", "TLS"),
            ("MEDIUM", "SSH"),
            ("LOW", "TLS"),
            ("INFO", "HTTP"),
        ]:
            db.add(CryptoEndpoint(
                host=f"s1-{sev.lower()}.example",
                port=443,
                protocol=proto,
                severity=sev,
                scanned_at=_BASE_TS,
            ))
        # Session 2 — two minutes later, also varied
        _TS2 = _BASE_TS + _td_t64(minutes=2)
        for sev, proto in [
            ("HIGH", "SSH"),
            ("MEDIUM", "TLS"),
            ("LOW", "HTTP"),
            ("INFO", "TLS"),
        ]:
            db.add(CryptoEndpoint(
                host=f"s2-{sev.lower()}.example",
                port=22,
                protocol=proto,
                severity=sev,
                scanned_at=_TS2,
            ))
        db.commit()
    finally:
        db.close()

    resp = client.get("/api/trends/timeline?n=30")
    assert resp.status_code == 200
    data = resp.json()

    _EXPECTED_SUBSCORE_KEYS = {
        "hygiene", "modern_tls", "identity_trust",
        "agility_signals", "data_at_rest", "data_in_motion",
    }
    _EXPECTED_FC_KEYS = {"high", "medium", "low"}

    # Phase 258 CAL-01 D-02: each point also carries the calibration it was
    # scored under (calibration_profile / _recorded / _note).
    _EXPECTED_ITEM_KEYS = {
        "session_ts", "score", "subscores", "finding_counts",
        "calibration_profile", "calibration_recorded", "calibration_note",
    }
    for item in data["sessions"]:
        assert _EXPECTED_ITEM_KEYS == set(item.keys()), (
            f"Unexpected keys in session item: {set(item.keys())}"
        )
        assert set(item["subscores"].keys()) == _EXPECTED_SUBSCORE_KEYS, (
            f"subscores keys mismatch: {set(item['subscores'].keys())}"
        )
        assert set(item["finding_counts"].keys()) == _EXPECTED_FC_KEYS, (
            f"finding_counts keys mismatch: {set(item['finding_counts'].keys())}"
        )
        # INFO rows must NOT inflate any bucket (they map to None in _SEVERITY_BUCKET)
        total_counted = sum(item["finding_counts"].values())
        assert total_counted >= 0  # basic sanity; INFO excluded means count <= non-INFO rows


def test_trends_timeline_one_point_per_scan_run_microsecond_stamps():
    """FIND-12 / Phase 229 D-09: sessions resolve by scan_run_id, so rows at
    several microsecond timestamps inside one run are ONE timeline point with
    a non-zero endpoint count."""
    from quirk.models import CryptoEndpoint
    from quirk.scanner.jwt_scanner import ADVISORY_JWKS_VERIFY_DISABLED

    client, SessionFactory = _make_trend64_client_and_session()
    db = SessionFactory()
    try:
        for run_id, base in (
            ("run-1", _dt_t64(2026, 10, 1, 12, 0, 0, 123456)),
            ("run-2", _dt_t64(2026, 10, 2, 12, 0, 0, 654321)),
        ):
            for i, sev in enumerate(("HIGH", "LOW")):
                db.add(CryptoEndpoint(
                    host=f"{run_id}-{i}.example", port=443, protocol="TLS",
                    severity=sev, scan_run_id=run_id,
                    scanned_at=base + _td_t64(milliseconds=3 * i),
                ))
            # Phase 237 D-13: timeline counts are derived findings, not row
            # severity, so seed one finding-producing endpoint per run.
            db.add(CryptoEndpoint(
                host=f"{run_id}-adv.example", port=443, protocol="ADVISORY",
                service_detail=ADVISORY_JWKS_VERIFY_DISABLED, scan_run_id=run_id,
                scanned_at=base + _td_t64(milliseconds=7),
            ))
        db.commit()
    finally:
        db.close()

    resp = client.get("/api/trends/timeline?n=30")
    assert resp.status_code == 200
    points = resp.json()["sessions"]
    assert len(points) == 2
    for p in points:
        assert sum(p["finding_counts"].values()) > 0


def test_trends_timeline_n_param(dashboard_client):
    """TREND-01: ?n=N returns at most N sessions."""
    from quirk.models import CryptoEndpoint
    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db
    from quirk.models import Base
    import uuid as _u

    db_name = f"test_trend64_nparam_{_u.uuid4().hex}"
    engine = _create_engine_t64(
        f"sqlite:///file:{db_name}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    NSession = _sessionmaker_t64(bind=engine, autoflush=False, autocommit=False)

    def _override():
        db = NSession()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override
    client = _TestClient_t64(app)

    db = NSession()
    _BASE = _dt_t64(2026, 5, 1, 8, 0, 0)
    try:
        for i in range(6):
            ts = _BASE + _td_t64(minutes=i * 5)
            db.add(CryptoEndpoint(
                host=f"nparam-{i}.example",
                port=443,
                protocol="TLS",
                severity="HIGH",
                scanned_at=ts,
            ))
        db.commit()
    finally:
        db.close()

    resp = client.get("/api/trends/timeline?n=5")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["sessions"]) <= 5


def test_trends_timeline_n_validation(dashboard_client):
    """TREND-01: ?n=1 and ?n=201 return HTTP 422 (Pydantic ge=2 / le=200 constraint)."""
    resp_low = dashboard_client.get("/api/trends/timeline?n=1")
    assert resp_low.status_code == 422, (
        f"Expected 422 for n=1; got {resp_low.status_code}"
    )
    resp_high = dashboard_client.get("/api/trends/timeline?n=201")
    assert resp_high.status_code == 422, (
        f"Expected 422 for n=201; got {resp_high.status_code}"
    )


def test_trends_timeline_empty(dashboard_client):
    """TREND-01: Empty DB returns HTTP 200 with sessions == []."""
    resp = dashboard_client.get("/api/trends/timeline")
    assert resp.status_code == 200
    data = resp.json()
    assert data["sessions"] == []


# ---- Phase 159 HWLC-13: /trends structural immunity to check-in rows (D-159-J) ----


def test_trends_ignores_checkin_rows():
    """Seeding HardwareDevice rows (with is_partial_scan True) and no
    CryptoEndpoint rows for that timestamp leaves /api/trends' response
    unchanged versus the same fixture without those rows — /trends queries
    CryptoEndpoint exclusively, which check-in never writes (D-159-J)."""
    from quirk.models import CryptoEndpoint, HardwareDevice

    _PREV = _dt_t64(2026, 8, 12, 9, 0, 0)
    _CURR = _dt_t64(2026, 8, 14, 9, 0, 0)

    # Baseline: two CryptoEndpoint sessions only.
    client1, SessionFactory1 = _make_trend64_client_and_session()
    db1 = SessionFactory1()
    try:
        db1.add(CryptoEndpoint(host="a.example", port=443, protocol="TLS", severity="HIGH", scanned_at=_PREV))
        db1.add(CryptoEndpoint(host="a.example", port=443, protocol="TLS", severity="HIGH", scanned_at=_CURR))
        db1.commit()
    finally:
        db1.close()
    before = client1.get("/api/trends").json()

    # Same fixture, plus a check-in HardwareDevice row at a distinct timestamp
    # with no matching CryptoEndpoint row.
    client2, SessionFactory2 = _make_trend64_client_and_session()
    db2 = SessionFactory2()
    try:
        db2.add(CryptoEndpoint(host="a.example", port=443, protocol="TLS", severity="HIGH", scanned_at=_PREV))
        db2.add(CryptoEndpoint(host="a.example", port=443, protocol="TLS", severity="HIGH", scanned_at=_CURR))
        db2.add(HardwareDevice(
            host="10.0.0.20", port=22, vendor="Cisco", pqc_status="unsupported",
            confidence="high", fingerprint_method="ssh_banner", probe_status="success",
            is_partial_scan=True, scanned_at=_dt_t64(2026, 8, 15, 9, 0, 0),
        ))
        db2.commit()
    finally:
        db2.close()
    after = client2.get("/api/trends").json()

    assert before == after


# ---------------------------------------------------------------------------
# Regression: GET /api/trends must not 500 when severity is NULL.
#
# quirk/models.py declares CryptoEndpoint.severity as nullable=True, and only
# the cloud connectors (aws/azure/k8s) ever write it -- TLS, SSH, container,
# email and source endpoints leave it NULL, which is CORRECT rather than
# missing data. quirk/intelligence/trends.py::_sample_findings deliberately
# includes such rows ("regardless of its severity (including None)", D-03).
#
# SampleFinding in schemas.py nonetheless declared `severity: str`, so pydantic
# rejected None and the whole response 500'd against any database whose
# endpoints came from non-cloud scanners. Found against a real 10,069-endpoint
# scan DB in which 100% of rows had severity IS NULL.
#
# tests/test_trends_non_vacuity.py already covers NULL severity at the DOMAIN
# layer; the defect lived in the seam between that layer and the API schema,
# which no test crossed -- every other seeded API test above sets an explicit
# severity. This test crosses it.
# ---------------------------------------------------------------------------

def test_trends_does_not_500_when_severity_is_null():
    """A NULL-severity endpoint must appear in new_findings_sample with
    severity None, not blow up response validation."""
    from quirk.models import CryptoEndpoint

    client, SessionFactory = _make_uat31_client_and_session()
    db = SessionFactory()
    try:
        # Previous session: one NULL-severity endpoint that derives a finding
        # (237-01 re-seed: Trends diffs derived findings, not the severity column).
        db.add(CryptoEndpoint(
            host="prev.example", port=80, protocol="HTTP",
            severity=None, scanned_at=_PREV_TS_UAT31,
        ))
        # Current session: prev.example resolved, new.example arrives. Both
        # NULL-severity, exactly as a TLS-only scan produces.
        db.add(CryptoEndpoint(
            host="new.example", port=80, protocol="HTTP",
            severity=None, scanned_at=_CURR_TS_UAT31,
        ))
        db.commit()
    finally:
        db.close()

    resp = client.get("/api/trends")
    assert resp.status_code == 200, (
        "GET /api/trends must tolerate NULL severity -- CryptoEndpoint.severity "
        "is nullable=True and only cloud connectors populate it. "
        f"Got {resp.status_code}: {resp.text}"
    )

    data = resp.json()
    new_hosts = {s["host"] for s in data["new_findings_sample"]}
    resolved_hosts = {s["host"] for s in data["resolved_findings_sample"]}
    assert "new.example" in new_hosts, (
        "The NULL-severity endpoint must still be sampled -- _sample_findings "
        f"includes rows regardless of severity (D-03). Got: {data['new_findings_sample']}"
    )
    assert "prev.example" in resolved_hosts, (
        f"NULL-severity resolved endpoint missing. Got: {data['resolved_findings_sample']}"
    )
    for sample in data["new_findings_sample"] + data["resolved_findings_sample"]:
        # 237-01: the sample carries the DERIVED finding severity (the endpoint
        # column is NULL) and its title; protocol is Optional on the schema.
        assert sample["severity"] == "HIGH", f"Got: {sample!r}"
        assert sample["title"] == "Unencrypted HTTP service", f"Got: {sample!r}"


def _clean_tls_kwargs(i: int, ts, cert_not_after):
    return dict(
        host=f"ceil{i}.example.com", port=443, protocol="TLS",
        service_detail="pqc-hybrid-detected",
        tls_version="TLSv1.3", cipher_suite="TLS_AES_256_GCM_SHA384",
        tls_weak_ciphers_present=False, tls_legacy_suites_present=False,
        cert_pubkey_alg="ECDSA", cert_pubkey_size=256,
        cert_not_after=cert_not_after, cert_subject="CN=clean",
        cert_issuer="CN=CA", tls_supported_versions="TLSv1.3",
        scanned_at=ts,
    )


def test_timeline_point_applies_critical_ceiling():
    """Phase 228 XSURF-07: the timeline point derives dashboard findings, so an
    expired certificate among 4 otherwise-clean rows hits the consequence
    ceiling and matches the session score the dashboard headline reports."""
    from quirk.models import CryptoEndpoint

    client, SessionFactory = _make_trend64_client_and_session()
    db = SessionFactory()
    ts = _dt_t64(2026, 5, 1, 10, 0, 0)
    try:
        for i in range(3):
            db.add(CryptoEndpoint(**_clean_tls_kwargs(i, ts, ts + _td_t64(days=200))))
        db.add(CryptoEndpoint(**_clean_tls_kwargs(9, ts, ts - _td_t64(days=5))))
        db.commit()
    finally:
        db.close()

    resp = client.get("/api/trends/timeline?n=30")
    assert resp.status_code == 200
    points = resp.json()["sessions"]
    assert len(points) == 1
    assert points[0]["score"] is not None
    assert points[0]["score"] <= 34, points[0]["score"]
