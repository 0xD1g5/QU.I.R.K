"""Phase 278 review part A, A-IN-01: a mail row with a weak verdict and no TLS version is not "TLS not confirmed".

A server that speaks only TLS 1.0 or 1.1 stores no ``tls_version`` but carries ``tls_suite_check == "weak"``. The
evaluator raises its HIGH "Weak cipher suite on email TLS endpoint" for it (``has_weak_tls_suite``); the Data in
Motion tab used to read the missing version first and give the row the INFO reason "TLS not confirmed", the opposite
of what the scan found. The tab now asks the same predicate first.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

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


# ---- D-45: a pushed row is untrusted, so the stored names are never printed as they came
HOSTILE = "<script>alert(1)</script>,TLS_RSA_WITH_3DES_EDE_CBC_SHA,'; DROP TABLE x;--,+7 more,\x1b[31mred"


def test_the_names_in_the_text_are_the_validated_ones_never_the_raw_column():
    out = _derive_motion_findings([_ep(tls_suite_check="weak", tls_weak_suites=HOSTILE)])
    text = out[0].description
    # Phase 279 D-13: the text is the evaluator's shared one, which writes the count as "(and 7 more)".
    assert "TLS_RSA_WITH_3DES_EDE_CBC_SHA" in text and "(and 7 more)" in text
    for bad in ("<script>", "DROP TABLE", "\x1b", "alert(1)", "red"):
        assert bad not in text, (bad, text)


@pytest.mark.parametrize("raw", ["<script>alert(1)</script>", "x" * 5000, "", None, 42])
def test_no_valid_name_means_no_parenthesis(raw):
    out = _derive_motion_findings([_ep(tls_suite_check="weak", tls_weak_suites=raw)])
    text = out[0].description
    assert "(" not in text and ")" not in text
    assert "<script>" not in text and "xxxx" not in text


# ---- Phase 279 review WR-03: two rows of one host:port read the same text, in either order
@pytest.mark.parametrize("named_first", [True, False])
def test_two_rows_of_one_endpoint_read_the_names_of_both_in_either_order(named_first):
    """The text is built from every TLS row of the host:port, as the evaluator does, not from the row alone.

    Both rows carry the weak verdict; only one stored a suite name. A text built from the unnamed row alone
    says "unknown (suite names not recorded)" for it, while Findings says quantum-vulnerable for both.
    """
    named = _ep(tls_suite_check="weak", tls_weak_suites="TLS_RSA_WITH_3DES_EDE_CBC_SHA", tls_version="TLSv1.2")
    unnamed = _ep(tls_suite_check="weak", tls_weak_suites=None, tls_version="TLSv1.2", cipher_suite="TLS_AES_256_GCM_SHA384")
    out = _derive_motion_findings([named, unnamed] if named_first else [unnamed, named])
    assert len(out) == 2
    for f in out:
        assert f.quantum_risk == "quantum-vulnerable", (f.quantum_risk, f.description)
        assert "TLS_RSA_WITH_3DES_EDE_CBC_SHA" in f.description
    assert out[0].description == out[1].description
    assert out[0].quantum_risk == out[1].quantum_risk
