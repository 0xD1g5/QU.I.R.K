"""Tests for quirk.scanner.sslyze_compat (Phase 246 / TLSENG-01)."""
from __future__ import annotations

import enum
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from quirk.scanner import sslyze_compat as sc


class _Enum6(enum.Enum):
    ELLIPTIC_CURVES = "ec"
    CERTIFICATE_INFO = "ci"


class _Enum7(enum.Enum):
    SUPPORTED_GROUPS = "sg"
    CERTIFICATE_INFO = "ci"


def _r6(*names):
    return SimpleNamespace(supported_curves=[SimpleNamespace(name=n) for n in names])


def _r7(ec=None, ff=None, pq=None):
    return SimpleNamespace(
        supported_elliptic_curve_groups=ec,
        supported_finite_field_dh_groups=ff,
        supported_post_quantum_groups=pq,
    )


def test_groups_scan_command_7x():
    assert sc.groups_scan_command(_Enum7) == (_Enum7.SUPPORTED_GROUPS, "supported_groups")


def test_groups_scan_command_6x():
    assert sc.groups_scan_command(_Enum6) == (_Enum6.ELLIPTIC_CURVES, "elliptic_curves")


def test_groups_scan_command_magicmock_spec_6x():
    cmd, attr = sc.groups_scan_command(MagicMock(spec=_Enum6))
    assert attr == "elliptic_curves"


def test_extract_6x():
    classical, groups = sc.extract_groups(
        _r6("secp384r1", "X25519", "secp256r1"), "elliptic_curves")
    assert classical == ["X25519", "secp256r1", "secp384r1"]
    assert groups == classical


def test_extract_6x_lowercase_normalises():
    classical, _ = sc.extract_groups(_r6("x25519"), "elliptic_curves")
    assert classical == ["X25519"]


def test_extract_7x_matches_6x_and_records_pq():
    r7 = _r7(
        ec=["secp256r1", "secp384r1", "x25519", "brainpoolP256r1tls13", "curveSM2"],
        ff=[], pq=["X25519MLKEM768"])
    classical, groups = sc.extract_groups(r7, "supported_groups")
    six, _ = sc.extract_groups(
        _r6("X25519", "brainpoolP256r1", "secp256r1", "secp384r1"), "elliptic_curves")
    assert classical == six
    assert "curveSM2" not in classical
    for raw in ("X25519MLKEM768", "curveSM2", "x25519", "brainpoolP256r1tls13"):
        assert raw in groups


def test_extract_none_lists():
    assert sc.extract_groups(SimpleNamespace(supported_curves=None), "elliptic_curves") == ([], [])
    assert sc.extract_groups(_r7(ec=None, ff=None, pq=None), "supported_groups") == ([], [])


@pytest.mark.parametrize("exc", [AttributeError(), TypeError(), ImportError(), NameError()])
def test_classify_api_error(exc):
    assert sc.classify_sslyze_exception(exc) == "api_error"


@pytest.mark.parametrize("exc", [OSError(), ConnectionError(), ValueError(), RuntimeError()])
def test_classify_error(exc):
    assert sc.classify_sslyze_exception(exc) == "error"


def test_outcome_defaults_assignable():
    o = sc.SslyzeOutcome()
    assert o.reason is None and o.exc_type is None
    o.reason = sc.FALLBACK_API_ERROR
    o.exc_type = "TypeError"
    assert o.reason == "api_error"


def test_real_library_scan_command_attr_is_a_result_field():
    pytest.importorskip("sslyze")
    from sslyze import ScanCommand
    from sslyze.scanner.models import AllScanCommandsAttempts

    cmd, attr = sc.groups_scan_command(ScanCommand)
    assert cmd in ScanCommand
    assert attr in AllScanCommandsAttempts.__dataclass_fields__


def test_import_does_not_pull_in_sslyze():
    from tests.cli_helpers import run_fork_safe

    code = (
        "import sys; sys.modules['sslyze'] = None; "
        "import quirk.scanner.sslyze_compat; "
        "print('sslyze' in sys.modules and sys.modules['sslyze'] is not None)"
    )
    proc = run_fork_safe([sys.executable, "-c", code])
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "False"
