"""Phase 255 CLASS-07 (D-24, D-25, A-05): CMVP certificate 4885 names ZPE Systems.

The CSRC record for certificate 4885 names vendor "ZPE Systems" and module
"ZPE Systems FIPS Provider for OpenSSL 3" (re-read by hand at execution time,
quoted in 255-03-SUMMARY.md). The attested cache (``cmvp_cache.json``) already
says so; the curated CSV and the curation script said "wolfSSL Inc." /
"wolfSSL FIPS Ready", so a client deliverable listing 4885 named the wrong
vendor and a curation re-run would have re-introduced it.

Deliberately scoped to 4885 only (D-25). A CSV-vs-cache cross-check at
964364d3 finds 28 vendor mismatches and 10 cache rows with an empty vendor;
the 2026-11-15 re-verification attested names, levels and algorithms, not
vendors. That wider drift is ledgered by 255-01 as
``261206-cmvp-curated-csv-vendor-name-drift`` and must not be "fixed" by
widening this test.

No network: the curation script imports httpx/bs4 at module level, so it is
read with ``ast`` rather than imported.
"""
from __future__ import annotations

import ast
import csv
import json
import pathlib

_ROOT = pathlib.Path(__file__).resolve().parents[1]
_CSV = _ROOT / "quirk/compliance/cmvp_curated.csv"
_CACHE = _ROOT / "quirk/compliance/cmvp_cache.json"
_SCRIPT = _ROOT / "scripts/fetch_cmvp_curation.py"

_ZPE_VENDOR = "ZPE Systems"
_ZPE_NAME = "ZPE Systems FIPS Provider for OpenSSL 3"


def _curated_row() -> dict:
    with _CSV.open(newline="", encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["certificate_number"] == "4885"]
    assert len(rows) == 1, rows
    return rows[0]


def _cache_entry() -> dict:
    data = json.loads(_CACHE.read_text(encoding="utf-8"))
    modules = data["modules"] if isinstance(data, dict) else data
    entries = [m for m in modules if str(m.get("certificate_number")) == "4885"]
    assert len(entries) == 1, entries
    return entries[0]


def _script_literal(name: str):
    tree = ast.parse(_SCRIPT.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        targets = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets = [node.target]
        if any(isinstance(t, ast.Name) and t.id == name for t in targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} not found in {_SCRIPT}")


def test_4885_curated_vendor_and_name_match_cache():
    row = _curated_row()
    cached = _cache_entry()
    assert (cached["vendor"], cached["name"]) == (_ZPE_VENDOR, _ZPE_NAME)
    assert (row["vendor"], row["name"]) == (cached["vendor"], cached["name"])


def test_4885_rationale_names_zpe():
    rationale = _curated_row()["rationale"]
    assert "ZPE Systems" in rationale
    assert rationale.endswith("[fallback]")
    assert "wolfssl" not in rationale.lower()


def test_curation_script_carries_zpe_for_4885():
    desired = _script_literal("DESIRED")
    fallback = _script_literal("HAND_CURATED_FALLBACK")

    pairs = {(entry[0], entry[1]) for entry in desired}
    assert (_ZPE_VENDOR, _ZPE_NAME) in pairs
    assert ("wolfSSL Inc.", "wolfSSL FIPS Ready") not in pairs

    assert fallback.get((_ZPE_VENDOR, _ZPE_NAME)) == "4885"
    assert ("wolfSSL Inc.", "wolfSSL FIPS Ready") not in fallback
    assert [k for k, v in fallback.items() if v == "4885"] == [(_ZPE_VENDOR, _ZPE_NAME)]
