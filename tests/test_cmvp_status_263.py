"""263-03 (CMVP-08, D-17): `quirk compliance cmvp status` counts Active and
Historical certificates separately instead of reporting a bare total.

The loader tests for the new `status` / `sunset_date` fields are added by 263-04.
"""
from __future__ import annotations

import json
import types

import pytest

import quirk.compliance.cmvp as cmvp
from quirk.cli import cmvp_cmd


def _module(cert: str, status: str) -> dict:
    return {
        "certificate_number": cert,
        "vendor": "V",
        "name": "N",
        "module_version": "",
        "fips_level": "140-3",
        "overall_level": "1",
        "status": status,
        "sunset_date": "2029-01-01" if status == "Active" else None,
        "algorithms": ["AES"],
    }


@pytest.fixture
def cache_file(tmp_path, monkeypatch):
    path = tmp_path / "cmvp_cache.json"
    data = {
        "schema_version": "1.1",
        "last_verified": "2026-12-21",
        "source_url": "https://example.invalid/cmvp",
        "modules": [
            _module("1", "Active"),
            _module("2", "Active"),
            _module("3", "Historical"),
            _module("4", "Revoked"),
        ],
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(cmvp, "_CACHE_PATH", path)
    monkeypatch.setattr(cmvp, "_CACHE", None)
    monkeypatch.setenv("QUIRK_CI_STALENESS_OVERRIDE_DATE", "2026-12-22")
    yield path
    monkeypatch.setattr(cmvp, "_CACHE", None)


def _run(capsys, fmt: str) -> tuple[int, str]:
    with pytest.raises(SystemExit) as exc:
        cmvp_cmd._run_status(types.SimpleNamespace(format=fmt))
    return exc.value.code, capsys.readouterr().out


def test_json_counts_active_and_historical(cache_file, capsys):
    code, out = _run(capsys, "json")
    payload = json.loads(out)
    assert payload["module_count"] == 4
    assert payload["active_module_count"] == 2
    assert payload["historical_module_count"] == 1
    assert payload["status"] in {"FRESH", "STALE"}
    assert code == 0 and payload["status"] == "FRESH"


def test_text_header_shows_active_and_historical_not_bare_modules(cache_file, capsys):
    code, out = _run(capsys, "text")
    header = out.splitlines()[0]
    assert "Active" in header and "Historical" in header
    assert "Modules" not in header
    row = out.splitlines()[2].split()
    assert row[1:3] == ["2", "1"]
    assert code == 0


def test_stale_exit_code_unchanged(cache_file, monkeypatch, capsys):
    monkeypatch.setenv("QUIRK_CI_STALENESS_OVERRIDE_DATE", "2027-12-21")
    code, out = _run(capsys, "json")
    assert code == 1
    assert json.loads(out)["status"] == "STALE"


def test_module_without_status_counts_as_neither(cache_file, monkeypatch, capsys):
    data = json.loads(cache_file.read_text(encoding="utf-8"))
    data["modules"].append({k: v for k, v in _module("5", "Active").items() if k != "status"})
    # Phase 263 D-14: the loader now rejects a status-less module, so inject the
    # parsed cache directly (bypassing the loader) to keep proving the counters
    # treat a missing status as neither Active nor Historical.
    monkeypatch.setattr(cmvp, "_CACHE", data)
    _, out = _run(capsys, "json")
    payload = json.loads(out)
    assert payload["module_count"] == 5
    assert payload["active_module_count"] == 2
    assert payload["historical_module_count"] == 1


# ---------------------------------------------------------------------------
# 263-04 Task 1 (D-14): loader validation without assert, sunset gate helper
# ---------------------------------------------------------------------------

import datetime  # noqa: E402


def _write_cache(path, modules):
    path.write_text(json.dumps({
        "schema_version": "1.1",
        "last_verified": "2026-12-21",
        "source_url": "https://example.invalid/cmvp",
        "modules": modules,
    }), encoding="utf-8")


@pytest.fixture
def tmp_cache(tmp_path, monkeypatch):
    path = tmp_path / "cmvp_cache.json"
    monkeypatch.setattr(cmvp, "_CACHE_PATH", path)
    monkeypatch.setattr(cmvp, "_CACHE", None)
    yield path
    monkeypatch.setattr(cmvp, "_CACHE", None)


def test_loader_rejects_missing_status(tmp_cache):
    m = _module("777", "Active")
    del m["status"]
    _write_cache(tmp_cache, [m])
    with pytest.raises(cmvp.CMVPCacheSchemaError, match="777"):
        cmvp._load_cache(force_reload=True)


def test_loader_rejects_unknown_status(tmp_cache):
    _write_cache(tmp_cache, [_module("778", "Expired")])
    with pytest.raises(cmvp.CMVPCacheSchemaError, match="778"):
        cmvp._load_cache(force_reload=True)


def test_loader_rejects_non_iso_sunset(tmp_cache):
    m = _module("779", "Active")
    m["sunset_date"] = "11/17/2029"
    _write_cache(tmp_cache, [m])
    with pytest.raises(cmvp.CMVPCacheSchemaError, match="779"):
        cmvp._load_cache(force_reload=True)


def test_loader_rejects_non_active_with_sunset(tmp_cache):
    m = _module("780", "Historical")
    m["sunset_date"] = "2029-01-01"
    _write_cache(tmp_cache, [m])
    with pytest.raises(cmvp.CMVPCacheSchemaError, match="780"):
        cmvp._load_cache(force_reload=True)


def test_loader_rejects_missing_sunset_key(tmp_cache):
    m = _module("781", "Historical")
    del m["sunset_date"]
    _write_cache(tmp_cache, [m])
    with pytest.raises(cmvp.CMVPCacheSchemaError):
        cmvp._load_cache(force_reload=True)


def test_loader_error_is_not_assertion_error():
    assert not issubclass(cmvp.CMVPCacheSchemaError, AssertionError)
    assert issubclass(cmvp.CMVPCacheSchemaError, ValueError)


def test_coverage_returns_empty_and_warns_on_invalid_cache(tmp_cache, caplog):
    m = _module("782", "Expired")
    _write_cache(tmp_cache, [m])
    with caplog.at_level("WARNING"):
        assert cmvp.coverage_for_algorithm("AES-256-GCM") == []
    assert "CMVP cache unavailable" in caplog.text


def test_real_cache_loads_cleanly():
    cmvp._CACHE = None
    assert cmvp._load_cache(force_reload=True)["modules"]
    cmvp._CACHE = None


def test_lapsed_active_certificates(tmp_cache):
    a = _module("1", "Active")
    a["sunset_date"] = "2027-01-01"
    b = _module("2", "Active")
    b["sunset_date"] = "2029-01-01"
    h = _module("3", "Historical")
    _write_cache(tmp_cache, [a, b, h])
    assert cmvp.lapsed_active_certificates(datetime.date(2026, 12, 31)) == []
    assert cmvp.lapsed_active_certificates(datetime.date(2027, 1, 2)) == ["1"]
    # sunset day itself is not lapsed (strictly before)
    assert cmvp.lapsed_active_certificates(datetime.date(2027, 1, 1)) == []


def test_status_reports_lapsed_active_as_stale(cache_file, monkeypatch, capsys):
    """263 review WR-04: an Active certificate whose sunset has passed is not
    counted as Active, is named in the JSON, and makes the verdict STALE (exit 1)
    even when the cache itself is inside its age threshold."""
    monkeypatch.setenv("QUIRK_CI_STALENESS_OVERRIDE_DATE", "2029-01-02")
    data = json.loads(cache_file.read_text(encoding="utf-8"))
    data["last_verified"] = "2028-12-31"
    data["modules"][1]["sunset_date"] = "2030-01-01"  # cert 2 still Active
    cache_file.write_text(json.dumps(data), encoding="utf-8")
    code, out = _run(capsys, "json")
    payload = json.loads(out)
    assert payload["age_days"] <= payload["threshold_days"]
    assert payload["lapsed_active_certificates"] == ["1"]
    assert payload["lapsed_active_count"] == 1
    assert payload["active_module_count"] == 1
    assert payload["status"] == "STALE" and code == 1
    code, out = _run(capsys, "text")
    assert code == 1 and "1" in out and "sunset" in out.lower()


def test_status_without_lapsed_reports_empty_list(cache_file, capsys):
    code, out = _run(capsys, "json")
    payload = json.loads(out)
    assert payload["lapsed_active_certificates"] == []
    assert payload["lapsed_active_count"] == 0
    assert code == 0
