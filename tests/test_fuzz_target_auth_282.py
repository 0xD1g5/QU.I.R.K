"""The chaos-lab fuzz-target checks bearer tokens (Phase 282 ORACLE-06, D-09).

``/probe`` must return 401 for every token except two kinds: an RS256 token signed by
its own key (from ``GET /token``) and the deliberate flaw, an HS256 token whose HMAC
secret is the public-key PEM. Without a rejected control request the alg_confusion
probe has nothing to compare the forged request with.

No Docker: the app is loaded by path and driven with fastapi's TestClient.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import importlib.util
import json
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from quirk.scanner import rest_fuzzer as rf  # noqa: E402

_MAIN = (
    Path(__file__).resolve().parent.parent
    / "quantum-chaos-enterprise-lab"
    / "fuzz-target"
    / "main.py"
)


@pytest.fixture(scope="module")
def app_module():
    spec = importlib.util.spec_from_file_location("fuzz_target_main_282", _MAIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def client(app_module):
    return TestClient(app_module.app)


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _jwt(header: dict, payload: dict, sign) -> str:
    h = _b64(json.dumps(header, separators=(",", ":")).encode())
    p = _b64(json.dumps(payload, separators=(",", ":")).encode())
    return f"{h}.{p}.{_b64(sign(f'{h}.{p}'.encode()))}"


def _rs256(key, payload=None) -> str:
    return _jwt(
        {"alg": "RS256", "typ": "JWT"},
        payload or {"sub": "lab"},
        lambda m: key.sign(m, padding.PKCS1v15(), hashes.SHA256()),
    )


def _get(client, token: str | None):
    headers = {} if token is None else {"Authorization": f"Bearer {token}"}
    return client.get("/probe", headers=headers)


def _issued_token(client) -> str:
    resp = client.get("/token")
    assert resp.status_code == 200, f"GET /token returned {resp.status_code}"
    return resp.json()["token"]


# --- reject matrix (six cases) ----------------------------------------------------


def test_no_authorization_header_is_401(client):
    assert client.get("/probe").status_code == 401


def test_garbage_bearer_is_401(client):
    assert _get(client, "not-a-token").status_code == 401


def test_rs256_signed_by_another_key_is_401(client):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert _get(client, _rs256(other)).status_code == 401


def test_hs256_with_a_wrong_secret_is_401(client):
    tok = _jwt(
        {"alg": "HS256", "typ": "JWT"},
        {"sub": "lab"},
        lambda m: hmac.new(b"wrong", m, hashlib.sha256).digest(),
    )
    assert _get(client, tok).status_code == 401


def test_alg_none_is_401(client):
    h = _b64(b'{"alg":"none","typ":"JWT"}')
    p = _b64(b'{"sub":"lab"}')
    assert _get(client, f"{h}.{p}.").status_code == 401


def test_rs256_with_a_flipped_payload_byte_is_401(client):
    good = _issued_token(client)
    h, p, s = good.split(".")
    raw = bytearray(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))
    raw[-2] ^= 0x01
    assert _get(client, f"{h}.{_b64(bytes(raw))}.{s}").status_code == 401


# --- accept matrix (two cases) ----------------------------------------------------


def test_the_issued_rs256_token_is_accepted(client):
    assert _get(client, _issued_token(client)).status_code == 200


def test_hs256_keyed_with_the_public_key_pem_is_accepted(client):
    """The deliberate flaw. The forged token is built by the scanner's own helper, and the
    PEM comes from the scanner's own JWKS reader, so the test fails if the encodings drift
    (quirk/scanner/rest_fuzzer.py: _fetch_jwks_public_key_pem, _forge_hs256_token)."""

    class _Session:
        def mount(self, *_a, **_k):
            return None

        def request(self, method, url, **_k):
            assert url.endswith("/.well-known/jwks.json"), url
            return client.request(method, "/.well-known/jwks.json")

    pem = rf._fetch_jwks_public_key_pem("http://127.0.0.1:20100", _Session(), allow_internal=True)
    assert pem, "the scanner could not read the fuzz-target JWKS"
    forged = rf._forge_hs256_token(_issued_token(client), pem)
    assert forged, "the scanner could not forge from the issued token"
    assert _get(client, forged.decode()).status_code == 200


# --- the /token path stays out of the spec -----------------------------------------


def test_token_path_is_not_in_either_spec(client, app_module):
    assert "/token" not in app_module._OPENAPI_SPEC["paths"]
    assert "/token" not in client.get("/openapi.json").json()["paths"]


def test_spec_probe_documents_200_and_401(app_module):
    responses = app_module._OPENAPI_SPEC["paths"]["/probe"]["get"]["responses"]
    assert {"200", "401"} <= set(responses)
    text = json.dumps(app_module._OPENAPI_SPEC).lower()
    assert "accepts any bearer" not in text
    assert "always returns 200" not in text


def test_no_response_sets_hsts(client):
    for path in ("/probe", "/token", "/openapi.json", "/.well-known/jwks.json"):
        assert "strict-transport-security" not in {
            k.lower() for k in client.get(path).headers
        }, path
