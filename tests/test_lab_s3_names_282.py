"""Gate: the chaos lab keeps no live MinIO-era name (Phase 282, ORACLE-09, D-12).

The lab's S3 server is moto, so its services are `s3` and `s3-seed`, reachable as
`http://s3:9000`, with credentials `labaccess` / `labsecret`.

This gate does not scan prose for the word MinIO. Release history, the "moto replaced
MinIO" notes and customer-facing "MinIO-compatible endpoint" text stay. It checks only
live names: compose service names, hostnames and values (parsed, so comments do not
count), seed defaults, test function names, skip-registry keys, the credential
`minioadmin`, and the storage-s3 table cells in the lab docs.
"""
import ast
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / "quantum-chaos-enterprise-lab"
COMPOSE = LAB / "docker-compose.yml"
RENAME_NOTE = "Renamed 2026-12"
DOCS = [
    LAB / "README.md",
    LAB / "expected_results_v4.md",
    ROOT / "docs" / "chaos-lab.md",
    ROOT / "labs" / "storage" / "expected_results.md",
]
CRED = ("labaccess", "labsecret")


def _compose():
    return yaml.safe_load(COMPOSE.read_text())


def _walk(node, path=""):
    """Yield (path, string) for every key and scalar in a parsed YAML tree."""
    if isinstance(node, dict):
        for k, v in node.items():
            yield path, str(k)
            yield from _walk(v, f"{path}/{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, f"{path}[{i}]")
    elif node is not None:
        yield path, str(node)


def offending_doc_lines(text):
    """Return lines that carry `minioadmin`, or a minio name in a storage-s3 table row.

    A line with the dated rename note is exempt.
    """
    bad = []
    for line in text.splitlines():
        if RENAME_NOTE in line:
            continue
        low = line.lower()
        if "minioadmin" in low:
            bad.append(line)
        elif (
            line.lstrip().startswith("|")
            and ("storage-s3" in low or re.match(r"\|\s*29000\s*\|", line))
            and "minio" in low
        ):
            bad.append(line)
    return bad


def test_compose_has_s3_services_in_storage_s3_profile():
    services = _compose()["services"]
    for name in ("s3", "s3-seed"):
        assert name in services, f"compose service {name!r} missing"
        assert "storage-s3" in services[name]["profiles"]


def test_compose_has_no_minio_name_in_parsed_values():
    hits = [(p, s) for p, s in _walk(_compose()["services"]) if "minio" in s.lower()]
    assert not hits, f"live MinIO-era names in compose: {hits[:5]}"


def test_s3_seed_depends_on_s3_and_targets_it():
    seed = _compose()["services"]["s3-seed"]
    assert "s3" in seed["depends_on"]
    assert "http://s3:9000" in seed["entrypoint"]


def test_compose_credentials_are_lab_values():
    services = _compose()["services"]
    env = services["mh-prober"]["environment"]
    assert (env["AWS_ACCESS_KEY_ID"], env["AWS_SECRET_ACCESS_KEY"]) == CRED


def test_seed_script_defaults_match_compose():
    text = (LAB / "storage" / "s3-seed.py").read_text()
    assert "minioadmin" not in text
    for cred in CRED:
        assert f'"{cred}"' in text


def test_storage_test_credentials_match_compose():
    text = (ROOT / "tests" / "test_chaos_storage.py").read_text()
    assert "minioadmin" not in text
    for cred in CRED:
        assert f'"{cred}"' in text


def test_no_test_minio_function_or_registry_key():
    tree = ast.parse((ROOT / "tests" / "test_chaos_storage.py").read_text())
    names = [
        n.name for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name.startswith("test_minio_")
    ]
    assert not names, f"test_minio_* functions remain: {names}"
    reg = ast.parse((ROOT / "tests" / "skip_registry.py").read_text())
    keys = [
        n.value for n in ast.walk(reg)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
        and n.value.startswith("test_minio_")
    ]
    assert not keys, f"test_minio_* skip-registry keys remain: {keys}"


def test_docs_name_s3_services_and_no_minioadmin():
    bad = []
    for doc in DOCS:
        for line in offending_doc_lines(doc.read_text()):
            bad.append(f"{doc.relative_to(ROOT)}: {line[:100]}")
    assert not bad, "MinIO-era names in lab docs:\n" + "\n".join(bad)


def test_doc_line_finder_negative_control():
    planted = "export AWS_ACCESS_KEY_ID=minioadmin"
    note = f"> {RENAME_NOTE}: services `minio` and `minio-seed` are now `s3` and `s3-seed`; minioadmin is now labaccess."
    row = "| 29000 | minio (moto) | storage-s3 | S3/unencrypted |"
    clean = "| 29000 | s3 (moto) | storage-s3 | S3/unencrypted |"
    assert offending_doc_lines(planted) == [planted]
    assert offending_doc_lines(row) == [row]
    assert offending_doc_lines(note) == []
    assert offending_doc_lines(clean) == []
