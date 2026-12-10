"""Phase 102 AUTH-02 — route-coverage CI gate (all data-returning routes).

Ensures every ``/api/`` route has an auth dependency unless its exact
``(method, path)`` pair is a named exemption. This gate runs on every CI build
to prevent new unprotected routes from shipping.

Mirrors the D-06 mutating-routes gate in test_api_auth.py but drops the
mutating-methods filter so GET routes are also covered.

Phase 260 SECG-01 (D-01..D-03, A-01):

* The gate walks routes with the shared recursive walker
  (``tests/_route_walk.py``). Under CI's FastAPI (0.166) included routers sit
  under ``_IncludedRouter`` wrappers, so the old flat
  ``isinstance(route, APIRoute)`` loop saw zero ``/api/`` routes and passed
  vacuously.
* "Authenticated" is decided from the walker's dependency set, which carries
  include-time dependencies (``include_router(..., dependencies=[...])``).
  Those live on ``include_context`` under 0.166, not on ``route.dependencies``.
* The AUTH-02 xfail is gone. ``GET /api/config`` is a named, GET-only
  exemption; a ``POST /api/config`` is still a violation. An exemption whose
  pair no longer exists is reported as stale.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from quirk.dashboard.api.app import create_app
from tests._route_walk import (
    normalise_path,
    openapi_api_pairs,
    unclassified_api_routes,
    walk_api_routes,
    walked_api_pairs,
)

#: ``(method, path) -> reason``. Keyed by the exact pair, never the path alone.
EXEMPTIONS: dict[tuple[str, str], str] = {
    ("GET", "/api/health"): (
        "D-05: liveness probe, deliberately unauthenticated so load balancers "
        "and the sensor can reach it before any token exists"
    ),
    ("GET", "/api/config"): (
        "pre-login vertical bootstrap: quirk/dashboard/api/routes/config.py:1-12 "
        "'no auth required (frontend needs this before login)'; returns only "
        "the active vertical name"
    ),
}


def _auth_deps() -> frozenset:
    from quirk.dashboard.api.middleware.auth import require_auth
    from quirk.dashboard.api.middleware.sensor_auth import require_sensor_auth

    # Operator auth OR per-sensor auth (Phase 113 D-01/D-02 split).
    return frozenset({require_auth, require_sensor_auth})


def _exempt_key(method: str, path: str) -> tuple[str, str]:
    # /api/health is matched with and without its trailing slash, as before.
    path = normalise_path(path)
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    return method, path


def gated_routes(app) -> list[tuple[str, str, frozenset]]:
    """``(method, full_path, dependency_callables)`` for every ``/api/`` route."""
    out = []
    for route, path, deps in walk_api_routes(app.routes):
        if not path.startswith("/api/"):
            continue
        for method in sorted(route.methods or ()):
            out.append((method, path, deps))
    return out


def violations(app, exemptions=None) -> list[str]:
    """Every non-exempt ``/api/`` route with no auth dependency."""
    if exemptions is None:
        exemptions = EXEMPTIONS
    auth = _auth_deps()
    found = []
    for method, path, deps in gated_routes(app):
        if _exempt_key(method, path) in exemptions:
            continue
        if not deps & auth:
            found.append(f"{method} {path} — missing require_auth")
    return found


def stale_exemptions(app, exemptions=None) -> list[tuple[str, str]]:
    """Exempted ``(method, path)`` pairs that no longer exist on the app."""
    if exemptions is None:
        exemptions = EXEMPTIONS
    present = {_exempt_key(m, p) for m, p, _d in gated_routes(app)}
    return sorted(pair for pair in exemptions if pair not in present)


def _app(monkeypatch):
    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)
    return create_app()


def _unauthenticated_endpoint():
    return {"ok": True}


def test_all_data_routes_have_auth_dependency(monkeypatch):
    """AUTH-02 gate: every /api/ route is authenticated or a named exemption.

    Phase 113 D-01/D-02 split: POST /api/sensor/push intentionally uses
    require_sensor_auth (per-sensor token) rather than require_auth (operator
    token). Both are valid auth dependencies for this gate — the invariant is
    that EVERY route has SOME authentication.
    """
    app = _app(monkeypatch)
    assert gated_routes(app), "gate walked zero /api/ routes: it would pass vacuously"
    documented = openapi_api_pairs(app)
    missing = documented - walked_api_pairs(app)
    assert not missing, f"routes in OpenAPI but not walked: {sorted(missing)}"
    unclassified = unclassified_api_routes(app)
    assert unclassified == [], f"non-APIRoute routes under /api/ not gated: {unclassified}"
    found = violations(app)
    assert found == [], (
        "The following routes are missing require_auth (AUTH-02 violation):\n"
        + "\n".join(found)
    )


def test_no_stale_exemptions(monkeypatch):
    app = _app(monkeypatch)
    assert stale_exemptions(app) == []


def test_stale_exemption_check_can_fail(monkeypatch):
    app = _app(monkeypatch)
    synthetic = {**EXEMPTIONS, ("GET", "/api/zz-gone"): "synthetic"}
    assert stale_exemptions(app, synthetic) == [("GET", "/api/zz-gone")]


def test_route_coverage_reports_unauthenticated_route_on_included_router(
    monkeypatch,
):
    app = _app(monkeypatch)
    router = APIRouter()
    router.add_api_route("/zz-unauth", _unauthenticated_endpoint, methods=["GET"])
    app.include_router(router, prefix="/api")
    assert "GET /api/zz-unauth — missing require_auth" in violations(app)


def test_route_coverage_exemption_is_get_only(monkeypatch):
    """T-260-05: the /api/config exemption does not cover a POST on the path."""
    app = _app(monkeypatch)
    router = APIRouter()
    router.add_api_route("/config", _unauthenticated_endpoint, methods=["POST"])
    app.include_router(router, prefix="/api")
    assert violations(app) == ["POST /api/config — missing require_auth"]


def test_route_coverage_accepts_include_time_auth_dependency(monkeypatch):
    """A-01: auth passed at include time counts (include_context on 0.166)."""
    from quirk.dashboard.api.middleware.auth import require_auth

    app = _app(monkeypatch)
    router = APIRouter()
    router.add_api_route("/zz-included", _unauthenticated_endpoint, methods=["GET"])
    app.include_router(
        router, prefix="/api", dependencies=[Depends(require_auth)]
    )
    assert ("GET", "/api/zz-included") in walked_api_pairs(app)
    assert violations(app) == []


def _ws_endpoint(websocket):
    return None


def test_route_coverage_gate_fails_on_unwalked_api_websocket(monkeypatch):
    """260 WR-08: a WebSocket route under /api/ turns the gate red."""
    import tests.test_route_coverage as mod

    real = mod._app

    def app_with_ws(mp):
        app = real(mp)
        router = APIRouter()
        router.add_api_websocket_route("/zz-ws", _ws_endpoint)
        app.include_router(router, prefix="/api")
        return app

    monkeypatch.setattr(mod, "_app", app_with_ws)
    import pytest

    with pytest.raises(AssertionError, match="/api/zz-ws"):
        test_all_data_routes_have_auth_dependency(monkeypatch)
