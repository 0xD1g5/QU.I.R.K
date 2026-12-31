"""Pure helpers for the chaos-lab tests (Phase 281, D-14 / D-16).

No pytest and no subprocess here, so the logic is testable without Docker.
"""
from __future__ import annotations

import shutil
from pathlib import Path

_LAB_NAME = "quantum-chaos-enterprise-lab"
_LAB_DIR = Path(__file__).resolve().parent.parent / _LAB_NAME

# Cites LAB-09/10/11/14 and 281 review WR-04 (redis, kafka, rabbitmq). Deliberately
# narrow: the fixtures Phase 281 repaired, plus fuzz-target (Phase 282 D-10). Phase 282 owns the rest.
EXPECTED_STATE: dict[str, dict[str, str]] = {
    "postgres-tls": {"postgres-tls": "healthy"},
    "kerberos": {"samba-dc": "healthy"},
    "multihost": {"mh-kdc": "healthy"},
    "redis-tls": {"redis-tls": "healthy"},
    "kafka-tls": {"kafka-tls": "healthy"},
    "broker": {
        "kafka-broker": "healthy",
        "rabbitmq-broker": "healthy",
        "redis-broker": "healthy",
    },
    "pki": {"mtls-stepca-gateway": "running", "whoami": "running"},
    # `up -d` exits 0 even when nginx dies a second later, so the front is checked too.
    "fuzz-target": {"fuzz-target": "running", "fuzz-target-tls": "running"},
    # Phase 282 D-11: the original single-server DNSSEC lab plus the split servers and their prober.
    "dnssec": {
        "bind9-dnssec": "healthy",
        "dnssec-parent": "healthy",
        "dnssec-child": "healthy",
        "dnssec-resolver": "healthy",
        "dnssec-prober": "running",
    },
}

_CERT_SUFFIXES = (".key", ".crt", ".pem")


def state_ok(expected: str, status: str, health: str) -> bool:
    """True when a container meets its expectation.

    ``healthy`` compares the health field; ``running`` compares the status
    field.
    """
    if expected == "healthy":
        return health == "healthy"
    if expected == "running":
        return status == "running"
    return False


def cert_bind_sources(config: dict, repo_root: Path) -> list[str]:
    """Bind-mount sources under repo_root that end .key, .crt or .pem."""
    root = Path(repo_root).resolve()
    found: set[str] = set()
    for svc in (config.get("services") or {}).values():
        for vol in svc.get("volumes") or []:
            if not isinstance(vol, dict) or vol.get("type") != "bind":
                continue
            src = vol.get("source")
            if not src or not str(src).endswith(_CERT_SUFFIXES):
                continue
            try:
                Path(src).resolve().relative_to(root)
            except ValueError:
                continue
            found.add(str(src))
    return sorted(found)


def stub_dirs(paths: list[str]) -> list[str]:
    """Paths that are not regular files (a Docker-created stub dir, or missing)."""
    return [p for p in paths if not Path(p).is_file()]


def copy_lab(root: Path) -> Path:
    """Copy what ``lab.sh`` needs to run into ``root`` and return the copied lab dir.

    lab.sh writes certificates into its own ``certs/`` and into ``../labs``, so
    running a copy keeps generated files out of the checkout (281 review WR-02).
    ``.env`` is not copied: lab.sh reads it from the working directory.
    """
    lab = Path(root) / _LAB_NAME
    (lab / "scripts").mkdir(parents=True)
    for rel in ("lab.sh", "docker-compose.yml", "scripts/gen_lab_certs.sh"):
        shutil.copy2(_LAB_DIR / rel, lab / rel)
    return lab
