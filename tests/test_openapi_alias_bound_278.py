"""Phase 278 review fixes: a document with aliases is read without expanding them.

Every case uses small levels or a spied validator and asserts a quick refusal, so a
regression fails fast and cannot exhaust memory.
"""
from __future__ import annotations

import json
import time

import pytest
import yaml

from quirk.scanner import openapi_scanner as osc


def _alias_doc(levels: int, use: str = "x-data") -> str:
    """``a0 = [1]``, ``aN = [*aN-1, *aN-1]``; the last alias is used under ``use``."""
    lines = ["openapi: 3.0.3", "info: {title: t, version: '1'}", "paths: {}", "x-defs:"]
    lines.append("  a0: &a0 [1]")
    for n in range(1, levels + 1):
        lines.append(f"  a{n}: &a{n} [*a{n - 1}, *a{n - 1}]")
    lines.append(f"{use}: *a{levels}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Aliases never expand
# ---------------------------------------------------------------------------

class _NoText(list):
    """A value that fails the test when anything turns it into text."""

    def __str__(self):  # pragma: no cover - only runs on a regression
        raise AssertionError("a document value was converted to text")

    __repr__ = __str__


def test_a_non_text_ref_is_external_and_is_never_converted_to_text():
    spec = {"openapi": "3.0.3", "paths": {"/a": {"$ref": _NoText([1, 2])}}}
    with pytest.raises(osc.SpecParsingError, match="external"):
        osc._assert_no_external_refs(spec)
    for odd in (7, 1.5, True, {"a": 1}, [1]):
        with pytest.raises(osc.SpecParsingError, match="external"):
            osc._assert_no_external_refs({"x": {"$ref": odd}})
    osc._assert_no_external_refs({"x": {"$ref": "#/components/a"}, "y": {"$ref": None}})


def test_type_scheme_and_bearer_format_that_are_not_text_are_never_converted_to_text():
    spec = {"openapi": "3.0.3", "paths": {}, "components": {"securitySchemes": {
        "a": {"type": _NoText([1]), "scheme": _NoText([2]), "bearerFormat": _NoText([3])},
        "b": {"type": "http", "scheme": _NoText([2]), "bearerFormat": _NoText([3])},
        "c": {"type": "http", "scheme": "bearer", "bearerFormat": _NoText([3])},
    }}}
    rows = osc.extract_crypto_posture(spec)
    assert len(rows) == 3 and all(r.cert_pubkey_alg is None for r in rows)


def _bound(text: str) -> None:
    osc._assert_node_graph_bounded(yaml.compose(text, Loader=yaml.SafeLoader))


@pytest.fixture
def constructed(monkeypatch):
    """Records every call that builds Python objects from a composed document."""
    calls = []
    real = yaml.SafeLoader.construct_document

    def spy(self, node):
        calls.append(1)
        return real(self, node)

    monkeypatch.setattr(yaml.SafeLoader, "construct_document", spy)
    return calls


def test_limits_are_above_what_a_document_without_aliases_can_reach():
    # two bytes per node and one byte per character at the least, within the 10 MB input limit
    assert osc.MAX_SPEC_EXPANDED_NODES >= osc.MAX_SPEC_BYTES // 2 + 1
    assert osc.MAX_SPEC_EXPANDED_CHARS >= osc.MAX_SPEC_BYTES
    _bound("a: [1, 2, 3]\nb: {c: d}\n")


def test_a_normal_spec_with_anchors_aliases_and_a_merge_key_loads_as_safe_load_reads_it(tmp_path):
    text = (
        "openapi: 3.0.3\ninfo: {title: t, version: '1'}\n"
        "x-base: &base {a: 1, b: [x, y]}\n"
        "x-one: {<<: *base, c: 3}\n"
        "x-two: *base\n"
        "x-set: !!set {p, q}\n"
        "x-pairs: !!pairs [{k: v}, {k: w}]\n"
        "paths: {}\n"
    )
    path = tmp_path / "ok.yaml"
    path.write_text(text, encoding="utf-8")
    assert osc.load_openapi_spec(str(path)) == yaml.safe_load(text)


def test_nodes_inside_pairs_omap_and_set_values_are_counted(constructed):
    for tag, item in (("!!pairs", "[{{k: *a{p}}}, {{k: *a{p}}}]"),
                      ("!!omap", "[{{k{n}: *a{p}}}, {{j{n}: *a{p}}}]")):
        lines = ["a0: &a0 [1]"]
        for n in range(1, 61):
            lines.append(f"a{n}: &a{n} {tag} " + item.format(n=n, p=n - 1))
        with pytest.raises(osc.SpecParsingError, match="alias"):
            osc._parse_spec_dict("\n".join(lines).encode())
    lines = ["a0: &a0 !!set {p, q}"]
    for n in range(1, 61):
        lines.append(f"a{n}: &a{n} [*a{n - 1}, *a{n - 1}]")
    with pytest.raises(osc.SpecParsingError, match="alias"):
        osc._parse_spec_dict("\n".join(lines).encode())
    assert constructed == []


def test_characters_of_an_aliased_string_and_key_are_counted(constructed):
    big = "x" * 1000
    for first in (f'a0: &a0 [*s]', 'a0: &a0 {*s : 1}'):
        lines = [f's: &s "{big}"', first]
        for n in range(1, 21):  # 2**20 uses of a 1000-character text: few nodes, many characters
            lines.append(f"a{n}: &a{n} [*a{n - 1}, *a{n - 1}]")
        with pytest.raises(osc.SpecParsingError, match="characters"):
            osc._parse_spec_dict("\n".join(lines).encode())
    assert constructed == []


def test_merge_keys_are_counted_before_they_are_expanded(constructed):
    lines = ["m0: &m0 {z: 1}"]
    for n in range(1, 61):
        lines.append(f"m{n}: &m{n} {{<<: [*m{n - 1}, *m{n - 1}], k{n}: 1}}")
    with pytest.raises(osc.SpecParsingError, match="alias"):
        osc._parse_spec_dict("\n".join(lines).encode())
    assert constructed == []


def test_a_document_that_contains_itself_is_refused(constructed):
    with pytest.raises(osc.SpecParsingError, match="refers to itself"):
        osc._parse_spec_dict(b"a: &a\n  l: [*a, *a]\n  m: *a\n")
    with pytest.raises(osc.SpecParsingError, match="refers to itself"):
        osc._parse_spec_dict(b"&a [*a]\n")
    assert constructed == []


@pytest.mark.parametrize("depth", [2000, 100_000])
def test_deeply_nested_input_gives_the_normal_refusal(depth):
    with pytest.raises(osc.SpecParsingError, match="deeply"):
        osc._parse_spec_dict(b"{a: " * depth + b"1" + b"}" * depth)
    with pytest.raises(osc.SpecParsingError, match="deeply"):
        osc._parse_spec_dict(b"[" * depth + b"]" * depth)


def test_five_hundred_levels_of_aliases_are_measured_without_expanding_them():
    with pytest.raises(osc.SpecParsingError):
        _bound(_alias_doc(500))


def test_a_document_with_expanding_aliases_is_refused_before_validation(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(osc, "_oas_validate", lambda doc: calls.append(1))
    path = tmp_path / "bomb.yaml"
    path.write_text(_alias_doc(60), encoding="utf-8")
    start = time.monotonic()
    with pytest.raises(osc.SpecParsingError, match="alias"):
        osc.load_openapi_spec(str(path))
    with pytest.raises(osc.SpecParsingError, match="alias"):
        osc.scan_openapi_spec(str(path))
    assert time.monotonic() - start < 3.0
    assert calls == []


def test_a_refused_expansion_is_recorded_as_the_spec_outcome(tmp_path):
    seen = []

    class _Outcomes:
        def sole_target(self):
            return "spec"

        def record(self, target, kind, detail=""):
            seen.append((kind, detail))

    path = tmp_path / "bomb.yaml"
    path.write_text(_alias_doc(60), encoding="utf-8")
    with pytest.raises(osc.SpecParsingError):
        osc.load_openapi_spec(str(path), outcomes=_Outcomes())
    assert seen and seen[0][0] != "answered"


def test_a_large_real_spec_without_aliases_still_loads(tmp_path, monkeypatch):
    monkeypatch.setattr(osc, "_oas_validate", lambda doc: None)
    paths = {f"/r{i}": {"get": {"responses": {"200": {"description": "ok", "x": [1, 2, 3, {"k": "v"}]}}}}
             for i in range(12000)}
    doc = {"openapi": "3.0.3", "info": {"title": "t", "version": "1"}, "paths": paths}
    path = tmp_path / "big.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert osc.load_openapi_spec(str(path))["paths"]


def test_shared_aliases_that_stay_small_still_load(tmp_path):
    path = tmp_path / "ok.yaml"
    path.write_text(_alias_doc(8), encoding="utf-8")
    assert osc.load_openapi_spec(str(path))["x-data"]


def test_a_cyclic_spec_is_refused(tmp_path):
    path = tmp_path / "cyc.yaml"
    path.write_text("openapi: 3.0.3\ninfo: {title: t, version: '1'}\npaths: {}\nx-a: &a\n  l: [*a]\n",
                    encoding="utf-8")
    with pytest.raises(osc.SpecParsingError, match="refers to itself"):
        osc.load_openapi_spec(str(path))
