"""Phase 251-04 (D-13, D-14, A-01): GET /api/doctor behind require_auth.

Auth matrix first, then shape, ordering, config-path, no self-HEAD, timeout and
CLI/API parity. Every environment-dependent check is stubbed; no real DNS.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime
from unittest import mock

import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient

import quirk.cli.doctor_cmd as dc
from quirk.dashboard.api.app import create_app
from quirk.dashboard.api.middleware.auth import require_auth

TOKEN = "tok-251-04-test"
HK = {"X-API-Key": TOKEN}
_OK = "[green][✓][/green]"

EXPECTED_NAMES = [
    "Python environment",
    "Binary: nmap",
    "Binary: syft",
    "Binary: semgrep",
    "Compliance freshness",
    "QRAMM module",
    "Database (quirk.db)",
    "Configuration",
    "Network connectivity",
    "Dashboard process",
]


@pytest.fixture
def stubs(monkeypatch, tmp_path):
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text("scan:\n  profile: standard\n")
    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(cfg))
    monkeypatch.setenv("QUIRK_API_TOKEN", TOKEN)
    monkeypatch.chdir(tmp_path)
    calls = {"config": [], "connectors": []}

    def _cfg(path):
        calls["config"].append(path)
        return (False, None, f"{_OK} stub parses cleanly")

    def _conn(path):
        calls["connectors"].append(path)
        return {}

    monkeypatch.setattr(dc, "_check_python_version", lambda: (True, f"{_OK} Python X.Y"))
    monkeypatch.setattr(dc, "_check_binary", lambda n, c=None: (True, f"{_OK} /stub/{n}"))
    monkeypatch.setattr(dc, "_check_compliance_freshness", lambda: (True, f"{_OK} fresh"))
    monkeypatch.setattr(dc, "_check_qramm_present", lambda: (True, f"{_OK} QRAMM"))
    monkeypatch.setattr(dc, "_check_db", lambda: {"ok": True, "detail": "DB reachable", "remediation": ""})
    monkeypatch.setattr(dc, "_check_config", _cfg)
    monkeypatch.setattr(dc, "_load_connectors", _conn)
    monkeypatch.setattr(
        dc, "_check_network",
        lambda: {"ok": True, "detail": "DNS lookup succeeded", "remediation": ""},
    )
    return calls


@pytest.fixture
def client(stubs):
    return TestClient(create_app(), raise_server_exceptions=False)


# ---------------------------------------------------------------- auth matrix

def test_auth_no_token_configured_is_open(client, monkeypatch):
    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)
    assert client.get("/api/doctor").status_code == 200


def test_auth_token_configured_matrix(client):
    assert client.get("/api/doctor").status_code == 401
    assert client.get("/api/doctor", headers={"X-API-Key": "nope"}).status_code == 401
    assert client.get("/api/doctor", headers=HK).status_code == 200


def test_router_carries_require_auth_dependency():
    from quirk.dashboard.api.routes import doctor

    deps = [d.dependency for d in doctor.router.dependencies]
    assert require_auth in deps


def test_auth_matrix_detects_missing_dependency(stubs):
    """Mutation leg: the same handler on a router WITHOUT require_auth is open,
    so the 401 assertion above can only pass because of the dependency."""
    from quirk.dashboard.api.routes import doctor

    app = FastAPI()
    bare = APIRouter()
    bare.add_api_route("/doctor", doctor.get_doctor, methods=["GET"])
    app.include_router(bare, prefix="/api")
    assert TestClient(app).get("/api/doctor").status_code == 200  # no 401 -> gate would fail


# ---------------------------------------------------------------- shape

def test_shape_and_order(client):
    r = client.get("/api/doctor", headers=HK)
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"checks", "checked_at"}
    assert [c["name"] for c in body["checks"]] == EXPECTED_NAMES
    for c in body["checks"]:
        assert set(c) == {"name", "status", "detail", "remediation", "informational"}
        assert c["status"] in {"ok", "warn", "fail", "n-a"}
        assert "[green" not in c["detail"] and "[/" not in c["detail"]
        assert "✓" not in c["detail"]
    assert "markup" not in r.text and "counts_as_failure" not in r.text
    ts = body["checked_at"]
    assert ts.endswith("Z") or ts.endswith("+00:00")
    parsed = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    assert parsed.utcoffset().total_seconds() == 0
    dash = body["checks"][-1]
    assert dash["status"] == "n-a"


def test_no_self_head(client):
    with mock.patch("quirk.cli.doctor_cmd.urlopen") as uo:
        r = client.get("/api/doctor", headers=HK)
    assert r.status_code == 200
    uo.assert_not_called()


# ---------------------------------------------------------------- config path

def test_server_config_path_is_used(client, stubs, tmp_path):
    client.get("/api/doctor", headers=HK)
    expected = str(tmp_path / "cfg.yaml")
    assert stubs["config"] == [expected]
    assert stubs["connectors"] == [expected]


def test_default_config_path_when_env_unset(client, stubs, monkeypatch):
    monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
    client.get("/api/doctor", headers=HK)
    assert stubs["config"] == ["./config.yaml"]


# ---------------------------------------------------------------- timeout

def test_slow_resolver_is_bounded(client, monkeypatch):
    release = threading.Event()

    def _slow():
        release.wait(30)
        return {"ok": True, "detail": "late", "remediation": ""}

    monkeypatch.setattr(dc, "_check_network", _slow)
    t0 = time.monotonic()
    try:
        r = client.get("/api/doctor", headers=HK)
    finally:
        release.set()
        t = dc._network_probe_thread  # WR-03: let the probe finish first
        if t is not None:
            t.join(5)
    assert time.monotonic() - t0 < 8
    assert r.status_code == 200
    net = next(c for c in r.json()["checks"] if c["name"] == "Network connectivity")
    assert net["status"] == "warn"


# ---------------------------------------------------------------- parity

def test_parity_with_cli_collect_checks(client, tmp_path):
    cli = [c.name for c in dc.collect_checks(str(tmp_path / "cfg.yaml"), in_server=True)]
    api = [c["name"] for c in client.get("/api/doctor", headers=HK).json()["checks"]]
    assert api == cli == EXPECTED_NAMES


# ---------------------------------------------------------------- 251 review WR-01

_REAL_BINARY = dc._check_binary


def test_wr01_bracketed_detail_is_served_as_literal_text(client, monkeypatch):
    monkeypatch.setattr(dc, "_check_binary", _REAL_BINARY)
    monkeypatch.setattr(dc.shutil, "which", lambda name: "/Users/a/[dev]/bin/nmap")
    monkeypatch.setattr(
        dc, "_check_db",
        lambda: {"ok": False, "detail": "DB at /srv/[/etc]/q.db not reachable", "remediation": ""},
    )
    monkeypatch.setattr(
        dc, "_check_config",
        lambda p=None: (True, None, "[red][✗] CONFIG-005 (duplicate key [/etc])[/red]"),
    )
    r = client.get("/api/doctor", headers=HK)
    assert r.status_code == 200, r.text
    by = {c["name"]: c for c in r.json()["checks"]}
    assert by["Binary: nmap"]["detail"] == "/Users/a/[dev]/bin/nmap"
    assert by["Database (quirk.db)"]["detail"] == "DB at /srv/[/etc]/q.db not reachable"


# ---------------------------------------------------------------- 251 review WR-02

def test_wr02_a_raising_check_is_a_fail_row_not_a_500(client, monkeypatch):
    def _boom():
        raise KeyError("internal-key-name")

    monkeypatch.setattr(dc, "_check_compliance_freshness", _boom)
    r = client.get("/api/doctor", headers=HK)
    assert r.status_code == 200, r.text
    body = r.json()
    assert [c["name"] for c in body["checks"]] == EXPECTED_NAMES
    by = {c["name"]: c for c in body["checks"]}
    assert by["Compliance freshness"]["status"] == "fail"
    assert "internal-key-name" not in r.text and "KeyError" not in r.text
    assert by["Python environment"]["status"] == "ok"
