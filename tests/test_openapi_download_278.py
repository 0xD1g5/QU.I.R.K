"""Phase 278 review: a spec is read only up to its limit, and unreadable text is refused, not raised."""
from __future__ import annotations

import gzip
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

pytest.importorskip("httpx")

from quirk.scanner import openapi_scanner as osc


@pytest.fixture
def serve():
    servers = []

    def _start(chunks, encoding=None):
        sent = []

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                if encoding:
                    self.send_header("Content-Encoding", encoding)
                self.end_headers()
                try:
                    for chunk in chunks():
                        self.wfile.write(chunk)
                        sent.append(len(chunk))
                except OSError:
                    pass

            def log_message(self, *a):
                pass

        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        return f"http://127.0.0.1:{srv.server_port}/s.yaml", sent

    yield _start
    for s in servers:
        s.shutdown()
        s.server_close()


def _fetch(url):
    return osc._fetch_spec_bytes_from_url(url, ["127.0.0.1"], allow_internal=True)


def test_the_download_stops_at_the_limit(serve, monkeypatch):
    monkeypatch.setattr(osc, "MAX_SPEC_BYTES", 100_000)
    offered = 200
    url, sent = serve(lambda: (b"x" * 100_000 for _ in range(offered)))
    with pytest.raises(osc.SpecParsingError, match="10 MB"):
        _fetch(url)
    assert len(sent) < offered  # the peer could not send everything


def test_the_limit_counts_the_decoded_body(serve, monkeypatch):
    monkeypatch.setattr(osc, "MAX_SPEC_BYTES", 100_000)
    url, _ = serve(lambda: [gzip.compress(b"a" * 400_000)], encoding="gzip")
    with pytest.raises(osc.SpecParsingError, match="10 MB"):
        _fetch(url)


def test_a_compressed_spec_within_the_limit_is_decoded_once(serve):
    url, _ = serve(lambda: [gzip.compress(b"openapi: 3.0.0\n")], encoding="gzip")
    assert _fetch(url) == b"openapi: 3.0.0\n"


def test_a_download_that_never_ends_is_given_up(serve, monkeypatch):
    monkeypatch.setattr(osc, "SPEC_FETCH_SECONDS", -1.0)
    url, _ = serve(lambda: [b"openapi: 3.0.0\n"])
    with pytest.raises(osc.SpecParsingError, match="ReadTimeout"):
        _fetch(url)


@pytest.mark.parametrize("raw", [b"openapi: '3\xff'", b"openapi: \x00", b"\xff\xfe\x00", b"a: \x07"])
def test_text_the_reader_refuses_is_a_parse_error(raw):
    with pytest.raises(osc.SpecParsingError, match="parse error"):
        osc._parse_spec_dict(raw)
