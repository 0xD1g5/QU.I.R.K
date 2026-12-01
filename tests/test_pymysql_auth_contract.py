"""Phase 241 CONN-04 (D-10a): contract test against PyMySQL's private ``_auth`` API.

PyMySQL 1.2.1 (PR #1271) added a loop that dereferences the auth packet, and
1.2.1-1.2.3 left ``caching_sha2_password_auth`` without a ``return`` after the
RSA full-auth roundtrip (fixed in 1.2.4, 2026-11-09, PR #1275).  The caller then
used ``None`` and crashed with
``AttributeError: 'NoneType' object has no attribute 'is_auth_switch_request'``,
which QUIRK reported as an unreachable server.  This test fails on any driver that
does not return the final packet; the ``[db]`` extra floor pins the fixed release.
"""
from __future__ import annotations

import importlib.metadata
import pathlib

import pytest

pytest.importorskip("pymysql")

from pymysql import _auth  # noqa: E402
from pymysql.protocol import MysqlPacket  # noqa: E402


class _FakeConn:
    def __init__(self, pem: bytes) -> None:
        self.password = b"pw"
        self.salt = b"x" * 20
        self._secure = False
        self.server_public_key = pem


def _rsa_pem() -> bytes:
    rsa = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.rsa")
    from cryptography.hazmat.primitives import serialization

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )


def test_caching_sha2_full_auth_returns_final_packet(monkeypatch):
    final = MysqlPacket(b"\x00\x00\x00\x02\x00\x00\x00", "utf8")
    monkeypatch.setattr(_auth, "_roundtrip", lambda conn, data: final)
    result = _auth.caching_sha2_password_auth(
        _FakeConn(_rsa_pem()), MysqlPacket(b"\x01\x04", "utf8")
    )
    assert result is final


def test_installed_pymysql_is_at_least_1_2_4():
    # Never pymysql.__version__ (it reads the MySQLdb-compat "2.2.8").
    raw = importlib.metadata.version("PyMySQL")
    parts = []
    for piece in raw.split(".")[:3]:
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    assert tuple(parts) >= (1, 2, 4), raw


def test_pyproject_db_extra_floor():
    text = (pathlib.Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(
        encoding="utf-8"
    )
    assert '"PyMySQL>=1.2.4"' in text
    assert '"PyMySQL>=1.1.0"' not in text
