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
