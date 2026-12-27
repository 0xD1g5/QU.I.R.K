"""Phase 266 FUZZ-05 / D-04, D-05: no fuzz-run log record, finding or error carries the secret.

The wire tests drive a REAL ``requests.Session`` against a loopback HTTPS server
(``tests.jwks_wire_helpers.make_https_server``), so urllib3's DEBUG request line
(``"GET /path?api_key=... HTTP/1.1" 200``) is actually produced; a mocked session
never reaches urllib3 (RESEARCH Pitfall 3).

The SENTINEL (28 chars) is already caught by safe_str's 8+ char query pattern, so
the query-scheme log proof uses a 5-char key that only value-based redaction can
catch (RESEARCH Pitfall 1). ``test_short_key_leaks_when_redact_is_identity`` is the
standing mutation check: with ``CredentialContext.redact`` made a no-op the same
run DOES put the short key in a urllib3 record, so the absence assertions above it
are not vacuous.

Runs without the optional ``api`` extra (schemathesis, ``_SchemaOk`` and
``SCHEMATHESIS_AVAILABLE`` are patched), so no skip is needed.
"""
from __future__ import annotations

import base64
import logging
import shutil
import socket
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

import pytest
import requests

from quirk.auth.credentials import CredentialContext
from tests.jwks_wire_helpers import make_https_server

SENTINEL = "QUIRK_SENTINEL_CRED_d41d8cd9"
SHORT_KEY = "Zq7Kx"
FUZZ_LOGGER = "quirk.scanner.rest_fuzzer"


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


_SCHEMES = {
    "bearer": SENTINEL,
    "api_key_header": SENTINEL,
    "basic": f"user:{SENTINEL}",
    "api_key_query": SENTINEL,
}


def _needles(scheme: str, secret: str) -> list[str]:
    out = [secret, SENTINEL]
    if scheme == "basic":
        out.append(base64.b64encode(secret.encode()).decode())
    return out


def _has_credential(scheme: str, secret: str):
    """Server-side predicate: does this request carry the operator credential?"""
    def check(path: str, headers: dict) -> bool:
        lower = {k.lower(): v for k, v in headers.items()}
        if scheme == "bearer":
            return lower.get("authorization") == f"Bearer {secret}"
        if scheme == "api_key_header":
            return lower.get("x-api-key") == secret
        if scheme == "basic":
            return lower.get("authorization") == "Basic " + base64.b64encode(secret.encode()).decode()
        return parse_qs(urlparse(path).query).get("api_key") == [secret]
    return check


class _FakeOk:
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


def _schema_for(urls: list[str]) -> MagicMock:
    ops = [
        _FakeOk({
            "method": "GET",
            "url": u,
            "headers": {"authorization": "Bearer undefined", "x-api-key": "6"},
            "params": {"q": "1"},
        })
        for u in urls
    ]
    get_schema = MagicMock()
    get_schema.get_all_operations.return_value = iter(ops)
    schema = MagicMock()
    schema.include.return_value = get_schema
    return schema


class _RecordingSession(requests.Session):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[dict] = []
        self.responses: list = []

    def request(self, method, url, **kwargs):  # type: ignore[override]
        self.calls.append({"method": method, "url": url, **kwargs})
        resp = super().request(method, url, **kwargs)
        self.responses.append(resp)
        return resp


def _run(base_url: str, urls: list[str], cred_ctx, *, ca_path=None, session=None,
         scope=None):
    from quirk.scanner.rest_fuzzer import run_fuzz_scan

    session = session if session is not None else _RecordingSession()
    if ca_path is not None:
        session.verify = ca_path
    scope = scope or (lambda *a, **k: SimpleNamespace(ok=True, reason="", resolved_ip=""))
    with (
        patch("quirk.scanner.rest_fuzzer.SCHEMATHESIS_AVAILABLE", True),
        patch("quirk.scanner.rest_fuzzer._SchemaOk", _FakeOk),
        patch("quirk.scanner.rest_fuzzer.schemathesis") as mock_st,
        patch("quirk.scanner.rest_fuzzer.validate_external_url", side_effect=scope),
        patch("quirk.scanner.rest_fuzzer.confirm_fuzz_gate", return_value=True),
        patch("quirk.scanner.rest_fuzzer._probe_tls_downgrade", return_value=False),
        patch("quirk.scanner.rest_fuzzer._probe_cipher_weak", return_value=False),
    ):
        mock_st.openapi.from_dict.return_value = _schema_for(urls)
        findings = run_fuzz_scan(
            spec_dict={"paths": {"/a": {}}},
            base_url=base_url,
            cfg=SimpleNamespace(security=SimpleNamespace(allow_internal_targets=True)),
            cred_ctx=cred_ctx,
            budget=100,
            is_tty=True,
            run_alg_confusion=False,
            _session=session,
        )
    return session, findings


def _assert_absent(caplog, findings, needles: list[str]) -> None:
    for rec in caplog.records:
        message = rec.getMessage()
        for needle in needles:
            assert needle not in message, f"secret in {rec.name} record: {message!r}"
            assert needle not in (rec.exc_text or "")
    text = caplog.text
    for needle in needles:
        assert needle not in text, "secret in formatted log output"
    for finding in findings:
        for field_name, value in vars(finding).items():
            for needle in needles:
                assert needle not in str(value), f"secret in finding field {field_name}"


def _debug_logging(caplog) -> None:
    """DEBUG on the root AND on urllib3: the kubernetes client's Configuration sets
    the urllib3 logger to WARNING for the rest of the process, so with only the
    root level these tests depended on which tests ran before them."""
    caplog.set_level(logging.DEBUG)
    caplog.set_level(logging.DEBUG, logger="urllib3")


def _urllib3_request_lines(caplog) -> list[str]:
    return [
        r.getMessage() for r in caplog.records
        if r.name.startswith("urllib3.connectionpool") and '"GET ' in r.getMessage()
    ]


@pytest.fixture
def https_server_factory():
    servers = []

    def factory(**kwargs):
        server, ca_path = make_https_server(**kwargs)
        servers.append(server)
        return server, ca_path

    yield factory
    for server in servers:
        server.shutdown()
        server.server_close()
        shutil.rmtree(server.tmpdir, ignore_errors=True)


def _filters_on_all(names) -> dict:
    return {n: list(logging.getLogger(n).filters) for n in names}


# ---------------------------------------------------------------------------
# Logger enumeration and filter unit
# ---------------------------------------------------------------------------

def test_fuzz_logger_names_enumerated_from_installed_source():
    from quirk.scanner.rest_fuzzer import _fuzz_logger_names

    names = _fuzz_logger_names()
    for required in ("urllib3.connectionpool", "urllib3.connection", "requests", FUZZ_LOGGER):
        assert required in names
    # derived from the installed source, not only the baseline tuple
    import pathlib

    import urllib3

    root = pathlib.Path(urllib3.__file__).parent
    for py in root.rglob("*.py"):
        if "getLogger(__name__)" in py.read_text(encoding="utf-8"):
            rel = py.relative_to(root.parent).with_suffix("")
            parts = list(rel.parts)
            if parts[-1] == "__init__":
                parts = parts[:-1]
            assert ".".join(parts) in names


@pytest.mark.parametrize("form", ["raw", "quote_plus", "base64"])
def test_filter_rewrites_secret_forms(form):
    from urllib.parse import quote_plus

    from quirk.scanner.rest_fuzzer import _RedactSecretFilter

    secret = f"user:{SENTINEL}/+"
    ctx = _ctx("basic", secret)
    rendered = {
        "raw": secret,
        "quote_plus": quote_plus(secret),
        "base64": base64.b64encode(secret.encode()).decode(),
    }[form]
    record = logging.LogRecord("urllib3.connectionpool", logging.DEBUG, __file__, 1,
                               "%s %s", ("GET", f"/x?k={rendered}"), None)
    assert _RedactSecretFilter(ctx).filter(record) is True
    assert rendered not in record.getMessage()
    assert "REDACTED" in record.getMessage()
    assert record.args is None


def test_filter_redacts_exception_traceback():
    from quirk.scanner.rest_fuzzer import _RedactSecretFilter

    ctx = _ctx("api_key_query", SHORT_KEY)
    try:
        raise ValueError(f"bad url /x?api_key={SHORT_KEY}")
    except ValueError:
        exc_info = sys.exc_info()
    record = logging.LogRecord("requests", logging.ERROR, __file__, 1, "failed", None, exc_info)
    _RedactSecretFilter(ctx).filter(record)
    assert record.exc_info is None
    assert SHORT_KEY not in (record.exc_text or "")
    assert "REDACTED" in record.exc_text
    assert SHORT_KEY not in logging.Formatter().format(record)


def test_filter_never_raises():
    from quirk.scanner.rest_fuzzer import _RedactSecretFilter

    record = logging.LogRecord("x", logging.INFO, __file__, 1, "%d", ("not-an-int",), None)
    assert _RedactSecretFilter(_ctx("bearer", SENTINEL)).filter(record) is True


def test_filters_installed_during_run_and_removed_after(https_server_factory):
    from quirk.scanner.rest_fuzzer import _RedactSecretFilter, _fuzz_logger_names

    server, ca_path = https_server_factory()
    base = f"https://127.0.0.1:{server.server_address[1]}"
    names = sorted(_fuzz_logger_names())
    before = _filters_on_all(names)
    seen_during: dict = {}

    class _Probe(_RecordingSession):
        def request(self, method, url, **kwargs):  # type: ignore[override]
            seen_during.update(_filters_on_all(names))
            return super().request(method, url, **kwargs)

    _run(base, [f"{base}/a"], _ctx("bearer", SENTINEL), ca_path=ca_path, session=_Probe())
    for name in names:
        added = [f for f in seen_during[name] if isinstance(f, _RedactSecretFilter)]
        assert len(added) == 1, f"filter not installed on {name} during the run"
    assert _filters_on_all(names) == before


def test_filters_removed_when_run_raises():
    from quirk.scanner.rest_fuzzer import _fuzz_logger_names

    names = sorted(_fuzz_logger_names())
    before = _filters_on_all(names)

    def boom(*a, **k):
        raise RuntimeError("scope gate exploded")

    with pytest.raises(RuntimeError):
        _run("https://api.example.com", ["https://api.example.com/a"],
             _ctx("bearer", SENTINEL), scope=boom)
    assert _filters_on_all(names) == before


def test_no_filter_installed_without_cred_ctx(https_server_factory):
    from quirk.scanner.rest_fuzzer import _RedactSecretFilter, _fuzz_logger_names

    server, ca_path = https_server_factory()
    base = f"https://127.0.0.1:{server.server_address[1]}"
    names = sorted(_fuzz_logger_names())
    seen_during: dict = {}

    class _Probe(_RecordingSession):
        def request(self, method, url, **kwargs):  # type: ignore[override]
            seen_during.update(_filters_on_all(names))
            return super().request(method, url, **kwargs)

    _run(base, [f"{base}/a"], None, ca_path=ca_path, session=_Probe())
    for name in names:
        assert not [f for f in seen_during[name] if isinstance(f, _RedactSecretFilter)]


# ---------------------------------------------------------------------------
# Wire: four schemes against a real HTTPS server
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("scheme", list(_SCHEMES))
def test_wire_sentinel_on_every_ordinary_probe_and_in_no_log(scheme, caplog, https_server_factory):
    secret = _SCHEMES[scheme]
    server, ca_path = https_server_factory(expect_credential=_has_credential(scheme, secret))
    base = f"https://127.0.0.1:{server.server_address[1]}"

    _debug_logging(caplog)
    session, findings = _run(base, [f"{base}/a", f"{base}/b"], _ctx(scheme, secret), ca_path=ca_path)

    assert len(server.seen) == 2
    check = _has_credential(scheme, secret)
    for path, headers in server.seen:
        assert check(path, headers), f"{scheme}: credential missing on {path}"
    assert [r.status_code for r in session.responses] == [200, 200]
    assert _urllib3_request_lines(caplog), "urllib3 DEBUG request line was not exercised"
    _assert_absent(caplog, findings, _needles(scheme, secret))


@pytest.mark.parametrize("scheme", list(_SCHEMES))
def test_wire_server_rejects_without_credential(scheme, https_server_factory):
    """The loopback server answers 401 to an unauthenticated probe (D-05)."""
    secret = _SCHEMES[scheme]
    server, ca_path = https_server_factory(expect_credential=_has_credential(scheme, secret))
    base = f"https://127.0.0.1:{server.server_address[1]}"
    session, _ = _run(base, [f"{base}/a"], None, ca_path=ca_path)
    assert [r.status_code for r in session.responses] == [401]


def test_wire_short_query_key_absent_from_urllib3_debug_line(caplog, https_server_factory):
    """The short key evades safe_str's 8+ char pattern; only value redaction catches it."""
    server, ca_path = https_server_factory(expect_credential=_has_credential("api_key_query", SHORT_KEY))
    base = f"https://127.0.0.1:{server.server_address[1]}"

    _debug_logging(caplog)
    session, findings = _run(base, [f"{base}/a"], _ctx("api_key_query", SHORT_KEY), ca_path=ca_path)

    assert [r.status_code for r in session.responses] == [200]
    lines = _urllib3_request_lines(caplog)
    assert lines and all("api_key=REDACTED" in line for line in lines)
    _assert_absent(caplog, findings, [SHORT_KEY])


def test_short_key_leaks_when_redact_is_identity(caplog, https_server_factory, monkeypatch):
    """Mutation check (D-05): redact() made a no-op puts the short key in a urllib3 record."""
    monkeypatch.setattr(CredentialContext, "redact", lambda self, text: str(text))
    server, ca_path = https_server_factory(expect_credential=_has_credential("api_key_query", SHORT_KEY))
    base = f"https://127.0.0.1:{server.server_address[1]}"

    _debug_logging(caplog)
    _run(base, [f"{base}/a"], _ctx("api_key_query", SHORT_KEY), ca_path=ca_path)
    assert any(SHORT_KEY in line for line in _urllib3_request_lines(caplog))


def test_wire_redirect_is_not_followed(caplog, https_server_factory):
    """D-02: a 302 to another host is recorded, not followed, and carries nothing there."""
    other, ca_path_other = https_server_factory()
    other_url = f"https://localhost:{other.server_address[1]}/landing"
    server, ca_path = https_server_factory(
        expect_credential=_has_credential("api_key_query", SHORT_KEY),
        redirect_path="/moved",
        redirect_location=other_url,
    )
    base = f"https://127.0.0.1:{server.server_address[1]}"

    _debug_logging(caplog)
    session, findings = _run(base, [f"{base}/moved"], _ctx("api_key_query", SHORT_KEY), ca_path=ca_path)

    assert other.seen == [], "redirect was followed to another host"
    assert [r.status_code for r in session.responses] == [302]
    assert session.responses[0].history == []
    assert all(c.get("allow_redirects") is False for c in session.calls)
    _assert_absent(caplog, findings, [SHORT_KEY])


def test_request_failure_log_site_is_redacted(caplog):
    """The 'Fuzz request failed' warning and urllib3's retry lines never carry the key."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        closed_port = s.getsockname()[1]
    base = f"https://127.0.0.1:{closed_port}"

    _debug_logging(caplog)
    _, findings = _run(base, [f"{base}/a"], _ctx("api_key_query", SHORT_KEY))

    failed = [r for r in caplog.records if r.name == FUZZ_LOGGER and "Fuzz request failed" in r.getMessage()]
    assert failed, "request-failure log site was not exercised"
    _assert_absent(caplog, findings, [SHORT_KEY])


# ---------------------------------------------------------------------------
# Code review 266 WR-01: escaped (repr) and whitespace-trimmed renderings
# ---------------------------------------------------------------------------

def test_redact_covers_repr_escaped_form_of_secret_with_control_char():
    """A secret carrying a trailing control character (e.g. from an env var or
    prompt, which are not stripped) is rendered by ``repr()`` in library error
    messages such as requests' ``InvalidHeader``. Both the escaped form and the
    trimmed form must be redacted."""
    secret = "shortkey\n"
    ctx = _ctx("api_key_header", secret)
    message = f"Invalid leading whitespace in header value: {secret!r}"
    out = ctx.redact(message)
    assert "shortkey" not in out
    assert "REDACTED" in out
    assert "shortkey" not in ctx.redact("value=shortkey;")


def test_redact_real_invalid_header_message_carries_no_secret():
    secret = "shortkey\n"
    ctx = _ctx("api_key_header", secret)
    req = requests.Request(
        "GET", "https://127.0.0.1:1/", headers={"X-Api-Key": secret}
    )
    with pytest.raises(Exception) as excinfo:
        requests.Session().prepare_request(req)
    assert "shortkey" in str(excinfo.value)  # the library does render it
    assert "shortkey" not in ctx.redact(str(excinfo.value))


# ---------------------------------------------------------------------------
# Code review 266 WR-02: no server-set cookie rides on a later probe
# ---------------------------------------------------------------------------

def _cookie_setting_handler(default_cls):
    class CookieHandler(default_cls):
        def end_headers(self) -> None:
            self.send_header("Set-Cookie", "sid=server-session; Path=/")
            super().end_headers()

    return CookieHandler


def test_wire_server_set_cookie_is_not_replayed_on_later_probes(https_server_factory):
    """A session cookie set by the target must not accompany later probes: the
    forged-token probe shares the session, so a replayed cookie could authenticate
    it and turn an ordinary rejection into a false acceptance."""
    server, ca_path = https_server_factory(handler_factory=_cookie_setting_handler)
    base = f"https://127.0.0.1:{server.server_address[1]}"

    session, _ = _run(base, [f"{base}/a", f"{base}/b", f"{base}/c"],
                      _ctx("bearer", SENTINEL), ca_path=ca_path)

    assert len(server.seen) == 3
    for path, headers in server.seen:
        lower = {k.lower() for k in headers}
        assert "cookie" not in lower, f"server-set cookie replayed on {path}"
    assert len(session.cookies) == 0
