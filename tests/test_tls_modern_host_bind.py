"""tls-modern's host-443 address is configurable, all-addresses by default.

Ledger 261222-ci-chaos-lab-runner-port-443-held. Some GitHub runner VMs start
``/opt/hca/outbound-proxy`` mid-job listening on 127.0.0.2:443. A compose
``"443:443"`` publish asks for 0.0.0.0:443, which Linux refuses while any
single address holds 443, so every 443-needing profile in that shard failed
``test_profile_re_up_is_idempotent``. Named by the PORT DIAGNOSTICS capture
(PR #138) on main run 51600321420.

The fix publishes ``${TLS_MODERN_HOST_BIND:-0.0.0.0}:443:443`` and sets the
variable to 127.0.0.1 in the Linux Full Suite job only. Two specific loopback
addresses can each hold 443, so the lab no longer collides with the proxy.
These tests pin both halves: an operator's lab still publishes on every
address, and CI still narrows it.
"""
from __future__ import annotations

from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
LAB = REPO / "quantum-chaos-enterprise-lab"
COMPOSE = LAB / "docker-compose.yml"
WORKFLOW = REPO / ".github" / "workflows" / "python-ci.yml"

EXPECTED_PUBLISH = "${TLS_MODERN_HOST_BIND:-0.0.0.0}:443:443"


def _host_443_publishes() -> dict[str, list[str]]:
    services = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]
    found: dict[str, list[str]] = {}
    for name, svc in services.items():
        for entry in svc.get("ports") or []:
            parts = str(entry).split("/")[0].split(":")
            if len(parts) >= 2 and parts[-2] == "443":
                found.setdefault(name, []).append(str(entry))
    return found


def test_tls_modern_is_the_only_host_443_publish() -> None:
    # A second service on host 443 would need the same treatment.
    assert set(_host_443_publishes()) == {"tls-modern"}


def test_tls_modern_publish_defaults_to_all_addresses() -> None:
    assert _host_443_publishes()["tls-modern"] == [EXPECTED_PUBLISH]


def _full_suite_step_env() -> dict:
    jobs = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    for job in jobs.values():
        for step in job.get("steps") or []:
            if step.get("name") == "Run full test suite" and "pytest -q -m" in str(
                step.get("run", "")
            ):
                return step.get("env") or {}
    raise AssertionError("Linux Full Suite 'Run full test suite' step not found")


def test_ci_full_suite_binds_tls_modern_to_loopback() -> None:
    assert _full_suite_step_env().get("TLS_MODERN_HOST_BIND") == "127.0.0.1"


def test_lab_sh_help_documents_the_variable() -> None:
    text = (LAB / "lab.sh").read_text(encoding="utf-8")
    assert "TLS_MODERN_HOST_BIND" in text
