"""Phase 250 D-06: connectors.enable_codesign from YAML runs the code-signing
phase without --inventory-code-signing; the flag folds into the config so
scope_signature sees the family enabled. (250-04 adds the argv leg.)"""
import run_scan
from tests.connector_coverage_harness import build_config


def _run(tmp_path, monkeypatch, connectors, extra_argv):
    cfg_path = build_config(tmp_path, {
        "targets": {"fqdns": [], "cidrs": [], "include_ips": ["127.0.0.1"]},
        "scan": {"ports_tls": [443]},
        "connectors": dict(connectors, enable_modbus=False),
    })
    called = []
    import quirk.scanner.codesign_scanner as cs

    def _tls(endpoints, **kw):
        called.append(True)
        return []

    monkeypatch.setattr(cs, "scan_codesign_from_tls_endpoints", _tls)
    seen_cfg = {}
    real = run_scan.scope_hash

    def _spy(cfg, d, **kw):
        seen_cfg["enable_codesign"] = cfg.connectors.enable_codesign
        return real(cfg, d, **kw)

    monkeypatch.setattr(run_scan, "scope_hash", _spy)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(run_scan.sys, "argv", [
        "run_scan.py", "--config", str(cfg_path),
        "--db-path", str(tmp_path / "quirk.db"), *extra_argv,
    ])
    try:
        run_scan.main()
    except SystemExit:
        pass
    return called, seen_cfg


def test_yaml_enable_codesign_runs_phase_without_flag(tmp_path, monkeypatch):
    called, _ = _run(tmp_path, monkeypatch, {"enable_codesign": True}, [])
    assert called


def test_flag_alone_runs_phase_and_folds_into_cfg(tmp_path, monkeypatch):
    called, seen = _run(tmp_path, monkeypatch, {}, ["--inventory-code-signing"])
    assert called
    assert seen["enable_codesign"] is True


def test_neither_skips_and_reason_names_both_controls():
    src = open(run_scan.__file__, encoding="utf-8").read()
    assert "--inventory-code-signing" in src and "connectors.enable_codesign" in src
    assert "neither --inventory-code-signing nor connectors.enable_codesign" in src


def _argv_for(monkeypatch, connectors):
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker
    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db
    from tests.conftest import make_isolated_memory_engine

    captured = {}

    class _P:
        pid = 99999
        returncode = None

        def poll(self):
            return None

    def _popen(cmd, *a, **k):
        captured["cmd"] = cmd
        return _P()

    monkeypatch.setattr("quirk.dashboard.api.routes.jobs.subprocess.Popen", _popen)
    Session = sessionmaker(bind=make_isolated_memory_engine(), autoflush=False, autocommit=False)

    def override():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override
    body = {"targets": "example.com", "profile": "quick"}
    if connectors is not None:
        body["connectors"] = connectors
    resp = TestClient(app, raise_server_exceptions=False).post(
        "/api/jobs", json=body, headers={"X-Quirk-Request": "1"})
    assert resp.status_code == 201, resp.text
    return captured["cmd"]


def test_dashboard_job_argv_carries_inventory_code_signing_when_enabled(monkeypatch):
    assert "--inventory-code-signing" in _argv_for(monkeypatch, {"enable_codesign": True})


def test_dashboard_job_argv_omits_inventory_code_signing_when_off_or_absent(monkeypatch):
    assert "--inventory-code-signing" not in _argv_for(monkeypatch, {"enable_codesign": False})
    assert "--inventory-code-signing" not in _argv_for(monkeypatch, None)
