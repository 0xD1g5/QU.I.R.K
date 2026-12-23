"""Phase 266 D-14: console_tls_designated_ports reads the console's
``scan.tls_designated_ports`` with the exact path rule of
``load_console_calibration`` and never raises."""
from __future__ import annotations

import logging
import os

import pytest

from quirk.intelligence.calibration import load_console_calibration
from quirk.util import server_config
from quirk.util.server_config import console_tls_designated_ports


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("QUIRK_CONFIG_PATH", raising=False)
    with server_config._designated_ports_lock:
        server_config._designated_ports_memo.clear()
    yield


def _write(path, text):
    path.write_text(text, encoding="utf-8")
    return str(path)


def _cfg(ports, profile="balanced"):
    return (
        f"intelligence:\n  calibration_profile: {profile}\n"
        f"scan:\n  tls_designated_ports: {ports}\n"
    )


def test_explicit_path(tmp_path):
    p = _write(tmp_path / "c.yaml", _cfg("[8444, 9443]"))
    assert console_tls_designated_ports(p) == [8444, 9443]


def test_env_path(tmp_path, monkeypatch):
    p = _write(tmp_path / "env.yaml", _cfg("[8555]"))
    monkeypatch.setenv("QUIRK_CONFIG_PATH", p)
    assert console_tls_designated_ports() == [8555]


def test_cwd_config_when_db_pairs(tmp_path, monkeypatch):
    _write(tmp_path / "config.yaml", _cfg("[8666]"))
    monkeypatch.chdir(tmp_path)
    assert console_tls_designated_ports() == [8666]


def test_cwd_config_not_read_for_unpaired_db(tmp_path, monkeypatch):
    _write(tmp_path / "config.yaml", _cfg("[8666]"))
    monkeypatch.chdir(tmp_path)
    other = tmp_path / "elsewhere" / "other.db"
    other.parent.mkdir()
    other.write_bytes(b"")
    assert console_tls_designated_ports(db_path=str(other)) == []


@pytest.mark.parametrize("case", ["explicit", "env", "cwd", "unpaired"])
def test_path_rule_parity_with_calibration(case, tmp_path, monkeypatch):
    """The resolver reads the same file load_console_calibration reads."""
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    _write(cwd / "config.yaml", _cfg("[7001]", profile="strict"))
    env_p = _write(tmp_path / "env.yaml", _cfg("[7002]", profile="lenient"))
    exp_p = _write(tmp_path / "exp.yaml", _cfg("[7003]", profile="balanced"))
    monkeypatch.chdir(cwd)
    kwargs = {}
    if case == "explicit":
        monkeypatch.setenv("QUIRK_CONFIG_PATH", env_p)
        kwargs = {"config_path": exp_p}
    elif case == "env":
        monkeypatch.setenv("QUIRK_CONFIG_PATH", env_p)
    elif case == "unpaired":
        db = tmp_path / "x.db"
        db.write_bytes(b"")
        kwargs = {"db_path": str(db)}
    profile, _w, from_config = load_console_calibration(**kwargs)
    ports = console_tls_designated_ports(**kwargs)
    expected = {
        "explicit": ("balanced", [7003]),
        "env": ("lenient", [7002]),
        "cwd": ("strict", [7001]),
        "unpaired": (None, []),
    }[case]
    if expected[0] is None:
        assert from_config is False
    else:
        assert from_config is True and profile == expected[0]
    assert ports == expected[1]


def test_missing_file(tmp_path):
    assert console_tls_designated_ports(str(tmp_path / "nope.yaml")) == []


def test_not_a_mapping(tmp_path):
    assert console_tls_designated_ports(_write(tmp_path / "l.yaml", "- 1\n- 2\n")) == []


def test_bad_yaml(tmp_path):
    assert console_tls_designated_ports(_write(tmp_path / "b.yaml", "scan: [\n")) == []


def test_duplicate_key_warns_and_empty(tmp_path, caplog):
    p = _write(tmp_path / "d.yaml", "scan:\n  tls_designated_ports: [8444]\nscan:\n  timeout: 1\n")
    with caplog.at_level(logging.WARNING, logger="quirk.util.server_config"):
        assert console_tls_designated_ports(p) == []
    assert any("repeated key" in r.getMessage() for r in caplog.records)


def test_key_absent(tmp_path):
    p = _write(tmp_path / "a.yaml", "scan:\n  timeout: 3\n")
    assert console_tls_designated_ports(p) == []


def test_scan_not_mapping(tmp_path):
    assert console_tls_designated_ports(_write(tmp_path / "s.yaml", "scan: 5\n")) == []


@pytest.mark.parametrize("bad", ['["x"]', "[70000]"])
def test_bad_ports_warn_and_empty(bad, tmp_path, caplog):
    p = _write(tmp_path / "bad.yaml", f"scan:\n  tls_designated_ports: {bad}\n")
    with caplog.at_level(logging.WARNING, logger="quirk.util.server_config"):
        assert console_tls_designated_ports(p) == []
    assert any("tls_designated_ports" in r.getMessage() for r in caplog.records)


def test_memo_parses_once_and_reparses_on_change(tmp_path, monkeypatch):
    p = tmp_path / "m.yaml"
    _write(p, _cfg("[8444]"))
    calls = []
    real = server_config.safe_load_strict

    def spy(fh):
        calls.append(1)
        return real(fh)

    monkeypatch.setattr(server_config, "safe_load_strict", spy)
    assert console_tls_designated_ports(str(p)) == [8444]
    assert console_tls_designated_ports(str(p)) == [8444]
    assert len(calls) == 1
    _write(p, _cfg("[8444, 18443]"))
    st = os.stat(p)
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000))
    assert console_tls_designated_ports(str(p)) == [8444, 18443]
    assert len(calls) == 2


def test_returns_fresh_copy(tmp_path):
    p = _write(tmp_path / "c.yaml", _cfg("[8444]"))
    first = console_tls_designated_ports(p)
    first.append(1)
    assert console_tls_designated_ports(p) == [8444]
