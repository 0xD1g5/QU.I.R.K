"""Phase 246 TLSENG-02 (D-12, D-19): an sslyze failure is never silent.

Every TLS endpoint produced by the built-in fallback carries the reason in
``sslyze_fallback``; a programming error warns once per scan. The marker never
enters ``tls_capabilities_json``.
"""
from __future__ import annotations

import importlib
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from quirk.models import CryptoEndpoint
from tests.test_sslyze_integration import (
    TestSslyzeAvailableSuccess as _SuccessHelper,
    _make_sslyze_mock_modules,
)


def _cfg():
    scan = SimpleNamespace(
        timeouts=SimpleNamespace(tls_seconds=5),
        tls_concurrency=2,
        concurrency=2,
        include_sni=True,
        tls_enum_mode="fast",
    )
    return SimpleNamespace(scan=scan)


def _fake_fallback(host, port, *a, **k):
    return CryptoEndpoint(host=host, port=port, protocol="TLS")


@pytest.fixture
def tls_env():
    sslyze_mod, attempt_enum, server_enum = _make_sslyze_mock_modules()
    with patch.dict(sys.modules, {"sslyze": sslyze_mod}):
        import quirk.scanner.tls_scanner as tls_mod

        importlib.reload(tls_mod)
        tls_mod.SSLYZE_AVAILABLE = True
        with patch.object(tls_mod, "_scan_one_fallback", side_effect=_fake_fallback):
            yield tls_mod, sslyze_mod, attempt_enum, server_enum
    import quirk.scanner.tls_scanner as tls_mod2

    importlib.reload(tls_mod2)


def _scanner_raising(sslyze_mod, exc):
    inst = MagicMock()
    inst.queue_scans.side_effect = exc
    sslyze_mod.Scanner.return_value = inst


TARGETS = [("a.example", 443), ("b.example", 443)]


class TestTlsScanner:
    def test_api_error_marks_and_warns_once(self, tls_env):
        tls_mod, sslyze_mod, _, _ = tls_env
        _scanner_raising(sslyze_mod, AttributeError("ELLIPTIC_CURVES"))
        logger = MagicMock()
        eps = tls_mod.scan_tls_targets(_cfg(), TARGETS, logger)
        assert len(eps) == 2
        assert all(e.sslyze_fallback == "api_error" for e in eps)
        assert logger.warning.call_count == 1
        msg = logger.warning.call_args[0][0]
        assert "2" in msg and "TLS" in msg and "AttributeError" in msg
        assert "a.example" not in msg and "ELLIPTIC_CURVES" not in msg
        for e in eps:
            blob = e.tls_capabilities_json or ""
            assert "fallback" not in blob and "api_error" not in blob

    def test_other_error_marks_without_warning(self, tls_env):
        tls_mod, sslyze_mod, _, _ = tls_env
        _scanner_raising(sslyze_mod, OSError("boom"))
        logger = MagicMock()
        eps = tls_mod.scan_tls_targets(_cfg(), TARGETS, logger)
        assert all(e.sslyze_fallback == "error" for e in eps)
        logger.warning.assert_not_called()

    def test_no_connectivity(self, tls_env):
        tls_mod, sslyze_mod, _, server_enum = tls_env
        res = MagicMock()
        res.scan_status = server_enum.ERROR_NO_CONNECTIVITY
        inst = MagicMock()
        inst.get_results.return_value = [res]
        sslyze_mod.Scanner.return_value = inst
        logger = MagicMock()
        eps = tls_mod.scan_tls_targets(_cfg(), TARGETS, logger)
        assert all(e.sslyze_fallback == "no_connectivity" for e in eps)
        logger.warning.assert_not_called()

    def test_empty_results_is_error(self, tls_env):
        tls_mod, sslyze_mod, _, _ = tls_env
        inst = MagicMock()
        inst.get_results.return_value = []
        sslyze_mod.Scanner.return_value = inst
        eps = tls_mod.scan_tls_targets(_cfg(), TARGETS[:1], MagicMock())
        assert eps[0].sslyze_fallback == "error"

    def test_unavailable(self, tls_env):
        tls_mod, _, _, _ = tls_env
        tls_mod.SSLYZE_AVAILABLE = False
        logger = MagicMock()
        eps = tls_mod.scan_tls_targets(_cfg(), TARGETS, logger)
        assert all(e.sslyze_fallback == "unavailable" for e in eps)
        logger.warning.assert_not_called()

    def test_success_row_is_null(self, tls_env):
        tls_mod, sslyze_mod, attempt_enum, server_enum = tls_env
        sr = _SuccessHelper()._make_completed_server_result(
            sslyze_mod, attempt_enum, server_enum
        )
        inst = MagicMock()
        inst.get_results.return_value = [sr]
        sslyze_mod.Scanner.return_value = inst
        logger = MagicMock()
        eps = tls_mod.scan_tls_targets(_cfg(), TARGETS[:1], logger)
        assert eps[0].tls_enum_mode == "sslyze"
        assert eps[0].sslyze_fallback is None
        logger.warning.assert_not_called()

    def test_merge_path_is_null(self, tls_env):
        tls_mod, _, _, _ = tls_env
        half = CryptoEndpoint(host="h", port=443, protocol="TLS")
        with patch.object(tls_mod, "_scan_one_sslyze", return_value=half):
            ep = tls_mod.scan_one("h", 443, 5, True, None)
        assert ep.sslyze_fallback is None

    def test_logger_none_never_raises(self, tls_env):
        tls_mod, sslyze_mod, _, _ = tls_env
        _scanner_raising(sslyze_mod, TypeError("x"))
        eps = tls_mod.scan_tls_targets(_cfg(), TARGETS, None)
        assert all(e.sslyze_fallback == "api_error" for e in eps)
