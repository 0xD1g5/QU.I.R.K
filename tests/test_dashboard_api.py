"""Dashboard API tests — Wave 0 stubs (RED state).
Test IDs match .planning/phases/05-web-dashboard/05-VALIDATION.md verification map.
"""
import pytest

from tests.cli_helpers import run_cli


def test_serve_command():
    """UI-01: quirk serve subcommand exists in run_scan.py and exits 0 for --help."""
    result = run_cli(["serve", "--help"], timeout=30)
    assert result.returncode == 0
    assert "--port" in result.stdout
    assert "--host" in result.stdout
    assert "--no-open" in result.stdout


def test_dashboard_loads(dashboard_client):
    """UI-01: GET / returns 200 (SPA index.html or placeholder served)."""
    response = dashboard_client.get("/")
    assert response.status_code == 200


def test_health_endpoint(dashboard_client):
    """UI-01: GET /api/health returns {status: ok}."""
    response = dashboard_client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_score_endpoint(dashboard_client):
    """UI-02: GET /api/scan/latest returns score fields."""
    resp = dashboard_client.get("/api/scan/latest")
    # 404 is acceptable when no scan data exists in test DB
    assert resp.status_code in (200, 404)
    if resp.status_code == 200:
        data = resp.json()
        assert "score" in data
        assert "subscores" in data["score"]
        assert "hygiene" in data["score"]["subscores"]


def test_findings_endpoint(dashboard_client):
    """UI-03: GET /api/scan/latest includes findings list."""
    resp = dashboard_client.get("/api/scan/latest")
    assert resp.status_code in (200, 404)
    if resp.status_code == 200:
        data = resp.json()
        assert "findings" in data
        assert isinstance(data["findings"], list)


def test_certificates_endpoint(dashboard_client):
    """UI-03: GET /api/scan/latest includes certificates list."""
    resp = dashboard_client.get("/api/scan/latest")
    assert resp.status_code in (200, 404)
    if resp.status_code == 200:
        data = resp.json()
        assert "certificates" in data


def test_cbom_endpoint(dashboard_client):
    """UI-03: GET /api/scan/latest includes cbom_components list."""
    resp = dashboard_client.get("/api/scan/latest")
    assert resp.status_code in (200, 404)
    if resp.status_code == 200:
        data = resp.json()
        assert "cbom_components" in data


# ---- Phase 36 — Motion Tab (DASH-04, DASH-05) ----

def test_motion_findings_endpoint(dashboard_client):
    """DASH-05: GET /api/scan/latest includes motion_findings list."""
    resp = dashboard_client.get("/api/scan/latest")
    assert resp.status_code in (200, 404)
    if resp.status_code == 200:
        data = resp.json()
        assert "motion_findings" in data
        assert isinstance(data["motion_findings"], list)


def test_data_in_motion_subscore(dashboard_client):
    """DASH-04: GET /api/scan/latest returns subscores.data_in_motion as int (Pitfall 1)."""
    resp = dashboard_client.get("/api/scan/latest")
    assert resp.status_code in (200, 404)
    if resp.status_code == 200:
        data = resp.json()
        assert "data_in_motion" in data["score"]["subscores"]
        assert isinstance(data["score"]["subscores"]["data_in_motion"], int)


from types import SimpleNamespace


def _ep(**kw):
    defaults = dict(host="example.com", port=0, protocol="", tls_version=None,
                    cipher_suite=None, cert_not_after=None,
                    tls_blocker_reason=None, scan_error=None)
    defaults.update(kw)
    return SimpleNamespace(**defaults)


def test_derive_motion_findings_plaintext():
    """DASH-05: KAFKA-PLAIN endpoint -> HIGH severity, plaintext_exposed=True."""
    from quirk.dashboard.api.routes.scan import _derive_motion_findings
    out = _derive_motion_findings([_ep(host="kafka.test", port=9092, protocol="KAFKA-PLAIN")])
    assert len(out) == 1
    assert out[0].severity == "HIGH"
    assert out[0].plaintext_exposed is True


def test_derive_motion_findings_starttls():
    """DASH-05: starttls_warning=True only on port-25 SMTP-STARTTLS.

    Phase 265 D-16: only when TLS was actually negotiated on port 25 (the
    evaluator's is_starttls_downgrade_row); an email row with no tls_version
    is INFO "<protocol> TLS not confirmed", never "is using TLS".
    """
    from quirk.dashboard.api.routes.scan import _derive_motion_findings
    out = _derive_motion_findings([
        _ep(host="m", port=25,  protocol="SMTP-STARTTLS", tls_version="TLSv1.2"),
        _ep(host="m", port=587, protocol="SMTP-STARTTLS"),
    ])
    by_port = {f.port: f for f in out}
    assert by_port[25].starttls_warning is True
    assert by_port[587].starttls_warning is False
    assert by_port[587].severity == "INFO"
    assert by_port[587].title == "SMTP-STARTTLS TLS not confirmed"


def test_derive_motion_findings_azure():
    """DASH-05: AMQPS/Azure-ServiceBus slash preserved verbatim (Phase 35 D-03)."""
    from quirk.dashboard.api.routes.scan import _derive_motion_findings
    out = _derive_motion_findings([_ep(host="ns.servicebus.windows.net", port=5671,
                                       protocol="AMQPS/Azure-ServiceBus")])
    assert len(out) == 1
    assert out[0].protocol == "AMQPS/Azure-ServiceBus"


# ---- Phase 140 BRIDGE-03 — dashboard bridge_status wiring ----

def _make_hw_bridge_session():
    """Fresh in-memory SQLite session with HardwareDevice rows for a bridge
    scenario: a PQC-capable gateway with confirming ARP evidence (promotes to
    upstream_mitigated), its paired legacy backend (promotes alongside it —
    symmetric group promotion per 140-02), and an isolated device with no
    subnet pairing at all (bridge_status stays null/absent).
    """
    import datetime
    import json

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    import quirk.models as m
    from quirk.models import HardwareDevice

    engine = create_engine("sqlite:///:memory:")
    m.Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()

    # D-04: the naive-datetime-as-current-time call this line used is
    # deprecated in Python 3.14 (raises DeprecationWarning under
    # -W error::DeprecationWarning). Storage stays naive UTC per D-01, so
    # attach-then-strip mirrors the house pattern.
    scanned_at = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

    gateway = HardwareDevice(
        host="10.0.0.1",
        port=22,
        vendor="Cisco",
        pqc_status="supported",
        confidence="high",
        fingerprint_method="ssh_banner",
        scanned_at=scanned_at,
        probe_status="success",  # Phase 154 D-13: required for the row to be projected
        scan_run_id="262-A",  # Phase 262: per-scan scope key
        bridge_evidence_json=json.dumps([{"target_ip": "10.0.0.2", "mac": "aa:bb:cc:dd:ee:ff"}]),
    )
    legacy_backend = HardwareDevice(
        host="10.0.0.2",
        port=22,
        vendor="Legacy Corp",
        pqc_status="unsupported",
        confidence="high",
        fingerprint_method="ssh_banner",
        scanned_at=scanned_at,
        probe_status="success",  # Phase 154 D-13: required for the row to be projected
        scan_run_id="262-A",  # Phase 262: per-scan scope key
    )
    isolated = HardwareDevice(
        host="192.168.9.9",
        port=22,
        vendor="Standalone Inc",
        pqc_status="unsupported",
        confidence="high",
        fingerprint_method="ssh_banner",
        scanned_at=scanned_at,
        probe_status="success",  # Phase 154 D-13: required for the row to be projected
        scan_run_id="262-A",  # Phase 262: per-scan scope key
    )
    session.add_all([gateway, legacy_backend, isolated])
    session.commit()
    return session, scanned_at


def test_derive_hardware_findings_bridge_status_promoted_and_null():
    """BRIDGE-03: _derive_hardware_findings projects bridge_status —
    upstream_mitigated for an evidence-confirmed pair, and null/absent for a
    device with no detected bridge pairing at all."""
    from quirk.dashboard.api.routes.scan import _derive_hardware_findings

    session, scanned_at = _make_hw_bridge_session()
    try:
        out = _derive_hardware_findings(session, scanned_at, scan_run_ids={"262-A"})
        by_host = {f.host: f for f in out}
        assert by_host["10.0.0.1"].bridge_status == "upstream_mitigated"
        assert by_host["10.0.0.2"].bridge_status == "upstream_mitigated"
        assert by_host["192.168.9.9"].bridge_status is None
    finally:
        session.close()


def test_derive_hw_components_bridge_status_promoted_and_null():
    """BRIDGE-03: _derive_hw_components (CBOM tab) mirrors the same
    bridge_status projection as _derive_hardware_findings."""
    from quirk.dashboard.api.routes.scan import _derive_hw_components

    session, scanned_at = _make_hw_bridge_session()
    try:
        out = _derive_hw_components(session, scanned_at, scan_run_ids={"262-A"})
        by_host = {c.host: c for c in out}
        assert by_host["10.0.0.1"].bridge_status == "upstream_mitigated"
        assert by_host["10.0.0.2"].bridge_status == "upstream_mitigated"
        assert by_host["192.168.9.9"].bridge_status is None
    finally:
        session.close()


def test_derive_hardware_findings_bridge_pairing_error_stays_advisory_empty(monkeypatch):
    """BRIDGE-03 / T-140-11: a pairing-derive error degrades to an advisory-
    empty list (never a 500) — the new bridge pipeline stays inside the
    existing try/except -> logger.exception -> return [] guard."""
    from quirk.dashboard.api import hardware_findings as hw_findings_module
    from quirk.dashboard.api.routes import scan as scan_module

    session, scanned_at = _make_hw_bridge_session()
    try:
        def _boom(*args, **kwargs):
            raise RuntimeError("simulated bridge-pairing failure")

        monkeypatch.setattr(hw_findings_module, "_detect_crypto_bridges", _boom)
        out = scan_module._derive_hardware_findings(session, scanned_at, scan_run_ids={"262-A"})
        assert out == []
    finally:
        session.close()


# ---- Phase 156 HWLC-10/11: Hardware Lifecycle Drift models (Task 1) ----


def test_drift_event_item_has_no_severity_field():
    """D-06: HardwareDriftEventItem must never carry a severity field."""
    from quirk.dashboard.api.schemas import HardwareDriftEventItem

    assert "severity" not in HardwareDriftEventItem.model_fields
    item = HardwareDriftEventItem(
        host="10.0.0.5",
        port=502,
        event_type="tier_crossing",
        direction="worsened",
        detected_at="2026-08-14T12:00:00",
    )
    assert item.old_value is None
    assert item.new_value is None
    assert item.vendor is None
    assert item.model is None


def test_drift_event_item_rejects_unknown_direction():
    """direction accepts only improved/worsened/neutral (D-06 vocabulary)."""
    import pytest as _pytest
    from pydantic import ValidationError

    from quirk.dashboard.api.schemas import HardwareDriftEventItem

    with _pytest.raises(ValidationError):
        HardwareDriftEventItem(
            host="10.0.0.5",
            port=502,
            event_type="tier_crossing",
            direction="critical",
            detected_at="2026-08-14T12:00:00",
        )


def test_drift_event_item_rejects_unknown_event_type():
    """event_type is validated against hardware_drift.EVENT_TYPES (V5)."""
    import pytest as _pytest
    from pydantic import ValidationError

    from quirk.dashboard.api.schemas import HardwareDriftEventItem

    with _pytest.raises(ValidationError):
        HardwareDriftEventItem(
            host="10.0.0.5",
            port=502,
            event_type="not_a_real_event_type",
            direction="neutral",
            detected_at="2026-08-14T12:00:00",
        )


def test_drift_response_defaults_to_empty_lists():
    """HardwareDriftResponse() with only has_prior_scan yields empty lists
    and historical_truncated is False."""
    from quirk.dashboard.api.schemas import HardwareDriftResponse

    resp = HardwareDriftResponse(has_prior_scan=False)
    assert resp.latest_scan_at is None
    assert resp.latest_events == []
    assert resp.historical_events == []
    assert resp.historical_truncated is False


def test_compare_response_hardware_drift_defaults_empty():
    """CompareResponse constructed without hardware_drift yields an empty
    list — every existing construction keeps working unmodified."""
    from quirk.dashboard.api.schemas import (
        CompareResponse,
        CompareScanSummary,
        SubscoreDelta,
    )
    from datetime import datetime as _dt

    resp = CompareResponse(
        scan_a=CompareScanSummary(scan_id="a", scanned_at=_dt(2026, 8, 14), score=80),
        scan_b=CompareScanSummary(scan_id="b", scanned_at=_dt(2026, 8, 13), score=75),
        score_delta=5,
        subscore_deltas=SubscoreDelta(),
    )
    assert resp.hardware_drift == []


# ---- Phase 156 HWLC-10: GET /api/hardware/drift route (Task 2) ----


def _drift_client_and_session():
    import uuid

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db
    from quirk.models import Base

    db_name = f"test_hw_drift_{uuid.uuid4().hex}"
    engine = create_engine(
        f"sqlite:///file:{db_name}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    from fastapi.testclient import TestClient

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    return TestClient(app, headers={"X-Quirk-Request": "1"}), TestingSession


def _seed_hw_device(TestingSession, **kwargs):
    from quirk.models import HardwareDevice

    db = TestingSession()
    try:
        defaults = dict(
            vendor="Cisco",
            pqc_status="unsupported",
            confidence="high",
            fingerprint_method="ssh_banner",
            probe_status="success",
        )
        defaults.update(kwargs)
        db.add(HardwareDevice(**defaults))
        db.commit()
    finally:
        db.close()


def _seed_drift_event(TestingSession, **kwargs):
    from quirk.models import HardwareDriftEvent

    db = TestingSession()
    try:
        db.add(HardwareDriftEvent(**kwargs))
        db.commit()
    finally:
        db.close()


def test_hardware_drift_empty_db_state_a():
    """Zero HardwareDevice rows -> has_prior_scan false, both lists empty."""
    client, _ = _drift_client_and_session()
    resp = client.get("/api/hardware/drift")
    assert resp.status_code == 200
    data = resp.json()
    assert data["has_prior_scan"] is False
    assert data["latest_scan_at"] is None
    assert data["latest_events"] == []
    assert data["historical_events"] == []


def test_hardware_drift_single_scan_state_a():
    """Exactly one distinct scanned_at -> has_prior_scan false (State A)."""
    from datetime import datetime

    client, TestingSession = _drift_client_and_session()
    ts = datetime(2026, 8, 14, 12, 0, 0)
    _seed_hw_device(TestingSession, host="10.0.0.1", port=22, scanned_at=ts)
    resp = client.get("/api/hardware/drift")
    assert resp.status_code == 200
    assert resp.json()["has_prior_scan"] is False


def test_hardware_drift_two_scans_zero_events_state_b():
    """Two distinct scanned_at values, zero drift events -> State B."""
    from datetime import datetime

    client, TestingSession = _drift_client_and_session()
    ts1 = datetime(2026, 8, 13, 12, 0, 0)
    ts2 = datetime(2026, 8, 14, 12, 0, 0)
    _seed_hw_device(TestingSession, host="10.0.0.1", port=22, scanned_at=ts1)
    _seed_hw_device(TestingSession, host="10.0.0.1", port=22, scanned_at=ts2)
    resp = client.get("/api/hardware/drift")
    assert resp.status_code == 200
    data = resp.json()
    assert data["has_prior_scan"] is True
    assert data["latest_scan_at"] is not None
    assert data["latest_events"] == []
    assert data["historical_events"] == []


def test_hardware_drift_partitions_latest_vs_historical():
    """Events at the max scanned_at land in latest_events; older ones in
    historical_events, never mixed."""
    from datetime import datetime

    client, TestingSession = _drift_client_and_session()
    ts_old = datetime(2026, 8, 12, 12, 0, 0)
    ts_new = datetime(2026, 8, 14, 12, 0, 0)
    _seed_hw_device(TestingSession, host="10.0.0.1", port=22, scanned_at=ts_old)
    _seed_hw_device(TestingSession, host="10.0.0.1", port=22, scanned_at=ts_new, vendor="Cisco", model="ISR-4321")

    _seed_drift_event(
        TestingSession,
        host="10.0.0.1", port=22, event_type="tier_crossing",
        old_value="Tier 2", new_value="Tier 1", detected_at=ts_new,
    )
    _seed_drift_event(
        TestingSession,
        host="10.0.0.1", port=22, event_type="cve_delta",
        old_value="0", new_value="1", detected_at=ts_old,
    )

    resp = client.get("/api/hardware/drift")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["latest_events"]) == 1
    assert data["latest_events"][0]["event_type"] == "tier_crossing"
    assert data["latest_events"][0]["direction"] == "worsened"
    assert "severity" not in data["latest_events"][0]
    assert len(data["historical_events"]) == 1
    assert data["historical_events"][0]["event_type"] == "cve_delta"


def test_hardware_drift_historical_truncation():
    """historical_truncated is True when more than limit rows exist."""
    from datetime import datetime, timedelta

    client, TestingSession = _drift_client_and_session()
    ts_new = datetime(2026, 8, 14, 12, 0, 0)
    _seed_hw_device(TestingSession, host="10.0.0.1", port=22, scanned_at=ts_new)
    _seed_hw_device(TestingSession, host="10.0.0.1", port=22, scanned_at=ts_new - timedelta(days=10))

    for i in range(3):
        _seed_drift_event(
            TestingSession,
            host="10.0.0.1", port=22, event_type="eol_state_change",
            old_value="ok", new_value="approaching",
            detected_at=ts_new - timedelta(days=1 + i),
        )

    resp = client.get("/api/hardware/drift?limit=2")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["historical_events"]) == 2
    assert data["historical_truncated"] is True


def test_hardware_drift_limit_out_of_range_returns_422():
    client, _ = _drift_client_and_session()
    assert client.get("/api/hardware/drift?limit=0").status_code == 422
    assert client.get("/api/hardware/drift?limit=500").status_code == 422


def test_hardware_drift_requires_auth(monkeypatch):
    """Unauthenticated requests are rejected by the router-level dependency."""
    monkeypatch.setenv("QUIRK_API_TOKEN", "test-token")
    client, _ = _drift_client_and_session()
    resp = client.get("/api/hardware/drift")
    assert resp.status_code == 401
    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)


# ---- Phase 160 HWLC-17: GET /api/hardware/vendor-trends route ----


def _seed_vendor_trend_event(TestingSession, **kwargs):
    from quirk.models import VendorPqcTrendEvent

    db = TestingSession()
    try:
        defaults = dict(
            vendor="Cisco",
            event_type="pqc_status_change",
            old_value="unsupported",
            new_value="partial",
        )
        defaults.update(kwargs)
        db.add(VendorPqcTrendEvent(**defaults))
        db.commit()
    finally:
        db.close()


def test_vendor_trends_empty_db_returns_empty_list():
    client, _ = _drift_client_and_session()
    resp = client.get("/api/hardware/vendor-trends")
    assert resp.status_code == 200
    data = resp.json()
    assert data["events"] == []
    assert data["truncated"] is False


def test_vendor_trends_authenticated_returns_events_and_truncated_keys():
    from datetime import datetime

    client, TestingSession = _drift_client_and_session()
    _seed_vendor_trend_event(
        TestingSession, detected_at=datetime(2026, 8, 14, 12, 0, 0)
    )
    resp = client.get("/api/hardware/vendor-trends")
    assert resp.status_code == 200
    data = resp.json()
    assert "events" in data
    assert "truncated" in data
    assert len(data["events"]) == 1


def test_vendor_trends_requires_auth(monkeypatch):
    """Unauthenticated requests are rejected by the router-level dependency
    — same status the existing /api/hardware/drift unauthenticated test
    asserts."""
    monkeypatch.setenv("QUIRK_API_TOKEN", "test-token")
    client, _ = _drift_client_and_session()
    resp = client.get("/api/hardware/vendor-trends")
    assert resp.status_code == 401
    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)


def test_vendor_trends_ordered_newest_first():
    from datetime import datetime, timedelta

    client, TestingSession = _drift_client_and_session()
    ts_new = datetime(2026, 8, 14, 12, 0, 0)
    _seed_vendor_trend_event(TestingSession, vendor="Cisco", detected_at=ts_new - timedelta(days=1))
    _seed_vendor_trend_event(TestingSession, vendor="Juniper", detected_at=ts_new)

    resp = client.get("/api/hardware/vendor-trends")
    assert resp.status_code == 200
    events = resp.json()["events"]
    assert len(events) == 2
    assert events[0]["vendor"] == "Juniper"
    assert events[1]["vendor"] == "Cisco"


def test_vendor_trends_items_have_no_host_or_port_key():
    from datetime import datetime

    client, TestingSession = _drift_client_and_session()
    _seed_vendor_trend_event(TestingSession, detected_at=datetime(2026, 8, 14, 12, 0, 0))
    resp = client.get("/api/hardware/vendor-trends")
    events = resp.json()["events"]
    assert len(events) == 1
    assert "host" not in events[0]
    assert "port" not in events[0]


def test_vendor_trends_limit_out_of_range_returns_422():
    client, _ = _drift_client_and_session()
    assert client.get("/api/hardware/vendor-trends?limit=0").status_code == 422
    assert client.get("/api/hardware/vendor-trends?limit=201").status_code == 422


def test_vendor_trends_limit_200_accepted():
    client, _ = _drift_client_and_session()
    resp = client.get("/api/hardware/vendor-trends?limit=200")
    assert resp.status_code == 200


def test_vendor_trends_three_seeded_limit_2_returns_2_and_truncated_true():
    from datetime import datetime, timedelta

    client, TestingSession = _drift_client_and_session()
    ts = datetime(2026, 8, 14, 12, 0, 0)
    for i in range(3):
        _seed_vendor_trend_event(
            TestingSession, vendor=f"Vendor{i}", detected_at=ts - timedelta(days=i)
        )

    resp = client.get("/api/hardware/vendor-trends?limit=2")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["events"]) == 2
    assert data["truncated"] is True


def test_vendor_trends_three_seeded_limit_50_returns_3_and_not_truncated():
    from datetime import datetime, timedelta

    client, TestingSession = _drift_client_and_session()
    ts = datetime(2026, 8, 14, 12, 0, 0)
    for i in range(3):
        _seed_vendor_trend_event(
            TestingSession, vendor=f"Vendor{i}", detected_at=ts - timedelta(days=i)
        )

    resp = client.get("/api/hardware/vendor-trends?limit=50")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["events"]) == 3
    assert data["truncated"] is False


# ---- Phase 156 HWLC-10: CompareResponse.hardware_drift block (Task 3) ----


def _seed_crypto_endpoint(TestingSession, scanned_at, **kwargs):
    from quirk.models import CryptoEndpoint

    db = TestingSession()
    try:
        defaults = dict(
            host="10.0.0.1",
            port=443,
            protocol="TLS",
            severity="LOW",
        )
        defaults.update(kwargs)
        db.add(CryptoEndpoint(scanned_at=scanned_at, **defaults))
        db.commit()
    finally:
        db.close()


def _compare_url(a, b) -> str:
    from urllib.parse import quote

    return f"/api/compare?a={quote(a.isoformat())}&b={quote(b.isoformat())}"


def test_compare_drift_returns_events_in_interval():
    """A drift event with detected_at inside (b, a] appears in hardware_drift."""
    from datetime import datetime

    client, TestingSession = _drift_client_and_session()
    ts_b = datetime(2026, 8, 10, 12, 0, 0)
    ts_a = datetime(2026, 8, 14, 12, 0, 0)
    _seed_crypto_endpoint(TestingSession, ts_a)
    _seed_crypto_endpoint(TestingSession, ts_b)
    _seed_drift_event(
        TestingSession,
        host="10.0.0.1", port=22, event_type="eol_state_change",
        old_value="ok", new_value="approaching", detected_at=ts_a,
    )

    resp = client.get(_compare_url(ts_a, ts_b))
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["hardware_drift"]) == 1
    assert "severity" not in body["hardware_drift"][0]
    assert body["hardware_drift"][0]["event_type"] == "eol_state_change"


def test_compare_drift_excludes_events_outside_interval():
    """A drift event detected_at == ts_b (baseline) is excluded — interval
    is half-open (ts_b, ts_a]."""
    from datetime import datetime

    client, TestingSession = _drift_client_and_session()
    ts_b = datetime(2026, 8, 10, 12, 0, 0)
    ts_a = datetime(2026, 8, 14, 12, 0, 0)
    _seed_crypto_endpoint(TestingSession, ts_a)
    _seed_crypto_endpoint(TestingSession, ts_b)
    _seed_drift_event(
        TestingSession,
        host="10.0.0.1", port=22, event_type="eol_state_change",
        old_value="ok", new_value="approaching", detected_at=ts_b,
    )
    _seed_drift_event(
        TestingSession,
        host="10.0.0.1", port=22, event_type="cve_delta",
        old_value="0", new_value="1", detected_at=datetime(2026, 8, 1, 0, 0, 0),
    )

    resp = client.get(_compare_url(ts_a, ts_b))
    assert resp.status_code == 200
    assert resp.json()["hardware_drift"] == []


def test_compare_drift_empty_when_no_events():
    """No drift events -> hardware_drift == [] and score_delta still correct."""
    from datetime import datetime

    client, TestingSession = _drift_client_and_session()
    ts_b = datetime(2026, 8, 10, 12, 0, 0)
    ts_a = datetime(2026, 8, 14, 12, 0, 0)
    _seed_crypto_endpoint(TestingSession, ts_a)
    _seed_crypto_endpoint(TestingSession, ts_b)

    resp = client.get(_compare_url(ts_a, ts_b))
    assert resp.status_code == 200
    body = resp.json()
    assert body["hardware_drift"] == []
    assert "score_delta" in body


# ---- Phase 159 HWLC-13: is_partial_scan badge (D-159-I / D-159-K) ----


def test_hardware_drift_badges_checkin_event():
    """A HardwareDriftEvent with is_partial_scan=True (as
    reconcile_device_history() sets it at insert time — Phase 159 WR-03 fix:
    captured from the producing probe, not joined against the device's
    current-state row) badges True on /api/hardware/drift (D-159-K:
    check-in becomes the 'latest' bucket — the badge makes that cause
    visible, not a defect)."""
    from datetime import datetime

    client, TestingSession = _drift_client_and_session()
    ts = datetime(2026, 8, 16, 12, 0, 0)
    _seed_hw_device(TestingSession, host="10.0.0.9", port=22, scanned_at=ts, is_partial_scan=True)
    _seed_drift_event(
        TestingSession,
        host="10.0.0.9", port=22, event_type="tier_crossing",
        old_value="Tier 2", new_value="Tier 1", detected_at=ts,
        is_partial_scan=True,
    )

    resp = client.get("/api/hardware/drift")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["latest_events"]) == 1
    assert data["latest_events"][0]["is_partial_scan"] is True


def test_hardware_drift_checkin_full_scan_event_not_badged():
    """A HardwareDevice with is_partial_scan NULL badges False on its drift
    event — NULL is not None-leak and not True."""
    from datetime import datetime

    client, TestingSession = _drift_client_and_session()
    ts = datetime(2026, 8, 16, 12, 0, 0)
    _seed_hw_device(TestingSession, host="10.0.0.10", port=22, scanned_at=ts)
    _seed_drift_event(
        TestingSession,
        host="10.0.0.10", port=22, event_type="tier_crossing",
        old_value="Tier 2", new_value="Tier 1", detected_at=ts,
    )

    resp = client.get("/api/hardware/drift")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["latest_events"]) == 1
    assert data["latest_events"][0]["is_partial_scan"] is False


def test_compare_drift_includes_and_badges_checkin_event():
    """A check-in drift event inside (ts_b, ts_a] is PRESENT in /api/compare's
    hardware_drift list AND carries is_partial_scan True — badge-not-filter
    (D-159-I): check-in-sourced device changes stay visible in the
    time-window lifecycle list. is_partial_scan is seeded directly on the
    event (Phase 159 WR-03 fix: reconcile_device_history() captures it from
    the producing probe at insert time, not via a later join)."""
    from datetime import datetime

    client, TestingSession = _drift_client_and_session()
    ts_b = datetime(2026, 8, 10, 12, 0, 0)
    ts_a = datetime(2026, 8, 14, 12, 0, 0)
    _seed_crypto_endpoint(TestingSession, ts_a)
    _seed_crypto_endpoint(TestingSession, ts_b)
    _seed_hw_device(TestingSession, host="10.0.0.11", port=22, scanned_at=ts_a, is_partial_scan=True)
    _seed_drift_event(
        TestingSession,
        host="10.0.0.11", port=22, event_type="eol_state_change",
        old_value="ok", new_value="approaching", detected_at=ts_a,
        is_partial_scan=True,
    )

    resp = client.get(_compare_url(ts_a, ts_b))
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["hardware_drift"]) == 1
    assert body["hardware_drift"][0]["is_partial_scan"] is True


def test_compare_scan_list_ignores_checkin_rows():
    """The /api/scans candidate list and score/subscore deltas for an
    unrelated scan pair are identical with and without check-in
    HardwareDevice rows seeded (D-159-J structural immunity — the score
    paths query CryptoEndpoint exclusively, which check-in never writes)."""
    from datetime import datetime

    ts_b = datetime(2026, 8, 10, 12, 0, 0)
    ts_a = datetime(2026, 8, 14, 12, 0, 0)

    # Baseline: no check-in rows.
    client1, TestingSession1 = _drift_client_and_session()
    _seed_crypto_endpoint(TestingSession1, ts_a, severity="HIGH")
    _seed_crypto_endpoint(TestingSession1, ts_b, severity="LOW")
    scans_before = client1.get("/api/scans").json()
    compare_before = client1.get(_compare_url(ts_a, ts_b)).json()

    # Same fixture, plus check-in HardwareDevice rows seeded at both timestamps.
    client2, TestingSession2 = _drift_client_and_session()
    _seed_crypto_endpoint(TestingSession2, ts_a, severity="HIGH")
    _seed_crypto_endpoint(TestingSession2, ts_b, severity="LOW")
    _seed_hw_device(TestingSession2, host="10.0.0.12", port=22, scanned_at=ts_a, is_partial_scan=True)
    _seed_hw_device(TestingSession2, host="10.0.0.12", port=22, scanned_at=ts_b, is_partial_scan=True)
    scans_after = client2.get("/api/scans").json()
    compare_after = client2.get(_compare_url(ts_a, ts_b)).json()

    assert len(scans_before) == len(scans_after)
    assert compare_before["score_delta"] == compare_after["score_delta"]
    assert compare_before["subscore_deltas"] == compare_after["subscore_deltas"]


# ---- Phase 184.3 SCORE-03: UTCDateTime stamping contract (Task 1) ----

def test_utc_datetime_stamp_utc_iso_none_is_none():
    """stamp_utc_iso(None) returns None."""
    from quirk.dashboard.api._timestamp_utils import stamp_utc_iso

    assert stamp_utc_iso(None) is None


def test_utc_datetime_stamp_utc_iso_naive_attaches_offset_unchanged_digits():
    """A naive datetime (the D-01 house pattern) gets +00:00 ATTACHED, not
    converted — the wall-clock digits must be byte-identical."""
    from datetime import datetime

    from quirk.dashboard.api._timestamp_utils import stamp_utc_iso

    result = stamp_utc_iso(datetime(2026, 9, 4, 15, 28, 56, 218111))
    assert result == "2026-09-04T15:28:56.218111+00:00"


def test_utc_datetime_stamp_utc_iso_aware_non_utc_converts():
    """An aware, non-UTC datetime IS converted to UTC — the emitted offset
    is always the literal +00:00, and the digits reflect the conversion."""
    from datetime import datetime, timedelta, timezone

    from quirk.dashboard.api._timestamp_utils import stamp_utc_iso

    aware = datetime(2026, 9, 4, 11, 28, 56, tzinfo=timezone(timedelta(hours=-4)))
    result = stamp_utc_iso(aware)
    assert result == "2026-09-04T15:28:56+00:00"
    assert result.endswith("+00:00")


def test_utc_datetime_stamp_utc_iso_date_only_does_not_raise():
    """A plain datetime.date (e.g. a SQL DATE column like
    HardwareDevice.eol_date) has .isoformat() but NO .tzinfo — the
    ``value.tzinfo is None`` guard below the hasattr check crashed with
    AttributeError before this fix (regression from db293448, found during
    Phase 185 UAT-158-01 setup). The documented contract at the top of
    ``stamp_utc_iso`` says non-datetime input is "returned via str()
    unchanged rather than raising" — a bare .isoformat() call is the more
    correct behavior for a date and is what this test locks in."""
    from datetime import date

    from quirk.dashboard.api._timestamp_utils import stamp_utc_iso

    result = stamp_utc_iso(date(2027, 3, 15))
    assert result == "2027-03-15"


def test_utc_datetime_model_dump_json_emits_offset():
    """A BaseModel field typed UTCDateTime emits the +00:00 string via
    model_dump_json() — the FastAPI JSON serialization path."""
    from datetime import datetime

    from pydantic import BaseModel

    from quirk.dashboard.api._timestamp_utils import UTCDateTime

    class _M(BaseModel):
        scanned_at: UTCDateTime

    m = _M(scanned_at=datetime(2026, 9, 4, 15, 28, 56, 218111))
    assert '"2026-09-04T15:28:56.218111+00:00"' in m.model_dump_json()


def test_utc_datetime_model_dump_stays_naive_datetime_object():
    """model_dump() (the internal/Python path, e.g. routes/scan.py's
    naive-bound comparisons at :1533-1543) returns a datetime OBJECT that is
    STILL NAIVE — proving when_used="json" scoping. Without this scoping,
    routes/scan.py would raise TypeError comparing a str to a naive bound."""
    from datetime import datetime

    from pydantic import BaseModel

    from quirk.dashboard.api._timestamp_utils import UTCDateTime

    class _M(BaseModel):
        scanned_at: UTCDateTime

    m = _M(scanned_at=datetime(2026, 9, 4, 15, 28, 56, 218111))
    dumped = m.model_dump()
    assert isinstance(dumped["scanned_at"], datetime)
    assert dumped["scanned_at"].tzinfo is None
    assert dumped["scanned_at"] == datetime(2026, 9, 4, 15, 28, 56, 218111)


def test_utc_datetime_model_validate_offset_less_string_unaffected():
    """model_validate() of an offset-less string still parses exactly as
    before — PlainSerializer affects the serialize direction only, never
    validation."""
    from datetime import datetime

    from pydantic import BaseModel

    from quirk.dashboard.api._timestamp_utils import UTCDateTime

    class _M(BaseModel):
        scanned_at: UTCDateTime

    m = _M.model_validate({"scanned_at": "2026-09-04T15:28:56.218111"})
    assert m.scanned_at == datetime(2026, 9, 4, 15, 28, 56, 218111)
    assert m.scanned_at.tzinfo is None


# ---- Phase 184.3 SCORE-03: offset reaches the wire (Task 3) ----

def test_scanned_at_offset_reaches_get_scans_wire():
    """SCORE-03 SC-1: GET /api/scans previously served
    "scanned_at": "2026-09-04T15:28:56.218111" — no UTC offset — which
    ECMAScript's new Date() misparses as LOCAL time, producing a 4-hour
    skew. This test asserts on the RAW JSON TEXT (not a re-parsed object)
    that the served scanned_at ends with the literal +00:00 and that its
    leading date-time digits equal the seeded naive value UNCHANGED — the
    offset is ATTACHED, not converted; a conversion would be a 4-hour
    regression in the opposite direction that a parsed-datetime assertion
    would not catch. Also asserts scan_id (D-05, an identity/join key) is
    byte-identical to the seeded key, so a shape change here fails loudly
    rather than silently emptying a future join's result set.
    """
    from datetime import datetime

    seeded_ts = datetime(2026, 9, 4, 15, 28, 56, 218111)

    client, TestingSession = _drift_client_and_session()
    _seed_crypto_endpoint(TestingSession, seeded_ts, scan_run_id=None)

    resp = client.get("/api/scans")
    assert resp.status_code == 200

    raw_text = resp.text
    assert '"scanned_at":"2026-09-04T15:28:56.218111+00:00"' in raw_text.replace(
        '", "', '","'
    ) or '"2026-09-04T15:28:56.218111+00:00"' in raw_text

    body = resp.json()
    assert len(body) == 1
    assert body[0]["scanned_at"] == "2026-09-04T15:28:56.218111+00:00"

    # D-05: scan_id is an opaque join key derived from the legacy
    # microsecond-truncated, space-separated form (scan_run_id IS NULL) —
    # must be byte-identical to what routes/scan.py:1315 actually produces.
    expected_scan_id = seeded_ts.replace(microsecond=0).isoformat(sep=" ")
    assert body[0]["scan_id"] == expected_scan_id


# ---------------------------------------------------------------------------
# Phase 184.4-07 Task 3: route-level coverage proving the dashboard band
# matches the report band for the three sites fixed in Task 1.
#
# Reuses the same reproduction shape as tests/test_score_severity_floor_
# regression.py's D-13 fixture (score >= 85 with one open CRITICAL), but
# expressed as real CryptoEndpoint DB rows (rather than injected findings)
# so it exercises _derive_findings()/_derive_identity_findings() the same
# way list_scans()/compare_scans() do post-fix. Plain dicts/ORM rows only —
# no MagicMock(spec=...) anywhere in this file.
# ---------------------------------------------------------------------------

def _floor_clean_endpoint_kwargs(i: int, now, scan_run_id: str) -> dict:
    """A single clean TLS endpoint: fresh ECDSA cert, TLS 1.3, no weak ciphers.

    999.115: also PQC-ready. These three severity-floor tests are about the
    CONSEQUENCE ceiling, and the new "no PQC, no 100" ceiling was capping the
    same fixtures at 84 for an unrelated reason — including the *uncapped*
    control, which began reporting a rating_cap_reason while carrying no
    CRITICAL at all. Marking the clean endpoint PQC-ready keeps every cap
    except the mechanism under test out of the fixture (43480cbd precedent).

    Reachable, not invented: `build_evidence_summary` increments
    `pqc_hybrid_endpoint_count` from the literal `service_detail` marker
    "pqc-hybrid-detected" (evidence.py, PQC-02 D-05), which the scanner emits
    for a TLS endpoint negotiating X25519MLKEM768 — exactly what these
    endpoints otherwise describe.
    """
    from datetime import timedelta

    return dict(
        host=f"clean{i}.floor.example.com",
        port=443,
        protocol="TLS",
        scan_error=None,
        service_detail="pqc-hybrid-detected",   # 999.115, see docstring
        tls_version="TLSv1.3",
        cipher_suite="TLS_AES_256_GCM_SHA384",
        tls_weak_ciphers_present=False,
        tls_legacy_suites_present=False,
        cert_pubkey_alg="ECDSA",
        cert_pubkey_size=256,
        cert_not_after=now + timedelta(days=200),
        cert_subject="CN=clean",
        cert_issuer="CN=CA",
        tls_supported_versions="TLSv1.3",
        scan_run_id=scan_run_id,
    )


def _floor_critical_endpoint_kwargs(now, scan_run_id: str) -> dict:
    """One endpoint with an EXPIRED certificate — _derive_findings() (scan.py)
    synthesizes a CRITICAL 'Certificate expired' finding from this shape,
    matching the D-13 reproduction (Phase 184.2 UAT-184.2-05) without
    inventing a new one."""
    from datetime import timedelta

    kwargs = _floor_clean_endpoint_kwargs(999, now, scan_run_id)
    kwargs["host"] = "critical.floor.example.com"
    kwargs["cert_not_after"] = now - timedelta(days=5)
    return kwargs


def test_list_scans_high_score_with_one_critical_is_capped_with_cap_reason():
    """184.4-07 Task 3: /api/scans (the list_scans site fixed in Task 1) must
    return a capped rating (not 'EXCELLENT') and a non-null rating_cap_reason
    for a session whose COMPUTED score is >= 85 while it carries one open
    CRITICAL finding -- proving the dashboard history band agrees with what a
    report for the same scan would show. Pre-fix (findings-less
    build_evidence_summary(eps)) this would have scored severity-blind and
    stayed EXCELLENT.

    999.115 — renamed from `..._returns_fair_and_cap_reason`. Phase 184.4 D-03
    capped the BAND only, so this returned FAIR while the number stayed 94;
    D-03 is superseded (operator-approved 2026-09-14) and
    `_consequence_ceiling()` now caps the NUMBER first, compressing 94 -> 32
    with the band derived from it as POOR. The old name asserted the opposite
    of what the test now checks.

    The `>= 85` precondition is preserved in MEANING rather than deleted: it
    was always "EXCELLENT before the cap", and that value now lives in
    `rating_cap_reason`'s disclosed `(computed NN)` rather than in the emitted
    score. It is parsed out and asserted below rather than pinned, so the
    fixture still cannot drift out from under the test.
    """
    import re
    from datetime import datetime, timezone

    client, TestingSession = _drift_client_and_session()
    now = datetime.now(timezone.utc)
    run_id = now.isoformat()
    for i in range(5):
        _seed_crypto_endpoint(
            TestingSession, now, **_floor_clean_endpoint_kwargs(i, now, run_id)
        )
    _seed_crypto_endpoint(
        TestingSession, now, **_floor_critical_endpoint_kwargs(now, run_id)
    )

    resp = client.get("/api/scans")
    assert resp.status_code == 200
    items = {item["scan_id"]: item for item in resp.json()}
    assert run_id in items
    item = items[run_id]

    reason = item.get("rating_cap_reason")
    assert reason, (
        "/api/scans must carry a non-null rating_cap_reason when the score is capped."
    )
    assert "CRITICAL" in reason, (
        f"The cap must be attributed to the open CRITICAL finding; got {reason!r}."
    )
    _computed = re.search(r"computed (\d+)", reason)
    assert _computed, (
        "rating_cap_reason must disclose the pre-cap number as '(computed NN)', or a "
        f"capped score reads as a computed one; got {reason!r}."
    )
    assert int(_computed.group(1)) >= 85, (
        "Fixture must reproduce the documented EXCELLENT-before-cap precondition: a "
        f"computed score >= 85 carrying one open CRITICAL. Got {_computed.group(1)}."
    )
    # 999.115: was `rating == "FAIR"` under D-03's band-only cap. The band is now
    # derived from the capped NUMBER, so it reads POOR and agrees with it.
    assert item["rating"] == "POOR", (
        f"/api/scans rating {item['rating']!r} must be POOR — derived from the "
        f"consequence-capped score {item['score']!r}, not the raw EXCELLENT a "
        "severity-blind evidence summary would have produced."
    )
    assert item["score"] < 85, (
        f"The emitted score {item['score']!r} must be the CAPPED value, not the "
        "computed one — the whole point of superseding D-03 is that the number and "
        "the label no longer disagree."
    )


def test_list_scans_no_critical_returns_uncapped_null_reason():
    """184.4-07 Task 3: an uncapped session's rating_cap_reason is null/absent."""
    from datetime import datetime, timezone

    client, TestingSession = _drift_client_and_session()
    now = datetime.now(timezone.utc)
    run_id = now.isoformat()
    for i in range(5):
        _seed_crypto_endpoint(
            TestingSession, now, **_floor_clean_endpoint_kwargs(i, now, run_id)
        )

    resp = client.get("/api/scans")
    assert resp.status_code == 200
    items = {item["scan_id"]: item for item in resp.json()}
    item = items[run_id]

    assert item["rating"] != "FAIR"
    # 258 D-12: open MEDIUM clamps to 95. The five clean RSA endpoints each
    # carry the quantum-vulnerable-key MEDIUM, so the computed 100 is clamped
    # to 95 (still EXCELLENT) and that clamp, and only it, is disclosed. No
    # consequence (CRITICAL/HIGH) cap may appear.
    assert item["score"] == 95 and item["rating"] == "EXCELLENT"
    assert item.get("rating_cap_reason") == (
        "5 open MEDIUM findings — score limited to 95 (computed 100)"
    ), (
        f"Session without a CRITICAL must carry only the MEDIUM clamp reason; got "
        f"{item.get('rating_cap_reason')!r}."
    )


def test_compare_scans_caps_only_the_side_carrying_the_critical():
    """184.4-07 Task 3: /compare (the two compare_scans sites fixed in Task 1)
    must derive findings PER SIDE -- side A (with the CRITICAL) comes back
    capped, side B (clean) comes back uncapped and DIFFERENT from side A.
    A shared or swapped findings list between the two sides would make both
    sides agree, which this test is specifically designed to catch.

    999.115 — side A's expected band moved FAIR -> POOR. Phase 184.4 D-03
    capped the BAND only; the superseding `_consequence_ceiling()` caps the
    NUMBER first and the band is derived from it. The per-side isolation this
    test exists to prove is untouched — only the band A lands in moved."""
    from datetime import datetime, timedelta, timezone

    client, TestingSession = _drift_client_and_session()
    now = datetime.now(timezone.utc)
    ts_a = now
    ts_b = now - timedelta(minutes=10)
    run_id_a = ts_a.isoformat()
    run_id_b = ts_b.isoformat()

    for i in range(5):
        _seed_crypto_endpoint(
            TestingSession, ts_a, **_floor_clean_endpoint_kwargs(i, now, run_id_a)
        )
    _seed_crypto_endpoint(
        TestingSession, ts_a, **_floor_critical_endpoint_kwargs(now, run_id_a)
    )
    for i in range(5):
        _seed_crypto_endpoint(
            TestingSession, ts_b, **_floor_clean_endpoint_kwargs(i, now, run_id_b)
        )

    resp = client.get(_compare_url(ts_a, ts_b))
    assert resp.status_code == 200
    body = resp.json()

    # 999.115: was `== "FAIR"` under D-03's band-only cap.
    assert body["scan_a"]["rating"] == "POOR", (
        f"Side A carries the CRITICAL and must be capped to POOR; got "
        f"{body['scan_a']['rating']!r}."
    )
    assert body["scan_a"].get("rating_cap_reason"), (
        "Side A must carry a non-null rating_cap_reason."
    )
    assert body["scan_b"]["rating"] != "POOR", (
        f"Side B is clean and must NOT be capped; got {body['scan_b']['rating']!r}."
    )
    # 258 D-12: open MEDIUM clamps to 95. Side B's computed 100 is clamped to
    # 95 by its five RSA-key MEDIUMs; that is the only reason it may carry.
    assert body["scan_b"]["score"] == 95 and body["scan_b"]["rating"] == "EXCELLENT"
    assert body["scan_b"].get("rating_cap_reason") == (
        "5 open MEDIUM findings — score limited to 95 (computed 100)"
    ), (
        "Side B (clean) must carry only the MEDIUM clamp reason, never a "
        f"CRITICAL cap; got {body['scan_b'].get('rating_cap_reason')!r}."
    )
    assert body["scan_a"]["rating"] != body["scan_b"]["rating"], (
        "Side A and side B must return DIFFERENT bands -- identical bands here "
        "would indicate a shared or swapped per-side findings list."
    )


# ---- Phase 262 D-05: /api/scan/latest hardware is per-scan ----


def test_scan_latest_hardware_is_scoped_to_the_resolved_scan():
    """Scan A (explicit ?scan_id=) lists only its own device; the later
    TLS-only scan B lists no hardware even though scan A's keyed row and a
    legacy NULL-key row exist (D-05 / D-04)."""
    from datetime import datetime

    client, TestingSession = _drift_client_and_session()
    ts_a = datetime(2026, 8, 10, 12, 0, 0)
    ts_b = datetime(2026, 8, 14, 12, 0, 0)
    run_a, run_b = ts_a.isoformat(), ts_b.isoformat()  # scan_id == scan_run_id
    _seed_crypto_endpoint(TestingSession, ts_a, scan_run_id=run_a)
    _seed_crypto_endpoint(TestingSession, ts_b, scan_run_id=run_b)
    _seed_hw_device(
        TestingSession, host="10.0.262.1", port=22, scanned_at=ts_a,
        scan_run_id=run_a,
    )
    _seed_hw_device(  # legacy row: NULL scan keys, never surfaces (D-04)
        TestingSession, host="10.0.262.2", port=22, scanned_at=ts_a,
    )

    resp_a = client.get(f"/api/scan/latest?scan_id={ts_a.isoformat()}")
    assert resp_a.status_code == 200
    body_a = resp_a.json()
    assert [f["host"] for f in body_a["hardware_findings"]] == ["10.0.262.1"]
    assert [c["host"] for c in body_a["hardware_devices"]] == ["10.0.262.1"]

    resp_b = client.get(f"/api/scan/latest?scan_id={ts_b.isoformat()}")
    assert resp_b.status_code == 200
    body_b = resp_b.json()
    assert body_b["hardware_findings"] == []
    assert body_b["hardware_devices"] == []
