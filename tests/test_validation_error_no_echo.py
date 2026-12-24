"""Phase 269 / D-11 (T-197-03): no 422 from the dashboard app echoes a
submitted value.  pydantic v2 puts the offending value in ``input`` (and
sometimes ``ctx``/``url``); the app-wide RequestValidationError handler keeps
only ``type``, ``loc`` and ``msg``.

pytest -q tests/test_validation_error_no_echo.py
"""
from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from quirk.dashboard.api.app import create_app
from quirk.dashboard.api.deps import get_db
from tests.conftest import make_isolated_memory_engine

SENTINEL = "SENTINEL-269-d11"
_KEYS = {"type", "loc", "msg"}


def _client() -> TestClient:
    engine = make_isolated_memory_engine()
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app, raise_server_exceptions=False)


def _assert_shape(body: dict) -> None:
    assert isinstance(body["detail"], list) and body["detail"]
    for entry in body["detail"]:
        assert set(entry.keys()) == _KEYS, entry


def test_jobs_422_never_echoes_submitted_values():
    r = _client().post(
        "/api/jobs",
        json={
            "targets": "example.com",
            "profile": "quick",
            "connectors": {"smime_timeout": SENTINEL},
            "credentials": {"adcs_password": SENTINEL, "bogus": "x"},
        },
        headers={"X-Quirk-Request": "1"},
    )
    assert r.status_code == 422, r.text
    assert SENTINEL not in r.text
    _assert_shape(r.json())


def test_handler_is_app_wide_on_storyline_router():
    r = _client().get("/api/findings/1/storyline", params={"title": "Z" * 513})
    assert r.status_code == 422, r.text
    assert "ZZZZ" not in r.text
    _assert_shape(r.json())


def test_dashboard_consumer_shape_kept():
    """scan-new.tsx reads detail[0].msg (str) and detail[0].loc (list)."""
    r = _client().post(
        "/api/jobs",
        json={"targets": "example.com", "profile": "quick", "connectors": {"bogus": 1}},
        headers={"X-Quirk-Request": "1"},
    )
    assert r.status_code == 422, r.text
    first = r.json()["detail"][0]
    assert isinstance(first["msg"], str)
    assert isinstance(first["loc"], list)


# Phase 269 review CR-01: the effective-config preview validates `advanced`
# and `assessment` itself (model_validate), so its 422 never passed through
# the app-wide handler and echoed input_value plus the pydantic URL.


def test_preview_advanced_422_never_echoes_submitted_values():
    import json as _json

    r = _client().get(
        "/api/config/effective",
        params={"advanced": _json.dumps({"ports_tls": SENTINEL * 40})},
    )
    assert r.status_code == 422, r.text
    assert SENTINEL not in r.text
    assert "input_value" not in r.text
    assert "errors.pydantic.dev" not in r.text
    _assert_shape(r.json())


def test_preview_assessment_422_never_echoes_submitted_values():
    import json as _json

    r = _client().get(
        "/api/config/effective",
        params={"assessment": _json.dumps({"crown_jewels": [{SENTINEL: 1}]})},
    )
    assert r.status_code == 422, r.text
    assert SENTINEL not in r.text
    assert "input_value" not in r.text
    assert "errors.pydantic.dev" not in r.text
    _assert_shape(r.json())
