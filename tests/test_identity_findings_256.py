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


# ---------------------------------------------------------------------------
# Section 3: S/MIME and AD CS (256-07, AGREE-02 D-07/A-02, OQ11)
# ---------------------------------------------------------------------------

SMIME_FAMILIES = [
    "smime_rsa_1024", "smime_weak_sig", "smime_expired_only",
    "smime_weak_and_expired", "smime_two_attrs_same_serial", "smime_scan_error",
]
ADCS_FAMILIES = [
    "adcs_ca_weak_sig", "adcs_ca_weak_rsa", "adcs_esc1", "adcs_esc2",
    "adcs_esc3", "adcs_esc6_subca_eku", "adcs_coverage_gap", "adcs_scan_error",
    # Phase 276 D-04/D-24: the lost-check families join the multiset and
    # recommendation parametrizations.
    "adcs_ca_not_assessed", "adcs_two_cas_not_assessed", "adcs_schema_gap",
    "adcs_ca_named_esc1_not_assessed", "adcs_container_not_found",
    "adcs_template_container_not_found",
]
_SA_PREFIXES = ("S/MIME certificate", "AD CS ")


def _sa(findings):
    return sorted(
        (f["host"], int(f.get("port") or 0), str(f["severity"]).upper(),
         f["title"], str(f.get("instance") or ""))
        for f in findings
        if str(f["title"]).startswith(_SA_PREFIXES)
    )


@pytest.mark.parametrize("family", SMIME_FAMILIES + ADCS_FAMILIES)
def test_smime_adcs_multisets_identical_across_surfaces(family):
    assert _sa(_report(family)) == _sa(_dash(family))


@pytest.mark.parametrize("family,sev,title,instance", [
    ("smime_rsa_1024", "HIGH", "S/MIME certificate uses undersized RSA key",
     "CN=alice,OU=Users,DC=corp,DC=example"),
    ("smime_weak_sig", "HIGH", "S/MIME certificate uses a weak signature hash",
     "CN=alice,OU=Users,DC=corp,DC=example"),
    ("smime_expired_only", "MEDIUM", "S/MIME certificate expired",
     "CN=alice,OU=Users,DC=corp,DC=example"),
    ("smime_two_attrs_same_serial", "HIGH",
     "S/MIME certificate uses undersized RSA key",
     "CN=alice,OU=Users,DC=corp,DC=example"),
    ("adcs_ca_weak_sig", "HIGH", "AD CS CA certificate uses a weak signature hash",
     "Corp-Issuing-CA"),
    ("adcs_ca_weak_rsa", "HIGH", "AD CS CA certificate uses undersized RSA key",
     "Corp-Issuing-CA"),
    ("adcs_esc1", "HIGH", "AD CS certificate template allows ESC1 escalation",
     "VulnTemplate"),
    ("adcs_esc2", "HIGH", "AD CS certificate template allows ESC2 escalation",
     "VulnTemplate"),
    ("adcs_esc3", "HIGH", "AD CS certificate template allows ESC3 escalation",
     "VulnTemplate"),
    ("adcs_esc6_subca_eku", "MEDIUM",
     "AD CS certificate template carries the Subordinate CA EKU",
     "VulnTemplate"),
])
def test_smime_adcs_one_finding_with_title_severity_instance(family, sev, title, instance):
    got = _sa(_report(family))
    assert len(got) == 1, got
    assert got[0][2:] == (sev, title, instance)
    assert instance not in got[0][3]


def test_smime_weak_and_expired_is_one_high_weak_with_expiry_in_description():
    hits = [f for f in _report("smime_weak_and_expired")
            if f["title"].startswith("S/MIME certificate")]
    assert len(hits) == 1
    assert hits[0]["severity"] == "HIGH"
    assert hits[0]["title"] == "S/MIME certificate uses undersized RSA key"
    assert "expired" in hits[0]["description"].lower()


def test_adcs_coverage_gap_is_one_info_naming_classes():
    hits = [f for f in _report("adcs_coverage_gap") if f["title"].startswith("AD CS ")]
    assert len(hits) == 1
    f = hits[0]
    assert f["severity"] == "INFO"
    assert f["title"] == "AD CS escalation checks not observable over LDAP"
    assert f["category"] == "coverage_gap"
    for esc in ("ESC4", "ESC5", "ESC7", "ESC8"):
        assert esc in f["description"]
    assert "identity score" in f["description"]


def test_adcs_esc6_description_is_partial_signal():
    hits = [f for f in _report("adcs_esc6_subca_eku")
            if f["title"].startswith("AD CS ")]
    assert "partial" in hits[0]["description"].lower()
    assert "not ESC6 itself" in hits[0]["description"]


def test_adcs_coverage_gap_keeps_category_on_dashboard_identity_findings():
    from quirk.dashboard.api.finding_derivation import _derive_identity_findings
    got = [i for i in _derive_identity_findings(FAMILY_ROWS["adcs_coverage_gap"]())
           if i.title.startswith("AD CS ")]
    assert len(got) == 1 and got[0].category == "coverage_gap"
    items = [i for i in __import__(
        "quirk.dashboard.api.finding_derivation", fromlist=["x"]
    ).derive_dashboard_finding_items(FAMILY_ROWS["adcs_coverage_gap"]())
        if i.title.startswith("AD CS ")]
    assert items and items[0].category == "coverage_gap"


@pytest.mark.parametrize("family", ["smime_scan_error", "adcs_scan_error"])
def test_smime_adcs_error_rows_yield_nothing(family):
    # Name kept (cited in docs/UAT-SERIES.md). S/MIME error rows still yield
    # no identity finding. Phase 276 D-04: an AD CS error row now yields
    # exactly the INFO "AD CS checks not completed" (the generic observation
    # is gone), identical on both surfaces.
    if family == "adcs_scan_error":
        got = _sa(_report(family))
        assert [(g[2], g[3]) for g in got] == [
            ("INFO", "AD CS checks not completed")]
        assert got == _sa(_dash(family))
        return
    assert _sa(_report(family)) == []
    assert _sa(_dash(family)) == []


@pytest.mark.parametrize("family", SMIME_FAMILIES + ADCS_FAMILIES)
def test_smime_adcs_recommendation_is_not_the_tls_catalog(family):
    from quirk.engine.findings_evaluator import REMEDIATION_CATALOG
    catalog = set(REMEDIATION_CATALOG.values())
    for f in _report(family):
        if str(f["title"]).startswith(_SA_PREFIXES):
            assert f["recommendation"] not in catalog
            assert any(w in f["recommendation"].lower()
                       for w in ("certificate", "template", "ca "))


def _score(eps):
    out = []
    for fn in (derive_report_findings, derive_dashboard_scoring_findings):
        ev = build_evidence_summary(eps, fn(eps), reference_utc=_REF)
        out.append(compute_readiness_score(copy.deepcopy(ev)))
    assert out[0] == out[1]
    return out[0]


def _score_value(r):
    return r["score"] if isinstance(r, dict) else getattr(r, "score", r)


@pytest.mark.parametrize("family", SMIME_FAMILIES + ADCS_FAMILIES)
def test_smime_adcs_readiness_score_equal_on_both_surfaces(family):
    _score(FAMILY_ROWS[family]())


@pytest.mark.parametrize("family,lower", [
    ("smime_rsa_1024", True), ("adcs_esc1", True),
    ("smime_expired_only", False), ("adcs_esc6_subca_eku", False),
])
def test_smime_adcs_score_moves_only_for_high(family, lower):
    """The new finding moves the score iff it is HIGH. The row's evidence
    counters already move it independently (smime expired), so the baseline is
    the same estate scored with the new findings stripped out."""
    eps = FAMILY_ROWS["kerberos_aes256_only"]() + FAMILY_ROWS[family]()
    for fn in (derive_report_findings, derive_dashboard_scoring_findings):
        full = fn(eps)
        kept = [f for f in full if not str(f["title"]).startswith(_SA_PREFIXES)]
        assert len(kept) < len(full), "no S/MIME/AD CS finding emitted"
        scores = []
        for fs in (full, kept):
            ev = build_evidence_summary(eps, fs, reference_utc=_REF)
            scores.append(_score_value(compute_readiness_score(copy.deepcopy(ev))))
        assert (scores[0] < scores[1]) if lower else (scores[0] == scores[1]), scores
