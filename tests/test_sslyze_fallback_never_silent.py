"""Phase 246 TLSENG-02 (D-12, D-19): an sslyze failure is never silent.

Every TLS endpoint produced by the built-in fallback carries the reason in
``sslyze_fallback``; a programming error warns once per scan. The marker never
enters ``tls_capabilities_json``.
"""
from __future__ import annotations

import importlib
from contextlib import ExitStack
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
        """sslyze not installed at all (no recorded import error): marker
        "unavailable", no warning."""
        tls_mod, _, _, _ = tls_env
        tls_mod.SSLYZE_AVAILABLE = False
        assert tls_mod._SSLYZE_IMPORT_REASON == "unavailable"
        logger = MagicMock()
        eps = tls_mod.scan_tls_targets(_cfg(), TARGETS, logger)
        assert all(e.sslyze_fallback == "unavailable" for e in eps)
        logger.warning.assert_not_called()

    def test_broken_import_warns(self, tls_env):
        """Phase 246 code review WR-02: sslyze installed but failing to import
        is api_error and warns once, naming the exception class."""
        tls_mod, _, _, _ = tls_env
        tls_mod.SSLYZE_AVAILABLE = False
        logger = MagicMock()
        with patch.object(tls_mod, "_SSLYZE_IMPORT_REASON", "api_error"), patch.object(
            tls_mod, "_SSLYZE_IMPORT_EXC_TYPE", "ImportError"
        ):
            eps = tls_mod.scan_tls_targets(_cfg(), TARGETS, logger)
        assert all(e.sslyze_fallback == "api_error" for e in eps)
        assert logger.warning.call_count == 1
        msg = logger.warning.call_args[0][0]
        assert "2" in msg and "ImportError" in msg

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

    def test_merge_path_error_is_not_an_sslyze_api_error(self, tls_env):
        """Phase 246 code review WR-03: a QUIRK-side error while merging the
        fallback into a half-populated sslyze row does not blame sslyze and
        does not run the fallback twice. Review iteration 2 WR-05: when the
        fallback call itself raised there is no full row, so the sslyze row is
        kept unmarked; the warning is once per scan, not per endpoint."""
        tls_mod, _, _, _ = tls_env
        half = CryptoEndpoint(host="h", port=443, protocol="TLS", tls_version="TLSv1.3")
        fb = MagicMock(side_effect=TypeError("merge bug"))
        logger = MagicMock()
        with patch.object(tls_mod, "_scan_one_sslyze", return_value=half), patch.object(
            tls_mod, "_scan_one_fallback", fb
        ):
            ep = tls_mod.scan_one("h", 443, 5, True, logger)
        assert ep is half
        assert ep.sslyze_fallback is None
        assert ep._sslyze_merge_exc_type == "TypeError"
        assert fb.call_count == 1
        logger.warning.assert_not_called()  # scan_tls_targets warns, once

    def test_merge_error_returns_full_fallback_row_marked_error(self, tls_env):
        """Review iteration 2 WR-05 (Phase 46 D-01): a merge that raises part
        way must not persist the half-populated sslyze row. The full fallback
        row is returned, marked sslyze_fallback="error"."""
        tls_mod, _, _, _ = tls_env
        from datetime import datetime as _dt

        class _FullFallbackRow(SimpleNamespace):
            """A complete fallback row whose cert_subject read raises, so the
            merge fails after cert_not_after was already copied over."""

            @property
            def cert_subject(self):
                raise TypeError("merge bug")

        full = _FullFallbackRow(
            cert_not_after=_dt(2030, 1, 1), cert_issuer="CN=ca",
            tls_blocker_reason=None, scan_error=None, sslyze_fallback=None,
        )
        half = CryptoEndpoint(host="h", port=443, protocol="TLS", tls_version="TLSv1.3",
                              tls_blocker_reason="MTLS_REQUIRED")
        fb = MagicMock(return_value=full)
        with patch.object(tls_mod, "_scan_one_sslyze", return_value=half), patch.object(
            tls_mod, "_scan_one_fallback", fb
        ):
            ep = tls_mod.scan_one("h", 443, 5, True, None)
        assert half.cert_not_after is not None  # the merge really was part way
        assert ep is full and ep is not half
        assert ep.sslyze_fallback == "error"
        assert ep.tls_blocker_reason == "MTLS_REQUIRED"
        assert ep._sslyze_merge_exc_type == "TypeError"
        assert fb.call_count == 1

    def test_merge_errors_warn_once_per_scan_with_count(self, tls_env):
        """Review iteration 2 WR-05: one WARNING per scan, with a count."""
        tls_mod, _, _, _ = tls_env

        def _half(host, port, *a, **k):
            return CryptoEndpoint(host=host, port=port, protocol="TLS",
                                  tls_version="TLSv1.3")

        logger = MagicMock()
        with patch.object(tls_mod, "_scan_one_sslyze", side_effect=_half), patch.object(
            tls_mod, "_scan_one_fallback", side_effect=TypeError("merge bug")
        ):
            eps = tls_mod.scan_tls_targets(_cfg(), TARGETS, logger)
        assert len(eps) == 2
        assert logger.warning.call_count == 1
        msg = logger.warning.call_args[0][0]
        assert "Internal error" in msg and "2 of 2" in msg and "TypeError" in msg
        assert "Reinstall" not in msg and "sslyze API error" not in msg

    def test_sslyze_call_error_still_api_error(self, tls_env):
        tls_mod, _, _, _ = tls_env
        with patch.object(tls_mod, "_scan_one_sslyze", side_effect=AttributeError("x")):
            ep = tls_mod.scan_one("h", 443, 5, True, None)
        assert ep.sslyze_fallback == "api_error"

    def test_logger_none_never_raises(self, tls_env):
        tls_mod, sslyze_mod, _, _ = tls_env
        _scanner_raising(sslyze_mod, TypeError("x"))
        eps = tls_mod.scan_tls_targets(_cfg(), TARGETS, None)
        assert all(e.sslyze_fallback == "api_error" for e in eps)


# ---------------------------------------------------------------------------
# Email and broker scanners (246-08, D-12 / D-20)
# ---------------------------------------------------------------------------

def _scanner_cls(exc=None, results=None):
    inst = MagicMock()
    if exc is not None:
        inst.queue_scans.side_effect = exc
    if results is not None:
        inst.get_results.return_value = results
    return MagicMock(return_value=inst)


def _email_fallback(host, port, label, *a, **k):
    return CryptoEndpoint(host=host, port=port, protocol=label)


class TestEmailScanner:
    def _run(self, cls, logger):
        import quirk.scanner.email_scanner as em

        with patch.object(em, "SslyzeScanner", cls), patch.object(
            em, "ServerNetworkLocation", MagicMock()
        ), patch.object(em, "_scan_one_fallback_email", side_effect=_email_fallback):
            return em.scan_email_targets(["h1"], 5, logger)

    def test_api_error_marks_and_warns_once(self):
        logger = MagicMock()
        eps = self._run(_scanner_cls(exc=TypeError("x")), logger)
        assert len(eps) == 7
        assert all(e.sslyze_fallback == "api_error" for e in eps)
        assert logger.warning.call_count == 1
        msg = logger.warning.call_args[0][0]
        assert "7" in msg and "TypeError" in msg and "email" in msg
        assert "h1" not in msg

    def test_payload_carries_marker(self):
        import json

        eps = self._run(_scanner_cls(exc=TypeError("x")), MagicMock())
        payload = json.loads(
            next(e.email_scan_json for e in eps if getattr(e, "email_scan_json", None))
        )
        assert len(payload["ports"]) == 7
        assert all(p["sslyze_fallback"] == "api_error" for p in payload["ports"])

    def test_unavailable_no_warning(self):
        """sslyze not installed at all: marker "unavailable", no warning."""
        import quirk.scanner.email_scanner as em

        logger = MagicMock()
        with patch.object(em, "_SSLYZE_IMPORT_REASON", "unavailable"), patch.object(
            em, "_SSLYZE_IMPORT_EXC_TYPE", None
        ):
            eps = self._run(None, logger)
        assert all(e.sslyze_fallback == "unavailable" for e in eps)
        logger.warning.assert_not_called()

    def test_broken_import_warns(self):
        """Phase 246 code review WR-02: an installed-but-unimportable sslyze
        is api_error and warns once."""
        import quirk.scanner.email_scanner as em

        logger = MagicMock()
        with patch.object(em, "_SSLYZE_IMPORT_REASON", "api_error"), patch.object(
            em, "_SSLYZE_IMPORT_EXC_TYPE", "ImportError"
        ):
            eps = self._run(None, logger)
        assert len(eps) == 7
        assert all(e.sslyze_fallback == "api_error" for e in eps)
        assert logger.warning.call_count == 1
        assert "ImportError" in logger.warning.call_args[0][0]

    def test_other_error_no_warning(self):
        logger = MagicMock()
        eps = self._run(_scanner_cls(exc=OSError("boom")), logger)
        assert all(e.sslyze_fallback == "error" for e in eps)
        logger.warning.assert_not_called()

    def test_success_is_null(self):
        import quirk.scanner.email_scanner as em

        good = CryptoEndpoint(host="h1", port=25, protocol="")
        with patch.object(em, "_scan_one_sslyze_email", return_value=good):
            ep = em.scan_one_email("h1", 25, "SMTP", None, 5, None)
        assert ep.sslyze_fallback is None


class TestBrokerScanner:
    def _api_error_env(self, exc=AttributeError("secret-detail"), listening=True):
        import quirk.scanner.broker_scanner as br

        # ServerNetworkLocation is mocked: the real one resolves DNS at construction.
        stack = ExitStack()
        stack.enter_context(patch.object(br, "SslyzeScanner", _scanner_cls(exc=exc)))
        stack.enter_context(patch.object(br, "ServerNetworkLocation", MagicMock()))
        # Phase 247 D-19: the scanner_error row needs a listening port
        stack.enter_context(patch.object(br, "_tcp_listening", return_value=listening))
        return stack, patch.object(br, "SSLYZE_AVAILABLE", True)

    def test_kafka_api_error_row(self):
        import quirk.scanner.broker_scanner as br

        p1, p2 = self._api_error_env()
        with p1, p2:
            ep = br.scan_one_kafka("h", 9093, 5, None, None)
        assert ep is not None
        assert ep.protocol == "KAFKA-TLS"
        assert ep.scan_error == "sslyze API error: AttributeError"
        assert ep.scan_error_category == "scanner_error"
        assert ep.sslyze_fallback == "api_error"
        assert "secret-detail" not in ep.scan_error

    def test_rabbitmq_api_error_row(self):
        import quirk.scanner.broker_scanner as br

        p1, p2 = self._api_error_env(TypeError("x"))
        with p1, p2:
            ep = br.scan_one_rabbitmq("h", 5671, 5, protocol_label="AMQPS/Azure-ServiceBus")
        assert ep.protocol == "AMQPS/Azure-ServiceBus"
        assert ep.scan_error == "sslyze API error: TypeError"
        assert ep.scan_error_category == "scanner_error"
        assert ep.sslyze_fallback == "api_error"

    def test_kafka_api_error_no_listener_silent(self):
        import quirk.scanner.broker_scanner as br

        p1, p2 = self._api_error_env(listening=False)
        with p1, p2:
            assert br.scan_one_kafka("h", 9093, 5, None, None) is None
            assert br.scan_one_rabbitmq("h", 5671, 5) is None

    def test_import_time_api_error_row_needs_listener(self):
        import quirk.scanner.broker_scanner as br

        for listening in (True, False):
            with patch.object(br, "SSLYZE_AVAILABLE", False), patch.object(
                br, "_SSLYZE_IMPORT_REASON", "api_error"
            ), patch.object(br, "_SSLYZE_IMPORT_EXC_TYPE", "ImportError"), patch.object(
                br, "_tcp_listening", return_value=listening
            ):
                ep = br.scan_one_rabbitmq("h", 5671, 5)
            if listening:
                assert ep.scan_error_category == "scanner_error"
                assert ep.sslyze_fallback == "api_error"
            else:
                assert ep is None

    def test_import_time_unavailable_none(self):
        import quirk.scanner.broker_scanner as br

        with patch.object(br, "SSLYZE_AVAILABLE", False), patch.object(
            br, "_SSLYZE_IMPORT_REASON", "unavailable"
        ), patch.object(br, "_tcp_listening", return_value=True):
            assert br.scan_one_rabbitmq("h", 5671, 5) is None

    def test_connection_refused_still_silent(self):
        import quirk.scanner.broker_scanner as br

        p1, p2 = self._api_error_env(ConnectionRefusedError())
        with p1, p2:
            assert br.scan_one_kafka("h", 9093, 5, None, None) is None
            assert br.scan_one_rabbitmq("h", 5671, 5) is None

    def test_other_error_still_returns_none(self):
        import quirk.scanner.broker_scanner as br

        p1, p2 = self._api_error_env(OSError("boom"))
        with p1, p2:
            assert br.scan_one_kafka("h", 9093, 5, None, None) is None

    def test_patched_probe_returning_none_yields_no_row(self):
        import quirk.scanner.broker_scanner as br

        with patch.object(br, "_scan_one_sslyze_kafka", return_value=None):
            assert br.scan_one_kafka("h", 9093, 5, None, None) is None
        with patch.object(br, "_scan_one_sslyze_broker", return_value=None):
            assert br.scan_one_rabbitmq("h", 5671, 5) is None

    def test_kafka_driver_warns_once(self):
        import quirk.scanner.broker_scanner as br

        logger = MagicMock()
        p1, p2 = self._api_error_env()
        with p1, p2, patch.object(br, "_detect_kafka_plaintext", return_value=False):
            eps = br.scan_kafka_targets(["a", "b"], 5, "quick", logger)
        assert len([e for e in eps if e.sslyze_fallback == "api_error"]) == 2
        assert logger.warning.call_count == 1
        msg = logger.warning.call_args[0][0]
        assert "2" in msg and "Kafka" in msg and "AttributeError" in msg

    def test_rabbitmq_driver_warns_once(self):
        import quirk.scanner.broker_scanner as br

        logger = MagicMock()
        p1, p2 = self._api_error_env()
        with p1, p2, patch.object(br, "_detect_amqp_plaintext", return_value=False), patch.object(
            br, "_enrich_rabbitmq_mgmt", return_value=None
        ):
            eps = br.scan_rabbitmq_targets(["a", "b"], timeout=5, logger=logger)
        assert len([e for e in eps if e.sslyze_fallback == "api_error"]) == 2
        assert logger.warning.call_count == 1
        msg = logger.warning.call_args[0][0]
        assert "2" in msg and "RabbitMQ" in msg and "AMQP" in msg

    def test_error_row_does_not_count_as_reached(self):
        import quirk.scanner.broker_scanner as br

        row = br._sslyze_api_error_row("h", 9093, "KAFKA-TLS", "TypeError", None)
        assert row.scan_error and not row.tls_version  # not evidence it answered
        # Phase 246 code review WR-01: nor evidence it was silent. The error
        # row is the target's visible record, so no "did not respond to any
        # probe" advisory is added beside it.
        adv = br.build_unreached_target_advisories([("h", 9093)], [row])
        assert adv == []
        # A genuinely silent explicit target is still reported.
        adv = br.build_unreached_target_advisories([("h", 9093), ("h", 9094)], [row])
        assert [(a.host, a.port) for a in adv] == [("h", 9094)]
        assert "did not respond to any probe" in adv[0].scan_error

    def test_ep_dict_key_present_in_run_scan(self):
        from pathlib import Path

        src = (Path(__file__).resolve().parents[1] / "run_scan.py").read_text(encoding="utf-8")
        assert '"sslyze_fallback": getattr(ep, "sslyze_fallback", None)' in src


class TestBrokerErrorRowProbeHealth:
    """Phase 246 code review WR-01: a broker family whose only rows are D-20
    sslyze API-error rows must not read healthy in probe health."""

    def _health(self, rows):
        from quirk.intelligence.scope_signature import assess_probe_health
        import run_scan

        ev = run_scan._broker_evidence_row(rows)
        if ev is not None:
            ev.broker_scan_json = '{"kafka": []}'
        cfg = SimpleNamespace(
            scan=SimpleNamespace(tls_enum_mode="fast"),
            connectors=SimpleNamespace(enable_broker=True),
        )
        health = assess_probe_health(
            cfg, rows, {"timings_sec": {"broker_scanning": 1.0}})
        return health["broker"]["status"]

    def test_all_error_rows_read_unhealthy(self):
        import quirk.scanner.broker_scanner as br

        rows = [br._sslyze_api_error_row("h", p, "KAFKA-TLS", "TypeError", None)
                for p in (9093, 9094)]
        assert self._health(rows) == "unhealthy"
        assert all(getattr(r, "broker_scan_json", None) is None for r in rows)

    def test_evidence_goes_on_first_non_error_row(self):
        import quirk.scanner.broker_scanner as br

        err = br._sslyze_api_error_row("h", 9093, "KAFKA-TLS", "TypeError", None)
        ok = CryptoEndpoint(host="h", port=9092, protocol="KAFKA-PLAIN")
        assert self._health([err, ok]) == "healthy"
        assert ok.broker_scan_json and getattr(err, "broker_scan_json", None) is None

    def test_evidence_skips_rows_the_health_check_never_inspects(self):
        """Review iteration 2 WR-03: a cleartext ADVISORY row or an AMQPS row
        has no scan_error but sits outside _FAMILY_SPEC["broker"].protocols.
        Evidence must land on the healthy REDIS-TLS row instead."""
        import quirk.scanner.broker_scanner as br

        err = br._sslyze_api_error_row("h", 9093, "KAFKA-TLS", "TypeError", None)
        adv = CryptoEndpoint(host="h", port=5672, protocol="ADVISORY",
                             scan_error_category="cleartext")
        amqps = CryptoEndpoint(host="h", port=5671, protocol="AMQPS",
                               tls_version="TLSv1.3")
        redis = CryptoEndpoint(host="h", port=6380, protocol="REDIS-TLS",
                               tls_version="TLSv1.3")
        assert self._health([err, adv, amqps, redis]) == "healthy"
        assert redis.broker_scan_json
        assert getattr(adv, "broker_scan_json", None) is None
        assert getattr(amqps, "broker_scan_json", None) is None


class TestSslyzeImportClassification:
    """Phase 246 code review WR-02: "not installed" is silent, "installed but
    import breaks" is api_error (D-12 lists ImportError)."""

    def test_classifier(self):
        from quirk.scanner.sslyze_compat import classify_sslyze_import_error

        assert classify_sslyze_import_error(None) == ("unavailable", None)
        absent = ModuleNotFoundError("No module named 'sslyze'", name="sslyze")
        assert classify_sslyze_import_error(absent) == ("unavailable", None)
        no_nassl = ModuleNotFoundError("No module named 'nassl'", name="nassl")
        assert classify_sslyze_import_error(no_nassl) == ("api_error", "ModuleNotFoundError")
        renamed = ImportError("cannot import name 'Scanner' from 'sslyze'")
        assert classify_sslyze_import_error(renamed) == ("api_error", "ImportError")

    @pytest.mark.parametrize(
        "module_name",
        ["quirk.scanner.tls_scanner", "quirk.scanner.email_scanner",
         "quirk.scanner.broker_scanner"],
    )
    def test_real_import_paths(self, module_name):
        import types

        mod = importlib.import_module(module_name)
        try:
            # An sslyze package that imports but lacks the names the scanner needs.
            with patch.dict(sys.modules, {"sslyze": types.ModuleType("sslyze")}):
                importlib.reload(mod)
                assert mod.SSLYZE_AVAILABLE is False
                assert (mod._SSLYZE_IMPORT_REASON, mod._SSLYZE_IMPORT_EXC_TYPE) == (
                    "api_error", "ImportError")
            # sslyze not installed at all.
            with patch.dict(sys.modules, {"sslyze": None}):
                importlib.reload(mod)
                assert mod.SSLYZE_AVAILABLE is False
                assert mod._SSLYZE_IMPORT_REASON == "unavailable"
        finally:
            importlib.reload(mod)
        assert mod.SSLYZE_AVAILABLE is True

    def test_broker_broken_import_emits_error_rows_and_warns(self):
        import quirk.scanner.broker_scanner as br

        logger = MagicMock()
        with patch.object(br, "SSLYZE_AVAILABLE", False), patch.object(
            br, "_SSLYZE_IMPORT_REASON", "api_error"
        ), patch.object(br, "_SSLYZE_IMPORT_EXC_TYPE", "ImportError"), patch.object(
            br, "_detect_kafka_plaintext", return_value=False
        ), patch.object(br, "_tcp_listening", return_value=True):
            eps = br.scan_kafka_targets(["a"], 5, "quick", logger)
        errs = [e for e in eps if e.sslyze_fallback == "api_error"]
        assert errs and all(e.scan_error == "sslyze API error: ImportError" for e in errs)
        assert logger.warning.call_count == 1
