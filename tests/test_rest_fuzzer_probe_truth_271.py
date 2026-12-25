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
    REST_FUZZ_OBSERVED_KINDS,
    REST_FUZZ_OBSERVED_PREFIX,
    REST_FUZZ_SEVERITY,
    has_observation,
    has_observation_for,
)
from quirk.util.weak_crypto import is_weak_cipher_classification

H = "127.0.0.1"

# INFO inventory rows the fuzzer writes; they raise no finding (FUZZ-09).
_INFO_KINDS = {"probe_skipped", "schemathesis not installed"}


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
    # 271 review IN-06: the map is read-only, and the test-only INFO-kind set is gone.
    with pytest.raises(TypeError):
        REST_FUZZ_SEVERITY["hsts_missing"] = "HIGH"  # type: ignore[index]
    import quirk.scanner.rest_fuzz_catalog as cat
    assert not hasattr(cat, "REST_FUZZ_INFO_KINDS")
    # A-11 (CR-01): alg_confusion is marker-gated too; http_creds stays stored-sound.
    assert REST_FUZZ_OBSERVED_KINDS == frozenset(
        {"cipher_weak", "tls_downgrade_accepted", "hsts_missing", "alg_confusion"}
    )
    assert REST_FUZZ_OBSERVED_PREFIX == "rest_fuzz_observed:"


def test_has_observation():
    assert has_observation("rest_fuzz_observed:https") is True
    assert has_observation(None) is False
    assert has_observation("") is False
    assert has_observation("https") is False


@pytest.mark.parametrize("kind,notes,ok", [
    ("cipher_weak", "rest_fuzz_observed:negotiated=ECDHE-RSA-NULL-SHA", True),
    ("cipher_weak", "rest_fuzz_observed:", False),
    ("cipher_weak", "rest_fuzz_observed:negotiated=", False),
    ("cipher_weak", "rest_fuzz_observed:https", False),
    ("tls_downgrade_accepted", "rest_fuzz_observed:accepted=TLSv1", True),
    ("tls_downgrade_accepted", "rest_fuzz_observed:accepted=TLSv1.1", True),
    ("tls_downgrade_accepted", "rest_fuzz_observed:accepted=TLSv1.2", False),
    ("tls_downgrade_accepted", "rest_fuzz_observed:", False),
    ("hsts_missing", "rest_fuzz_observed:https", True),
    ("hsts_missing", "rest_fuzz_observed:http", False),
    ("hsts_missing", "rest_fuzz_observed:", False),
    ("alg_confusion", "rest_fuzz_observed:control=401;forged=200", True),
    ("alg_confusion", "rest_fuzz_observed:control=403;forged=204", True),
    ("alg_confusion", "rest_fuzz_observed:control=200;forged=200", False),
    ("alg_confusion", "rest_fuzz_observed:control=401;forged=401", False),
    ("alg_confusion", "rest_fuzz_observed:https", False),
    ("alg_confusion", None, False),
    ("http_creds", "rest_fuzz_observed:https", False),
])
def test_has_observation_for_checks_the_payload_shape_per_kind(kind, notes, ok):
    """271 review IN-01: the bare prefix, or another kind's payload, is not an observation."""
    assert has_observation_for(kind, notes) is ok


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


_CONFINED_FUNCS = frozenset({"_probe_tls_downgrade", "_probe_cipher_weak"})
_CONFINED_CONST = "_WEAK_CIPHER_OFFER"
_WEAK_ATTR_TARGETS = frozenset({"verify_mode", "check_hostname", "minimum_version"})
_WEAK_NAMES = frozenset({"CERT_NONE", "_create_unverified_context"})


def _confinement_offenders(src: str) -> list:
    """Every TLS-weakening construct outside the two probes (T-271-01).

    271 review IN-04 widened this from ``.set_ciphers(`` and ``.CERT_NONE`` to:
    a bare ``CERT_NONE`` name or ``from ssl import CERT_NONE``; any assignment to
    ``.verify_mode``, ``.check_hostname`` or ``.minimum_version``;
    ``_create_unverified_context`` as a name, attribute or import; and a
    non-docstring string holding ``@SECLEVEL=0`` other than the
    ``_WEAK_CIPHER_OFFER`` constant.
    """
    offenders = []

    def hit(node, in_const):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr == "set_ciphers":
                return "set_ciphers"
        if isinstance(node, ast.Attribute) and node.attr in _WEAK_NAMES:
            return node.attr
        if isinstance(node, ast.Name) and node.id in _WEAK_NAMES:
            return node.id
        if isinstance(node, ast.arg) and node.arg in _WEAK_NAMES:
            return node.arg
        if isinstance(node, ast.ImportFrom) and (node.module or "") == "ssl":
            bad = {a.name for a in node.names} & (_WEAK_NAMES | {"*"})
            if bad:
                return "from ssl import " + ",".join(sorted(bad))
        targets = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
            targets = [node.target]
        for t in targets:
            if isinstance(t, ast.Attribute) and t.attr in _WEAK_ATTR_TARGETS:
                return t.attr + " assignment"
        if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                and "@SECLEVEL=0" in node.value and not in_const):
            return "@SECLEVEL=0 string"
        return None

    def walk(node, fn, in_const):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.Expr) and isinstance(child.value, ast.Constant):
                continue  # docstrings and bare string statements are prose
            cur = child.name if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else fn
            const = in_const or (
                fn is None and isinstance(child, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == _CONFINED_CONST for t in child.targets)
            )
            what = hit(child, const)
            if what and fn not in _CONFINED_FUNCS:
                offenders.append((fn, getattr(child, "lineno", None), what))
            walk(child, cur, const)

    walk(ast.parse(src), None, False)
    return offenders


def test_weak_contexts_are_confined_to_the_two_probe_functions():
    """T-271-01: TLS-weakening constructs live only inside the two probes."""
    src = pathlib.Path(rf.__file__).read_text(encoding="utf-8")
    assert _confinement_offenders(src) == []


@pytest.mark.parametrize("violation", [
    "def f(ctx):\n    ctx.set_ciphers('ALL')\n",
    "import ssl\ndef f(ctx):\n    ctx.verify_mode = ssl.CERT_NONE\n",
    "from ssl import CERT_NONE\n",
    "def f(ctx):\n    return CERT_NONE\n",
    "def f(ctx):\n    ctx.verify_mode = 0\n",
    "def f(ctx):\n    ctx.check_hostname = False\n",
    "import ssl\ndef f(ctx):\n    ctx.minimum_version = ssl.TLSVersion.TLSv1\n",
    "import ssl\ndef f():\n    return ssl._create_unverified_context()\n",
    "from ssl import _create_unverified_context\n",
    "OTHER = 'DEFAULT:@SECLEVEL=0'\n",
    "def f():\n    return 'ALL:@SECLEVEL=0'\n",
])
def test_confinement_guard_flags_each_weakening_construct(violation):
    """271 review IN-04: the guard goes red on each construct it names."""
    assert _confinement_offenders(violation), violation


_ALLOWED_PROBE_SRC = (
    "import ssl\n"
    "_WEAK_CIPHER_OFFER = 'eNULL:@SECLEVEL=0'\n"
    "def _probe_cipher_weak(ctx):\n"
    "    \"\"\"doc mentions @SECLEVEL=0\"\"\"\n"
    "    ctx.check_hostname = False\n"
    "    ctx.verify_mode = ssl.CERT_NONE\n"
    "    ctx.set_ciphers(_WEAK_CIPHER_OFFER)\n"
    "def _probe_tls_downgrade(ctx):\n"
    "    ctx.minimum_version = ssl.TLSVersion.TLSv1\n"
    "    ctx.set_ciphers('DEFAULT:@SECLEVEL=0')\n"
)


def test_confinement_guard_allows_the_two_probes_and_the_offer_constant():
    assert _confinement_offenders(_ALLOWED_PROBE_SRC) == []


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


FORGED = "hdr.pld.c2lnbmF0dXJl"


def _alg_session(forged_status=200, control_status=401, other_status=200, control_exc=None):
    """Answer by Authorization header: the forged token, any other bearer (the
    A-11 control), or no bearer (the ordinary fuzz request)."""
    s = MagicMock()

    def req(**kw):
        auth = (kw.get("headers") or {}).get("Authorization", "")
        if auth == f"Bearer {FORGED}":
            return _resp(status=forged_status)
        if auth.startswith("Bearer "):
            if control_exc is not None:
                raise control_exc
            return _resp(status=control_status)
        return _resp(status=other_status)

    s.request.side_effect = req
    return s


def _auth_calls(session):
    return [(c.kwargs.get("headers") or {}).get("Authorization", "")
            for c in session.request.call_args_list
            if (c.kwargs.get("headers") or {}).get("Authorization")]


def _run_alg(session, n=3):
    with patch.object(rf, "_forge_hs256_token", return_value=FORGED.encode()):
        BASE_HOLDER[0] = "https://api.example.com"
        cfg = MagicMock()
        cfg.security.allow_internal_targets = False
        mod = MagicMock()
        sch = MagicMock()
        sch.include.return_value.get_all_operations.return_value = _ops(n)
        mod.openapi.from_dict.return_value = sch
        cred = MagicMock()
        cred.scheme = "bearer"
        cred.bearer_declared_alg.return_value = "RS256"
        cred._secret_buf = b"a.b.c"
        cred.as_headers.return_value = {}
        cred.query_param.return_value = None
        cred.redact.side_effect = lambda t: t
        with patch.object(rf, "SCHEMATHESIS_AVAILABLE", True), \
             patch.object(rf, "_SchemaOk", _FakeOk), \
             patch.object(rf, "schemathesis", mod, create=True), \
             patch.object(rf, "validate_external_url", return_value=_scope()), \
             patch.object(rf, "_probe_tls_downgrade", return_value=None), \
             patch.object(rf, "_probe_cipher_weak", return_value=None), \
             patch.object(rf, "_fetch_jwks_public_key_pem", return_value=b"PEM"):
            rows = rf.run_fuzz_scan(
                spec_dict={"openapi": "3.0.0"}, base_url="https://api.example.com",
                cfg=cfg, budget=50, prompt_fn=lambda _: "CONFIRM", is_tty=True,
                _session=session, run_alg_confusion=True, cred_ctx=cred,
            )
    return rows


def test_alg_confusion_one_row_per_run_and_request_count_unchanged():
    # A-11: the control (a tampered-signature token) is refused, the forged one accepted.
    session = _alg_session(forged_status=200, control_status=401)
    rows = _run_alg(session, n=3)
    alg = _by(rows, "alg_confusion")
    assert len(alg) == 1
    assert alg[0].severity == "CRITICAL"
    assert alg[0].tls_enum_notes == "rest_fuzz_observed:control=401;forged=200"
    forged_calls = [a for a in _auth_calls(session) if a == f"Bearer {FORGED}"]
    # A-02: still one forged request per dispatched operation (3), only the row dedupes.
    assert len(forged_calls) == 3


def test_alg_confusion_public_endpoint_answering_2xx_to_everything_yields_no_critical():
    """CR-01: an endpoint that ignores Authorization accepts the control too."""
    session = _alg_session(forged_status=200, control_status=200)
    rows = _run_alg(session, n=3)
    assert _by(rows, "alg_confusion") == []
    assert [r for r in rows if r.severity == "CRITICAL"] == []


@pytest.mark.parametrize("control_status", [200, 204, 302, 404, 500])
def test_alg_confusion_needs_the_control_refused_with_401_or_403(control_status):
    session = _alg_session(forged_status=200, control_status=control_status)
    assert _by(_run_alg(session, n=2), "alg_confusion") == []


def test_alg_confusion_control_403_counts():
    session = _alg_session(forged_status=204, control_status=403)
    alg = _by(_run_alg(session, n=1), "alg_confusion")
    assert [a.tls_enum_notes for a in alg] == ["rest_fuzz_observed:control=403;forged=204"]


def test_alg_confusion_control_request_failure_emits_nothing():
    session = _alg_session(forged_status=200, control_exc=OSError("reset"))
    assert _by(_run_alg(session, n=2), "alg_confusion") == []


def test_alg_confusion_forged_refused_sends_no_control():
    session = _alg_session(forged_status=401, control_status=401)
    rows = _run_alg(session, n=3)
    assert _by(rows, "alg_confusion") == []
    assert all(a == f"Bearer {FORGED}" for a in _auth_calls(session))


def test_alg_confusion_control_token_is_the_forged_token_with_a_bad_signature():
    session = _alg_session(forged_status=200, control_status=401)
    _run_alg(session, n=1)
    controls = [a for a in _auth_calls(session) if a != f"Bearer {FORGED}"]
    assert len(controls) == 1
    ctrl = controls[0][len("Bearer "):]
    assert ctrl.rsplit(".", 1)[0] == FORGED.rsplit(".", 1)[0]
    assert ctrl.rsplit(".", 1)[1] != FORGED.rsplit(".", 1)[1]
    # The control carries no operator credential: the cred mock's secret never appears.
    assert "a.b.c" not in controls[0]


def test_fuzz_rows_use_known_literals_and_catalogue_severity():
    rows, _ = _run("https://api.example.com", tls="TLSv1", cipher="X-NULL", n=2, run_alg=True)
    known = set(REST_FUZZ_SEVERITY) | _INFO_KINDS
    for r in rows:
        assert r.service_detail in known
        if r.service_detail in REST_FUZZ_SEVERITY:
            assert r.severity == REST_FUZZ_SEVERITY[r.service_detail]


# ---------------------------------------------------------------------------
# 271 review WR-01: HSTS is judged on 2xx/3xx https responses only
# ---------------------------------------------------------------------------

_STS = {"Strict-Transport-Security": "max-age=31536000"}


def _seq_session(*resps):
    s = MagicMock()
    s.request.side_effect = list(resps)
    return s


def test_hsts_nginx_first_404_without_header_then_200_with_it_emits_nothing():
    """nginx add_header without ``always`` sends HSTS on 2xx/3xx only."""
    session = _seq_session(_resp({}, status=404), _resp(_STS, status=200), _resp(_STS, status=200))
    rows, _ = _run("https://api.example.com", n=3, session=session)
    assert _by(rows, "hsts_missing") == []


def test_hsts_lowercase_header_on_a_later_200_counts():
    session = _seq_session(_resp({}, status=422),
                           _resp({"strict-transport-security": "max-age=1"}, status=200))
    rows, _ = _run("https://api.example.com", n=2, session=session)
    assert _by(rows, "hsts_missing") == []


def test_hsts_missing_when_no_success_response_carries_it():
    session = _seq_session(_resp({}, status=404), _resp({}, status=200), _resp({}, status=301))
    rows, _ = _run("https://api.example.com", n=3, session=session)
    hsts = _by(rows, "hsts_missing")
    assert len(hsts) == 1
    assert hsts[0].tls_enum_notes == "rest_fuzz_observed:https"


def test_hsts_not_judged_when_every_response_is_an_error():
    session = _seq_session(_resp({}, status=400), _resp({}, status=404), _resp({}, status=500))
    rows, _ = _run("https://api.example.com", n=3, session=session)
    assert _by(rows, "hsts_missing") == []



# ---------------------------------------------------------------------------
# 271 review IN-08: one response with non-mapping headers does not end the run
# ---------------------------------------------------------------------------

def test_non_mapping_headers_on_one_response_do_not_end_the_run():
    session = _seq_session(_resp(42, status=200), _resp({}, status=200), _resp({}, status=200))
    rows, session = _run("https://api.example.com", n=3, session=session)
    assert session.request.call_count == 3
    assert len(_by(rows, "hsts_missing")) == 1


# ---------------------------------------------------------------------------
# 271 review IN-02: the downgrade probe never reports a modern version
# ---------------------------------------------------------------------------

class _FakeTLSSock:
    def __init__(self, ver):
        self._ver = ver

    def version(self):
        return self._ver

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _fake_ctx_factory(ver):
    class _Ctx:
        def __init__(self, *_a, **_k):
            self.minimum_version = None
            self.maximum_version = None
            self.check_hostname = True
            self.verify_mode = None

        def set_ciphers(self, _s):
            return None

        def wrap_socket(self, _sock, server_hostname=None):
            return _FakeTLSSock(ver)

    return _Ctx


@pytest.mark.parametrize("ver,expected", [
    ("TLSv1.2", None), ("TLSv1.3", None), (None, None), ("", None),
    ("TLSv1", "TLSv1"), ("TLSv1.1", "TLSv1.1"),
])
def test_tls_downgrade_returns_only_a_legacy_version(ver, expected):
    """If OpenSSL ignored the min=max pin, a modern handshake is not a downgrade."""
    conn = MagicMock()
    conn.__enter__ = MagicMock(return_value=conn)
    conn.__exit__ = MagicMock(return_value=False)
    with patch.object(rf.ssl, "SSLContext", _fake_ctx_factory(ver)), \
         patch.object(rf.socket, "create_connection", return_value=conn):
        assert rf._probe_tls_downgrade("192.0.2.1", 443, server_hostname="h") == expected


# ---------------------------------------------------------------------------
# 271 review IN-03: the weak offer holds only families the classifier calls weak
# ---------------------------------------------------------------------------

def test_weak_cipher_offer_holds_only_classifier_weak_families():
    """DES and LOW were offered, but is_weak_cipher_classification never calls a
    single-DES suite weak, so negotiating one could only ever return None."""
    families = [t for t in rf._WEAK_CIPHER_OFFER.split(":") if t and not t.startswith("@")]
    assert families
    assert [t for t in families if not is_weak_cipher_classification(t)] == []
    assert "@SECLEVEL=0" in rf._WEAK_CIPHER_OFFER
