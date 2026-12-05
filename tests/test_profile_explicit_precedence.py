"""Phase 249 / CFG-03 / D-09 (as amended by A-02): scan profiles never
overwrite a value the operator set, and unset values keep today's numbers."""
from __future__ import annotations

import warnings

import pytest
import yaml

from quirk.config import ScanCfg, config_from_dict, load_config
from quirk.engine.profiles import apply_profile

_BASE = {
    "assessment": {
        "name": "t",
        "data_classification": "internal",
        "report_owner": "tester",
        "timezone": "UTC",
    },
    "scan": {"concurrency": 200, "ports_tls": [443]},
    "targets": {"fqdns": [], "cidrs": [], "include_ips": [], "exclude_ips": []},
    "output": {"directory": "/tmp/quirk-test", "db_path": "/tmp/quirk-test.db"},
}


def _cfg(scan_extra=None):
    raw = {k: (dict(v) if isinstance(v, dict) else v) for k, v in _BASE.items()}
    raw["scan"] = {**_BASE["scan"], **(scan_extra or {})}
    return config_from_dict(raw)


def _values(cfg):
    s = cfg.scan
    return (
        s.fingerprint_concurrency,
        s.tls_concurrency,
        s.ssh_concurrency,
        s.timeouts.fingerprint_seconds,
        s.timeouts.tls_seconds,
        s.timeouts.ssh_seconds,
    )


# ---- Task 1: stamping -----------------------------------------------------

def test_stamp_top_level_and_timeouts_keys():
    cfg = _cfg({"fingerprint_concurrency": 200, "timeouts": {"tls_seconds": 6}})
    s = cfg.scan._user_set_fields
    assert {"fingerprint_concurrency", "timeouts.tls_seconds"} <= s
    assert "tls_concurrency" not in s


def test_stamp_legacy_key_applied_when_no_timeouts_table():
    cfg = _cfg({"tls_timeout_seconds": 7})
    assert "timeouts.tls_seconds" in cfg.scan._user_set_fields


def test_stamp_legacy_key_ignored_when_timeouts_table_present():
    cfg = _cfg({"tls_timeout_seconds": 7, "timeouts": {"ssh_seconds": 5}})
    s = cfg.scan._user_set_fields
    assert "timeouts.tls_seconds" not in s
    assert "timeouts.ssh_seconds" in s


def test_stamp_unknown_timeouts_key_absent():
    cfg = _cfg({"timeouts": {"bogus_seconds": 5, "tls_seconds": 6}})
    s = cfg.scan._user_set_fields
    assert "timeouts.bogus_seconds" not in s
    assert "timeouts.tls_seconds" in s


def test_direct_scancfg_has_empty_set_and_hidden_from_repr_and_eq():
    a = ScanCfg(concurrency=1, ports_tls=[443])
    b = ScanCfg(concurrency=1, ports_tls=[443])
    assert a._user_set_fields == frozenset()
    b._user_set_fields = frozenset({"concurrency"})
    assert "_user_set_fields" not in repr(a)
    assert a == b


# ---- Task 2: precedence ---------------------------------------------------

_PROFILES = [None, "quick", "standard", "deep"]


@pytest.mark.parametrize("profile", _PROFILES)
@pytest.mark.parametrize(
    "scan_extra,idx,expected",
    [
        ({"fingerprint_concurrency": 200}, 0, 200),
        ({"tls_concurrency": 200}, 1, 200),
        ({"ssh_concurrency": 200}, 2, 200),
        ({"timeouts": {"fingerprint_seconds": 4}}, 3, 4),
        ({"timeouts": {"tls_seconds": 5}}, 4, 5),
        ({"timeouts": {"ssh_seconds": 5}}, 5, 5),
    ],
)
def test_explicit_value_survives_profile(profile, scan_extra, idx, expected):
    cfg = _cfg(scan_extra)
    apply_profile(cfg, profile)
    assert _values(cfg)[idx] == expected


@pytest.mark.parametrize(
    "profile,expected",
    [
        (None, (200, 150, 100, 4, 6, 6)),
        ("quick", (300, 150, 100, 3, 6, 6)),
        ("standard", (200, 150, 100, 4, 6, 6)),
        ("deep", (150, 150, 100, 6, 6, 6)),
    ],
)
def test_unset_values_match_today(profile, expected):
    cfg = _cfg()
    apply_profile(cfg, profile)
    assert _values(cfg) == expected


def test_legacy_flat_key_survives_quick():
    cfg = _cfg({"fingerprint_timeout_seconds": 4})
    apply_profile(cfg, "quick")
    assert cfg.scan.timeouts.fingerprint_seconds == 4


def test_safe_mode_still_clamps_explicit_values():
    cfg = _cfg({"tls_concurrency": 200})
    apply_profile(cfg, "standard", safe_mode=True)
    assert cfg.scan.tls_concurrency == 100


def test_dashboard_overlay_value_is_explicit(tmp_path):
    from quirk.dashboard.api.routes.jobs import build_job_config_dict

    d = build_job_config_dict(
        tmp_path,
        "example.com",
        str(tmp_path / "q.db"),
        "confidential",
        scan_overlay={"fingerprint_concurrency": 200},
    )
    p = tmp_path / "job.yaml"
    p.write_text(yaml.safe_dump(d), encoding="utf-8")
    cfg = load_config(str(p))
    apply_profile(cfg, "quick")
    assert cfg.scan.fingerprint_concurrency == 200


@pytest.mark.parametrize("profile", _PROFILES)
def test_no_deprecation_warning(profile):
    cfg = _cfg()
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        apply_profile(cfg, profile)
