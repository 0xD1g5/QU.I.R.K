"""Phase 278 review part A, A-IN-01: a mail row with a weak verdict and no TLS version is not "TLS not confirmed".

A server that speaks only TLS 1.0 or 1.1 stores no ``tls_version`` but carries ``tls_suite_check == "weak"``. The
evaluator raises its HIGH "Weak cipher suite on email TLS endpoint" for it (``has_weak_tls_suite``); the Data in
Motion tab used to read the missing version first and give the row the INFO reason "TLS not confirmed", the opposite
of what the scan found. The tab now asks the same predicate first.
"""
from __future__ import annotations

from types import SimpleNamespace

from quirk.dashboard.api.routes.scan import _derive_motion_findings


def _ep(**kw):
    base = dict(host="mail.test", port=995, protocol="POP3S", tls_version=None, cipher_suite=None, cert_not_after=None,
                tls_blocker_reason=None, scan_error=None, sslyze_fallback=None, tls_pfs_supported=None,
                tls_suite_check=None, tls_weak_suites=None, service_detail="POP3S:995")
    base.update(kw)
    return SimpleNamespace(**base)


def test_a_weak_verdict_without_a_version_is_a_weak_suite_row_not_tls_not_confirmed():
    out = _derive_motion_findings([_ep(tls_suite_check="weak", tls_weak_suites="TLS_RSA_WITH_3DES_EDE_CBC_SHA")])
    assert len(out) == 1
    f = out[0]
    assert f.severity == "HIGH"
    assert f.title == "POP3S weak cipher suite"
    assert "not confirmed" not in f.title and "not confirmed" not in f.quantum_risk
    assert "TLS_RSA_WITH_3DES_EDE_CBC_SHA" in f.description
    assert "was not negotiated" not in f.description


def test_a_row_with_no_version_and_no_verdict_is_still_tls_not_confirmed():
    out = _derive_motion_findings([_ep(scan_error="x")])
    assert out[0].title == "POP3S TLS not confirmed" and out[0].severity == "INFO"
