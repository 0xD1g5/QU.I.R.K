"""Gate for the sharded `Linux Full Suite` CI job (ledger 261202-ci-linux-full-suite-48-min-blocks-every-pr).

Usage:
    python -m scripts.ci_shard_gate check --shards N --dir DIR --merged-junit OUT
    python -m scripts.ci_shard_gate weights JUNIT_XML > tests/ci_shard_weights.json

``check`` reads ``shard-<i>.json`` manifests and ``pytest-junit-<i>.xml`` reports from DIR (both
written by each matrix shard; see tests/ci_shard.py) and fails unless:

* there is exactly one manifest per shard 1..N, each declaring ``of == N``;
* every shard collected the identical, non-empty test set (same count and sha256);
* the kept sets are pairwise disjoint and together equal the collected set;
* each shard's JUnit report holds exactly as many test cases as that shard kept.

It then writes one merged JUnit file (the `linux-full-suite-junit` artifact keeps its old shape).
Standard library only: the gate job installs nothing.

``weights`` turns a full-suite JUnit report into the per-unit seconds tests/ci_shard.py balances on.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

NODE_SPLIT_FILES = ("tests/test_chaos_lab_idempotency.py",)  # must match tests/ci_shard.py


def _digest(ids) -> str:
    return hashlib.sha256("\n".join(sorted(ids)).encode("utf-8")).hexdigest()


def _junit_cases(path: Path) -> list[ET.Element]:
    return list(ET.parse(path).getroot().iter("testcase"))


def check(shards: int, directory: Path, merged_junit: Path | None) -> list[str]:
    """Return a list of problems; empty means the shards ran every collected test once."""
    problems: list[str] = []
    manifests: dict[int, dict] = {}
    for i in range(1, shards + 1):
        p = directory / f"shard-{i}.json"
        if not p.is_file():
            problems.append(f"shard {i}/{shards}: manifest {p.name} is missing")
            continue
        m = json.loads(p.read_text(encoding="utf-8"))
        if m.get("shard") != i or m.get("of") != shards:
            problems.append(f"{p.name} declares shard {m.get('shard')}/{m.get('of')}, "
                            f"expected {i}/{shards}")
        manifests[i] = m
    extra = sorted(p.name for p in directory.glob("shard-*.json")
                   if p.name not in {f"shard-{i}.json" for i in range(1, shards + 1)})
    if extra:
        problems.append(f"unexpected manifests: {extra}")
    if problems:
        return problems

    counts = {m["collected_count"] for m in manifests.values()}
    digests = {m["collected_sha256"] for m in manifests.values()}
    if len(counts) != 1 or len(digests) != 1:
        problems.append(f"shards collected different test sets: counts={sorted(counts)}")
        return problems
    collected = counts.pop()
    if collected <= 0:
        problems.append("shards collected no tests")
        return problems

    seen: dict[str, int] = {}
    for i, m in manifests.items():
        for nid in m["kept"]:
            if nid in seen:
                problems.append(f"{nid} ran in shard {seen[nid]} and shard {i}")
            seen[nid] = i
    if len(seen) != collected or _digest(seen) != digests.pop():
        problems.append(f"the shards together kept {len(seen)} tests; {collected} were "
                        "collected (some test ran in no shard)")

    merged = ET.Element("testsuites")
    for i, m in sorted(manifests.items()):
        jp = directory / f"pytest-junit-{i}.xml"
        if not jp.is_file():
            problems.append(f"shard {i}/{shards}: JUnit report {jp.name} is missing")
            continue
        root = ET.parse(jp).getroot()
        # A module skipped at collection time (pytest.skip(allow_module_level=True)) appears as a
        # skipped pseudo case with an empty classname and no collected item; every shard collects
        # it. A collection ERROR also has an empty classname but is not skipped, so it still counts.
        cases = [c for c in root.iter("testcase")
                 if not (not c.get("classname") and c.find("skipped") is not None)]
        if len(cases) != len(m["kept"]):
            problems.append(f"shard {i}/{shards}: JUnit has {len(cases)} test cases but the "
                            f"shard kept {len(m['kept'])} (did the run stop early?)")
        suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
        for s in suites:
            s.set("name", f"{s.get('name', 'pytest')}-shard-{i}")
            merged.append(s)
    if merged_junit is not None:
        ET.ElementTree(merged).write(merged_junit, encoding="utf-8", xml_declaration=True)
    return problems


def weights(junit: Path) -> dict:
    seconds: dict[str, float] = {}
    for tc in _junit_cases(junit):
        parts = (tc.get("classname") or "").split(".")
        mod = [p for p in parts if not p[:1].isupper()]
        path = "/".join(mod) + ".py"
        cls = [p for p in parts if p[:1].isupper()]
        unit = path
        if path in NODE_SPLIT_FILES:
            unit = "::".join([path, *cls, tc.get("name") or ""])
        seconds[unit] = seconds.get(unit, 0.0) + float(tc.get("time") or 0.0)
    return {
        "_comment": "Per-unit seconds for tests/ci_shard.py. Regenerate with "
                    "`python -m scripts.ci_shard_gate weights <pytest-junit.xml>`; "
                    "stale values only affect shard balance.",
        "seconds": {k: round(v, 1) for k, v in sorted(seconds.items())},
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ci_shard_gate")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--shards", type=int, required=True)
    c.add_argument("--dir", type=Path, required=True)
    c.add_argument("--merged-junit", type=Path)
    w = sub.add_parser("weights")
    w.add_argument("junit", type=Path)
    args = ap.parse_args(argv)
    if args.cmd == "weights":
        sys.stdout.write(json.dumps(weights(args.junit), indent=1) + "\n")
        return 0
    problems = check(args.shards, args.dir, args.merged_junit)
    if problems:
        print("ci_shard_gate: FAIL", file=sys.stderr)
        for p in problems[:50]:
            print(f"  - {p}", file=sys.stderr)
        return 1
    print(f"ci_shard_gate: ok, {args.shards} shards ran every collected test exactly once")
    return 0


if __name__ == "__main__":
    sys.exit(main())
