"""Phase 278 review fixes: how a document states its servers.

A scheme given by a server variable, a Swagger 2 version written as a number, and a variable
default that cannot be written out.
"""
from __future__ import annotations

import pytest

from quirk.scanner.spec_base_path import PLACEHOLDER_HOST, spec_base_path, spec_servers


def _server(url, **variables):
    return {"url": url, "variables": {k: {"default": v} for k, v in variables.items()}}


def _servers(url, **variables):
    return [(s.scheme, s.host, s.port, s.flags)
            for s in spec_servers({"openapi": "3.0.3", "servers": [_server(url, **variables)]})]


def test_a_scheme_variable_with_an_http_default_is_a_plaintext_server():
    assert _servers("{s}://{h}/v1", s="http", h="a.example") == [("http", "a.example", 80, ())]
    assert _servers("{s}://a.example:8080/v1", s="HTTP") == [("http", "a.example", 8080, ())]


def test_a_scheme_variable_with_an_https_default_is_read_as_https():
    assert [r[0] for r in _servers("{s}://{h}/v1", s="https", h="a.example")] == ["https"]


@pytest.mark.parametrize("variables", [{"s": 5}, {"s": True}, {"s": "ht tp"}, {"s": "ftp"}, {"s": "http:"}])
def test_a_scheme_variable_without_a_usable_default_gives_no_server(variables):
    assert _servers("{s}://a.example/v1", **variables) == []


def test_a_scheme_variable_that_is_not_defined_gives_no_server():
    assert spec_servers({"openapi": "3.0.3", "servers": [{"url": "{s}://a.example/"}]}) == []
    assert spec_servers({"openapi": "3.0.3", "servers": [{"url": "{s}://a.example/",
                                                          "variables": {"s": "http"}}]}) == []


def test_a_variable_default_that_cannot_be_written_out_keeps_the_server_with_the_placeholder_host():
    huge = int("f" * 6000, 16)
    assert _servers("http://{h}.example/v1", h=huge) == [("http", PLACEHOLDER_HOST, 80, ("host",))]
    path, reason = spec_base_path({"openapi": "3.0.3", "servers": [_server("http://a/{p}", p=huge)]}, "a")
    assert path == "" and reason
