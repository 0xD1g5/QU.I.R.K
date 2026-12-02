"""Split one pytest session into N disjoint CI shards (ledger 261202-ci-linux-full-suite-48-min-blocks-every-pr).

The `Linux Full Suite` CI job ran every test in one 46-minute process. It now runs as N matrix
shards, each started with ``QUIRK_CI_SHARD=<i>/<N>`` (1-based). Every shard collects the same full
test set, keeps only the items assigned to it, and writes a manifest naming the full collected set
and the items it kept. The `Linux Full Suite` gate job (scripts/ci_shard_gate.py) then proves the
shards together ran every collected item exactly once. A shard that silently ran fewer tests fails
that gate, so sharding can never make the check green while dropping tests.

Assignment is a pure function of the collected node ids and the committed weights file, so every
shard computes the same split without talking to the others:

* The unit of assignment is a test file, so module- and class-scoped fixtures stay in one process.
  Files in ``NODE_SPLIT_FILES`` are split per node instead: their parametrized cases are
  independent and each is expensive (tests/test_chaos_lab_idempotency.py is ~50% of the suite).
* Units are placed largest-first on the least-loaded shard (LPT), using seconds from
  ``ci_shard_weights.json`` (regenerate with ``python -m scripts.ci_shard_gate weights
  <pytest-junit.xml>``). A stale or missing weight only changes the balance, never correctness.

Without ``QUIRK_CI_SHARD`` nothing changes: every local run keeps all items. The variables are
removed from os.environ when tests/conftest.py loads (``claim_env``), so a pytest that a test starts
itself never shards.
"""
from __future__ import annotations

import hashlib
import heapq
import json
import os
import re
from pathlib import Path

SHARD_ENV = "QUIRK_CI_SHARD"
MANIFEST_ENV = "QUIRK_CI_SHARD_MANIFEST"
WEIGHTS_FILE = Path(__file__).resolve().parent / "ci_shard_weights.json"
NODE_SPLIT_FILES = ("tests/test_chaos_lab_idempotency.py",)
DEFAULT_NODE_SECONDS = 0.2

_SHARD_RE = re.compile(r"^([1-9][0-9]*)/([1-9][0-9]*)$")


def parse_shard(value: str | None) -> tuple[int, int] | None:
    """Return (index, count), 1-based, or None when sharding is off. Malformed values raise."""
    if value is None or value.strip() == "":
        return None
    m = _SHARD_RE.match(value.strip())
    if not m:
        raise ValueError(f"{SHARD_ENV}={value!r} is not '<i>/<N>'")
    index, count = int(m.group(1)), int(m.group(2))
    if index > count:
        raise ValueError(f"{SHARD_ENV}={value!r}: shard index is above the shard count")
    return index, count


def unit_of(nodeid: str) -> str:
    path = nodeid.split("::", 1)[0]
    return nodeid if path in NODE_SPLIT_FILES else path


def load_weights(path: Path = WEIGHTS_FILE) -> dict[str, float]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    return {str(k): float(v) for k, v in data.get("seconds", {}).items()}


def assign(nodeids: list[str], count: int, weights: dict[str, float]) -> dict[str, int]:
    """Map each unit to a 0-based shard. Deterministic for a given set of node ids."""
    nodes_per_unit: dict[str, int] = {}
    for nid in nodeids:
        u = unit_of(nid)
        nodes_per_unit[u] = nodes_per_unit.get(u, 0) + 1
    sized = sorted(
        ((weights.get(u, DEFAULT_NODE_SECONDS * n), u) for u, n in nodes_per_unit.items()),
        key=lambda wu: (-wu[0], wu[1]),
    )
    heap = [(0.0, i) for i in range(count)]
    out: dict[str, int] = {}
    for weight, unit in sized:
        load, i = heapq.heappop(heap)
        out[unit] = i
        heapq.heappush(heap, (load + weight, i))
    return out


def set_digest(nodeids) -> str:
    return hashlib.sha256("\n".join(sorted(nodeids)).encode("utf-8")).hexdigest()


def select(nodeids: list[str], index: int, count: int,
           weights: dict[str, float]) -> list[str]:
    """The node ids shard ``index`` (1-based) of ``count`` runs, in collection order."""
    plan = assign(nodeids, count, weights)
    return [nid for nid in nodeids if plan[unit_of(nid)] == index - 1]


def claim_env() -> tuple[tuple[int, int] | None, str | None]:
    """Remove the shard variables from this process's environment and return them.

    Called once when tests/conftest.py is imported, before any test module can snapshot
    os.environ. Tests that start their own pytest (the UAT citation gate re-runs ~3400 cited
    nodes) must run all of their nodes; a child that inherited QUIRK_CI_SHARD would keep only
    its slice and could still read green.
    """
    raw = os.environ.pop(SHARD_ENV, None)
    manifest = os.environ.pop(MANIFEST_ENV, None)
    return parse_shard(raw), manifest


def apply(config, items, shard: tuple[int, int] | None, manifest: str | None) -> None:
    """pytest_collection_modifyitems body: keep this shard's items, deselect the rest."""
    if shard is None:
        return
    index, count = shard
    all_ids = [item.nodeid for item in items]
    kept_ids = set(select(all_ids, index, count, load_weights()))
    kept = [item for item in items if item.nodeid in kept_ids]
    dropped = [item for item in items if item.nodeid not in kept_ids]
    if dropped:
        config.hook.pytest_deselected(items=dropped)
    items[:] = kept
    if manifest:
        Path(manifest).write_text(json.dumps({
            "shard": index,
            "of": count,
            "collected_count": len(all_ids),
            "collected_sha256": set_digest(all_ids),
            "kept": [item.nodeid for item in kept],
        }), encoding="utf-8")
