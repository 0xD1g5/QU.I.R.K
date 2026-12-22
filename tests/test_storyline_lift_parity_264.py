"""Phase 264 SENSOR-12 (D-13, D-14): the finding storyline drawer shows the
same score lift as the roadmap.

Before Phase 264 the drawer computed its lift with
``lift_context_for_scan(db, ep.scan_run_id)``, which returns ``{}`` for any
row without a ``scan_run_id``. Every pushed sensor row is such a row, so the
drawer showed no lift for sensor findings while the roadmap showed a number.
The drawer now resolves the selected scan (``scan_id``, latest when omitted)
through the headline's own ``_resolve_scan_endpoints`` and scores it with
``lift_context_for_endpoints``, using the headline's calibration choice.

Every parity test compares two live API responses: the drawer's
``theme_score_lift`` and the roadmap node's ``score_lift`` for the same slug.
``scan_id`` values are sent with ``params=`` (an f-string URL would decode
``+00:00`` to a space).
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from quirk.dashboard.api.app import create_app
from quirk.dashboard.api.deps import get_db
from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.roadmap import build_phased_roadmap
from quirk.intelligence.score_lift import compute_item_lifts
from quirk.intelligence.scoring import compute_readiness_score
from quirk.models import Base, CryptoEndpoint, MergeRun, RemediationItemFingerprint
from quirk.ticketing.base import TicketingChannel

SLUG = "high-impact-findings"
CLI_TITLE = "TLS certificate uses undersized RSA key"
O_MERGE = {"agility_rsa_only_penalty": 30.0}

TS_A = datetime(2026, 12, 3, 10, 0, 0)
M_STRICT = datetime(2026, 12, 4, 11, 0, 0)
M_LENIENT = datetime(2026, 12, 5, 11, 0, 0)
TS_B = datetime(2026, 12, 7, 10, 0, 0)
KEY_A = TS_A.isoformat(sep=" ")
KEY_B = TS_B.isoformat(sep=" ")


def _sensor_endpoint(scanned_at, host, sensor_id="sensor-1"):
    """A pushed sensor row: sensor_id set, no scan_run_id (the console assigns
    none). An undersized RSA certificate gives the high-impact-findings theme."""
    return CryptoEndpoint(
        host=host, port=443, protocol="TLS", cert_pubkey_alg="RSA",
        cert_pubkey_size=1024, scan_run_id=None, scanned_at=scanned_at,
        segment="s1", sensor_id=sensor_id,
    )


def _fingerprint(host):
    return RemediationItemFingerprint(
        slug=SLUG,
        scan_run_id=None,
        finding_fingerprint=TicketingChannel.compute_fingerprint(
            {"host": host, "port": 443, "title": CLI_TITLE}
        ),
        host=host,
        port=443,
        finding_title=CLI_TITLE,
        state="open",
    )


def _merge_run(merged_at, profile, overrides=None):
    return MergeRun(
        scan_id=merged_at.isoformat(), merged_at=merged_at, endpoint_count=1,
        sensor_count=1, calibration_profile=profile,
        calibration_overrides_json=(
            json.dumps(overrides, sort_keys=True) if overrides is not None else None
        ),
    )


def _make_client(rows):
    engine = create_engine(
        f"sqlite:///file:story264_{uuid.uuid4().hex}?mode=memory&cache=shared&uri=true",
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
    client = TestClient(app, headers={"X-Quirk-Request": "1"})
    return client, Session, engine


@pytest.fixture()
def env(monkeypatch, tmp_path):
    """Sensor session A (before the strict merge) and sensor session B (after
    the newest, lenient merge), each with one undersized-RSA finding."""
    monkeypatch.setattr(
        "quirk.dashboard.api.routes.scan._resolve_output_dir", lambda: tmp_path
    )
    client, Session, engine = _make_client([
        _merge_run(M_STRICT, "strict"),
        _merge_run(M_LENIENT, "lenient", O_MERGE),
        _sensor_endpoint(TS_A, "a.example.com"),
        _sensor_endpoint(TS_B, "b.example.com", sensor_id="sensor-2"),
        _fingerprint("a.example.com"),
        _fingerprint("b.example.com"),
    ])
    yield client, Session
    client.close()
    engine.dispose()


def _endpoint_id(Session, host) -> int:
    db = Session()
    try:
        return db.query(CryptoEndpoint).filter(CryptoEndpoint.host == host).one().id
    finally:
        db.close()


def _roadmap_lift(client, scan_id=None):
    params = {"scan_id": scan_id} if scan_id is not None else {}
    resp = client.get("/api/scan/latest", params=params)
    assert resp.status_code == 200, resp.text
    node = next(n for n in resp.json()["roadmap"]["nodes"] if n["slug"] == SLUG)
    return node["score_lift"]


def _drawer(client, ep_id, scan_id=None):
    params = {"title": CLI_TITLE}
    if scan_id is not None:
        params["scan_id"] = scan_id
    return client.get(f"/api/findings/{ep_id}/storyline", params=params)


def _lift_under(Session, host, profile, weights=None):
    db = Session()
    try:
        eps = db.query(CryptoEndpoint).filter(CryptoEndpoint.host == host).all()
        findings = derive_dashboard_finding_items(eps)
        ev = build_evidence_summary(eps, [f.model_dump() for f in findings])
    finally:
        db.close()
    score = compute_readiness_score(ev, profile=profile, weights=weights)
    items = build_phased_roadmap(ev, score).get("items", [])
    return compute_item_lifts(ev, items, profile=profile, weights=weights).get(SLUG)


def test_sensor_row_drawer_lift_equals_roadmap(env):
    client, Session = env
    ep_id = _endpoint_id(Session, "b.example.com")
    roadmap = _roadmap_lift(client, KEY_B)
    resp = _drawer(client, ep_id, KEY_B)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["theme_slug"] == SLUG
    assert roadmap is not None
    assert data["theme_score_lift"] is not None
    assert data["theme_score_lift"] == roadmap


def test_sensor_row_under_non_newest_merge_parity(env):
    client, Session = env
    ep_id = _endpoint_id(Session, "a.example.com")
    strict = _lift_under(Session, "a.example.com", "strict")
    lenient = _lift_under(Session, "a.example.com", "lenient", O_MERGE)
    # Non-vacuity: the merge in force (strict) and the newest merge (lenient
    # + overrides) give different lifts for this slug.
    assert strict is not None and strict != lenient
    roadmap = _roadmap_lift(client, KEY_A)
    resp = _drawer(client, ep_id, KEY_A)
    assert resp.status_code == 200, resp.text
    assert resp.json()["theme_score_lift"] == roadmap == strict


def test_latest_without_scan_id_parity(env):
    client, Session = env
    # Latest is session B (MAX scanned_at, NULL key, SESSION_BRACKET window).
    ep_id = _endpoint_id(Session, "b.example.com")
    roadmap = _roadmap_lift(client)
    resp = _drawer(client, ep_id)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert roadmap is not None
    assert data["theme_score_lift"] == roadmap


def test_stale_scan_id_gives_none_lift_200(env):
    client, Session = env
    # Session B is selected, but the finding belongs to session A: never show
    # another session's lift.
    ep_id = _endpoint_id(Session, "a.example.com")
    resp = _drawer(client, ep_id, KEY_B)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["theme_slug"] == SLUG
    assert data["theme_finding_count"] is not None
    assert data["theme_score_lift"] is None
    # Non-vacuity: with its own session selected the same finding has a lift.
    own = _drawer(client, ep_id, KEY_A)
    assert own.status_code == 200, own.text
    assert own.json()["theme_score_lift"] is not None


def test_invalid_scan_id_gives_none_lift_200(env):
    client, Session = env
    ep_id = _endpoint_id(Session, "a.example.com")
    marker = "zz-not-an-iso-scan-id-264"
    resp = _drawer(client, ep_id, marker)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["theme_slug"] == SLUG
    assert data["theme_score_lift"] is None
    assert marker not in resp.text

    too_long = _drawer(client, ep_id, "2" * 65)
    assert too_long.status_code == 422
