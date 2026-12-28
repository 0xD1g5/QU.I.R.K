"""Phase 278 plan 08 (SCORE-30, D-12, D-13, D-14, D-15, D-33, D-36, D-43): an identity counter equals the
findings it stands for, and an AD CS target without a container is "not assessed".

Task 2 (S/MIME, AD CS, DNSSEC): each counter in evidence.py reads the row through the classifier its
finding uses (``smime_row_fact``, ``adcs_row_fact``, ``dnssec_weak_fact`` in the findings evaluator),
so a counter cannot count what no finding reports, nor miss what one does. Every number asserted is a
real score or counter (a scoring error would show as "not computed" on the API, not as a crash).
"""
from __future__ import annotations

import json
import pathlib
import re
from datetime import datetime

import pytest

import tests.fixtures.divergence_rows as D
from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.scoring import compute_readiness_score
from quirk.models import CryptoEndpoint

REF = datetime(2026, 12, 28)
NB = datetime(2026, 6, 1)
NA = datetime(2035, 6, 1)
F = D.FAMILY_ROWS
DERIVERS = [
    pytest.param(derive_report_findings, id="report"),
    pytest.param(derive_dashboard_scoring_findings, id="dashboard"),
]

SMIME_HASH = "S/MIME certificate uses a weak signature hash"
SMIME_RSA = "S/MIME certificate uses undersized RSA key"
SMIME_EXPIRED = "S/MIME certificate expired"
ADCS_CA_HASH = "AD CS CA certificate uses a weak signature hash"
ADCS_CA_RSA = "AD CS CA certificate uses undersized RSA key"
ADCS_TEMPLATE_WEAK = (
    "AD CS certificate template allows ESC1 escalation",
    "AD CS certificate template allows ESC2 escalation",
    "AD CS certificate template allows ESC3 escalation",
)
ADCS_TEMPLATE_MISCONFIG = "AD CS certificate template carries the Subordinate CA EKU"


def _clean():
    return [CryptoEndpoint(
        id=1, host="h.example", port=443, protocol="TLS", tls_version="TLSv1.3",
        cipher_suite="TLS_AES_256_GCM_SHA384", tls_supported_versions="TLSv1.3",
        cert_pubkey_alg="RSA", cert_pubkey_size=2048, cert_sig_alg="sha256",
        cert_subject="CN=h.example", cert_issuer="CN=Example CA", cert_not_before=NB,
        cert_not_after=NA, chain_verified=True, scanned_at=REF)]


def _measure(rows, derive):
    findings = derive(rows)
    evidence = build_evidence_summary(rows, findings, reference_utc=REF)
    result = compute_readiness_score(evidence)
    assert isinstance(result["score"], int) and isinstance(result["computed_score"], int), result
    return result, evidence, findings


def _titles(findings, *wanted):
    return [f for f in findings if f.get("title") in wanted]


def _dnssec_findings(findings):
    return [f for f in findings if str(f.get("title", "")).startswith("DNSSEC: ")]


def _smime_counters(ev):
    return (ev["smime_weak_signing_count"], ev["smime_weak_key_count"], ev["smime_expired_count"])


def _adcs_counters(ev):
    return (ev["adcs_weak_signing_count"], ev["adcs_weak_template_count"], ev["adcs_misconfig_count"])


def _smime(host, attr, serial, alg, bits, sig, expired=False, severity="HIGH", **kw):
    return D._smime_row(host, attr, serial, alg, bits, sig, severity, [], expired=expired)


# ================================================================== S/MIME (D-12, D-33)

SMIME_FAMILIES = [
    "smime_rsa_1024", "smime_weak_sig", "smime_expired_only", "smime_weak_and_expired",
    "smime_two_attrs_same_serial", "smime_scan_error", "smime_same_cert_two_attributes",
    "smime_ec256_healthy",
]


@pytest.mark.parametrize("derive", DERIVERS)
@pytest.mark.parametrize("family", SMIME_FAMILIES)
def test_smime_counters_equal_their_findings_over_the_family_rows(family, derive):
    _r, ev, findings = _measure(_clean() + F[family](), derive)
    assert _smime_counters(ev) == (
        len(_titles(findings, SMIME_HASH)),
        len(_titles(findings, SMIME_RSA)),
        len(_titles(findings, SMIME_EXPIRED)),
    )


@pytest.mark.parametrize("derive", DERIVERS)
def test_smime_one_certificate_in_two_attributes_counts_once(derive):
    """RSA-1024 and expired in userCertificate and userSMIMECertificate: one finding, one weak key."""
    _r, ev, findings = _measure(_clean() + F["smime_same_cert_two_attributes"](), derive)
    assert len(_titles(findings, SMIME_HASH, SMIME_RSA, SMIME_EXPIRED)) == 1
    assert _smime_counters(ev) == (0, 1, 0)
    _r2, ev2, f2 = _measure(_clean() + F["smime_two_attrs_same_serial"](), derive)
    assert _smime_counters(ev2) == (0, 1, 0) and len(_titles(f2, SMIME_RSA)) == 1


@pytest.mark.parametrize("derive", DERIVERS)
def test_smime_ec256_is_not_a_weak_key(derive):
    result, ev, findings = _measure(_clean() + F["smime_ec256_healthy"](), derive)
    base, _e, _f = _measure(_clean(), derive)
    assert _smime_counters(ev) == (0, 0, 0)
    assert not _titles(findings, SMIME_HASH, SMIME_RSA, SMIME_EXPIRED)
    assert result["subscores"]["identity_trust"] == base["subscores"]["identity_trust"]


@pytest.mark.parametrize("derive", DERIVERS)
def test_smime_a_row_with_a_scan_error_counts_nothing(derive):
    row = _smime(D._fam_host(190), "userCertificate", "6b01", "RSA", 1024, "sha1")
    row.scan_error = "TIMEOUT: read timed out"
    _r, ev, findings = _measure(_clean() + [row], derive)
    assert _smime_counters(ev) == (0, 0, 0)
    assert not _titles(findings, SMIME_HASH, SMIME_RSA, SMIME_EXPIRED)


@pytest.mark.parametrize("derive", DERIVERS)
def test_smime_a_certificate_with_two_reasons_counts_its_primary_reason_only(derive):
    """D-12 decision: counter equals finding, so a weak-hash and expired certificate is ONE weak-signing
    count (the finding is the weak-hash title, with the expiry in its text), not also an expired count."""
    host = D._fam_host(191)
    rows = [_smime(host, "userCertificate", "6b02", "RSA", 2048, "sha1", expired=True)]
    _r, ev, findings = _measure(_clean() + rows, derive)
    (finding,) = _titles(findings, SMIME_HASH, SMIME_RSA, SMIME_EXPIRED)
    assert finding["title"] == SMIME_HASH and "has also expired" in finding["description"]
    assert _smime_counters(ev) == (1, 0, 0)
    rows = [_smime(host, "userCertificate", "6b03", "RSA", 1024, "sha256", expired=True)]
    _r, ev, findings = _measure(_clean() + rows, derive)
    assert _titles(findings, SMIME_RSA) and _smime_counters(ev) == (0, 1, 0)


@pytest.mark.parametrize("derive", DERIVERS)
def test_smime_serial_less_rows_are_grouped_as_the_finding_groups_them(derive):
    """Two serial-less rows of one host:port are one finding and one count; distinct serials are two of each."""
    host = D._fam_host(192)

    def bare(alg_bits, detail_serial):
        row = D._smime_row(host, "userCertificate", "x", "RSA", alg_bits, "sha256", "HIGH", ["weak-rsa-key"])
        row.service_detail = "CN=alice,OU=Users|attr=userCertificate" + detail_serial
        return row

    _r, ev, findings = _measure(_clean() + [bare(1024, ""), bare(512, "")], derive)
    assert len(_titles(findings, SMIME_RSA)) == 1 and _smime_counters(ev) == (0, 1, 0)
    _r, ev, findings = _measure(_clean() + [bare(1024, "|serial=aa"), bare(1024, "|serial=bb")], derive)
    assert len(_titles(findings, SMIME_RSA)) == 2 and _smime_counters(ev) == (0, 2, 0)


def test_smime_counters_use_the_findings_classifier():
    src = pathlib.Path(D.__file__).resolve().parents[2].joinpath("quirk/intelligence/evidence.py").read_text()
    assert "smime_row_fact(" in src
    assert "_smime_size < 2048" not in src


# ================================================================== AD CS (D-13, D-36)

ADCS_FAMILIES = [
    "adcs_ca_weak_sig", "adcs_ca_weak_rsa", "adcs_esc1", "adcs_esc2", "adcs_esc3", "adcs_esc6_subca_eku",
    "adcs_coverage_gap", "adcs_scan_error", "adcs_ca_name_looks_weak", "adcs_template_name_looks_esc2",
    "adcs_ca_named_esc1_not_assessed", "adcs_ca_not_assessed", "adcs_two_cas_not_assessed",
    "adcs_container_not_found", "adcs_schema_gap", "adcs_two_errored_rows",
]


@pytest.mark.parametrize("derive", DERIVERS)
@pytest.mark.parametrize("family", ADCS_FAMILIES)
def test_adcs_counters_equal_their_findings_over_the_family_rows(family, derive):
    """The three finding counters equal their findings. The coverage-gap counter is the named exception:
    it counts rows, the finding is one INFO per host and port (and plan 08 Task 3 leaves a target whose
    container is absent out of it)."""
    _r, ev, findings = _measure(_clean() + F[family](), derive)
    assert _adcs_counters(ev) == (
        len(_titles(findings, ADCS_CA_HASH, ADCS_CA_RSA)),
        len(_titles(findings, *ADCS_TEMPLATE_WEAK)),
        len(_titles(findings, ADCS_TEMPLATE_MISCONFIG)),
    )


@pytest.mark.parametrize("derive", DERIVERS)
def test_adcs_a_ca_whose_name_reads_like_a_hash_reason_is_read_by_its_real_reason(derive):
    """Real row: ``ca|cn=weak-signing-alg|reason=weak-rsa-key``. The reason token is the undersized key.
    Before this plan the finding read the NAME and called the (sha256) certificate a weak hash."""
    _r, ev, findings = _measure(_clean() + F["adcs_ca_name_looks_weak"](), derive)
    titles = [f["title"] for f in _titles(findings, ADCS_CA_HASH, ADCS_CA_RSA)]
    assert titles == [ADCS_CA_RSA]
    assert _adcs_counters(ev) == (1, 0, 0)


@pytest.mark.parametrize("derive", DERIVERS)
def test_adcs_a_template_whose_name_reads_like_esc2_is_read_by_its_real_class(derive):
    """Real row: ``template|cn=esc2-web|esc6-subca-eku``. The class is ESC6, a misconfig, not a weak template."""
    _r, ev, findings = _measure(_clean() + F["adcs_template_name_looks_esc2"](), derive)
    assert [f["title"] for f in _titles(findings, *ADCS_TEMPLATE_WEAK, ADCS_TEMPLATE_MISCONFIG)] == [
        ADCS_TEMPLATE_MISCONFIG]
    assert _adcs_counters(ev) == (0, 0, 1)


@pytest.mark.parametrize("derive", DERIVERS)
def test_adcs_a_weak_rsa_ca_ticks_the_signing_counter(derive):
    """A weak-RSA CA key is counted (before: 0 with the finding raised), on the existing counter."""
    _r, ev, findings = _measure(_clean() + F["adcs_ca_weak_rsa"](), derive)
    assert len(_titles(findings, ADCS_CA_RSA)) == 1
    assert ev["adcs_weak_signing_count"] == 1


@pytest.mark.parametrize("derive", DERIVERS)
def test_adcs_hostile_names_tick_nothing(derive):
    """The directory chooses names. A name that spells a reason, a class or a delimiter ticks no counter."""
    host = D._fam_host(193)
    rows = []
    for cn in ("reason=weak-signing-alg", "weak-signing-alg", "esc1-x", "esc3-x"):
        rows.append(CryptoEndpoint(
            id=None, host=host, port=389, protocol="ADCS", cert_pubkey_alg="RSA", cert_pubkey_size=4096,
            cert_sig_alg="sha256", service_detail="ca|cn=%s|reason=not-weak" % cn, severity="LOW",
            scanned_at=REF))
        rows.append(CryptoEndpoint(
            id=None, host=host, port=389, protocol="ADCS", service_detail="template|cn=%s|not-esc" % cn,
            severity="LOW", scanned_at=REF))
    _r, ev, findings = _measure(_clean() + rows, derive)
    assert _adcs_counters(ev) == (0, 0, 0)
    assert not _titles(findings, ADCS_CA_HASH, ADCS_CA_RSA, ADCS_TEMPLATE_MISCONFIG, *ADCS_TEMPLATE_WEAK)


@pytest.mark.parametrize("derive", DERIVERS)
def test_adcs_a_row_with_a_scan_error_is_not_identity_evidence(derive):
    """D-14: a weak-looking row that carries a scan_error counts nothing and raises no finding."""
    rows = [CryptoEndpoint(
        id=None, host=D._fam_host(194), port=389, protocol="ADCS", cert_pubkey_alg="RSA", cert_pubkey_size=1024,
        cert_sig_alg="sha1", service_detail="ca|cn=Corp-CA|reason=weak-signing-alg", severity="HIGH",
        scan_error="TIMEOUT: read timed out", scan_error_category="timeout", scanned_at=REF)]
    _r, ev, findings = _measure(_clean() + rows, derive)
    assert _adcs_counters(ev) == (0, 0, 0)
    assert not _titles(findings, ADCS_CA_HASH, ADCS_CA_RSA)


@pytest.mark.parametrize("derive", DERIVERS)
def test_adcs_one_ca_and_one_template_count_once_however_many_rows(derive):
    rows = F["adcs_ca_weak_sig"]() + F["adcs_ca_weak_sig"]() + F["adcs_esc1"]()
    rows[1].host = rows[0].host  # the same CA stored twice
    _r, ev, findings = _measure(_clean() + rows, derive)
    assert _adcs_counters(ev) == (
        len(_titles(findings, ADCS_CA_HASH, ADCS_CA_RSA)),
        len(_titles(findings, *ADCS_TEMPLATE_WEAK)),
        0,
    )
    assert ev["adcs_weak_signing_count"] == 1


def test_adcs_counters_use_the_findings_classifier():
    root = pathlib.Path(D.__file__).resolve().parents[2]
    src = root.joinpath("quirk/intelligence/evidence.py").read_text()
    assert "adcs_row_fact(" in src
    assert "in _adcs_detail" not in src
    assert not re.search(r'["\']weak-signing-alg["\']\s+in\s', src)


# ================================================================== DNSSEC (D-12, D-33)

DNSSEC_FAMILIES = [
    "dnssec_none", "dnssec_nsec", "dnssec_ds_mismatch", "dnssec_sha1_ds", "dnssec_rsasha1",
    "dnssec_rsasha1_nsec3_sha1", "dnssec_rsamd5", "dnssec_dsa", "dnssec_dsa_nsec3_sha1",
    "dnssec_rsasha1_ksk_zsk", "dnssec_rsasha256", "dnssec_scan_error", "dnssec_not_checked",
]


@pytest.mark.parametrize("derive", DERIVERS)
@pytest.mark.parametrize("family", DNSSEC_FAMILIES)
def test_dnssec_counter_equals_its_findings_over_the_family_rows(family, derive):
    _r, ev, findings = _measure(_clean() + F[family](), derive)
    assert ev["dnssec_weak_algo_count"] == len(_dnssec_findings(findings))


@pytest.mark.parametrize("derive", DERIVERS)
def test_dnssec_nsec_and_ds_mismatch_are_counted(derive):
    """Before this plan both raised a finding (MEDIUM, HIGH) and counted 0."""
    for family, severity in (("dnssec_nsec", "MEDIUM"), ("dnssec_ds_mismatch", "HIGH")):
        _r, ev, findings = _measure(_clean() + F[family](), derive)
        assert [f["severity"] for f in _dnssec_findings(findings)] == [severity]
        assert ev["dnssec_weak_algo_count"] == 1


@pytest.mark.parametrize("derive", DERIVERS)
def test_dnssec_a_ksk_and_a_zsk_of_one_zone_are_one_fact(derive):
    _r, ev, findings = _measure(_clean() + F["dnssec_rsasha1_ksk_zsk"](), derive)
    assert len(_dnssec_findings(findings)) == 1 and ev["dnssec_weak_algo_count"] == 1


@pytest.mark.parametrize("derive", DERIVERS)
def test_dnssec_two_different_conditions_of_one_zone_are_two_facts(derive):
    """The finding is one per (host, port, title): RSASHA1 and RSAMD5 in one zone are two findings."""
    rows = D._dnskey_rows(195, "RSASHA1", 5) + D._dnskey_rows(195, "RSAMD5", 1)
    _r, ev, findings = _measure(_clean() + rows, derive)
    assert len(_dnssec_findings(findings)) == 2 and ev["dnssec_weak_algo_count"] == 2


@pytest.mark.parametrize("derive", DERIVERS)
def test_dnssec_a_row_with_a_scan_error_counts_nothing(derive):
    rows = D._dnskey_rows(196, "RSASHA1", 5)
    rows[0].scan_error = "TIMEOUT: The DNS operation timed out"
    _r, ev, findings = _measure(_clean() + rows, derive)
    assert ev["dnssec_weak_algo_count"] == 0 and not _dnssec_findings(findings)


def test_dnssec_evidence_holds_no_second_list_of_weak_names():
    root = pathlib.Path(D.__file__).resolve().parents[2]
    src = root.joinpath("quirk/intelligence/evidence.py").read_text()
    assert "_DNSSEC_WEAK_ALGS" not in src
    assert "dnssec_weak_fact(" in src


@pytest.mark.parametrize("derive", DERIVERS)
def test_dnssec_nsec_now_costs_identity_points(derive):
    """The movement the new count causes, measured: a MEDIUM NSEC zone costs the dnssec weight in the
    identity subscore (before: no cost), and no HIGH ceiling (the finding is MEDIUM)."""
    base, _e, _f = _measure(_clean(), derive)
    with_nsec, ev, _f2 = _measure(_clean() + F["dnssec_nsec"](), derive)
    assert ev["dnssec_weak_algo_count"] == 1
    assert base["subscores"]["identity_trust"] == 25
    assert with_nsec["subscores"]["identity_trust"] < 25
    assert with_nsec["subscores"]["identity_trust"] == NSEC_IDENTITY_SUBSCORE


NSEC_IDENTITY_SUBSCORE = 24  # 25 -> 24: the movement, measured


def test_driver_labels_say_what_the_counters_now_count():
    """D-12 label decision: the DNSSEC counter also counts unsigned zones, SHA-1 DS, a broken chain and NSEC, and the
    AD CS signing counter also counts an undersized CA key, so neither label may say "algorithm" only."""
    _r, evidence, _f = _measure(_clean(), derive_report_findings)
    evidence = dict(evidence, dnssec_weak_algo_count=40, adcs_weak_signing_count=40)
    labels = {d["reason"] for d in compute_readiness_score(evidence)["drivers"]}
    assert "Weak DNSSEC signing or chain of trust" in labels
    assert "Weak AD CS CA key or signature" in labels
    assert "Weak DNSSEC signing algorithm" not in labels and "Weak AD CS signing algo" not in labels


@pytest.mark.parametrize("derive", DERIVERS)
def test_adcs_distinct_cas_and_templates_on_one_host_are_each_counted(derive):
    """The finding is one per CA and per template (host, port, name, kind): two CAs are two findings."""
    host = D._fam_host(197)

    def ca(cn):
        return CryptoEndpoint(
            id=None, host=host, port=389, protocol="ADCS", cert_pubkey_alg="RSA", cert_pubkey_size=1024,
            cert_sig_alg="sha256", service_detail="ca|cn=%s|reason=weak-rsa-key" % cn, severity="HIGH",
            scanned_at=REF)

    def tpl(cn):
        return CryptoEndpoint(
            id=None, host=host, port=389, protocol="ADCS", service_detail="template|cn=%s|esc1-x" % cn,
            severity="HIGH", scanned_at=REF)

    _r, ev, findings = _measure(_clean() + [ca("CA-One"), ca("CA-Two"), tpl("T-One"), tpl("T-Two")], derive)
    assert len(_titles(findings, ADCS_CA_RSA)) == 2 and len(_titles(findings, *ADCS_TEMPLATE_WEAK)) == 2
    assert _adcs_counters(ev) == (2, 2, 0)


def test_the_three_classifiers_ignore_a_row_with_a_scan_error():
    """Defence in depth under the callers' own scan_error checks (D-14, D-33)."""
    from quirk.engine.findings_evaluator import adcs_row_fact, dnssec_weak_fact, smime_row_fact
    adcs = F["adcs_ca_weak_rsa"]()[0]
    smime = F["smime_rsa_1024"]()[0]
    dnssec = F["dnssec_nsec"]()[0]
    assert adcs_row_fact(adcs) is not None and smime_row_fact(smime) is not None and dnssec_weak_fact(dnssec)
    for row in (adcs, smime, dnssec):
        row.scan_error = "TIMEOUT: x"
    assert adcs_row_fact(adcs) is None and smime_row_fact(smime) is None and dnssec_weak_fact(dnssec) is None
