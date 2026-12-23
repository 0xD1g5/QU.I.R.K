"""Phase 81 CMVP-03 — refresh CLI tests.

Mocks ``quirk.compliance.cmvp.httpx`` with frozen NIST CSRC HTML fixtures and
verifies:
- Happy-path mocked HTML → cache file written with today's date and N modules
- ``httpx.ConnectError`` → ``CMVPRefreshNetworkError``; CLI exits 1 with
  ``CMVP-REFRESH-NETWORK`` in stderr
- HTML missing ``#searchResultsTable`` → ``CMVPRefreshParseError``; CLI exits 1
  with ``CMVP-REFRESH-PARSE`` in stderr
- ``dry_run=True`` writes no file and returns a diff dict
"""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

# Skip the entire suite gracefully when bs4 isn't installed — refresh CLI
# tests are only meaningful in the full dev environment.
pytest.importorskip("bs4")
pytest.importorskip("httpx")


# ---------------------------------------------------------------------------
# Frozen NIST HTML fixtures (anchored on the selectors verified in RESEARCH
# §NIST CMVP Page Structure: table#searchResultsTable, #cert-number-link-N,
# table#fips-algo-table).
# ---------------------------------------------------------------------------

SEARCH_PAGE_HTML = """
<html><body>
<table id="searchResultsTable">
  <tbody>
    <tr>
      <td><a id="cert-number-link-1" href="/certificate/4985">4985</a></td>
      <td>The OpenSSL Project</td>
      <td>OpenSSL FIPS Provider</td>
      <td>Software</td>
    </tr>
  </tbody>
</table>
</body></html>
"""

CERT_DETAIL_HTML = """
<html><body>
<div class="row padrow">
  <div class="col-md-3">Module Name</div>
  <div class="col-md-9" id="module-name">OpenSSL FIPS Provider</div>
</div>
<div class="row padrow">
  <div class="col-md-3">Standard</div>
  <div class="col-md-9" id="module-standard">FIPS 140-3</div>
</div>
<div class="row padrow">
  <div class="col-md-3">Version</div>
  <div class="col-md-9">3.1.2</div>
</div>
<div class="row padrow">
  <div class="col-md-3">Overall Level</div>
  <div class="col-md-9">1</div>
</div>
<div class="row padrow">
  <div class="col-md-3">Status</div>
  <div class="col-md-9">Active</div>
</div>
<div class="row padrow">
  <div class="col-md-3">Sunset Date</div>
  <div class="col-md-9">11/17/2029</div>
</div>
<table id="fips-algo-table">
  <tr><td class="text-nowrap">AES</td><td>certs</td></tr>
  <tr><td class="text-nowrap">SHS</td><td>certs</td></tr>
  <tr><td class="text-nowrap">HMAC</td><td>certs</td></tr>
</table>
</body></html>
"""

PARSE_FAILURE_HTML = "<html><body><h1>NIST search unavailable</h1></body></html>"


def _make_response(text: str, status: int = 200):
    """Return a MagicMock that mimics httpx.Response shape used by cmvp.py."""
    resp = MagicMock()
    resp.status_code = status
    resp.text = text
    resp.raise_for_status = MagicMock()
    return resp


def _stub_client(responses):
    """Build a MagicMock httpx.Client whose .get() returns the next response.

    ``responses`` is a list of (text, status) tuples consumed in order.
    """
    client = MagicMock()
    client.__enter__ = lambda self: self
    client.__exit__ = lambda self, *a: None

    iterator = iter(responses)

    def _get(*args, **kwargs):
        text, status = next(iterator)
        return _make_response(text, status)

    client.get = MagicMock(side_effect=_get)
    return client


# ---------------------------------------------------------------------------
# Happy path: refresh writes the cache atomically with today's date.
# ---------------------------------------------------------------------------

def test_refresh_happy_path(tmp_path, monkeypatch) -> None:
    """Mocked NIST responses → refresh_cache(dry_run=False) writes a cache
    file with today's date and at least one module."""
    import quirk.compliance.cmvp as cmvp_mod

    cache_path = tmp_path / "cmvp_cache.json"
    monkeypatch.setattr(cmvp_mod, "_CACHE_PATH", cache_path)
    monkeypatch.setattr(cmvp_mod, "_CACHE", None)

    # Curated CSV → single anchor cert (4985 — RESEARCH OpenSSL FIPS Provider 3.1.2).
    monkeypatch.setattr(
        cmvp_mod,
        "_read_curated_cert_numbers",
        lambda: ["4985"],
    )

    fake_httpx = MagicMock()
    fake_httpx.Timeout = lambda *a, **kw: None
    fake_httpx.HTTPError = Exception  # any non-CMVP exception will be wrapped
    fake_httpx.Client = MagicMock(
        return_value=_stub_client([
            (SEARCH_PAGE_HTML, 200),  # index page
            (CERT_DETAIL_HTML, 200),  # cert 4985 detail
        ])
    )
    monkeypatch.setattr(cmvp_mod, "time", SimpleNamespace(sleep=lambda *_: None))

    with patch.dict("sys.modules", {"httpx": fake_httpx}):
        result = cmvp_mod.refresh_cache(dry_run=False)

    assert cache_path.exists(), "refresh did not write cmvp_cache.json"
    written = json.loads(cache_path.read_text())
    assert written["modules"], "refresh wrote a cache with no modules"
    import datetime as _dt

    today = _dt.date.today().isoformat()
    assert written["last_verified"] == today
    assert result["last_verified"] == today
    assert any(
        "AES" in m.get("algorithms", []) for m in written["modules"]
    ), "AES algorithm not preserved through refresh"


# ---------------------------------------------------------------------------
# Phase 243 WR-06: CLI tests that monkeypatch ``refresh_cache`` also seal every
# side effect, so a future binding change (for example moving the import in
# ``_run_refresh`` to module level) cannot reach the network or the shipped
# cache. The patched function also records that it was called, so a binding
# failure turns the test red instead of silently exercising the real refresh.
# ---------------------------------------------------------------------------

def _seal_refresh_side_effects(monkeypatch, tmp_path):
    """Redirect the cache path to tmp_path and replace httpx with a stub whose
    Client refuses to run. Returns (real cache path, real cache bytes)."""
    import sys
    from pathlib import Path

    import quirk.compliance.cmvp as cmvp_mod

    real_cache = Path(cmvp_mod.__file__).parent / "cmvp_cache.json"
    real_bytes = real_cache.read_bytes()
    monkeypatch.setattr(cmvp_mod, "_CACHE_PATH", tmp_path / "cmvp_cache.json")
    monkeypatch.setattr(cmvp_mod, "_CACHE", None)
    monkeypatch.setattr(cmvp_mod, "time", SimpleNamespace(sleep=lambda *_: None))

    sealed_httpx = MagicMock()
    sealed_httpx.Timeout = lambda *a, **kw: None
    sealed_httpx.HTTPError = Exception
    sealed_httpx.Client = MagicMock(
        side_effect=AssertionError("sealed: the real refresh reached httpx")
    )
    monkeypatch.setitem(sys.modules, "httpx", sealed_httpx)
    return real_cache, real_bytes


# ---------------------------------------------------------------------------
# Network failure: ConnectError → CMVPRefreshNetworkError; CLI exits 1.
# ---------------------------------------------------------------------------

def test_refresh_network_failure_raises(monkeypatch, tmp_path) -> None:
    """Mocked Client raising HTTPError → CMVPRefreshNetworkError."""
    import quirk.compliance.cmvp as cmvp_mod
    from quirk.compliance.cmvp import CMVPRefreshNetworkError

    monkeypatch.setattr(cmvp_mod, "_CACHE_PATH", tmp_path / "c.json")
    monkeypatch.setattr(cmvp_mod, "_CACHE", None)
    monkeypatch.setattr(cmvp_mod, "_read_curated_cert_numbers", lambda: ["4985"])

    class _BoomHTTPError(Exception):
        pass

    fake_httpx = MagicMock()
    fake_httpx.Timeout = lambda *a, **kw: None
    fake_httpx.HTTPError = _BoomHTTPError

    failing_client = MagicMock()
    failing_client.__enter__ = lambda self: self
    failing_client.__exit__ = lambda self, *a: None
    failing_client.get = MagicMock(
        side_effect=_BoomHTTPError("connection refused")
    )
    fake_httpx.Client = MagicMock(return_value=failing_client)

    with patch.dict("sys.modules", {"httpx": fake_httpx}):
        with pytest.raises(CMVPRefreshNetworkError):
            cmvp_mod.refresh_cache(dry_run=False)


def test_cli_refresh_emits_network_error_code(monkeypatch, capsys, tmp_path) -> None:
    """``run_cmvp(refresh)`` with a CMVPRefreshNetworkError exits 1 and emits
    ``CMVP-REFRESH-NETWORK`` in stderr."""
    from quirk.compliance.cmvp import CMVPRefreshNetworkError
    from quirk.cli import cmvp_cmd

    real_cache, real_bytes = _seal_refresh_side_effects(monkeypatch, tmp_path)
    called: list[bool] = []

    def _boom(**_kw):
        called.append(True)
        raise CMVPRefreshNetworkError("unreachable")

    monkeypatch.setattr(
        "quirk.compliance.cmvp.refresh_cache", _boom
    )

    args = SimpleNamespace(cmvp_action="refresh", dry_run=False)
    with pytest.raises(SystemExit) as exc:
        cmvp_cmd.run_cmvp(args)
    assert exc.value.code == 1
    assert called, "the refresh_cache monkeypatch did not bind"
    assert real_cache.read_bytes() == real_bytes, "shipped cmvp_cache.json changed"
    captured = capsys.readouterr()
    assert "CMVP-REFRESH-NETWORK" in captured.err


def test_cli_refresh_network_error_prints_registry_fix(monkeypatch, capsys, tmp_path) -> None:
    """Phase 243 GUIDE-01 / D-02a: the network-error path prints the
    registry's Fix line, which points at the operators-guide CMVP section and
    never tells the operator to run ``cmvp refresh`` again. ``refresh_cache``
    is monkeypatched, so nothing touches the network or the cache file."""
    from quirk.compliance.cmvp import CMVPRefreshNetworkError
    from quirk.cli import cmvp_cmd

    real_cache, real_bytes = _seal_refresh_side_effects(monkeypatch, tmp_path)
    called: list[bool] = []

    def _boom(**_kw):
        called.append(True)
        raise CMVPRefreshNetworkError("unreachable")

    monkeypatch.setattr(
        "quirk.compliance.cmvp.refresh_cache", _boom
    )

    args = SimpleNamespace(cmvp_action="refresh", dry_run=False)
    with pytest.raises(SystemExit) as exc:
        cmvp_cmd.run_cmvp(args)
    assert exc.value.code == 1
    assert called, "the refresh_cache monkeypatch did not bind"
    assert real_cache.read_bytes() == real_bytes, "shipped cmvp_cache.json changed"
    err = capsys.readouterr().err
    assert "Fix:" in err, err
    assert "#75-cmvp-validated-modules-cache" in err, err
    fix_lines = [ln for ln in err.splitlines() if "Fix:" in ln]
    assert fix_lines, err
    for ln in fix_lines:
        assert "cmvp refresh" not in ln, ln


# ---------------------------------------------------------------------------
# Phase 243 CR-01: a refresh that yields zero modules writes nothing, and the
# CLI says so truthfully. Fakes only: the cache path is redirected to tmp_path,
# httpx is a stub, and the real shipped cmvp_cache.json is checked byte-for-byte.
# ---------------------------------------------------------------------------

def _seed_prior_cache(path) -> bytes:
    prior = {
        "schema_version": "1.1",
        "last_verified": "2026-01-01",
        "source_url": "https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules/search",
        "modules": [
            {
                "certificate_number": "9999",
                "vendor": "Old Vendor",
                "name": "Old Module",
                "module_version": "",
                "fips_level": "140-3",
                "overall_level": "1",
                "status": "Active",
                "sunset_date": "2029-01-01",
                "algorithms": ["AES"],
            }
        ],
    }
    path.write_text(json.dumps(prior))
    return path.read_bytes()


def _empty_refresh_fakes(monkeypatch, tmp_path):
    """Redirect every side effect of a zero-module refresh to fakes.

    Returns (cmvp_mod, tmp cache path, tmp cache bytes, real cache path, real
    cache bytes)."""
    import sys
    from pathlib import Path

    import quirk.compliance.cmvp as cmvp_mod

    real_cache = Path(cmvp_mod.__file__).parent / "cmvp_cache.json"
    real_bytes = real_cache.read_bytes()

    cache_path = tmp_path / "cmvp_cache.json"
    seeded = _seed_prior_cache(cache_path)
    monkeypatch.setattr(cmvp_mod, "_CACHE_PATH", cache_path)
    monkeypatch.setattr(cmvp_mod, "_CACHE", None)
    monkeypatch.setattr(cmvp_mod, "_read_curated_cert_numbers", lambda: [])
    monkeypatch.setattr(cmvp_mod, "time", SimpleNamespace(sleep=lambda *_: None))

    fake_httpx = MagicMock()
    fake_httpx.Timeout = lambda *a, **kw: None
    fake_httpx.HTTPError = Exception
    fake_httpx.Client = MagicMock(
        return_value=_stub_client([(SEARCH_PAGE_HTML, 200)])
    )
    monkeypatch.setitem(sys.modules, "httpx", fake_httpx)
    return cmvp_mod, cache_path, seeded, real_cache, real_bytes


def test_refresh_zero_modules_refuses_to_write(monkeypatch, tmp_path) -> None:
    """CR-01: ``refresh_cache(dry_run=False)`` with no modules raises a named
    error and leaves the existing cache (and its ``last_verified``) untouched."""
    cmvp_mod, cache_path, seeded, real_cache, real_bytes = _empty_refresh_fakes(
        monkeypatch, tmp_path
    )

    with pytest.raises(cmvp_mod.CMVPRefreshEmptyError):
        cmvp_mod.refresh_cache(dry_run=False)

    assert cache_path.read_bytes() == seeded, "zero-module refresh overwrote the cache"
    assert real_cache.read_bytes() == real_bytes, "shipped cmvp_cache.json changed"


def test_cli_refresh_zero_modules_prints_true_text(monkeypatch, tmp_path, capsys) -> None:
    """CR-01: the CLI's zero-module path never says the cache is current or was
    retained when it was not, and never invites a bare ``last_verified`` bump.
    It points at the operators-guide hand re-verification section."""
    from quirk.cli import cmvp_cmd

    _cmvp_mod, cache_path, seeded, real_cache, real_bytes = _empty_refresh_fakes(
        monkeypatch, tmp_path
    )

    args = SimpleNamespace(cmvp_action="refresh", dry_run=False)
    with pytest.raises(SystemExit) as exc:
        cmvp_cmd.run_cmvp(args)
    assert exc.value.code == 1
    err = capsys.readouterr().err
    assert "CMVP-REFRESH-NO-CHANGES" in err, err
    lowered = err.lower()
    for banned in ("already current", "no action needed", "bump", "retained"):
        assert banned not in lowered, (banned, err)
    assert "#75-cmvp-validated-modules-cache" in err, err
    assert cache_path.read_bytes() == seeded, "zero-module refresh overwrote the cache"
    assert real_cache.read_bytes() == real_bytes, "shipped cmvp_cache.json changed"


# ---------------------------------------------------------------------------
# Parse failure: searchResultsTable absent → CMVPRefreshParseError; CLI exits 1.
# ---------------------------------------------------------------------------

def test_refresh_parse_failure_raises(monkeypatch, tmp_path) -> None:
    """Mocked Client returning HTML with NO searchResultsTable →
    CMVPRefreshParseError."""
    import quirk.compliance.cmvp as cmvp_mod
    from quirk.compliance.cmvp import CMVPRefreshParseError

    monkeypatch.setattr(cmvp_mod, "_CACHE_PATH", tmp_path / "c.json")
    monkeypatch.setattr(cmvp_mod, "_CACHE", None)
    monkeypatch.setattr(cmvp_mod, "_read_curated_cert_numbers", lambda: ["4985"])

    fake_httpx = MagicMock()
    fake_httpx.Timeout = lambda *a, **kw: None
    fake_httpx.HTTPError = Exception
    fake_httpx.Client = MagicMock(
        return_value=_stub_client([(PARSE_FAILURE_HTML, 200)])
    )

    with patch.dict("sys.modules", {"httpx": fake_httpx}):
        with pytest.raises(CMVPRefreshParseError):
            cmvp_mod.refresh_cache(dry_run=False)


def test_cli_refresh_emits_parse_error_code(monkeypatch, capsys, tmp_path) -> None:
    """``run_cmvp(refresh)`` with CMVPRefreshParseError exits 1 and emits
    ``CMVP-REFRESH-PARSE`` in stderr."""
    from quirk.compliance.cmvp import CMVPRefreshParseError
    from quirk.cli import cmvp_cmd

    real_cache, real_bytes = _seal_refresh_side_effects(monkeypatch, tmp_path)
    called: list[bool] = []

    def _boom(**_kw):
        called.append(True)
        raise CMVPRefreshParseError("table missing")

    monkeypatch.setattr(
        "quirk.compliance.cmvp.refresh_cache", _boom
    )

    args = SimpleNamespace(cmvp_action="refresh", dry_run=False)
    with pytest.raises(SystemExit) as exc:
        cmvp_cmd.run_cmvp(args)
    assert exc.value.code == 1
    assert called, "the refresh_cache monkeypatch did not bind"
    assert real_cache.read_bytes() == real_bytes, "shipped cmvp_cache.json changed"
    captured = capsys.readouterr()
    assert "CMVP-REFRESH-PARSE" in captured.err


# ---------------------------------------------------------------------------
# Dry-run: writes nothing, returns a diff dict.
# ---------------------------------------------------------------------------

def test_refresh_dry_run_writes_nothing(tmp_path, monkeypatch) -> None:
    """``refresh_cache(dry_run=True)`` returns a diff and does not touch the
    cache file. Diff dict has expected keys: added / removed / changed."""
    import quirk.compliance.cmvp as cmvp_mod

    cache_path = tmp_path / "cmvp_cache.json"
    # Seed an existing cache with a known module so the diff has something to
    # compare against.
    initial = {
        "schema_version": "1.1",
        "last_verified": "2026-01-01",
        "source_url": cmvp_mod.CMVP_SEARCH_URL,
        "modules": [
            {
                "certificate_number": "9999",
                "vendor": "Old Vendor",
                "name": "Old Module",
                "module_version": "",
                "fips_level": "140-3",
                "overall_level": "1",
                "status": "Active",
                "sunset_date": "2029-01-01",
                "algorithms": ["AES"],
            }
        ],
    }
    cache_path.write_text(json.dumps(initial))
    initial_bytes = cache_path.read_bytes()

    monkeypatch.setattr(cmvp_mod, "_CACHE_PATH", cache_path)
    monkeypatch.setattr(cmvp_mod, "_CACHE", None)
    monkeypatch.setattr(cmvp_mod, "_read_curated_cert_numbers", lambda: ["4985"])
    monkeypatch.setattr(cmvp_mod, "time", SimpleNamespace(sleep=lambda *_: None))

    fake_httpx = MagicMock()
    fake_httpx.Timeout = lambda *a, **kw: None
    fake_httpx.HTTPError = Exception
    fake_httpx.Client = MagicMock(
        return_value=_stub_client([
            (SEARCH_PAGE_HTML, 200),
            (CERT_DETAIL_HTML, 200),
        ])
    )

    with patch.dict("sys.modules", {"httpx": fake_httpx}):
        result = cmvp_mod.refresh_cache(dry_run=True)

    # File unchanged
    assert cache_path.read_bytes() == initial_bytes
    # Result is a diff dict
    assert isinstance(result, dict)
    for key in ("added", "removed", "changed"):
        assert key in result, f"diff missing key {key!r}: {result}"
    # 4985 is new; 9999 is removed.
    assert "4985" in result["added"]
    assert "9999" in result["removed"]


# ---------------------------------------------------------------------------
# Phase 263 D-15: refresh parses Status / Sunset Date, preserves prior values
# when the page lacks them, and writes schema 1.1. Fixtures only; the real
# cache and the network are never touched.
# ---------------------------------------------------------------------------

def _detail_html(status_rows: str) -> str:
    """CERT_DETAIL_HTML with its Status / Sunset rows replaced by ``status_rows``."""
    start = CERT_DETAIL_HTML.index('<div class="row padrow">\n  <div class="col-md-3">Status')
    end = CERT_DETAIL_HTML.index('<table id="fips-algo-table">')
    return CERT_DETAIL_HTML[:start] + status_rows + CERT_DETAIL_HTML[end:]


def _row(label: str, value: str) -> str:
    return (f'<div class="row padrow"><div class="col-md-3">{label}</div>'
            f'<div class="col-md-9">{value}</div></div>\n')


def _refresh_with(monkeypatch, tmp_path, detail_html, prior_modules=None, dry_run=False):
    import quirk.compliance.cmvp as cmvp_mod

    cache_path = tmp_path / "cmvp_cache.json"
    if prior_modules is not None:
        cache_path.write_text(json.dumps({
            "schema_version": "1.1",
            "last_verified": "2026-01-01",
            "source_url": cmvp_mod.CMVP_SEARCH_URL,
            "modules": prior_modules,
        }))
    monkeypatch.setattr(cmvp_mod, "_CACHE_PATH", cache_path)
    monkeypatch.setattr(cmvp_mod, "_CACHE", None)
    monkeypatch.setattr(cmvp_mod, "_read_curated_cert_numbers", lambda: ["4985"])
    monkeypatch.setattr(cmvp_mod, "time", SimpleNamespace(sleep=lambda *_: None))
    fake_httpx = MagicMock()
    fake_httpx.Timeout = lambda *a, **kw: None
    fake_httpx.HTTPError = Exception
    fake_httpx.Client = MagicMock(return_value=_stub_client([
        (SEARCH_PAGE_HTML, 200), (detail_html, 200),
    ]))
    with patch.dict("sys.modules", {"httpx": fake_httpx}):
        result = cmvp_mod.refresh_cache(dry_run=dry_run)
    return cmvp_mod, cache_path, result


def _prior_module(status="Historical", sunset=None):
    return {
        "certificate_number": "4985", "vendor": "v", "name": "OpenSSL FIPS Provider",
        "module_version": "3.1.2", "fips_level": "140-3", "overall_level": "1",
        "status": status, "sunset_date": sunset, "algorithms": ["AES"],
    }


def test_refresh_parses_status_and_sunset_writes_schema_1_1(monkeypatch, tmp_path) -> None:
    _m, cache_path, result = _refresh_with(monkeypatch, tmp_path, CERT_DETAIL_HTML)
    written = json.loads(cache_path.read_text())
    assert written["schema_version"] == "1.1"
    mod = written["modules"][0]
    assert mod["status"] == "Active"
    assert mod["sunset_date"] == "2029-11-17"
    assert result["schema_version"] == "1.1"


def test_refresh_historical_page_has_no_sunset(monkeypatch, tmp_path) -> None:
    html = _detail_html(
        _row("Status", "Historical") + _row("Historical Reason", "Moved to historical list")
        + _row("Sunset Date", "11/17/2029")
    )
    _m, cache_path, _r = _refresh_with(monkeypatch, tmp_path, html)
    mod = json.loads(cache_path.read_text())["modules"][0]
    assert mod["status"] == "Historical"
    assert mod["sunset_date"] is None  # non-Active modules never carry a sunset


def test_refresh_keeps_prior_status_when_page_lacks_it(monkeypatch, tmp_path) -> None:
    html = _detail_html("")
    _m, cache_path, _r = _refresh_with(
        monkeypatch, tmp_path, html, prior_modules=[_prior_module("Active", "2029-04-01")]
    )
    mod = json.loads(cache_path.read_text())["modules"][0]
    assert mod["status"] == "Active"
    assert mod["sunset_date"] == "2029-04-01"


def test_refresh_no_status_and_no_prior_raises_and_writes_nothing(monkeypatch, tmp_path) -> None:
    from quirk.compliance.cmvp import CMVPRefreshParseError

    with pytest.raises(CMVPRefreshParseError):
        _refresh_with(monkeypatch, tmp_path, _detail_html(""))
    assert not (tmp_path / "cmvp_cache.json").exists()


def test_refresh_rejects_unknown_status_value(monkeypatch, tmp_path) -> None:
    from quirk.compliance.cmvp import CMVPRefreshParseError

    with pytest.raises(CMVPRefreshParseError):
        _refresh_with(monkeypatch, tmp_path, _detail_html(_row("Status", "Expired")))
    assert not (tmp_path / "cmvp_cache.json").exists()


def test_refresh_rejects_unparseable_sunset(monkeypatch, tmp_path) -> None:
    from quirk.compliance.cmvp import CMVPRefreshParseError

    html = _detail_html(_row("Status", "Active") + _row("Sunset Date", "not a date"))
    with pytest.raises(CMVPRefreshParseError):
        _refresh_with(monkeypatch, tmp_path, html)


def test_refresh_carried_forward_status_is_logged_and_reported(monkeypatch, tmp_path, caplog) -> None:
    """263 review WR-02: a status kept from the prior cache (the page had none)
    is never silent. It is logged and named in the dry-run result, so an operator
    can see the refresh did not re-read it."""
    import logging

    html = _detail_html("")
    with caplog.at_level(logging.WARNING, logger="quirk.compliance.cmvp"):
        _m, _cache, result = _refresh_with(
            monkeypatch, tmp_path, html,
            prior_modules=[_prior_module("Active", "2029-04-01")], dry_run=True,
        )
    assert result["status_preserved"] == ["4985"]
    assert any("4985" in r.getMessage() and "Status" in r.getMessage() for r in caplog.records)


def test_refresh_status_read_from_page_is_not_reported_as_preserved(monkeypatch, tmp_path) -> None:
    _m, _cache, result = _refresh_with(
        monkeypatch, tmp_path, CERT_DETAIL_HTML,
        prior_modules=[_prior_module("Active", "2029-04-01")], dry_run=True,
    )
    assert result["status_preserved"] == []


@pytest.mark.parametrize(
    "old_fields,new_fields",
    [
        ({"status": "Active", "sunset_date": "2029-04-01"}, {"status": "Historical", "sunset_date": None}),
        ({"status": "Active", "sunset_date": "2029-04-01"}, {"status": "Active", "sunset_date": "2030-01-01"}),
    ],
)
def test_diff_caches_reports_status_and_sunset_changes(old_fields, new_fields) -> None:
    """263 review WR-03: an Active -> Historical move (or a sunset change) must
    show as Changed in the dry-run diff, not as `Changed (0)`."""
    from quirk.compliance.cmvp import _diff_caches

    base = {"certificate_number": "4985", "algorithms": ["AES"]}
    diff = _diff_caches(
        {"modules": [{**base, **old_fields}]}, {"modules": [{**base, **new_fields}]}
    )
    assert diff["changed"] == ["4985"]


def test_diff_caches_unchanged_module_is_not_changed() -> None:
    from quirk.compliance.cmvp import _diff_caches

    mod = {"certificate_number": "4985", "algorithms": ["AES"], "status": "Active",
           "sunset_date": "2029-04-01"}
    assert _diff_caches({"modules": [mod]}, {"modules": [dict(mod)]})["changed"] == []
