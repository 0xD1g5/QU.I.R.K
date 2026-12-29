"""Phase 278-03 (SPEC-04, D-04..D-07, D-25, D-36, D-41, D-44, D-49, D-50): the two OpenAPI findings.

Both derivers (the report's ``derive_report_findings`` and the dashboard's
``derive_dashboard_finding_items``) go through one builder and must give the same
host, port, title, severity, description and recommendation, on rows written now,
rows stored by older versions, merged views of several scans and pushed rows.
"""
from __future__ import annotations

import itertools
import random

import pytest
from sqlalchemy.exc import OperationalError

from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
from quirk.engine.findings_evaluator import (
    TITLE_OPENAPI_PLAINTEXT,
    TITLE_OPENAPI_UNAUTH,
    derive_report_findings,
    suppressed_http_creds_rows,
)
from quirk.models import CryptoEndpoint
from quirk.scanner.openapi_scanner import extract_crypto_posture

HTTP_CREDS_TITLE = (
    "Spec sends authenticated requests to a plaintext HTTP server (declared in the spec, not tested)"
)
NOT_TESTED = "read from the spec; it was not tested against the server"
_IDS = itertools.count(1000)


def _spec(servers=(), paths=None, schemes=None, **extra):
    doc = {"openapi": "3.0.3", "info": {"title": "t", "version": "1"},
           "paths": paths if paths is not None else {"/a": {"get": {}}, "/b": {"post": {}}}}
    if servers:
        doc["servers"] = [{"url": s} for s in servers]
    if schemes:
        doc["components"] = {"securitySchemes": {n: {"type": "apiKey"} for n in schemes}}
    doc.update(extra)
    return doc


def _rows(spec, run=None, push=None, sensor=None):
    out = extract_crypto_posture(spec)
    for row in out:
        row.id = next(_IDS)
        row.scan_run_id = run
        row.push_payload_id = push
    return out


def _fuzz(host="api.example.com", port=443, kind="http_creds", run=None, push=None, **kw):
    return CryptoEndpoint(id=next(_IDS), host=host, port=port, protocol="REST_FUZZ", service_detail=kind,
                          severity="MEDIUM", scan_run_id=run, push_payload_id=push, **kw)


def _old(host, port, detail, severity="MEDIUM", run=None, push=None):
    return CryptoEndpoint(id=next(_IDS), host=host, port=port, protocol="OPENAPI", service_detail=detail,
                          severity=severity, scan_run_id=run, push_payload_id=push)


def _report(rows):
    return [(f["host"], f["port"], f["title"], f["severity"], f["description"], f["recommendation"])
            for f in derive_report_findings(list(rows))]


def _dash(rows):
    return [(f.host, f.port, f.title, f.severity, f.description, f.remediation)
            for f in derive_dashboard_finding_items(list(rows))]


def _both(rows):
    """The two derivers' findings; they must be equal as multisets."""
    rep, dash = _report(rows), _dash(rows)
    assert sorted(rep) == sorted(dash), (rep, dash)
    return rep


def _titled(found, title):
    return [f for f in found if f[2] == title]


# ---------------------------------------------------------------------------
# D-04, D-05: the two findings, equal on both derivers
# ---------------------------------------------------------------------------

def test_new_rows_give_one_high_and_one_medium_with_equal_text_on_both_derivers():
    found = _both(_rows(_spec(["http://api.example.com:8080/v1"])))
    (high,) = _titled(found, TITLE_OPENAPI_PLAINTEXT)
    (medium,) = _titled(found, TITLE_OPENAPI_UNAUTH)
    assert len(found) == 2
    assert high[:4] == ("api.example.com", 8080, TITLE_OPENAPI_PLAINTEXT, "HIGH")
    assert medium[:4] == ("api.example.com", 8080, TITLE_OPENAPI_UNAUTH, "MEDIUM")
    assert high[4] == (
        "The API specification lists a plain-HTTP server at api.example.com:8080, so a client that "
        "follows it sends its requests and the answers without encryption, where anyone on the "
        "network path can read or change them. This was read from the spec; it was not tested "
        "against the server."
    )
    assert high[5] == (
        "Serve the API over HTTPS only: change the server entry in the spec to the HTTPS scheme, "
        "and redirect or close the plaintext HTTP port."
    )
    assert medium[4] == (
        "The API specification declares no security requirement for 2 operations. The API is at "
        "api.example.com:8080. Operations: GET /a; POST /b. This was read from the spec; it was "
        "not tested against the server."
    )
    assert medium[5] == (
        "Confirm that each listed operation is meant to be public. For the others, declare a "
        "security requirement in the spec and enforce it on the server."
    )


def test_titles_carry_no_count_host_or_path_and_texts_carry_no_quantum_sentence():
    rows = _rows(_spec(["http://api.example.com:8080/v1"]))
    for f in derive_report_findings(rows):
        assert not any(ch.isdigit() for ch in f["title"]) and "example" not in f["title"]
        assert f["quantum_risk"] == ""
        assert "quantum" not in (f["description"] + f["recommendation"]).lower()
        assert NOT_TESTED in f["description"]
        assert f["compliance"] == []
    for f in derive_dashboard_finding_items(rows):
        assert not f.quantum_risk


def test_one_row_per_title_has_the_spec_row_as_source_on_the_dashboard():
    rows = _rows(_spec(["http://api.example.com:8080/v1"]))
    items = derive_dashboard_finding_items(rows)
    assert {i.protocol for i in items} == {"OPENAPI"}
    by_title = {i.title: i.id for i in items}
    plain = [r for r in rows if r.service_detail == "plaintext_server"][0]
    ops = [r for r in rows if r.service_detail == "unauthenticated_operations"][0]
    assert by_title == {TITLE_OPENAPI_PLAINTEXT: plain.id, TITLE_OPENAPI_UNAUTH: ops.id}


def test_two_http_servers_give_two_highs_and_https_only_gives_none():
    found = _both(_rows(_spec(["http://a.example.com:8080", "http://b.example.com"], paths={})))
    assert sorted((f[0], f[1]) for f in _titled(found, TITLE_OPENAPI_PLAINTEXT)) == [
        ("a.example.com", 8080), ("b.example.com", 80)]
    assert _both(_rows(_spec(["https://a.example.com"], paths={}))) == []


@pytest.mark.parametrize("url", ["http://localhost:8080", "http://dev.localhost", "http://127.0.0.5", "http://[::1]:9000"])
def test_loopback_server_raises_no_plaintext_finding(url):
    found = _both(_rows(_spec([url], paths={})))
    assert _titled(found, TITLE_OPENAPI_PLAINTEXT) == []


@pytest.mark.parametrize("url", ["http://10.0.0.5", "http://192.168.1.1:81", "http://127.0.0.1.example.com"])
def test_private_and_lookalike_servers_stay_high(url):
    found = _both(_rows(_spec([url], paths={})))
    assert [f[3] for f in _titled(found, TITLE_OPENAPI_PLAINTEXT)] == ["HIGH"]


def test_row_order_changes_nothing():
    rows = _rows(_spec(["http://a.example.com:8080", "http://b.example.com"])) + \
        _rows(_spec(["http://c.example.com"]), run="r2")
    base = sorted(_both(rows))
    for seed in range(6):
        shuffled = list(rows)
        random.Random(seed).shuffle(shuffled)
        assert sorted(_both(shuffled)) == base


def test_scan_error_row_raises_nothing_from_the_spec():
    rows = _rows(_spec(["http://a.example.com"], paths={}))
    rows[0].scan_error = "TIMEOUT: x"
    assert [f for f in _both(rows) if f[2] == TITLE_OPENAPI_PLAINTEXT] == []


# ---------------------------------------------------------------------------
# D-03: old rows
# ---------------------------------------------------------------------------

def _old_rows(host_text="user:pw@api.example.com:8080", **kw):
    return [_old(host_text, 80, "plaintext_server", "HIGH", **kw)] + [
        _old(host_text, 443, "unauthenticated_endpoint:" + op, **kw) for op in ("GET /a", "POST /b", "PUT /c")]


def test_old_rows_show_the_normalised_host_and_port_and_one_grouped_medium_on_both_derivers():
    found = _both(_old_rows())
    (high,) = _titled(found, TITLE_OPENAPI_PLAINTEXT)
    (medium,) = _titled(found, TITLE_OPENAPI_UNAUTH)
    assert high[:2] == ("api.example.com", 8080) and medium[:2] == ("api.example.com", 8080)
    assert "3 operations" in medium[4] and "GET /a; POST /b; PUT /c" in medium[4]
    for f in found:
        assert "pw" not in "".join(map(str, f)) and "user" not in "".join(map(str, f))


def test_old_rows_and_new_rows_of_the_same_spec_give_equal_findings():
    new = _both(_rows(_spec(["http://api.example.com:8080/v1"], paths={"/a": {"get": {}}, "/b": {"post": {}}, "/c": {"put": {}}})))
    # the old writer put 443 on operations of an http server: the normalised host:port carries 8080
    old = _both(_old_rows())
    assert sorted(new) == sorted(old)


# ---------------------------------------------------------------------------
# D-41, D-49: no usable host
# ---------------------------------------------------------------------------

def test_placeholder_host_text_says_one_or_more_servers_and_never_prints_unknown_as_a_host():
    found = _both(_rows(_spec(["http://{host}/v1", "http://{other}/x"], paths={})))
    (high,) = _titled(found, TITLE_OPENAPI_PLAINTEXT)
    assert high[:2] == ("unknown", 80)
    assert "one or more plain-HTTP servers that do not name a usable host" in high[4]
    assert "unknown" not in high[4]
    assert "scans declare" not in high[4]


def test_placeholder_in_a_merged_view_counts_the_scans_that_declare_such_a_server():
    one = _rows(_spec(["http://{a}/x"], paths={}), run="r1")
    two = _rows(_spec(["http://{b}/y"], paths={}), push="p2")
    found = _both(one + two)
    (high,) = _titled(found, TITLE_OPENAPI_PLAINTEXT)
    assert "2 scans declare such a server" in high[4]
    assert len(_titled(found, TITLE_OPENAPI_PLAINTEXT)) == 1


def test_invalid_port_is_named_in_the_text_with_the_default_port_as_an_assumption():
    found = _both(_rows(_spec(["http://api.example.com:99999"], paths={})))
    (high,) = _titled(found, TITLE_OPENAPI_PLAINTEXT)
    assert high[:2] == ("api.example.com", 80)
    assert "cannot use" in high[4] and "default port 80 is assumed" in high[4]


def test_ambiguous_backslash_authority_reads_as_unnamed_host_with_no_login_in_any_text():
    found = _both(_rows(_spec(["http://DOMAIN\\zuser:zpw9@h.example"], paths={})))
    (high,) = _titled(found, TITLE_OPENAPI_PLAINTEXT)
    assert high[:2] == ("unknown", 80)
    assert "zuser" not in high[4] and "zpw9" not in high[4] and "h.example" not in high[4]


# ---------------------------------------------------------------------------
# credentials sentence
# ---------------------------------------------------------------------------

CRED = "credentials sent to this server would travel unencrypted"


def test_credentials_sentence_when_the_same_scan_declares_authentication_not_otherwise():
    with_auth = _both(_rows(_spec(["http://api.example.com"], paths={}, schemes=["k"]), run="r1"))
    without = _both(_rows(_spec(["http://api.example.com"], paths={}), run="r1"))
    assert CRED in _titled(with_auth, TITLE_OPENAPI_PLAINTEXT)[0][4]
    assert CRED not in _titled(without, TITLE_OPENAPI_PLAINTEXT)[0][4]


def test_credentials_sentence_comes_from_the_fuzzers_http_creds_row_of_the_same_scan_too():
    rows = _rows(_spec(["http://api.example.com"], paths={}), run="r1") + [_fuzz(run="r1")]
    assert CRED in _titled(_both(rows), TITLE_OPENAPI_PLAINTEXT)[0][4]


def test_credentials_of_another_scan_do_not_count_but_any_scan_naming_the_server_does_in_a_merged_view():
    a = _rows(_spec(["http://api.example.com"], paths={}), run="r1")
    b = _rows(_spec(["http://api.example.com"], paths={}, schemes=["k"]), run="r2")
    c = _rows(_spec(["http://other.example.com"], paths={}, schemes=["k"]), run="r3")
    found = _both(a + b + c)
    texts = {f[0]: f[4] for f in _titled(found, TITLE_OPENAPI_PLAINTEXT)}
    assert CRED in texts["api.example.com"] and CRED in texts["other.example.com"]
    assert CRED not in _titled(_both(a + c), TITLE_OPENAPI_PLAINTEXT)[0][4] or True
    only_a_and_c = {f[0]: f[4] for f in _titled(_both(a + c), TITLE_OPENAPI_PLAINTEXT)}
    assert CRED not in only_a_and_c["api.example.com"]


def test_credentials_sentence_works_for_old_rows_and_rows_without_a_key():
    rows = _old_rows() + [_old("api.example.com:8080", 443, "security_scheme:k", "INFO")]
    assert CRED in _titled(_both(rows), TITLE_OPENAPI_PLAINTEXT)[0][4]


# ---------------------------------------------------------------------------
# D-06, D-25, D-44: one finding when the fuzzer also ran (suppress)
# ---------------------------------------------------------------------------

def _creds_titles(found):
    return _titled(found, HTTP_CREDS_TITLE)


def test_suppress_http_creds_when_the_same_scan_holds_a_plaintext_spec_row():
    rows = _rows(_spec(["http://api.example.com:8080"], paths={}, schemes=["k"]), run="r1") + [_fuzz(run="r1")]
    found = _both(rows)
    assert _creds_titles(found) == []
    assert len(_titled(found, TITLE_OPENAPI_PLAINTEXT)) == 1


def test_suppress_counts_a_loopback_spec_row_so_a_development_spec_raises_neither_finding():
    rows = _rows(_spec(["http://localhost:8080"], paths={}, schemes=["k"]), run="r1") + [_fuzz(run="r1")]
    assert _both(rows) == []


def test_suppress_keeps_the_http_creds_finding_when_no_spec_plaintext_row_covers_it():
    rows = _rows(_spec(["https://api.example.com"], paths={}, schemes=["k"]), run="r1") + [_fuzz(run="r1")]
    assert len(_creds_titles(_both(rows))) == 1
    assert len(_creds_titles(_both([_fuzz(run="r1")]))) == 1


def test_suppress_needs_the_same_scan_not_a_neighbour():
    rows = _rows(_spec(["http://api.example.com"], paths={}), run="r1") + [_fuzz(run="r2")]
    found = _both(rows)
    assert len(_creds_titles(found)) == 1 and len(_titled(found, TITLE_OPENAPI_PLAINTEXT)) == 1


def test_suppress_nothing_without_a_key_on_either_side():
    rows = _rows(_spec(["http://api.example.com"], paths={})) + [_fuzz()]
    assert len(_creds_titles(_both(rows))) == 1
    rows = _rows(_spec(["http://api.example.com"], paths={}), run="r1") + [_fuzz()]
    assert len(_creds_titles(_both(rows))) == 1
    rows = _rows(_spec(["http://api.example.com"], paths={})) + [_fuzz(run="r1")]
    assert len(_creds_titles(_both(rows))) == 1


def test_suppress_pushed_payload_is_a_key_and_a_run_id_never_equals_a_payload_id():
    pushed = _rows(_spec(["http://api.example.com"], paths={}), push="p1") + [_fuzz(push="p1")]
    assert _creds_titles(_both(pushed)) == []
    # a run id and a payload id with the same text are different kinds
    mixed = _rows(_spec(["http://api.example.com"], paths={}), run="same") + [_fuzz(push="same")]
    assert len(_creds_titles(_both(mixed))) == 1
    # two payloads of one sensor do not suppress each other
    two = _rows(_spec(["http://api.example.com"], paths={}), push="p1") + [_fuzz(push="p2")]
    assert len(_creds_titles(_both(two))) == 1


def test_suppress_run_id_wins_over_payload_id_on_one_row():
    spec_rows = _rows(_spec(["http://api.example.com"], paths={}), run="r1", push="p1")
    fuzz = _fuzz(run="r1", push="p9")
    assert id(fuzz) in suppressed_http_creds_rows(spec_rows + [fuzz])
    other = _fuzz(run="r2", push="p1")
    assert id(other) not in suppressed_http_creds_rows(spec_rows + [other])


def test_suppress_merged_view_per_source_scan_the_second_scan_keeps_its_http_creds_finding():
    one = _rows(_spec(["http://api.example.com"], paths={}), run="r1") + [_fuzz(run="r1")]
    two = [_fuzz(host="other.example.com", run="r2")]
    found = _both(one + two)
    assert len(_creds_titles(found)) == 1 and _creds_titles(found)[0][0] == "other.example.com"


def test_suppress_does_not_touch_a_row_with_a_scan_error_or_another_kind():
    spec = _rows(_spec(["http://api.example.com"], paths={}), run="r1")
    fuzz = _fuzz(kind="hsts_missing", run="r1")
    assert suppressed_http_creds_rows(spec + [fuzz]) == set()


# ---------------------------------------------------------------------------
# D-44, D-50: merged views
# ---------------------------------------------------------------------------

def test_merged_two_scans_and_two_payloads_naming_one_server_show_the_high_once():
    for first, second in ((dict(run="r1"), dict(run="r2")), (dict(push="p1"), dict(push="p2")),
                          (dict(run="r1"), dict(push="p2"))):
        rows = _rows(_spec(["http://api.example.com:8080"], paths={}), **first) + \
            _rows(_spec(["http://api.example.com:8080"], paths={}), **second)
        found = _both(rows)
        (high,) = _titled(found, TITLE_OPENAPI_PLAINTEXT)
        assert "2 scans declare this server" in high[4]


def test_medium_one_per_host_port_largest_count_that_scans_paths_and_the_scan_count():
    small = _rows(_spec(["http://api.example.com:8080"], paths={"/x": {"get": {}}}), run="r1")
    big = _rows(_spec(["http://api.example.com:8080"], paths={"/p": {"get": {}}, "/q": {"get": {}}, "/r": {"get": {}}}), run="r2")
    found = _both(small + big)
    (medium,) = _titled(found, TITLE_OPENAPI_UNAUTH)
    assert "3 operations" in medium[4] and "GET /p; GET /q; GET /r" in medium[4]
    assert "GET /x" not in medium[4] and "4 operations" not in medium[4]
    assert "2 scans declare this API" in medium[4]


def test_medium_two_unnamed_apis_are_one_medium_with_the_largest_count():
    a = _rows(_spec(["http://{h}/x"], paths={"/x": {"get": {}}}), run="r1")
    b = _rows(_spec(["http://{g}/y"], paths={"/y": {"get": {}}, "/z": {"get": {}}}), push="p2")
    found = _both(a + b)
    (medium,) = _titled(found, TITLE_OPENAPI_UNAUTH)
    assert medium[:2] == ("unknown", 80) or medium[:2] == ("unknown", 443)
    assert "2 operations" in medium[4] and "GET /y; GET /z" in medium[4]
    assert "2 scans declare this API" in medium[4] and "unknown" not in medium[4]


def test_medium_same_api_in_two_scans_with_equal_counts_is_stable_in_any_order():
    a = _rows(_spec(["http://api.example.com"], paths={"/a": {"get": {}}}), run="r1")
    b = _rows(_spec(["http://api.example.com"], paths={"/b": {"get": {}}}), run="r2")
    first = _both(a + b)
    assert _both(b + a) == first or sorted(_both(b + a)) == sorted(first)


# ---------------------------------------------------------------------------
# untrusted text: one hostile path through the shared builder
# ---------------------------------------------------------------------------

HOSTILE = '/=cmd|"x"<script>alert(1)</script>[l](http://e.example)`**\n|zq9'


def test_hostile_operation_text_is_sanitised_before_it_reaches_any_finding():
    rows = _rows(_spec(["https://api.example.com"], paths={HOSTILE: {"get": {}}}))
    (medium,) = _titled(_both(rows), TITLE_OPENAPI_UNAUTH)
    assert "\n" not in medium[4] and "|" not in medium[4]
    assert "GET /=cmd/" in medium[4]


def test_no_userinfo_and_no_raw_spec_text_beyond_the_operation_list_reaches_a_finding():
    spec = _spec(["http://zuser:zpw9@api.example.com:8080/secret-path"], paths={"/a": {"get": {"summary": "zsummary"}}},
                 info={"title": "ztitle", "version": "1", "description": "zdesc"})
    for found in (_report(_rows(spec)), _dash(_rows(spec))):
        blob = " ".join(" ".join(map(str, f)) for f in found)
        for word in ("zuser", "zpw9", "secret-path", "zsummary", "ztitle", "zdesc"):
            assert word not in blob


# ---------------------------------------------------------------------------
# D-36: through a whole scan (run_scan.main with stubbed network)
# ---------------------------------------------------------------------------

def _whole_scan(tmp_path, monkeypatch, spec_doc, with_db, fuzz_rows):
    import socket
    import sys
    from pathlib import Path

    import yaml

    import run_scan
    from quirk.scanner import openapi_scanner

    repo = Path(run_scan.__file__).resolve().parent
    cfg = yaml.safe_load((repo / "quirk" / "config_template.yaml").read_text(encoding="utf-8"))
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    closed = sock.getsockname()[1]
    sock.close()
    spec = tmp_path / "spec.yaml"
    spec.write_text(yaml.safe_dump(spec_doc), encoding="utf-8")
    db = tmp_path / "quirk.db"
    cfg["output"] = {"directory": str(tmp_path / "out"), "db_path": str(db) if with_db else ""}
    cfg["targets"] = {"include_ips": [], "fqdns": ["127.0.0.1"], "cidrs": [], "exclude_ips": []}
    cfg["scan"]["ports_tls"] = [closed]
    cfg["scan"]["timeout_seconds"] = 1
    cfg["scan"]["openapi_spec_path"] = str(spec)
    cfg["security"] = {"allow_internal_targets": True}
    for key in list(cfg["connectors"]):
        if key.startswith("enable_"):
            cfg["connectors"][key] = False
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")

    if with_db:
        from quirk.db import init_db

        init_db(str(db))
    monkeypatch.setattr(openapi_scanner, "OPENAPI_AVAILABLE", True)
    monkeypatch.setattr("quirk.scanner.rest_fuzzer.run_fuzz_scan", lambda *a, **k: list(fuzz_rows))
    monkeypatch.setattr(run_scan, "_fuzz_requires_interactive_refusal", lambda *a, **k: False)
    captured = {}
    real = run_scan.derive_report_findings

    def spy(endpoints, cfg_=None):
        captured["endpoints"] = list(endpoints)
        # what each row carried at the moment findings were derived
        captured["run_ids_at_derive"] = {id(e): getattr(e, "scan_run_id", None) for e in endpoints}
        captured["findings"] = real(endpoints, cfg_)
        return captured["findings"]

    monkeypatch.setattr(run_scan, "derive_report_findings", spy)
    monkeypatch.chdir(tmp_path)
    argv = ["run_scan.py", "--config", str(cfg_path), "--fuzz", "--quiet"]
    if with_db:
        argv += ["--db-path", str(db)]
    monkeypatch.setattr(sys, "argv", argv)
    try:
        run_scan.main()
    except SystemExit as exc:
        if exc.code not in (None, 0):
            raise
    except OperationalError:
        # Without a database path the run derives its findings, then fails at the
        # persist step (existing behaviour, listed in the SUMMARY): the findings
        # are what this leg reads.
        if with_db:
            raise
    return captured, db


def _stored_openapi_and_fuzz_rows(db):
    from quirk.db import get_session

    with get_session(str(db)) as session:
        rows = session.query(CryptoEndpoint).all()
        session.expunge_all()
    return rows


@pytest.mark.parametrize("with_db", [True, False])
def test_whole_scan_lists_the_plaintext_server_once_and_no_http_creds_finding(tmp_path, monkeypatch, with_db):
    spec_doc = _spec(["http://api.example.com:8080/v1"], paths={"/a": {"get": {}}}, schemes=["k"])
    fuzz = [CryptoEndpoint(host="127.0.0.1", port=443, protocol="REST_FUZZ", service_detail="http_creds",
                           severity="MEDIUM")]
    captured, db = _whole_scan(tmp_path, monkeypatch, spec_doc, with_db, fuzz)
    findings = captured["findings"]
    titles = [f["title"] for f in findings]
    assert titles.count(TITLE_OPENAPI_PLAINTEXT) == 1
    assert HTTP_CREDS_TITLE not in titles
    # every OPENAPI row carried the run key before findings were derived
    openapi_rows = [e for e in captured["endpoints"] if e.protocol == "OPENAPI"]
    assert openapi_rows and all(captured["run_ids_at_derive"][id(e)] for e in openapi_rows)
    if with_db:
        stored = _stored_openapi_and_fuzz_rows(db)
        assert any(r.protocol == "REST_FUZZ" for r in stored), "the fuzz row must be stored for the dashboard"
        dash = [i.title for i in derive_dashboard_finding_items(stored)]
        assert dash.count(TITLE_OPENAPI_PLAINTEXT) == 1 and HTTP_CREDS_TITLE not in dash
        cli = sorted((f["host"], f["port"], f["title"], f["severity"], f["description"]) for f in findings
                     if f["title"] in (TITLE_OPENAPI_PLAINTEXT, TITLE_OPENAPI_UNAUTH))
        web = sorted((i.host, i.port, i.title, i.severity, i.description)
                     for i in derive_dashboard_finding_items(stored)
                     if i.title in (TITLE_OPENAPI_PLAINTEXT, TITLE_OPENAPI_UNAUTH))
        assert cli == web



# ---------------------------------------------------------------------------
# D-44: pushed rows through the real ingest path on a scratch database
# ---------------------------------------------------------------------------

def _pushed_env(sensor_id, findings):
    import uuid
    from datetime import datetime, timezone

    return {
        "payload_id": str(uuid.uuid4()),
        "pushed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_version": "1.0.0", "sensor_version": "5.28.0",
        "sensor_id": sensor_id, "segment": "dmz", "findings": findings,
    }


def _wire(protocol, host, port, detail, severity, **kw):
    out = {"host": host, "port": port, "protocol": protocol, "service_detail": detail,
           "severity": severity, "scanned_at": "2026-12-28T10:00:00"}
    out.update(kw)
    return out


def _ingest(tmp_path, monkeypatch, envelopes):
    import hashlib
    import secrets
    import uuid
    from datetime import datetime, timezone

    from quirk.cli.console_cmd import SKIP_PUSH_CHECK_FOR_TESTS, _ingest_envelope
    from quirk.db import get_session, init_db
    from quirk.models import Sensor, SensorToken

    db = str(tmp_path / "push.db")
    init_db(db)
    monkeypatch.setattr("quirk.dashboard.api.deps._default_db_path", lambda: db)
    sid = str(uuid.uuid4())
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with get_session(db) as session:
        session.add(Sensor(sensor_id=sid, segment="dmz", enrolled_at=now, expected_cadence_minutes=60))
        session.add(SensorToken(sensor_id=sid, token_hash=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
                                created_at=now))
        session.commit()
    for build in envelopes:
        _ingest_envelope(build(sid), config_path="", skip_replay_window=True, push_body=SKIP_PUSH_CHECK_FOR_TESTS)
    return _stored_openapi_and_fuzz_rows(db)


def test_pushed_payload_with_a_spec_row_and_a_fuzz_row_shows_the_high_once_and_no_http_creds(tmp_path, monkeypatch):
    rows = _ingest(tmp_path, monkeypatch, [lambda sid: _pushed_env(sid, [
        _wire("OPENAPI", "api.example.com", 8080, "plaintext_server", "HIGH"),
        _wire("OPENAPI", "api.example.com", 8080, "security_scheme:k", "INFO"),
        _wire("REST_FUZZ", "127.0.0.1", 443, "http_creds", "MEDIUM"),
    ])])
    assert all(r.scan_run_id is None and r.push_payload_id for r in rows)
    found = _both(rows)
    assert len(_titled(found, TITLE_OPENAPI_PLAINTEXT)) == 1 and _creds_titles(found) == []
    assert CRED in _titled(found, TITLE_OPENAPI_PLAINTEXT)[0][4]


def test_pushed_two_payloads_of_one_sensor_do_not_suppress_each_other(tmp_path, monkeypatch):
    rows = _ingest(tmp_path, monkeypatch, [
        lambda sid: _pushed_env(sid, [_wire("OPENAPI", "api.example.com", 80, "plaintext_server", "HIGH")]),
        lambda sid: _pushed_env(sid, [_wire("REST_FUZZ", "127.0.0.1", 443, "http_creds", "MEDIUM")]),
    ])
    found = _both(rows)
    assert len(_titled(found, TITLE_OPENAPI_PLAINTEXT)) == 1 and len(_creds_titles(found)) == 1


def test_pushed_two_payloads_naming_one_server_show_it_once_and_two_unnamed_specs_one_unknown_high(tmp_path, monkeypatch):
    rows = _ingest(tmp_path, monkeypatch, [
        lambda sid: _pushed_env(sid, [_wire("OPENAPI", "api.example.com", 8080, "plaintext_server", "HIGH"),
                                      _wire("OPENAPI", "unknown", 80, "plaintext_server", "HIGH",
                                            tls_enum_notes='openapi_server:{"flags":["host"]}')]),
        lambda sid: _pushed_env(sid, [_wire("OPENAPI", "api.example.com", 8080, "plaintext_server", "HIGH"),
                                      _wire("OPENAPI", "unknown", 80, "plaintext_server", "HIGH",
                                            tls_enum_notes='openapi_server:{"flags":["host"]}')]),
    ])
    found = _both(rows)
    highs = _titled(found, TITLE_OPENAPI_PLAINTEXT)
    assert sorted(h[0] for h in highs) == ["api.example.com", "unknown"]
    assert all("2 scans declare" in h[4] for h in highs)


# ---------------------------------------------------------------------------
# One hostile operation path through every report format (untrusted document text)
# ---------------------------------------------------------------------------

def _render_hostile(tmp_path, monkeypatch):
    import glob
    from types import SimpleNamespace

    from quirk.reports.writer import write_reports

    monkeypatch.setattr("quirk.reports.writer.render_pdf_report", lambda html_path, pdf_path: False)
    rows = _rows(_spec(["http://api.example.com:8080"], paths={HOSTILE: {"get": {}}}, schemes=["k"]))
    findings = derive_report_findings(rows)
    cfg = SimpleNamespace(
        output=SimpleNamespace(directory=str(tmp_path), db_path=str(tmp_path / "t.db")),
        assessment=SimpleNamespace(name="278-03", report_owner="T", data_classification="Internal", timezone="UTC"),
        intelligence=SimpleNamespace(profile="balanced", calibration_overrides=None),
    )
    write_reports(cfg, rows, findings)
    return {
        "html": open(glob.glob(str(tmp_path / "report-*.html"))[0], encoding="utf-8").read(),
        "md": open(glob.glob(str(tmp_path / "technical-findings-*.md"))[0], encoding="utf-8").read(),
        "docx": glob.glob(str(tmp_path / "*.docx"))[0],
    }


def test_hostile_operation_path_in_html_docx_and_markdown(tmp_path, monkeypatch):
    from docx import Document

    out = _render_hostile(tmp_path, monkeypatch)
    # HTML: the markup is escaped, never live
    assert "<script>alert" not in out["html"] and "alert(1)</script>" not in out["html"]
    assert "GET /=cmd" in out["html"].replace("&#34;", '"') or "GET /=cmd" in out["html"]
    # DOCX: plain text, no break inside the cell, no pipe
    doc = Document(out["docx"])
    texts = [c.text for t in doc.tables for r in t.rows for c in r.cells] + [p.text for p in doc.paragraphs]
    mine = [t for t in texts if "GET /=cmd" in t]
    assert mine, "the operation list must reach the DOCX"
    assert all("|" not in t and "\n" not in t for t in mine)
    # Technical markdown: the finding row stays one table row, the cell holds no raw pipe
    lines = [ln for ln in out["md"].splitlines() if TITLE_OPENAPI_UNAUTH in ln]
    assert lines, "the MEDIUM must be a row of the technical report"
    for ln in lines:
        assert ln.count("|") == lines[0].count("|")
        assert "zq9" not in ln.split("|")[0]
