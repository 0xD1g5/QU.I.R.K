"""Phase 256 AGREE-01 / AGREE-02: cross-surface identity findings.

Both the report composition (``derive_report_findings``) and the dashboard
(``derive_dashboard_scoring_findings``) must list identical
(host, port, severity, title) multisets and score identically for each
identity family. Section 1: Kerberos (256-05). Section 2: DNSSEC (256-06).
Later sections are added by 256-07.
"""
from __future__ import annotations

import copy
import datetime

import pytest

from quirk.dashboard.api.routes.scan import derive_dashboard_scoring_findings
from quirk.engine.findings_evaluator import _build_finding, derive_report_findings
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.scoring import compute_readiness_score
from tests.fixtures.divergence_rows import FAMILY_ROWS

KERBEROS_FAMILIES = [
    "kerberos_rc4", "kerberos_des_crc", "kerberos_des_md5", "kerberos_aes128",
    "kerberos_aes256_only", "kerberos_mixed", "kerberos_scan_error",
]
SCORED = ["kerberos_rc4", "kerberos_des_crc", "kerberos_aes128", "kerberos_mixed"]
REMEDIATION = (
    "Disable RC4-HMAC and DES etypes in KDC configuration. "
    "Enforce AES-256 (etype 18/20) as minimum."
)
_REF = datetime.datetime(2026, 12, 7, tzinfo=datetime.timezone.utc)


def _ms(findings):
    return sorted(
        (f["host"], int(f.get("port") or 0), str(f["severity"]).upper(), f["title"])
        for f in findings
        if str(f["title"]).startswith("Kerberos weak etype")
    )


def _report(family):
    return derive_report_findings(FAMILY_ROWS[family]())


def _dash(family):
    return derive_dashboard_scoring_findings(FAMILY_ROWS[family]())


@pytest.mark.parametrize("family", KERBEROS_FAMILIES)
def test_kerberos_multisets_identical_across_surfaces(family):
    assert _ms(_report(family)) == _ms(_dash(family))


@pytest.mark.parametrize("family,sev,name", [
    ("kerberos_rc4", "HIGH", "rc4-hmac"),
    ("kerberos_des_crc", "CRITICAL", "des-cbc-crc"),
    ("kerberos_des_md5", "CRITICAL", "des-cbc-md5"),
    ("kerberos_mixed", "HIGH", "rc4-hmac"),
])
def test_weak_etype_is_one_finding(family, sev, name):
    got = _ms(_report(family))
    assert len(got) == 1
    assert got[0][2:] == (sev, f"Kerberos weak etype: {name}")


@pytest.mark.parametrize("family", ["kerberos_aes128", "kerberos_aes256_only",
                                    "kerberos_scan_error"])
def test_aes_and_error_rows_yield_no_finding(family):
    assert _ms(_report(family)) == []
    assert _ms(_dash(family)) == []


@pytest.mark.parametrize("family", ["kerberos_rc4", "kerberos_des_crc",
                                    "kerberos_mixed"])
def test_recommendation_is_verbatim_and_description_per_family(family):
    hits = [f for f in _report(family) if f["title"].startswith("Kerberos weak etype")]
    assert hits
    for f in hits:
        assert f["recommendation"] == REMEDIATION
        assert "AES-128" not in f["description"]
        assert "aes128" not in f["description"].lower()
        if "des" in f["title"]:
            assert "RFC 6649" in f["description"]
        else:
            assert "RFC 8429" in f["description"]


@pytest.mark.parametrize("family", SCORED)
def test_readiness_score_equal_on_both_surfaces(family):
    eps = FAMILY_ROWS[family]()
    out = []
    for fn in (derive_report_findings, derive_dashboard_scoring_findings):
        ev = build_evidence_summary(eps, fn(eps), reference_utc=_REF)
        out.append(compute_readiness_score(copy.deepcopy(ev)))
    assert out[0] == out[1]


def test_build_finding_keyword_keeps_caller_recommendation():
    kw = dict(severity="HIGH", host="h", port=88,
              title="Kerberos weak etype: rc4-hmac",
              description="RC4-HMAC was deprecated by RFC 8429 and is weak.",
              recommendation=REMEDIATION)
    kept = _build_finding(**kw, use_catalog_recommendation=False)
    assert kept["recommendation"] == REMEDIATION
    default = _build_finding(**kw)
    assert default["recommendation"] != REMEDIATION


# ---------------------------------------------------------------------------
# Section 2: DNSSEC (256-06, AGREE-01 D-04/D-05, open question 3)
# ---------------------------------------------------------------------------
DNSSEC_FAMILIES = [
    "dnssec_none", "dnssec_nsec", "dnssec_rsasha1", "dnssec_rsasha1_nsec3_sha1",
    "dnssec_rsamd5", "dnssec_dsa", "dnssec_dsa_nsec3_sha1", "dnssec_sha1_ds",
    "dnssec_ds_mismatch", "dnssec_rsasha1_ksk_zsk", "dnssec_rsasha256",
    "dnssec_scan_error",
]
DNSSEC_SCORED = ["dnssec_none", "dnssec_nsec", "dnssec_rsasha1",
                 "dnssec_rsasha1_ksk_zsk", "dnssec_ds_mismatch",
                 "dnssec_sha1_ds", "dnssec_dsa", "dnssec_rsasha256"]
DNSSEC_CRITICAL_REC = (
    "Migrate to ECDSAP256SHA256 (algorithm 13) or Ed25519 (algorithm 15) per "
    "RFC 8624. Both are still quantum-vulnerable; track IETF work on "
    "post-quantum DNSSEC."
)


def _dms(findings):
    return sorted(
        (f["host"], int(f.get("port") or 0), str(f["severity"]).upper(), f["title"])
        for f in findings
        if str(f["title"]).startswith("DNSSEC: ")
    )


@pytest.mark.parametrize("family", DNSSEC_FAMILIES)
def test_dnssec_multisets_identical_across_surfaces(family):
    assert _dms(_report(family)) == _dms(_dash(family))


@pytest.mark.parametrize("family,sev,title", [
    ("dnssec_none", "HIGH", "DNSSEC: NONE"),
    ("dnssec_rsasha1", "CRITICAL", "DNSSEC: RSASHA1"),
    ("dnssec_rsasha1_ksk_zsk", "CRITICAL", "DNSSEC: RSASHA1"),
    ("dnssec_nsec", "MEDIUM", "DNSSEC: NSEC"),
    ("dnssec_ds_mismatch", "HIGH", "DNSSEC: DS MISMATCH"),
    ("dnssec_sha1_ds", "HIGH", "DNSSEC: SHA1 DS"),
])
def test_dnssec_one_finding_per_zone(family, sev, title):
    got = _dms(_report(family))
    assert len(got) == 1, got
    assert got[0][2:] == (sev, title)


@pytest.mark.parametrize("family", ["dnssec_rsasha256", "dnssec_scan_error"])
def test_dnssec_no_finding_for_unmapped_or_errored_rows(family):
    assert _dms(_report(family)) == []
    assert _dms(_dash(family)) == []


@pytest.mark.parametrize("family", ["dnssec_rsasha1", "dnssec_rsamd5",
                                    "dnssec_dsa", "dnssec_rsasha1_ksk_zsk"])
def test_dnssec_critical_recommendation_verbatim(family):
    hits = [f for f in _report(family) if f["title"].startswith("DNSSEC: ")]
    assert hits
    for f in hits:
        assert f["severity"] == "CRITICAL"
        assert f["recommendation"] == DNSSEC_CRITICAL_REC


@pytest.mark.parametrize("family", DNSSEC_SCORED)
def test_dnssec_readiness_score_equal_on_both_surfaces(family):
    eps = FAMILY_ROWS[family]()
    out = []
    for fn in (derive_report_findings, derive_dashboard_scoring_findings):
        ev = build_evidence_summary(eps, fn(eps), reference_utc=_REF)
        out.append(compute_readiness_score(copy.deepcopy(ev)))
    assert out[0] == out[1]
