"""Phase 250 / D-08, SC2: every non-deprecated AdvancedScanFields entry
submitted through POST /api/jobs reaches the effective scan config (job YAML ->
load_config -> apply_profile) for quick, standard and deep.  The EXPECT table is
checked for completeness against the live model at run time, so a new field
with no row fails ``test_expect_table_is_complete``.

safe_mode is deliberately not exercised (dashboard jobs never pass
--safe-mode; ledger 261205-safe-mode-overrides-explicit-scan-values).
"""
from __future__ import annotations

import logging

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from quirk.config import load_config
from quirk.dashboard.api.app import create_app
from quirk.dashboard.api.deps import get_db
from quirk.dashboard.api.schemas import AdvancedScanFields
from quirk.engine.profiles import apply_profile
from tests.conftest import make_isolated_memory_engine

PROFILES = ["quick", "standard", "deep"]

DEPRECATED = {
    n for n, f in AdvancedScanFields.model_fields.items()
    if (f.description or "").startswith("Deprecated")
}


def _t(name):
    return lambda c: getattr(c.scan.timeouts, name)


def _s(name):
    return lambda c: getattr(c.scan, name)


def _enum_mode(profile):
    # differ from every profile default (quick off, standard fast, deep deep)
    return "fast" if profile == "deep" else "deep"


# field -> (value or callable(profile), accessor, expected or callable(profile))
EXPECT = {
    "ports_tls": ("8443,9443", _s("ports_tls"), [8443, 9443]),
    "tls_enum_mode": (_enum_mode, _s("tls_enum_mode"), _enum_mode),
    "include_sni": (False, _s("include_sni"), False),
    "timeout_default_seconds": (77, _t("default_seconds"), 77),
    "timeout_tls_seconds": (77, _t("tls_seconds"), 77),
    "timeout_ssh_seconds": (77, _t("ssh_seconds"), 77),
    "data_classification": ("regulated", lambda c: c.assessment.data_classification, "regulated"),
    "timeout_fingerprint_seconds": (77, _t("fingerprint_seconds"), 77),
    "timeout_jwt_seconds": (77, _t("jwt_seconds"), 77),
    "timeout_container_seconds": (77, _t("container_seconds"), 77),
    "timeout_source_seconds": (77, _t("source_seconds"), 77),
    "timeout_dnssec_seconds": (77, _t("dnssec_seconds"), 77),
    "timeout_saml_seconds": (77, _t("saml_seconds"), 77),
    "timeout_kerberos_seconds": (77, _t("kerberos_seconds"), 77),
    "timeout_vault_seconds": (77, _t("vault_seconds"), 77),
    "timeout_db_connect_seconds": (77, _t("db_connect_seconds"), 77),
    "timeout_broker_seconds": (77, _t("broker_seconds"), 77),
    "timeout_email_seconds": (77, _t("email_seconds"), 77),
    "scan_concurrency": (77, _s("concurrency"), 77),
    "fingerprint_concurrency": (77, _s("fingerprint_concurrency"), 77),
    "tls_concurrency": (77, _s("tls_concurrency"), 77),
    "ssh_concurrency": (77, _s("ssh_concurrency"), 77),
    "motion_concurrency": (77, _s("motion_concurrency"), 77),
    "tls_designated_ports": ("8443,9443", _s("tls_designated_ports"), [8443, 9443]),
}

DEPRECATED_VALUES = {
    "retry_count": 7,
    "retry_backoff_base_seconds": 2.5,
    "retry_backoff_max_seconds": 9.5,
}


class _FakeProc:
    pid = 99999
    returncode = None

    def poll(self):
        return None


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(
        "quirk.dashboard.api.routes.jobs.subprocess.Popen",
        lambda *a, **k: _FakeProc(),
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


def _post(client, profile, advanced):
    resp = client.post(
        "/api/jobs",
        json={"targets": "example.com", "profile": profile, "advanced": advanced},
        headers={"X-Quirk-Request": "1"},
    )
    assert resp.status_code == 201, resp.text
    import quirk.dashboard.api.routes.jobs as jobs_module

    return jobs_module._job_output_dir(resp.json()["job_id"]) / "config.yaml"


def _resolve(v, profile):
    return v(profile) if callable(v) else v


def test_expect_table_is_complete():
    assert DEPRECATED == set(DEPRECATED_VALUES)
    assert set(EXPECT) == set(AdvancedScanFields.model_fields) - DEPRECATED


@pytest.mark.parametrize("field", sorted(EXPECT))
@pytest.mark.parametrize("profile", PROFILES)
def test_advanced_field_reaches_effective_config(client, field, profile):
    value, accessor, expected = EXPECT[field]
    path = _post(client, profile, {field: _resolve(value, profile)})
    cfg = load_config(str(path))
    apply_profile(cfg, profile)
    assert accessor(cfg) == _resolve(expected, profile)


@pytest.mark.parametrize("field", sorted(DEPRECATED))
def test_deprecated_fields_are_accepted_and_write_nothing(client, field, caplog):
    with caplog.at_level(logging.WARNING):
        path = _post(client, "standard", {field: DEPRECATED_VALUES[field]})
    on_disk = yaml.safe_load(path.read_text())
    assert "retry" not in (on_disk.get("scan") or {})
