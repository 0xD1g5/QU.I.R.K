"""Phase 255 code review CR-01: the sized-name fallback is bounded.

``classify_algorithm`` resolves ``<family>-<size>`` names (D-03). The size used
to be an unbounded ``\\d+`` passed to ``int()``, which raises on Python 3.11+
for more than 4300 digits. The names come from scanned hosts (ssh-audit stores
the server-advertised KEX list verbatim), so one hostile SSH server could abort
findings evaluation and the CBOM build for the whole scan.

The size is now ASCII-only, at most six digits, and the whole name must match
(no trailing newline, no non-ASCII digits).
"""
from __future__ import annotations

import json

import pytest
from cyclonedx.model.crypto import CryptoPrimitive

from quirk.cbom.builder import build_cbom
from quirk.cbom.classifier import classify_algorithm
from quirk.engine.findings_evaluator import evaluate_endpoints
from quirk.models import CryptoEndpoint

UNKNOWN_ROW = (CryptoPrimitive.UNKNOWN, None, None)
HOSTILE = "rsa-" + "9" * 5000


@pytest.mark.parametrize("name", [
    HOSTILE,
    "ecdsa-" + "1" * 4301,
    "rsa-1234567",            # seven digits: past the bound
    "RSA-2048\n",             # "$" used to match before a trailing newline
    "RSA-２０４８",  # fullwidth digits
    "rsa-٢٠٤٨",  # Arabic-Indic digits
])
def test_unbounded_or_non_ascii_size_is_unknown(name):
    assert classify_algorithm(name) == UNKNOWN_ROW


def test_six_digit_size_still_classifies():
    primitive, level, classical = classify_algorithm("RSA-100000")
    assert primitive == CryptoPrimitive.PKE
    assert level == 0
    assert classical == 256


def _hostile_ssh_row() -> CryptoEndpoint:
    return CryptoEndpoint(
        host="10.0.0.66",
        port=22,
        protocol="SSH",
        scan_error=None,
        ssh_audit_json=json.dumps({
            "kex": [{"algorithm": HOSTILE}],
            "key": [{"algorithm": "ssh-ed25519"}],
            "enc": [],
            "mac": [],
        }),
    )


class _Cfg:
    class scan:  # noqa: N801 - mirrors cfg.scan
        ports_tls: list = []


def test_hostile_kex_does_not_crash_findings_evaluation():
    findings = evaluate_endpoints(_Cfg(), [_hostile_ssh_row()])
    titles = [f.get("title") for f in findings]
    assert "SSH quantum planning advisory" in titles


def test_hostile_kex_does_not_crash_cbom_build():
    bom = build_cbom([_hostile_ssh_row()])
    assert bom is not None
