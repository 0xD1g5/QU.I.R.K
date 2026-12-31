"""Static gates on the Phase 282 fixture configs (ORACLE-01, ORACLE-04, D-05).

No Docker: each test reads a lab config or the compose file and fails when the
fixture would stop serving what its oracle says. The live proof is the slow
idempotency case plus the scans recorded in the phase evidence.
"""
from __future__ import annotations

import re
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


# --- core tls-modern (ORACLE-02, D-06) -------------------------------------------

_SHARED_MODERN = _LAB / "nginx" / "modern" / "nginx.conf"
# sha256 of nginx/modern/nginx.conf at 55debfa6b. Four compose services and two
# distributed targets mount this file; Phase 283 owns their oracles, so it stays
# as it was while core tls-modern moves to its own config.
_SHARED_MODERN_SHA256 = "986b59ed0d3dd1712bc9e4e3d00d9163674198d3cf43bc4a1b226478f4a4a1a7"
_CORE_MODERN = _LAB / "nginx" / "core-modern" / "nginx.conf"


def test_shared_modern_nginx_conf_is_unchanged():
    import hashlib

    digest = hashlib.sha256(_SHARED_MODERN.read_bytes()).hexdigest()
    assert digest == _SHARED_MODERN_SHA256, digest


def test_tls_modern_mounts_its_own_config():
    volumes = [str(v) for v in _services()["tls-modern"]["volumes"]]
    assert any(v.startswith("./nginx/core-modern/nginx.conf:") for v in volumes), volumes
    assert not any("nginx/modern/nginx.conf" in v for v in volumes), volumes


def test_core_modern_config_serves_ecdhe_and_aead_only():
    text = _CORE_MODERN.read_text(encoding="utf-8")
    protocols = [ln for ln in text.splitlines() if ln.strip().startswith("ssl_protocols")]
    assert len(protocols) == 1 and protocols[0].strip() == "ssl_protocols TLSv1.2 TLSv1.3;", protocols
    ciphers = [ln for ln in text.splitlines() if ln.strip().startswith("ssl_ciphers")]
    assert len(ciphers) == 1, ciphers
    suites = ciphers[0].strip().rstrip(";").split()[1].split(":")
    assert "ECDHE-RSA-AES256-GCM-SHA384" in suites, suites
    for suite in suites:
        assert suite.startswith("ECDHE-"), suite
        assert suite.endswith(("GCM-SHA384", "GCM-SHA256", "CHACHA20-POLY1305")), suite


# --- mtls-stepca-gateway on 17443 (ORACLE-03, D-07) --------------------------------

_CLOUD_GATEWAYS = ("localstack-tls", "azurite-blob-tls", "azurite-queue-tls", "azurite-table-tls")


def _command_text(name: str) -> str:
    return "\n".join(str(part) for part in _services()[name]["command"])


def test_mtls_stepca_gateway_has_no_reject_default_server():
    # tls_scanner.py sends no SNI for an IP target, so a default server that
    # rejects handshakes without SNI makes every IP-target scan fail.
    assert "ssl_reject_handshake" not in _command_text("mtls-stepca-gateway")


def test_mtls_stepca_gateway_has_one_tls_server_and_requires_client_certs():
    text = _command_text("mtls-stepca-gateway")
    assert text.count("listen 443 ssl") == 1, text
    assert "ssl_verify_client on;" in text


def test_cloud_gateways_keep_their_reject_server_out_of_scope_control():
    for name in _CLOUD_GATEWAYS:
        assert "ssl_reject_handshake" in _command_text(name), name


# --- fuzz-target-tls (ORACLE-06, D-10) ---------------------------------------------


def test_fuzz_target_tls_service_is_in_the_fuzz_target_profile():
    svc = _services()["fuzz-target-tls"]
    assert svc["profiles"] == ["fuzz-target"]
    assert svc["ports"] == ["20143:443"]


def test_fuzz_target_tls_restarts_with_its_upstream():
    dep = _services()["fuzz-target-tls"]["depends_on"]["fuzz-target"]
    assert dep["condition"] == "service_started"
    assert dep["restart"] is True


def test_fuzz_target_tls_config_is_deliberately_weak_and_uses_its_own_cert():
    svc = _services()["fuzz-target-tls"]
    mounts = [str(v) for v in svc["volumes"]]
    assert any(m.startswith("./fuzz-target/tls/nginx.conf:") for m in mounts), mounts
    text = (_LAB / "fuzz-target" / "tls" / "nginx.conf").read_text(encoding="utf-8")
    assert "NULL-SHA256" in text
    assert "TLSv1.1" in text
    assert "fuzz-target.crt" in text and "fuzz-target.key" in text
    assert "legacy." not in text
    assert "proxy_pass http://fuzz-target:8000" in text
    for m in mounts:
        assert "fuzz-target.crt" in m or "fuzz-target.key" in m or "nginx.conf" in m, m
    assert any("fuzz-target.crt" in m for m in mounts) and any("fuzz-target.key" in m for m in mounts)


def test_fuzz_target_app_service_keeps_its_port_and_stays_http():
    svc = _services()["fuzz-target"]
    assert svc["ports"] == ["20100:8000"]


def test_documented_fuzz_config_lists_the_tls_port_host_before_localhost(tmp_path):
    """The CLI fuzzes https://<first target host>, so the order is load-bearing (D-10)."""
    from quirk.config import load_config

    guide = (_ROOT / "docs" / "chaos-lab.md").read_text(encoding="utf-8")
    section = guide[guide.index("### 3.21 fuzz-target Profile"):]
    section = section[: section.find("\n### ", 10)]
    match = re.search(r"```yaml\n# config-fuzz.yaml\n(.*?)```", section, re.DOTALL)
    assert match, "section 3.21 has no `# config-fuzz.yaml` yaml block"
    path = tmp_path / "c.yaml"
    path.write_text(match.group(1), encoding="utf-8")
    cfg = load_config(str(path))
    assert list(cfg.targets.fqdns) == ["localhost:20143", "localhost"]
    assert 20143 in cfg.scan.ports_tls
    command = re.search(r"```bash\n(?:export [^\n]*\n)?(REQUESTS_CA_BUNDLE=[^\n]*quirk --config config-fuzz\.yaml[^\n]*)\n```", section)
    assert command, "section 3.21 has no documented fuzz command"
    for flag in ("--fuzz", "--fuzz-jwt-alg-confusion", "--auth-bearer LABTOK", "--allow-internal-targets"):
        assert flag in command.group(1), flag
