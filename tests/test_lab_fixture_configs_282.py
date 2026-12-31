"""Static gates on the Phase 282 fixture configs (ORACLE-01, ORACLE-04, D-05).

No Docker: each test reads a lab config or the compose file and fails when the
fixture would stop serving what its oracle says. The live proof is the slow
idempotency case plus the scans recorded in the phase evidence.
"""
from __future__ import annotations

from pathlib import Path

import yaml

_ROOT = Path(__file__).resolve().parent.parent
_LAB = _ROOT / "quantum-chaos-enterprise-lab"
_COMPOSE = _LAB / "docker-compose.yml"


def _services() -> dict:
    return yaml.safe_load(_COMPOSE.read_text(encoding="utf-8"))["services"]


def _props(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        out[key.strip()] = value.strip()
    return out


# --- kafka-tls (ORACLE-01, D-03) -------------------------------------------------


def test_kafka_tls_mount_target_is_the_path_the_image_reads():
    volumes = _services()["kafka-tls"]["volumes"]
    targets = [str(v).split(":")[1] for v in volumes if "server.properties" in str(v)]
    assert targets == ["/mnt/shared/config/server.properties"], targets


def test_kafka_tls_properties_follow_the_working_twin():
    props = _props(_ROOT / "labs" / "kafka-tls" / "server.properties")
    assert props.get("config.providers.dir.class", "").endswith("DirectoryConfigProvider")
    assert "CONTROLLER:PLAINTEXT" in props["listener.security.protocol.map"].split(",")
    assert props["inter.broker.listener.name"] == "PLAINTEXT"
    assert "SSL://:9093" in props["listeners"].split(",")
    assert props["ssl.keystore.key"].startswith("${dir:")
    assert props["ssl.keystore.certificate.chain"].startswith("${dir:")


def test_kafka_tls_healthcheck_probes_the_tls_listener():
    test = " ".join(_services()["kafka-tls"]["healthcheck"]["test"])
    assert "s_client" in test and "9093" in test, test


def test_kafka_tls_is_in_the_state_check():
    from tests.chaos_lab_state import EXPECTED_STATE

    assert EXPECTED_STATE.get("kafka-tls") == {"kafka-tls": "healthy"}
