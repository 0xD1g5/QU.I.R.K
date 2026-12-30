"""Compose wiring pins for the chaos lab bring-up fixes (Docker-free).

Phase 281 / LAB-09, LAB-10, LAB-14 (decisions D-01, D-07, D-13):

* postgres-tls reports healthy only when database ``chaos`` answers a query
  (``pg_isready`` checks the postmaster only, and passes on a volume that is
  missing the database).
* postgres-tls installs its TLS key as postgres:postgres 0600 before the
  server starts, so the host file owner uid does not matter.
* redis-tls and redis-broker do the same as redis:redis (281 review WR-04): the
  image entrypoint drops to ``redis``, which cannot read a key owned by the host user.
* the ``pki`` profile starts ``whoami`` itself and the gateway waits for it.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
LAB = REPO / "quantum-chaos-enterprise-lab"
COMPOSE = LAB / "docker-compose.yml"
PG_CONF = REPO / "labs" / "postgres-tls" / "postgresql.conf"

KEY_DEST = "/var/lib/postgresql/postgres-tls.key"
EXPECTED_COMMAND = [
    "sh",
    "-c",
    "install -o postgres -g postgres -m 0600 /staging/postgres-tls.key "
    f"{KEY_DEST} && exec docker-entrypoint.sh postgres "
    "-c config_file=/etc/postgresql/postgresql.conf",
]


def _services() -> dict:
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]


def test_postgres_tls_healthcheck_queries_database() -> None:
    test = _services()["postgres-tls"]["healthcheck"]["test"]
    text = " ".join(test)
    assert "psql -U chaos -d chaos -tAc" in text
    assert "pg_isready" not in text


def test_postgres_tls_installs_key_before_start() -> None:
    svc = _services()["postgres-tls"]
    assert svc["command"] == EXPECTED_COMMAND
    volumes = [str(v) for v in svc["volumes"]]
    assert any(v.endswith(":/staging/postgres-tls.key:ro") for v in volumes)
    assert not any(f":{KEY_DEST}" in v for v in volumes)
    conf = PG_CONF.read_text(encoding="utf-8")
    ssl_key_lines = [
        ln.split("=", 1)[1].split("#")[0].strip().strip("'\"")
        for ln in conf.splitlines()
        if ln.strip().startswith("ssl_key_file")
    ]
    assert ssl_key_lines == [KEY_DEST]
    install_dest = EXPECTED_COMMAND[2].split("&&")[0].split()[-1]
    assert install_dest == ssl_key_lines[0]


def test_pki_profile_starts_whoami_before_gateway() -> None:
    services = _services()
    assert "pki" in services["whoami"]["profiles"]
    depends = services["mtls-stepca-gateway"]["depends_on"]
    assert depends["whoami"]["condition"] == "service_started"


@pytest.mark.parametrize(
    ("service", "key", "conf"),
    [
        ("redis-tls", "redis-tls.key", REPO / "labs" / "redis-tls" / "redis.conf"),
        ("redis-broker", "redis.key", REPO / "labs" / "broker" / "redis" / "redis.conf"),
    ],
)
def test_redis_installs_key_before_start(service: str, key: str, conf: Path) -> None:
    svc = _services()[service]
    dest = f"/etc/redis/certs/{key}"
    assert svc["command"] == [
        "sh",
        "-c",
        f"install -o redis -g redis -m 0600 /staging/{key} {dest} "
        "&& exec docker-entrypoint.sh redis-server /etc/redis/redis.conf",
    ]
    volumes = [str(v) for v in svc["volumes"]]
    assert any(v.endswith(f"/{key}:/staging/{key}:ro") for v in volumes)
    assert not any(f":{dest}" in v for v in volumes)
    key_lines = [
        ln.split()[1]
        for ln in conf.read_text(encoding="utf-8").splitlines()
        if ln.startswith("tls-key-file")
    ]
    assert key_lines == [dest]
