"""
Deliberately-weak FastAPI service for Phase 96 / LAB-01 fuzz-target chaos profile.

INTENTIONAL WEAKNESSES (this is a controlled lab target — never use in production):
  1. No HSTS security header on any response (HSTS probe target).
  2. /openapi.json server URL declares http:// (HTTP-only cred probe target).
  3. /probe accepts an HS256 token whose HMAC secret is the RS256 public key PEM
     (the classic alg-confusion flaw). It returns 401 for every other token that is not
     an RS256 token signed by its own key (Phase 282 D-09).
  4. /.well-known/jwks.json exposes the RS256 public key (JWKS fetch for alg-confusion).

Phase 266 D-07: the spec declares authentication (components.securitySchemes
bearerAuth + a global security requirement) alongside the http:// server, so QUIRK's
spec-level http_creds row (MEDIUM, "declared in the spec, not tested") fires. After
this change the image needs a rebuild: `docker compose build fuzz-target`.

Phase 282 D-09: /probe checks tokens, and GET /token issues a valid RS256 token. /token
is left out of the OpenAPI spec on purpose, because a listed unauthenticated operation
adds a MEDIUM "API operations without authentication" finding. A separate nginx service
(fuzz-target-tls, port 20143) puts a weak TLS front on this app (D-10).

THREAT: T-96-11 — Intentional vulnerable lab target; isolated compose profile, off by
default, documented as deliberately weak (RESEARCH A2). Never run in production.
"""

import base64
import hashlib
import hmac
import json

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

app = FastAPI(
    title="fuzz-target",
    description="Deliberately-weak REST service for QUIRK active REST fuzzer validation",
    version="1.0.0",
    # Disable FastAPI's default /openapi.json auto-generation — we serve our own
    openapi_url=None,
    docs_url=None,
    redoc_url=None,
)

# ---------------------------------------------------------------------------
# RSA key pair generated at startup — mirrors jwt/rs256/main.py
# ---------------------------------------------------------------------------
_private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_pub = _private_key.public_key().public_numbers()


def _b64url(n: int) -> str:
    length = (n.bit_length() + 7) // 8
    return base64.urlsafe_b64encode(n.to_bytes(length, "big")).rstrip(b"=").decode()


JWKS = {
    "keys": [
        {
            "kty": "RSA",
            "alg": "RS256",
            "use": "sig",
            "kid": "fuzz-target-key-1",
            "n": _b64url(_pub.n),
            "e": _b64url(_pub.e),
        }
    ]
}

# ---------------------------------------------------------------------------
# Minimal OpenAPI 3.0 spec — http:// server URL (deliberate) + /probe path
# Served manually so the http:// server entry is preserved exactly.
# ---------------------------------------------------------------------------
_OPENAPI_SPEC = {
    "openapi": "3.0.0",
    "info": {
        "title": "fuzz-target",
        "version": "1.0.0",
        "description": (
            "Deliberately-weak REST service for QUIRK active REST fuzzer validation. "
            "http:// server URL and the HS256-with-public-key flaw in /probe are intentional."
        ),
    },
    # DELIBERATE: http:// (not https://) — HTTP-only credential probe target
    "servers": [{"url": "http://localhost:20100"}],
    # Phase 266 D-07: declared authentication + the http:// server above is what
    # QUIRK's spec-level http_creds (MEDIUM) keys on.
    "components": {
        "securitySchemes": {
            "bearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"},
        },
    },
    "security": [{"bearerAuth": []}],
    "paths": {
        "/probe": {
            "get": {
                "operationId": "probe",
                "summary": "Alg-confusion probe target — checks the Bearer token",
                "parameters": [
                    {
                        "name": "Authorization",
                        "in": "header",
                        "required": False,
                        "schema": {"type": "string"},
                        "description": "Bearer token (RS256 by this service, or the deliberate HS256 flaw)",
                    }
                ],
                "responses": {
                    "200": {
                        "description": "Token accepted",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {"status": {"type": "string"}},
                                }
                            }
                        },
                    },
                    "401": {"description": "Missing or invalid token"},
                },
            }
        }
    },
}


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/openapi.json", include_in_schema=False)
def openapi_spec():
    """Minimal OpenAPI 3.0 spec with deliberate http:// server URL."""
    return JSONResponse(content=_OPENAPI_SPEC)


@app.get("/.well-known/jwks.json")
def jwks():
    """Expose RS256 public key — required for alg-confusion probe JWKS fetch."""
    return JWKS


_PUB_PEM = _private_key.public_key().public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
)


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _accepts(token: str) -> bool:
    """True for an RS256 token signed by our key, or for the deliberate flaw.

    DELIBERATE WEAKNESS: an HS256 token is accepted when its HMAC secret is the public key
    PEM (RS256 to HS256 alg confusion). PyJWT refuses a PEM as an HMAC secret, so this
    uses stdlib hmac. Every other algorithm, including none, is rejected.
    """
    try:
        head, payload, sig_b64 = token.split(".")
        alg = json.loads(_unb64(head)).get("alg")
        sig = _unb64(sig_b64)
        message = f"{head}.{payload}".encode()
        if alg == "RS256":
            _private_key.public_key().verify(sig, message, padding.PKCS1v15(), hashes.SHA256())
            return True
        if alg == "HS256":
            return hmac.compare_digest(sig, hmac.new(_PUB_PEM, message, hashlib.sha256).digest())
    except Exception:
        return False
    return False


@app.get("/token", include_in_schema=False)
def token():
    """Issue a valid RS256 token. Not in the OpenAPI spec (see the module docstring)."""
    head = _b64(b'{"alg":"RS256","typ":"JWT","kid":"fuzz-target-key-1"}')
    body = _b64(b'{"sub":"lab"}')
    message = f"{head}.{body}".encode()
    sig = _private_key.sign(message, padding.PKCS1v15(), hashes.SHA256())
    return {"token": f"{head}.{body}.{_b64(sig)}"}


@app.get("/probe")
def probe(request: Request):
    """
    Alg-confusion probe target.

    Returns 200 for an RS256 token signed by this service or for an HS256 token keyed with
    the public key PEM (the deliberate flaw), and 401 for everything else.
    """
    auth = request.headers.get("authorization", "")
    if auth[:7].lower() == "bearer " and _accepts(auth[7:].strip()):
        return {"status": "ok"}
    return JSONResponse({"detail": "invalid token"}, status_code=401)
