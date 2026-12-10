"""Tests for GET/POST/PATCH/DELETE /api/schedules — Phase 63 Plan 03 / SCHED-03.

Uses the shared `dashboard_client` fixture from conftest.py which:
  - provides an in-memory SQLite DB with all tables created
  - sets X-Quirk-Request: 1 on every request (CSRF satisfied)
  - does NOT set QUIRK_API_TOKEN (auth disabled by default)

Auth/CSRF negative-path tests use monkeypatch + fresh clients (same pattern as test_api_auth.py).
"""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

from quirk.dashboard.api.app import create_app
from quirk.dashboard.api.deps import get_db
from quirk.models import Base, ScheduledRun
from tests.conftest import make_isolated_memory_engine


# --------------------------------------------------------------------------
# Helpers for auth/csrf negative-path tests
# --------------------------------------------------------------------------

def _make_test_engine():
    # RVW-017: a per-test database. This used to be the process-wide
    # anonymous shared-cache DB, which every other test file also joined.
    engine = make_isolated_memory_engine()
    return engine


def _app_with_db():
    """Create a fresh TestClient backed by an in-memory DB."""
    engine = _make_test_engine()
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    return app, TestClient(app, raise_server_exceptions=False)


_VALID_PAYLOAD = {
    "name": "weekly-prod",
    "cron_expr": "0 2 * * 1",
    "target": "prod.example.com",
    "profile": "balanced",
}


# --------------------------------------------------------------------------
# Test 1: GET /api/schedules with empty DB returns []
# --------------------------------------------------------------------------

def test_get_schedules_empty(dashboard_client):
    """GET /api/schedules with no schedules returns 200 and empty list."""
    response = dashboard_client.get("/api/schedules")
    assert response.status_code == 200, response.text
    data = response.json()
    assert "schedules" in data
    assert data["schedules"] == []


# --------------------------------------------------------------------------
# Test 2: POST /api/schedules creates a schedule
# --------------------------------------------------------------------------

def test_post_schedule_creates(dashboard_client):
    """POST /api/schedules returns 201 with the new schedule."""
    response = dashboard_client.post("/api/schedules", json=_VALID_PAYLOAD)
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["name"] == "weekly-prod"
    assert data["cron_expr"] == "0 2 * * 1"
    assert data["target"] == "prod.example.com"
    assert data["profile"] == "balanced"
    assert data["enabled"] is True
    assert "id" in data
    assert data["id"] > 0


# --------------------------------------------------------------------------
# Test 3: POST with invalid cron returns 400
# --------------------------------------------------------------------------

def test_post_invalid_cron_returns_400(dashboard_client):
    """POST /api/schedules with a bad cron_expr returns 400 (not 500)."""
    payload = {**_VALID_PAYLOAD, "name": "bad-cron", "cron_expr": "not-a-cron"}
    response = dashboard_client.post("/api/schedules", json=payload)
    assert response.status_code == 400, response.text


# --------------------------------------------------------------------------
# Test 4: POST duplicate name returns 409
# --------------------------------------------------------------------------

def test_post_duplicate_name_returns_409(dashboard_client):
    """POSTing the same name twice returns 409 on the second attempt."""
    dashboard_client.post("/api/schedules", json={**_VALID_PAYLOAD, "name": "dup-test"})
    response = dashboard_client.post("/api/schedules", json={**_VALID_PAYLOAD, "name": "dup-test"})
    assert response.status_code == 409, response.text
    data = response.json()
    # T-63-16 / LEAK-02: error message must not stringify the exception
    assert "QRK-SCHED-003" in data["detail"]
    assert "IntegrityError" not in data["detail"]


# --------------------------------------------------------------------------
# Test 5: PATCH toggle enabled
# --------------------------------------------------------------------------

def test_patch_toggle_enabled(dashboard_client):
    """PATCH /api/schedules/{id} with enabled=false toggles the flag."""
    # Create a schedule
    create_resp = dashboard_client.post("/api/schedules", json={**_VALID_PAYLOAD, "name": "toggle-test"})
    assert create_resp.status_code == 201, create_resp.text
    schedule_id = create_resp.json()["id"]

    # Toggle off
    patch_resp = dashboard_client.patch(
        f"/api/schedules/{schedule_id}",
        json={"enabled": False},
    )
    assert patch_resp.status_code == 200, patch_resp.text
    assert patch_resp.json()["enabled"] is False

    # GET confirms persisted
    get_resp = dashboard_client.get("/api/schedules")
    schedules = get_resp.json()["schedules"]
    found = next((s for s in schedules if s["id"] == schedule_id), None)
    assert found is not None
    assert found["enabled"] is False


# --------------------------------------------------------------------------
# Test 6: PATCH requires CSRF header
# --------------------------------------------------------------------------

def test_patch_requires_csrf(monkeypatch):
    """PATCH without X-Quirk-Request: 1 returns 403."""
    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)
    _app, tc = _app_with_db()

    # First create a schedule using the CSRF-bearing client
    csrf_client = TestClient(_app, headers={"X-Quirk-Request": "1"})
    create_resp = csrf_client.post("/api/schedules", json={**_VALID_PAYLOAD, "name": "csrf-test"})
    assert create_resp.status_code == 201, create_resp.text
    schedule_id = create_resp.json()["id"]

    # PATCH without CSRF header
    response = tc.patch(
        f"/api/schedules/{schedule_id}",
        json={"enabled": False},
        # No X-Quirk-Request header
    )
    assert response.status_code == 403, response.text


# --------------------------------------------------------------------------
# Test 7: POST requires auth (401 when QUIRK_API_TOKEN is set)
# --------------------------------------------------------------------------

def test_post_requires_auth(monkeypatch):
    """POST without Authorization header returns 401 when QUIRK_API_TOKEN is set."""
    monkeypatch.setenv("QUIRK_API_TOKEN", "test-token")
    _app, tc = _app_with_db()

    response = tc.post(
        "/api/schedules",
        json=_VALID_PAYLOAD,
        headers={"X-Quirk-Request": "1"},
        # No Authorization header
    )
    assert response.status_code == 401, response.text


# --------------------------------------------------------------------------
# Test 8: DELETE removes the schedule
# --------------------------------------------------------------------------

def test_delete_schedule(dashboard_client):
    """DELETE /api/schedules/{id} returns 204; subsequent GET no longer includes that id."""
    create_resp = dashboard_client.post("/api/schedules", json={**_VALID_PAYLOAD, "name": "delete-test"})
    assert create_resp.status_code == 201, create_resp.text
    schedule_id = create_resp.json()["id"]

    delete_resp = dashboard_client.delete(f"/api/schedules/{schedule_id}")
    assert delete_resp.status_code == 204, delete_resp.text

    get_resp = dashboard_client.get("/api/schedules")
    schedules = get_resp.json()["schedules"]
    ids = [s["id"] for s in schedules]
    assert schedule_id not in ids


# --------------------------------------------------------------------------
# Test 9: GET includes next_run_at (computed from croniter)
# --------------------------------------------------------------------------

def test_get_includes_next_run(dashboard_client):
    """After POST with a valid cron_expr and no last_run_at, next_run_at is a non-null ISO-8601 string."""
    payload = {**_VALID_PAYLOAD, "name": "next-run-test"}
    dashboard_client.post("/api/schedules", json=payload)

    get_resp = dashboard_client.get("/api/schedules")
    schedules = get_resp.json()["schedules"]
    found = next((s for s in schedules if s["name"] == "next-run-test"), None)
    assert found is not None
    assert found["next_run_at"] is not None
    # Must be a parsable ISO-8601 string
    from datetime import datetime
    dt = datetime.fromisoformat(found["next_run_at"])
    assert dt is not None


# --------------------------------------------------------------------------
# Test 10: GET includes last_run_status from ScheduledRun
# --------------------------------------------------------------------------

def test_get_includes_last_run_status(dashboard_client):
    """Pre-seed a ScheduledRun row; GET response includes that schedule's last_run_status."""
    from datetime import datetime, timezone

    # Create schedule
    create_resp = dashboard_client.post("/api/schedules", json={**_VALID_PAYLOAD, "name": "run-status-test"})
    assert create_resp.status_code == 201, create_resp.text
    schedule_id = create_resp.json()["id"]

    # Directly seed a ScheduledRun row via the app's DB session
    from sqlalchemy.orm import sessionmaker

    # RVW-017: bind to THIS test's engine. This used to rebuild the process-wide
    # shared-cache URI from a literal; with per-test database names there is no
    # well-known URI to reconstruct, which is exactly the point.
    TestingSession = sessionmaker(bind=dashboard_client.quirk_engine)
    db = TestingSession()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    run = ScheduledRun(
        schedule_id=schedule_id,
        dispatched_at=now,
        completed_at=now,
        status="completed",
        scan_output_path=None,
        scan_id=None,
    )
    db.add(run)
    db.commit()
    db.close()

    # GET should now include the run status
    get_resp = dashboard_client.get("/api/schedules")
    schedules = get_resp.json()["schedules"]
    found = next((s for s in schedules if s["id"] == schedule_id), None)
    assert found is not None
    assert found["last_run_status"] == "completed"


# --------------------------------------------------------------------------
# Phase 260-11 / SECG-07 / D-15: last_run_failure_reason on the schedules API
# --------------------------------------------------------------------------

def _seed_runs(dashboard_client, schedule_id, runs):
    """Seed ScheduledRun rows: each entry is (minutes_offset, status, reason)."""
    from datetime import datetime, timedelta, timezone
    from sqlalchemy.orm import sessionmaker

    TestingSession = sessionmaker(bind=dashboard_client.quirk_engine)
    db = TestingSession()
    base = datetime.now(timezone.utc).replace(tzinfo=None)
    for offset, status, reason in runs:
        at = base + timedelta(minutes=offset)
        db.add(ScheduledRun(
            schedule_id=schedule_id,
            dispatched_at=at,
            completed_at=at,
            status=status,
            scan_output_path=None,
            scan_id=None,
            failure_reason=reason,
        ))
    db.commit()
    db.close()


def _find_schedule(dashboard_client, schedule_id):
    resp = dashboard_client.get("/api/schedules")
    assert resp.status_code == 200, resp.text
    return next(s for s in resp.json()["schedules"] if s["id"] == schedule_id)


def test_list_schedules_exposes_last_run_failure_reason(dashboard_client):
    """The latest run failed with a reason: GET carries that reason (and PATCH does too)."""
    create_resp = dashboard_client.post(
        "/api/schedules", json={**_VALID_PAYLOAD, "name": "failure-reason-test"}
    )
    assert create_resp.status_code == 201, create_resp.text
    schedule_id = create_resp.json()["id"]
    assert create_resp.json()["last_run_failure_reason"] is None

    reason = "config_unreadable: scan config could not be read"
    _seed_runs(dashboard_client, schedule_id, [
        (-10, "completed", None),
        (0, "failed", reason),
    ])

    found = _find_schedule(dashboard_client, schedule_id)
    assert found["last_run_status"] == "failed"
    assert found["last_run_failure_reason"] == reason

    patch_resp = dashboard_client.patch(
        f"/api/schedules/{schedule_id}", json={"enabled": False}
    )
    assert patch_resp.status_code == 200, patch_resp.text
    assert patch_resp.json()["last_run_failure_reason"] == reason


def test_failure_reason_null_when_latest_run_completed(dashboard_client):
    """An older failed run's reason must not leak onto a later completed run."""
    create_resp = dashboard_client.post(
        "/api/schedules", json={**_VALID_PAYLOAD, "name": "failure-reason-cleared"}
    )
    assert create_resp.status_code == 201, create_resp.text
    schedule_id = create_resp.json()["id"]

    _seed_runs(dashboard_client, schedule_id, [
        (-10, "failed", "dispatch_error: boom"),
        (0, "completed", None),
    ])

    found = _find_schedule(dashboard_client, schedule_id)
    assert found["last_run_status"] == "completed"
    assert found["last_run_failure_reason"] is None


# --------------------------------------------------------------------------
# Test 11: test_no_unprotected_mutating_routes (route introspection)
# --------------------------------------------------------------------------

_MUTATING_METHODS = frozenset({"POST", "PUT", "DELETE", "PATCH"})


def schedules_gated_routes(app) -> list[tuple[str, str, frozenset]]:
    """``(method, full_path, deps)`` for every mutating /api/schedules route.

    Phase 260 SECG-01 (D-01, A-01): walks with the shared recursive walker so
    routes under FastAPI 0.166's ``_IncludedRouter`` wrappers are seen, and
    ``deps`` carries include-time dependencies from ``include_context``.
    """
    from tests._route_walk import walk_api_routes

    out = []
    for route, path, deps in walk_api_routes(app.routes):
        if not path.startswith("/api/schedules"):
            continue
        for method in sorted((route.methods or set()) & _MUTATING_METHODS):
            out.append((method, path, deps))
    return out


def schedules_violations(app) -> list[str]:
    """Every mutating /api/schedules route without require_auth."""
    from quirk.dashboard.api.middleware.auth import require_auth

    return [
        f"{method} {path} — missing require_auth"
        for method, path, deps in schedules_gated_routes(app)
        if require_auth not in deps
    ]


def _unauthenticated_endpoint():
    return {"ok": True}


def test_no_unprotected_mutating_routes(monkeypatch):
    """D-06 gate: all POST/PATCH/DELETE /api/schedules routes have require_auth in dependencies.

    This mirrors the existing test_all_mutating_routes_have_auth_dependency test in
    test_api_auth.py but focuses on the new schedules routes. After Plan 03 lands,
    the original test will automatically pick up /api/schedules/* routes too.
    """
    from tests._route_walk import (
        openapi_api_pairs,
        unclassified_api_routes,
        walked_api_pairs,
    )

    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)
    app = create_app()
    assert schedules_gated_routes(app), (
        "gate walked zero mutating /api/schedules routes: it would pass vacuously"
    )
    missing = openapi_api_pairs(app) - walked_api_pairs(app)
    assert not missing, f"routes in OpenAPI but not walked: {sorted(missing)}"
    unclassified = unclassified_api_routes(app)
    assert unclassified == [], f"non-APIRoute routes under /api/ not gated: {unclassified}"
    violations = schedules_violations(app)
    assert violations == [], (
        "Schedules mutating routes missing require_auth:\n"
        + "\n".join(violations)
    )


def _ws_endpoint(websocket):
    return None


def test_schedules_gate_fails_on_unwalked_api_websocket(monkeypatch):
    """260 WR-08: a WebSocket route under /api/ turns the gate red."""
    import tests.test_schedules_api as mod
    from fastapi import APIRouter

    real = mod.create_app

    def app_with_ws():
        app = real()
        router = APIRouter()
        router.add_api_websocket_route("/schedules/zz-ws", _ws_endpoint)
        app.include_router(router, prefix="/api")
        return app

    monkeypatch.setattr(mod, "create_app", app_with_ws)
    with pytest.raises(AssertionError, match="/api/schedules/zz-ws"):
        test_no_unprotected_mutating_routes(monkeypatch)


def test_schedules_reports_unauthenticated_route_on_included_router(monkeypatch):
    from fastapi import APIRouter

    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)
    app = create_app()
    router = APIRouter()
    router.add_api_route("/schedules/zz", _unauthenticated_endpoint, methods=["POST"])
    app.include_router(router, prefix="/api")
    assert schedules_violations(app) == [
        "POST /api/schedules/zz — missing require_auth"
    ]


def test_schedules_accepts_include_time_auth_dependency(monkeypatch):
    """A-01: auth passed at include time counts (include_context on 0.166)."""
    from fastapi import APIRouter, Depends
    from quirk.dashboard.api.middleware.auth import require_auth

    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)
    app = create_app()
    router = APIRouter()
    router.add_api_route("/schedules/zz", _unauthenticated_endpoint, methods=["POST"])
    app.include_router(router, prefix="/api", dependencies=[Depends(require_auth)])
    assert ("POST", "/api/schedules/zz") in {
        (m, p) for m, p, _d in schedules_gated_routes(app)
    }
    assert schedules_violations(app) == []


# --------------------------------------------------------------------------
# 225.1-10 / D-08: schedules are checked against the server trusted_targets
# --------------------------------------------------------------------------

def _server_cfg(tmp_path, monkeypatch, body: str):
    cfg = tmp_path / "server.yaml"
    cfg.write_text(body, encoding="utf-8")
    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(cfg))
    return cfg


def test_create_schedule_untrusted_target_422(dashboard_client, tmp_path, monkeypatch):
    _server_cfg(tmp_path, monkeypatch, "security:\n  trusted_targets: [127.0.0.1]\n")
    payload = dict(_VALID_PAYLOAD, target="10.9.9.9")
    r = dashboard_client.post("/api/schedules", json=payload)
    assert r.status_code == 422, r.text
    assert "trusted-targets" in r.text


def test_create_schedule_trusted_target_201(dashboard_client, tmp_path, monkeypatch):
    _server_cfg(tmp_path, monkeypatch, "security:\n  trusted_targets: [127.0.0.1]\n")
    payload = dict(_VALID_PAYLOAD, target="127.0.0.1")
    r = dashboard_client.post("/api/schedules", json=payload)
    assert r.status_code == 201, r.text


def test_create_checkin_schedule_skips_trust_check(dashboard_client, tmp_path, monkeypatch):
    _server_cfg(tmp_path, monkeypatch, "security:\n  trusted_targets: [127.0.0.1]\n")
    r = dashboard_client.post(
        "/api/schedules",
        json={"name": "ci-fleet", "cron_expr": "0 2 * * 1", "check_in": True},
    )
    assert r.status_code == 201, r.text


def test_create_schedule_malformed_server_config_503(dashboard_client, tmp_path, monkeypatch):
    _server_cfg(tmp_path, monkeypatch, "security: [unclosed\n")
    r = dashboard_client.post("/api/schedules", json=_VALID_PAYLOAD)
    assert r.status_code == 503, r.text
    assert "DASHBOARD-014" in r.text


def test_patch_enable_rechecks_stored_target(dashboard_client, tmp_path, monkeypatch):
    from datetime import datetime
    from quirk.dashboard.api.app import create_app  # noqa: F401
    r = dashboard_client.post("/api/schedules", json=_VALID_PAYLOAD)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert dashboard_client.patch(
        f"/api/schedules/{sid}", json={"enabled": False}
    ).status_code == 200
    _server_cfg(tmp_path, monkeypatch, "security:\n  trusted_targets: [127.0.0.1]\n")
    r = dashboard_client.patch(f"/api/schedules/{sid}", json={"enabled": True})
    assert r.status_code == 422, r.text
    listing = dashboard_client.get("/api/schedules").json()["schedules"]
    assert [s for s in listing if s["id"] == sid][0]["enabled"] is False
    assert dashboard_client.patch(
        f"/api/schedules/{sid}", json={"enabled": False}
    ).status_code == 200
