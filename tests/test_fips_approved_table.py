"""Phase 263-01 (CBOM-06, D-02..D-05): FIPS 140-3 approved-algorithm table.

The completeness checks enumerate ``_ALGORITHM_TABLE`` and the builder
``_KEX_MAP`` / ``_ENC_MAP`` / ``_AUTH_MAP`` / ``_MAC_MAP`` at run time, so a
key added to the classifier without a FIPS row turns this file red. No key
list is typed here; the only allowed ``unknown`` names are the classifier's own
fallback names, computed from ``classify_algorithm``.
"""

from __future__ import annotations

import pytest

from quirk.cbom import builder as cbom_builder
from quirk.cbom import classifier
from quirk.cbom.classifier import (
    _ALGORITHM_TABLE,
    _FALLBACK,
    _SIZED_FAMILY_RE,
    classify_algorithm,
    resolve_algorithm_key,
)
from quirk.compliance import fips_approved
from quirk.compliance.fips_approved import FIPS_APPROVED, fips_status

_MAPS = ("_KEX_MAP", "_ENC_MAP", "_AUTH_MAP", "_MAC_MAP")


def _map_values() -> set[str]:
    values: set[str] = set()
    for attr in _MAPS:
        for value in getattr(cbom_builder, attr).values():
            if value is not None:
                values.add(value)
    return values


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("RSA", "approved"),
        ("RSA-2048", "approved"),
        ("RSA-1024", "non-approved"),
        ("ECDSA-256", "approved"),
        ("ecdsa-sha2-nistp256", "approved"),
        ("ChaCha20-Poly1305", "non-approved"),
        ("X25519", "non-approved"),
        ("RSA-kex", "non-approved"),
        ("3DES", "non-approved"),
        ("X25519MLKEM768", "approved"),
        ("sntrup761x25519-sha512@openssh.com", "non-approved"),
        ("x25519-kyber-512r3-sha256-d00@openquantumsafe.org", "non-approved"),
        ("PSK", "unknown"),
        ("totally-made-up-alg", "unknown"),
        ("", "unknown"),
    ],
)
def test_fips_status_rulings(name, expected):
    assert fips_status(name) == expected


def test_fips_status_key_size_argument_applies_the_floor():
    assert fips_status("RSA", key_size=1024) == "non-approved"
    assert fips_status("RSA", key_size=2048) == "approved"
    assert fips_status("ECDSA", key_size=192) == "non-approved"
    assert fips_status("ECDSA", key_size=256) == "approved"


def test_fips_status_sized_family_uses_family_row():
    assert fips_status("RSA-8192") == "approved"
    assert fips_status("RSA-512") == "non-approved"
    assert fips_status("ECDSA-384") == "approved"


def test_fips_status_never_certified():
    for name in list(_ALGORITHM_TABLE) + ["nonsense", "RSA-9999", ""]:
        assert fips_status(name) in {"approved", "non-approved", "unknown"}


def test_every_classifier_key_resolves_to_an_explicit_row():
    unresolved = []
    for key in _ALGORITHM_TABLE:
        if fips_status(key) == "unknown" or resolve_algorithm_key(key) not in FIPS_APPROVED:
            unresolved.append(key)
    assert not unresolved, f"classifier keys with no FIPS row: {sorted(unresolved)}"


def test_every_builder_map_output_resolves_or_is_classifier_fallback():
    unresolved = []
    for value in sorted(_map_values()):
        if fips_status(value) != "unknown":
            continue
        if classify_algorithm(value) == _FALLBACK:
            continue  # computed allowed-unknown set (D-04), e.g. PSK
        unresolved.append(value)
    assert not unresolved, f"builder map outputs with no FIPS row: {unresolved}"


def test_fallback_names_read_unknown():
    for value in _map_values():
        if classify_algorithm(value) == _FALLBACK:
            assert fips_status(value) == "unknown", value


def test_every_row_has_valid_shape():
    bad = []
    for key, row in FIPS_APPROVED.items():
        if row.get("status") not in {"approved", "non-approved"}:
            bad.append((key, "status"))
        basis = row.get("basis")
        if not isinstance(basis, str) or not basis.strip():
            bad.append((key, "basis"))
        mks = row.get("min_key_size")
        if mks is not None and not (isinstance(mks, int) and not isinstance(mks, bool) and mks > 0):
            bad.append((key, "min_key_size"))
    assert not bad, f"malformed FIPS rows: {bad}"


def test_no_unreachable_rows():
    stray = sorted(set(FIPS_APPROVED) - set(_ALGORITHM_TABLE))
    assert not stray, f"FIPS rows with no classifier key: {stray}"


def test_resolve_algorithm_key_steps():
    assert resolve_algorithm_key("") is None
    assert resolve_algorithm_key("Curve25519-SHA256@libssh.org") == "curve25519-sha256"
    assert resolve_algorithm_key("aes128cbc") == "aes-128-cbc"
    assert resolve_algorithm_key("ECDSA-256") == "ecdsa-256"
    assert resolve_algorithm_key("totally-made-up-alg") is None


def test_classify_algorithm_unchanged_for_table_and_variants():
    for key, expected in _ALGORITHM_TABLE.items():
        assert classify_algorithm(key) == expected
        assert classify_algorithm(key.upper()) == expected
    sized = classify_algorithm("ECDSA-256")
    assert sized[0] == _ALGORITHM_TABLE["ecdsa"][0]
    assert sized[1] == 0
    assert classify_algorithm("aes128cbc") == _ALGORITHM_TABLE["aes-128-cbc"]
    assert classify_algorithm("curve25519-sha256@libssh.org") == _ALGORITHM_TABLE["curve25519-sha256"]
    assert classify_algorithm("unknown-x") == _FALLBACK
    assert classify_algorithm("") == _FALLBACK
    assert _SIZED_FAMILY_RE.fullmatch("rsa-8192") is not None


def test_classifier_does_not_import_fips_approved():
    # Import-cycle guard (RESEARCH recommended module shape).
    assert not hasattr(classifier, "fips_approved")
    assert "fips_approved" not in classifier.__dict__


def test_module_exposes_staleness_helpers():
    assert fips_approved.STALENESS_THRESHOLD_DAYS == 365
    assert fips_approved.FIPS_APPROVED_TABLE_META["last_verified"]


@pytest.mark.parametrize(
    "first_import",
    ["quirk.compliance.fips_approved", "quirk.cbom", "quirk.cbom.builder"],
)
def test_fips_approved_imports_cleanly_in_a_fresh_interpreter(first_import):
    """fips_approved imports quirk.cbom.classifier, whose package __init__
    imports the builder. A module-level fips_status import in the builder made
    ``import quirk.compliance.fips_approved`` fail when it was the first import
    in a fresh interpreter; every import order must work."""
    import sys

    from tests.cli_helpers import run_fork_safe

    code = (
        f"import {first_import}\n"
        "from quirk.compliance.fips_approved import fips_status\n"
        "from quirk.cbom.builder import build_cbom\n"
        "print(fips_status('RSA-1024'))\n"
    )
    result = run_fork_safe([sys.executable, "-c", code], timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "non-approved"
