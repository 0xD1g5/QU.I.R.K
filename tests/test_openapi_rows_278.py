"""Phase 278-02 (D-01, D-02, D-03, D-07, D-49): OPENAPI row shape and the shared reader.

Rows written by ``extract_crypto_posture`` hold host without port, the declared
port, no userinfo anywhere (columns, log, exception text), one plaintext row per
distinct (host, port) and ONE row for all unauthenticated operations. Rows written
by older versions are read into the same facts by ``read_openapi_rows``; nothing
stored is rewritten.
"""
from __future__ import annotations

import copy
import json
import logging
import random
import subprocess
import sys

import pytest

from quirk.models import CryptoEndpoint
from quirk.scanner.openapi_scanner import extract_crypto_posture
from quirk.util.openapi_rows import (
    MAX_LISTED_OPERATIONS,
    NOTES_OPERATIONS_PREFIX,
    NOTES_SERVER_PREFIX,
    SERVICE_PLAINTEXT_SERVER,
    SERVICE_UNAUTHENTICATED_OPERATIONS,
    read_openapi_rows,
)

# Test userinfo only (never a real credential).
USER = "zuser"
PW = "zpw9"


def _spec(servers=(), paths=None, **extra):
    doc = {"openapi": "3.0.3", "info": {"title": "t", "version": "1"}}
    if servers:
        doc["servers"] = [{"url": s} if isinstance(s, str) else s for s in servers]
    doc["paths"] = paths if paths is not None else {}
    doc.update(extra)
    return doc


OPS3 = {"/a": {"get": {}}, "/b": {"post": {}}, "/c": {"delete": {}}}


def _by(rows, detail):
    return [r for r in rows if r.service_detail == detail]


def _plain(rows):
    return _by(rows, SERVICE_PLAINTEXT_SERVER)


def _ops(rows):
    return _by(rows, SERVICE_UNAUTHENTICATED_OPERATIONS)


def _every_column(row):
    return [str(getattr(row, c.name)) for c in row.__table__.columns]


# ---------------------------------------------------------------------------
# D-01: host and port in the stored rows
# ---------------------------------------------------------------------------

def test_http_server_with_port_is_stored_as_host_and_port():
    rows = extract_crypto_posture(_spec(["http://api.example.com:8080"], OPS3))
    (row,) = _plain(rows)
    assert (row.host, row.port, row.severity, row.protocol) == ("api.example.com", 8080, "HIGH", "OPENAPI")
    assert all(":" not in r.host for r in rows)


def test_http_server_without_port_uses_80_only_then():
    (row,) = _plain(extract_crypto_posture(_spec(["http://api.example.com/v1"])))
    assert (row.host, row.port) == ("api.example.com", 80)


def test_ipv6_literal_is_stored_without_brackets_and_port():
    (row,) = _plain(extract_crypto_posture(_spec(["http://[2001:db8::1]:8080/v1"])))
    assert (row.host, row.port) == ("2001:db8::1", 8080)


def test_bad_port_keeps_the_row_with_the_default_port_and_a_note():
    (row,) = _plain(extract_crypto_posture(_spec(["http://api.example.com:99999"])))
    assert (row.host, row.port, row.severity) == ("api.example.com", 80, "HIGH")
    assert row.tls_enum_notes == NOTES_SERVER_PREFIX + '{"flags":["port"]}'


def test_relative_server_gives_no_plaintext_row_and_no_host_text():
    rows = extract_crypto_posture(_spec(["/v1"], OPS3))
    assert _plain(rows) == []
    assert all("/v1" not in r.host for r in rows)
    (ops,) = _ops(rows)
    assert (ops.host, ops.port) == ("unknown", 443)


def test_server_variables_are_expanded_for_the_row():
    srv = {"url": "http://{host}:{port}/v1", "variables": {"host": {"default": "api.example.com"},
                                                            "port": {"default": "8081"}}}
    (row,) = _plain(extract_crypto_posture(_spec([srv])))
    assert (row.host, row.port) == ("api.example.com", 8081)


def test_unresolvable_http_host_keeps_one_high_row_under_the_placeholder():
    (row,) = _plain(extract_crypto_posture(_spec(["http://{host}/v1"])))
    assert (row.host, row.port, row.severity) == ("unknown", 80, "HIGH")
    assert row.tls_enum_notes == NOTES_SERVER_PREFIX + '{"flags":["host"]}'


def test_swagger2_gives_the_same_rows_as_openapi3():
    sw = {"swagger": "2.0", "info": {"title": "t", "version": "1"}, "host": "api.example.com:8080",
          "basePath": "/v1", "schemes": ["http"], "paths": OPS3}
    oa = _spec(["http://api.example.com:8080/v1"], OPS3)

    def shape(rows):
        return sorted((r.host, r.port, r.service_detail, r.severity, r.tls_enum_notes) for r in rows)

    assert shape(extract_crypto_posture(sw)) == shape(extract_crypto_posture(oa))


@pytest.mark.parametrize("doc", [
    {"swagger": "2.0", "host": "api.example.com", "paths": {}},
    {"swagger": "2.0", "schemes": ["http"], "paths": {}},
    {"swagger": "2.0", "host": "api.example.com", "schemes": ["https"], "paths": {}},
    {"swagger": "2.0", "host": "api.example.com", "schemes": [], "paths": {}},
])
def test_swagger2_without_http_scheme_or_host_raises_no_plaintext_row(doc):
    assert _plain(extract_crypto_posture(doc)) == []


# ---------------------------------------------------------------------------
# D-02: one plaintext row per (host, port); one operations row per API
# ---------------------------------------------------------------------------

def test_two_http_servers_on_one_host_with_two_ports_give_two_rows():
    rows = _plain(extract_crypto_posture(_spec(["http://api.example.com:8080", "http://api.example.com:8081"])))
    assert sorted((r.host, r.port) for r in rows) == [("api.example.com", 8080), ("api.example.com", 8081)]


def test_servers_that_differ_only_in_path_give_one_row():
    rows = _plain(extract_crypto_posture(_spec(["http://api.example.com/v1", "http://API.example.com/v2"])))
    assert len(rows) == 1


def test_https_servers_give_no_plaintext_row_but_set_the_api_host_and_port():
    rows = extract_crypto_posture(_spec(["https://api.example.com:8443"], OPS3))
    assert _plain(rows) == []
    (ops,) = _ops(rows)
    assert (ops.host, ops.port) == ("api.example.com", 8443)


def test_unauthenticated_operations_are_one_row_with_total_and_list():
    rows = extract_crypto_posture(_spec(["http://api.example.com:8080"], OPS3))
    assert [r.service_detail for r in rows if r.service_detail.startswith("unauthenticated")] == [
        SERVICE_UNAUTHENTICATED_OPERATIONS]
    (ops,) = _ops(rows)
    assert (ops.host, ops.port, ops.severity) == ("api.example.com", 8080, "MEDIUM")
    assert ops.tls_enum_notes.startswith(NOTES_OPERATIONS_PREFIX)
    data = json.loads(ops.tls_enum_notes[len(NOTES_OPERATIONS_PREFIX):])
    assert data == {"total": 3, "operations": ["GET /a", "POST /b", "DELETE /c"], "omitted": 0}


def test_no_unauthenticated_operation_gives_no_row():
    spec = _spec(["https://a.example"], {"/a": {"get": {"security": [{"k": []}]}}})
    assert _ops(extract_crypto_posture(spec)) == []
    spec = _spec(["https://a.example"], OPS3, security=[{"k": []}])
    assert _ops(extract_crypto_posture(spec)) == []


def test_5000_operations_give_one_bounded_row_that_says_how_many_are_left_out():
    paths = {f"/p{i}": {"get": {}} for i in range(5000)}
    rows = extract_crypto_posture(_spec(["https://api.example.com"], paths))
    (ops,) = _ops(rows)
    assert len(rows) == 1
    assert len(ops.tls_enum_notes) < 5000
    data = json.loads(ops.tls_enum_notes[len(NOTES_OPERATIONS_PREFIX):])
    assert data["total"] == 5000 and len(data["operations"]) == MAX_LISTED_OPERATIONS == 20
    assert data["omitted"] == 4980


def test_long_operation_path_is_cut_to_200_characters():
    paths = {"/" + "x" * 5000: {"get": {}}}
    (ops,) = _ops(extract_crypto_posture(_spec(["https://a.example"], paths)))
    data = json.loads(ops.tls_enum_notes[len(NOTES_OPERATIONS_PREFIX):])
    assert len(data["operations"][0]) == 200


def test_newline_pipe_and_control_characters_in_a_path_are_stored_clean():
    paths = {"/a\nb|c\x00d\u2028e": {"get": {}}}
    (ops,) = _ops(extract_crypto_posture(_spec(["https://a.example"], paths)))
    note = ops.tls_enum_notes
    assert "\n" not in note and "|" not in note and "\x00" not in note and "\u2028" not in note
    data = json.loads(note[len(NOTES_OPERATIONS_PREFIX):])
    assert data["operations"] == ["GET /a b/c d e"]


def test_security_scheme_name_is_sanitised_and_bounded_and_uses_the_api_host():
    name = "bad\nname|" + "z" * 500
    spec = _spec(["http://api.example.com:8080"], components={"securitySchemes": {
        name: {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}}})
    (row,) = [r for r in extract_crypto_posture(spec) if r.service_detail.startswith("security_scheme:")]
    assert "\n" not in row.service_detail and "|" not in row.service_detail
    assert len(row.service_detail) <= len("security_scheme:") + 100
    assert (row.host, row.port, row.cert_pubkey_alg) == ("api.example.com", 8080, "JWT")


def test_no_server_keeps_unknown_and_443_as_before():
    rows = extract_crypto_posture(_spec([], OPS3, components={"securitySchemes": {"k": {"type": "apiKey"}}}))
    assert {(r.host, r.port) for r in rows} == {("unknown", 443)}


def test_first_server_with_a_resolved_host_wins_over_a_placeholder():
    rows = extract_crypto_posture(_spec(["http://{h}/x", "https://api.example.com"], OPS3))
    (ops,) = _ops(rows)
    assert (ops.host, ops.port) == ("api.example.com", 443)
    assert [(r.host, r.port) for r in _plain(rows)] == [("unknown", 80)]


# ---------------------------------------------------------------------------
# D-07: loopback
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("url", [
    "http://localhost:8080", "http://dev.localhost", "http://127.0.0.1:3000", "http://[::1]:9",
])
def test_plaintext_server_on_loopback_is_stored_as_info(url):
    (row,) = _plain(extract_crypto_posture(_spec([url])))
    assert row.severity == "INFO"


@pytest.mark.parametrize("url", [
    "http://10.0.0.5", "http://192.168.1.1:81", "http://127.0.0.1.example.com", "http://{h}/x",
    "http://api.example.com",
])
def test_every_other_plaintext_server_stays_high_private_addresses_included(url):
    (row,) = _plain(extract_crypto_posture(_spec([url])))
    assert row.severity == "HIGH"


# ---------------------------------------------------------------------------
# userinfo: no column, no log line, no exception text
# ---------------------------------------------------------------------------

_USERINFO_SPECS = [
    _spec([f"http://{USER}:{PW}@api.example.com:8080/v1"], OPS3),
    _spec([f"https://{USER}:{PW}@api.example.com"], OPS3),
    _spec([f"http://{USER}:{PW}@[2001:db8::1]:8080"], OPS3),
    _spec([f"http://{USER}:{PW}@/v1", f"http://{USER}:{PW}@{{host}}/v1"], OPS3),
    _spec([f"{USER}:{PW}@api.example.com/v1", f"//{USER}:{PW}@api.example.com"], OPS3),
    _spec([{"url": "http://{auth}", "variables": {"auth": {"default": f"{USER}:{PW}@api.example.com"}}}], OPS3),
    {"swagger": "2.0", "info": {"title": "t", "version": "1"}, "host": f"{USER}:{PW}@api.example.com:8080",
     "schemes": ["http"], "paths": OPS3},
    {"swagger": "2.0", "host": f"{USER}:{PW}@api.example.com", "schemes": ["https"], "paths": OPS3},
]


@pytest.mark.parametrize("spec", _USERINFO_SPECS)
def test_no_column_of_any_row_holds_userinfo(spec):
    rows = extract_crypto_posture(spec)
    assert rows
    for row in rows:
        for text in _every_column(row):
            assert USER not in text and PW not in text and "@" not in text, (row.service_detail, text)


def test_validator_warning_log_holds_no_userinfo(tmp_path, caplog):
    from quirk.scanner.openapi_scanner import OPENAPI_AVAILABLE, scan_openapi_spec

    if not OPENAPI_AVAILABLE:
        pytest.skip("openapi-spec-validator not installed")
    caplog.set_level(logging.DEBUG)
    # The Swagger 2 document has no "info", so the validator warns and echoes the instance.
    for index, spec in enumerate(_USERINFO_SPECS):
        path = tmp_path / f"s{index}.json"
        path.write_text(json.dumps(spec))
        for row in scan_openapi_spec(str(path), cfg_targets=[]):
            for text in _every_column(row):
                assert USER not in text and PW not in text
    warned = [r for r in caplog.records if "structural validation warning" in r.getMessage()]
    assert warned, "the guard would be vacuous: no validator warning was logged"
    for record in caplog.records:
        assert USER not in record.getMessage() and PW not in record.getMessage()
        assert USER not in str(record.exc_info) and PW not in str(record.exc_info)
    assert USER not in caplog.text and PW not in caplog.text


def test_validator_warning_log_for_a_swagger2_host_holds_no_userinfo(tmp_path, caplog):
    """The base tree stored no userinfo for this spec, but logged it (the validator echoes the document)."""
    from quirk.scanner.openapi_scanner import OPENAPI_AVAILABLE, scan_openapi_spec

    if not OPENAPI_AVAILABLE:
        pytest.skip("openapi-spec-validator not installed")
    caplog.set_level(logging.DEBUG)
    path = tmp_path / "sw2.json"
    path.write_text(json.dumps(_USERINFO_SPECS[6]))
    scan_openapi_spec(str(path), cfg_targets=[])
    assert [r for r in caplog.records if "structural validation warning" in r.getMessage()]
    assert USER not in caplog.text and PW not in caplog.text


def test_extract_raises_nothing_and_leaks_nothing_in_an_exception_for_odd_specs():
    odd = [
        {"openapi": "3.0.0", "servers": None, "paths": None},
        {"openapi": "3.0.0", "servers": "x", "components": [], "paths": []},
        {"openapi": "3.0.0", "servers": [None, 5, {"url": None}], "paths": {"/a": {5: {}, "get": []}}},
        {"swagger": "2.0", "host": 5, "schemes": "http", "securityDefinitions": [1], "paths": {5: {"get": {}}}},
    ]
    for spec in odd:
        extract_crypto_posture(spec)  # must not raise


# ---------------------------------------------------------------------------
# D-03: the shared reader, old rows and new rows
# ---------------------------------------------------------------------------

def _old(id_, host, port, detail, severity="MEDIUM", **kw):
    return CryptoEndpoint(id=id_, host=host, port=port, protocol="OPENAPI", service_detail=detail,
                          severity=severity, **kw)


def _old_rows(host_text, plain_port=80, paths=("GET /a", "POST /b", "DELETE /c"), op_port=443, **kw):
    rows = [_old(1, host_text, plain_port, "plaintext_server", "HIGH", **kw)]
    for index, op in enumerate(paths):
        rows.append(_old(2 + index, host_text, op_port, f"unauthenticated_endpoint:{op}", **kw))
    return rows


def _new_rows(spec, **kw):
    rows = extract_crypto_posture(spec)
    for index, row in enumerate(rows, start=1):
        row.id = index
        for k, v in kw.items():
            setattr(row, k, v)
    return rows


def test_new_rows_and_hand_built_old_rows_of_the_same_spec_give_equal_facts():
    new = read_openapi_rows(_new_rows(_spec(["http://api.example.com:8080/v1"], OPS3)))
    old = read_openapi_rows(_old_rows(f"{USER}:{PW}@api.example.com:8080"))
    assert new == old
    assert len(new.plaintext) == 1 and len(new.operations) == 1
    assert (new.plaintext[0].host, new.plaintext[0].port) == ("api.example.com", 8080)
    op = new.operations[0]
    assert (op.total, op.operations, op.omitted) == (3, ("GET /a", "POST /b", "DELETE /c"), 0)


def test_old_ipv6_host_column_is_split():
    facts = read_openapi_rows(_old_rows("[2001:db8::1]:8080"))
    assert (facts.plaintext[0].host, facts.plaintext[0].port) == ("2001:db8::1", 8080)
    assert (facts.operations[0].host, facts.operations[0].port) == ("2001:db8::1", 8080)


def test_old_host_without_port_keeps_the_stored_port():
    facts = read_openapi_rows(_old_rows("api.example.com"))
    assert (facts.plaintext[0].host, facts.plaintext[0].port) == ("api.example.com", 80)
    assert (facts.operations[0].host, facts.operations[0].port) == ("api.example.com", 443)


@pytest.mark.parametrize("host_text", ["{host}", "http:///v1", "/v1", "unknown", "a b", "", "http://"])
def test_old_unresolvable_host_reads_as_the_placeholder_and_keeps_the_fact(host_text):
    facts = read_openapi_rows(_old_rows(host_text))
    assert [(f.host, f.host_unresolved) for f in facts.plaintext] == [("unknown", True)]
    assert [(f.host, f.host_unresolved) for f in facts.operations] == [("unknown", True)]


def test_old_bad_declared_port_keeps_the_host_and_flags_it():
    fact = read_openapi_rows(_old_rows("api.example.com:99999")).plaintext[0]
    assert (fact.host, fact.port, fact.port_invalid) == ("api.example.com", 80, True)


@pytest.mark.parametrize("host_text,loopback", [
    ("localhost:8080", True), ("dev.localhost", True), ("127.0.0.1:3000", True), ("[::1]:9", True),
    ("10.0.0.5", False), ("127.0.0.1.example.com", False), ("api.example.com", False),
])
def test_loopback_rule_applies_to_old_rows_too(host_text, loopback):
    assert read_openapi_rows(_old_rows(host_text)).plaintext[0].loopback is loopback


def test_new_loopback_row_reads_as_loopback():
    rows = _new_rows(_spec(["http://localhost:8080"]))
    assert rows[0].severity == "INFO"
    assert read_openapi_rows(rows).plaintext[0].loopback is True


def test_old_operation_rows_of_one_scan_become_one_fact_in_row_id_order():
    paths = [f"GET /p{i}" for i in range(300)]
    rows = _old_rows("api.example.com:8080", paths=paths)
    shuffled = rows[:]
    random.Random(7).shuffle(shuffled)
    for source in (rows, shuffled, list(reversed(rows))):
        (op,) = read_openapi_rows(source).operations
        assert op.total == 300
        assert op.operations == tuple(paths[:20])
        assert op.omitted == 280


def test_operation_text_of_old_rows_is_sanitised_when_read():
    rows = _old_rows("a.example", paths=("GET /a\nb|c",))
    assert read_openapi_rows(rows).operations[0].operations == ("GET /a b/c",)


def test_a_broken_operations_note_gives_a_fact_with_unknown_total():
    good = _new_rows(_spec(["https://a.example"], OPS3))[0]
    for note in ("openapi_operations:{not json", "openapi_operations:[1,2]", "openapi_operations:",
                 NOTES_OPERATIONS_PREFIX + '{"total":"many","operations":5,"omitted":-1}', None, "junk"):
        row = copy.copy(_new_rows(_spec(["https://a.example"], OPS3))[0])
        row.tls_enum_notes = note
        facts = read_openapi_rows([row, good])
        broken = facts.operations[0]
        assert broken.total is None and broken.operations == () and (broken.omitted is None)
        assert broken.host == "a.example"
        assert facts.operations[1].total == 3


def test_a_broken_row_does_not_drop_the_others():
    class Weird:
        protocol = "OPENAPI"
        service_detail = "plaintext_server"
        host = object()
        port = "x"
        id = None
        scan_error = None
        scan_error_category = None
        scan_run_id = None
        push_payload_id = None
        tls_enum_notes = 5

    facts = read_openapi_rows([Weird(), *_old_rows("api.example.com")])
    assert {f.host for f in facts.plaintext} == {"unknown", "api.example.com"}


def test_facts_of_different_scans_are_kept_apart_by_scan_key():
    rows = _old_rows("api.example.com:8080", scan_run_id="2026-12-01T00:00:00")
    rows += [_old(10 + r.id, r.host, r.port, r.service_detail, scan_run_id="2026-12-02T00:00:00")
             for r in _old_rows("api.example.com:8080")]
    rows += [_old(40 + r.id, r.host, r.port, r.service_detail, push_payload_id="p1")
             for r in _old_rows("api.example.com:8080")]
    rows += [_old(60 + r.id, r.host, r.port, r.service_detail) for r in _old_rows("api.example.com:8080")]
    facts = read_openapi_rows(rows)
    assert [f.scan_key for f in facts.plaintext] == ["2026-12-01T00:00:00", "2026-12-02T00:00:00", "p1", None]
    assert [(f.scan_key, f.total) for f in facts.operations] == [
        ("2026-12-01T00:00:00", 3), ("2026-12-02T00:00:00", 3), ("p1", 3), (None, 3)]


def test_scan_run_id_wins_over_push_payload_id():
    row = _old(1, "a.example", 80, "plaintext_server", "HIGH", scan_run_id="S", push_payload_id="P")
    assert read_openapi_rows([row]).plaintext[0].scan_key == "S"


def test_d49_two_payloads_with_different_unnamed_specs_stay_two_facts():
    one = _new_rows(_spec(["http://{a}/v1"], {"/a": {"get": {}}}), push_payload_id="payload-1")
    two = _new_rows(_spec(["http://{b}/v2"], {"/b": {"get": {}}, "/c": {"get": {}}}), push_payload_id="payload-2")
    for index, row in enumerate(two, start=100):
        row.id = index
    facts = read_openapi_rows(one + two)
    assert [(f.host, f.port, f.host_unresolved, f.scan_key) for f in facts.plaintext] == [
        ("unknown", 80, True, "payload-1"), ("unknown", 80, True, "payload-2")]
    assert [(f.host, f.total, f.operations) for f in facts.operations] == [
        ("unknown", 1, ("GET /a",)), ("unknown", 2, ("GET /b", "GET /c"))]


def test_duplicate_old_plaintext_rows_of_one_scan_are_one_fact():
    rows = [_old(1, "api.example.com:8080", 80, "plaintext_server", "HIGH"),
            _old(2, "api.example.com:8080", 80, "plaintext_server", "HIGH"),
            _old(3, "api.example.com:8081", 80, "plaintext_server", "HIGH")]
    assert [(f.host, f.port) for f in read_openapi_rows(rows).plaintext] == [
        ("api.example.com", 8080), ("api.example.com", 8081)]


def test_rows_of_other_protocols_and_rows_with_a_scan_error_are_ignored():
    rows = _old_rows("api.example.com")
    rows.append(CryptoEndpoint(id=90, host="x", port=80, protocol="REST_FUZZ", service_detail="plaintext_server"))
    rows.append(CryptoEndpoint(id=91, host="x", port=0, protocol="OPENAPI", service_detail="plaintext_server",
                               scan_error="boom", scan_error_category="exception"))
    rows.append(CryptoEndpoint(id=92, host="x", port=0, protocol="OPENAPI",
                               service_detail="openapi-spec-validator not installed",
                               scan_error_category="missing_extra"))
    rows.append(CryptoEndpoint(id=93, host="x", port=443, protocol="OPENAPI", service_detail="security_scheme:k"))
    facts = read_openapi_rows(rows)
    assert len(facts.plaintext) == 1 and len(facts.operations) == 1


def test_reader_accepts_dict_rows_and_none():
    rows = [{"protocol": "OPENAPI", "host": "api.example.com:8080", "port": 80,
             "service_detail": "plaintext_server", "id": 1}]
    assert read_openapi_rows(rows).plaintext[0].port == 8080
    assert read_openapi_rows([]).plaintext == () and read_openapi_rows(iter(())).operations == ()


def test_reading_changes_no_row():
    rows = _old_rows(f"{USER}:{PW}@api.example.com:8080") + _new_rows(_spec(["http://a.example:81"], OPS3))
    before = [[str(getattr(r, c.name)) for c in r.__table__.columns] for r in rows]
    read_openapi_rows(rows)
    after = [[str(getattr(r, c.name)) for c in r.__table__.columns] for r in rows]
    assert before == after


def test_reader_imports_without_the_scanner_or_the_api_extra():
    code = (
        "import sys\n"
        "sys.modules['openapi_spec_validator'] = None\n"
        "import quirk.util.openapi_rows as m\n"
        "assert 'quirk.scanner.openapi_scanner' not in sys.modules, 'scanner imported'\n"
        "assert m.read_openapi_rows([]).plaintext == ()\n"
    )
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True,
                          close_fds=False, timeout=120)
    assert done.returncode == 0, done.stderr


# ---------------------------------------------------------------------------
# D-52: a backslash ends the authority (rows), and the API's host is not loopback when avoidable
# ---------------------------------------------------------------------------

def test_backslash_url_without_a_later_at_raises_a_high_row_for_the_host_before_it():
    (row,) = _plain(extract_crypto_posture(_spec(["http://a.example\\v1"], OPS3)))
    assert (row.host, row.port, row.severity) == ("a.example", 80, "HIGH")


@pytest.mark.parametrize("url", [
    "http://a.example\\@localhost", "http://localhost\\@api.example.com",
    "http://DOMAIN\\zuser:zpw9@h.example", "http://zuser:zp\\w9@h.example",
])
def test_ambiguous_backslash_authority_is_one_high_row_under_the_placeholder_and_stores_no_login(url):
    rows = extract_crypto_posture(_spec([url], OPS3))
    (row,) = _plain(rows)
    assert (row.host, row.port, row.severity) == ("unknown", 80, "HIGH")
    assert row.tls_enum_notes == 'openapi_server:{"flags":["host"]}'
    for r in rows:
        for text in _every_column(r):
            assert "zuser" not in text and "zpw9" not in text and "localhost" not in text and "a.example" not in text
    (fact,) = read_openapi_rows(_new_rows(_spec([url], OPS3))).plaintext
    assert (fact.host, fact.host_unresolved, fact.loopback) == ("unknown", True, False)


@pytest.mark.parametrize("host_text", [
    "a.example\\@localhost", "localhost\\@api.example.com",
    "DOMAIN\\zuser:zpw9@h.example", "zuser:zp\\w9@h.example",
])
def test_old_ambiguous_backslash_host_column_reads_as_the_placeholder_never_loopback(host_text):
    facts = read_openapi_rows(_old_rows(host_text))
    (fact,) = facts.plaintext
    assert (fact.host, fact.host_unresolved, fact.loopback, fact.port) == ("unknown", True, False, 80)
    assert "zuser" not in repr(facts) and "zpw9" not in repr(facts) and "localhost" not in repr(facts)


def test_old_backslash_host_column_without_an_at_reads_as_the_host_before_it():
    (fact,) = read_openapi_rows([_old(1, "a.example\\v1", 80, "plaintext_server", "HIGH")]).plaintext
    assert (fact.host, fact.loopback) == ("a.example", False)


def test_spec_listing_localhost_first_files_its_operations_under_the_first_non_loopback_server():
    rows = extract_crypto_posture(_spec(["http://localhost:8080", "https://api.example.com"], OPS3))
    (ops,) = _ops(rows)
    assert (ops.host, ops.port) == ("api.example.com", 443)


def test_loopback_only_spec_still_files_its_operations_under_the_first_resolved_server():
    rows = extract_crypto_posture(_spec(["http://{h}/x", "http://localhost:8080", "http://127.0.0.1:9"], OPS3))
    (ops,) = _ops(rows)
    assert (ops.host, ops.port) == ("localhost", 8080)


def test_spec_with_only_unresolved_servers_uses_the_first_one():
    rows = extract_crypto_posture(_spec(["http://{h}/x", "http://{g}/y"], OPS3))
    (ops,) = _ops(rows)
    assert ops.host == "unknown"


def test_security_scheme_rows_follow_the_same_primary_server():
    spec = _spec(["http://localhost:8080", "https://api.example.com"], OPS3,
                 components={"securitySchemes": {"k": {"type": "apiKey"}}})
    (row,) = [r for r in extract_crypto_posture(spec) if r.service_detail.startswith("security_scheme:")]
    assert (row.host, row.port) == ("api.example.com", 443)


@pytest.mark.parametrize("url,host,loopback", [
    ("http://[::1]:9000", "::1", True),
    ("http://[2001:db8::1]:8080/v1", "2001:db8::1", False),
    ("http://[fe80::1]", "fe80::1", False),
])
def test_a_new_row_with_a_bare_ipv6_host_is_read_as_that_host_not_as_unresolved(url, host, loopback):
    (fact,) = read_openapi_rows(_new_rows(_spec([url]))).plaintext
    assert (fact.host, fact.host_unresolved, fact.port_invalid, fact.loopback) == (host, False, False, loopback)
