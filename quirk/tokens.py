"""Bearer-token minting that is safe to paste after a CLI flag.

`secrets.token_urlsafe` draws from the base64url alphabet (A-Z a-z 0-9 - _),
so about 1 token in 64 starts with "-". The documented way to hand a token to
the sensor is `quirk sensor enroll ... --api-token <token>`, and argparse reads
a "-"-led value as a new option, failing with "argument --api-token: expected
one argument". That is what made Windows Sensor E2E fail about once in 64 runs
(todo 260929, first misread as an empty token on branch dispatches).

Redrawing a dash-led token costs log2(64/63) ~= 0.02 bits of 256, so every
minted token can be passed as a separate argument. Tokens minted before this
module existed can still start with "-"; pass those as `--api-token=<token>`.

`push_tag` is the per-sensor push value: computed over the compressed push
body with a secret derived from the SHA-256 hex of the sensor's enrollment
token, so the sensor (raw token) and the console (stored token hash) compute
the same value.
"""
from __future__ import annotations

import hashlib
import hmac as _hmac
import secrets

TOKEN_BYTES = 32

# Wire names of the per-sensor push value (HTTP header, .qpush header field).
PUSH_TAG_HEADER = "X-Sensor-Push-V2"
PUSH_TAG_FIELD = "qpush-v2"
PUSH_TAG_PREFIX = "qpush-v2="
_PUSH_TAG_LABEL = b"quirk-qpush-v2"


def mint_token() -> str:
    """Return a fresh URL-safe bearer token that never starts with "-"."""
    while True:
        token = secrets.token_urlsafe(TOKEN_BYTES)
        if not token.startswith("-"):
            return token


def token_hash(raw_token: str) -> str:
    """SHA-256 hex of a raw token, as stored in ``sensor_tokens.token_hash``."""
    return hashlib.sha256(raw_token.encode()).hexdigest()


def push_tag(stored_hash: str, body: bytes) -> str:
    """Return the push value for ``body`` from a stored token hash.

    Raises ValueError when ``stored_hash`` is not hex.
    """
    secret = _hmac.new(bytes.fromhex(stored_hash), _PUSH_TAG_LABEL, hashlib.sha256).digest()
    return PUSH_TAG_PREFIX + _hmac.new(secret, body, hashlib.sha256).hexdigest()


def push_tag_matches(stored_hash: str, body: bytes, value: object) -> bool:
    """True when ``value`` is the push value for ``body`` (constant-time compare)."""
    if not isinstance(value, str):
        return False
    try:
        expected = push_tag(stored_hash, body)
    except (TypeError, ValueError):
        return False
    return secrets.compare_digest(expected.encode(), value.encode("utf-8", "replace"))
