"""Phase 189 / TRIAGE-03: docs/chaos-lab.md config-lab-core.yaml example
drift gate — docs==code proven by execution, not byte comparison.

The `# config-lab-core.yaml` fenced yaml block in docs/chaos-lab.md is
extracted at test-run time (anchored on the comment line, never a
hand-counted line range — the file is 1000+ lines and still growing) and
fed through the REAL quirk.config.load_config(). If the doc example ever
drifts from the current ScanCfg/OutputCfg schema, this test fails loudly
instead of an operator discovering it by copy-pasting a broken example.
"""
import re
import subprocess
from pathlib import Path

import pytest
import yaml

from quirk.config import load_config

CHAOS_LAB_MD = Path(__file__).resolve().parents[1] / "docs" / "chaos-lab.md"

# IN-02: anchored to the ```yaml fence so a future prose mention of the
# literal anchor line earlier in the doc cannot hijack extraction. The
# `# config-lab-core.yaml` comment line itself is excluded from the capture
# (it is a YAML comment, so including it would also be harmless).
_EXAMPLE_RE = re.compile(r"```yaml\n# config-lab-core\.yaml\n(.*?)```", re.DOTALL)


def _extract_config_lab_core_example() -> str:
    text = CHAOS_LAB_MD.read_text(encoding="utf-8")
    match = _EXAMPLE_RE.search(text)
    assert match, (
        "docs/chaos-lab.md no longer contains a `# config-lab-core.yaml` "
        "example block — a missing example must fail this gate, never "
        "silently skip it."
    )
    return match.group(1)


def test_chaos_lab_core_example_loads_verbatim(tmp_path):
    """TRIAGE-03: the docs/chaos-lab.md config-lab-core.yaml example must
    load through the real load_config() — docs==code proven by execution."""
    yaml_text = _extract_config_lab_core_example()
    cfg_path = tmp_path / "config-lab-core.yaml"
    cfg_path.write_text(yaml_text, encoding="utf-8")

    cfg = load_config(str(cfg_path))  # must not raise

    assert cfg.scan.ports_tls, "parsed example must not have an empty ports_tls (vacuous parse)"
    assert cfg.output.directory, "parsed example must not have an empty output.directory (vacuous parse)"


def test_chaos_lab_core_example_anchor_present():
    """A missing `# config-lab-core.yaml` anchor comment must fail loudly,
    not silently no-op the gate (covered implicitly by the assert inside
    _extract_config_lab_core_example(), exercised directly here so a
    regression in the anchor regex itself is caught even if the fixture
    above happens to still pass for an unrelated reason)."""
    yaml_text = _extract_config_lab_core_example()
    assert yaml_text.strip(), "extracted example block must not be empty"


# ---------------------------------------------------------------------------
# Phase 282 (ORACLE-08, D-13): every FULL example loads, found by shape.
#
# A full example is a yaml fence whose parsed mapping has `assessment`,
# `targets` and `scan`. Fences with only `connectors:` or only `scan:` are
# fragments an operator merges into their own file. The first comment line
# names the example. Fences inside blockquotes carry a `> ` prefix on every
# line; the prefix is stripped before parsing.
# ---------------------------------------------------------------------------
_FENCE_OPEN = re.compile(r"^((?:>\s?)*)```yaml\s*$")
_FULL_KEYS = {"assessment", "targets", "scan"}


def find_full_examples(text):
    """Return [(example_id, yaml_text)] for every full config example in text."""
    found = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        opener = _FENCE_OPEN.match(lines[i])
        if not opener:
            i += 1
            continue
        prefix_len = len(opener.group(1))
        body = []
        i += 1
        while i < len(lines) and not lines[i][prefix_len:].lstrip().startswith("```"):
            body.append(lines[i][prefix_len:] if prefix_len else lines[i])
            i += 1
        i += 1
        raw = "\n".join(body) + "\n"
        try:
            parsed = yaml.safe_load(raw)
        except yaml.YAMLError:
            continue
        if isinstance(parsed, dict) and _FULL_KEYS <= set(parsed):
            first = body[0].strip() if body else ""
            ident = first.lstrip("# ").strip() if first.startswith("#") else "unnamed-%d" % (len(found) + 1)
            found.append((ident, raw))
    return found


def _doc_examples():
    return find_full_examples(CHAOS_LAB_MD.read_text(encoding="utf-8"))


def test_finder_sees_at_least_two_full_examples():
    names = [n for n, _ in _doc_examples()]
    assert len(names) >= 2, (
        "found %r; the guide holds at least the core and the ldaps examples, "
        "so a finder that sees fewer gates nothing" % names
    )


def test_finder_handles_blockquotes_and_skips_fragments():
    text = (
        "> ```yaml\n"
        "> # quoted.yaml\n"
        "> assessment: {name: x}\n"
        "> targets: {cidrs: [127.0.0.1]}\n"
        "> scan: {ports_tls: [443]}\n"
        "> ```\n"
        "\n```yaml\nscan:\n  ports_tls: [443]\n```\n"
    )
    assert [n for n, _ in find_full_examples(text)] == ["quoted.yaml"]


def test_planted_broken_example_is_reported(tmp_path):
    text = (
        "```yaml\n# broken.yaml\nassessment: {name: x}\n"
        "targets: {cidrs: [127.0.0.1]}\nscan: {ports_tls: [443], bogus_key: 1}\n```\n"
    )
    (ident, raw), = find_full_examples(text)
    path = tmp_path / "broken.yaml"
    path.write_text(raw, encoding="utf-8")
    with pytest.raises(Exception):
        load_config(str(path))
    assert ident == "broken.yaml"


@pytest.mark.parametrize(
    "ident,yaml_text", _doc_examples(), ids=[n for n, _ in _doc_examples()]
)
def test_every_full_guide_example_loads(ident, yaml_text, tmp_path):
    path = tmp_path / "example.yaml"
    path.write_text(yaml_text, encoding="utf-8")
    cfg = load_config(str(path))  # must not raise
    assert cfg.scan.ports_tls, "%s: ports_tls is empty (vacuous parse)" % ident


# ---------------------------------------------------------------------------
# 282 review WR-04: the oracle files print configs too. Every tracked
# expected_results*.md is scanned; none is listed by hand. A config block must
# load as printed. A block that is only part of a config must be called a
# "fragment" in the paragraph above it, and must load once merged into a
# minimal config.
# ---------------------------------------------------------------------------
REPO = CHAOS_LAB_MD.parents[1]
_ANY_FENCE = re.compile(r"^((?:>\s?)*)```([A-Za-z]*)\s*$")
_CONFIG_KEYS = {"assessment", "targets", "scan", "connectors", "security", "output", "intelligence"}
_BASE = {
    "assessment": {"name": "x", "data_classification": "internal", "report_owner": "Lab", "timezone": "UTC"},
    "targets": {"cidrs": ["127.0.0.1"]},
    "scan": {"concurrency": 5, "ports_tls": [443]},
    "output": {"directory": "./out", "db_path": "./out/q.db"},
}


def oracle_files():
    out = subprocess.run(
        ["git", "-C", str(REPO), "ls-files", "*expected_results*.md"],
        capture_output=True, check=True, close_fds=False,
    ).stdout.decode()
    return [REPO / line for line in out.splitlines()]


def find_config_blocks(text):
    """Return [(line, paragraph above, yaml_text, parsed)] for every fence holding config keys."""
    found = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        opener = _ANY_FENCE.match(lines[i])
        if not opener:
            i += 1
            continue
        start, prefix_len, lang = i, len(opener.group(1)), opener.group(2).lower()
        body = []
        i += 1
        while i < len(lines) and not lines[i][prefix_len:].lstrip().startswith("```"):
            body.append(lines[i][prefix_len:])
            i += 1
        i += 1
        if lang not in ("", "yaml", "yml"):
            continue
        raw = "\n".join(body) + "\n"
        try:
            parsed = yaml.safe_load(raw)
        except yaml.YAMLError:
            assert lang == "", "line %d: a yaml block does not parse" % (start + 1)
            continue
        if not (isinstance(parsed, dict) and _CONFIG_KEYS & set(parsed)):
            continue
        above = [ln.strip("> ") for ln in lines[:start]]
        while above and not above[-1]:
            above.pop()
        para = []
        while above and above[-1]:
            para.insert(0, above.pop())
        found.append((start + 1, " ".join(para), raw, parsed))
    return found


def _merge(base, extra):
    out = dict(base)
    for key, value in extra.items():
        out[key] = _merge(out[key], value) if isinstance(value, dict) and isinstance(out.get(key), dict) else value
    return out


def config_block_problems(name, text, tmp_path):
    problems = []
    path = tmp_path / "block.yaml"
    for line, above, raw, parsed in find_config_blocks(text):
        fragment = "fragment" in above.lower()
        path.write_text(yaml.safe_dump(_merge(_BASE, parsed)) if fragment else raw, encoding="utf-8")
        try:
            load_config(str(path))
        except Exception as exc:  # noqa: BLE001 - every failure is reported with its place
            kind = "fragment does not merge into a config" if fragment else (
                "does not load as printed; complete it, or call it a fragment above the block")
            problems.append("%s:%d: %s (%s: %s)" % (name, line, kind, type(exc).__name__, exc))
    return problems


def test_every_oracle_config_block_loads_or_is_labelled_a_fragment(tmp_path):
    files = oracle_files()
    names = {f.name for f in files}
    assert {"expected_results_v4.md", "expected_results_hwcompat.md", "expected_results.md"} <= names
    blocks = 0
    problems = []
    for file in files:
        text = file.read_text(encoding="utf-8")
        blocks += len(find_config_blocks(text))
        problems += config_block_problems(str(file.relative_to(REPO)), text, tmp_path)
    assert blocks >= 10, "the finder saw %d blocks, so it gates nothing" % blocks
    assert problems == [], "\n".join(problems)


def test_oracle_scan_configs_match_the_guide():
    """The hwcompat HTTP and email oracles print the guide's config (sections 3.22 and 3.18)."""
    guide = {n: yaml.safe_load(raw) for n, raw in _doc_examples()}
    for name, rel in (
        ("config-hwcompat-http.yaml", "quantum-chaos-enterprise-lab/expected_results_hwcompat.md"),
        ("config-email.yaml", "labs/email/expected_results.md"),
    ):
        text = (REPO / rel).read_text(encoding="utf-8")
        oracle = {n: yaml.safe_load(raw) for n, raw in find_full_examples(text)}
        assert oracle.get(name) == guide[name], rel


def test_oracle_check_reports_planted_problems(tmp_path):
    full = "```yaml\nassessment: {name: x, data_classification: i, report_owner: L, timezone: UTC}\n" \
        "targets: {cidrs: [127.0.0.1]}\nscan: {concurrency: 5, ports_tls: [443]}\n" \
        "output: {directory: ./out, db_path: ./out/q.db}\n```\n"
    partial = "```yaml\ntargets: {cidrs: [127.0.0.1]}\nscan: {ports_tls: [443]}\n```\n"
    bad_key = "```yaml\nscan: {bogus_key: 1}\n```\n"
    assert config_block_problems("f", full, tmp_path) == []
    assert config_block_problems("f", "Config fragment to merge:\n\n" + partial, tmp_path) == []
    assert len(config_block_problems("f", "A fragment.\n\nRun this:\n" + partial, tmp_path)) == 1
    assert len(config_block_problems("f", partial.replace("yaml", ""), tmp_path)) == 1
    assert len(config_block_problems("f", "Config fragment:\n" + bad_key, tmp_path)) == 1
