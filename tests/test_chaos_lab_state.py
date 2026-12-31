"""No-Docker tests for tests/chaos_lab_state.py (Phase 281 D-14 / D-16)."""
from __future__ import annotations

from pathlib import Path

import yaml

from tests.chaos_lab_state import (
    EXPECTED_STATE,
    cert_bind_sources,
    state_ok,
    stub_dirs,
)


def _config(root):
    return {
        "services": {
            "postgres-tls": {
                "volumes": [
                    {"type": "bind", "source": str(root / "certs" / "postgres-tls.key")},
                    {"type": "bind", "source": str(root / "certs" / "postgres-tls.crt")},
                    {"type": "bind", "source": str(root / "conf" / "pg.conf")},
                    {"type": "bind", "source": "/etc/ssl/outside.pem"},
                    {"type": "volume", "source": "pgdata.key"},
                ]
            }
        }
    }


def test_cert_bind_sources_filters(tmp_path):
    got = cert_bind_sources(_config(tmp_path), tmp_path)
    assert got == [
        str(tmp_path / "certs" / "postgres-tls.crt"),
        str(tmp_path / "certs" / "postgres-tls.key"),
    ]


def test_cert_bind_sources_empty_config(tmp_path):
    assert cert_bind_sources({}, tmp_path) == []


def test_stub_dirs_flags_directory_negative_control(tmp_path):
    stub = tmp_path / "postgres-tls.key"
    stub.mkdir()
    good = tmp_path / "ok.crt"
    good.write_text("x")
    missing = tmp_path / "missing.pem"
    assert stub_dirs([str(stub), str(good), str(missing)]) == [str(stub), str(missing)]


def test_stub_dirs_passes_real_file(tmp_path):
    f = tmp_path / "a.key"
    f.write_text("k")
    assert stub_dirs([str(f)]) == []


def test_state_ok_rejects_bad_states():
    assert state_ok("healthy", "running", "healthy")
    assert state_ok("running", "running", "")
    assert not state_ok("healthy", "running", "starting")
    assert not state_ok("healthy", "running", "unhealthy")
    assert not state_ok("running", "exited", "")
    assert not state_ok("healthy", "exited", "")


def test_expected_state_covers_phase_profiles():
    assert set(EXPECTED_STATE) == {
        "postgres-tls",
        "kerberos",
        "multihost",
        "pki",
        "redis-tls",
        "broker",
        "kafka-tls",
        "fuzz-target",
        "dnssec",
    }


def test_expected_state_matches_compose():
    """281 review IN-03: a renamed profile or service must not silently drop its state check."""
    compose = (
        Path(__file__).resolve().parent.parent
        / "quantum-chaos-enterprise-lab"
        / "docker-compose.yml"
    )
    services = yaml.safe_load(compose.read_text(encoding="utf-8"))["services"]
    for profile, expected in EXPECTED_STATE.items():
        assert expected, f"{profile} expects nothing"
        for name, want in expected.items():
            assert name in services, f"{profile}: no compose service {name}"
            assert profile in (services[name].get("profiles") or []), (
                f"{name} is not in compose profile {profile}"
            )
            assert want in ("healthy", "running"), want
            if want == "healthy":
                assert services[name].get("healthcheck"), f"{name} has no healthcheck"
