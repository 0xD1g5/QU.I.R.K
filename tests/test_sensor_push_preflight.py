"""Phase 248 plan 02 (SENSOR-08, D-14): pre-flight envelope size check.

The console rejects a push body over 10 MiB compressed and an import over 20 MiB
decompressed. Before this check an over-cap push was spooled and re-sent (and
rejected) on every later push. ``quirk sensor push`` and ``export-results`` now
fail with exit 6 before any network I/O, spool write or file write, naming the
measured size and the cap.

pytest -q tests/test_sensor_push_preflight.py
"""
from __future__ import annotations

import uuid
from pathlib import Path
from unittest.mock import patch

import pytest

from quirk.cli import sensor_cmd
from quirk.sensor_wire import WIRE_BODY_LIMIT_BYTES, WIRE_DECOMPRESS_LIMIT_BYTES
from tests.test_sensor_push_strict_scan import (
    _OkResult,
    _Resp,
    _run_and_capture_exit,
    _scan_stub,
)
from tests.test_sensor_cmd_push_id_revalidation import _build_args, _write_sensor_yaml


def test_preflight_passes_under_caps() -> None:
    assert sensor_cmd._preflight_size_check(10, 5) is None
    assert sensor_cmd._preflight_size_check(
        WIRE_DECOMPRESS_LIMIT_BYTES, WIRE_BODY_LIMIT_BYTES
    ) is None


def test_preflight_raw_over_cap_exits_6_naming_size_and_cap(capsys) -> None:
    raw = WIRE_DECOMPRESS_LIMIT_BYTES + 1
    with pytest.raises(SystemExit) as ei:
        sensor_cmd._preflight_size_check(raw, 10)
    assert ei.value.code == 6
    err = capsys.readouterr().err
    assert f"{raw:,}" in err
    assert f"{WIRE_DECOMPRESS_LIMIT_BYTES:,}" in err


def test_preflight_body_over_cap_exits_6_naming_size_and_cap(capsys) -> None:
    body = WIRE_BODY_LIMIT_BYTES + 1
    with pytest.raises(SystemExit) as ei:
        sensor_cmd._preflight_size_check(10, body)
    assert ei.value.code == 6
    err = capsys.readouterr().err
    assert f"{body:,}" in err
    assert f"{WIRE_BODY_LIMIT_BYTES:,}" in err


def _push(tmp_path, monkeypatch):
    monkeypatch.setattr(sensor_cmd, "WIRE_DECOMPRESS_LIMIT_BYTES", 100)
    args = _build_args(_write_sensor_yaml(tmp_path, sensor_id=str(uuid.uuid4())))
    calls = {"flush": 0, "push": 0, "spool": 0, "client": 0}

    def _count(key, ret=None):
        def _f(*a, **kw):
            calls[key] += 1
            return ret
        return _f

    class _NoClient:
        def __init__(self, *a, **kw):
            calls["client"] += 1

    with patch("quirk.cli.sensor_cmd._run_local_scan", side_effect=_scan_stub(0, write_db=True)), \
         patch("quirk.cli.sensor_cmd._flush_spool", side_effect=_count("flush")), \
         patch("quirk.cli.sensor_cmd._do_push", side_effect=_count("push", _Resp(200))), \
         patch("quirk.cli.sensor_cmd._spool_payload", side_effect=_count("spool")), \
         patch("httpx.Client", _NoClient), \
         patch("quirk.cli.sensor_cmd.validate_external_url", return_value=_OkResult()):
        code = _run_and_capture_exit(sensor_cmd._cmd_push, args)
    return code, calls


def test_push_over_cap_exits_6_without_network_or_spool(tmp_path, monkeypatch, capsys) -> None:
    code, calls = _push(tmp_path, monkeypatch)
    assert code == 6
    assert calls == {"flush": 0, "push": 0, "spool": 0, "client": 0}, calls
    err = capsys.readouterr().err
    assert "100" in err and "uncompressed" in err


def test_export_over_cap_exits_6_and_writes_no_file(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(sensor_cmd, "WIRE_DECOMPRESS_LIMIT_BYTES", 100)
    args = _build_args(_write_sensor_yaml(tmp_path, sensor_id=str(uuid.uuid4())))
    args.output = str(tmp_path / "out")
    with patch("quirk.cli.sensor_cmd._run_local_scan", side_effect=_scan_stub(0, write_db=True)):
        code = _run_and_capture_exit(sensor_cmd._cmd_export_results, args)
    assert code == 6
    assert sorted(str(p) for p in tmp_path.rglob("*.qpush")) == []
    assert not Path(args.output).exists() or not any(Path(args.output).iterdir())
    assert "100" in capsys.readouterr().err
