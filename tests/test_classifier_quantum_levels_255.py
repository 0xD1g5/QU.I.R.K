"""Phase 255 CLASS-01 / CLASS-03: classifier quantum levels (255-01).

Pins four things about ``quirk.cbom.classifier``:

* D-01/D-02: every DNSSEC public-key row is NIST level 0 (Shor-breakable).
  The RFC 8624 "recommended" status of algorithms 13/14 is an operational
  rating, not a post-quantum one.
* D-05: every classical asymmetric row in ``_ALGORITHM_TABLE`` is level 0.
  The row set is derived from the live table at run time, never hand-listed,
  so a future row added at level 1+ fails here.
* D-03 / A-15 / A-16: sized classical key names such as ``ECDSA-256`` (the
  shape the CBOM builder registers for TLS certificate keys) resolve to the
  family primitive at level 0 with an SP 800-57 classical level.
* A-03: every PQC certificate signature name the TLS leaf helper can emit has
  a row, plus ``md2``.
"""
from __future__ import annotations

import re

import pytest
from cyclonedx.model.crypto import CryptoPrimitive

from quirk.cbom.classifier import (
    _ALGORITHM_TABLE,
    classify_algorithm,
    quantum_safety_label,
)
from quirk.scanner.dnssec_scanner import DNSSEC_ALG_MAP

SIG = CryptoPrimitive.SIGNATURE
PKE = CryptoPrimitive.PKE
UNKNOWN_ROW = (CryptoPrimitive.UNKNOWN, None, None)

_ASYMMETRIC = {
    CryptoPrimitive.SIGNATURE,
    CryptoPrimitive.PKE,
    CryptoPrimitive.KEY_AGREE,
    CryptoPrimitive.KEM,
}

# Names that denote a post-quantum (or hybrid PQC) algorithm. Anything
# asymmetric that does not match is classical, hence Shor-breakable.
_PQC_NAME = re.compile(
    r"ml-?kem|ml-?dsa|slh-?dsa|sntrup|kyber|dilithium|falcon|fn-?dsa|"
    r"sphincs|frodo|hqc|bike|mceliece|xmss|lms"
)


def _dnssec_rows() -> dict[str, tuple]:
    rows = {}
    for name, _severity in DNSSEC_ALG_MAP.values():
        key = name.lower()
        row = _ALGORITHM_TABLE.get(key)
        if row is not None and row[0] in (SIG, PKE):
            rows[key] = row
    return rows


def _classical_asymmetric_rows() -> dict[str, tuple]:
    return {
        key: row
        for key, row in _ALGORITHM_TABLE.items()
        if row[0] in _ASYMMETRIC and not _PQC_NAME.search(key)
    }


# ---------------------------------------------------------------------------
# D-01 / D-02: DNSSEC
# ---------------------------------------------------------------------------


def test_dnssec_public_key_rows_are_level_0():
    rows = _dnssec_rows()
    assert len(rows) >= 9, f"DNSSEC row set unexpectedly small: {sorted(rows)}"
    bad = {k: r[1] for k, r in rows.items() if r[1] != 0}
    assert not bad, f"DNSSEC public-key rows not at NIST level 0: {bad}"


def test_dnssec_alg_13_14_exact():
    assert classify_algorithm("ECDSAP256SHA256") == (SIG, 0, 128)
    assert classify_algorithm("ECDSAP384SHA384") == (SIG, 0, 192)
    for name in ("ECDSAP256SHA256", "ECDSAP384SHA384"):
        level = classify_algorithm(name)[1]
        assert quantum_safety_label(level) == "quantum-vulnerable", name


# ---------------------------------------------------------------------------
# D-05: table-derived classical asymmetric gate
# ---------------------------------------------------------------------------


def test_every_classical_asymmetric_row_is_level_0():
    rows = _classical_asymmetric_rows()
    assert len(rows) >= 20, f"too few classical asymmetric rows checked: {len(rows)}"
    bad = [
        f"{key}: level {row[1]!r} ({quantum_safety_label(row[1])})"
        for key, row in sorted(rows.items())
        if row[1] != 0
    ]
    assert not bad, "classical asymmetric rows not at NIST level 0:\n" + "\n".join(bad)


def test_pqc_rows_are_level_1_or_more():
    rows = {
        key: row
        for key, row in _ALGORITHM_TABLE.items()
        if _PQC_NAME.search(key) and row[0] in (SIG, CryptoPrimitive.KEM)
    }
    assert rows, "PQC regex matched no SIGNATURE/KEM rows"
    bad = {k: r[1] for k, r in rows.items() if r[1] is None or r[1] < 1}
    assert not bad, f"rows matching the PQC name regex below level 1: {bad}"


# ---------------------------------------------------------------------------
# D-03 / A-15 / A-16: sized classical key names
# ---------------------------------------------------------------------------

_SIZED_CASES = [
    ("ECDSA-256", (SIG, 0, 128)),
    ("ECDSA-384", (SIG, 0, 192)),
    ("ECDSA-521", (SIG, 0, 256)),
    ("EC-256", (SIG, 0, 128)),
    ("Ed25519-256", (SIG, 0, 128)),
    ("Ed448-456", (SIG, 0, 224)),
    ("DSA-2048", (SIG, 0, 112)),
    ("RSA-7680", (PKE, 0, 192)),
    ("RSA-15360", (PKE, 0, 256)),
    ("RSA-8192", (PKE, 0, 192)),
    ("RSA-1536", (PKE, 0, 80)),
    ("RSA-512", (PKE, 0, None)),
    ("ECDSA-160", (SIG, 0, None)),
    ("ECDSA-192", (SIG, 0, 96)),
    ("ECDSA-224", (SIG, 0, 112)),
    ("rsa-1024", (PKE, 0, 80)),
    ("rsa-2048", (PKE, 0, 112)),
]


@pytest.mark.parametrize("name,expected", _SIZED_CASES)
def test_sized_classical_names(name, expected):
    assert classify_algorithm(name) == expected


def test_sized_rsa_classical_level_is_monotonic():
    sizes = sorted(set(range(512, 16385, 256)) | {1024, 1536, 2048, 3072, 4096, 7680, 15360})
    previous = -1
    previous_size = None
    for size in sizes:
        row = classify_algorithm(f"RSA-{size}")
        assert row[0] == PKE and row[1] == 0, (size, row)
        level = -1 if row[2] is None else row[2]
        assert level >= previous, (
            f"RSA classical level decreased from RSA-{previous_size} ({previous}) "
            f"to RSA-{size} ({level})"
        )
        previous, previous_size = level, size


@pytest.mark.parametrize("name,expected", [
    ("DSA-512", (SIG, 0, None)),
    ("DSA-1024", (SIG, 0, 80)),
    ("DSA-2048", (SIG, 0, 112)),
    ("DSA-3072", (SIG, 0, 128)),
])
def test_sized_dsa_classical_level_follows_sp800_57(name, expected):
    """Code review IN-01: SP 800-57 Part 1 Table 2 rates finite-field DSA
    like RSA (L=1024 -> 80, 2048 -> 112, 3072 -> 128)."""
    assert classify_algorithm(name) == expected


def test_sized_dsa_classical_level_is_monotonic():
    previous = -1
    for size in range(512, 16385, 256):
        row = classify_algorithm(f"DSA-{size}")
        assert row[0] == SIG and row[1] == 0, (size, row)
        level = -1 if row[2] is None else row[2]
        assert level >= previous, (size, level, previous)
        previous = level


_SIZED_KEY = re.compile(r"^(rsa|ecdsa|ec|ed25519|ed448|dsa)-(\d+)$")


def test_sized_fallback_never_overrides_explicit_rows():
    explicit = {k: r for k, r in _ALGORITHM_TABLE.items() if _SIZED_KEY.match(k)}
    assert explicit, "no explicit sized family rows in the table"
    for key, row in explicit.items():
        assert classify_algorithm(key) == row, key
        assert classify_algorithm(key.upper()) == row, key
    assert classify_algorithm("rsa-1024") == (PKE, 0, 80)


@pytest.mark.parametrize("name", ["foo-256", "rsa-", "rsa-abc", "aes-256x"])
def test_non_family_sized_names_stay_unknown(name):
    assert classify_algorithm(name) == UNKNOWN_ROW


# ---------------------------------------------------------------------------
# A-03: PQC certificate signature names the TLS leaf helper can emit
# ---------------------------------------------------------------------------

_SLH_LEVELS = {"128": (SIG, 1, 128), "192": (SIG, 3, 192), "256": (SIG, 5, 256)}
_PQC_CASES: list[tuple[str, tuple]] = []
for _prefix in ("SLH-DSA", "HashSLH-DSA"):
    for _hash in ("SHA2", "SHAKE"):
        for _bits, _row in _SLH_LEVELS.items():
            for _variant in ("s", "f"):
                _PQC_CASES.append((f"{_prefix}-{_hash}-{_bits}{_variant}", _row))
for _set in ("44", "65", "87"):
    _PQC_CASES.append((f"ML-DSA-{_set}", _ALGORITHM_TABLE[f"ml-dsa-{_set}"]))
    _PQC_CASES.append((f"HashML-DSA-{_set}", _ALGORITHM_TABLE[f"ml-dsa-{_set}"]))
_PQC_CASES.append(("md2", (CryptoPrimitive.HASH, 0, 64)))


@pytest.mark.parametrize("name,expected", _PQC_CASES)
def test_pqc_certificate_names_classify(name, expected):
    row = classify_algorithm(name)
    assert row != UNKNOWN_ROW, name
    assert row == expected, name
