"""Phase 278-02 (D-01, D-28, D-34, D-41): one authority function turns a server
declaration of an OpenAPI 3 or Swagger 2 document into host and port.

Only scheme and authority matter for a plaintext server; path problems never
remove a server. The spec is untrusted: userinfo and raw spec text are never kept.
"""
from __future__ import annotations

import dataclasses

import pytest

from quirk.scanner.spec_base_path import (
    PLACEHOLDER_HOST,
    SpecServer,
    is_spec_loopback,
    spec_servers,
)


def _oas(*servers, **extra):
    doc = {"openapi": "3.0.3", "info": {"title": "t", "version": "1"}, "paths": {}}
    if servers:
        doc["servers"] = [{"url": s} if isinstance(s, str) else s for s in servers]
    doc.update(extra)
    return doc


def _sw2(**kw):
    doc = {"swagger": "2.0", "info": {"title": "t", "version": "1"}, "paths": {}}
    doc.update(kw)
    return doc


def _one(spec):
    found = spec_servers(spec)
    assert len(found) == 1, found
    return found[0]


# ---------------------------------------------------------------------------
# D-01: host and port
# ---------------------------------------------------------------------------

_HOST_PORT_CASES = [
    ("http://api.example.com:8080", "http", "api.example.com", 8080),
    ("http://api.example.com", "http", "api.example.com", 80),
    ("https://api.example.com", "https", "api.example.com", 443),
    ("https://api.example.com:8443/v1", "https", "api.example.com", 8443),
    ("http://api.example.com:80/v1", "http", "api.example.com", 80),
    ("http://[::1]:8080", "http", "::1", 8080),
    ("http://[2001:db8::1]:8080/v1", "http", "2001:db8::1", 8080),
    ("http://[2001:db8::1]/v1", "http", "2001:db8::1", 80),
    ("https://[2001:db8::1]", "https", "2001:db8::1", 443),
    ("HTTP://API.Example.COM.", "http", "api.example.com", 80),
    ("http://10.1.2.3:9000/x", "http", "10.1.2.3", 9000),
    ("http://api.example.com?x=1", "http", "api.example.com", 80),
    ("http://api.example.com#frag", "http", "api.example.com", 80),
    ("  http://api.example.com:81", "http", "api.example.com", 81),
]


@pytest.mark.parametrize("url,scheme,host,port", _HOST_PORT_CASES)
def test_server_url_gives_host_and_declared_port(url, scheme, host, port):
    rec = _one(_oas(url))
    assert (rec.scheme, rec.host, rec.port) == (scheme, host, port)
    assert rec.flags == ()


def test_non_ascii_host_is_stored_in_idna_form():
    rec = _one(_oas("http://b\u00fccher.example/x"))
    assert rec.host == "xn--bcher-kva.example"
    assert rec.port == 80


@pytest.mark.parametrize("url", [
    "http://user:pw@h.example",
    "http://user:pw@h.example:8080/v1",
    "http://user@h.example",
    "http://us%65r:p%77@h.example",
    "http://user:pw@[2001:db8::1]:8080",
])
def test_userinfo_is_dropped_and_never_stored(url):
    rec = _one(_oas(url))
    text = repr(rec) + repr(dataclasses.asdict(rec))
    assert "user" not in text and "pw" not in text and "@" not in text
    assert rec.host in ("h.example", "2001:db8::1")


@pytest.mark.parametrize("url", [
    "http://{user}:{pw}@api.example.com:8080/v1",
    "http://user:p@ss@api.example.com:8080/v1",
    "http://us er:p w@api.example.com:8080/v1",
])
def test_userinfo_is_cut_before_variables_are_expanded(url):
    rec = _one(_oas(url))
    assert (rec.host, rec.port, rec.flags) == ("api.example.com", 8080, ())
    assert "pw" not in repr(rec) and "ss" not in repr(rec)


def test_swagger2_host_with_userinfo_is_dropped():
    rec = _one(_sw2(host="user:pw@api.example.com:8080", schemes=["http"]))
    assert rec.host == "api.example.com" and rec.port == 8080
    assert "user" not in repr(rec) and "pw" not in repr(rec)


def test_two_servers_that_differ_only_in_path_give_equal_records():
    found = spec_servers(_oas("http://api.example.com/v1", "http://api.example.com/v2"))
    assert len(found) == 2 and found[0] == found[1]


def test_document_order_is_kept():
    found = spec_servers(_oas("https://b.example", "http://a.example:81", "https://c.example"))
    assert [(s.host, s.port) for s in found] == [("b.example", 443), ("a.example", 81), ("c.example", 443)]


@pytest.mark.parametrize("url", [
    "http://api.example.com:0",
    "http://api.example.com:99999",
    "http://api.example.com:abc",
    "http://api.example.com:-1",
])
def test_bad_port_keeps_host_uses_default_port_and_flags(url):
    rec = _one(_oas(url))
    assert rec.host == "api.example.com"
    assert rec.port == 80
    assert rec.flags == ("port",)


def test_bad_port_on_https_uses_443():
    rec = _one(_oas("https://api.example.com:70000"))
    assert (rec.host, rec.port, rec.flags) == ("api.example.com", 443, ("port",))


@pytest.mark.parametrize("url", [
    "/v1", "api/v2", "//api.example.com/v1", "", "ftp://x.example/", "ws://x.example",
    "{scheme}://x.example", "localhost:8080/v1", "mailto:a@b.example",
])
def test_relative_and_other_schemes_give_no_record(url):
    assert spec_servers(_oas(url)) == []


@pytest.mark.parametrize("servers", [
    None, "x", 5, {}, {"url": "http://a.example"}, [], [None], [5], ["http://a.example"],
    [{"url": None}], [{"url": 5}], [{"url": ["http://a.example"]}], [{}],
])
def test_odd_servers_values_give_no_record_and_no_exception(servers):
    doc = {"openapi": "3.0.0", "paths": {}, "servers": servers}
    assert spec_servers(doc) == []


@pytest.mark.parametrize("doc", [None, [], "x", 5, {}])
def test_non_dict_spec_gives_no_record(doc):
    assert spec_servers(doc) == []


def test_a_good_server_survives_a_bad_neighbour():
    found = spec_servers(_oas("/v1", None, "http://a.example:81"))
    assert [(s.host, s.port) for s in found] == [("a.example", 81)]


# ---------------------------------------------------------------------------
# server variables
# ---------------------------------------------------------------------------

def test_variables_take_their_default():
    srv = {"url": "http://{host}:{port}/v1", "variables": {
        "host": {"default": "api.example.com"}, "port": {"default": 8080}}}
    rec = _one(_oas(srv))
    assert (rec.host, rec.port, rec.flags) == ("api.example.com", 8080, ())


def test_variable_in_https_scheme_url_host_only():
    srv = {"url": "https://{env}.example.com", "variables": {"env": {"default": "staging"}}}
    rec = _one(_oas(srv))
    assert (rec.scheme, rec.host, rec.port) == ("https", "staging.example.com", 443)


def test_d41_variable_default_may_carry_a_port():
    srv = {"url": "http://{authority}/v1", "variables": {"authority": {"default": "api.example.com:8080"}}}
    rec = _one(_oas(srv))
    assert (rec.host, rec.port, rec.flags) == ("api.example.com", 8080, ())


def test_d41_path_variable_without_default_does_not_hide_the_host():
    rec = _one(_oas("http://api.example.com/{tenant}"))
    assert (rec.host, rec.port, rec.flags) == ("api.example.com", 80, ())


def test_d41_non_ascii_path_does_not_hide_the_host():
    rec = _one(_oas("http://api.example.com/gr\u00f6\u00dfe"))
    assert (rec.host, rec.port, rec.flags) == ("api.example.com", 80, ())


def test_d41_unresolvable_host_variable_keeps_the_server_under_the_placeholder():
    rec = _one(_oas("http://{host}/v1"))
    assert rec.host == PLACEHOLDER_HOST == "unknown"
    assert (rec.scheme, rec.port, rec.flags) == ("http", 80, ("host",))


@pytest.mark.parametrize("url", [
    "http:///v1",
    "http://",
    "http://:8080/v1",
    "http://[::1/v1",
    "http://[notv6]/v1",
    "http://bad host/v1",
    "http://a<b>.example/v1",
    "http://a_b..example/",
    "http://-bad-.example/",
    "http:api.example.com",
])
def test_d41_http_server_with_no_resolvable_host_keeps_a_placeholder_row(url):
    rec = _one(_oas(url))
    assert rec.host == PLACEHOLDER_HOST
    assert rec.scheme == "http"
    assert "host" in rec.flags


def test_placeholder_never_repeats_raw_spec_text():
    rec = _one(_oas("http://{host}/secret-path?token=abc123"))
    text = repr(rec)
    assert "secret" not in text and "abc123" not in text and "{host}" not in text


def test_variable_default_with_userinfo_is_not_stored():
    srv = {"url": "http://{auth}", "variables": {"auth": {"default": "user:pw@h.example"}}}
    rec = _one(_oas(srv))
    assert rec.host == PLACEHOLDER_HOST and "user" not in repr(rec) and "pw" not in repr(rec)


def test_very_long_authority_is_a_placeholder_not_an_exception():
    rec = _one(_oas("http://" + "a" * 5000 + ".example/v1"))
    assert rec.host == PLACEHOLDER_HOST and "host" in rec.flags


# ---------------------------------------------------------------------------
# D-28: Swagger 2
# ---------------------------------------------------------------------------

def test_swagger2_host_basepath_and_schemes_give_the_same_record_as_openapi3():
    sw = _one(_sw2(host="api.example.com:8080", basePath="/v1", schemes=["http"]))
    oa = _one(_oas("http://api.example.com:8080/v1"))
    assert sw == oa


def test_swagger2_one_record_per_scheme():
    found = spec_servers(_sw2(host="api.example.com", schemes=["http", "https"]))
    assert [(s.scheme, s.host, s.port) for s in found] == [
        ("http", "api.example.com", 80), ("https", "api.example.com", 443)]


@pytest.mark.parametrize("doc", [
    _sw2(host="api.example.com"),
    _sw2(host="api.example.com", schemes=[]),
    _sw2(host="api.example.com", schemes=None),
    _sw2(host="api.example.com", schemes="http"),
    _sw2(host="api.example.com", schemes=["ws", "wss"]),
    _sw2(schemes=["http"]),
    _sw2(host="", schemes=["http"]),
    _sw2(host=None, schemes=["http"]),
    _sw2(host=5, schemes=["http"]),
    _sw2(host=["a"], schemes=["http"]),
    _sw2(),
])
def test_swagger2_absent_or_unusable_schemes_or_host_give_nothing_and_raise_nothing(doc):
    assert spec_servers(doc) == []


def test_swagger2_scheme_case_and_junk_entries():
    found = spec_servers(_sw2(host="a.example", schemes=["HTTP", 5, None, "http"]))
    assert [(s.scheme, s.host) for s in found] == [("http", "a.example"), ("http", "a.example")]


def test_swagger2_bad_port_in_host_keeps_host_and_flags():
    rec = _one(_sw2(host="a.example:99999", schemes=["http"]))
    assert (rec.host, rec.port, rec.flags) == ("a.example", 80, ("port",))


def test_swagger2_unusable_host_with_http_scheme_keeps_the_placeholder():
    rec = _one(_sw2(host="bad host", schemes=["http"]))
    assert rec.host == PLACEHOLDER_HOST and "host" in rec.flags


def test_swagger2_document_with_a_servers_key_keeps_the_servers_a_base_extract_raised_rows_for():
    found = spec_servers(_sw2(servers=[{"url": "http://x.example:81"}]))
    assert [(s.host, s.port) for s in found] == [("x.example", 81)]


# ---------------------------------------------------------------------------
# D-34: loopback
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("host", [
    "localhost", "LOCALHOST", "localhost.", "foo.localhost", "Foo.Localhost.", "a.b.localhost",
    "127.0.0.1", "127.5.5.5", "::1", "[::1]", "::ffff:127.0.0.1",
])
def test_loopback_hosts(host):
    assert is_spec_loopback(host) is True


@pytest.mark.parametrize("host", [
    "127.0.0.1.example.com", "example.com", "localhost.example.com", "notlocalhost",
    "0.0.0.0", "10.0.0.1", "192.168.1.1", "unknown", "", None, "evil-localhost", ".localhost",
])
def test_not_loopback_hosts(host):
    assert is_spec_loopback(host) is False


# ---------------------------------------------------------------------------
# D-41: no http server that raised a HIGH row at the base loses it
# ---------------------------------------------------------------------------

# Recorded from the base extract (3c97495b): every server whose urlparse scheme
# is "http" raised one HIGH plaintext_server row, whatever else was wrong with it.
# (url, variables) -> base row raised: always one HIGH row. Not imported: a table.
_BASE_HIGH_ROW_SERVERS = [
    ("http://api.example.com:8080", None),
    ("http://api.example.com", None),
    ("http://user:pw@h.example", None),
    ("http://[::1]:8080", None),
    ("http://[2001:db8::1]:8080/v1", None),
    ("HTTP://API.Example.COM.", None),
    ("http://api.example.com:99999", None),
    ("http://api.example.com:abc", None),
    ("http://api.example.com/{tenant}", None),
    ("http://api.example.com/gr\u00f6\u00dfe", None),
    ("http://{authority}/v1", {"authority": {"default": "api.example.com:8080"}}),
    ("http://{host}/v1", None),
    ("http:///v1", None),
    ("http://", None),
    ("http://bad host/v1", None),
    ("http://[::1/v1", None),
    ("http://api.example.com/v1?x=1#f", None),
    ("http://localhost:8080", None),
    ("http://127.0.0.1:3000/x", None),
    ("http://dev.localhost", None),
    ("http://b\u00fccher.example/", None),
    ("http://" + "a" * 3000 + ".example/", None),
    ("http://h.example/\n", None),
    ("http://h.example/%zz", None),
]


@pytest.mark.parametrize(
    "url,variables", _BASE_HIGH_ROW_SERVERS, ids=[u[:48].encode("ascii", "backslashreplace").decode() for u, _v in _BASE_HIGH_ROW_SERVERS])
def test_d41_no_http_server_that_raised_a_row_at_the_base_loses_it(url, variables):
    server = {"url": url}
    if variables:
        server["variables"] = variables
    found = spec_servers(_oas(server))
    assert [s.scheme for s in found] == ["http"], url
    rec = found[0]
    loopback = is_spec_loopback(rec.host)
    if url.startswith(("http://localhost", "http://127.0.0.1", "http://dev.localhost", "http://[::1]")):
        assert loopback
    else:
        assert not loopback


def test_records_are_frozen():
    rec = _one(_oas("http://a.example"))
    assert isinstance(rec, SpecServer)
    with pytest.raises(dataclasses.FrozenInstanceError):
        rec.host = "x"  # type: ignore[misc]


# ---------------------------------------------------------------------------
# D-52 (1) as replaced by D-54: a backslash ends the authority, unless an "@" follows it
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("url", [
    "http://a.example\\v1",
    "http://a.example\\v1/x@y",
    "http://a.example\\?q=@",
    "http://a.example\\#frag@x",
])
def test_backslash_without_a_later_at_ends_the_authority(url):
    rec = _one(_oas(url))
    assert (rec.host, rec.port, rec.flags) == ("a.example", 80, ())


def test_backslash_without_a_later_at_keeps_the_declared_port():
    rec = _one(_oas("http://a.example:8080\\v1"))
    assert (rec.host, rec.port, rec.flags) == ("a.example", 8080, ())


@pytest.mark.parametrize("url", [
    "http://a.example\\@localhost",
    "http://a.example\\@localhost:8080/v1",
    "http://localhost\\@api.example.com",
    "http://a.example\\path@localhost",
    "http://DOMAIN\\zuser:zpw9@h.example",
    "http://zuser:zp\\w9@h.example",
    "http://zuser:zp\\w9@h.example:8080/v1",
    "http://a@b\\c@d",
])
def test_backslash_before_an_at_in_the_authority_is_ambiguous_and_stores_nothing_from_it(url):
    rec = _one(_oas(url))
    assert rec.host == PLACEHOLDER_HOST
    assert "host" in rec.flags
    assert rec.port == 80
    assert not is_spec_loopback(rec.host)
    assert "zuser" not in repr(rec) and "zpw9" not in repr(rec) and "localhost" not in repr(rec)


def test_ambiguous_authority_never_keeps_a_declared_port():
    assert _one(_oas("http://zuser:zp\\w9@h.example:8080/v1")).port == 80
    assert _one(_oas("https://a\\@b:8443")).port == 443


def test_a_variable_default_with_a_backslash_is_not_expanded():
    url = {"url": "http://{h}/v1", "variables": {"h": {"default": "a.example\\@localhost"}}}
    rec = _one(_oas(url))
    assert rec.host == PLACEHOLDER_HOST and "host" in rec.flags
    url = {"url": "http://{h}/v1", "variables": {"h": {"default": "a.example\\v1"}}}
    assert _one(_oas(url)).host == PLACEHOLDER_HOST


def test_swagger2_host_field_follows_the_same_rule():
    ok = _one(_sw2(host="a.example\\v1", schemes=["http"]))
    assert (ok.host, ok.port) == ("a.example", 80)
    amb = _one(_sw2(host="a.example\\@localhost", schemes=["http"]))
    assert amb.host == PLACEHOLDER_HOST and "host" in amb.flags


def test_backslash_in_a_stored_old_host_column_follows_the_same_rule():
    from quirk.scanner.spec_base_path import parse_authority

    assert parse_authority("a.example\\v1") == ("a.example", None, False)
    assert parse_authority("a.example:8080\\v1")[0:2] == ("a.example", 8080)
    for text in ("a.example\\@localhost", "localhost\\@api.example.com",
                 "DOMAIN\\zuser:zpw9@h.example", "zuser:zp\\w9@h.example"):
        assert parse_authority(text) == (None, None, False), text
