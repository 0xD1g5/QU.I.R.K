"""Phase 266 FUZZ-06 / D-06, D-07, D-08: ``http_creds`` is a spec-level MEDIUM statement.

Contract:
  - the row is derived once per fuzz run from the spec alone: top-level
    ``servers[].url`` declares at least one ``http://`` URL AND the spec declares
    authentication (non-empty ``components.securitySchemes``, non-empty
    ``securityDefinitions`` or a non-empty top-level ``security``);
  - it never depends on the credential context or on any dispatched URL;
  - severity MEDIUM, so ``build_evidence_summary``'s ``fuzz_finding_count``
    (CRITICAL/HIGH only) is unchanged by it;
  - it is emitted after the CONFIRM gate and before the schemathesis
    missing-extra return, so it appears even without the ``api`` extra;
  - Swagger 2.0 ``schemes``/``host`` is not counted (mirrors openapi_scanner's
    ``plaintext_server``, which reads top-level ``servers`` only).

Runs without the optional ``api`` extra: schemathesis, ``_SchemaOk`` and
``SCHEMATHESIS_AVAILABLE`` are patched, so no skip is needed.
"""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from quirk.auth.credentials import CredentialContext
from quirk.scanner import rest_fuzzer as rf

REPO = Path(__file__).resolve().parents[1]
FUZZ_TARGET = REPO / "quantum-chaos-enterprise-lab" / "fuzz-target" / "main.py"

_BEARER_SCHEMES = {"bearerAuth": {"type": "http", "scheme": "bearer"}}


def _spec(servers=None, *, schemes=None, definitions=None, security=None, n_paths=3, extra=None) -> dict:
    spec: dict = {
        "openapi": "3.0.0",
        "info": {"title": "t", "version": "1"},
        "paths": {f"/p{i}": {"get": {"responses": {"200": {"description": "ok"}}}} for i in range(n_paths)},
    }
    if servers is not None:
        spec["servers"] = [{"url": u} for u in servers]
    if schemes is not None:
        spec["components"] = {"securitySchemes": schemes}
    if definitions is not None:
        spec["securityDefinitions"] = definitions
    if security is not None:
        spec["security"] = security
    if extra:
        spec.update(extra)
    return spec


def _cfg() -> MagicMock:
    cfg = MagicMock()
    cfg.security = SimpleNamespace(allow_internal_targets=True)
    return cfg


def _ctx() -> CredentialContext:
    return CredentialContext(scheme="bearer", _secret_buf=bytearray(b"tok-266-03"))


def _schema_mock(n_ops: int) -> MagicMock:
    ops = []
    for i in range(n_ops):
        res = MagicMock(spec=rf._SchemaOk)
        case = MagicMock()
        case.as_transport_kwargs.side_effect = (
            lambda base_url, i=i: {"method": "GET", "url": f"{base_url}/p{i}"}
        )
        res.ok.return_value.as_strategy.return_value.example.return_value = case
        ops.append(res)
    get_schema = MagicMock()
    get_schema.get_all_operations.return_value = iter(ops)
    schema = MagicMock()
    schema.include.return_value = get_schema
    return schema


def _run(spec: dict, base_url: str, *, cred_ctx=None, schemathesis_available=True, gate=True, n_ops=3):
    resp = MagicMock(status_code=200, headers={"Strict-Transport-Security": "max-age=1"})
    session = MagicMock()
    session.request.return_value = resp
    with (
        patch.object(rf, "SCHEMATHESIS_AVAILABLE", schemathesis_available),
        patch.object(rf, "schemathesis", create=True) as st,
        patch.object(rf, "validate_external_url",
                     return_value=SimpleNamespace(ok=True, reason="", resolved_ip="")),
        patch.object(rf, "confirm_fuzz_gate", return_value=gate),
        patch.object(rf, "_probe_tls_downgrade", return_value=False),
        patch.object(rf, "_probe_cipher_weak", return_value=False),
    ):
        st.openapi.from_dict.return_value = _schema_mock(n_ops)
        return rf.run_fuzz_scan(
            spec_dict=spec, base_url=base_url, cfg=_cfg(), cred_ctx=cred_ctx,
            budget=n_ops + 5, is_tty=True, run_alg_confusion=False, _session=session,
        )


def _http_creds(rows):
    return [r for r in rows if getattr(r, "service_detail", None) == "http_creds"]


# ---------------------------------------------------------------------------
# Predicate
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "spec, expected",
    [
        (_spec(["http://api.example.com"], schemes=_BEARER_SCHEMES), True),
        (_spec(["http://api.example.com"], definitions={"k": {"type": "apiKey"}}), True),
        (_spec(["http://api.example.com"], security=[{"bearerAuth": []}]), True),
        (_spec(["https://a.example.com", "http://b.example.com"], schemes=_BEARER_SCHEMES), True),
        (_spec(["http://api.example.com"]), False),
        (_spec(["http://api.example.com"], schemes={}, definitions={}, security=[]), False),
        (_spec(["https://api.example.com"], schemes=_BEARER_SCHEMES), False),
        (_spec(None, schemes=_BEARER_SCHEMES), False),
        (_spec(None, definitions={"k": {"type": "apiKey"}},
               extra={"swagger": "2.0", "schemes": ["http"], "host": "api.example.com"}), False),
    ],
    ids=[
        "http+securitySchemes", "http+securityDefinitions", "http+top-level-security",
        "mixed-servers+securitySchemes", "http-no-auth", "http-empty-auth",
        "https-only", "no-servers", "swagger2-schemes-not-counted",
    ],
)
def test_spec_declares_http_creds_predicate(spec, expected) -> None:
    assert rf._spec_declares_http_creds(spec) is expected


@pytest.mark.parametrize(
    "spec",
    [
        None, [], "x", 3,
        {"servers": "http://a.example.com", "security": [{}]},
        {"servers": [None, 3, {"url": 5}], "security": [{"a": []}]},
        {"servers": [{"url": "http://a.example.com"}], "components": "nope"},
        {"servers": [{"url": "http://a.example.com"}], "components": {"securitySchemes": ["a"]}},
        {"servers": [{"url": "http://a.example.com"}], "security": {"a": []}},
        {"servers": [{"url": "http://[::1"}], "security": [{"a": []}]},
    ],
)
def test_spec_declares_http_creds_tolerates_malformed_shapes(spec) -> None:
    assert rf._spec_declares_http_creds(spec) is False


# ---------------------------------------------------------------------------
# run_fuzz_scan emission
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("cred", [None, "bearer"], ids=["no-cred", "bearer-cred"])
@pytest.mark.parametrize("base_url", ["https://api.example.com", "http://api.example.com"],
                         ids=["cli-shape-https-base", "library-shape-http-base"])
def test_one_medium_row_independent_of_credential_and_dispatch(cred, base_url) -> None:
    spec = _spec(["http://api.example.com"], schemes=_BEARER_SCHEMES)
    rows = _http_creds(_run(spec, base_url, cred_ctx=_ctx() if cred else None))
    assert len(rows) == 1
    row = rows[0]
    assert row.severity == "MEDIUM"
    assert row.protocol == "REST_FUZZ"
    assert row.host == "api.example.com"
    assert row.port == (443 if base_url.startswith("https") else 80)


def test_no_row_without_declared_auth_even_with_credential() -> None:
    spec = _spec(["http://api.example.com"])
    assert _http_creds(_run(spec, "http://api.example.com", cred_ctx=_ctx())) == []


def test_no_row_for_https_only_servers() -> None:
    spec = _spec(["https://api.example.com"], schemes=_BEARER_SCHEMES)
    assert _http_creds(_run(spec, "https://api.example.com", cred_ctx=_ctx())) == []


def test_many_paths_and_http_dispatches_still_one_row() -> None:
    spec = _spec(["http://api.example.com"], schemes=_BEARER_SCHEMES, n_paths=8)
    rows = _http_creds(_run(spec, "http://api.example.com", cred_ctx=_ctx(), n_ops=8))
    assert len(rows) == 1


def test_row_emitted_when_schemathesis_missing() -> None:
    spec = _spec(["http://api.example.com"], schemes=_BEARER_SCHEMES)
    rows = _run(spec, "https://api.example.com", schemathesis_available=False)
    details = sorted((r.service_detail, r.severity) for r in rows)
    assert ("http_creds", "MEDIUM") in details
    assert ("schemathesis not installed", "INFO") in details
    assert len(rows) == 2


def test_declined_gate_emits_nothing() -> None:
    spec = _spec(["http://api.example.com"], schemes=_BEARER_SCHEMES)
    assert _run(spec, "https://api.example.com", gate=False) == []
    assert _run(spec, "https://api.example.com", gate=False, schemathesis_available=False) == []


def test_no_credential_ever_sent_to_http_url() -> None:
    """D-06: with an http:// base, no dispatched request carries the operator credential."""
    spec = _spec(["http://api.example.com"], schemes=_BEARER_SCHEMES)
    resp = MagicMock(status_code=200, headers={})
    session = MagicMock()
    session.request.return_value = resp
    with (
        patch.object(rf, "SCHEMATHESIS_AVAILABLE", True),
        patch.object(rf, "schemathesis", create=True) as st,
        patch.object(rf, "validate_external_url",
                     return_value=SimpleNamespace(ok=True, reason="", resolved_ip="")),
        patch.object(rf, "confirm_fuzz_gate", return_value=True),
    ):
        st.openapi.from_dict.return_value = _schema_mock(3)
        rf.run_fuzz_scan(spec_dict=spec, base_url="http://api.example.com", cfg=_cfg(),
                         cred_ctx=_ctx(), budget=8, is_tty=True, _session=session)
    assert session.request.call_count == 3
    for call in session.request.call_args_list:
        assert "tok-266-03" not in repr(call)


# ---------------------------------------------------------------------------
# Evidence: MEDIUM is not counted by fuzz_finding_count (D-08)
# ---------------------------------------------------------------------------

def test_http_creds_row_not_counted_in_fuzz_finding_count() -> None:
    from quirk.intelligence.evidence import build_evidence_summary

    spec = _spec(["http://api.example.com"], schemes=_BEARER_SCHEMES)
    rows = _http_creds(_run(spec, "https://api.example.com"))
    assert len(rows) == 1
    assert build_evidence_summary(rows)["fuzz_finding_count"] == 0

    # The pre-266 HIGH row did count; prove the counter itself still works.
    from quirk.models import CryptoEndpoint
    old = CryptoEndpoint(host="api.example.com", port=443, protocol="REST_FUZZ",
                         service_detail="http_creds", severity="HIGH",
                         scanned_at=rows[0].scanned_at)
    assert build_evidence_summary([old])["fuzz_finding_count"] == 1

# ---------------------------------------------------------------------------
# Chaos-lab fixture stays a positive oracle (orchestrator resolution 5)
# ---------------------------------------------------------------------------

def _fixture_spec() -> dict:
    tree = ast.parse(FUZZ_TARGET.read_text(encoding="utf-8"))
    for node in tree.body:
        targets = []
        if isinstance(node, ast.Assign):
            targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
            value = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            targets = [node.target.id]
            value = node.value
        for name in targets:
            if isinstance(value, ast.Dict):
                try:
                    candidate = ast.literal_eval(value)
                except ValueError:
                    continue
                if isinstance(candidate, dict) and "openapi" in candidate and "paths" in candidate:
                    return candidate
    raise AssertionError(f"no literal OpenAPI dict found in {FUZZ_TARGET}")


def test_chaos_lab_fuzz_target_spec_triggers_http_creds() -> None:
    spec = _fixture_spec()
    assert any(s.get("url") == "http://localhost:20100" for s in spec.get("servers", []))
    assert rf._spec_declares_http_creds(spec) is True
