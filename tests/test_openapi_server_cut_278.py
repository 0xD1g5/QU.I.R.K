"""Phase 278 review fixes: a server URL that is cut is never read as if it were whole.

No host is taken from text that was cut inside its authority; the server is kept under the
placeholder host with the host flag (D-41), and no part of a login reaches any row.
"""
from __future__ import annotations

import pytest

from quirk.scanner.openapi_scanner import extract_crypto_posture
from quirk.scanner.spec_base_path import FLAG_HOST, PLACEHOLDER_HOST, spec_servers

LOGIN = "zuser:zpw9@"


def _rows_text(spec):
    rows = extract_crypto_posture(spec)
    text = []
    for row in rows:
        text.extend(str(getattr(row, c.name)) for c in row.__table__.columns)
    return rows, "\n".join(text)


def _oas3(url, **variables):
    server = {"url": url}
    if variables:
        server["variables"] = {k: {"default": v} for k, v in variables.items()}
    return {"openapi": "3.0.3", "info": {"title": "t", "version": "1"}, "servers": [server],
            "paths": {}}


def _one(url, **variables):
    found = spec_servers(_oas3(url, **variables))
    assert len(found) == 1, found
    return found[0]


def _unnamed(server):
    assert server.host == PLACEHOLDER_HOST and FLAG_HOST in server.flags, server


def test_a_long_userinfo_is_not_read_as_the_host():
    url = "http://zuser:" + "p" * 600 + "zpw9@real.example/v1"
    server = _one(url)
    _unnamed(server)
    _rows, text = _rows_text(_oas3(url))
    assert "zuser" not in text and "zpw9" not in text


def test_tabs_in_the_userinfo_do_not_move_the_cut():
    url = "http://zuser" + "\t" * 100_000 + ":zpw9@real.example/v1"
    server = _one(url)
    assert server.host == "real.example" and not server.flags
    _rows, text = _rows_text(_oas3(url))
    assert "zuser" not in text and "zpw9" not in text


def test_so_many_tabs_that_the_authority_is_not_reached_keeps_the_server_unnamed():
    url = "http://zuser" + "\t" * 1_000_000 + ":zpw9@real.example/v1"
    _unnamed(_one(url))
    rows, text = _rows_text(_oas3(url))
    assert any(r.service_detail == "plaintext_server" for r in rows)
    assert "zuser" not in text and "zpw9" not in text and "real.example" not in text


def test_leading_whitespace_is_skipped_up_to_its_bound():
    assert _one(" " * 3000 + "\t\n" * 500 + "http://a.example/v1").host == "a.example"
    assert spec_servers(_oas3(" " * 200_000 + "http://a.example/v1")) == []  # no scheme was seen


def test_a_long_path_still_gives_the_right_host():
    server = _one("http://real.example:8080/" + "p" * 2_000_000)
    assert (server.host, server.port, server.flags) == ("real.example", 8080, ())
    server = _one("http://real.example?" + "q" * 2_000_000 + LOGIN)
    assert (server.host, server.flags) == ("real.example", ())


def test_an_authority_with_no_end_in_the_kept_part_is_unnamed():
    _unnamed(_one("http://" + "h" * 5000))
    _unnamed(_one("http://" + "h" * 300 + "\t" * 5000 + "." + "i" * 300))


def test_a_long_variable_default_keeps_the_server_unnamed():
    _unnamed(_one("http://{h}/v1", h="a" * 200 + "." + LOGIN.replace("@", "")))


def test_a_long_swagger_2_host_is_not_read_as_a_host():
    spec = {"swagger": "2.0", "schemes": ["http"], "host": "zuser" + "u" * 2_000_000 + ":zpw9@real.example",
            "paths": {}}
    found = spec_servers(spec)
    assert len(found) == 1
    _unnamed(found[0])
    _rows, text = _rows_text(spec)
    assert "zpw9" not in text and "real.example" not in text
    spec["host"] = "real.example/" + "x" * 2_000_000
    assert spec_servers(spec)[0].host == "real.example"
    spec["host"] = "  real.example:81  "
    assert [(s.host, s.port) for s in spec_servers(spec)] == [("real.example", 81)]


@pytest.mark.parametrize("scheme_text", ["http", "HTTP"])
def test_a_scheme_entry_of_any_length_is_read_without_copying_it(scheme_text):
    spec = {"swagger": "2.0", "schemes": [scheme_text, "x" * 2_000_000], "host": "a.example", "paths": {}}
    assert [s.scheme for s in spec_servers(spec)] == ["http"]


def test_a_backslash_in_a_cut_authority_does_not_end_it():
    padded = "zuser\\" + "\t" * 1_000_000 + ":zpw9@real.example/v1"
    _unnamed(_one("http://" + padded))
    _rows, text = _rows_text(_oas3("http://" + padded))
    assert "zuser" not in text and "zpw9" not in text and "real.example" not in text
    spec = {"swagger": "2.0", "schemes": ["http"], "host": padded, "paths": {}}
    _unnamed(spec_servers(spec)[0])
    _rows, text = _rows_text(spec)
    assert "zuser" not in text and "zpw9" not in text and "real.example" not in text


def test_a_backslash_that_ends_an_authority_inside_the_kept_text_still_ends_it():
    assert _one("http://real.example\\other.example/v1").host == "real.example"
