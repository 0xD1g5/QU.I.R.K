"""Phase 249 D-10: duplicate YAML keys are refused with a coded, named error."""

import dataclasses
import logging
import os
import subprocess
import sys

import pytest
import yaml

from quirk.util.yaml_strict import DuplicateKeyError, safe_load_strict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DUP_CONNECTORS = "connectors:\n  enable_tls: true\nconnectors:\n  enable_container: true\n"
DUP_SECURITY = "security:\n  cors_origins: []\nsecurity:\n  cors_origins: []\n"


def test_top_level_duplicate():
    with pytest.raises(DuplicateKeyError) as ei:
        safe_load_strict(DUP_CONNECTORS)
    exc = ei.value
    assert exc.path == "connectors"
    assert (exc.first_line, exc.second_line) == (1, 3)
    s = str(exc)
    assert "connectors" in s and "1" in s and "3" in s


def test_nested_duplicate_path():
    text = "scan:\n  timeouts:\n    tls_seconds: 1\n    tls_seconds: 2\n"
    with pytest.raises(DuplicateKeyError) as ei:
        safe_load_strict(text)
    assert ei.value.path == "scan.timeouts.tls_seconds"


def test_duplicate_inside_list_item():
    text = "x:\n  - url: a\n    url: b\n"
    with pytest.raises(DuplicateKeyError) as ei:
        safe_load_strict(text)
    assert ei.value.path == "x[0].url"


def test_merge_key_override_is_not_duplicate():
    data = safe_load_strict("base: &b {a: 1}\nother:\n  <<: *b\n  a: 2\n")
    assert data["other"]["a"] == 2


def test_int_and_str_keys_distinct():
    assert safe_load_strict("1: a\n'1': b\n") == {1: "a", "1": "b"}


def test_recursive_anchor_terminates():
    text = "a: &x [*x]\nb: 1\n"
    data = safe_load_strict(text)
    ref = yaml.safe_load(text)
    assert data["b"] == ref["b"] and data["a"][0] is data["a"]


def test_empty_and_clean():
    assert safe_load_strict("") is None
    text = "a: 1\nb:\n  - c: 2\n"
    assert safe_load_strict(text) == yaml.safe_load(text)


def test_message_never_leaks_value():
    with pytest.raises(DuplicateKeyError) as ei:
        safe_load_strict("token: s3cr3t-value\ntoken: other\n")
    assert "s3cr3t-value" not in str(ei.value)


def test_is_yaml_error():
    assert issubclass(DuplicateKeyError, yaml.YAMLError)


def test_stream_object():
    import io

    with pytest.raises(DuplicateKeyError):
        safe_load_strict(io.StringIO(DUP_CONNECTORS))


def _minimal_valid(tmp_path, extra=""):
    p = tmp_path / "c.yaml"
    p.write_text(extra, encoding="utf-8")
    return str(p)


def test_load_config_duplicate_connectors_coded(tmp_path):
    from quirk.config import load_config
    from quirk.errors import format_error

    p = _minimal_valid(tmp_path, DUP_CONNECTORS)
    with pytest.raises(ValueError) as ei:
        load_config(p)
    msg = str(ei.value)
    assert msg.startswith(format_error("CONFIG-005"))
    assert "connectors" in msg and "1" in msg and "3" in msg


def test_load_config_stamps_source_path(tmp_path):
    from quirk.config import load_config

    example = os.path.join(ROOT, "config.yaml")
    if not os.path.isfile(example):
        pytest.skip("no config.yaml")
    cfg = load_config(example)
    assert cfg.source_path == os.path.abspath(example)
    assert "source_path" not in {f.name for f in dataclasses.fields(cfg)}


def test_get_vertical_duplicate_warns(tmp_path, monkeypatch, caplog):
    from quirk.config import get_vertical

    p = _minimal_valid(tmp_path, "vertical: healthcare\nvertical: general\n")
    monkeypatch.delenv("QUIRK_VERTICAL", raising=False)
    monkeypatch.setenv("QUIRK_CONFIG_PATH", p)
    with caplog.at_level(logging.WARNING, logger="quirk.config"):
        assert get_vertical() == "general"
    assert any("vertical" in r.getMessage() and r.levelno == logging.WARNING
               for r in caplog.records)


def test_cors_origins_duplicate_warns(tmp_path, monkeypatch, caplog):
    from quirk.config import get_cors_origins

    p = _minimal_valid(tmp_path, DUP_SECURITY)
    monkeypatch.delenv("QUIRK_CORS_ORIGINS", raising=False)
    monkeypatch.setenv("QUIRK_CONFIG_PATH", p)
    with caplog.at_level(logging.WARNING, logger="quirk.config"):
        origins = get_cors_origins()
    assert origins and all(o.startswith("http://") for o in origins)
    msgs = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any("CONFIG-005" in m and "security" in m for m in msgs)


def test_cli_duplicate_key_exits_nonzero(tmp_path):
    p = _minimal_valid(tmp_path, DUP_CONNECTORS)
    r = subprocess.run(
        [sys.executable, "run_scan.py", "--config", p],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert r.returncode != 0
    assert "CONFIG-005" in r.stderr and "connectors" in r.stderr
    assert "Traceback" not in r.stderr
