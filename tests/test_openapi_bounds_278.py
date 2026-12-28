"""Phase 278 review fixes: spec-controlled size is bounded where text is cut and where rows are made.

Bounds are asserted by counting what was built (rows, characters, peak allocation), never by time.
"""
from __future__ import annotations

import logging
import tracemalloc

from quirk.engine.findings_evaluator import TITLE_OPENAPI_PLAINTEXT
from quirk.scanner import openapi_scanner as osc
from quirk.scanner.spec_base_path import _server_record
from quirk.util.openapi_rows import clean_text, read_openapi_rows
from tests.test_openapi_findings_278 import _both, _rows, _spec, _titled


def _old_clean_text(value, limit):
    try:
        text = str(value)
    except Exception:  # noqa: BLE001
        return ""
    text = "".join(ch if ch.isprintable() else " " for ch in text)
    return text.replace("|", "/")[:limit]


def test_clean_text_cut_first_gives_the_same_text_as_cleaning_first():
    mixed = "ab|c\x00d\ud83d\ue000\u200b\n\t é漢字|" * 40
    for value in (mixed, "", "|", "\x00" * 10, 12345, None, ["a|b"], mixed[:7]):
        for limit in (0, 1, 2, 7, 64, 100, 5000):
            assert clean_text(value, limit) == _old_clean_text(value, limit), (value, limit)


def test_clean_text_does_not_clean_what_it_cuts_off():
    big = "a" * 20_000_000
    tracemalloc.start()
    try:
        out = clean_text(big, 64)
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert out == "a" * 64
    assert peak < 1_000_000, peak


def test_a_server_url_is_cut_before_it_is_copied():
    url = "http://a.example/" + "x" * 2_000_000
    tracemalloc.start()
    try:
        record = _server_record(url, {})
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert record is not None and record.host == "a.example"
    assert peak < 1_000_000, peak


def test_a_stored_operation_text_is_cut_before_it_is_copied():
    from quirk.models import CryptoEndpoint

    row = CryptoEndpoint(host="a.example", port=443, protocol="OPENAPI",
                         service_detail="unauthenticated_endpoint:GET /" + "y" * 2_000_000)
    row.id = 1
    tracemalloc.start()
    try:
        facts = read_openapi_rows([row])
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert len(facts.operations[0].operations[0]) <= 200
    assert peak < 1_000_000, peak


def test_plaintext_servers_are_capped_and_the_finding_says_how_many_were_left_out():
    urls = [f"http://h{i}.example/v1" for i in range(500)]
    rows = [r for r in _rows(_spec(urls)) if r.service_detail == "plaintext_server"]
    assert len(rows) == 200
    found = _both(_rows(_spec(urls)))
    highs = _titled(found, TITLE_OPENAPI_PLAINTEXT)
    assert len(highs) == 200
    assert sum("300 more plain-HTTP servers" in f[4] for f in highs) == 1, "stated once"


def test_the_server_cap_keeps_a_non_loopback_server_that_comes_after_loopback_ones():
    urls = [f"http://localhost:{8000 + i}/" for i in range(250)] + ["http://real.example/"]
    found = _both(_rows(_spec(urls)))
    highs = _titled(found, TITLE_OPENAPI_PLAINTEXT)
    assert [f[0] for f in highs] == ["real.example"]
    assert "51 more plain-HTTP servers" in highs[0][4]


def test_up_to_the_cap_nothing_is_said_about_servers_left_out():
    urls = [f"http://h{i}.example/" for i in range(200)]
    found = _both(_rows(_spec(urls)))
    assert not any("more plain-HTTP" in f[4] for f in _titled(found, TITLE_OPENAPI_PLAINTEXT))


def test_security_scheme_rows_are_capped_and_a_warning_names_the_count(caplog):
    caplog.set_level(logging.WARNING)
    spec = _spec(schemes=[f"s{i}" for i in range(500)])
    rows = [r for r in osc.extract_crypto_posture(spec) if r.service_detail.startswith("security_scheme:")]
    assert len(rows) == 200
    assert any("300" in rec.getMessage() for rec in caplog.records), caplog.text
    caplog.clear()
    osc.extract_crypto_posture(_spec(schemes=[f"s{i}" for i in range(200)]))
    assert not caplog.records
