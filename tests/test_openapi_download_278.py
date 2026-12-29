"""Phase 278 review: a spec is read only up to its limit, and unreadable text is refused, not raised."""
from __future__ import annotations

import gzip
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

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
    monkeypatch.setattr(osc, "SPEC_FETCH_SECONDS", 0.0)
    url, _ = serve(lambda: [b"openapi: 3.0.0\n"])
    with pytest.raises(osc.SpecParsingError, match="ReadTimeout"):
        _fetch(url)


@pytest.mark.parametrize("raw", [b"openapi: '3\xff'", b"openapi: \x00", b"\xff\xfe\x00", b"a: \x07"])
def test_text_the_reader_refuses_is_a_parse_error(raw):
    with pytest.raises(osc.SpecParsingError, match="parse error"):
        osc._parse_spec_dict(raw)


def test_a_compressed_body_is_never_expanded_past_the_limit(serve, monkeypatch):
    monkeypatch.setattr(osc, "MAX_SPEC_BYTES", 100_000)
    produced = []
    real = osc.zlib.decompressobj

    class Spy:
        def __init__(self, *a):
            self._d = real(*a)

        def decompress(self, data, max_length=0):
            assert max_length > 0  # 0 means unlimited
            out = self._d.decompress(data, max_length)
            produced.append(len(out))
            return out

        def __getattr__(self, name):
            return getattr(self._d, name)

    monkeypatch.setattr(osc.zlib, "decompressobj", Spy)
    url, _ = serve(lambda: [gzip.compress(b"a" * 2_000_000)], encoding="gzip")
    with pytest.raises(osc.SpecParsingError, match="10 MB"):
        _fetch(url)
    assert sum(produced) <= 100_001


@pytest.mark.parametrize("encoding", ["br", "deflate", "gzip, gzip", "zstd"])
def test_only_plain_or_one_gzip_layer_is_read(serve, encoding):
    url, _ = serve(lambda: [b"openapi: 3.0.0\n"], encoding=encoding)
    with pytest.raises(osc.SpecParsingError, match="DecodingError"):
        _fetch(url)


@pytest.mark.parametrize("body", [
    gzip.compress(b"openapi: 3.0.0\n")[:-9],
    gzip.compress(b"openapi: ") + gzip.compress(b"3.0.0\n"),
    b"not gzip",
], ids=["incomplete", "two members", "not gzip"])  # gzip bytes hold the time: never a test name
def test_a_broken_gzip_body_is_refused_not_cut(serve, body):
    url, _ = serve(lambda: [body], encoding="gzip")
    with pytest.raises(osc.SpecParsingError, match="DecodingError"):
        _fetch(url)


@pytest.mark.parametrize("phase", ["headers", "body without output"])
def test_the_time_limit_holds_in_every_phase(monkeypatch, phase):
    monkeypatch.setattr(osc, "SPEC_FETCH_SECONDS", 1.0)
    stop = threading.Event()
    sock = socket.create_server(("127.0.0.1", 0))

    def drip():
        conn, _ = sock.accept()
        with conn:
            conn.sendall(b"HTTP/1.1 200 OK\r\n")
            if phase == "headers":
                unit = b"X-A: b\r\n"
            else:
                conn.sendall(b"Content-Encoding: gzip\r\n\r\n\x1f\x8b\x08\x08\x00\x00\x00\x00\x00\x03")
                unit = b"n"  # an endless file name in the gzip header: no output
            try:
                while not stop.wait(0.05):
                    conn.sendall(unit)
            except OSError:
                pass

    threading.Thread(target=drip, daemon=True).start()
    started = time.monotonic()
    try:
        with pytest.raises(osc.SpecParsingError, match="ReadTimeout"):
            _fetch(f"http://127.0.0.1:{sock.getsockname()[1]}/s.yaml")
        assert time.monotonic() - started < 8
    finally:
        stop.set()
        sock.close()
