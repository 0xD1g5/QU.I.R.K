"""Phase 271-01 (FUZZ-09): the REST fuzzer probes tell the truth.

Real loopback ``ssl`` servers prove the three crypto probes (D-04), mocked
dispatch proves row emission (D-02, D-03, D-05, A-02, A-03). Nothing here
touches a real network; every socket is 127.0.0.1.

The legacy-protocol legs (TLS 1.0 / 1.1 only, eNULL) need an OpenSSL that can
build such a server context. Ubuntu OpenSSL 3.0.x can (A-06), so a fallback
skip here fails instead when ``CI`` is set (registered in tests/skip_registry.py).
"""
from __future__ import annotations

import ast
import datetime
import os
import pathlib
import socket
import ssl
import threading
import warnings
from unittest.mock import MagicMock, patch

import pytest

from quirk.scanner import rest_fuzzer as rf
from quirk.scanner.rest_fuzz_catalog import (
    REST_FUZZ_INFO_KINDS,
    REST_FUZZ_OBSERVED_KINDS,
    REST_FUZZ_OBSERVED_PREFIX,
    REST_FUZZ_SEVERITY,
    has_observation,
)
from quirk.util.weak_crypto import is_weak_cipher_classification

H = "127.0.0.1"


# ---------------------------------------------------------------------------
# Catalogue
# ---------------------------------------------------------------------------

def test_catalogue_severities_and_kinds():
    assert REST_FUZZ_SEVERITY == {
        "alg_confusion": "CRITICAL",
        "cipher_weak": "HIGH",
        "tls_downgrade_accepted": "LOW",
        "hsts_missing": "MEDIUM",
        "http_creds": "MEDIUM",
    }
    assert REST_FUZZ_INFO_KINDS == frozenset({"probe_skipped", "schemathesis not installed"})
    assert REST_FUZZ_OBSERVED_KINDS == frozenset(
        {"cipher_weak", "tls_downgrade_accepted", "hsts_missing"}
    )
    assert REST_FUZZ_OBSERVED_PREFIX == "rest_fuzz_observed:"


def test_has_observation():
    assert has_observation("rest_fuzz_observed:https") is True
    assert has_observation(None) is False
    assert has_observation("") is False
    assert has_observation("https") is False


def test_catalogue_is_a_stdlib_leaf():
    src = pathlib.Path(rf.__file__).with_name("rest_fuzz_catalog.py").read_text(encoding="utf-8")
    for node in ast.walk(ast.parse(src)):
        mods = []
        if isinstance(node, ast.Import):
            mods = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            mods = [node.module or ""]
        for m in mods:
            top = m.split(".")[0]
            assert top not in {"requests", "schemathesis", "quirk"}, m


# ---------------------------------------------------------------------------
# probe_hsts
# ---------------------------------------------------------------------------

def test_probe_hsts_any_header_case():
    from requests.structures import CaseInsensitiveDict

    assert rf.probe_hsts(CaseInsensitiveDict({"Strict-Transport-Security": "max-age=1"})) is False
    assert rf.probe_hsts({"Strict-Transport-Security": "max-age=1"}) is False
    assert rf.probe_hsts({"strict-transport-security": "max-age=1"}) is False
    assert rf.probe_hsts({}) is True
    assert rf.probe_hsts({"Content-Type": "application/json"}) is True


# ---------------------------------------------------------------------------
# Loopback TLS servers
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def pki(tmp_path_factory):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    d = tmp_path_factory.mktemp("pki271")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=2))
        .sign(key, hashes.SHA256())
    )
    cert_p, key_p = d / "c.pem", d / "k.pem"
    cert_p.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_p.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        )
    )
    return str(cert_p), str(key_p)


@pytest.fixture
def servers():
    """Track listening sockets so each test closes what it opened."""
    opened = []
    yield opened
    for s in opened:
        try:
            s.close()
        except OSError:
            pass


def _server(pki, opened, min_v=None, max_v=None, ciphers=None) -> int:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        if min_v is not None:
            ctx.minimum_version = min_v
        if max_v is not None:
            ctx.maximum_version = max_v
    if ciphers:
        ctx.set_ciphers(ciphers)
    ctx.load_cert_chain(*pki)
    ls = socket.socket()
    ls.bind((H, 0))
    ls.listen(8)
    opened.append(ls)
    port = ls.getsockname()[1]

    def loop():
        while True:
            try:
                s, _ = ls.accept()
            except OSError:
                return
            try:
                t = ctx.wrap_socket(s, server_side=True)
                t.recv(1)
                t.close()
            except Exception:
                try:
                    s.close()
                except Exception:
                    pass

    threading.Thread(target=loop, daemon=True).start()
    return port


def _legacy_server_or_skip(pki, opened, **kw) -> int:
    """Build a legacy-protocol server; A-06: fail (not skip) when CI is set."""
    try:
        return _server(pki, opened, **kw)
    except (ssl.SSLError, ValueError, AttributeError) as exc:
        reason = f"this OpenSSL cannot build the legacy server ({type(exc).__name__})"
        if os.environ.get("CI"):
            pytest.fail(reason + "; CI must execute the legacy legs (A-06)")
        pytest.skip(reason)


def _free_port() -> int:
    s = socket.socket()
    s.bind((H, 0))
    p = s.getsockname()[1]
    s.close()
    return p


def test_cipher_weak_none_against_modern_server(pki, servers):
    port = _server(pki, servers)
    assert rf._probe_cipher_weak(H, port, server_hostname=H) is None


def test_cipher_weak_none_against_strong_tls12_server(pki, servers):
    port = _server(pki, servers, max_v=ssl.TLSVersion.TLSv1_2)
    assert rf._probe_cipher_weak(H, port, server_hostname=H) is None


def test_cipher_weak_returns_classifier_weak_name_against_enull_server(pki, servers):
    port = _legacy_server_or_skip(
        pki, servers, max_v=ssl.TLSVersion.TLSv1_2, ciphers="eNULL:@SECLEVEL=0"
    )
    got = rf._probe_cipher_weak(H, port, server_hostname=H)
    assert isinstance(got, str)
    assert is_weak_cipher_classification(got) is True


def test_tls_downgrade_none_against_modern_server(pki, servers):
    port = _server(pki, servers)
    assert rf._probe_tls_downgrade(H, port, server_hostname=H) is None


def test_tls_downgrade_returns_tlsv1_against_tls10_only_server(pki, servers):
    port = _legacy_server_or_skip(
        pki, servers,
        min_v=ssl.TLSVersion.TLSv1, max_v=ssl.TLSVersion.TLSv1,
        ciphers="DEFAULT:@SECLEVEL=0",
    )
    assert rf._probe_tls_downgrade(H, port, server_hostname=H) == "TLSv1"


def test_tls_downgrade_returns_tlsv11_against_tls11_only_server(pki, servers):
    port = _legacy_server_or_skip(
        pki, servers,
        min_v=ssl.TLSVersion.TLSv1_1, max_v=ssl.TLSVersion.TLSv1_1,
        ciphers="DEFAULT:@SECLEVEL=0",
    )
    assert rf._probe_tls_downgrade(H, port, server_hostname=H) == "TLSv1.1"


def test_probes_return_none_on_closed_port():
    port = _free_port()
    assert rf._probe_tls_downgrade(H, port, server_hostname=H) is None
    assert rf._probe_cipher_weak(H, port, server_hostname=H) is None


def test_weak_contexts_are_confined_to_the_two_probe_functions():
    """T-271-01: set_ciphers and CERT_NONE live only inside the two probes."""
    tree = ast.parse(pathlib.Path(rf.__file__).read_text(encoding="utf-8"))
    allowed = {"_probe_tls_downgrade", "_probe_cipher_weak"}
    offenders = []

    def walk(node, fn):
        for child in ast.iter_child_nodes(node):
            cur = child.name if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else fn
            hit = False
            if isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute):
                hit = child.func.attr == "set_ciphers"
            if isinstance(child, ast.Attribute) and child.attr == "CERT_NONE":
                hit = True
            if hit and fn not in allowed:
                offenders.append((fn, child.lineno))
            walk(child, cur)

    walk(tree, None)
    assert offenders == []


# ---------------------------------------------------------------------------
# Mocked dispatch (runs in CI: schemathesis is absent there)
# ---------------------------------------------------------------------------

class _FakeOk:
    def __init__(self, op=None):
        self._op = op

    def ok(self):
        return self._op


def _ops(n):
    out = []
    for i in range(n):
        res = MagicMock(spec=_FakeOk)
        case = MagicMock()
        case.as_transport_kwargs.return_value = {
            "method": "GET", "url": f"{BASE_HOLDER[0]}/p{i}",
        }
        op = MagicMock()
        op.as_strategy.return_value.example.return_value = case
        res.ok.return_value = op
        out.append(res)
    return out


BASE_HOLDER = ["https://api.example.com"]


def _scope():
    s = MagicMock()
    s.ok = True
    s.resolved_ip = "93.184.216.34"
    return s


def _resp(headers=None, status=200):
    r = MagicMock()
    r.status_code = status
    r.headers = headers if headers is not None else {}
    return r


def _run(base, headers=None, tls=None, cipher=None, n=3, run_alg=False, session=None,
         alg_status=200, bearer=True):
    BASE_HOLDER[0] = base
    session = session or MagicMock()
    if not isinstance(session.request.side_effect, list) and session.request.side_effect is None:
        session.request.return_value = _resp(headers, status=200)
    cfg = MagicMock()
    cfg.security.allow_internal_targets = False
    mod = MagicMock()
    sch = MagicMock()
    sch.include.return_value.get_all_operations.return_value = _ops(n)
    mod.openapi.from_dict.return_value = sch
    kw = {}
    if run_alg:
        cred = MagicMock()
        cred.scheme = "bearer"
        cred.bearer_declared_alg.return_value = "RS256"
        cred._secret_buf = b"a.b.c"
        cred.as_headers.return_value = {}
        cred.query_param.return_value = None
        cred.redact.side_effect = lambda t: t
        kw["cred_ctx"] = cred
    with patch.object(rf, "SCHEMATHESIS_AVAILABLE", True), \
         patch.object(rf, "_SchemaOk", _FakeOk), \
         patch.object(rf, "schemathesis", mod, create=True), \
         patch.object(rf, "validate_external_url", return_value=_scope()), \
         patch.object(rf, "_probe_tls_downgrade", return_value=tls), \
         patch.object(rf, "_probe_cipher_weak", return_value=cipher), \
         patch.object(rf, "_fetch_jwks_public_key_pem", return_value=b"PEM"), \
         patch.object(rf, "_forge_hs256_token", return_value=b"forged"):
        rows = rf.run_fuzz_scan(
            spec_dict={"openapi": "3.0.0"}, base_url=base, cfg=cfg, budget=50,
            prompt_fn=lambda _: "CONFIRM", is_tty=True, _session=session,
            run_alg_confusion=run_alg, **kw,
        )
    return rows, session


def _by(rows, kind):
    return [r for r in rows if r.service_detail == kind]


def test_hsts_missing_once_on_https_with_marker():
    rows, _ = _run("https://api.example.com")
    hsts = _by(rows, "hsts_missing")
    assert len(hsts) == 1
    assert hsts[0].severity == "MEDIUM"
    assert hsts[0].tls_enum_notes == "rest_fuzz_observed:https"
    assert hsts[0].tls_version is None and hsts[0].cipher_suite is None


def test_hsts_present_case_insensitive_emits_nothing():
    from requests.structures import CaseInsensitiveDict

    hdr = CaseInsensitiveDict({"Strict-Transport-Security": "max-age=31536000"})
    rows, _ = _run("https://api.example.com", headers=hdr)
    assert _by(rows, "hsts_missing") == []


def test_hsts_never_emitted_for_http_base():
    rows, _ = _run("http://api.example.com")
    assert _by(rows, "hsts_missing") == []


def test_connection_probe_rows_carry_severity_and_observation():
    rows, _ = _run("https://api.example.com", tls="TLSv1", cipher="ECDHE-RSA-NULL-SHA")
    td = _by(rows, "tls_downgrade_accepted")
    cw = _by(rows, "cipher_weak")
    assert len(td) == 1 and len(cw) == 1
    assert td[0].severity == "LOW"
    assert td[0].tls_enum_notes == "rest_fuzz_observed:accepted=TLSv1"
    assert cw[0].severity == "HIGH"
    assert cw[0].tls_enum_notes == "rest_fuzz_observed:negotiated=ECDHE-RSA-NULL-SHA"


@pytest.mark.parametrize("val", [None, False])
def test_falsy_probe_results_emit_no_rows(val):
    rows, _ = _run("https://api.example.com", tls=val, cipher=val)
    assert _by(rows, "tls_downgrade_accepted") == []
    assert _by(rows, "cipher_weak") == []


def test_alg_confusion_one_row_per_run_and_request_count_unchanged():
    rows, session = _run("https://api.example.com", n=3, run_alg=True)
    alg = _by(rows, "alg_confusion")
    assert len(alg) == 1
    assert alg[0].severity == "CRITICAL"
    assert alg[0].tls_enum_notes is None
    forged_calls = [
        c for c in session.request.call_args_list
        if "Authorization" in (c.kwargs.get("headers") or {})
        and "forged" in c.kwargs["headers"]["Authorization"]
    ]
    # A-02: still one forged request per dispatched operation (3), only the row dedupes.
    assert len(forged_calls) == 3


def test_fuzz_rows_use_known_literals_and_catalogue_severity():
    rows, _ = _run("https://api.example.com", tls="TLSv1", cipher="X-NULL", n=2, run_alg=True)
    known = set(REST_FUZZ_SEVERITY) | set(REST_FUZZ_INFO_KINDS)
    for r in rows:
        assert r.service_detail in known
        if r.service_detail in REST_FUZZ_SEVERITY:
            assert r.severity == REST_FUZZ_SEVERITY[r.service_detail]
