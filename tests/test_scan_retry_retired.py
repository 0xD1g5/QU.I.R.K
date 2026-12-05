"""Phase 249 D-03/D-04: scan.retry is retired but still loads, with a named warning."""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from quirk.config import config_from_dict
from tests.cli_helpers import run_fork_safe

REPO_ROOT = Path(__file__).resolve().parent.parent
SENTINEL = 987654


def _raw(scan_block: dict) -> dict:
    return {
        "assessment": {
            "name": "test",
            "data_classification": "internal",
            "report_owner": "owner",
            "timezone": "UTC",
        },
        "scan": {"concurrency": 4, "ports_tls": [443], **scan_block},
        "targets": {},
        "connectors": {},
        "output": {"directory": "/tmp", "db_path": "/tmp/q.db"},
    }


def _warnings(caplog):
    return [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]


def test_retry_keys_warn_sorted(caplog):
    with caplog.at_level(logging.WARNING, logger="quirk.config"):
        config_from_dict(_raw({"retry": {"retry_count": 3, "backoff_max_seconds": 5}}))
    msgs = [m for m in _warnings(caplog) if "scan.retry" in m]
    assert msgs == [
        "'scan.retry.backoff_max_seconds' has no effect and will be removed",
        "'scan.retry.retry_count' has no effect and will be removed",
    ]


def test_no_retry_no_warning(caplog):
    with caplog.at_level(logging.WARNING, logger="quirk.config"):
        config_from_dict(_raw({}))
    assert not [m for m in _warnings(caplog) if "scan.retry" in m]


def test_non_mapping_retry_warns_once(caplog):
    with caplog.at_level(logging.WARNING, logger="quirk.config"):
        config_from_dict(_raw({"retry": 7}))
    assert [m for m in _warnings(caplog) if "scan.retry" in m] == [
        "'scan.retry' has no effect and will be removed"
    ]


def test_value_never_logged(caplog):
    with caplog.at_level(logging.WARNING, logger="quirk.config"):
        config_from_dict(_raw({"retry": {"retry_count": SENTINEL}}))
    assert str(SENTINEL) not in caplog.text


def test_scancfg_has_no_retry_attribute():
    cfg = config_from_dict(_raw({"retry": {"retry_count": 3}}))
    assert not hasattr(cfg.scan, "retry")


def test_unknown_timeouts_key_warns(caplog):
    with caplog.at_level(logging.WARNING, logger="quirk.config"):
        cfg = config_from_dict(
            _raw({"timeouts": {"tls_seconds": 6, "bogus_seconds": 3}})
        )
    assert cfg.scan.timeouts.tls_seconds == 6
    assert [m for m in _warnings(caplog) if "bogus_seconds" in m] == [
        "'bogus_seconds' is not a recognized scan.timeouts option — ignored"
    ]


def test_warning_reaches_stderr_in_fresh_interpreter(tmp_path):
    import yaml

    path = tmp_path / "c.yaml"
    path.write_text(yaml.safe_dump(_raw({"retry": {"retry_count": 3}})))
    # fork-safe spawn (no cwd=, close_fds=False): put the repo on PYTHONPATH
    # instead of chdir-ing into it.
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(REPO_ROOT)] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])
    )
    proc = run_fork_safe(
        [
            sys.executable,
            "-c",
            "import sys, run_scan; from quirk.config import load_config; load_config(sys.argv[1])",
            str(path),
        ],
        timeout=120,
        env=env,
    )
    assert "'scan.retry.retry_count' has no effect and will be removed" in proc.stderr, (
        proc.stdout + proc.stderr
    )
