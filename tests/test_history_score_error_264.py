"""Phase 264 SENSOR-10 (D-06, D-08, D-09): one session that fails to score
does not fail the History list or the Trends timeline.

Three legacy (NULL scan_run_id) sessions on distinct days and hosts. A chosen
session (host ``b.example.com``) is made to raise inside scoring, either in
``compute_readiness_score`` or in the derive step, as each route imports them.
The request must return 200, the other sessions must keep their normal
scores, History must flag the chosen row with ``score_error`` and a None
score, and the timeline must drop the point and count it.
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
from quirk.models import Base, CryptoEndpoint
from quirk.util.safe_exc import safe_str

TS = {
    "a.example.com": datetime(2026, 12, 1, 9, 0, 0),
    "b.example.com": datetime(2026, 12, 2, 9, 0, 0),
    "c.example.com": datetime(2026, 12, 3, 9, 0, 0),
}
BAD_HOST = "b.example.com"
BAD_KEY = TS[BAD_HOST].isoformat(sep=" ")
BOOM = "scoring exploded for this session"


def _endpoint(host, scanned_at):
    """An expired RSA-only certificate, so each session has a real score
    and at least one derived finding."""
    return CryptoEndpoint(
        host=host, port=443, protocol="TLS", severity="INFO", scan_error=None,
        tls_blocker_reason=None, service_detail="", cert_pubkey_alg="RSA",
        cert_not_after=datetime(2026, 1, 1), cert_subject=f"CN={host}",
        cert_issuer="CN=Some CA", tls_version="TLSv1.3",
        cipher_suite="TLS_AES_256_GCM_SHA384", tls_supported_versions="TLSv1.3",
        scan_run_id=None, scanned_at=scanned_at,
    )


@pytest.fixture()
def env(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "quirk.dashboard.api.routes.scan._resolve_output_dir", lambda: tmp_path
    )
    engine = create_engine(
        f"sqlite:///file:hist264_{uuid.uuid4().hex}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = Session()
    for host, ts in TS.items():
        db.add(_endpoint(host, ts))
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
    yield client
    client.close()
    engine.dispose()


def _hosts(eps):
    return {getattr(e, "host", None) for e in eps}


def _patch_score_raises(monkeypatch, module, derive_name):
    """Pass the derive step through, remembering whose endpoints it saw, and
    make compute_readiness_score raise for the bad host's session only."""
    mod = __import__(module, fromlist=["x"])
    real_derive = getattr(mod, derive_name)
    real_score = mod.compute_readiness_score
    seen = {"hosts": set()}

    def derive(eps, *a, **kw):
        seen["hosts"] = _hosts(eps)
        return real_derive(eps, *a, **kw)

    def score(*a, **kw):
        if BAD_HOST in seen["hosts"]:
            raise RuntimeError(BOOM)
        return real_score(*a, **kw)

    monkeypatch.setattr(f"{module}.{derive_name}", derive)
    monkeypatch.setattr(f"{module}.compute_readiness_score", score)


def _patch_derive_raises(monkeypatch, module, derive_name):
    mod = __import__(module, fromlist=["x"])
    real_derive = getattr(mod, derive_name)

    def derive(eps, *a, **kw):
        if BAD_HOST in _hosts(eps):
            raise RuntimeError(BOOM)
        return real_derive(eps, *a, **kw)

    monkeypatch.setattr(f"{module}.{derive_name}", derive)


SCAN = "quirk.dashboard.api.routes.scan"
TRENDS = "quirk.dashboard.api.routes.trends"


def _history(client):
    resp = client.get("/api/scans")
    assert resp.status_code == 200, resp.text
    return {r["scan_id"]: r for r in resp.json()}


def _assert_history_isolated(rows, baseline):
    assert set(rows) == set(baseline)
    assert len(rows) == 3
    bad = rows[BAD_KEY]
    assert bad["score_error"] is True
    assert bad["score"] is None
    assert bad["rating"] == ""
    # Calibration fields are still filled from the resolver (D-06).
    assert bad["calibration_profile"] == baseline[BAD_KEY]["calibration_profile"]
    assert bad["calibration_profile"] is not None
    assert bad["calibration_note"] == baseline[BAD_KEY]["calibration_note"]
    # Counts are not trusted after a failure; the server sends the zero
    # default and the UI renders them as "—" (D-07).
    assert bad["finding_counts"] == {"high": 0, "medium": 0, "low": 0}
    for key, row in rows.items():
        if key == BAD_KEY:
            continue
        assert row["score_error"] is False
        assert row["score"] is not None
        assert row["score"] == baseline[key]["score"]
        assert row["rating"] == baseline[key]["rating"]
        assert row["finding_counts"] == baseline[key]["finding_counts"]


def test_history_default_score_error_false(env):
    rows = _history(env)
    assert len(rows) == 3
    for row in rows.values():
        assert row["score_error"] is False
        assert row["score"] is not None


def test_history_one_session_score_raises_others_intact(env, monkeypatch, caplog):
    baseline = _history(env)
    _patch_score_raises(monkeypatch, SCAN, "derive_dashboard_finding_items")
    with caplog.at_level(logging.WARNING, logger=SCAN):
        rows = _history(env)
    _assert_history_isolated(rows, baseline)
    msgs = [r.getMessage() for r in caplog.records
            if "list_scans: scoring failed for session" in r.getMessage()]
    assert len(msgs) == 1
    assert BAD_KEY in msgs[0]
    assert msgs[0].endswith(safe_str(RuntimeError(BOOM)))
    assert "Traceback" not in msgs[0]


def test_history_one_session_derive_raises(env, monkeypatch, caplog):
    baseline = _history(env)
    _patch_derive_raises(monkeypatch, SCAN, "derive_dashboard_finding_items")
    with caplog.at_level(logging.WARNING, logger=SCAN):
        rows = _history(env)
    _assert_history_isolated(rows, baseline)
    assert any(
        "list_scans: scoring failed for session" in r.getMessage()
        and BAD_KEY in r.getMessage()
        for r in caplog.records
    )


def _timeline(client):
    resp = client.get("/api/trends/timeline")
    assert resp.status_code == 200, resp.text
    return resp.json()


def _assert_timeline_isolated(data, baseline):
    assert data["unscored_sessions"] == 1
    assert len(data["sessions"]) == 2
    assert not any(p["session_ts"].startswith("2026-12-02") for p in data["sessions"])
    base = {p["session_ts"]: p for p in baseline["sessions"]}
    for p in data["sessions"]:
        assert p["score"] == base[p["session_ts"]]["score"]
        assert p["score"] is not None


def test_timeline_default_unscored_zero(env):
    data = _timeline(env)
    assert data["unscored_sessions"] == 0
    assert len(data["sessions"]) == 3


def test_timeline_one_session_score_raises_is_skipped_and_counted(env, monkeypatch, caplog):
    baseline = _timeline(env)
    _patch_score_raises(monkeypatch, TRENDS, "derive_dashboard_scoring_findings")
    with caplog.at_level(logging.WARNING, logger=TRENDS):
        data = _timeline(env)
    _assert_timeline_isolated(data, baseline)
    msgs = [r.getMessage() for r in caplog.records
            if "trends timeline: scoring failed for session" in r.getMessage()]
    assert len(msgs) == 1
    assert "2026-12-02" in msgs[0]
    assert msgs[0].endswith(safe_str(RuntimeError(BOOM)))
    assert "Traceback" not in msgs[0]


def test_timeline_one_session_derive_raises_is_skipped_and_counted(env, monkeypatch):
    baseline = _timeline(env)
    _patch_derive_raises(monkeypatch, TRENDS, "derive_dashboard_scoring_findings")
    data = _timeline(env)
    _assert_timeline_isolated(data, baseline)
