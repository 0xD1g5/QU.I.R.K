"""Phase 278-03 (D-53): text of an OpenAPI document never reaches a log, outcome, exception or row
beyond the bounded operation list, and one hostile document costs bounded time and memory.
"""
from __future__ import annotations

import json
import logging
import time

import pytest

from quirk.scanner import openapi_scanner as osc
from quirk.scanner.openapi_scanner import (
    OPENAPI_AVAILABLE,
    SpecParsingError,
    extract_crypto_posture,
    load_openapi_spec,
    scan_openapi_spec,
)
from quirk.util.openapi_rows import (
    MAX_LISTED_OPERATIONS,
    MAX_OPERATION_TEXT,
    NOTES_OPERATIONS_PREFIX,
    read_openapi_rows,
)

TOKEN = "zq9sentinel"
# A password with a slash, a space, a quote and an at sign: no pattern strips it by shape.
SENT = TOKEN + "/ x'y\"@"


class _Outcomes:
    def __init__(self):
        self.seen = []

    def sole_target(self):
        return "spec"

    def record(self, target, kind, detail=""):
        self.seen.append((target, kind, detail))


def _spec(**extra):
    doc = {"openapi": "3.0.3", "info": {"title": "t", "version": "1"}, "paths": {}}
    doc.update(extra)
    return doc


def _all_text(caplog, capsys, outcomes, exc_text="", rows=()):
    out = capsys.readouterr()
    cols = []
    for row in rows:
        cols.extend(str(getattr(row, c.name)) for c in row.__table__.columns)
    return "\n".join([caplog.text, out.out, out.err, exc_text, repr(outcomes.seen), *cols])


@pytest.mark.skipif(not OPENAPI_AVAILABLE, reason="openapi-spec-validator not installed")
def test_one_megabyte_value_that_fails_validation_costs_bounded_time(caplog):
    caplog.set_level(logging.DEBUG)
    spec = _spec(paths={"/a": {"get": {"responses": "a" * 1_000_000}}})
    start = time.monotonic()
    scan_openapi_spec("unused", spec_dict=spec)
    assert time.monotonic() - start < 20
    assert [r for r in caplog.records if "structural validation warning" in r.getMessage()]
    assert len(caplog.text) < 5000


@pytest.mark.skipif(not OPENAPI_AVAILABLE, reason="openapi-spec-validator not installed")
def test_validator_warning_names_only_the_exception_class_and_a_plain_keyword(caplog):
    caplog.set_level(logging.DEBUG)
    spec = _spec(paths={"/a": {"get": {"responses": SENT}}}, servers=[{"url": f"http://bob:{SENT}@h"}])
    scan_openapi_spec("unused", spec_dict=spec)
    warned = [r.getMessage() for r in caplog.records if "structural validation warning" in r.getMessage()]
    assert warned
    assert TOKEN not in caplog.text
    # class name, optionally one short identifier keyword; nothing else after the colon
    for message in warned:
        tail = message.split("(continuing):", 1)[1].strip()
        assert all(part.replace("_", "").isalnum() for part in tail.split()), tail
        assert len(tail) < 80


def _write(tmp_path, text, name="s.yaml"):
    path = tmp_path / name
    path.write_text(text)
    return str(path)


_HOSTILE_DOCUMENTS = {
    "yaml_syntax": "openapi: 3.0.3\n" + TOKEN + "/ x'y\"@: [unclosed\n  - {{\n",
    "yaml_tab": "openapi: 3.0.3\n\t" + SENT + ": 1\n",
    "json_syntax": '{"openapi": "3.0.3", "' + SENT.replace('"', "'") + '": ',
    "external_ref": json.dumps(_spec(paths={"/a": {"get": {"parameters": [{"$ref": f"http://bob:{SENT}@h/x"}]}}})),
    "external_ref_relative": json.dumps(_spec(components={"x": {"$ref": f"./{SENT}.yaml"}})),
}


@pytest.mark.parametrize("name", sorted(_HOSTILE_DOCUMENTS))
def test_loading_a_hostile_document_leaks_nothing_in_log_outcome_exception_or_print(
    tmp_path, caplog, capsys, name
):
    caplog.set_level(logging.DEBUG)
    outcomes = _Outcomes()
    path = _write(tmp_path, _HOSTILE_DOCUMENTS[name])
    exc_text = ""
    try:
        load_openapi_spec(path, cfg_targets=[], outcomes=outcomes)
    except SpecParsingError as exc:
        exc_text = repr(exc) + str(exc)
    assert exc_text, "the document was expected to be refused"
    assert outcomes.seen, "the refusal must be recorded"
    text = _all_text(caplog, capsys, outcomes, exc_text)
    assert TOKEN not in text, text


@pytest.mark.skipif(not OPENAPI_AVAILABLE, reason="openapi-spec-validator not installed")
def test_sentinel_in_server_and_values_reaches_no_log_row_or_outcome(tmp_path, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    outcomes = _Outcomes()
    spec = _spec(
        servers=[{"url": f"http://bob:{SENT}@api.example.com:8080/v1"}],
        paths={"/a": {"get": {"responses": SENT}}},
    )
    path = _write(tmp_path, json.dumps(spec), "ok.json")
    rows = scan_openapi_spec(path, cfg_targets=[], outcomes=outcomes)
    assert rows
    text = _all_text(caplog, capsys, outcomes, rows=rows)
    assert TOKEN not in text


def test_5000_operations_with_long_paths_give_the_total_and_a_bounded_list_in_the_same_format():
    long_path = "/" + "p" * 5000
    paths = {f"{long_path}{i}": {"get": {}, "post": {}} for i in range(2500)}
    rows = [r for r in extract_crypto_posture(_spec(paths=paths)) if r.service_detail == "unauthenticated_operations"]
    (row,) = rows
    assert row.tls_enum_notes.startswith(NOTES_OPERATIONS_PREFIX)
    note = json.loads(row.tls_enum_notes[len(NOTES_OPERATIONS_PREFIX):])
    assert set(note) == {"total", "operations", "omitted"}
    assert note["total"] == 5000
    assert len(note["operations"]) == MAX_LISTED_OPERATIONS
    assert note["omitted"] == 5000 - MAX_LISTED_OPERATIONS
    assert all(len(op) <= MAX_OPERATION_TEXT for op in note["operations"])
    assert note["operations"][0].startswith("GET /pppp")


def test_one_very_long_path_with_many_methods_does_not_multiply_memory(monkeypatch):
    seen = []
    real = osc.operations_note

    def spy(total, operations):
        seen.append((total, [len(o) for o in operations]))
        return real(total, operations)

    monkeypatch.setattr(osc, "operations_note", spy)
    huge = "/" + "z" * 2_000_000
    extract_crypto_posture(_spec(paths={huge: {m: {} for m in ("get", "put", "post", "delete", "patch", "head", "options", "trace")}}))
    (total, lengths) = seen[0]
    assert total == 8
    assert max(lengths) <= MAX_OPERATION_TEXT + 8  # cut before formatting; the row cuts again to 200


def test_operation_methods_that_differ_only_in_case_are_one_operation():
    rows = [r for r in extract_crypto_posture(_spec(paths={"/a": {"get": {}, "GET": {}, "Get": {}, "post": {}}}))
            if r.service_detail == "unauthenticated_operations"]
    (row,) = rows
    note = json.loads(row.tls_enum_notes[len(NOTES_OPERATIONS_PREFIX):])
    assert note["total"] == 2
    assert note["operations"] == ["GET /a", "POST /a"]


def test_reader_reads_the_bounded_row_back():
    paths = {f"/p{i}": {"get": {}} for i in range(5000)}
    rows = extract_crypto_posture(_spec(paths=paths))
    for index, row in enumerate(rows, start=1):
        row.id = index
    (fact,) = read_openapi_rows(rows).operations
    assert fact.total == 5000 and len(fact.operations) == MAX_LISTED_OPERATIONS


def _unauth_note(paths, **extra):
    rows = [r for r in extract_crypto_posture(_spec(paths=paths, **extra))
            if r.service_detail == "unauthenticated_operations"]
    if not rows:
        return None
    (row,) = rows
    return json.loads(row.tls_enum_notes[len(NOTES_OPERATIONS_PREFIX):])


_SECURED = {"security": [{"key": []}]}


@pytest.mark.parametrize("item", [
    {"get": _SECURED, "GET": {}},
    {"GET": {}, "get": _SECURED},
])
def test_an_authenticated_variant_never_masks_an_unauthenticated_one_in_either_key_order(item):
    note = _unauth_note({"/a": item}, components={"securitySchemes": {"key": {"type": "apiKey"}}})
    assert note is not None and note["total"] == 1
    assert note["operations"] == ["GET /a"]


@pytest.mark.parametrize("item", [{"get": {}, "GET": {}}, {"GET": {}, "get": {}}, {"get": {}, "Get": {}, "GET": {}}])
def test_two_unauthenticated_variants_count_once(item):
    assert _unauth_note({"/a": item})["total"] == 1


@pytest.mark.parametrize("item", [{"get": _SECURED, "GET": _SECURED}, {"GET": _SECURED, "get": _SECURED}])
def test_two_authenticated_variants_count_zero(item):
    assert _unauth_note({"/a": item}) is None


@pytest.mark.parametrize("item", [{"get": [], "GET": {}}, {"get": None, "GET": {}}, {"get": "x", "Get": {}}])
def test_a_non_dict_first_variant_does_not_hide_the_dict_one(item):
    assert _unauth_note({"/a": item})["total"] == 1
