"""Gates for the QUIRK-authored bundled crypto ruleset (Phase 242, SRCSCAN-04).

The source scanner used to depend on the vanished ``p/cryptography`` registry pack.  The rules
now ship as package data under ``quirk/scanner/rules/crypto/``.  These tests prove every rule is
well formed, is annotated in a ``semgrep --test`` fixture, and that the real semgrep reports no
missing or failing tests.  ``semgrep --test`` exits 0 for a rule with no fixture, so the real
gate parses the ``--json`` output instead of trusting the exit code (D-04a).
"""
from __future__ import annotations

import importlib.resources
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from quirk.cbom.builder import _extract_algo_from_rule_id

REPO_ROOT = Path(__file__).resolve().parents[1]
RULES_DIR = REPO_ROOT / "quirk" / "scanner" / "rules" / "crypto"
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures" / "semgrep_rules"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "python-ci.yml"

SEMGREP_MODEL_VERSION = "1.187.0"
QUIRK_CATEGORIES = frozenset({
    "weak_hash", "weak_cipher", "weak_mode", "weak_key_size",
    "hardcoded_key", "weak_random", "legacy_tls",
})
_ALGO_CATEGORIES = frozenset({"weak_hash", "weak_cipher", "weak_key_size"})
_LANGS = ("python", "go", "java")
_FIXTURE_EXT = {"python": ".py", "go": ".go", "java": ".java"}
_ID_RE = re.compile(r"^quirk\.(python|go|java)\.[a-z0-9-]+(\.[a-z0-9-]+)?$")


def _rule_files():
    return sorted(RULES_DIR.glob("*.yaml"))


def _load_rules():
    """Return [(file_base, rule_dict)] for every bundled rule."""
    out = []
    for path in _rule_files():
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        for rule in doc["rules"]:
            out.append((path.stem, rule))
    return out


def _parse_semgrep_version(text):
    match = re.search(r"\b(\d+\.\d+\.\d+)\b", text)
    return match.group(1) if match else None


def _semgrep_exe_or_skip() -> str:
    exe = shutil.which("semgrep")
    if exe is None:
        if os.environ.get("CI"):
            pytest.fail("semgrep is not on PATH; the Linux Full Suite job must install the pinned semgrep")
        pytest.skip("semgrep is not on PATH; the ruleset gate needs the real binary")
    proc = subprocess.run(
        [exe, "--version"], capture_output=True, text=True, timeout=60, close_fds=False,
    )
    found = _parse_semgrep_version(proc.stdout.strip())
    if found != SEMGREP_MODEL_VERSION:
        message = (
            f"semgrep on PATH is {found}, the tests cite {SEMGREP_MODEL_VERSION}; "
            "install the pinned version or bump SEMGREP_MODEL_VERSION with the ruleset"
        )
        if os.environ.get("CI"):
            pytest.fail(message)
        pytest.skip(message)
    return exe


def test_bundled_rule_ids_follow_the_scheme():
    rules = _load_rules()
    assert rules, f"no rules under {RULES_DIR}"
    ids = []
    for base, rule in rules:
        rid = rule["id"]
        assert _ID_RE.match(rid), rid
        lang = rid.split(".")[1]
        assert base == f"{lang}-crypto", (base, rid)
        ids.append(rid)
    assert len(ids) == len(set(ids)), "duplicate rule ids"


def test_bundled_rules_carry_a_quirk_category():
    assert _load_rules(), "no bundled rules"
    for _base, rule in _load_rules():
        meta = rule.get("metadata") or {}
        assert meta.get("quirk_category") in QUIRK_CATEGORIES, rule["id"]
        assert "algorithm" in meta, rule["id"]
        assert meta["algorithm"] is None or isinstance(meta["algorithm"], str), rule["id"]


def test_every_language_covers_every_family():
    seen = {lang: set() for lang in _LANGS}
    for _base, rule in _load_rules():
        seen[rule["id"].split(".")[1]].add(rule["metadata"]["quirk_category"])
    for lang in _LANGS:
        assert seen[lang] == set(QUIRK_CATEGORIES), (lang, set(QUIRK_CATEGORIES) ^ seen[lang])


def test_algorithm_rule_ids_feed_the_cbom_extractor():
    assert _load_rules(), "no bundled rules"
    for _base, rule in _load_rules():
        meta = rule["metadata"]
        got = _extract_algo_from_rule_id(rule["id"])
        if meta["quirk_category"] in _ALGO_CATEGORIES:
            assert meta["algorithm"], rule["id"]
            assert got == meta["algorithm"], (rule["id"], got, meta["algorithm"])
        else:
            assert got is None, (rule["id"], got)


def _annotated_ids(fixture: Path):
    ids = set()
    for line in fixture.read_text(encoding="utf-8").splitlines():
        match = re.search(r"(?:#|//)\s*ruleid:\s*(.+)$", line)
        if match:
            ids.update(p.strip() for p in match.group(1).split(",") if p.strip())
    return ids


def test_every_bundled_rule_id_is_annotated_in_its_fixture():
    rules = _load_rules()
    assert rules
    for base, rule in rules:
        lang = base.split("-")[0]
        fixture = FIXTURES_DIR / f"{base}{_FIXTURE_EXT[lang]}"
        assert fixture.is_file(), f"missing fixture {fixture}"
        assert rule["id"] in _annotated_ids(fixture), f"{rule['id']} has no ruleid annotation in {fixture.name}"


def test_bundled_rules_dir_resolves_via_importlib_resources():
    root = importlib.resources.files("quirk.scanner").joinpath("rules", "crypto")
    names = [e.name for e in root.iterdir() if e.name.endswith(".yaml")]
    assert len(names) >= 3, names


def test_semgrep_test_gate_has_no_missing_or_failing_tests(tmp_path):
    exe = _semgrep_exe_or_skip()
    rules_copy = tmp_path / "rules"
    fixtures_copy = tmp_path / "fixtures"
    shutil.copytree(RULES_DIR, rules_copy)
    shutil.copytree(FIXTURES_DIR, fixtures_copy)
    proc = subprocess.run(
        [exe, "--test", "--json", "--metrics=off", "--disable-version-check",
         "--config", str(rules_copy), str(fixtures_copy)],
        capture_output=True, text=True, timeout=600, close_fds=False,
    )
    report = json.loads(proc.stdout)
    assert report.get("config_missing_tests") == [], report.get("config_missing_tests")
    assert report.get("config_with_errors") == [], report.get("config_with_errors")
    assert report.get("results"), "semgrep --test reported no results"
    for fname, entry in report["results"].items():
        for rule_id, check in entry.get("checks", {}).items():
            assert check.get("passed") is True, (fname, rule_id, check)
    assert proc.returncode == 0, proc.stderr[-2000:]


def _ci_steps():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["linux-full-suite"]["steps"]


def test_ci_installs_the_semgrep_version_the_tests_cite():
    steps = _ci_steps()
    names = [st.get("name") for st in steps]
    assert "Run full test suite" in names
    run_at = names.index("Run full test suite")
    installs = [
        i for i, st in enumerate(steps)
        if f"semgrep=={SEMGREP_MODEL_VERSION}" in st.get("run", "")
        and "python -m venv" in st.get("run", "")
    ]
    assert installs and installs[0] < run_at, installs
    tests = [
        i for i, st in enumerate(steps)
        if 'semgrep" --test --json' in st.get("run", "")
        and "--metrics=off" in st.get("run", "")
        and "config_missing_tests" in st.get("run", "")
    ]
    assert tests and tests[0] < run_at, tests


def test_ci_semgrep_venv_bin_is_not_on_path():
    for step in _ci_steps():
        run = step.get("run", "")
        assert "semgrep-venv/bin\" >> \"$GITHUB_PATH" not in run, step.get("name")
        for line in run.splitlines():
            if "GITHUB_PATH" in line:
                assert "semgrep-venv" not in line, (step.get("name"), line)


# --- Phase 242 SRCSCAN-04: end-to-end scan of the lab-seed fixtures (D-04) ---

LAB_SEED_DIR = REPO_ROOT / "tests" / "fixtures" / "semgrep_lab_seed"

# Per-file expected bundled rule ids (subset assertion). Lines searched in the
# decoded seed files: every expectation below has a matching construct present.
_LAB_SEED_EXPECTED = {
    "python": {
        "secrets/hardcoded_keys.py": {"quirk.python.hardcoded-key"},
        "crypto/weak_algorithms.py": {
            "quirk.python.weak-hash.md5", "quirk.python.weak-hash.sha1",
            "quirk.python.weak-cipher.des", "quirk.python.weak-cipher.rc4",
            "quirk.python.ecb-mode",
        },
        "crypto/weak_random.py": {
            "quirk.python.insecure-random", "quirk.python.weak-hash.md5",
        },
        "crypto/deprecated_protocols.py": {
            "quirk.python.legacy-tls", "quirk.python.weak-hash.md5",
        },
    },
    "go": {
        "main.go": {
            "quirk.go.weak-hash.md5", "quirk.go.weak-hash.sha1",
            "quirk.go.weak-cipher.des", "quirk.go.weak-cipher.rc4",
            "quirk.go.insecure-random", "quirk.go.ecb-mode",
        },
    },
    "java": {
        "src/CryptoAntiPatterns.java": {
            "quirk.java.weak-hash.md5", "quirk.java.weak-cipher.des",
            "quirk.java.ecb-mode", "quirk.java.insecure-random",
            "quirk.java.hardcoded-key",
        },
    },
}


def _bundled_ids():
    return {rule["id"] for _b, rule in _load_rules()}


def _scan_lab_seed(tmp_path):
    from quirk.scanner.source_scanner import scan_source_repo

    rows = {}
    for lang in _LAB_SEED_EXPECTED:
        dest = tmp_path / lang
        shutil.copytree(LAB_SEED_DIR / lang, dest)
        rows[lang] = (dest, scan_source_repo(str(dest), timeout=300))
    return rows


def test_lab_seed_scan_finds_every_seeded_family(tmp_path):
    _semgrep_exe_or_skip()
    ids = _bundled_ids()
    for lang, (dest, eps) in _scan_lab_seed(tmp_path).items():
        assert eps, lang
        found = {}
        for ep in eps:
            assert ep.protocol == "SOURCE"
            assert not ep.scan_error, (lang, ep.scan_error)
            assert ep.cipher_suite in ids, ep.cipher_suite
            rel = ep.service_detail.rsplit(":", 1)[0]
            rel = os.path.relpath(rel, str(dest)).replace(os.sep, "/")
            found.setdefault(rel, set()).add(ep.cipher_suite)
        for rel, expected in _LAB_SEED_EXPECTED[lang].items():
            assert expected <= found.get(rel, set()), (rel, expected - found.get(rel, set()))


def test_lab_seed_rows_register_cbom_algorithms(tmp_path):
    _semgrep_exe_or_skip()
    from cyclonedx.model.component import ComponentType
    from cyclonedx.model.crypto import CryptoAssetType

    from quirk.cbom.builder import build_cbom

    endpoints = []
    for _lang, (_dest, eps) in _scan_lab_seed(tmp_path).items():
        endpoints.extend(eps)
    bom = build_cbom(endpoints)
    names = [
        c.name for c in bom.components
        if c.type == ComponentType.CRYPTOGRAPHIC_ASSET
        and c.crypto_properties is not None
        and c.crypto_properties.asset_type == CryptoAssetType.ALGORITHM
    ]
    joined = " ".join(names).upper()
    for algo in ("MD5", "SHA-1", "DES", "RC4"):
        assert algo in joined, (algo, names)
    for name in names:
        assert "/" not in name and "\\" not in name, name
        assert "rules.crypto" not in name, name


def test_wr02_insecure_random_rules_are_warning_and_say_non_cryptographic():
    """Crypto use cannot be determined syntactically: the message must not claim it."""
    rules = [r for _, r in _load_rules() if r["id"].endswith(".insecure-random")]
    assert {r["id"].split(".")[1] for r in rules} == set(_LANGS)
    for rule in rules:
        assert rule["severity"] == "WARNING", rule["id"]
        assert rule["message"] == (
            "non-cryptographic random generator; do not use for keys, tokens or nonces"
        ), rule["id"]
