"""Phase 250 / PARITY-10 -- per-scan fields that had no dashboard path.

include_ips / exclude_ips (D-01), the Report details assessment block
including crown_jewels (D-02, A-03), kerberos_probe_principal and the three
codesign_* detail keys (D-03) travel from ``POST /api/jobs`` into the job's
on-disk ``config.yaml`` and the config ``load_config`` builds from it.

pytest -q tests/test_new_scan_per_scan_fields.py
"""
from __future__ import annotations

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from quirk.config import load_config
from quirk.dashboard.api.app import create_app
from quirk.dashboard.api.connector_availability import (
    ConnectorAvailability,
    probe_all_connectors,
)
from quirk.dashboard.api.deps import get_db
from quirk.dashboard.api.routes.jobs import build_job_config_dict
from quirk.engine.profiles import apply_profile
from quirk.util.server_config import ServerSecurity
from tests.conftest import make_isolated_memory_engine


class _FakeProc:
    pid = 99999
    returncode = None

    def poll(self):
        return None


def _client():
    engine = make_isolated_memory_engine()
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def tc(monkeypatch):
    monkeypatch.setattr(
        "quirk.dashboard.api.routes.jobs.subprocess.Popen",
        lambda *a, **k: _FakeProc(),
    )
    real = probe_all_connectors()
    forced = {
        flag: ConnectorAvailability(
            flag=flag, available=True, reason="",
            install_hint=e.install_hint, category=e.category, label=e.label,
        )
        for flag, e in real.items()
    }
    monkeypatch.setattr(
        "quirk.dashboard.api.connector_availability.probe_all_connectors",
        lambda: forced,
    )
    return _client()


def _post(tc, **extra):
    body = {"targets": "example.com", "profile": "quick", **extra}
    return tc.post("/api/jobs", json=body, headers={"X-Quirk-Request": "1"})


def _job_yaml(resp):
    import quirk.dashboard.api.routes.jobs as jobs_module

    path = jobs_module._job_output_dir(resp.json()["job_id"]) / "config.yaml"
    return path, yaml.safe_load(path.read_text())


def _loaded(path, profile="quick"):
    cfg = load_config(str(path))
    return apply_profile(cfg, profile) or cfg


# ---------------------------------------------------------------- D-01


def test_include_exclude_reach_job_yaml_and_loaded_cfg(tc):
    r = _post(
        tc,
        include_ips=["10.0.5.20"],
        exclude_ips=["10.0.5.0/30", "printer.corp.example"],
    )
    assert r.status_code == 201, r.text
    path, on_disk = _job_yaml(r)
    assert on_disk["targets"]["include_ips"] == ["10.0.5.20"]
    assert on_disk["targets"]["exclude_ips"] == ["10.0.5.0/30", "printer.corp.example"]
    cfg = load_config(str(path))
    assert cfg.targets.include_ips == ["10.0.5.20"]
    assert cfg.targets.exclude_ips == ["10.0.5.0/30", "printer.corp.example"]


@pytest.mark.parametrize("bad", ["10.0.5.0/33", "not/a/net", "bad host"])
def test_bad_exclude_entry_is_422_naming_field(tc, bad):
    r = _post(tc, exclude_ips=[bad])
    assert r.status_code == 422
    assert "exclude_ips" in r.text


def test_include_cidr_is_422_pointing_at_targets(tc):
    r = _post(tc, include_ips=["10.0.0.0/24"])
    assert r.status_code == 422
    assert "include_ips" in r.text
    assert "Targets" in r.text


def test_include_outside_trusted_targets_refused_at_submit(tc, monkeypatch):
    monkeypatch.setattr(
        "quirk.util.server_config.load_server_security",
        lambda db=None: ServerSecurity(False, ["192.0.2.0/24", "example.com"], None),
    )
    r = _post(tc, include_ips=["198.51.100.7"])
    assert r.status_code == 422
    assert "trusted-targets" in r.text
    ok = _post(tc, include_ips=["192.0.2.9"])
    assert ok.status_code == 201, ok.text


# ---------------------------------------------------------------- D-02 / A-03


def test_assessment_fields_reach_job_yaml_and_cfg(tc):
    r = _post(
        tc,
        advanced={"data_classification": "regulated"},
        assessment={
            "name": "Q4 Review",
            "report_owner": "Security Team",
            "timezone": "America/New_York",
            "crown_jewels": ["db1.corp.example", "10.0.0.5"],
        },
    )
    assert r.status_code == 201, r.text
    path, on_disk = _job_yaml(r)
    a = on_disk["assessment"]
    assert a["name"] == "Q4 Review"
    assert a["report_owner"] == "Security Team"
    assert a["timezone"] == "America/New_York"
    assert a["crown_jewels"] == ["db1.corp.example", "10.0.0.5"]
    assert a["data_classification"] == "regulated"
    cfg = load_config(str(path))
    assert cfg.assessment.crown_jewels == ["db1.corp.example", "10.0.0.5"]
    assert cfg.assessment.name == "Q4 Review"


def test_no_new_fields_job_yaml_defaults_unchanged(tc):
    r = _post(tc)
    assert r.status_code == 201, r.text
    _, on_disk = _job_yaml(r)
    assert on_disk["assessment"] == {
        "name": "Dashboard Scan",
        "data_classification": "confidential",
        "report_owner": "Dashboard",
        "timezone": "UTC",
    }
    assert on_disk["targets"]["include_ips"] == []
    assert on_disk["targets"]["exclude_ips"] == []


def test_build_job_config_dict_none_overlay_byte_identical(tmp_path):
    base = build_job_config_dict(tmp_path, "example.com", "db", "balanced")
    same = build_job_config_dict(
        tmp_path, "example.com", "db", "balanced", targets_overlay=None
    )
    assert base == same


def test_blank_assessment_text_keeps_defaults(tc):
    r = _post(tc, assessment={"name": "   ", "report_owner": ""})
    assert r.status_code == 201, r.text
    _, on_disk = _job_yaml(r)
    assert on_disk["assessment"]["name"] == "Dashboard Scan"
    assert on_disk["assessment"]["report_owner"] == "Dashboard"


def test_assessment_bad_timezone_is_422(tc):
    r = _post(tc, assessment={"timezone": "Mars/Olympus"})
    assert r.status_code == 422
    assert "timezone" in r.text


def test_assessment_text_control_chars_stripped_and_capped(tc):
    r = _post(tc, assessment={"name": "Line1\nLine2\x07 end"})
    assert r.status_code == 201, r.text
    _, on_disk = _job_yaml(r)
    assert on_disk["assessment"]["name"] == "Line1Line2 end"
    too_long = _post(tc, assessment={"name": "x" * 201})
    assert too_long.status_code == 422
    assert "name" in too_long.text
    assert _post(tc, assessment={"name": "x" * 200}).status_code == 201


def test_assessment_unknown_key_is_422(tc):
    assert _post(tc, assessment={"logo_path": "/etc/passwd"}).status_code == 422


def test_crown_jewels_cap(tc):
    r = _post(tc, assessment={"crown_jewels": [f"h{i}.example" for i in range(257)]})
    assert r.status_code == 422
    assert "crown_jewels" in r.text


# ---------------------------------------------------------------- D-03


def test_kerberos_principal_reaches_job_yaml_and_cfg(tc):
    r = _post(
        tc,
        connectors={
            "enable_kerberos": True,
            "kerberos_targets": ["kdc.example.com:88"],
            "kerberos_probe_principal": "svc-probe",
        },
    )
    assert r.status_code == 201, r.text
    path, on_disk = _job_yaml(r)
    assert on_disk["connectors"]["kerberos_probe_principal"] == "svc-probe"
    assert load_config(str(path)).connectors.kerberos_probe_principal == "svc-probe"


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_kerberos_principal_is_422(tc, blank):
    r = _post(tc, connectors={"kerberos_probe_principal": blank})
    assert r.status_code == 422
    assert "kerberos_probe_principal" in r.text


def test_codesign_keys_reach_job_yaml_and_cfg(tc):
    r = _post(
        tc,
        connectors={
            "enable_codesign": True,
            "codesign_targets": ["ldap://dc.corp.example:389"],
            "codesign_search_base": "dc=corp,dc=example",
            "codesign_timeout": 30,
        },
    )
    assert r.status_code == 201, r.text
    path, on_disk = _job_yaml(r)
    c = on_disk["connectors"]
    assert c["codesign_targets"] == ["ldap://dc.corp.example:389"]
    assert c["codesign_search_base"] == "dc=corp,dc=example"
    assert c["codesign_timeout"] == 30
    cfg = load_config(str(path))
    assert cfg.connectors.codesign_timeout == 30
    assert cfg.connectors.codesign_search_base == "dc=corp,dc=example"
    assert cfg.connectors.codesign_targets == ["ldap://dc.corp.example:389"]


@pytest.mark.parametrize("bad", [0, 301, True, "30"])
def test_codesign_timeout_bounds(tc, bad):
    r = _post(tc, connectors={"codesign_timeout": bad})
    assert r.status_code == 422
    assert "codesign_timeout" in r.text


def test_codesign_targets_pass_through_trusted_target_gate(tc, monkeypatch):
    monkeypatch.setattr(
        "quirk.util.server_config.load_server_security",
        lambda db=None: ServerSecurity(False, ["example.com"], None),
    )
    r = _post(tc, connectors={"codesign_targets": ["ldap://dc.untrusted.test:389"]})
    assert r.status_code == 422
    assert "codesign_targets" in r.text
