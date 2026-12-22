"""Phase 266 FUZZ-05 / D-01..D-03, D-06: the REST fuzzer sends the operator credential.

Contract:
  - every ordinary schemathesis GET probe whose final URL is ``https://`` on the
    validated base host carries the operator credential (header or query param);
  - an ``http://`` URL, another host, and the forged-token alg-confusion probe never do;
  - the operator header replaces a generated header of the same name compared
    case-insensitively, and ``api_key_query`` replaces a generated param;
  - ``session.headers`` / ``session.params`` / ``session.auth`` are never set and
    every dispatch has ``allow_redirects=False``.

Runs without the optional ``api`` extra: schemathesis, ``_SchemaOk`` and
``SCHEMATHESIS_AVAILABLE`` are patched (same harness shape as
tests/test_rest_fuzzer_dedup.py), so no skip is needed.
"""
from __future__ import annotations

import base64
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

import pytest
import requests
from requests.adapters import BaseAdapter
from requests.models import Response

from quirk.auth.credentials import CredentialContext

SENTINEL = "QUIRK_SENTINEL_CRED_d41d8cd9"
BASE_URL = "https://api.example.com"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _ctx(scheme: str, secret: str) -> CredentialContext:
    return CredentialContext(
        scheme=scheme,
        _secret_buf=bytearray(secret.encode("utf-8")),
        _header_name="X-Api-Key" if scheme == "api_key_header" else None,
        _query_param="api_key" if scheme == "api_key_query" else None,
    )


def _jwt_rs256(sub: str) -> str:
    def b(d: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()

    return f"{b({'alg': 'RS256', 'typ': 'JWT'})}.{b({'sub': sub})}.sig"


_SCHEMES = {
    # scheme -> (secret, expected-placement checker name)
    "bearer": SENTINEL,
    "api_key_header": SENTINEL,
    "basic": f"user:{SENTINEL}",
    "api_key_query": SENTINEL,
}


class _FakeOk:
    """Stand-in for schemathesis.core.result.Ok (isinstance target)."""

    def __init__(self, kwargs: dict) -> None:
        self._kwargs = kwargs

    def ok(self):
        case = MagicMock()
        case.as_transport_kwargs.return_value = {
            k: (dict(v) if isinstance(v, dict) else v) for k, v in self._kwargs.items()
        }
        op = MagicMock()
        op.as_strategy.return_value.example.return_value = case
        return op


def _generated(url: str) -> dict:
    """Transport kwargs shaped like schemathesis output, with placeholder auth."""
    return {
        "method": "GET",
        "url": url,
        "headers": {"authorization": "Bearer undefined", "x-api-key": "6"},
        "params": {"api_key": "generated", "q": "1"},
    }


def _schema_for(urls: list[str]) -> MagicMock:
    get_schema = MagicMock()
    get_schema.get_all_operations.return_value = iter([_FakeOk(_generated(u)) for u in urls])
    schema = MagicMock()
    schema.include.return_value = get_schema
    return schema


class _RecordingAdapter(BaseAdapter):
    """Transport adapter that records PreparedRequests and answers 200 with HSTS."""

    def __init__(self) -> None:
        super().__init__()
        self.sent: list = []

    def send(self, request, **kwargs):  # noqa: D401 - requests API
        self.sent.append(request)
        resp = Response()
        resp.status_code = 200
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
        resp.request = request
        resp.url = request.url
        resp._content = b""
        return resp

    def close(self) -> None:
        return None


class _RecordingSession(requests.Session):
    """Real requests.Session that also records the kwargs of each request() call."""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[dict] = []
        self.adapter = _RecordingAdapter()
        self.mount("https://", self.adapter)
        self.mount("http://", self.adapter)

    def request(self, method, url, **kwargs):  # type: ignore[override]
        self.calls.append({"method": method, "url": url, **kwargs})
        return super().request(method, url, **kwargs)


def _run(cred_ctx, urls, *, run_alg_confusion=False, forged=b"forged-token"):
    session = _RecordingSession()
    baseline_headers = dict(session.headers)
    baseline_params = dict(session.params)
    baseline_auth = session.auth
    from quirk.scanner.rest_fuzzer import run_fuzz_scan

    with (
        patch("quirk.scanner.rest_fuzzer.SCHEMATHESIS_AVAILABLE", True),
        patch("quirk.scanner.rest_fuzzer._SchemaOk", _FakeOk),
        patch("quirk.scanner.rest_fuzzer.schemathesis") as mock_st,
        patch("quirk.scanner.rest_fuzzer.validate_external_url",
              return_value=SimpleNamespace(ok=True, reason="", resolved_ip="")),
        patch("quirk.scanner.rest_fuzzer.confirm_fuzz_gate", return_value=True),
        patch("quirk.scanner.rest_fuzzer._probe_tls_downgrade", return_value=False),
        patch("quirk.scanner.rest_fuzzer._probe_cipher_weak", return_value=False),
        patch("quirk.scanner.rest_fuzzer._fetch_jwks_public_key_pem", return_value=b"PEM"),
        patch("quirk.scanner.rest_fuzzer._forge_hs256_token", return_value=forged),
    ):
        mock_st.openapi.from_dict.return_value = _schema_for(urls)
        findings = run_fuzz_scan(
            spec_dict={"paths": {"/a": {}}},
            base_url=BASE_URL,
            cfg=SimpleNamespace(security=SimpleNamespace(allow_internal_targets=True)),
            cred_ctx=cred_ctx,
            budget=100,
            is_tty=True,
            run_alg_confusion=run_alg_confusion,
            _session=session,
        )
    assert dict(session.headers) == baseline_headers, "session.headers was modified (D-02)"
    assert dict(session.params) == baseline_params, "session.params was modified (D-02)"
    assert session.auth is baseline_auth, "session.auth was modified (D-02)"
    return session, findings


def _expected_value(scheme: str, secret: str) -> tuple[str, str]:
    """(where, value) the operator credential must appear as."""
    if scheme == "bearer":
        return ("Authorization", f"Bearer {secret}")
    if scheme == "api_key_header":
        return ("X-Api-Key", secret)
    if scheme == "basic":
        return ("Authorization", "Basic " + base64.b64encode(secret.encode()).decode())
    return ("query:api_key", secret)


def _carries(prepared, scheme: str, secret: str) -> bool:
    where, value = _expected_value(scheme, secret)
    if where.startswith("query:"):
        qs = parse_qs(urlparse(prepared.url).query)
        return qs.get(where.split(":", 1)[1]) == [value]
    return prepared.headers.get(where) == value


def _leaks(prepared, scheme: str, secret: str) -> bool:
    _, value = _expected_value(scheme, secret)
    blob = prepared.url + " " + " ".join(f"{k}: {v}" for k, v in prepared.headers.items())
    return SENTINEL in blob or value in blob


# ---------------------------------------------------------------------------
# Pure helper: attach_credential
# ---------------------------------------------------------------------------

def test_attach_adds_header_on_https_base_host():
    from quirk.scanner.rest_fuzzer import attach_credential

    out = attach_credential(
        {"method": "GET", "url": "https://api.example.com/x"},
        {"Authorization": "Bearer T"}, None, "api.example.com",
    )
    assert out["headers"] == {"Authorization": "Bearer T"}


def test_attach_host_compared_case_insensitively():
    from quirk.scanner.rest_fuzzer import attach_credential

    out = attach_credential(
        {"method": "GET", "url": "https://API.Example.COM/x"},
        {"Authorization": "Bearer T"}, None, "api.example.com",
    )
    assert out["headers"]["Authorization"] == "Bearer T"


@pytest.mark.parametrize("generated_name", ["authorization", "AUTHORIZATION", "Authorization"])
def test_attach_replaces_generated_header_case_insensitively(generated_name):
    from quirk.scanner.rest_fuzzer import attach_credential

    out = attach_credential(
        {"url": "https://h.example/x", "headers": {generated_name: "Bearer undefined", "Accept": "a"}},
        {"Authorization": "Bearer T"}, None, "h.example",
    )
    auth_keys = [k for k in out["headers"] if k.lower() == "authorization"]
    assert auth_keys == ["Authorization"]
    assert out["headers"]["Authorization"] == "Bearer T"
    assert out["headers"]["Accept"] == "a"


def test_attach_replaces_generated_api_key_header():
    from quirk.scanner.rest_fuzzer import attach_credential

    out = attach_credential(
        {"url": "https://h.example/x", "headers": {"x-api-key": "6"}},
        {"X-Api-Key": "K"}, None, "h.example",
    )
    assert out["headers"] == {"X-Api-Key": "K"}


@pytest.mark.parametrize("params", [None, {}, {"api_key": "gen", "q": "1"}])
def test_attach_query_param_dict_forms(params):
    from quirk.scanner.rest_fuzzer import attach_credential

    kwargs = {"url": "https://h.example/x"}
    if params is not None:
        kwargs["params"] = params
    out = attach_credential(kwargs, {}, ("api_key", "K"), "h.example")
    assert out["params"]["api_key"] == "K"
    if params:
        assert out["params"]["q"] == "1"


def test_attach_query_param_list_of_pairs():
    from quirk.scanner.rest_fuzzer import attach_credential

    out = attach_credential(
        {"url": "https://h.example/x", "params": [("api_key", "gen"), ("q", "1")]},
        {}, ("api_key", "K"), "h.example",
    )
    pairs = list(out["params"].items()) if isinstance(out["params"], dict) else list(out["params"])
    assert ("api_key", "K") in pairs
    assert ("api_key", "gen") not in pairs
    assert ("q", "1") in pairs


def test_attach_does_not_mutate_input():
    from quirk.scanner.rest_fuzzer import attach_credential

    headers = {"authorization": "Bearer undefined"}
    kwargs = {"url": "https://h.example/x", "headers": headers}
    attach_credential(kwargs, {"Authorization": "Bearer T"}, None, "h.example")
    assert headers == {"authorization": "Bearer undefined"}


@pytest.mark.parametrize("url", [
    "http://h.example/x",          # D-06: plaintext HTTP never gets a credential
    "https://other.example/x",     # another host
    "https://h.example.evil/x",    # suffix trick
    "",                            # no URL
])
def test_attach_refuses_non_https_or_foreign_host(url):
    from quirk.scanner.rest_fuzzer import attach_credential

    kwargs = {"url": url, "headers": {"authorization": "Bearer undefined"}}
    out = attach_credential(kwargs, {"Authorization": "Bearer T"}, ("api_key", "K"), "h.example")
    assert out == {"url": url, "headers": {"authorization": "Bearer undefined"}}


def test_attach_no_credential_is_noop():
    from quirk.scanner.rest_fuzzer import attach_credential

    kwargs = {"url": "https://h.example/x", "headers": {"a": "b"}}
    assert attach_credential(kwargs, {}, None, "h.example") == kwargs


# ---------------------------------------------------------------------------
# run_fuzz_scan matrix: four schemes
# ---------------------------------------------------------------------------

_URLS = [
    f"{BASE_URL}/a",
    "https://API.EXAMPLE.com/b",          # same host, different case
    "http://api.example.com/plain",       # D-06: plaintext, same host
    "https://other.example.net/c",        # another host
]


@pytest.mark.parametrize("scheme", list(_SCHEMES))
def test_run_fuzz_scan_credential_only_on_https_base_host(scheme):
    secret = _SCHEMES[scheme]
    session, findings = _run(_ctx(scheme, secret), _URLS)

    sent = {p.url.split("?", 1)[0].lower(): p for p in session.adapter.sent}
    assert len(session.adapter.sent) == 4

    for https_url in (f"{BASE_URL}/a", "https://api.example.com/b"):
        prepared = sent[https_url]
        assert _carries(prepared, scheme, secret), f"{scheme}: credential missing on {https_url}"
        # exactly one operator value: the generated placeholder is gone
        if scheme in ("bearer", "basic"):
            assert prepared.headers["Authorization"] != "Bearer undefined"
        if scheme == "api_key_header":
            assert prepared.headers["X-Api-Key"] == secret
        if scheme == "api_key_query":
            assert parse_qs(urlparse(prepared.url).query)["api_key"] == [secret]

    for clean_url in ("http://api.example.com/plain", "https://other.example.net/c"):
        assert not _leaks(sent[clean_url], scheme, secret), f"{scheme}: credential leaked to {clean_url}"

    for call in session.calls:
        assert call.get("allow_redirects") is False

    for f in findings:
        for value in vars(f).values():
            assert SENTINEL not in str(value)


def test_run_fuzz_scan_without_cred_ctx_sends_generated_kwargs_untouched():
    session, _ = _run(None, [f"{BASE_URL}/a"])
    assert session.calls[0]["headers"] == {"authorization": "Bearer undefined", "x-api-key": "6"}
    assert session.calls[0]["params"] == {"api_key": "generated", "q": "1"}


def test_forged_probe_carries_only_the_forged_token():
    """D-01/D-02: the alg-confusion request never carries the operator bearer."""
    token = _jwt_rs256(SENTINEL)
    session, _ = _run(_ctx("bearer", token), [f"{BASE_URL}/a"], run_alg_confusion=True)

    forged_calls = [c for c in session.calls
                    if c.get("headers", {}).get("Authorization") == "Bearer forged-token"]
    assert len(forged_calls) == 1
    forged = forged_calls[0]
    assert forged["headers"] == {"Authorization": "Bearer forged-token"}
    assert "params" not in forged or not forged["params"]
    assert forged["allow_redirects"] is False

    forged_wire = [p for p in session.adapter.sent
                   if p.headers.get("Authorization") == "Bearer forged-token"]
    assert len(forged_wire) == 1
    assert token not in forged_wire[0].url
    assert all(token not in v for v in forged_wire[0].headers.values())

    ordinary = [p for p in session.adapter.sent
                if p.headers.get("Authorization") == f"Bearer {token}"]
    assert len(ordinary) == 1
