"""Phase 249 CFG-06 (D-12 / A-06): a custom port scope sends nmap exactly the
listed ports; other scopes keep today's extras."""
import ast
from pathlib import Path
from types import SimpleNamespace

from quirk.interactive import CONSULTING_TLS_PORTS
from quirk.util.optional_extra import nmap_ports_for_scope

_RUN_SCAN = Path(__file__).resolve().parents[1] / "run_scan.py"


def _cfg(ports, scope=None, modbus=False):
    return SimpleNamespace(
        scan=SimpleNamespace(ports_tls=list(ports), nmap_port_scope=scope),
        connectors=SimpleNamespace(enable_modbus=modbus),
    )


def test_custom_scope_is_exactly_the_listed_ports():
    assert nmap_ports_for_scope(_cfg([443], "custom"), True) == [443]


def test_custom_scope_adds_502_only_with_modbus():
    assert nmap_ports_for_scope(_cfg([443], "custom", modbus=True), True) == [443, 502]


def test_custom_scope_wins_over_consulting_fallback_when_nmap_absent():
    assert nmap_ports_for_scope(_cfg([443], "custom"), False) == [443]


def test_default_scope_keeps_extras():
    assert nmap_ports_for_scope(_cfg([443, 8443]), True) == [22, 80, 443, 8000, 8080, 8443]


def test_default_scope_nmap_absent_uses_consulting_list():
    got = nmap_ports_for_scope(_cfg([443]), False)
    assert got == sorted(set(CONSULTING_TLS_PORTS + [22, 80, 8080, 8000]))


def test_run_scan_wires_helper_and_has_no_inline_extras():
    src = _RUN_SCAN.read_text(encoding="utf-8")
    tree = ast.parse(src)
    calls = [
        n for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and getattr(n.func, "id", getattr(n.func, "attr", None)) == "nmap_ports_for_scope"
    ]
    assert len(calls) == 1
    assert "22, 80, 8080, 8000" not in src
    assert "set(exclude_ips)" not in src


def test_run_scan_custom_scope_passes_listed_ports_to_nmap(tmp_path, monkeypatch):
    """SC#5 at the call boundary: main() hands run_nmap_discovery exactly the
    custom port list and no --top-ports/-p- override."""
    import run_scan
    from tests.connector_coverage_harness import build_config

    cfg_path = build_config(tmp_path, {
        "targets": {"fqdns": [], "cidrs": [], "include_ips": ["127.0.0.1"]},
        "scan": {"ports_tls": [443], "nmap_port_scope": "custom"},
        "connectors": {"enable_nmap": True, "enable_modbus": False},
    })
    seen = []

    def _recorder(**kwargs):
        seen.append(kwargs)
        return []

    def _no_liveness(*a, **k):
        raise RuntimeError("liveness skipped in test")

    monkeypatch.setattr(run_scan, "run_nmap_discovery", _recorder)
    monkeypatch.setattr(run_scan, "run_nmap_liveness_check", _no_liveness)
    monkeypatch.setattr(run_scan, "is_extra_available", lambda key: True)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(run_scan.sys, "argv", [
        "run_scan.py", "--config", str(cfg_path),
        "--db-path", str(tmp_path / "quirk.db"), "--discovery", "nmap",
    ])
    run_scan.main()

    assert seen, "run_nmap_discovery was never called"
    assert seen[0]["ports"] == [443]
    assert seen[0]["port_spec_override"] is None
