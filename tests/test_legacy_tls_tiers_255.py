"""Phase 255 CLASS-05 (D-21 / D-22): legacy-TLS tiers with no negotiated version,
and SSL-only servers in the legacy-TLS score counter.

* D-21: an endpoint whose ``tls_version`` is empty but whose supported list is
  legacy-only is the HIGH tier on both the report and the dashboard, and the
  dashboard title names the inferred version, never "None".
* D-22: ``evidence.legacy_tls_count`` counts SSL-only rows through the shared
  ``weak_crypto.has_any_legacy_tls`` predicate, so an SSLv3-only endpoint never
  scores higher than a TLS 1.0-only one, on either pipeline.

Rows use fixed datetimes and a fixed reference time so expiry windows are
deterministic.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.scoring import compute_readiness_score
from quirk.models import CryptoEndpoint

REF = datetime(2026, 12, 6)
_NOT_BEFORE = datetime(2026, 6, 1)
_NOT_AFTER = datetime(2027, 6, 1)

_REPORT_HIGH = "Only legacy TLS versions offered (no TLS 1.2+)"
_REPORT_LOW = "Legacy TLS versions allowed (TLS 1.0/1.1)"


def _tls(port: int, **kw) -> CryptoEndpoint:
    base = dict(
        host="h.example",
        port=port,
        protocol="TLS",
        tls_version="TLSv1.3",
        cipher_suite="TLS_AES_256_GCM_SHA384",
        tls_supported_versions="TLSv1.3",
        cert_pubkey_alg="RSA",
        cert_pubkey_size=2048,
        cert_sig_alg="sha256",
        cert_subject="CN=h.example",
        cert_issuer="CN=Example CA",
        cert_not_before=_NOT_BEFORE,
        cert_not_after=_NOT_AFTER,
        chain_verified=True,
    )
    base.update(kw)
    return CryptoEndpoint(id=port, **base)


def _legacy_none_row() -> CryptoEndpoint:
    return _tls(8443, tls_version=None, tls_supported_versions="TLSv1,TLSv1.1")


def _score(eps, deriver) -> int:
    ev = build_evidence_summary(eps, deriver(eps), reference_utc=REF)
    return compute_readiness_score(ev)["score"]


# --- D-21: max_legacy_version -------------------------------------------------


@pytest.mark.parametrize(
    "ver,supported,expected",
    [
        (None, "TLSv1,TLSv1.1", "TLSv1.1"),
        ("", "SSLv2,SSLv3", "SSLv3"),
        ("TLSv1", "", "TLSv1"),
        ("TLSv1", "TLSv1,TLSv1.2", None),
        ("TLSv1.2", "", None),
        (None, None, None),
        # T-255-21: unknown strings are ignored, never ranked or raised on.
        (None, "bogus,TLSv1", "TLSv1"),
        (None, "bogus", None),
    ],
)
def test_max_legacy_version(ver, supported, expected):
    from quirk.util.weak_crypto import max_legacy_version

    assert max_legacy_version(ver, supported) == expected


@pytest.mark.parametrize(
    "ver,supported,expected",
    [
        # Code review IN-05: an unrecognised negotiated version is treated
        # like an empty one, so the supported list still drives inference.
        ("TLSv1.0", "TLSv1,TLSv1.1", "TLSv1.1"),
        ("bogus", "SSLv3", "SSLv3"),
        ("TLSv1.0", "", None),
        ("TLSv1.0", "TLSv1,TLSv1.2", None),
    ],
)
def test_max_legacy_version_unrecognised_negotiated_version(ver, supported, expected):
    from quirk.util.weak_crypto import is_max_legacy_tls, max_legacy_version

    assert max_legacy_version(ver, supported) == expected
    assert is_max_legacy_tls(ver, supported) is (expected is not None)


# --- D-22: has_any_legacy_tls --------------------------------------------------


@pytest.mark.parametrize(
    "ver,supported,expected",
    [
        ("", "SSLv3", True),
        ("SSLv3", "SSLv3", True),
        ("TLSv1.2", "TLSv1,TLSv1.2", True),  # LOW tier still counts
        (None, "TLSv1,TLSv1.1", True),
        ("TLSv1.3", "TLSv1.2,TLSv1.3", False),
        (None, None, False),
    ],
)
def test_has_any_legacy_tls(ver, supported, expected):
    from quirk.util.weak_crypto import has_any_legacy_tls

    assert has_any_legacy_tls(ver, supported) is expected


def test_legacy_signal_stays_narrow_for_ssl_only():
    """The narrow TLS 1.0/1.1 signal is not widened (its docstring forbids it)."""
    from quirk.util.weak_crypto import has_legacy_tls_versions_signal

    assert has_legacy_tls_versions_signal("", "SSLv3") is False
    assert has_legacy_tls_versions_signal("SSLv3", "SSLv3") is False


# --- D-21: legacy-only list with no negotiated version is HIGH on both surfaces


def test_report_rates_legacy_none_version_high():
    findings = derive_report_findings([_legacy_none_row()])
    titles = [(f.get("severity"), f.get("title")) for f in findings]
    assert ("HIGH", _REPORT_HIGH) in titles
    assert not any(t == _REPORT_LOW for _, t in titles)


def test_dashboard_rates_legacy_none_version_high_with_derived_title():
    findings = derive_dashboard_scoring_findings([_legacy_none_row()])
    legacy = [f for f in findings if str(f.get("title", "")).startswith("Legacy TLS")]
    assert len(legacy) == 1
    (finding,) = legacy
    assert finding["severity"] == "HIGH"
    assert finding["title"] == "Legacy TLS version: TLSv1.1"
    assert "TLSv1.1" in finding["description"]
    for f in findings:
        assert "None" not in str(f.get("title", ""))
        assert "None" not in str(f.get("description", ""))


# --- D-22: SSL-only rows count, and SSLv3-only never outscores TLS 1.0-only ---


def test_sslv3_only_row_counts_as_legacy():
    eps = [_tls(8443, tls_version="SSLv3", tls_supported_versions="SSLv3")]
    ev = build_evidence_summary(eps, derive_report_findings(eps), reference_utc=REF)
    assert ev["legacy_tls_count"] == 1


@pytest.mark.parametrize(
    "deriver",
    [derive_report_findings, derive_dashboard_scoring_findings],
    ids=["report", "dashboard"],
)
def test_sslv3_only_scores_no_higher_than_tls10_only(deriver):
    sslv3 = [_tls(443), _tls(8443, tls_version="SSLv3", tls_supported_versions="SSLv3")]
    tls10 = [_tls(443), _tls(8443, tls_version="TLSv1", tls_supported_versions="TLSv1")]
    assert _score(sslv3, deriver) <= _score(tls10, deriver)
