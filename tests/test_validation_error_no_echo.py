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


# Phase 269 gap closure (DASH-14 / SC2): the route-level ValueError 422s from
# the shared parsers (parse_port_spec, parse_target_tokens) used to put the
# offending token in `detail`.  The dashboard now answers with a fixed
# sentence that names the field.  The parsers themselves are unchanged, so
# the CLI still names the bad token.

import json as _json  # noqa: E402

import pytest  # noqa: E402

PORT_SENTINEL = "SENTINELX"
_JOB_HEADERS = {"X-Quirk-Request": "1"}


@pytest.fixture
def _no_spawn(monkeypatch, tmp_path):
    """Isolate the DB and make any scan spawn fail loudly."""
    monkeypatch.setenv("QUIRK_DB_PATH", str(tmp_path / "quirk.db"))

    def _boom(*args, **kwargs):  # pragma: no cover - must never run
        raise AssertionError("a rejected request must not spawn a scan")

    monkeypatch.setattr("quirk.dashboard.api.routes.jobs.subprocess.Popen", _boom)


def _assert_fixed_422(r, field: str, sentinel: str) -> None:
    assert r.status_code == 422, r.text
    assert sentinel not in r.text
    detail = r.json()["detail"]
    assert isinstance(detail, str)
    assert field in detail


@pytest.mark.parametrize("field", ["ports_tls", "tls_designated_ports"])
def test_submit_port_spec_422_never_echoes_token(_no_spawn, field):
    r = _client().post(
        "/api/jobs",
        json={
            "targets": "example.com",
            "profile": "quick",
            "advanced": {field: PORT_SENTINEL},
        },
        headers=_JOB_HEADERS,
    )
    _assert_fixed_422(r, f"advanced.{field}", PORT_SENTINEL)


@pytest.mark.parametrize("field", ["ports_tls", "tls_designated_ports"])
@pytest.mark.parametrize("bad", ["70000", "9000-8000", "443,,80", "1-70000"])
def test_submit_port_spec_other_failures_never_echo_value(_no_spawn, field, bad):
    r = _client().post(
        "/api/jobs",
        json={
            "targets": "example.com",
            "profile": "quick",
            "advanced": {field: bad},
        },
        headers=_JOB_HEADERS,
    )
    assert r.status_code == 422, r.text
    assert bad not in r.json()["detail"]
    assert f"advanced.{field}" in r.json()["detail"]


@pytest.mark.parametrize("field", ["ports_tls", "tls_designated_ports"])
def test_preview_port_spec_422_never_echoes_token(_no_spawn, field):
    r = _client().get(
        "/api/config/effective",
        params={"advanced": _json.dumps({field: PORT_SENTINEL})},
    )
    _assert_fixed_422(r, f"advanced.{field}", PORT_SENTINEL)


@pytest.mark.parametrize(
    "targets",
    [PORT_SENTINEL + "_host!", "10.0.0.0/" + PORT_SENTINEL, "ok.example.com,bad " + PORT_SENTINEL],
)
def test_submit_targets_422_never_echoes_token(_no_spawn, targets):
    r = _client().post(
        "/api/jobs",
        json={"targets": targets, "profile": "quick"},
        headers=_JOB_HEADERS,
    )
    _assert_fixed_422(r, "targets", PORT_SENTINEL)


def test_preview_target_filters_never_echo_token(_no_spawn):
    """The preview takes no `targets` string; its target-shaped inputs are the
    include/exclude lists, which must not echo a bad entry either."""
    r = _client().get(
        "/api/config/effective",
        params={"include_ips": _json.dumps([PORT_SENTINEL + "!"])},
    )
    assert r.status_code == 422, r.text
    assert PORT_SENTINEL not in r.text


def test_custom_ports_422_never_echoes_token_on_submit_and_preview(_no_spawn):
    r = _client().post(
        "/api/jobs",
        json={
            "targets": "example.com",
            "profile": "quick",
            "port_scope": "custom",
            "custom_ports": PORT_SENTINEL,
        },
        headers=_JOB_HEADERS,
    )
    _assert_fixed_422(r, "custom_ports", PORT_SENTINEL)
    r = _client().get(
        "/api/config/effective",
        params={"port_scope": "custom", "custom_ports": PORT_SENTINEL},
    )
    _assert_fixed_422(r, "custom_ports", PORT_SENTINEL)
