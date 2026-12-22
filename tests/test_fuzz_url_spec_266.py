"""Phase 266 FUZZ-07 (D-09, D-10, D-11): ``--fuzz`` fuzzes the OpenAPI spec the
OpenAPI phase already loaded, URL specs included, and skips honestly when no
spec was loaded.

Before 266-04 the fuzz phase re-read ``scan.openapi_spec_path`` with the
file-only ``_load_spec_bytes_from_file``. A URL spec therefore failed that
re-read, the phase returned a bare ``[]`` (recorded "ran"), and nothing was
fuzzed. A spec that loaded fine but produced zero posture rows was skipped as
"no OpenAPI endpoints discovered" (RESEARCH Pitfall 6).

The end-to-end legs drive ``run_scan.main()`` in-process (the closures live
inside it) with every connector disabled, the TLS sweep pointed at a closed
loopback port, the network fetch (``fetch_validated``) replaced by a counting
fake, and ``run_fuzz_scan`` replaced by a recorder. The scope and SSRF gates in
``_fetch_spec_bytes_from_url`` stay real.

Falsifiability: restoring the file-only re-read in ``_run_fuzz_phase`` makes the
URL leg fail (recorder never called); restoring the ``if not openapi_endpoints``
guard makes the zero-row leg fail; dropping the closure cell makes the
missing-extra and out-of-scope legs record a different reason.
"""
from __future__ import annotations

import socket
import sqlite3
import sys
from pathlib import Path

import pytest
import yaml

import run_scan
from quirk.scanner import openapi_scanner
from quirk.scanner.openapi_scanner import SpecParsingError
from quirk.scanner.target_outcome import (
    OUTCOME_ANSWERED,
    OUTCOME_UNREACHABLE,
    TargetOutcomes,
)

_REPO = Path(__file__).resolve().parent.parent

_NOT_LOADED = "OpenAPI spec was not loaded; nothing to fuzz"

_SPEC_ROWS = {
    "openapi": "3.0.0",
    "info": {"title": "t", "version": "1"},
    "paths": {"/x": {"get": {"responses": {"200": {"description": "ok"}}}}},
}

# https server, global security naming an undeclared scheme, no components:
# extract_crypto_posture returns [] for this document.
_SPEC_ZERO_ROWS = {
    "openapi": "3.0.0",
    "info": {"title": "t", "version": "1"},
    "servers": [{"url": "https://127.0.0.1"}],
    "security": [{"bearer": []}],
    "paths": {"/x": {"get": {"responses": {"200": {"description": "ok"}}}}},
}


class _Resp:
    def __init__(self, body: bytes):
        self.content = body
        self.status_code = 200

    def raise_for_status(self):
        return None


class _FetchSpy:
    def __init__(self, body: bytes):
        self.body = body
        self.calls = []

    def __call__(self, url, *a, **kw):
        self.calls.append(url)
        return _Resp(self.body)


class _FuzzRecorder:
    def __init__(self):
        self.calls = []

    def __call__(self, *a, **kw):
        self.calls.append(kw)
        return []


def _closed_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _write_config(tmp: Path, spec_location: str) -> Path:
    with open(_REPO / "quirk" / "config_template.yaml", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    data["output"] = {"directory": str(tmp / "out"), "db_path": str(tmp / "quirk.db")}
    data["targets"] = {
        "include_ips": [], "fqdns": ["127.0.0.1"], "cidrs": [], "exclude_ips": [],
    }
    data["scan"]["ports_tls"] = [_closed_port()]
    data["scan"]["timeout_seconds"] = 1
    data["scan"]["openapi_spec_path"] = spec_location
    data["security"] = {"allow_internal_targets": True}
    for key in list(data["connectors"]):
        if key.startswith("enable_"):
            data["connectors"][key] = False
    path = tmp / "config.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def _phase_rows(db: Path) -> dict:
    con = sqlite3.connect(str(db))
    try:
        run = con.execute(
            "select scan_run_id from scan_phase_records order by id desc limit 1"
        ).fetchone()
        rows = con.execute(
            "select phase_name, status, reason, detail from scan_phase_records "
            "where scan_run_id = ?", (run[0],),
        ).fetchall()
    finally:
        con.close()
    return {r[0]: {"status": r[1], "reason": r[2], "detail": r[3]} for r in rows}


def _run_main(
    tmp: Path, monkeypatch, spec_location: str, body: bytes = b"",
    openapi_available: bool = True,
):
    """Run ``run_scan.main()`` with --fuzz; return (fetch spy, fuzz recorder, rows).

    ``OPENAPI_AVAILABLE`` is pinned explicitly: the ``[api]`` extra is absent
    from the CI ``.[all]`` install, and the load/extract path these legs test
    does not need the validator (``_validate_spec_lenient`` is a no-op without
    it). The missing-extra leg pins it False instead.
    """
    monkeypatch.setattr(openapi_scanner, "OPENAPI_AVAILABLE", openapi_available)
    cfg_path = _write_config(tmp, spec_location)
    db = tmp / "quirk.db"
    fetch = _FetchSpy(body)
    fuzz = _FuzzRecorder()
    monkeypatch.setattr(openapi_scanner, "fetch_validated", fetch)
    monkeypatch.setattr("quirk.scanner.rest_fuzzer.run_fuzz_scan", fuzz)
    monkeypatch.setattr(run_scan, "_fuzz_requires_interactive_refusal", lambda *a, **k: False)
    monkeypatch.chdir(tmp)
    monkeypatch.setattr(sys, "argv", [
        "run_scan.py", "--config", str(cfg_path), "--db-path", str(db),
        "--fuzz", "--quiet",
    ])
    try:
        run_scan.main()
    except SystemExit as exc:
        if exc.code not in (None, 0):
            raise
    return fetch, fuzz, _phase_rows(db)


def _spec_bytes(doc: dict) -> bytes:
    return yaml.safe_dump(doc).encode("utf-8")


# ---------------------------------------------------------------------------
# load_openapi_spec (D-09 loader split)
# ---------------------------------------------------------------------------

def test_loader_local_file_returns_dict_and_records_answered(tmp_path):
    spec = tmp_path / "s.yaml"
    spec.write_bytes(_spec_bytes(_SPEC_ROWS))
    outcomes = TargetOutcomes([str(spec)])
    d = openapi_scanner.load_openapi_spec(str(spec), outcomes=outcomes)
    assert d == _SPEC_ROWS
    assert [k for k, _d, _r in outcomes.items[str(spec)]] == [OUTCOME_ANSWERED]


def test_loader_out_of_scope_url_refused_before_fetch(monkeypatch):
    fetch = _FetchSpy(_spec_bytes(_SPEC_ROWS))
    monkeypatch.setattr(openapi_scanner, "fetch_validated", fetch)
    url = "https://api.example.invalid/openapi.yaml"
    with pytest.raises(SpecParsingError):
        openapi_scanner.load_openapi_spec(url, cfg_targets=["127.0.0.1"])
    assert fetch.calls == []


def test_loader_external_ref_refused_and_records_unreachable(tmp_path):
    doc = dict(_SPEC_ROWS)
    doc["components"] = {"schemas": {"x": {"$ref": "https://evil.example/x.yaml"}}}
    spec = tmp_path / "s.yaml"
    spec.write_bytes(_spec_bytes(doc))
    outcomes = TargetOutcomes([str(spec)])
    with pytest.raises(SpecParsingError):
        openapi_scanner.load_openapi_spec(str(spec), outcomes=outcomes)
    assert [k for k, _d, _r in outcomes.items[str(spec)]] == [OUTCOME_UNREACHABLE]


# ---------------------------------------------------------------------------
# Fuzz phase reuse (D-09, D-10, D-11) through run_scan.main()
# ---------------------------------------------------------------------------

def test_in_scope_url_spec_fetched_once_and_fuzzed_with_same_dict(tmp_path, monkeypatch):
    url = "https://127.0.0.1/openapi.yaml"
    fetch, fuzz, rows = _run_main(tmp_path, monkeypatch, url, _spec_bytes(_SPEC_ROWS))
    assert len(fetch.calls) == 1, fetch.calls
    assert len(fuzz.calls) == 1, rows.get("fuzz_scanning")
    assert fuzz.calls[0]["spec_dict"] == _SPEC_ROWS


def test_out_of_scope_url_never_fetched_and_fuzz_skips_honestly(tmp_path, monkeypatch):
    url = "https://api.example.invalid/openapi.yaml"
    fetch, fuzz, rows = _run_main(tmp_path, monkeypatch, url, _spec_bytes(_SPEC_ROWS))
    assert fetch.calls == []
    assert fuzz.calls == []
    rec = rows["fuzz_scanning"]
    assert rec["status"] == "skipped"
    assert rec["reason"] == "no-eligible-targets"
    assert _NOT_LOADED in (rec["detail"] or "")


def test_spec_with_zero_posture_rows_is_still_fuzzed(tmp_path, monkeypatch):
    assert openapi_scanner.extract_crypto_posture(_SPEC_ZERO_ROWS) == []
    url = "https://127.0.0.1/openapi.yaml"
    fetch, fuzz, rows = _run_main(tmp_path, monkeypatch, url, _spec_bytes(_SPEC_ZERO_ROWS))
    assert len(fetch.calls) == 1
    assert len(fuzz.calls) == 1, rows.get("fuzz_scanning")
    assert fuzz.calls[0]["spec_dict"] == _SPEC_ZERO_ROWS


def test_local_file_spec_still_fuzzed(tmp_path, monkeypatch):
    spec = tmp_path / "s.yaml"
    spec.write_bytes(_spec_bytes(_SPEC_ROWS))
    fetch, fuzz, rows = _run_main(tmp_path, monkeypatch, str(spec))
    assert fetch.calls == []
    assert len(fuzz.calls) == 1, rows.get("fuzz_scanning")
    assert fuzz.calls[0]["spec_dict"] == _SPEC_ROWS


def test_missing_extra_records_both_phases_and_never_fuzzes(tmp_path, monkeypatch):
    spec = tmp_path / "s.yaml"
    spec.write_bytes(_spec_bytes(_SPEC_ROWS))
    fetch, fuzz, rows = _run_main(
        tmp_path, monkeypatch, str(spec), openapi_available=False,
    )
    assert fuzz.calls == []
    oa = rows["openapi_scanning"]
    assert oa["status"] == "skipped"
    assert oa["reason"] == "missing-extra"
    fz = rows["fuzz_scanning"]
    assert fz["status"] == "skipped"
    assert fz["reason"] == "no-eligible-targets"
    assert _NOT_LOADED in (fz["detail"] or "")
