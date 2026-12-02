"""Sharded Linux Full Suite (ledger 261202-ci-linux-full-suite-48-min-blocks-every-pr).

Pins three things: tests/ci_shard.py splits the collected set into disjoint shards that cover it
exactly; scripts/ci_shard_gate.py fails closed on every way a shard can drop or double-run a test;
and .github/workflows/python-ci.yml wires both together under the unchanged `Linux Full Suite`
check name that scripts/branch_ci_state.py requires.
"""
from __future__ import annotations

import json
import os
import random
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

from scripts import ci_shard_gate
from tests import ci_shard
from tests.cli_helpers import run_fork_safe

REPO = Path(__file__).resolve().parents[1]
WORKFLOW = REPO / ".github" / "workflows" / "python-ci.yml"


def _ids():
    ids = [f"tests/test_m{f}.py::test_{n}" for f in range(40) for n in range(5)]
    ids += [f"tests/test_chaos_lab_idempotency.py::test_profile_re_up_is_idempotent[p{n}]"
            for n in range(12)]
    return ids


@pytest.mark.parametrize("value,expected", [
    (None, None), ("", None), ("  ", None), ("1/4", (1, 4)), ("4/4", (4, 4)), ("2/3", (2, 3)),
])
def test_parse_shard_accepts(value, expected):
    assert ci_shard.parse_shard(value) == expected


@pytest.mark.parametrize("value", ["0/4", "5/4", "1/0", "x", "1-4", "1/4/2", "-1/4"])
def test_parse_shard_rejects(value):
    with pytest.raises(ValueError):
        ci_shard.parse_shard(value)


@pytest.mark.parametrize("count", [1, 2, 3, 4, 7])
def test_shards_partition_the_collected_set(count):
    ids = _ids()
    picked = [ci_shard.select(ids, i, count, {}) for i in range(1, count + 1)]
    flat = [nid for p in picked for nid in p]
    assert sorted(flat) == sorted(ids)
    assert len(flat) == len(set(flat))


def test_assignment_ignores_collection_order():
    ids = _ids()
    shuffled = ids[:]
    random.Random(7).shuffle(shuffled)
    assert ci_shard.assign(ids, 4, {}) == ci_shard.assign(shuffled, 4, {})


def test_files_stay_whole_and_chaos_profiles_split():
    ids = _ids()
    plan = ci_shard.assign(ids, 4, {})
    for f in range(40):
        assert f"tests/test_m{f}.py" in plan  # one unit per ordinary file
    chaos = {plan[nid] for nid in ids if "chaos_lab" in nid}
    assert len(chaos) == 4  # its independent profiles spread over every shard


def test_committed_weights_balance_four_shards():
    w = ci_shard.load_weights()
    assert len(w) > 100
    ids = [u if "::" in u else u + "::t" for u in w]
    load = [0.0] * 4
    for unit, i in ci_shard.assign(ids, 4, w).items():
        load[i] += w[unit]
    assert max(load) <= 1.15 * (sum(load) / 4), load


def _collect(env_extra, files):
    env = {**os.environ, **env_extra}
    env.pop("PYTEST_ADDOPTS", None)
    cp = run_fork_safe(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-m", "", "-p", "no:cacheprovider",
         "--rootdir", str(REPO), *(str(REPO / f) for f in files)],
        env=env, timeout=300,
    )
    assert cp.returncode == 0, cp.stdout[-2000:] + cp.stderr[-2000:]
    return [ln for ln in cp.stdout.splitlines() if "::" in ln]


def test_conftest_hook_shards_a_real_collection(tmp_path):
    files = ["tests/test_ci_shard.py", "tests/test_skip_registry.py",
             "tests/test_uat_corpus_parser.py"]
    full = _collect({ci_shard.SHARD_ENV: ""}, files)
    assert full
    union = []
    for i in (1, 2):
        man = tmp_path / f"shard-{i}.json"
        got = _collect({ci_shard.SHARD_ENV: f"{i}/2", ci_shard.MANIFEST_ENV: str(man)}, files)
        m = json.loads(man.read_text())
        assert m["shard"] == i and m["of"] == 2
        assert m["collected_count"] == len(full)
        assert m["collected_sha256"] == ci_shard.set_digest(full)
        assert sorted(m["kept"]) == sorted(got)
        union += got
    assert sorted(union) == sorted(full)


def test_child_pytest_runs_do_not_inherit_the_shard(tmp_path):
    # Tests that start their own pytest (e.g. the UAT citation gate re-running ~3400 cited nodes)
    # must run ALL their nodes. If the child inherited QUIRK_CI_SHARD it would silently keep only
    # its slice, and the citation gate counts deselected nodes as accounted for.
    probe = tmp_path / "probe.py"
    probe.write_text(
        "import os, subprocess, sys\n"
        f"out = {str(tmp_path / 'child-env.txt')!r}\n"
        "def test_spawns_child():\n"
        "    open(out, 'w').write(repr((os.environ.get('QUIRK_CI_SHARD'),"
        " os.environ.get('QUIRK_CI_SHARD_MANIFEST'))))\n"
    )
    dest = REPO / "tests" / f"test_zz_ci_shard_probe_{os.getpid()}.py"
    dest.write_text(probe.read_text())
    try:
        env = {**os.environ, ci_shard.SHARD_ENV: "1/1",
               ci_shard.MANIFEST_ENV: str(tmp_path / "m.json")}
        env.pop("PYTEST_ADDOPTS", None)
        cp = run_fork_safe(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
             "--rootdir", str(REPO), str(dest)],
            env=env, timeout=300,
        )
        assert cp.returncode == 0, cp.stdout[-2000:] + cp.stderr[-2000:]
    finally:
        dest.unlink()
    assert (tmp_path / "child-env.txt").read_text() == "(None, None)"
    assert json.loads((tmp_path / "m.json").read_text())["of"] == 1  # the session itself sharded


# --- scripts/ci_shard_gate.py -------------------------------------------------------------

def _write_shards(d: Path, ids, count, *, junit_counts=None, mutate=None):
    digest = ci_shard.set_digest(ids)
    for i in range(1, count + 1):
        kept = ci_shard.select(ids, i, count, {})
        m = {"shard": i, "of": count, "collected_count": len(ids),
             "collected_sha256": digest, "kept": kept}
        if mutate:
            mutate(i, m)
        (d / f"shard-{i}.json").write_text(json.dumps(m))
        n = len(m["kept"]) if junit_counts is None else junit_counts[i]
        suite = ET.Element("testsuite", name="pytest", tests=str(n))
        for k in range(n):
            ET.SubElement(suite, "testcase", classname=f"tests.s{i}", name=f"t{k}", time="0.1")
        root = ET.Element("testsuites")
        root.append(suite)
        ET.ElementTree(root).write(d / f"pytest-junit-{i}.xml")


def test_gate_passes_complete_shards_and_merges_junit(tmp_path):
    ids = _ids()
    _write_shards(tmp_path, ids, 4)
    out = tmp_path / "merged.xml"
    assert ci_shard_gate.check(4, tmp_path, out) == []
    assert len(list(ET.parse(out).getroot().iter("testcase"))) == len(ids)
    assert ci_shard_gate.main(["check", "--shards", "4", "--dir", str(tmp_path)]) == 0


def test_gate_fails_on_a_missing_shard(tmp_path):
    _write_shards(tmp_path, _ids(), 4)
    (tmp_path / "shard-3.json").unlink()
    assert any("shard 3/4" in p for p in ci_shard_gate.check(4, tmp_path, None))
    assert ci_shard_gate.main(["check", "--shards", "4", "--dir", str(tmp_path)]) == 1


def test_gate_fails_when_a_test_runs_in_no_shard(tmp_path):
    def drop(i, m):
        if i == 2:
            m["kept"] = m["kept"][:-1]
    _write_shards(tmp_path, _ids(), 4, mutate=drop)
    assert any("ran in no shard" in p for p in ci_shard_gate.check(4, tmp_path, None))


def test_gate_fails_when_a_test_runs_twice(tmp_path):
    ids = _ids()

    def dup(i, m):
        if i == 1:
            m["kept"] = m["kept"] + [ci_shard.select(ids, 2, 4, {})[0]]
    _write_shards(tmp_path, ids, 4, mutate=dup)
    assert any("ran in shard" in p for p in ci_shard_gate.check(4, tmp_path, None))


def test_gate_fails_when_shards_collected_different_sets(tmp_path):
    def other(i, m):
        if i == 4:
            m["collected_sha256"] = "0" * 64
    _write_shards(tmp_path, _ids(), 4, mutate=other)
    assert any("different test sets" in p for p in ci_shard_gate.check(4, tmp_path, None))


def test_gate_fails_when_a_shard_stopped_early(tmp_path):
    ids = _ids()
    counts = {i: len(ci_shard.select(ids, i, 4, {})) for i in range(1, 5)}
    counts[3] -= 5
    _write_shards(tmp_path, ids, 4, junit_counts=counts)
    assert any("did the run stop early" in p for p in ci_shard_gate.check(4, tmp_path, None))


def _add_module_level_entry(junit: Path, child: str) -> None:
    # pytest's JUnit writes a module that calls pytest.skip(allow_module_level=True) (or fails to
    # import) as a pseudo test case with an empty classname; it has no collected item. Every shard
    # collects that module, so every shard carries it. Seen live on PR #109's first sharded run
    # (tests.test_gsd_verifier_ci_patch skips in CI): +1 case per shard.
    tree = ET.parse(junit)
    suite = next(tree.getroot().iter("testsuite"))
    case = ET.SubElement(suite, "testcase", classname="", name="tests.test_module_skipped",
                         time="0.0")
    ET.SubElement(case, child, message="skipped" if child == "skipped" else "boom")
    tree.write(junit)


def test_gate_ignores_a_module_level_skip_entry_in_every_shard(tmp_path):
    _write_shards(tmp_path, _ids(), 4)
    for i in range(1, 5):
        _add_module_level_entry(tmp_path / f"pytest-junit-{i}.xml", "skipped")
    assert ci_shard_gate.check(4, tmp_path, None) == []


def test_gate_still_counts_a_collection_error_entry(tmp_path):
    _write_shards(tmp_path, _ids(), 4)
    _add_module_level_entry(tmp_path / "pytest-junit-2.xml", "error")
    assert any("shard 2/4" in p for p in ci_shard_gate.check(4, tmp_path, None))


def test_gate_fails_on_an_empty_collection(tmp_path):
    _write_shards(tmp_path, [], 2)
    assert ci_shard_gate.check(2, tmp_path, None) == ["shards collected no tests"]


def test_gate_and_shard_module_agree_on_node_split_files():
    assert ci_shard_gate.NODE_SPLIT_FILES == ci_shard.NODE_SPLIT_FILES


# --- .github/workflows/python-ci.yml ------------------------------------------------------

def _jobs():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]


def test_workflow_runs_the_suite_as_a_fail_slow_shard_matrix():
    job = _jobs()["linux-full-suite"]
    strategy = job["strategy"]
    shards = strategy["matrix"]["shard"]
    assert shards == list(range(1, len(shards) + 1)) and len(shards) >= 2
    assert strategy["fail-fast"] is False  # every shard reports, so every failure is visible
    assert "continue-on-error" not in job
    assert job["name"] == f"Linux Full Suite (shard ${{{{ matrix.shard }}}}/{len(shards)})"
    run = next(s for s in job["steps"] if s.get("name") == "Run full test suite")
    assert 'pytest -q -m ""' in run["run"]
    env = run["env"]
    assert env[ci_shard.SHARD_ENV] == f"${{{{ matrix.shard }}}}/{len(shards)}"
    assert ci_shard.MANIFEST_ENV in env


def test_gate_job_keeps_the_required_check_name():
    jobs = _jobs()
    n = len(jobs["linux-full-suite"]["strategy"]["matrix"]["shard"])
    gate = jobs["linux-full-suite-gate"]
    assert gate["name"] == "Linux Full Suite"
    assert gate["needs"] == "linux-full-suite"
    assert gate["if"] == "always()"  # a failed or cancelled shard still produces a red gate
    assert "continue-on-error" not in gate
    runs = "\n".join(s.get("run", "") for s in gate["steps"])
    assert f"scripts.ci_shard_gate check --shards {n}" in runs
    assert "needs.linux-full-suite.result" in runs
    uploads = [s for s in gate["steps"] if "upload-artifact" in s.get("uses", "")]
    assert uploads and uploads[0]["with"]["name"] == "linux-full-suite-junit"


def test_shard_and_gate_uploads_survive_a_rerun_of_failed_jobs():
    # A flaky shard is recovered with "Re-run failed jobs", which re-runs that shard AND the
    # gate in the same workflow run. upload-artifact@v4 refuses a name that already exists in
    # the run unless overwrite is set, so without it the re-run fails at upload, not at a test.
    jobs = _jobs()
    for key in ("linux-full-suite", "linux-full-suite-gate"):
        uploads = [s for s in jobs[key]["steps"] if "upload-artifact" in s.get("uses", "")]
        assert uploads, key
        for step in uploads:
            assert step["with"].get("overwrite") is True, (key, step["with"]["name"])
