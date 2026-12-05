"""Phase 250 / SC2 (W2): every connector toggle the dashboard offers, the
top-level nmap checkbox and every port scope changes what the scan does.

The toggle set is derived at run time from GET /api/connectors/availability
(never a hand list).  For each offered toggle the test POSTs /api/jobs and
asserts the job YAML value, the load_config value, and that run_scan.py has a
reader for the flag (the same AST derivation tests/test_connector_phase_backstop.py
uses).  A toggle with no reader is a no-op and fails here: hide it instead
(DASHBOARD_HIDDEN_TOGGLES) rather than weakening this test.
"""
from __future__ import annotations

import ast
import json

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

import quirk.dashboard.api.routes.jobs as jobs_module
from quirk.config import load_config
from quirk.dashboard.api.app import create_app
from quirk.dashboard.api.connector_availability import (
    DASHBOARD_HIDDEN_TOGGLES,
    ConnectorAvailability,
    probe_all_connectors,
)
from quirk.dashboard.api.deps import get_db
from tests.conftest import make_isolated_memory_engine
from tests.test_connector_phase_backstop import (
    _RUN_SCAN_SRC,
    _closure_defs,
    _refs_in,
    derive_everything,
)


class _FakeProc:
    pid = 99999
    returncode = None

    def poll(self):
        return None


def _all_available(extra_flags=()):
    forced = {}
    for flag, entry in probe_all_connectors().items():
        forced[flag] = ConnectorAvailability(
            flag=flag, available=True, reason="", install_hint=entry.install_hint,
            category=entry.category, label=entry.label,
        )
    for flag in extra_flags:
        forced[flag] = ConnectorAvailability(
            flag=flag, available=True, reason="", install_hint="",
            category="Cloud", label=flag,
        )
    return forced


def _make_client(monkeypatch, captured=None, fake_map=None):
    def _popen(cmd, *a, **k):
        if captured is not None:
            captured["cmd"] = cmd
        return _FakeProc()

    monkeypatch.setattr("quirk.dashboard.api.routes.jobs.subprocess.Popen", _popen)
    fake = fake_map if fake_map is not None else _all_available()
    monkeypatch.setattr(
        "quirk.dashboard.api.connector_availability.probe_all_connectors", lambda: fake
    )
    Session = sessionmaker(
        bind=make_isolated_memory_engine(), autoflush=False, autocommit=False
    )

    def override():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override
    return TestClient(app, raise_server_exceptions=False)


def _offered_toggles(fake_map=None):
    """Toggle names from the availability route's own response shape."""
    fake = fake_map if fake_map is not None else _all_available()
    return sorted(f for f in fake if f not in DASHBOARD_HIDDEN_TOGGLES)


def _run_scan_readers():
    """enable_* flags run_scan.py reads off cfg.connectors (AST-derived)."""
    tree = ast.parse(_RUN_SCAN_SRC)
    conn, _ = _refs_in(tree)
    readers = {c for c in conn if c.startswith("enable_")}
    _sites, connector_sites, _ne, guards = derive_everything(_RUN_SCAN_SRC)
    defs = _closure_defs(tree)
    for site in connector_sites:
        if site.closure in defs:
            c, _ = _refs_in(defs[site.closure])
            readers |= {x for x in c if x.startswith("enable_")}
    for g in guards.values():
        if g.enable:
            readers.add(g.enable)
    return readers


def reader_problems(toggles):
    readers = _run_scan_readers()
    return [f"{t}: run_scan.py has no reader for connectors.{t}" for t in toggles if t not in readers]


def _post(client, body):
    resp = client.post("/api/jobs", json=body, headers={"X-Quirk-Request": "1"})
    assert resp.status_code == 201, resp.text
    return resp.json()["job_id"], jobs_module._job_output_dir(resp.json()["job_id"]) / "config.yaml"


def test_toggle_set_is_derived_at_run_time(monkeypatch):
    client = _make_client(monkeypatch)
    body = client.get("/api/connectors/availability").json()
    served = {e["flag"] for e in body["connectors"]}
    assert served == set(_offered_toggles())
    assert served
    assert not (served & DASHBOARD_HIDDEN_TOGGLES)


def test_every_offered_toggle_has_a_run_scan_reader():
    assert reader_problems(_offered_toggles()) == []


def test_mutation_planted_toggle_without_reader_is_caught():
    fake = _all_available(extra_flags=("enable_planted",))
    assert "enable_planted" in _offered_toggles(fake)
    problems = reader_problems(_offered_toggles(fake))
    assert problems and "enable_planted" in problems[0]


@pytest.mark.parametrize("toggle", _offered_toggles())
def test_offered_toggle_reaches_job_yaml_and_loaded_config(monkeypatch, toggle):
    client = _make_client(monkeypatch)
    _job_id, path = _post(client, {
        "targets": "example.com", "profile": "standard",
        "connectors": {toggle: True},
    })
    on_disk = yaml.safe_load(path.read_text())
    assert on_disk["connectors"][toggle] is True
    assert getattr(load_config(str(path)).connectors, toggle) is True


def test_offered_toggle_off_overrides_profile_default(monkeypatch):
    client = _make_client(monkeypatch)
    _job_id, path = _post(client, {
        "targets": "example.com", "profile": "standard",
        "connectors": {"enable_email": False},
    })
    assert yaml.safe_load(path.read_text())["connectors"]["enable_email"] is False


def test_codesign_toggle_reaches_run_scan_argv(monkeypatch):
    captured = {}
    client = _make_client(monkeypatch, captured)
    _post(client, {"targets": "example.com", "profile": "quick",
                   "connectors": {"enable_codesign": True}})
    assert "--inventory-code-signing" in captured["cmd"]


def _discovery(cmd):
    return cmd[cmd.index("--discovery") + 1] if "--discovery" in cmd else None


def test_nmap_checkbox_on_adds_discovery_nmap(monkeypatch):
    captured = {}
    client = _make_client(monkeypatch, captured)
    _post(client, {"targets": "192.0.2.0/30", "profile": "quick", "enable_nmap": True,
                   "port_scope": "common"})
    assert _discovery(captured["cmd"]) == "nmap"


def test_nmap_checkbox_off_with_common_scope_has_no_discovery_flag(monkeypatch):
    captured = {}
    client = _make_client(monkeypatch, captured)
    _post(client, {"targets": "192.0.2.0/30", "profile": "quick", "enable_nmap": False,
                   "port_scope": "common"})
    assert _discovery(captured["cmd"]) is None


@pytest.mark.parametrize("scope,force_nmap", [
    ("common", False), ("top1000", True), ("all", True), ("custom", False),
])
def test_port_scope_reaches_job_yaml_and_argv(monkeypatch, scope, force_nmap):
    captured = {}
    client = _make_client(monkeypatch, captured)
    body = {"targets": "192.0.2.0/30", "profile": "quick", "port_scope": scope}
    if scope == "custom":
        body["custom_ports"] = "443,8443"
    _job_id, path = _post(client, body)
    scan = yaml.safe_load(path.read_text())["scan"]
    assert (_discovery(captured["cmd"]) == "nmap") is force_nmap
    if scope in ("top1000", "all"):
        assert scan["nmap_port_scope"] == scope
    elif scope == "custom":
        assert scan["nmap_port_scope"] == "custom"
        assert scan["ports_tls"] == [443, 8443]
    else:
        assert scan.get("nmap_port_scope") in (None, "common")
