"""Phase 277 FUZZ-12 (D-16, D-17, D-18, D-26, D-29): the fuzzer tests the API where the
spec says it lives, and the spec can only ever contribute a plain path.

The spec document is untrusted input. Scheme, host and port come from the
configured target; from the spec only a path is taken, percent-decoded once, dot
segments resolved, then validated. Tests use loopback peers and stubs only.
"""
from __future__ import annotations

import http.server
import io
import threading
from contextlib import redirect_stderr
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.parse import unquote, urlsplit

import pytest

from quirk.scanner import rest_fuzzer
from quirk.scanner.spec_base_path import MAX_BASE_PATH_LENGTH, spec_base_path

ORIGIN = "https://api.example.com"
HOST = "api.example.com"


def _oas(*servers, **extra):
    doc = {"openapi": "3.0.3", "info": {"title": "t", "version": "1"}, "paths": {}}
    if servers:
        doc["servers"] = [{"url": s} if isinstance(s, str) else s for s in servers]
    doc.update(extra)
    return doc


# ---------------------------------------------------------------------------
# path table: (spec, target host) -> path
# ---------------------------------------------------------------------------

_PATH_CASES = [
    (_oas("http://api.example.com/v1"), HOST, "/v1"),
    (_oas("https://api.example.com/v1/"), HOST, "/v1"),
    (_oas("https://api.example.com/"), HOST, ""),
    (_oas("https://api.example.com"), HOST, ""),
    (_oas(), HOST, ""),
    (_oas("https://api.example.com/v1"), "api.example.com:8443", "/v1"),
    (_oas("https://[::1]/v1"), "[::1]", "/v1"),
    (_oas("https://[::1]:8443/v1"), "::1", "/v1"),
    (_oas("https://API.Example.COM/v9"), HOST, "/v9"),
    (_oas("https://api.example.com/v1"), "API.EXAMPLE.COM", "/v1"),
    (_oas("/api/v2"), HOST, "/api/v2"),
    (_oas("api/v2"), HOST, "/api/v2"),
    ({"swagger": "2.0", "basePath": "/v3", "paths": {}}, HOST, "/v3"),
    ({"swagger": "2.0", "basePath": "/", "paths": {}}, HOST, ""),
    ({"swagger": "2.0", "paths": {}, "servers": [{"url": "https://x/ignored"}]}, HOST, ""),
    (_oas("https://api.example.com/v1", basePath="/ignored"), HOST, "/v1"),
    (_oas("https://api.example.com/v1/%2e%2e/admin"), HOST, "/admin"),
    (_oas("https://api.example.com/v1/../../x"), HOST, "/x"),
    (_oas("https://api.example.com/a/./b//c"), HOST, "/a/b/c"),
    (_oas("https://api.example.com/v1/%41pi"), HOST, "/v1/Api"),
    (_oas("https://api.example.com/v1/%2F%2e%2e%2Fadmin"), HOST, "/admin"),
    # the spec's host, port, userinfo, query and fragment never matter
    (_oas("https://evil.example:9999/v1"), HOST, "/v1"),
    (_oas("https://user:pw@api.example.com/v1?x=1#frag"), HOST, "/v1"),
    (_oas("//evil.example/x"), HOST, "/x"),
    (_oas("https://api.example.com/@evil"), HOST, "/@evil"),
    (_oas("https://api.example.com/v1;a=b"), HOST, "/v1;a=b"),
    # variables
    (_oas({"url": "https://{env}.example.com/{version}",
           "variables": {"env": {"default": "api"}, "version": {"default": "v4"}}}),
     HOST, "/v4"),
    (_oas({"url": "https://api.example.com/v{n}", "variables": {"n": {"default": 2}}}),
     HOST, "/v2"),
    (_oas({"url": "https://api.example.com/{p}", "variables": {"p": {"default": "a/b"}}}),
     HOST, "/a/b"),
]


@pytest.mark.parametrize("spec,target,expected", _PATH_CASES)
def test_path_table_good_values(spec, target, expected):
    path, reason = spec_base_path(spec, target)
    assert path == expected, (path, reason)
    assert reason is None


def test_path_table_choice_in_every_case_keeps_the_origin():
    """Property: origin + path is the same scheme, host and port, and has no percent sign."""
    for spec, target, _ in _PATH_CASES:
        path, _reason = spec_base_path(spec, target)
        parts = urlsplit(ORIGIN + path)
        assert (parts.scheme, parts.hostname, parts.port) == ("https", HOST, None)
        assert parts.path == path and not parts.query and not parts.fragment
        assert not parts.username
        assert unquote(path) == path
        assert path == "" or (path.startswith("/") and not path.endswith("/") and "//" not in path)


# ---------------------------------------------------------------------------
# server choice
# ---------------------------------------------------------------------------

def test_server_choice_second_server_matching_target_wins():
    spec = _oas("https://other.example.org/one", "https://API.example.com/two", "https://x/three")
    assert spec_base_path(spec, HOST) == ("/two", None)


def test_server_choice_no_match_uses_first_server():
    spec = _oas("https://other.example.org/one", "https://x/three")
    assert spec_base_path(spec, HOST) == ("/one", None)


def test_server_choice_unusable_matching_server_does_not_hide_a_good_one():
    spec = _oas({"url": 5}, "https://api.example.com/two")
    assert spec_base_path(spec, HOST) == ("/two", None)


def test_server_choice_matching_host_by_expanded_variable():
    spec = _oas("https://x.example.org/one",
                {"url": "https://{h}/two", "variables": {"h": {"default": "api.example.com"}}})
    assert spec_base_path(spec, HOST) == ("/two", None)


def test_server_choice_bad_target_host_types_fall_back_to_first():
    spec = _oas("https://x.example.org/one")
    for target in (None, 5, b"x", ["a"], "", "[bad"):
        assert spec_base_path(spec, target) == ("/one", None)


# ---------------------------------------------------------------------------
# malformed and hostile values: root plus a fixed reason
# ---------------------------------------------------------------------------

_HOSTILE_PATHS = [
    "/v1/%252e%252e/x",
    "/v1%0d%0aX-Evil: 1",
    "/a%3fx=1",
    "/a%23b",
    "/a%5cb",
    "/a\\b",
    "/v1/\x00x",
    "/v1/\x1bx",
    "/v1\r\nHost: evil",
    "/v1\tx",
    "/a b",
    "/a%20b",
    "/caf\u00e9",
    "/a%c3%a9",
    "/a%ffb",
    "/a%zz",
    "/a%",
    "/a{b}",
    "/a<b>",
    '/a"b',
    "/a|b",
    "/a^b",
    "/a`b",
    "/" + "a" * (MAX_BASE_PATH_LENGTH + 1),
    "/" + "a" * 5000,
    "/" + "%2e" * 2000,
]


@pytest.mark.parametrize("raw", _HOSTILE_PATHS)
def test_malformed_path_gives_root_and_a_fixed_reason(raw):
    path, reason = spec_base_path(_oas("https://api.example.com" + raw), HOST)
    assert path == ""
    assert isinstance(reason, str) and reason
    for piece in (raw[:12], "evil", "Host"):
        assert piece not in reason


def test_malformed_raw_control_char_in_relative_server_is_refused():
    for raw in ("/v1\x00", "/v1\n/x", "\x7f/v1", "/v1\u2028"):
        path, reason = spec_base_path(_oas(raw), HOST)
        assert path == "" and reason


def test_malformed_bad_ipv6_literal_is_root_with_reason():
    path, reason = spec_base_path(_oas("https://[::1/v1"), HOST)
    assert path == "" and reason
    path, reason = spec_base_path(_oas("https://[not-an-ip]/v1"), "::1")
    assert path in ("", "/v1")  # never raises


def test_malformed_variable_defaults():
    base = "https://api.example.com/{v}"
    for variables in (
        {},                                    # unresolved brace
        {"v": {}},                             # no default
        {"v": {"default": None}},
        {"v": {"default": True}},
        {"v": {"default": ["a"]}},
        {"v": {"default": {"a": 1}}},
        {"v": {"default": "../x?y"}},
        {"v": {"default": "a%2e%2e"}},
        {"v": {"default": "a\r\nb"}},
        {"v": {"default": "x" * 3000}},
        {"v": "notadict"},
        "notadict",
    ):
        path, reason = spec_base_path(_oas({"url": base, "variables": variables}), HOST)
        assert path == "" and reason, variables


def test_malformed_spec_shapes_never_raise():
    for spec in (None, 5, "x", [], [1], {"servers": "x"}, {"servers": {"url": "x"}},
                 {"servers": [None]}, {"servers": [5]}, {"servers": [{"url": None}]},
                 {"servers": [{"url": ["a"]}]}, {"servers": [{}]},
                 {"swagger": "2.0", "basePath": 5}, {"swagger": "2.0", "basePath": ["/a"]},
                 ):
        path, reason = spec_base_path(spec, HOST)
        assert path == ""
        assert reason is None or isinstance(reason, str)
    # a Swagger 2 version written as a number is a Swagger 2 version (278 review fix)
    assert spec_base_path({"swagger": 2, "basePath": "/a"}, HOST) == ("/a", None)
    assert spec_base_path({"swagger": 2.0, "basePath": "/a"}, HOST) == ("/a", None)
    for spec in (None, 5, "x", [], {"servers": "x"}, {"servers": [None]},
                 {"servers": [{"url": None}]}, {"swagger": "2.0", "basePath": 5}):
        assert spec_base_path(spec, HOST)[1], spec


def test_malformed_empty_servers_list_is_root_without_reason():
    assert spec_base_path({"openapi": "3.0.0", "servers": []}, HOST) == ("", None)
    assert spec_base_path({"openapi": "3.0.0", "servers": None}, HOST) == ("", None)


def test_malformed_swagger2_basepath_is_checked_like_a_server_path():
    assert spec_base_path({"swagger": "2.0", "basePath": "/v1/%2e%2e/a"}, HOST) == ("/a", None)
    path, reason = spec_base_path({"swagger": "2.0", "basePath": "/a%3fb"}, HOST)
    assert path == "" and reason


def test_malformed_scheme_other_than_http_is_refused():
    for url in ("javascript:alert(1)", "file:///etc/passwd", "ftp://x/y"):
        path, reason = spec_base_path(_oas(url), HOST)
        assert path == "" and reason, url


def test_malformed_hostile_values_never_move_the_origin():
    for raw in _HOSTILE_PATHS + ["//evil.example/x", "/@evil", "/\\evil", "@evil/x",
                                 "//evil.example@x/y", "/%2f%2fevil.example/x"]:
        path, _ = spec_base_path(_oas("https://api.example.com" + raw), HOST)
        parts = urlsplit(ORIGIN + path)
        assert (parts.scheme, parts.hostname, parts.port) == ("https", HOST, None), raw
        assert unquote(path) == path and "?" not in path and "#" not in path


# ---------------------------------------------------------------------------
# on the wire: a loopback API that lives under /v1
# ---------------------------------------------------------------------------

class _Api:
    def __init__(self):
        self.paths: list[str] = []
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                outer.paths.append(self.path)
                self.send_response(200 if self.path.startswith("/v1/") else 404)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, *a):
                pass

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.srv.server_address[1]
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.srv.shutdown()
        self.srv.server_close()


def _ping_spec(*servers):
    doc = _oas(*servers)
    doc["paths"] = {"/ping": {"get": {"responses": {"200": {"description": "ok"}}}}}
    return doc


def _cfg():
    return SimpleNamespace(security=SimpleNamespace(allow_internal_targets=True))


def _fuzz(spec, port, *, via_helper=True, budget=6, prompt=None, **kw):
    pytest.importorskip("schemathesis")
    origin = f"http://127.0.0.1:{port}"
    path, reason = spec_base_path(spec, "127.0.0.1") if via_helper else ("", None)
    base_kw = {"base_path_note": reason} if reason else {}
    return rest_fuzzer.run_fuzz_scan(
        spec_dict=spec, base_url=origin + path, cfg=_cfg(), budget=budget,
        prompt_fn=prompt or (lambda _p: "CONFIRM"), is_tty=True, **base_kw, **kw,
    ), path


def test_wire_request_arrives_under_the_spec_base_path():
    with _Api() as api:
        _fuzz(_ping_spec("https://api.example.com/v1"), api.port)
    assert api.paths and all(p.split("?")[0] == "/v1/ping" for p in api.paths), api.paths


def test_wire_root_spec_still_requests_root():
    with _Api() as api:
        _fuzz(_ping_spec("https://api.example.com/"), api.port)
    assert api.paths and all(p.split("?")[0] == "/ping" for p in api.paths), api.paths


def test_wire_dot_segments_arrive_exactly_as_the_checked_path():
    shown = []
    with _Api() as api:
        spec = _ping_spec("https://api.example.com/v1/%2e%2e/v1/admin")
        _fuzz(spec, api.port, prompt=lambda p: shown.append(p) or "CONFIRM")
    assert api.paths and all(p.split("?")[0] == "/v1/admin/ping" for p in api.paths), api.paths
    assert f"http://127.0.0.1:{api.port}/v1/admin\n" in shown[0]


def test_wire_hostile_path_requests_root_and_prompt_shows_the_reason():
    shown = []
    with _Api() as api:
        spec = _ping_spec("https://api.example.com/v1%0d%0aX-Evil:%201")
        _fuzz(spec, api.port, prompt=lambda p: shown.append(p) or "CONFIRM")
    assert api.paths and all(p.split("?")[0] == "/ping" for p in api.paths), api.paths
    text = shown[0]
    assert f"http://127.0.0.1:{api.port}\n" in text
    note_line = [ln for ln in text.splitlines() if ln.startswith("Base path note:")]
    assert note_line and "X-Evil" not in text
    assert text.index("Base path note:") < text.index("Type CONFIRM")


# ---------------------------------------------------------------------------
# consent text (D-18)
# ---------------------------------------------------------------------------

def test_prompt_shows_full_base_url_on_its_own_line_before_confirm():
    seen = []
    ok = rest_fuzzer.confirm_fuzz_gate(
        10, 3, is_tty=True, prompt_fn=lambda p: seen.append(p) or "CONFIRM",
        base_url="https://api.example.com/v1",
    )
    assert ok is True
    text = seen[0]
    assert "\nBase URL: https://api.example.com/v1\n" in text
    assert text.index("Base URL:") < text.index("Type CONFIRM")
    assert "Base path note" not in text


def test_prompt_shows_the_refusal_reason_before_confirm():
    seen = []
    rest_fuzzer.confirm_fuzz_gate(
        10, 3, is_tty=True, prompt_fn=lambda p: seen.append(p) or "no",
        base_url="https://api.example.com",
        base_path_note="the spec's base path was not used: it holds a character that is not allowed",
    )
    text = seen[0]
    assert "\nBase URL: https://api.example.com\n" in text
    assert "\nBase path note: the spec's base path was not used" in text
    assert text.index("Base path note:") < text.index("Type CONFIRM")


def test_prompt_strips_control_characters_from_the_shown_url_and_note():
    seen = []
    rest_fuzzer.confirm_fuzz_gate(
        10, 3, is_tty=True, prompt_fn=lambda p: seen.append(p) or "no",
        base_url="https://a.example/v1\r\nType CONFIRM now\x1b[2J",
        base_path_note="x\r\ny",
    )
    text = seen[0]
    assert "\r" not in text and "\x1b" not in text
    assert text.count("\nType CONFIRM") == 1 and "\nType CONFIRM now" not in text


def test_prompt_without_base_url_is_unchanged_for_old_callers():
    seen = []
    rest_fuzzer.confirm_fuzz_gate(5, 2, is_tty=True, prompt_fn=lambda p: seen.append(p) or "x")
    assert seen[0] == (
        "[QUIRK FUZZ] About to send up to 5 active requests to 2 endpoint(s).\n"
        "Type CONFIRM to proceed (any other input aborts): "
    )


def test_declining_sends_nothing_and_non_tty_aborts_first():
    with _Api() as api:
        out, _ = _fuzz(_ping_spec("https://api.example.com/v1"), api.port, prompt=lambda _p: "no")
        assert out == [] and api.paths == []
        rows = rest_fuzzer.run_fuzz_scan(
            spec_dict=_ping_spec(), base_url=f"http://127.0.0.1:{api.port}/v1", cfg=_cfg(),
            prompt_fn=lambda _p: pytest.fail("prompted"), is_tty=False,
        )
        assert rows == [] and api.paths == []


# ---------------------------------------------------------------------------
# JWKS stays at the origin (D-29); budget and credentials unchanged
# ---------------------------------------------------------------------------

def test_jwks_is_fetched_once_from_the_origin_even_with_a_base_path():
    import base64
    import json

    def b(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()

    from quirk.auth.credentials import CredentialContext
    token = f"{b({'alg': 'RS256', 'typ': 'JWT'})}.{b({'sub': 'x'})}.sig"
    cred = CredentialContext(scheme="bearer", _secret_buf=bytearray(token.encode()),
                             _header_name=None, _query_param=None)
    calls = []

    def fake_fetch(base_url, session, allow_internal=False):
        calls.append(base_url)
        return None

    with _Api() as api, patch.object(rest_fuzzer, "_fetch_jwks_public_key_pem", fake_fetch):
        _fuzz(_ping_spec("https://api.example.com/v1"), api.port, cred_ctx=cred,
              run_alg_confusion=True)
    assert calls == [f"http://127.0.0.1:{api.port}"]


def test_jwks_url_is_built_at_the_origin_root():
    session = MagicMock()
    session.get.side_effect = RuntimeError("stop")
    urls = []
    real = rest_fuzzer.validate_external_url

    def spy(url, allow_internal=False):
        urls.append(url)
        return real(url, allow_internal=allow_internal)

    with patch.object(rest_fuzzer, "validate_external_url", spy):
        rest_fuzzer._fetch_jwks_public_key_pem("http://127.0.0.1:9", session, allow_internal=True)
    assert urls == ["http://127.0.0.1:9/.well-known/jwks.json"]


def test_budget_request_count_is_the_same_with_and_without_a_path():
    counts = []
    for spec in (_ping_spec("https://api.example.com/v1"), _ping_spec("https://api.example.com/")):
        with _Api() as api:
            _fuzz(spec, api.port, budget=3)
        counts.append(len(api.paths))
    assert counts[0] == counts[1] and 0 < counts[0] <= 3


# ---------------------------------------------------------------------------
# credentials: same headers with a path, none to a foreign host
# ---------------------------------------------------------------------------

def test_credential_rules_are_unchanged_by_a_base_path():
    from tests.test_rest_fuzzer_credential_266 import SENTINEL, _ctx, _run

    base = "https://api.example.com"
    urls = [f"{base}/v1/ping?q=1", "https://evil.example/v1/ping", "http://api.example.com/v1/ping"]
    session, _ = _run(_ctx("bearer", SENTINEL), urls)
    sent = {c["url"].split("?")[0]: c["headers"] for c in session.calls}
    assert sent[f"{base}/v1/ping"].get("Authorization") == f"Bearer {SENTINEL}"
    assert SENTINEL not in " ".join(sent["https://evil.example/v1/ping"].values())
    assert SENTINEL not in " ".join(sent["http://api.example.com/v1/ping"].values())


# ---------------------------------------------------------------------------
# through run_scan.main(): the recorder gets the origin plus the checked path
# ---------------------------------------------------------------------------

def _main_call(tmp_path, monkeypatch, spec_doc):
    import yaml

    from tests.test_fuzz_url_spec_266 import _run_main

    spec = tmp_path / "s.yaml"
    spec.write_bytes(yaml.safe_dump(spec_doc).encode())
    _fetch, fuzz, rows = _run_main(tmp_path, monkeypatch, str(spec))
    assert len(fuzz.calls) == 1, rows.get("fuzz_scanning")
    return fuzz.calls[0]


def test_main_passes_origin_plus_path_never_the_spec_host(tmp_path, monkeypatch):
    call = _main_call(tmp_path, monkeypatch, _ping_spec("https://elsewhere.example.org:9443/v1/"))
    assert call["base_url"] == "https://127.0.0.1/v1"
    assert not call.get("base_path_note")


def test_main_hostile_path_is_root_with_a_note(tmp_path, monkeypatch):
    call = _main_call(tmp_path, monkeypatch, _ping_spec("https://elsewhere.example.org/v1%0d%0a"))
    assert call["base_url"] == "https://127.0.0.1"
    assert call["base_path_note"]


def test_main_server_matching_the_target_wins(tmp_path, monkeypatch):
    call = _main_call(tmp_path, monkeypatch,
                      _ping_spec("https://elsewhere.example.org/one", "https://127.0.0.1/two"))
    assert call["base_url"] == "https://127.0.0.1/two"
