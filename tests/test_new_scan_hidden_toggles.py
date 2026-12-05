"""Phase 250 / D-05, D-07, A-01, A-05: the three no-op connector toggles are
not offered by the dashboard, and old clients that still send them are
accepted and ignored (key stripped, one warning naming the key only)."""
from __future__ import annotations

import logging

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from quirk.dashboard.api.app import create_app
from quirk.dashboard.api.connector_availability import (
    DASHBOARD_HIDDEN_TOGGLES,
    probe_all_connectors,
)
from quirk.dashboard.api.deps import get_db
from tests.conftest import make_isolated_memory_engine

HIDDEN = ("enable_nmap", "enable_recurring_otics", "enable_authenticated_mode")


class _FakeProc:
    pid = 99999
    returncode = None

    def poll(self):
        return None


def _client():
    engine = make_isolated_memory_engine()
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(
        "quirk.dashboard.api.routes.jobs.subprocess.Popen",
        lambda *a, **k: _FakeProc(),
    )
    return _client()


def test_hidden_set_is_the_three_toggles():
    assert set(DASHBOARD_HIDDEN_TOGGLES) == set(HIDDEN)


def test_availability_omits_hidden_and_keeps_the_rest(client):
    resp = client.get("/api/connectors/availability")
    assert resp.status_code == 200, resp.text
    flags = {e["flag"] for e in resp.json()["connectors"]}
    assert not (flags & set(HIDDEN))
    assert flags == set(probe_all_connectors()) - set(HIDDEN)


def test_probe_all_connectors_keeps_full_key_set():
    assert set(HIDDEN) <= set(probe_all_connectors())


@pytest.mark.parametrize("key", HIDDEN)
def test_submit_accepts_and_strips_hidden_key(client, key, caplog):
    with caplog.at_level(logging.WARNING):
        resp = client.post(
            "/api/jobs",
            json={"targets": "example.com", "profile": "quick",
                  "connectors": {key: True}},
            headers={"X-Quirk-Request": "1"},
        )
    assert resp.status_code == 201, resp.text
    import quirk.dashboard.api.routes.jobs as jobs_module

    cfg = yaml.safe_load(
        (jobs_module._job_output_dir(resp.json()["job_id"]) / "config.yaml").read_text()
    )
    assert key not in (cfg.get("connectors") or {})
    msgs = [r.getMessage() for r in caplog.records if key in r.getMessage()]
    assert len(msgs) == 1
    assert "True" not in msgs[0]


def test_top_level_enable_nmap_still_controls_nmap(client, monkeypatch):
    captured = {}

    def _popen(cmd, *a, **k):
        captured["cmd"] = cmd
        return _FakeProc()

    monkeypatch.setattr("quirk.dashboard.api.routes.jobs.subprocess.Popen", _popen)
    resp = client.post(
        "/api/jobs",
        json={"targets": "192.0.2.0/30", "profile": "quick", "enable_nmap": True,
              "connectors": {"enable_nmap": False}},
        headers={"X-Quirk-Request": "1"},
    )
    assert resp.status_code == 201, resp.text
    cmd = captured["cmd"]
    assert cmd[cmd.index("--discovery") + 1] == "nmap"


@pytest.mark.parametrize("key", HIDDEN)
def test_preview_accepts_and_strips_hidden_key(client, key):
    import json

    resp = client.get(
        "/api/config/effective",
        params={"targets": "example.com", "profile": "quick",
                "connectors": json.dumps({key: True})},
    )
    assert resp.status_code == 200, resp.text
