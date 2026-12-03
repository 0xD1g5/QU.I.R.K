"""Phase 247 TLSENG-03 (D-06/D-07/D-10/D-19): one rule for a broken sslyze.

Unassessed (no fallback) -> scanner_error row, counted once (broker Kafka-TLS /
AMQPS). Assessed by a stdlib fallback (TLS, email) -> api_error marker only,
no scan_error, zero probe_error and zero Trends weight. Import-time and
scan-time breakage must read identically per scanner.
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

import run_scan
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.trends import _error_weight
from quirk.models import CryptoEndpoint
from tests.test_sslyze_fallback_never_silent import (  # noqa: F401  (fixture)
    TARGETS,
    _cfg,
    _email_fallback,
    _scanner_cls,
    _scanner_raising,
    tls_env,
)


def _assessed_row():
    return CryptoEndpoint(
        host="assessed.example.com", port=443, protocol="TLS",
        tls_version="TLSv1.3", tls_supported_versions="TLSv1.2,TLSv1.3",
        cert_pubkey_alg="RSA", cert_pubkey_size=2048,
    )


def _triple(rows):
    cats = {r.scan_error_category for r in rows}
    probe = build_evidence_summary([_assessed_row()] + list(rows), [])["probe_error"]["count"]
    weight = sum(_error_weight(r) for r in rows if r.scan_error)
    return cats, probe, weight


def _run_tls(tls_env, mode):
    tls_mod, sslyze_mod, _, _ = tls_env
    logger = MagicMock()
    if mode == "import_time":
        tls_mod.SSLYZE_AVAILABLE = False
        with patch.object(tls_mod, "_SSLYZE_IMPORT_REASON", "api_error"), patch.object(
            tls_mod, "_SSLYZE_IMPORT_EXC_TYPE", "ImportError"
        ):
            return tls_mod.scan_tls_targets(_cfg(), TARGETS[:1], logger)
    _scanner_raising(sslyze_mod, AttributeError("x"))
    return tls_mod.scan_tls_targets(_cfg(), TARGETS[:1], logger)


def _run_email(mode):
    import quirk.scanner.email_scanner as em

    with patch.object(em, "ServerNetworkLocation", MagicMock()), patch.object(
        em, "_scan_one_fallback_email", side_effect=_email_fallback
    ):
        if mode == "import_time":
            with patch.object(em, "SSLYZE_AVAILABLE", False), patch.object(
                em, "SslyzeScanner", None
            ), patch.object(
                em, "_SSLYZE_IMPORT_REASON", "api_error"
            ), patch.object(em, "_SSLYZE_IMPORT_EXC_TYPE", "ImportError"):
                return em.scan_email_targets(["h1"], 5, MagicMock())
        with patch.object(em, "SSLYZE_AVAILABLE", True), patch.object(
            em, "SslyzeScanner", _scanner_cls(exc=TypeError("x"))
        ):
            return em.scan_email_targets(["h1"], 5, MagicMock())


def _run_broker(mode):
    import quirk.scanner.broker_scanner as br

    with patch.object(br, "_tcp_listening", return_value=True):
        if mode == "import_time":
            with patch.object(br, "SSLYZE_AVAILABLE", False), patch.object(
                br, "_SSLYZE_IMPORT_REASON", "api_error"
            ), patch.object(br, "_SSLYZE_IMPORT_EXC_TYPE", "ImportError"):
                row = br.scan_one_kafka("h", 9093, 5, None, None)
        else:
            with patch.object(br, "SSLYZE_AVAILABLE", True), patch.object(
                br, "ServerNetworkLocation", MagicMock()
            ), patch.object(br, "SslyzeScanner", _scanner_cls(exc=AttributeError("x"))):
                row = br.scan_one_kafka("h", 9093, 5, None, None)
    return [row]


@pytest.mark.parametrize("mode", ["import_time", "scan_time"])
@pytest.mark.parametrize("scanner", ["tls", "email", "broker"])
def test_broken_sslyze_reads_same_import_and_scan_time(scanner, mode, tls_env):
    def run(m):
        if scanner == "tls":
            return _run_tls(tls_env, m)
        return _run_email(m) if scanner == "email" else _run_broker(m)

    rows = run(mode)
    other = run("scan_time" if mode == "import_time" else "import_time") if scanner != "tls" else None
    assert rows and all(r is not None for r in rows)
    assert all(r.sslyze_fallback == "api_error" for r in rows)
    cats, probe, weight = _triple(rows)
    if scanner == "broker":
        assert (cats, probe, weight) == ({"scanner_error"}, 1, 1)
    else:
        assert (cats, probe, weight) == ({None}, 0, 0)
        assert not any(r.scan_error for r in rows)
    if other is not None:
        assert _triple(other) == (cats, probe, weight)


def test_tls_import_equals_scan_time(tls_env):
    assert _triple(_run_tls(tls_env, "import_time")) == _triple(_run_tls(tls_env, "scan_time"))


# ---- gates ---------------------------------------------------------------

def test_sslyze_absent_truth_table():
    from types import SimpleNamespace as NS

    assert run_scan._sslyze_absent(NS(SSLYZE_AVAILABLE=True)) is False
    assert run_scan._sslyze_absent(
        NS(SSLYZE_AVAILABLE=False, _SSLYZE_IMPORT_REASON="unavailable")) is True
    assert run_scan._sslyze_absent(
        NS(SSLYZE_AVAILABLE=False, _SSLYZE_IMPORT_REASON="api_error")) is False
    assert run_scan._sslyze_absent(NS()) is False


def _flags(monkeypatch, reason):
    from quirk.scanner import broker_scanner as b

    monkeypatch.setattr(b, "SSLYZE_AVAILABLE", False)
    monkeypatch.setattr(b, "_SSLYZE_IMPORT_REASON", reason)
    monkeypatch.setattr(b, "KAFKA_AVAILABLE", True)
    monkeypatch.setattr(b, "REDIS_AVAILABLE", True)


def test_broker_gate_broken_sslyze_runs_phase(monkeypatch):
    _flags(monkeypatch, "api_error")
    errs: list = []
    assert run_scan._broker_missing_extra(True, errs) is False
    assert errs == []
    assert "sslyze" not in run_scan._broker_missing_detail()


def test_broker_gate_absent_sslyze_skips(monkeypatch):
    _flags(monkeypatch, "unavailable")
    errs: list = []
    assert run_scan._broker_missing_extra(True, errs) is True
    assert len(errs) == 1 and errs[0].scan_error_category == "missing_extra"
    assert "sslyze" in errs[0].scan_error


def test_broker_gate_kafka_missing_unchanged(monkeypatch):
    from quirk.scanner import broker_scanner as b

    _flags(monkeypatch, "api_error")
    monkeypatch.setattr(b, "KAFKA_AVAILABLE", False)
    errs: list = []
    assert run_scan._broker_missing_extra(True, errs) is True
    assert "kafka" in errs[0].scan_error


def test_email_gate_uses_import_reason():
    import inspect

    src = inspect.getsource(run_scan)
    assert "if _sslyze_absent(_email_mod):" in src
