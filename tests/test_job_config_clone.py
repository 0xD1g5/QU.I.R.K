"""Phase 250 plan 06 (PARITY-12; D-09, D-10, A-07): Clone's server half.

Covers ``job_config_to_form`` (the Python inverse of ``build_job_config_dict``,
proven by round trip), ``GET /api/jobs/{job_id}/config`` (auth, 404s, redaction)
and ``ScanSession.job_id``. ``_job_output_dir`` is CWD-relative, so every
endpoint test runs under ``monkeypatch.chdir(tmp_path)``.
"""
from __future__ import annotations

import copy
import json
import uuid
from datetime import datetime
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from quirk.dashboard.api.app import create_app
from quirk.dashboard.api.deps import get_db
from quirk.dashboard.api.routes import jobs as jobs_mod
from quirk.dashboard.api.routes.jobs import (
    _SERVER_BLOCK_KEYS,
    build_job_config_dict,
    build_per_scan_overlays,
    job_config_to_form,
)
from quirk.dashboard.api.schemas import AdvancedScanFields, AssessmentFields
from quirk.models import Base, CryptoEndpoint, ScanJob

SECRETS = ("s3cr3t-pass", "tok-abc-999", "comm-xyz-777", "hunter2-key")


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def _config_for(
    form: dict, job_id: str = "job-1", server_settings: dict | None = None
) -> tuple[dict, ScanJob]:
    """Build the job YAML dict for ``form`` the way create_job does."""
    scan_overlay, assessment_overlay, targets_overlay = build_per_scan_overlays(
        AdvancedScanFields(**form["advanced"]) if form.get("advanced") else None,
        AssessmentFields(**form["assessment"]) if form.get("assessment") else None,
        form.get("include_ips"),
        form.get("exclude_ips"),
    )
    config = build_job_config_dict(
        Path("output/jobs") / job_id,
        form["targets"],
        "quirk.db",
        form["calibration"],
        port_scope=form["port_scope"],
        custom_ports=form.get("custom_ports"),
        connectors_overlay=form.get("connectors"),
        scan_overlay=scan_overlay,
        assessment_overlay=assessment_overlay,
        targets_overlay=targets_overlay,
        openapi_spec_path=form.get("openapi_spec_url"),
        server_settings=server_settings,
    )
    row = ScanJob(
        job_id=job_id,
        status="completed",
        target=form["targets"],
        profile=form["profile"],
        calibration=form["calibration"],
        enable_nmap=form["enable_nmap"],
        started_at=datetime(2026, 1, 1),
    )
    return config, row


def _base(**over) -> dict:
    form = {
        "targets": "example.com,10.0.0.0/24",
        "profile": "standard",
        "calibration": "balanced",
        "enable_nmap": False,
        "port_scope": "common",
    }
    form.update(over)
    return form


FULL_ADVANCED = {
    "ports_tls": "443,8443,9000-9010",
    "tls_enum_mode": "deep",
    "include_sni": False,
    "timeout_default_seconds": 11,
    "timeout_tls_seconds": 12,
    "timeout_ssh_seconds": 13,
    "timeout_fingerprint_seconds": 14,
    "timeout_jwt_seconds": 15,
    "timeout_container_seconds": 16,
    "timeout_source_seconds": 17,
    "timeout_dnssec_seconds": 18,
    "timeout_saml_seconds": 19,
    "timeout_kerberos_seconds": 20,
    "timeout_vault_seconds": 21,
    "timeout_db_connect_seconds": 22,
    "timeout_broker_seconds": 23,
    "timeout_email_seconds": 24,
    "scan_concurrency": 50,
    "fingerprint_concurrency": 51,
    "tls_concurrency": 52,
    "ssh_concurrency": 53,
    "motion_concurrency": 54,
    "tls_designated_ports": "8443,9443",
    "data_classification": "regulated",
}

ROUND_TRIP_FORMS = {
    "minimal_common": _base(),
    "top1000_nmap": _base(port_scope="top1000", enable_nmap=True, profile="deep"),
    "all_scope": _base(port_scope="all", calibration="strict", profile="quick"),
    "custom_ranges": _base(port_scope="custom", custom_ports="443,8000-8010"),
    "connectors_with_details": _base(
        connectors={
            "enable_kerberos": True,
            "kerberos_probe_principal": "krbtgt/EXAMPLE.COM",
            "kerberos_targets": ["kdc.example.com"],
            "enable_codesign": True,
            "codesign_targets": ["ca.example.com"],
            "codesign_search_base": "OU=Code,DC=example,DC=com",
            "codesign_timeout": 20,
            "enable_jwt": True,
            "jwt_targets": ["https://api.example.com"],
            "vault_tls_verify": False,
        }
    ),
    "custom_with_explicit_email": _base(
        port_scope="custom",
        custom_ports="443",
        connectors={"enable_email": True},
    ),
    "advanced_everything": _base(advanced=FULL_ADVANCED),
    "common_with_advanced_ports": _base(advanced={"ports_tls": "443,8443"}),
    "include_exclude": _base(
        include_ips=["192.0.2.10", "host.example.com"],
        exclude_ips=["10.0.0.5", "10.0.0.0/30"],
    ),
    "assessment_crown_jewels": _base(
        assessment={
            "name": "Q3 review",
            "report_owner": "Security Team",
            "timezone": "Europe/London",
            "crown_jewels": ["payments.example.com", "db.example.com"],
        }
    ),
    "openapi_url": _base(openapi_spec_url="https://api.example.com/openapi.json"),
}


# --------------------------------------------------------------------------
# Task 1: the inverse
# --------------------------------------------------------------------------

@pytest.mark.parametrize("name", sorted(ROUND_TRIP_FORMS))
def test_round_trip(name: str) -> None:
    form = ROUND_TRIP_FORMS[name]
    config, row = _config_for(form)
    got, notices = job_config_to_form(config, row)
    assert got == form
    assert notices == {"credentials_omitted": False, "uploaded_spec_omitted": False}


def test_round_trip_combined_everything() -> None:
    form = _base(
        port_scope="custom",
        custom_ports="22,443,8000-8010",
        enable_nmap=True,
        connectors={"enable_kerberos": True, "kerberos_targets": ["kdc.example.com"]},
        advanced={"tls_enum_mode": "deep", "scan_concurrency": 7},
        include_ips=["192.0.2.1"],
        exclude_ips=["10.0.0.9"],
        assessment={"crown_jewels": ["a.example.com"]},
        openapi_spec_url="http://api.example.com/spec.yaml",
    )
    config, row = _config_for(form)
    assert job_config_to_form(config, row)[0] == form


def test_inverse_pre_249_custom_job_maps_to_custom_scope() -> None:
    config, row = _config_for(_base(port_scope="custom", custom_ports="443,8000-8010"))
    del config["scan"]["nmap_port_scope"]  # a pre-249 job never wrote the marker
    form, _ = job_config_to_form(config, row)
    assert form["port_scope"] == "custom"
    assert form["custom_ports"] == "443,8000-8010"
    assert "advanced" not in form
    assert "connectors" not in form  # the suppression is not an operator toggle


def test_inverse_common_scope_with_advanced_ports_keeps_common() -> None:
    config, row = _config_for(_base(advanced={"ports_tls": "443,8443"}))
    form, _ = job_config_to_form(config, row)
    assert form["port_scope"] == "common"
    assert form["advanced"] == {"ports_tls": "443,8443"}


def test_inverse_old_connectors_enable_nmap_maps_to_top_level() -> None:
    config, row = _config_for(_base(enable_nmap=False))
    config["connectors"] = {"enable_nmap": True}
    form, _ = job_config_to_form(config, row)
    assert form["enable_nmap"] is True
    assert "connectors" not in form


def test_inverse_default_values_read_as_unset() -> None:
    config, row = _config_for(_base())
    form, _ = job_config_to_form(config, row)
    assert "advanced" not in form and "assessment" not in form
    assert "include_ips" not in form and "exclude_ips" not in form


def test_credentials_omitted_and_no_secret_in_form() -> None:
    config, row = _config_for(_base(connectors={"enable_broker": True}))
    config["broker_credentials"] = {
        "default": {"user": "svc-broker", "pass_env": "QUIRK_JOB_BROKER_DEFAULT"}
    }
    config["connectors"]["snmp_v3_credentials"] = {
        "default": {"username": "usm", "auth_key_env": "QUIRK_JOB_SNMPV3_DEFAULT_AUTH"}
    }
    config["connectors"]["adcs_password"] = SECRETS[0]
    config["connectors"]["vault_token"] = SECRETS[1]
    config["connectors"]["snmp_community"] = SECRETS[2]
    form, notices = job_config_to_form(config, row)
    assert notices["credentials_omitted"] is True
    blob = json.dumps(form)
    for secret in SECRETS:
        assert secret not in blob
    assert "pass_env" not in blob and "broker_credentials" not in blob
    assert form["connectors"] == {"enable_broker": True}


def test_credentials_omitted_false_without_credentials() -> None:
    config, row = _config_for(_base(connectors={"enable_jwt": True}))
    assert job_config_to_form(config, row)[1]["credentials_omitted"] is False


def test_redacted_markers_read_as_unset() -> None:
    config, row = _config_for(_base(connectors={"enable_jwt": True}))
    config["connectors"]["aws_region"] = "•••• (not set)"
    config["connectors"]["vault_addr"] = "•••• (set)"
    form, _ = job_config_to_form(config, row)
    assert form["connectors"] == {"enable_jwt": True}


def test_url_userinfo_scrubbed_from_form() -> None:
    config, row = _config_for(_base(connectors={"enable_jwt": True}))
    config["connectors"]["jwt_targets"] = ["https://admin:hunter2-key@api.example.com"]
    form, _ = job_config_to_form(config, row)
    assert "hunter2-key" not in json.dumps(form)


def test_url_userinfo_dropped_from_form_and_notice_set() -> None:
    """WR-05: the form is resubmitted as-is, so it must not carry a masked
    ``••••@`` userinfo (which would run as username '••••'). The userinfo is
    dropped entirely and the credentials notice is raised."""
    from quirk.dashboard.api.schemas import validate_connectors_overlay

    config, row = _config_for(_base(connectors={"enable_jwt": True, "enable_vault": True}))
    config["connectors"]["jwt_targets"] = [
        "https://admin:hunter2-key@api.example.com/jwks",
        "https://plain.example.com/jwks",
    ]
    config["connectors"]["vault_addr"] = "https://u:p@vault.example.com:8200"
    form, notices = job_config_to_form(config, row)
    assert notices["credentials_omitted"] is True
    assert form["connectors"]["jwt_targets"] == [
        "https://api.example.com/jwks",
        "https://plain.example.com/jwks",
    ]
    assert form["connectors"]["vault_addr"] == "https://vault.example.com:8200"
    blob = json.dumps(form, ensure_ascii=False)
    assert "••••" not in blob and "@" not in blob
    # Resubmit the cloned form: the job YAML carries no userinfo at all.
    resubmitted = validate_connectors_overlay(form["connectors"])
    config2, _ = _config_for(_base(connectors=resubmitted))
    dumped = yaml.safe_dump(config2["connectors"], allow_unicode=True)
    assert "@" not in dumped and "••••" not in dumped
    assert config2["connectors"]["jwt_targets"][0] == "https://api.example.com/jwks"


def test_openapi_uploaded_spec_is_omitted() -> None:
    config, row = _config_for(_base())
    config["scan"]["openapi_spec_path"] = "/srv/quirk/output/jobs/job-1/openapi-spec.json"
    form, notices = job_config_to_form(config, row)
    assert notices["uploaded_spec_omitted"] is True
    assert "openapi_spec_url" not in form
    assert "openapi-spec" not in json.dumps(form)


def test_openapi_url_returned_in_form() -> None:
    config, row = _config_for(_base(openapi_spec_url="https://api.example.com/o.json"))
    form, notices = job_config_to_form(config, row)
    assert form["openapi_spec_url"] == "https://api.example.com/o.json"
    assert notices["uploaded_spec_omitted"] is False


def _with_server_block(config: dict) -> dict:
    cfg = copy.deepcopy(config)
    cfg["remediation_aliases"] = {"old.example.com": "new.example.com"}
    cfg["notifications"] = {"slack_webhook_env": "SLACK_URL"}
    cfg["security"].update(
        {
            "allow_internal_targets": True,
            "trusted_targets": ["10.0.0.0/8"],
            "allow_cleartext_broker_probe": True,
            "allow_insecure_jwks": True,
        }
    )
    cfg["scan"]["hardware_history_retention_days"] = 90
    cfg["scan"]["hardware_drift_event_retention_days"] = 400
    return cfg


@pytest.mark.parametrize("name", sorted(ROUND_TRIP_FORMS))
def test_server_block_keys_never_mapped(name: str) -> None:
    form_in = ROUND_TRIP_FORMS[name]
    config, row = _config_for(form_in)
    without, _ = job_config_to_form(config, row)
    with_block, _ = job_config_to_form(_with_server_block(config), row)
    assert with_block == without
    blob = json.dumps(with_block)
    for key in (
        "remediation_aliases", "notifications", "allow_internal_targets",
        "trusted_targets", "allow_cleartext_broker_probe", "allow_insecure_jwks",
        "hardware_history_retention_days", "hardware_drift_event_retention_days",
    ):
        assert key not in blob


ADMIN_BLOCK = {
    "remediation_aliases": {"old.corp": "new.corp"},
    "notifications": {"slack": {"slack_webhook_env": "QUIRK_NOTIFY_SLACK_URL"}},
    "security": {"allow_cleartext_broker_probe": True, "allow_insecure_jwks": True},
    "scan": {
        "hardware_history_retention_days": 90,
        "hardware_drift_event_retention_days": 400,
    },
}


@pytest.mark.parametrize("name", sorted(ROUND_TRIP_FORMS))
def test_clone_round_trip_with_admin_block(name: str) -> None:
    """W1 (250-08): a job YAML written WITH the admin server block still
    inverts to exactly the per-scan form that produced it."""
    form = ROUND_TRIP_FORMS[name]
    config, row = _config_for(form, server_settings=ADMIN_BLOCK)
    assert config["remediation_aliases"] == {"old.corp": "new.corp"}
    got, notices = job_config_to_form(config, row)
    assert got == form
    assert notices == {"credentials_omitted": False, "uploaded_spec_omitted": False}
    blob = json.dumps(got)
    for key in (
        "remediation_aliases", "notifications", "allow_cleartext_broker_probe",
        "allow_insecure_jwks", "hardware_history_retention_days",
        "hardware_drift_event_retention_days",
    ):
        assert key not in blob


def test_server_block_registry_names_every_admin_owned_key() -> None:
    assert {
        "remediation_aliases", "notifications",
        "security.allow_internal_targets", "security.trusted_targets",
        "security.allow_cleartext_broker_probe", "security.allow_insecure_jwks",
        "security.require_current_sensor_push",
        "scan.hardware_history_retention_days",
        "scan.hardware_drift_event_retention_days",
    } <= set(_SERVER_BLOCK_KEYS)


# --------------------------------------------------------------------------
# Task 2: endpoint + ScanSession.job_id
# --------------------------------------------------------------------------

@pytest.fixture
def harness(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)
    name = f"test_jcc250_{uuid.uuid4().hex}"
    engine = create_engine(
        f"sqlite:///file:{name}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    maker = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _override():
        s = maker()
        try:
            yield s
        finally:
            s.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override
    seed = maker()
    yield TestClient(app, raise_server_exceptions=False), seed, tmp_path
    seed.close()


def _seed_job(seed, form: dict, extra=None, job_id="job-abc") -> str:
    config, row = _config_for(form, job_id)
    if extra:
        extra(config)
    seed.add(row)
    seed.commit()
    d = Path("output/jobs") / job_id
    d.mkdir(parents=True, exist_ok=True)
    (d / "config.yaml").write_text(yaml.dump(config))
    return job_id


def test_config_endpoint_requires_auth(harness, monkeypatch) -> None:
    client, seed, _ = harness
    job_id = _seed_job(seed, _base())
    monkeypatch.setenv("QUIRK_API_TOKEN", "tok-test-1")
    assert client.get(f"/api/jobs/{job_id}/config").status_code == 401
    ok = client.get(f"/api/jobs/{job_id}/config", headers={"X-API-Key": "tok-test-1"})
    assert ok.status_code == 200, ok.text


def test_config_endpoint_unknown_id_is_404(harness) -> None:
    client, _seed, _ = harness
    assert client.get("/api/jobs/nope/config").status_code == 404
    # a traversal-shaped id never reaches the job route (SPA fallback or 404),
    # and is never answered with a config body
    traversal = client.get("/api/jobs/..%2F..%2Fetc/config")
    assert "form" not in traversal.text or traversal.status_code == 404
    assert "notices" not in traversal.text


def test_config_endpoint_missing_yaml_is_404(harness) -> None:
    client, seed, _ = harness
    job_id = _seed_job(seed, _base())
    (Path("output/jobs") / job_id / "config.yaml").unlink()
    resp = client.get(f"/api/jobs/{job_id}/config")
    assert resp.status_code == 404
    assert "output/jobs" not in resp.text


def test_config_endpoint_returns_config_form_notices(harness) -> None:
    client, seed, _ = harness
    form_in = ROUND_TRIP_FORMS["advanced_everything"]
    job_id = _seed_job(seed, form_in)
    body = client.get(f"/api/jobs/{job_id}/config").json()
    assert set(body) == {"config", "form", "notices"}
    assert body["form"] == form_in
    assert body["notices"] == {"credentials_omitted": False, "uploaded_spec_omitted": False}
    assert body["config"]["scan"]["ports_tls"]


def test_config_endpoint_with_admin_block_returns_same_form(harness) -> None:
    """W1 (250-08): endpoint form for a job carrying the admin block."""
    client, seed, _ = harness
    form_in = ROUND_TRIP_FORMS["advanced_everything"]
    config, row = _config_for(form_in, "job-adm", server_settings=ADMIN_BLOCK)
    seed.add(row)
    seed.commit()
    d = Path("output/jobs") / "job-adm"
    d.mkdir(parents=True, exist_ok=True)
    (d / "config.yaml").write_text(yaml.dump(config))
    body = client.get("/api/jobs/job-adm/config").json()
    assert body["form"] == form_in
    assert "hardware_history_retention_days" not in json.dumps(body["form"])


def test_config_endpoint_never_returns_credential_values(harness) -> None:
    client, seed, _ = harness

    def plant(config: dict) -> None:
        config["connectors"] = {
            **config.get("connectors", {}),
            "enable_broker": True,
            "adcs_password": SECRETS[0],
            "vault_token": SECRETS[1],
            "snmp_community": SECRETS[2],
            "jwt_targets": [f"https://admin:{SECRETS[3]}@api.example.com"],
        }
        config["broker_credentials"] = {
            "default": {"user": "svc", "pass_env": "QUIRK_JOB_BROKER_DEFAULT"},
            "h1": {"user": "svc", "password": SECRETS[0]},
        }
        config["security"]["api_token"] = SECRETS[1]
        config["scan"]["openapi_spec_path"] = "/x/output/jobs/job-abc/openapi-spec.json"

    job_id = _seed_job(seed, _base(), extra=plant)
    resp = client.get(f"/api/jobs/{job_id}/config")
    assert resp.status_code == 200
    for secret in SECRETS:
        assert secret not in resp.text
    assert "openapi-spec.json" not in json.dumps(resp.json()["form"])
    notices = resp.json()["notices"]
    assert notices["credentials_omitted"] is True
    assert notices["uploaded_spec_omitted"] is True


def test_scan_session_carries_job_id(harness) -> None:
    client, seed, _ = harness
    ts = datetime(2026, 3, 1, 10, 0, 0)
    seed.add(CryptoEndpoint(host="a.example", port=443, protocol="tls",
                            scanned_at=ts, scan_run_id=ts.isoformat()))
    seed.add(CryptoEndpoint(host="b.example", port=443, protocol="tls",
                            scanned_at=datetime(2026, 3, 2, 10, 0, 0), scan_run_id=None))
    seed.add(ScanJob(job_id="job-linked", status="completed", target="a.example",
                     profile="quick", calibration="strict", enable_nmap=False,
                     started_at=ts, scan_run_id=ts.isoformat()))
    seed.commit()
    sessions = client.get("/api/scans").json()
    by_target = {s["target"]: s for s in sessions}
    assert by_target["a.example"]["job_id"] == "job-linked"
    assert by_target["b.example"]["job_id"] is None
    assert by_target["b.example"]["profile"] is None


def test_job_config_to_form_is_exposed_next_to_builder() -> None:
    assert jobs_mod.job_config_to_form is job_config_to_form
