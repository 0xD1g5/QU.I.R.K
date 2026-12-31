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


# --- Redis (ORACLE-04, D-04) -----------------------------------------------------

# Suites measured as accepted by the pinned image (Phase 282, 2026-12-30): a scan of
# 39380 and 26380 enumerated exactly these two, and the image refuses to start with
# only DES-CBC3-SHA ("Failed to configure ciphers"). Measure again when the tag moves.
_REDIS_IMAGE_TAG = "redis:7.4.1-alpine"
_REDIS_ACCEPTED_SUITES = {"AES128-SHA", "AES256-SHA"}
_REDIS_CONFS = (
    _ROOT / "labs" / "redis-tls" / "redis.conf",
    _ROOT / "labs" / "broker" / "redis" / "redis.conf",
)


def _tls_ciphers(path: Path) -> list[str]:
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("tls-ciphers"):
            return line.split(None, 1)[1].strip().strip('"').split(":")
    raise AssertionError(f"{path} has no tls-ciphers line")


def test_redis_images_are_the_measured_tag():
    services = _services()
    for name in ("redis-tls", "redis-broker"):
        assert services[name]["image"] == _REDIS_IMAGE_TAG, (
            f"{name} pins another Redis tag; measure the accepted suites again"
        )


def test_redis_confs_list_only_suites_the_image_offers():
    bad = []
    for conf in _REDIS_CONFS:
        suites = _tls_ciphers(conf)
        assert suites, conf
        if "DES-CBC3-SHA" in suites or not set(suites) <= _REDIS_ACCEPTED_SUITES:
            bad.append(f"{conf.relative_to(_ROOT)} lists {suites} (DES-CBC3-SHA is not offered)")
    assert not bad, bad


def test_rabbitmq_still_lists_3des_control():
    text = (_ROOT / "labs" / "broker" / "rabbitmq" / "rabbitmq.conf").read_text(encoding="utf-8")
    assert "DES-CBC3-SHA" in text


def test_no_lab_text_lists_3des_in_a_redis_cipher_set():
    """No lab text repeats the old Redis list `DES-CBC3-SHA:AES128-SHA:AES256-SHA`."""
    files = [
        *(_ROOT / "labs").rglob("*.md"),
        *(_ROOT / "labs").rglob("redis.conf"),
        *_LAB.glob("*.md"),
        _COMPOSE,
        _ROOT / "docs" / "chaos-lab.md",
    ]
    bad = []
    for path in files:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "DES-CBC3-SHA:AES128-SHA" in line or "3DES+RSA" in line:
                bad.append(f"{path.relative_to(_ROOT)}:{n}")
    assert not bad, bad


# --- postgres-tls (D-05, D-13) ---------------------------------------------------

_ORACLE = _LAB / "expected_results_v4.md"
_PG = _ROOT / "labs" / "postgres-tls"


def _section(text: str, start: str, end: str) -> str:
    i = text.index(start)
    return text[i : text.index(end, i + len(start))]


def test_postgres_tls_has_no_unused_pg_hba_mount():
    volumes = [str(v) for v in _services()["postgres-tls"]["volumes"]]
    assert not [v for v in volumes if "pg_hba" in v], volumes
    conf = (_PG / "postgresql.conf").read_text(encoding="utf-8")
    assert "hba_file" not in conf
    assert not (_PG / "pg_hba.conf").exists()


def test_postgres_tls_oracle_states_plaintext_connections_allowed():
    section = _section(
        _ORACLE.read_text(encoding="utf-8"), "## Profile: postgres-tls", "## Profile: redis-tls"
    )
    assert "plaintext-connections-allowed" in section
    rows = [ln for ln in section.splitlines() if ln.startswith("|") and "ssl-enforced" in ln]
    assert not rows, rows
    assert "Scanner: sslyze" not in section


def test_no_postgres_text_claims_an_sslyze_probe_as_current():
    compose = _COMPOSE.read_text(encoding="utf-8")
    block = _section(compose, "# ── Phase 89 / LAB-01 — postgres-tls", "# ── Phase 89 / LAB-02")
    hits = [
        name
        for name, text in (
            ("compose postgres-tls block", block),
            ("labs/postgres-tls/README.md", (_PG / "README.md").read_text(encoding="utf-8")),
            ("labs/postgres-tls/postgresql.conf", (_PG / "postgresql.conf").read_text(encoding="utf-8")),
            (
                "docs/chaos-lab.md 3.27",
                _section(
                    (_ROOT / "docs" / "chaos-lab.md").read_text(encoding="utf-8"),
                    "### 3.27 postgres-tls",
                    "### 3.28",
                ),
            ),
        )
        if "ProtocolWithOpportunisticTlsEnum.POSTGRES" in text or "dedicated target for sslyze" in text
    ]
    assert not hits, hits
