"""Phase 256-03 (A-01 / A-04): one Kerberos etype predicate, AES never weak."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

import pytest

from quirk.intelligence.evidence import build_evidence_summary
from quirk.scanner.kerberos_scanner import KERBEROS_ETYPE_MAP
from quirk.util.weak_crypto import kerberos_weak_etype

_REF = datetime(2026, 12, 1, tzinfo=timezone.utc)


@dataclass
class _Ep:
    host: str
    port: int
    protocol: str
    service_detail: Optional[str] = None
    cert_pubkey_alg: Optional[str] = None
    cert_pubkey_size: Optional[int] = None
    scanned_at: Optional[object] = None
    scan_error: Optional[str] = None
    tls_blocker_reason: Optional[str] = None
    cert_not_after: Optional[object] = None
    cert_subject: Optional[str] = None
    cert_issuer: Optional[str] = None


@pytest.mark.parametrize("token,expected", [
    ("etype:23:rc4-hmac:HIGH", ("23", "rc4-hmac", "HIGH")),
    ("etype:1:des-cbc-crc:CRITICAL", ("1", "des-cbc-crc", "CRITICAL")),
    ("etype:3:des-cbc-md5:CRITICAL", ("3", "des-cbc-md5", "CRITICAL")),
    ("etype:23:rc4-hmac:MEDIUM", ("23", "rc4-hmac", "HIGH")),
    ("etype:2:des-cbc-md4:HIGH", ("2", "des-cbc-md4", "CRITICAL")),
    ("etype:17:aes128-cts-hmac-sha1-96:HIGH", None),
    ("etype:18:aes256-cts-hmac-sha1-96:SAFE", None),
    ("etype:19:aes128-cts-hmac-sha256-128:MEDIUM", None),
    ("etype:20:aes256-cts-hmac-sha384-192:SAFE", None),
    ("", None),
    ("etype:", None),
    ("garbage", None),
    ("etype:24:unknown-etype-24:MEDIUM", None),
    (None, None),
])
def test_predicate(token, expected):
    assert kerberos_weak_etype(token) == expected


def _count(*tokens):
    eps = [
        _Ep(host="dc", port=88, protocol="KERBEROS", service_detail=t)
        for t in tokens
    ]
    ev = build_evidence_summary(eps, [], reference_utc=_REF)
    return ev["identity_weak_etype_count"]


def test_evidence_counter_rederives_stored_tokens():
    aes = "etype:17:aes128-cts-hmac-sha1-96:HIGH"
    rc4 = "etype:23:rc4-hmac:HIGH"
    des = "etype:1:des-cbc-crc:CRITICAL"
    assert _count(aes) == 0
    assert _count(rc4) == 1
    assert _count(des) == 1
    assert _count(aes, rc4) == 1


def test_scanner_map_aes128_safe():
    assert KERBEROS_ETYPE_MAP[17] == ("aes128-cts-hmac-sha1-96", "SAFE")
    assert len(KERBEROS_ETYPE_MAP) == 7
