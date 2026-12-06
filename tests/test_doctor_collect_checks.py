"""Phase 251-03 (D-13, A-01): collect_checks() is the single orchestration behind
``quirk doctor`` and ``GET /api/doctor``; run_doctor() output stays byte-identical.

EVERY ``_check_*`` is stubbed in every scenario so no host value (sys.version,
absolute paths, drive letters) can land in a golden: CI runs Python 3.11 on Linux.
"""
from __future__ import annotations

import io
import re
import sys
import threading
import time
from pathlib import Path
from unittest import mock

import pytest
from rich.console import Console

import quirk.cli.doctor_cmd as dc

_REPO = Path(__file__).resolve().parent.parent
_DOCTOR_SRC = (_REPO / "quirk" / "cli" / "doctor_cmd.py").read_text(encoding="utf-8")

_OK = "[green][✓][/green]"


def _scenario(name: str) -> dict:
    """Stub table for each of the ten checks."""
    s = {
        "python": (True, f"{_OK} Python X.Y"),
        "binary": lambda n, c=None: (True, f"{_OK} /stub/bin/{n}"),
        "compliance": (True, f"{_OK} all frameworks within freshness window"),
        "qramm": (True, f"{_OK} QRAMM module available"),
        "db": {"ok": True, "detail": "DB at stub.db reachable", "remediation": ""},
        "config": (False, None, f"{_OK} stub.yaml parses cleanly"),
        "network": {"ok": True, "detail": "DNS lookup succeeded for example.com", "remediation": ""},
        "dashboard": {"ok": True, "detail": "Dashboard reachable (HTTP 200)", "remediation": ""},
    }
    if name == "fail":
        s["compliance"] = (False, "[red][✗] stale compliance data[/red]")
        s["db"] = {
            "ok": True,
            "informational": True,
            "detail": "no database yet at stub.db — created by the first scan",
            "remediation": "",
        }
        s["binary"] = lambda n, c=None: (True, "[yellow][!] INSTALL-006 missing (informational)[/yellow]")
    elif name == "netwarn":
        s["network"] = {
            "ok": False,
            "detail": "DNS lookup failed for example.com: boom",
            "remediation": "Check this host's DNS resolver settings and network reachability.",
        }
        s["dashboard"] = {
            "ok": False,
            "detail": "Dashboard unreachable",
            "remediation": "Start the dashboard with `quirk serve` and retry.",
        }
    return s


def _patch_all(monkeypatch, name: str):
    s = _scenario(name)
    monkeypatch.setattr(dc, "_check_python_version", lambda: s["python"])
    monkeypatch.setattr(dc, "_load_connectors", lambda *a, **k: {})
    monkeypatch.setattr(dc, "_check_binary", lambda n, c=None: s["binary"](n, c))
    monkeypatch.setattr(dc, "_check_compliance_freshness", lambda: s["compliance"])
    monkeypatch.setattr(dc, "_check_qramm_present", lambda: s["qramm"])
    monkeypatch.setattr(dc, "_check_db", lambda: s["db"])
    monkeypatch.setattr(dc, "_check_config", lambda *a, **k: s["config"])
    monkeypatch.setattr(dc, "_check_network", lambda: s["network"])
    monkeypatch.setattr(dc, "_check_dashboard", lambda: s["dashboard"])


def _capture(monkeypatch, name: str):
    _patch_all(monkeypatch, name)
    buf = io.StringIO()
    monkeypatch.setattr(
        dc, "Console",
        lambda *a, **k: Console(file=buf, width=100, color_system=None, force_terminal=False),
    )
    with pytest.raises(SystemExit) as exc:
        dc.run_doctor()
    return buf.getvalue(), exc.value.code


GOLDEN: dict = {}  # filled below by the generated block

# --- GOLDEN-BEGIN --- (captured from the pre-refactor run_doctor, width 100)
GOLDEN.update({'ok': ('                       QU.I.R.K. Health Check                        \n┏━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓\n┃ Check                ┃ Status                                     ┃\n┡━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩\n│ Python environment   │ [✓] Python X.Y                             │\n│ Binary: nmap         │ [✓] /stub/bin/nmap                         │\n│ Binary: syft         │ [✓] /stub/bin/syft                         │\n│ Binary: semgrep      │ [✓] /stub/bin/semgrep                      │\n│ Compliance freshness │ [✓] all frameworks within freshness window │\n│ QRAMM module         │ [✓] QRAMM module available                 │\n│ Database (quirk.db)  │ [✓] DB at stub.db reachable                │\n│ Configuration        │ [✓] stub.yaml parses cleanly               │\n│ Network connectivity │ [✓] DNS lookup succeeded for example.com   │\n│ Dashboard process    │ [✓] Dashboard reachable (HTTP 200)         │\n└──────────────────────┴────────────────────────────────────────────┘\n', 0), 'fail': ('                                       QU.I.R.K. Health Check                                       \n┏━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓\n┃ Check                ┃ Status                                                                    ┃\n┡━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩\n│ Python environment   │ [✓] Python X.Y                                                            │\n│ Binary: nmap         │ [!] INSTALL-006 missing (informational)                                   │\n│ Binary: syft         │ [!] INSTALL-006 missing (informational)                                   │\n│ Binary: semgrep      │ [!] INSTALL-006 missing (informational)                                   │\n│ Compliance freshness │ [✗] stale compliance data                                                 │\n│ QRAMM module         │ [✓] QRAMM module available                                                │\n│ Database (quirk.db)  │ [!] no database yet at stub.db — created by the first scan                │\n│                      │ (informational)                                                           │\n│ Configuration        │ [✓] stub.yaml parses cleanly                                              │\n│ Network connectivity │ [✓] DNS lookup succeeded for example.com                                  │\n│ Dashboard process    │ [✓] Dashboard reachable (HTTP 200)                                        │\n└──────────────────────┴───────────────────────────────────────────────────────────────────────────┘\n', 1), 'netwarn': ("                                       QU.I.R.K. Health Check                                       \n┏━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓\n┃ Check                ┃ Status                                                                    ┃\n┡━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩\n│ Python environment   │ [✓] Python X.Y                                                            │\n│ Binary: nmap         │ [✓] /stub/bin/nmap                                                        │\n│ Binary: syft         │ [✓] /stub/bin/syft                                                        │\n│ Binary: semgrep      │ [✓] /stub/bin/semgrep                                                     │\n│ Compliance freshness │ [✓] all frameworks within freshness window                                │\n│ QRAMM module         │ [✓] QRAMM module available                                                │\n│ Database (quirk.db)  │ [✓] DB at stub.db reachable                                               │\n│ Configuration        │ [✓] stub.yaml parses cleanly                                              │\n│ Network connectivity │ [!] DNS lookup failed for example.com: boom — Check this host's DNS       │\n│                      │ resolver settings and network reachability. (informational)               │\n│ Dashboard process    │ [!] Dashboard unreachable — Start the dashboard with `quirk serve` and    │\n│                      │ retry. (informational)                                                    │\n└──────────────────────┴───────────────────────────────────────────────────────────────────────────┘\n", 0)})
# --- GOLDEN-END ---


@pytest.mark.parametrize("name", ["ok", "fail", "netwarn"])
def test_run_doctor_cli_output_byte_identical(monkeypatch, name):
    out, code = _capture(monkeypatch, name)
    exp_out, exp_code = GOLDEN[name]
    assert out == exp_out
    assert code == exp_code


def test_goldens_are_machine_independent():
    blob = "\n".join(o for o, _ in GOLDEN.values())
    assert sys.version.split()[0] not in blob
    assert not re.search(r"(/Users/|/Volumes/|/home/|[A-Z]:\\)", blob)
    assert str(_REPO) not in blob


_NAMES = [
    "Python environment", "Binary: nmap", "Binary: syft", "Binary: semgrep",
    "Compliance freshness", "QRAMM module", "Database (quirk.db)",
    "Configuration", "Network connectivity", "Dashboard process",
]


def test_collect_checks_rows_and_status_mapping(monkeypatch):
    _patch_all(monkeypatch, "fail")
    rows = dc.collect_checks("stub.yaml")
    assert [r.name for r in rows] == _NAMES
    by = {r.name: r for r in rows}
    assert by["Compliance freshness"].status == "fail"
    assert by["Compliance freshness"].counts_as_failure is True
    assert by["Binary: nmap"].status == "warn"
    assert by["Binary: nmap"].informational is True
    assert by["Database (quirk.db)"].status == "warn"
    assert by["Python environment"].status == "ok"
    assert by["Python environment"].counts_as_failure is False
    for r in rows:
        assert r.status in {"ok", "warn", "fail", "n-a"}
        assert "[" not in r.detail and "]" not in r.detail
        assert not r.detail.startswith(("✓", "!", "✗"))
        assert not r.detail.endswith("(informational)")
        assert r.markup


def test_in_server_skips_dashboard_probe(monkeypatch):
    _patch_all(monkeypatch, "ok")
    sentinel = mock.Mock(side_effect=AssertionError("urlopen must not be called"))
    monkeypatch.setattr(dc, "urlopen", sentinel)
    monkeypatch.setattr(dc, "_check_dashboard", dc_real_dashboard())
    rows = dc.collect_checks("stub.yaml", in_server=True)
    sentinel.assert_not_called()
    row = rows[-1]
    assert row.name == "Dashboard process"
    assert row.status == "n-a"
    assert row.detail == "You are viewing this page, so the dashboard is running."


def dc_real_dashboard():
    return _REAL_DASHBOARD


_REAL_DASHBOARD = dc._check_dashboard


def test_network_timeout_is_bounded(monkeypatch):
    _patch_all(monkeypatch, "ok")
    release = threading.Event()

    def _slow():
        release.wait(30)
        return {"ok": True, "detail": "x", "remediation": ""}

    monkeypatch.setattr(dc, "_check_network", _slow)
    monkeypatch.setattr(dc, "_NETWORK_CHECK_TIMEOUT_S", 0.5)
    t0 = time.monotonic()
    try:
        rows = dc.collect_checks("stub.yaml")
    finally:
        release.set()
        _join_probe()  # WR-03: let the probe finish before the next test
    assert time.monotonic() - t0 < 5.0
    net = {r.name: r for r in rows}["Network connectivity"]
    assert net.status == "warn"
    assert "DNS lookup timed out" in net.detail


def test_network_timeout_default_is_about_five_seconds():
    assert 3.0 <= dc._NETWORK_CHECK_TIMEOUT_S <= 6.0


def test_real_network_check_slow_resolver_returns_within_bound(monkeypatch):
    """Unstubbed _check_network with a hung gethostbyname."""
    _patch_all(monkeypatch, "ok")
    monkeypatch.setattr(dc, "_check_network", _REAL_NETWORK)
    release = threading.Event()
    monkeypatch.setattr(dc.socket, "gethostbyname", lambda h: release.wait(30))
    monkeypatch.setattr(dc, "_NETWORK_CHECK_TIMEOUT_S", 0.5)
    t0 = time.monotonic()
    try:
        rows = dc.collect_checks("stub.yaml")
    finally:
        release.set()
        _join_probe()  # WR-03: let the probe finish before the next test
    assert time.monotonic() - t0 < 5.0
    assert {r.name: r for r in rows}["Network connectivity"].detail.startswith("DNS lookup timed out")


_REAL_NETWORK = dc._check_network


def test_config_path_reaches_loader_and_check(monkeypatch):
    _patch_all(monkeypatch, "ok")
    seen = {}
    monkeypatch.setattr(dc, "_load_connectors", lambda p=None: seen.setdefault("load", p) or {})
    monkeypatch.setattr(dc, "_check_config", lambda p=None: seen.setdefault("cfg", p) and (False, None, f"{_OK} ok"))
    dc.collect_checks("custom.yaml")
    assert seen == {"load": "custom.yaml", "cfg": "custom.yaml"}


def test_glyph_prefixes_all_mapped():
    found = set(re.findall(r"\[(green|yellow|red)\]\[([^\]]+)\]", _DOCTOR_SRC))
    mapped = {("green", "✓"), ("yellow", "!"), ("red", "✗")}
    assert found <= mapped, f"unmapped glyph prefix: {found - mapped}"
    assert not hasattr(dc, "ThreadPoolExecutor")
    assert "ThreadPoolExecutor" not in _DOCTOR_SRC.replace("ThreadPoolExecutor context", "")


# ------------------------------------------------- 251 review WR-01: markup escape

_BRACKET_PATH = "/Users/a/[dev]/bin/nmap"
_BRACKET_DB = "DB at /srv/[/etc]/quirk.db reachable"


def _patch_bracketed(monkeypatch, tmp_path):
    """Real _check_binary/_check_config with bracketed values; DB detail too."""
    _patch_all(monkeypatch, "ok")
    monkeypatch.setattr(dc, "_check_binary", _REAL_BINARY)
    monkeypatch.setattr(dc, "_check_config", _REAL_CONFIG)
    monkeypatch.setattr(dc.shutil, "which", lambda name: _BRACKET_PATH)
    monkeypatch.setattr(
        dc, "_check_db", lambda: {"ok": False, "detail": _BRACKET_DB, "remediation": "fix [/x] now"}
    )
    cfg_dir = tmp_path / "[dev]"
    cfg_dir.mkdir()
    cfg = cfg_dir / "c.yaml"
    cfg.write_text('"[/etc]": 1\n"[/etc]": 2\n', encoding="utf-8")
    return str(cfg)


_REAL_BINARY = dc._check_binary
_REAL_CONFIG = dc._check_config


def test_wr01_bracketed_values_are_literal_text(monkeypatch, tmp_path):
    cfg = _patch_bracketed(monkeypatch, tmp_path)
    rows = {r.name: r for r in dc.collect_checks(cfg)}
    assert rows["Binary: nmap"].detail == _BRACKET_PATH
    assert rows["Binary: nmap"].status == "ok"
    assert rows["Database (quirk.db)"].status == "fail"
    assert rows["Database (quirk.db)"].detail == _BRACKET_DB
    conf = rows["Configuration"]
    assert conf.status == "fail"
    assert "duplicate key '[/etc]'" in conf.detail


def test_wr01_cli_renders_bracketed_values_without_raising(monkeypatch, tmp_path):
    cfg = _patch_bracketed(monkeypatch, tmp_path)
    monkeypatch.setattr(dc, "_CONFIG_DEFAULT_PATH", cfg)
    monkeypatch.setattr(dc, "collect_checks", lambda: _REAL_COLLECT(cfg))
    buf = io.StringIO()
    monkeypatch.setattr(
        dc, "Console",
        lambda *a, **k: Console(file=buf, width=400, color_system=None, force_terminal=False),
    )
    with pytest.raises(SystemExit) as exc:
        dc.run_doctor()
    out = buf.getvalue()
    assert exc.value.code == 1
    assert _BRACKET_PATH in out
    assert "/srv/[/etc]/quirk.db" in out
    assert "fix [/x] now" in out


_REAL_COLLECT = dc.collect_checks


def test_wr01_plain_never_raises_on_bad_markup():
    assert dc._plain("[red]x [/etc][/red]") == "[red]x [/etc][/red]"


# ------------------------------------------------- 251 review WR-02: per-check guard

_SECRET = "/internal/secret/path token=abc123"


@pytest.mark.parametrize("target", [
    "_check_python_version", "_check_binary", "_check_compliance_freshness",
    "_check_qramm_present", "_check_db", "_check_config", "_check_network",
    "_check_dashboard", "_load_connectors",
])
def test_wr02_a_raising_check_becomes_one_fail_row(monkeypatch, target):
    _patch_all(monkeypatch, "ok")

    def _boom(*a, **k):
        raise RuntimeError(_SECRET)

    monkeypatch.setattr(dc, target, _boom)
    rows = dc.collect_checks("stub.yaml")
    assert [r.name for r in rows] == _NAMES
    failed = [r for r in rows if r.status == "fail"]
    if target == "_load_connectors":
        assert failed == []  # binaries fall back to "no connectors"
    elif target == "_check_network":
        # Informational: the worker turns a raise into a warn row, no exc text.
        net = {r.name: r for r in rows}["Network connectivity"]
        assert net.status == "warn" and net.detail == "network check failed"
    else:
        assert failed, target
        for r in failed:
            assert r.counts_as_failure is True
            assert r.detail == dc._CHECK_RAISED_DETAIL
    for r in rows:
        assert _SECRET not in r.detail and _SECRET not in r.markup
        assert "RuntimeError" not in r.detail and "Traceback" not in r.detail
    assert sum(r.status == "ok" for r in rows) >= len(_NAMES) - 3


# ------------------------------------------------- 251 review WR-03: one probe at a time

def _join_probe():
    t = getattr(dc, "_network_probe_thread", None)
    if t is not None:
        t.join(5)


def test_wr03_hung_probe_is_not_restarted(monkeypatch):
    _patch_all(monkeypatch, "ok")
    _join_probe()
    release = threading.Event()
    starts = []

    def _hung():
        starts.append(1)
        release.wait(30)
        return {"ok": True, "detail": "late", "remediation": ""}

    monkeypatch.setattr(dc, "_check_network", _hung)
    monkeypatch.setattr(dc, "_NETWORK_CHECK_TIMEOUT_S", 0.3)
    before = threading.active_count()
    try:
        t0 = time.monotonic()
        for _ in range(4):
            rows = dc.collect_checks("stub.yaml")
        elapsed = time.monotonic() - t0
        net = {r.name: r for r in rows}["Network connectivity"]
        assert len(starts) == 1, starts
        assert threading.active_count() <= before + 1
        assert net.status == "warn"
        assert net.detail.startswith("DNS lookup timed out")
        assert "still pending" in net.detail
        assert elapsed < 0.3 + 2.0  # only the first call waits the full bound
    finally:
        release.set()
        _join_probe()
    # Once the hung probe finishes, the next run probes again.
    monkeypatch.setattr(dc, "_check_network", lambda: starts.append(2) or {
        "ok": True, "detail": "DNS lookup succeeded for example.com", "remediation": ""})
    rows = dc.collect_checks("stub.yaml")
    assert starts[-1] == 2
    assert {r.name: r for r in rows}["Network connectivity"].status == "ok"
