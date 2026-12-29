"""Tests for OpenAPI spec scanner (SPEC-01/02/03, Phase 94).

TDD RED phase — these tests are written before the implementation exists.

Coverage:
  - test_local_file_parse: local OAS 3.0 YAML yields CryptoEndpoint rows
  - test_url_scope_rejected: URL outside cfg.targets raises SpecParsingError before network
  - test_oversize_rejected: >10MB file raises SpecParsingError before yaml.safe_load
  - test_external_ref_ssrf_guard: external $ref raises SpecParsingError with ZERO network calls
  - test_missing_extra_degrades: OPENAPI_AVAILABLE=False returns missing_extra endpoint, never raises
  - test_url_scope_rejected_redacts_userinfo_and_query (Phase 172 D-03 / SAFE-03):
    SpecParsingError's message never contains userinfo or query-string values.
    Falsifiability: reverting the redaction helper to truncation-only makes
    this test fail; a skip (guarded by a real import probe, not a bare
    pytest.skip) means the [api] extra is missing, not that the behaviour
    passed — see the skipif reason on that test.
"""

from __future__ import annotations

import os
import tempfile
import textwrap
import json
from unittest.mock import MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_MINIMAL_OAS3_YAML = textwrap.dedent("""\
    openapi: "3.0.0"
    info:
      title: Test API
      version: "1.0.0"
    servers:
      - url: "https://api.example.com/v1"
      - url: "http://api.example.com/v1"
    paths:
      /users:
        get:
          summary: List users
          security:
            - bearerAuth: []
          responses:
            "200":
              description: OK
      /public:
        get:
          summary: Public endpoint — no security
          responses:
            "200":
              description: OK
    components:
      securitySchemes:
        bearerAuth:
          type: http
          scheme: bearer
          bearerFormat: JWT
        apiKeyAuth:
          type: apiKey
          in: header
          name: X-Api-Key
""")

_EXTERNAL_REF_OAS3_YAML = textwrap.dedent("""\
    openapi: "3.0.0"
    info:
      title: Dangerous Spec
      version: "1.0.0"
    servers:
      - url: "https://api.example.com"
    paths:
      /users:
        $ref: "http://169.254.169.254/metadata"
""")


# ---------------------------------------------------------------------------
# Test: local file parse (SPEC-01)
# ---------------------------------------------------------------------------

def test_local_file_parse(tmp_path):
    """A local OAS 3.0 YAML file yields CryptoEndpoint rows.

    Expects:
    - Security scheme rows (protocol="OPENAPI")
    - A plaintext http:// server row (service_detail contains "plaintext_server")
    - One unauthenticated_operations row (278-02: total and the operations in tls_enum_notes)
    """
    from quirk.scanner.openapi_scanner import scan_openapi_spec, SpecParsingError, OPENAPI_AVAILABLE

    if not OPENAPI_AVAILABLE:
        pytest.skip("openapi-spec-validator not installed")

    spec_file = tmp_path / "api.yaml"
    spec_file.write_text(_MINIMAL_OAS3_YAML)

    endpoints = scan_openapi_spec(str(spec_file), cfg_targets=["https://api.example.com"])

    assert len(endpoints) > 0, "Expected at least one CryptoEndpoint from the spec"

    protocols = {ep.protocol for ep in endpoints}
    assert "OPENAPI" in protocols, f"Expected protocol='OPENAPI' among endpoints; got {protocols}"

    service_details = {ep.service_detail for ep in endpoints}

    # Plaintext server check
    plaintext_eps = [ep for ep in endpoints if "plaintext_server" in (ep.service_detail or "")]
    assert len(plaintext_eps) >= 1, (
        f"Expected at least one plaintext_server endpoint; service_details={service_details}"
    )

    # Unauthenticated path check: since 278-02 ONE row per API holds the operations
    # (service_detail "unauthenticated_operations", total and list in tls_enum_notes).
    unauth_eps = [ep for ep in endpoints if (ep.service_detail or "") == "unauthenticated_operations"]
    assert len(unauth_eps) == 1, (
        f"Expected exactly one unauthenticated_operations row; service_details={service_details}"
    )
    assert '"total":1' in (unauth_eps[0].tls_enum_notes or ""), unauth_eps[0].tls_enum_notes
    assert "GET /public" in (unauth_eps[0].tls_enum_notes or "")


def test_local_file_security_scheme_rows(tmp_path):
    """Security scheme rows carry the scheme name and JWT bearerFormat alg."""
    from quirk.scanner.openapi_scanner import scan_openapi_spec, OPENAPI_AVAILABLE

    if not OPENAPI_AVAILABLE:
        pytest.skip("openapi-spec-validator not installed")

    spec_file = tmp_path / "api.yaml"
    spec_file.write_text(_MINIMAL_OAS3_YAML)

    endpoints = scan_openapi_spec(str(spec_file), cfg_targets=[])
    security_eps = [ep for ep in endpoints if "security_scheme" in (ep.service_detail or "")]
    assert len(security_eps) >= 1, (
        f"Expected at least one security_scheme endpoint; details={[ep.service_detail for ep in endpoints]}"
    )


# ---------------------------------------------------------------------------
# Test: URL scope rejected (SPEC-02)
# ---------------------------------------------------------------------------

def test_url_scope_rejected():
    """A URL not in cfg.targets raises SpecParsingError BEFORE any network call."""
    from quirk.scanner.openapi_scanner import scan_openapi_spec, SpecParsingError, OPENAPI_AVAILABLE

    if not OPENAPI_AVAILABLE:
        pytest.skip("openapi-spec-validator not installed")

    url = "https://evil.example.com/openapi.yaml"
    cfg_targets = ["https://safe.example.com"]

    # Patch httpx.stream to assert it is never called
    with patch("httpx.stream") as mock_get:
        with pytest.raises(SpecParsingError, match="scope"):
            scan_openapi_spec(url, cfg_targets=cfg_targets)
        mock_get.assert_not_called()


try:
    import openapi_spec_validator as _osv  # noqa: F401
    _API_EXTRA_INSTALLED = True
except ImportError:
    _API_EXTRA_INSTALLED = False


@pytest.mark.skipif(
    not _API_EXTRA_INSTALLED,
    reason=(
        "the [api] extra (openapi-spec-validator) is not installed under this "
        "interpreter — a skip here means the extra is missing, NOT that the "
        "SAFE-03 redaction behaviour passed. Run under the project .venv."
    ),
)
def test_url_scope_rejected_redacts_userinfo_and_query():
    """Phase 172 D-03 (SAFE-03): SpecParsingError from the scope gate never
    reports userinfo or query-string values for an out-of-scope URL.

    Falsifiability: reverting quirk.util.url_allowlist._redact_url_preview to
    truncation-only makes this fail (hunter2/SECRETVALUE would reappear in the
    message). A skip (not a pass) is reported if the [api] extra is missing —
    see the skipif reason above; this guards against the vacuous-green failure
    mode documented in Phase 172 RESEARCH.md Section 6.
    """
    from quirk.scanner.openapi_scanner import scan_openapi_spec, SpecParsingError

    url = "https://user:hunter2@evil.example.com/openapi.json?token=SECRETVALUE"
    cfg_targets = ["api.acme.com"]

    with patch("httpx.stream") as mock_get:
        with pytest.raises(SpecParsingError) as exc_info:
            scan_openapi_spec(url, cfg_targets=cfg_targets)
        mock_get.assert_not_called()

    msg = str(exc_info.value)
    assert "hunter2" not in msg
    assert "SECRETVALUE" not in msg
    assert "evil.example.com" in msg  # D-03/D-04: host retained deliberately


# ---------------------------------------------------------------------------
# Test: oversize rejected (SPEC-03 DoS guard)
# ---------------------------------------------------------------------------

def test_oversize_rejected(tmp_path):
    """A file over 10 MB raises SpecParsingError before yaml.safe_load."""
    from quirk.scanner.openapi_scanner import scan_openapi_spec, SpecParsingError, MAX_SPEC_BYTES, OPENAPI_AVAILABLE

    if not OPENAPI_AVAILABLE:
        pytest.skip("openapi-spec-validator not installed")

    # Create a file slightly over the limit
    big_file = tmp_path / "big_spec.yaml"
    big_file.write_bytes(b"x" * (MAX_SPEC_BYTES + 1))

    with patch("yaml.safe_load") as mock_yaml:
        with pytest.raises(SpecParsingError, match="10 MB"):
            scan_openapi_spec(str(big_file), cfg_targets=[])
        mock_yaml.assert_not_called()


# ---------------------------------------------------------------------------
# Test: external $ref SSRF guard (SPEC-03)
# ---------------------------------------------------------------------------

def test_external_ref_ssrf_guard(tmp_path):
    """A spec containing $ref 'http://169.254.169.254/meta' raises SpecParsingError.

    CRITICAL: httpx.stream and openapi_spec_validator.validate MUST NOT be called.
    This is the primary SSRF guard test — proven by mock assertion.
    """
    from quirk.scanner.openapi_scanner import scan_openapi_spec, SpecParsingError, OPENAPI_AVAILABLE

    if not OPENAPI_AVAILABLE:
        pytest.skip("openapi-spec-validator not installed")

    spec_file = tmp_path / "ssrf_spec.yaml"
    spec_file.write_text(_EXTERNAL_REF_OAS3_YAML)

    with patch("httpx.stream") as mock_get:
        # Patch the validator to assert it is never called
        with patch("quirk.scanner.openapi_scanner._oas_validate") as mock_validate:
            with pytest.raises(SpecParsingError, match="(?i)ssrf|external.*ref|ref.*external"):
                scan_openapi_spec(str(spec_file), cfg_targets=[])
            mock_validate.assert_not_called()
        mock_get.assert_not_called()


# ---------------------------------------------------------------------------
# Test: missing extra degrades gracefully (no raise)
# ---------------------------------------------------------------------------

def test_missing_extra_degrades():
    """With OPENAPI_AVAILABLE=False, scan returns a single missing_extra endpoint."""
    import quirk.scanner.openapi_scanner as oas_mod

    with patch.object(oas_mod, "OPENAPI_AVAILABLE", False):
        endpoints = oas_mod.scan_openapi_spec("some_spec.yaml", cfg_targets=[])

    assert len(endpoints) == 1
    ep = endpoints[0]
    assert ep.scan_error_category == "missing_extra", (
        f"Expected scan_error_category='missing_extra', got {ep.scan_error_category!r}"
    )
    assert ep.protocol == "OPENAPI"


def test_missing_extra_endpoint_host_keeps_only_scheme_host_path():
    """The degraded endpoint for a spec URL records the URL without its
    userinfo, query or fragment; a local path is recorded as given."""
    import quirk.scanner.openapi_scanner as oas_mod

    url = "https://user:pw-Q7X9@api.example/openapi.json?access_token=TOK-Q7X9#frag"
    with patch.object(oas_mod, "OPENAPI_AVAILABLE", False):
        (ep,) = oas_mod.scan_openapi_spec(url, cfg_targets=[])
        (local,) = oas_mod.scan_openapi_spec("specs/some_spec.yaml", cfg_targets=[])
    assert "Q7X9" not in ep.host
    assert "access_token" not in ep.host and "frag" not in ep.host
    assert ep.host.startswith("https://api.example/openapi.json")
    assert len(ep.host) <= 64
    assert local.host == "specs/some_spec.yaml"


# ---------------------------------------------------------------------------
# Test: openapi_plaintext_server_count evidence counter (SCORE-01)
# ---------------------------------------------------------------------------

def test_openapi_plaintext_server_evidence_counter(tmp_path):
    """OpenAPI plaintext server endpoints increment openapi_plaintext_server_count in evidence."""
    from quirk.scanner.openapi_scanner import scan_openapi_spec, OPENAPI_AVAILABLE
    from quirk.intelligence.evidence import build_evidence_summary

    if not OPENAPI_AVAILABLE:
        pytest.skip("openapi-spec-validator not installed")

    spec_file = tmp_path / "api.yaml"
    spec_file.write_text(_MINIMAL_OAS3_YAML)

    endpoints = scan_openapi_spec(str(spec_file), cfg_targets=[])
    evidence = build_evidence_summary(endpoints)

    assert evidence["openapi_plaintext_server_count"] >= 1, (
        f"Expected openapi_plaintext_server_count >= 1; got {evidence['openapi_plaintext_server_count']}"
    )


# ---------------------------------------------------------------------------
# CR-01 regression: bare-FQDN targets must match a full URL by HOST (not prefix)
# ---------------------------------------------------------------------------

@pytest.mark.xfail(
    reason="TRIAGE-149: same DNS-blocked-sandbox SSRF-guard root cause as "
    "tests/scanner/test_jwt_hardening.py - api.example.com fails validate_external_url()'s "
    "dns_failure check inside scan_openapi_spec's SSRF gate before httpx.stream is reached; not "
    "a scope-matching regression; see docs/test-triage-149.md#openapi-scanner-dns-blocked",
    strict=False,
)
def test_url_scope_accepts_bare_fqdn_target():
    """A URL whose host is in bare-FQDN cfg.targets passes the scope gate (CR-01).

    Regression for the prefix-match bug: cfg.targets are bare FQDNs like
    'api.example.com', which never prefix-match 'https://api.example.com/...'.
    The scope gate must compare HOSTS. We mock httpx.stream so the request is
    intercepted AFTER the scope gate has been passed.
    """
    from quirk.scanner.openapi_scanner import scan_openapi_spec, SpecParsingError

    url = "https://api.example.com/openapi.yaml"
    cfg_targets = ["api.example.com"]  # bare FQDN — the real cfg.targets.fqdns shape

    import httpx

    body = b"openapi: 3.0.0\ninfo:\n  title: t\n  version: '1'\npaths: {}\n"
    mock_stream = MagicMock()
    mock_stream.__enter__.return_value = httpx.Response(200, content=body, request=httpx.Request("GET", url))

    with patch("httpx.stream", return_value=mock_stream) as mock_get:
        # Should NOT raise a scope error; httpx.stream must be reached.
        try:
            scan_openapi_spec(url, cfg_targets=cfg_targets)
        except SpecParsingError as exc:
            assert "scope" not in str(exc).lower(), f"scope gate wrongly rejected in-scope host: {exc}"
        mock_get.assert_called_once()


# ---------------------------------------------------------------------------
# 235.3-03 D-05: spec outcome recording
# ---------------------------------------------------------------------------
import socket as _socket

from quirk.scanner.openapi_scanner import SpecParsingError as _SPE, scan_openapi_spec as _scan_spec
from quirk.scanner.target_outcome import TargetOutcomeContractError, TargetOutcomes


def test_openapi_outcome_loopback_refused_then_raises():
    # [api] extra absent from CI .[all]: without it the scanner returns its
    # missing_extra row before any fetch, so these outcome legs cannot run.
    pytest.importorskip("openapi_spec_validator")
    url = "http://localhost:20001/openapi.json"
    sink = TargetOutcomes([url])
    with pytest.raises(_SPE):
        _scan_spec(url, cfg_targets=["localhost"], allow_internal=False, outcomes=sink)
    res = sink.resolved()
    assert [r.kind for r in res] == ["refused"]
    assert "loopback" in res[0].detail


def test_openapi_outcome_closed_port_unreachable_then_raises():
    # [api] extra absent from CI .[all]: without it the scanner returns its
    # missing_extra row before any fetch, so these outcome legs cannot run.
    pytest.importorskip("openapi_spec_validator")
    with _socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    url = f"http://127.0.0.1:{port}/openapi.json"
    sink = TargetOutcomes([url])
    with pytest.raises(_SPE):
        _scan_spec(url, cfg_targets=["127.0.0.1"], allow_internal=True, outcomes=sink)
    assert [r.kind for r in sink.resolved()] == ["unreachable"]


def test_openapi_outcome_local_file_answered(tmp_path):
    # [api] extra absent from CI .[all]: without it the scanner returns its
    # missing_extra row before any fetch, so these outcome legs cannot run.
    pytest.importorskip("openapi_spec_validator")
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps({"openapi": "3.0.0", "info": {"title": "t", "version": "1"}, "paths": {}}))
    sink = TargetOutcomes([str(spec)])
    _scan_spec(str(spec), outcomes=sink)
    assert [r.kind for r in sink.resolved()] == ["answered"]


def test_openapi_outcome_none_sink_unchanged():
    # [api] extra absent from CI .[all]: without it the scanner returns its
    # missing_extra row before any fetch, so these outcome legs cannot run.
    pytest.importorskip("openapi_spec_validator")
    with pytest.raises(_SPE):
        _scan_spec("http://localhost:20001/openapi.json", cfg_targets=["localhost"])


def test_openapi_outcome_contract_violation_propagates():
    # The spec is a single-target phase: a sink with any other shape (here two
    # expected targets) is a label-contract violation and must not be swallowed.
    sink = TargetOutcomes(["not-this-target", "nor-this-one"])
    with pytest.raises(TargetOutcomeContractError):
        _scan_spec(
            "http://localhost:20001/openapi.json", cfg_targets=["localhost"], outcomes=sink
        )


# ---------------------------------------------------------------------------
# 235.3 review A-CR-02 / A-WR-05: answered only once the spec is parsed
# ---------------------------------------------------------------------------

def _fake_http_resp(status, content=b""):
    import httpx
    req = httpx.Request("GET", "https://api.example.com/openapi.json")
    return httpx.Response(status, content=content, request=req)


_SPEC_URL = "https://api.example.com/openapi.json"


def _ok_guard():
    """Bypass the DNS-resolving SSRF guard so the fetch leg is exercised offline."""
    return patch(
        "quirk.scanner.openapi_scanner.validate_external_url",
        return_value=MagicMock(ok=True),
    )


@pytest.mark.parametrize("status", [404, 500, 401, 403])
def test_openapi_url_http_error_does_not_record_answered(status):
    # [api] extra absent from CI .[all]: without it the scanner returns its
    # missing_extra row before any fetch, so these outcome legs cannot run.
    pytest.importorskip("openapi_spec_validator")
    sink = TargetOutcomes([_SPEC_URL])
    with _ok_guard(), patch("quirk.scanner.openapi_scanner.fetch_validated",
               return_value=_fake_http_resp(status)):
        with pytest.raises(_SPE):
            _scan_spec(_SPEC_URL, cfg_targets=["api.example.com"], outcomes=sink)
    res = sink.resolved()
    assert [r.kind for r in res] == ["unreachable"]
    assert f"HTTP {status}" in res[0].detail
    assert res[0].detail != "no outcome recorded by scanner"


def test_openapi_url_oversize_does_not_record_answered():
    # [api] extra absent from CI .[all]: without it the scanner returns its
    # missing_extra row before any fetch, so these outcome legs cannot run.
    pytest.importorskip("openapi_spec_validator")
    from quirk.scanner import openapi_scanner as _mod
    sink = TargetOutcomes([_SPEC_URL])
    big = b"x" * (_mod.MAX_SPEC_BYTES + 1)
    with _ok_guard(), patch("quirk.scanner.openapi_scanner.fetch_validated",
               return_value=_fake_http_resp(200, big)):
        with pytest.raises(_SPE):
            _scan_spec(_SPEC_URL, cfg_targets=["api.example.com"], outcomes=sink)
    res = sink.resolved()
    assert [r.kind for r in res] == ["unreachable"]
    assert "10 MB" in res[0].detail


@pytest.mark.parametrize("body", [b"::: not: [valid", b"[1, 2, 3]"])
def test_openapi_url_invalid_spec_does_not_record_answered(body):
    # [api] extra absent from CI .[all]: without it the scanner returns its
    # missing_extra row before any fetch, so these outcome legs cannot run.
    pytest.importorskip("openapi_spec_validator")
    sink = TargetOutcomes([_SPEC_URL])
    with _ok_guard(), patch("quirk.scanner.openapi_scanner.fetch_validated",
               return_value=_fake_http_resp(200, body)):
        with pytest.raises(_SPE):
            _scan_spec(_SPEC_URL, cfg_targets=["api.example.com"], outcomes=sink)
    assert [r.kind for r in sink.resolved()] == ["unreachable"]


def test_openapi_url_external_ref_does_not_record_answered():
    # [api] extra absent from CI .[all]: without it the scanner returns its
    # missing_extra row before any fetch, so these outcome legs cannot run.
    pytest.importorskip("openapi_spec_validator")
    spec = {"openapi": "3.0.0", "info": {"title": "t", "version": "1"},
            "paths": {"/a": {"$ref": "https://evil.example.net/x.yaml"}}}
    sink = TargetOutcomes([_SPEC_URL])
    with _ok_guard(), patch("quirk.scanner.openapi_scanner.fetch_validated",
               return_value=_fake_http_resp(200, json.dumps(spec).encode())):
        with pytest.raises(_SPE):
            _scan_spec(_SPEC_URL, cfg_targets=["api.example.com"], outcomes=sink)
    assert [r.kind for r in sink.resolved()] == ["unreachable"]


def test_openapi_file_external_ref_does_not_record_answered(tmp_path):
    # [api] extra absent from CI .[all]: without it the scanner returns its
    # missing_extra row before any fetch, so these outcome legs cannot run.
    pytest.importorskip("openapi_spec_validator")
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps({
        "openapi": "3.0.0", "info": {"title": "t", "version": "1"},
        "paths": {"/a": {"$ref": "https://evil.example.net/x.yaml"}},
    }))
    sink = TargetOutcomes([str(spec)])
    with pytest.raises(_SPE):
        _scan_spec(str(spec), outcomes=sink)
    assert [r.kind for r in sink.resolved()] == ["unreachable"]


def test_openapi_url_valid_spec_records_answered():
    # [api] extra absent from CI .[all]: without it the scanner returns its
    # missing_extra row before any fetch, so these outcome legs cannot run.
    pytest.importorskip("openapi_spec_validator")
    spec = {"openapi": "3.0.0", "info": {"title": "t", "version": "1"}, "paths": {}}
    sink = TargetOutcomes([_SPEC_URL])
    with _ok_guard(), patch("quirk.scanner.openapi_scanner.fetch_validated",
               return_value=_fake_http_resp(200, json.dumps(spec).encode())):
        _scan_spec(_SPEC_URL, cfg_targets=["api.example.com"], outcomes=sink)
    assert [r.kind for r in sink.resolved()] == ["answered"]


# ---------------------------------------------------------------------------
# 266 D-09: load_openapi_spec split and the spec_dict seam
# ---------------------------------------------------------------------------

_SEAM_SPEC = {
    "openapi": "3.0.0", "info": {"title": "t", "version": "1"},
    "servers": [{"url": "http://api.example.com"}],
    "components": {"securitySchemes": {"jwt": {
        "type": "http", "scheme": "bearer", "bearerFormat": "RS256"}}},
    "paths": {"/a": {"get": {"responses": {"200": {"description": "ok"}}}}},
}


def _row_key(ep):
    return (ep.host, ep.port, ep.protocol, ep.service_detail, ep.severity, ep.cert_pubkey_alg)


def test_scan_rows_equal_extract_of_loaded_dict(tmp_path, monkeypatch):
    # The [api] extra is absent from CI .[all]; the load/extract path does not
    # need the validator, so pin availability rather than skipping.
    from quirk.scanner import openapi_scanner as _oa

    monkeypatch.setattr(_oa, "OPENAPI_AVAILABLE", True)
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps(_SEAM_SPEC))
    via_scan = [_row_key(e) for e in _oa.scan_openapi_spec(str(spec))]
    via_load = [_row_key(e) for e in _oa.extract_crypto_posture(_oa.load_openapi_spec(str(spec)))]
    assert via_scan == via_load
    assert via_scan  # the fixture yields rows, so equality is not vacuous


def test_scan_spec_dict_seam_skips_load_and_matches_rows(tmp_path, monkeypatch):
    from quirk.scanner import openapi_scanner as _oa

    monkeypatch.setattr(_oa, "OPENAPI_AVAILABLE", True)
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps(_SEAM_SPEC))
    expected = [_row_key(e) for e in _oa.scan_openapi_spec(str(spec))]

    calls = []

    def _spy(*a, **kw):
        calls.append(a)
        raise AssertionError("load step must not run when spec_dict is given")

    monkeypatch.setattr(_oa, "_load_spec_bytes_from_file", _spy)
    monkeypatch.setattr(_oa, "_fetch_spec_bytes_from_url", _spy)
    sink = TargetOutcomes([str(spec)])
    got = [_row_key(e) for e in _oa.scan_openapi_spec(
        str(spec), outcomes=sink, spec_dict=json.loads(json.dumps(_SEAM_SPEC)),
    )]
    assert got == expected
    assert calls == []
    assert sink.items == {}  # the seam never records outcomes a second time
    # A URL location with spec_dict also makes no fetch.
    _oa.scan_openapi_spec("https://api.example.com/spec.json", spec_dict=dict(_SEAM_SPEC))
    assert calls == []
