"""Pure helpers for the chaos-lab idempotency test (Phase 281, D-14 / D-16).

No pytest and no subprocess here, so the logic is testable without Docker.
"""
from __future__ import annotations

from pathlib import Path

# Cites LAB-09/10/11/14 and 281 review WR-04 (the redis pair). Deliberately
# narrow: only the fixtures Phase 281 repaired. Phase 282 owns the remaining fixtures.
EXPECTED_STATE: dict[str, dict[str, str]] = {
    "postgres-tls": {"postgres-tls": "healthy"},
    "kerberos": {"samba-dc": "healthy"},
    "multihost": {"mh-kdc": "healthy"},
    "redis-tls": {"redis-tls": "healthy"},
    "broker": {"redis-broker": "healthy"},
    "pki": {"mtls-stepca-gateway": "running", "whoami": "running"},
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
