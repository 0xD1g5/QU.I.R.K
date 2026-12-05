"""Phase 250 D-05: run_scan honours YAML connectors.enable_nmap.

In-process run_scan.main with run_nmap_discovery monkeypatched. An explicit
--discovery flag still wins in both directions; no flag + no YAML key is
builtin and discovery_mode is never None.
"""
import pytest

import run_scan
from tests.connector_coverage_harness import build_config


def _run(tmp_path, monkeypatch, connectors, discovery_argv):
    cfg_path = build_config(tmp_path, {
        "targets": {"fqdns": [], "cidrs": [], "include_ips": ["127.0.0.1"]},
        "scan": {"ports_tls": [443]},
        "connectors": dict(connectors, enable_modbus=False),
    })
    seen = []

    def _recorder(**kwargs):
        seen.append(kwargs)
        return []

    def _no_liveness(*a, **k):
        raise RuntimeError("liveness skipped in test")

    captured = {}
    real_scope_hash = run_scan.scope_hash

    def _spy_scope_hash(cfg, discovery, **kw):
        captured["discovery"] = discovery
        captured["enable_nmap"] = cfg.connectors.enable_nmap
        return real_scope_hash(cfg, discovery, **kw)

    monkeypatch.setattr(run_scan, "run_nmap_discovery", _recorder)
    monkeypatch.setattr(run_scan, "run_nmap_liveness_check", _no_liveness)
    monkeypatch.setattr(run_scan, "is_extra_available", lambda key: True)
    monkeypatch.setattr(run_scan, "scope_hash", _spy_scope_hash)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(run_scan.sys, "argv", [
        "run_scan.py", "--config", str(cfg_path),
        "--db-path", str(tmp_path / "quirk.db"), *discovery_argv,
    ])
    try:
        run_scan.main()
    except SystemExit:
        pass
    return seen, captured


def test_yaml_enable_nmap_true_no_flag_runs_nmap(tmp_path, monkeypatch):
    seen, cap = _run(tmp_path, monkeypatch, {"enable_nmap": True}, [])
    assert seen, "YAML enable_nmap: true must run nmap discovery"
    assert cap["discovery"] == "nmap"


def test_yaml_true_explicit_builtin_wins(tmp_path, monkeypatch):
    seen, cap = _run(tmp_path, monkeypatch, {"enable_nmap": True},
                     ["--discovery", "builtin"])
    assert not seen
    assert cap["discovery"] == "builtin"
    assert cap["enable_nmap"] is False


def test_yaml_false_explicit_nmap_wins(tmp_path, monkeypatch):
    seen, cap = _run(tmp_path, monkeypatch, {"enable_nmap": False},
                     ["--discovery", "nmap"])
    assert seen
    assert cap["discovery"] == "nmap"


def test_yaml_absent_no_flag_is_builtin_never_none(tmp_path, monkeypatch):
    seen, cap = _run(tmp_path, monkeypatch, {}, [])
    assert not seen
    assert cap["discovery"] == "builtin"
