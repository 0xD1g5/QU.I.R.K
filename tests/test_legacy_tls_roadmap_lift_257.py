"""Phase 257 SCORE-17 (D-03 / D-19): the legacy-TLS roadmap item and its lift
read the legacy-TLS evidence, not the count of LOW findings.

Before 257-02 ``build_phased_roadmap`` triggered "Disable legacy TLS versions"
on ``finding_severity_counts['LOW']`` and ``score_lift`` zeroed only LOW, while
the scorer reads ``evidence['legacy_tls_count']``. Since 255 D-22 a
legacy-only endpoint is a HIGH finding, so the LOW proxy missed the worst case
and the lift was 0 on real evidence.

Both pipelines are exercised: the report deriver (``derive_report_findings``)
and the dashboard deriver (``derive_dashboard_scoring_findings``).
"""

from __future__ import annotations

from datetime import datetime

import pytest

from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.roadmap import build_phased_roadmap
from quirk.intelligence.score_lift import compute_item_lifts
from quirk.intelligence.scoring import compute_readiness_score, legacy_tls_count_of
from quirk.models import CryptoEndpoint

REF = datetime(2026, 12, 6)
_NOT_BEFORE = datetime(2026, 6, 1)
_NOT_AFTER = datetime(2027, 6, 1)

_TITLE = "Disable legacy TLS versions"
_SLUG = "legacy-tls-versions"

_DERIVERS = pytest.mark.parametrize(
    "deriver",
    [derive_report_findings, derive_dashboard_scoring_findings],
    ids=["report", "dashboard"],
)


def _tls(port: int, **kw) -> CryptoEndpoint:
    base = dict(
        host="h.example",
        port=port,
        protocol="TLS",
        tls_version="TLSv1.3",
        cipher_suite="TLS_AES_256_GCM_SHA384",
        tls_supported_versions="TLSv1.3",
        cert_pubkey_alg="ECDSA",
        cert_pubkey_size=256,
        cert_sig_alg="ecdsa-with-SHA256",
        cert_subject="CN=h.example",
        cert_issuer="CN=Example CA",
        cert_not_before=_NOT_BEFORE,
        cert_not_after=_NOT_AFTER,
        chain_verified=True,
    )
    base.update(kw)
    return CryptoEndpoint(id=port, **base)


def _legacy_only_estate():
    # One legacy-only endpoint (HIGH since 255 D-22, never LOW) plus a healthy
    # TLS 1.3 companion.
    return [
        _tls(443, tls_version="TLSv1", tls_supported_versions="TLSv1"),
        _tls(8443),
    ]


def _unrelated_low_estate():
    # TLS 1.3 only; the one LOW finding is about cipher suites, not versions.
    return [_tls(443, tls_legacy_suites_present=True), _tls(8443)]


def _evidence(eps, deriver):
    return build_evidence_summary(eps, deriver(eps), reference_utc=REF)


def _titles(roadmap):
    return [item["title"] for item in roadmap["items"]]


@_DERIVERS
def test_legacy_only_endpoint_yields_item_without_low(deriver):
    ev = _evidence(_legacy_only_estate(), deriver)
    sev = ev.get("scored_finding_severity_counts") or ev["finding_severity_counts"]
    assert int(sev.get("LOW", 0)) == 0
    assert ev["legacy_tls_count"] >= 1
    roadmap = build_phased_roadmap(ev, compute_readiness_score(ev))
    assert _TITLE in _titles(roadmap)


@_DERIVERS
def test_legacy_item_has_positive_lift(deriver):
    ev = _evidence(_legacy_only_estate(), deriver)
    roadmap = build_phased_roadmap(ev, compute_readiness_score(ev))
    lifts = compute_item_lifts(ev, roadmap["items"])
    assert lifts.get(_SLUG, 0) > 0


@_DERIVERS
def test_unrelated_low_does_not_yield_item(deriver):
    ev = _evidence(_unrelated_low_estate(), deriver)
    sev = ev.get("scored_finding_severity_counts") or ev["finding_severity_counts"]
    assert int(sev.get("LOW", 0)) == 1
    assert ev["legacy_tls_count"] == 0
    roadmap = build_phased_roadmap(ev, compute_readiness_score(ev))
    assert _TITLE not in _titles(roadmap)


def test_hand_built_dict_falls_back_to_low():
    assert legacy_tls_count_of({"finding_severity_counts": {"LOW": 2}}) == 2


def test_key_wins_over_low():
    ev = {"legacy_tls_count": 0, "finding_severity_counts": {"LOW": 3}}
    assert legacy_tls_count_of(ev) == 0
