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


# ================================================== Task 3: what counts as an assessed identity (D-14, D-15, D-36, D-43)
# Row sets are the ones the real scanner writes (tests/test_adcs_truth_276.py drives scan_adcs_targets over a
# stand-in directory): a hand-made single row would not show the four coverage-gap rows beside a missing container.

from unittest.mock import patch  # noqa: E402

from quirk.intelligence.confidence import compute_confidence  # noqa: E402
from quirk.intelligence.evidence import EVIDENCE_SCHEMA_VERSION  # noqa: E402
from quirk.scanner import adcs_scanner  # noqa: E402
from quirk.scanner.adcs_scanner import scan_adcs_targets  # noqa: E402
from tests.test_adcs_truth_276 import (  # noqa: E402
    _NO_SUCH,
    _ScriptedConn,
    _entry,
    _fake_ldap3_module,
    _scan,
    _strong_der,
    _target,
)

ADCS_NOT_COMPLETED = "AD CS checks not completed"


def _nocert_estate():
    """Two TLS rows without a certificate: hygiene, modern TLS and agility are assessed; identity only by an
    identity protocol (certs_observed stays 0)."""
    return [CryptoEndpoint(id=None, host="t%d.example" % i, port=443, protocol="TLS", tls_version="TLSv1.3",
                           tls_supported_versions="TLSv1.3", cipher_suite="TLS_AES_256_GCM_SHA384",
                           scanned_at=REF) for i in range(2)]


def _rehost(rows, host):
    for r in rows:
        r.host = host
    return rows


def _rows_no_container(host="adcs-a"):
    return _rehost(_scan(_ScriptedConn(ca_result=_NO_SUCH, tpl_result=_NO_SUCH)), host)


def _rows_one_container_missing(host="adcs-a"):
    tpl = [{"type": "searchResEntry", "dn": "CN=T",
            "raw_attributes": {"cn": [b"T"], "msPKI-Certificate-Name-Flag": [b"1"],
                               "pKIExtendedKeyUsage": [b"1.3.6.1.5.5.7.3.2"]}}]
    return _rehost(_scan(_ScriptedConn(tpl=tpl, ca_result=_NO_SUCH)), host)


def _rows_bind_refused(host="adcs-a"):
    with patch.object(adcs_scanner, "LDAP3_AVAILABLE", True), \
         patch.object(adcs_scanner, "ldap3", _fake_ldap3_module(), create=True), \
         patch.object(adcs_scanner, "_bind_and_query", side_effect=RuntimeError("refused")):
        rows = scan_adcs_targets([_target()], timeout=5)
    return _rehost(rows, host)


def _rows_read_refused(host="adcs-a"):
    return _rehost(_scan(_ScriptedConn(ca_exc=RuntimeError("read failed"), tpl_exc=RuntimeError("read failed"))),
                   host)


def _rows_healthy(host="adcs-b"):
    return _rehost(_scan(_ScriptedConn(ca=[_entry("GoodCA", cACertificate=[_strong_der()])])), host)


def _full(rows, derive):
    result, ev, findings = _measure(rows, derive)
    return result, ev, findings


def _gap_rows(rows):
    return [r for r in rows if (r.service_detail or "").startswith("coverage-gap|")]


def test_scanner_row_sets_have_the_shape_the_tests_rely_on():
    rows = _rows_no_container()
    errs = [r for r in rows if r.scan_error]
    assert len(errs) == 1 and len(_gap_rows(rows)) == 4
    assert json.loads(errs[0].adcs_scan_json)["cause"] == "container-not-found"
    healthy = _rows_healthy()
    assert not [r for r in healthy if r.scan_error] and len(_gap_rows(healthy)) == 4
    bind = _rows_bind_refused()
    assert len([r for r in bind if r.scan_error]) == 1 and len(_gap_rows(bind)) == 0
    assert len([r for r in _rows_read_refused() if r.scan_error]) == 2


@pytest.mark.parametrize("derive", DERIVERS)
def test_container_absent_only_identity_target_is_not_assessed(derive):
    """Only identity target without an AD CS container: Identity is not assessed (before: 25 of 25 with the gap
    rows charged), the INFO finding is still raised, the gap rows cost nothing."""
    result, ev, findings = _full(_nocert_estate() + _rows_no_container(), derive)
    assert ev["certificate_observations"]["certs_observed"] == 0
    assert result["subscores"]["identity_trust"] is None
    assert ev["adcs_coverage_gap_count"] == 0 and ev["adcs_not_assessed_count"] == 5
    assert [f for f in findings if f["title"] == ADCS_NOT_COMPLETED]
    base, _e, _f = _full(_nocert_estate(), derive)
    assert result["score"] == base["score"] and result["computed_score"] == base["computed_score"]
    assert result["subscores"] == base["subscores"]


@pytest.mark.parametrize("derive", DERIVERS)
def test_container_absent_target_is_no_scan_error_but_still_a_probe_error(derive):
    """D-15: not a scan failure (not in the scan_error count the penalty reads), still a probe error."""
    result, ev, _f = _full(_nocert_estate() + _rows_no_container(), derive)
    base, base_ev, _bf = _full(_nocert_estate(), derive)
    assert ev["scan_error"]["count"] == 0
    assert ev["probe_error"]["count"] == 1 and base_ev["probe_error"]["count"] == 0
    assert ev["totals"]["endpoints"] == 7 and ev["protocol_counts"]["ADCS"] == 5
    assert ev["assessable_endpoint_count"] == base_ev["assessable_endpoint_count"]
    assert result["subscores"]["hygiene"] == base["subscores"]["hygiene"]
    assert result["subscores"]["modern_tls"] == base["subscores"]["modern_tls"]


@pytest.mark.parametrize("derive", DERIVERS)
def test_container_absent_alone_scores_nothing(derive):
    """Nothing else observed: no domain was assessed, the score is not 100 and not a penalty."""
    rows = _rows_no_container()
    ev = build_evidence_summary(rows, derive(rows), reference_utc=REF)
    result = compute_readiness_score(ev)
    assert result["domains_assessed"] == 0 and result["score"] is None


@pytest.mark.parametrize("derive", DERIVERS)
def test_container_missing_one_of_two_stays_assessed_and_charged_as_today(derive):
    rows = _rows_one_container_missing()
    assert [json.loads(r.adcs_scan_json)["not_assessed"] for r in rows if r.scan_error] == ["ca-enumeration"]
    result, ev, findings = _full(_nocert_estate() + rows, derive)
    assert result["subscores"]["identity_trust"] is not None
    assert ev["adcs_coverage_gap_count"] == 4 and ev["adcs_not_assessed_count"] == 1
    # charged as today (D-43): only an ABSENT directory root waives the row
    assert ev["scan_error"]["count"] == 1 and ev["probe_error"]["count"] == 1
    assert [f for f in findings if f["title"] == ADCS_NOT_COMPLETED]


@pytest.mark.parametrize("derive", DERIVERS)
def test_bind_refused_keeps_its_penalty_and_is_not_identity_evidence(derive):
    result, ev, findings = _full(_nocert_estate() + _rows_bind_refused(), derive)
    assert ev["scan_error"]["count"] == 1 and ev["probe_error"]["count"] == 1
    assert ev["adcs_not_assessed_count"] == 1
    assert result["subscores"]["identity_trust"] is None
    assert [f for f in findings if f["title"] == ADCS_NOT_COMPLETED]


@pytest.mark.parametrize("derive", DERIVERS)
def test_read_refused_keeps_its_penalty_and_is_not_identity_evidence(derive):
    """Both reads failed: two scan errors count and the target assessed nothing; its four gap rows are not
    waived, because only an ABSENT container waives them (D-43)."""
    result, ev, _f = _full(_nocert_estate() + _rows_read_refused(), derive)
    assert ev["scan_error"]["count"] == 2
    assert ev["adcs_not_assessed_count"] == 6 and ev["adcs_coverage_gap_count"] == 4
    assert result["subscores"]["identity_trust"] is None


@pytest.mark.parametrize("derive", DERIVERS)
def test_healthy_target_with_only_gap_rows_stays_assessed(derive):
    result, ev, findings = _full(_nocert_estate() + _rows_healthy(), derive)
    assert ev["adcs_not_assessed_count"] == 0 and ev["adcs_coverage_gap_count"] == 4
    assert result["subscores"]["identity_trust"] is not None
    assert not [f for f in findings if f["title"] == ADCS_NOT_COMPLETED]


@pytest.mark.parametrize("derive", DERIVERS)
def test_mixed_estate_absent_target_beside_a_healthy_kerberos_target_costs_nothing(derive):
    """Another source (Kerberos) makes Identity assessed; the absent target's four gaps and error row cost
    nothing: score and subscores equal the Kerberos target alone."""
    kerb = F["kerberos_aes256_only"]
    alone, ev_alone, _f = _full(_nocert_estate() + kerb(), derive)
    mixed, ev, _f2 = _full(_nocert_estate() + kerb() + _rows_no_container(), derive)
    assert alone["subscores"]["identity_trust"] is not None
    assert mixed["score"] == alone["score"] and mixed["computed_score"] == alone["computed_score"]
    assert mixed["subscores"] == alone["subscores"]
    assert ev["adcs_coverage_gap_count"] == ev_alone["adcs_coverage_gap_count"] == 0
    assert ev["scan_error"]["count"] == ev_alone["scan_error"]["count"] == 0


@pytest.mark.parametrize("derive", DERIVERS)
def test_mixed_estate_second_healthy_adcs_target_keeps_its_own_gaps(derive):
    """A healthy AD CS target beside the absent one: its own four gaps are charged, the absent one's are not,
    whatever the row order."""
    kerb = F["kerberos_aes256_only"]
    without, ev_without, _f = _full(_nocert_estate() + kerb() + _rows_healthy("adcs-b"), derive)
    mixed, ev, _f2 = _full(_nocert_estate() + kerb() + _rows_healthy("adcs-b") + _rows_no_container("adcs-a"),
                           derive)
    assert ev["adcs_coverage_gap_count"] == ev_without["adcs_coverage_gap_count"] == 4
    assert mixed["score"] == without["score"] and mixed["subscores"] == without["subscores"]
    reordered = (_nocert_estate() + kerb() + list(reversed(_rows_no_container("adcs-a")))
                 + _rows_healthy("adcs-b"))
    again, ev2, _f3 = _full(reordered, derive)
    assert ev2["adcs_coverage_gap_count"] == 4 and again["subscores"] == mixed["subscores"]
    assert ev2["adcs_not_assessed_count"] == ev["adcs_not_assessed_count"]


@pytest.mark.parametrize("derive", DERIVERS)
def test_container_absent_cause_is_read_from_the_json_never_from_the_text(derive):
    """An error row whose TEXT says noSuchObject but whose JSON has no cause is an ordinary failure."""
    rows = _rows_bind_refused()
    rows[0].scan_error = "the directory reported no such object (noSuchObject)"
    _r, ev, _f = _full(_nocert_estate() + rows, derive)
    assert ev["scan_error"]["count"] == 1


@pytest.mark.parametrize("derive", DERIVERS)
def test_unreadable_json_on_an_error_row_is_not_assessed_for_that_row_only(derive):
    """A broken scan JSON cannot say which areas failed: the row itself is not evidence, the target's gap rows
    stay (nothing says nothing was assessed) and it keeps its scan-error charge."""
    rows = _rows_healthy("adcs-c")
    broken = CryptoEndpoint(
        id=None, host="adcs-c", port=38910, protocol="ADCS", service_detail="adcs-unreachable|base=x",
        severity="LOW", scan_error="LDAPOperationResult: noSuchObject", scan_error_category="exception",
        adcs_scan_json="{not json", scanned_at=REF)
    _r, ev, _f = _full(_nocert_estate() + rows + [broken], derive)
    assert ev["adcs_not_assessed_count"] == 1 and ev["adcs_coverage_gap_count"] == 4
    assert ev["scan_error"]["count"] == 1


@pytest.mark.parametrize("derive", DERIVERS)
def test_container_absent_gap_finding_is_info_and_scores_nothing_by_itself(derive):
    _r, ev, findings = _full(_nocert_estate() + _rows_no_container(), derive)
    gap = [f for f in findings if f.get("category") == "coverage_gap"]
    assert gap and all(f["severity"] == "INFO" for f in gap)
    assert ev["adcs_coverage_gap_count"] == 0


def test_identity_assessed_subtracts_the_adcs_rows_that_assessed_nothing():
    from quirk.intelligence.scoring import _identity_assessed
    cert_obs = {"certs_observed": 0}
    assert _identity_assessed(cert_obs, {"ADCS": 5}) is True
    assert _identity_assessed(cert_obs, {"ADCS": 5}, adcs_not_assessed=5) is False
    assert _identity_assessed(cert_obs, {"ADCS": 5}, adcs_not_assessed=9) is False  # floored at 0
    assert _identity_assessed(cert_obs, {"ADCS": 5}, adcs_not_assessed=1) is True
    assert _identity_assessed(cert_obs, {"ADCS": 1, "KERBEROS": 1}, adcs_not_assessed=1) is True


def test_evidence_schema_version_names_the_new_field():
    assert EVIDENCE_SCHEMA_VERSION == "1.9.0"
    _r, ev, _f = _measure(_clean(), derive_report_findings)
    assert ev["adcs_not_assessed_count"] == 0 and ev["evidence_schema_version"] == "1.9.0"


@pytest.mark.parametrize("derive", DERIVERS)
def test_container_absent_target_still_lowers_confidence_through_probe_error(derive):
    base = compute_confidence(_measure(_nocert_estate(), derive)[1])
    absent = compute_confidence(_measure(_nocert_estate() + _rows_no_container(), derive)[1])
    assert absent["confidence_score"] <= base["confidence_score"]
    assert absent != base


# ---------------------------------------------------------------- Task 3 correction: facts are always evidence
# The scanner writes findings as it reads, so an enumeration error row can stand for a search that broke off
# part-way (it carries entries_read). Only error rows and coverage-gap rows can assess nothing.

from tests.test_adcs_truth_276 import _weak_der  # noqa: E402

_TPL_ESC1 = [{"type": "searchResEntry", "dn": "CN=T", "raw_attributes": {
    "cn": [b"T"], "msPKI-Certificate-Name-Flag": [b"1"], "pKIExtendedKeyUsage": [b"1.3.6.1.5.5.7.3.2"]}}]


def _rows_facts_then_both_fail(host="adcs-a"):
    """A weak CA and an ESC1 template were read, then both searches broke off (entries_read 1 each)."""
    return _rehost(_scan(_ScriptedConn(
        ca=[_entry("WeakCA", cACertificate=[_weak_der()])], tpl=_TPL_ESC1,
        ca_exc=RuntimeError("x"), tpl_exc=RuntimeError("y"))), host)


def _rows_strong_ca_then_both_fail(host="adcs-a"):
    return _rehost(_scan(_ScriptedConn(
        ca=[_entry("GoodCA", cACertificate=[_strong_der()])],
        ca_exc=RuntimeError("x"), tpl_exc=RuntimeError("y"))), host)


def _set_entries_read(rows, value):
    for r in rows:
        if r.scan_error:
            data = json.loads(r.adcs_scan_json)
            data["entries_read"] = value
            r.adcs_scan_json = json.dumps(data)
    return rows


@pytest.mark.parametrize("derive", DERIVERS)
def test_container_facts_found_then_both_searches_fail_keeps_identity_assessed_and_charged(derive):
    rows = _rows_facts_then_both_fail()
    assert [json.loads(r.adcs_scan_json).get("entries_read") for r in rows if r.scan_error] == [1, 1]
    result, ev, findings = _full(_nocert_estate() + rows, derive)
    assert result["subscores"]["identity_trust"] is not None
    assert ev["adcs_weak_signing_count"] == 1 and ev["adcs_weak_template_count"] == 1
    assert ev["scan_error"]["count"] == 2 and ev["adcs_coverage_gap_count"] == 4
    assert _titles(findings, ADCS_CA_HASH, ADCS_CA_RSA) and _titles(findings, *ADCS_TEMPLATE_WEAK)
    no_errors = [r for r in rows if not r.scan_error]
    without, _e, _f = _full(_nocert_estate() + no_errors, derive)
    assert result["score"] <= without["score"], (result["score"], without["score"])
    assert result["subscores"]["identity_trust"] <= without["subscores"]["identity_trust"]


@pytest.mark.parametrize("derive", DERIVERS)
def test_container_partial_read_without_a_bad_entry_is_still_assessed(derive):
    rows = _rows_strong_ca_then_both_fail()
    result, ev, _f = _full(_nocert_estate() + rows, derive)
    assert result["subscores"]["identity_trust"] is not None
    assert ev["adcs_not_assessed_count"] == 2 and ev["scan_error"]["count"] == 2


@pytest.mark.parametrize("derive", DERIVERS)
def test_container_both_fail_with_entries_read_zero_and_only_gaps_is_not_assessed(derive):
    rows = _set_entries_read(_rows_read_refused(), 0)
    result, ev, _f = _full(_nocert_estate() + rows, derive)
    assert result["subscores"]["identity_trust"] is None
    assert ev["adcs_not_assessed_count"] == 6 and ev["scan_error"]["count"] == 2


@pytest.mark.parametrize("derive", DERIVERS)
@pytest.mark.parametrize("hostile", [True, False, -3, "9", 1.5, [1], {"a": 1}, None, "not a number"])
def test_container_hostile_entries_read_counts_as_zero(derive, hostile):
    rows = _set_entries_read(_rows_read_refused(), hostile)
    result, ev, _f = _full(_nocert_estate() + rows, derive)
    assert result["subscores"]["identity_trust"] is None
    assert ev["adcs_not_assessed_count"] == 6


@pytest.mark.parametrize("derive", DERIVERS)
def test_container_entries_read_above_zero_alone_makes_the_target_assessed(derive):
    rows = _set_entries_read(_rows_read_refused(), 3)
    result, ev, _f = _full(_nocert_estate() + rows, derive)
    assert result["subscores"]["identity_trust"] is not None
    assert ev["adcs_not_assessed_count"] == 2


@pytest.mark.parametrize("derive", DERIVERS)
def test_container_absent_plus_an_unrelated_fact_row_is_not_absent(derive):
    """The same host:port also reported a weak CA (several scans merged): the charging side is chosen, so the
    gap rows and the error row are charged as before and the fact row is evidence."""
    fact_rows = [r for r in _rows_facts_then_both_fail() if not r.scan_error and not (r.service_detail or "").startswith("coverage-gap")]
    rows = _rows_no_container() + fact_rows
    result, ev, _f = _full(_nocert_estate() + rows, derive)
    assert result["subscores"]["identity_trust"] is not None
    assert ev["adcs_coverage_gap_count"] == 4 and ev["scan_error"]["count"] == 1
    assert ev["adcs_weak_signing_count"] == 1
    assert ev["adcs_not_assessed_count"] == 1  # the error row only: the gap rows are beside a fact


@pytest.mark.parametrize("derive", DERIVERS)
def test_container_absent_plus_another_error_on_the_target_is_not_absent(derive):
    rows = _rows_no_container() + [r for r in _rows_bind_refused() if r.scan_error]
    _r, ev, _f = _full(_nocert_estate() + rows, derive)
    assert ev["scan_error"]["count"] == 2 and ev["adcs_coverage_gap_count"] == 4


@pytest.mark.parametrize("derive", DERIVERS)
def test_container_state_does_not_depend_on_row_order_or_duplicates(derive):
    base = _rows_no_container()
    variants = [base, list(reversed(base)), base + [base[0]], [base[0]] + base]
    seen = set()
    for rows in variants:
        _r, ev, _f = _full(_nocert_estate() + rows, derive)
        seen.add((ev["scan_error"]["count"], ev["adcs_coverage_gap_count"], ev["assessable_endpoint_count"]))
    assert seen == {(0, 0, 2)}
    mixed = _rows_facts_then_both_fail()
    sigs = set()
    for rows in (mixed, list(reversed(mixed))):
        r, ev, _f = _full(_nocert_estate() + rows, derive)
        sigs.add((r["score"], ev["adcs_not_assessed_count"], ev["scan_error"]["count"]))
    assert len(sigs) == 1


# ============================================ Task 4 (D-58): an S/MIME certificate is identified by fingerprint
# A serial is unique only per issuer, and one LDAP server is one host:port, so two users' certificates from two
# issuers can share a serial. The DN, serial and expiry in the detail are chosen by the directory.

import datetime as _dt  # noqa: E402
import hashlib  # noqa: E402

from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from cryptography.x509.oid import NameOID  # noqa: E402

from quirk.engine.findings_evaluator import smime_row_fact  # noqa: E402
from quirk.scanner import smime_scanner  # noqa: E402
from quirk.scanner.smime_scanner import scan_smime_targets  # noqa: E402
from types import SimpleNamespace  # noqa: E402

SMIME_TITLES = (SMIME_HASH, SMIME_RSA, SMIME_EXPIRED)


def _der(cn, serial=1, bits=1024, expired=False, sig=hashes.SHA256()):
    """A self-signed certificate, generated in memory (no key ever touches the repo tree)."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=bits)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    now = _dt.datetime.now(_dt.timezone.utc)
    start = now - _dt.timedelta(days=800 if expired else 10)
    end = now - _dt.timedelta(days=5) if expired else now + _dt.timedelta(days=3000)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(serial).not_valid_before(start).not_valid_after(end).sign(key, sig))
    return cert.public_bytes(serialization.Encoding.DER)


def _ldap_entry(dn, **attrs):
    return {"type": "searchResEntry", "dn": dn, "raw_attributes": {k: [v] for k, v in attrs.items()}}


def _scan_smime(entries):
    with patch.object(smime_scanner, "LDAP3_AVAILABLE", True), \
         patch.object(smime_scanner, "_bind_and_search", return_value=iter(entries)):
        return scan_smime_targets([SimpleNamespace(host="smime-d58", port=38900, realm="QUIRK.LAB")], timeout=5)


def _smime_equal(ev, findings):
    assert _smime_counters(ev) == (
        len(_titles(findings, SMIME_HASH)), len(_titles(findings, SMIME_RSA)), len(_titles(findings, SMIME_EXPIRED)))
    return sum(_smime_counters(ev))


def test_scanner_writes_the_fingerprint_and_replaces_the_separator_in_the_dn():
    der = _der("alice")
    (row,) = _scan_smime([_ldap_entry("uid=a|serial=beef|attr=y|expired=true,ou=p", userCertificate=der)])
    body = json.loads(row.smime_scan_json)
    assert body["fingerprint_sha256"] == hashlib.sha256(der).hexdigest()
    assert re.fullmatch(r"[0-9a-f]{64}", body["fingerprint_sha256"])
    assert row.service_detail == "uid=a/serial=beef/attr=y/expired=true,ou=p|attr=userCertificate|serial=1"


@pytest.mark.parametrize("derive", DERIVERS)
def test_smime_two_issuers_with_the_same_serial_are_two_findings_and_count_two(derive):
    """Through the real scanner: two self-signed RSA-1024 certificates, serial 1 each, two users, one server."""
    rows = _scan_smime([_ldap_entry("uid=alice,ou=p", userCertificate=_der("issuer-a")),
                        _ldap_entry("uid=bob,ou=p", userCertificate=_der("issuer-b"))])
    assert len(rows) == 2 and {json.loads(r.smime_scan_json)["serial"] for r in rows} == {"1"}
    assert len({json.loads(r.smime_scan_json)["fingerprint_sha256"] for r in rows}) == 2
    _r, ev, findings = _measure(_clean() + rows, derive)
    assert len(_titles(findings, *SMIME_TITLES)) == 2 and _smime_equal(ev, findings) == 2


@pytest.mark.parametrize("derive", DERIVERS)
def test_smime_the_same_certificate_twice_is_one_finding_and_counts_one(derive):
    der = _der("shared")
    rows = _scan_smime([_ldap_entry("uid=alice,ou=p", userCertificate=der, userSMIMECertificate=der),
                        _ldap_entry("uid=bob,ou=p", userCertificate=der)])
    assert len(rows) == 3
    _r, ev, findings = _measure(_clean() + rows, derive)
    assert len(_titles(findings, *SMIME_TITLES)) == 1 and _smime_equal(ev, findings) == 1


@pytest.mark.parametrize("derive", DERIVERS)
def test_smime_a_hostile_dn_decides_neither_serial_nor_expiry_through_the_scanner(derive):
    rows = _scan_smime([_ldap_entry("uid=x|serial=beef|attr=y|expired=true,ou=p", userCertificate=_der("x", serial=7))])
    fact = smime_row_fact(rows[0])
    assert fact.serial == "7" and fact.expired is False and fact.primary == "weak_rsa"
    _r, ev, findings = _measure(_clean() + rows, derive)
    assert _smime_counters(ev) == (0, 1, 0) and _smime_equal(ev, findings) == 1


def test_smime_an_expired_certificate_is_still_read_as_expired():
    rows = _scan_smime([_ldap_entry("uid=old,ou=p", userCertificate=_der("old", bits=2048, expired=True))])
    fact = smime_row_fact(rows[0])
    assert fact.expired and fact.primary == "expired" and fact.key[2].startswith("sha256:")


def _old_row(detail, **kw):
    row = D._smime_row(D._fam_host(181), "userCertificate", "x", "RSA", 1024, "sha256", "HIGH", ["weak-rsa-key"])
    row.service_detail = detail
    row.smime_scan_json = kw.get("json", None)
    return row


@pytest.mark.parametrize("detail,serial,expired", [
    ("uid=x|serial=beef|attr=a|expired=true,ou=p|attr=userCertificate|serial=5a", "5a", False),
    ("uid=x|attr=a|serial=beef,ou=p|attr=userCertificate|serial=5a|expired=true", "5a", True),
    ("CN=alice|attr=userCertificate|serial=5A|expired=true", "5a", True),
    ("CN=alice|attr=userCertificate|serial=5a|notexpired=true", "5a", False),
    ("CN=alice|attr=userCertificate|serial=5a|expired=truely", "5a", False),
    ("CN=expired=true|attr=userCertificate|serial=5a", "5a", False),
    # no "|attr=" (hand-built or pushed): whole detail, first serial token, exact expired token (pinned)
    ("CN=alice|serial=aa|serial=bb|expired=true", "aa", True),
    ("CN=alice|serial=aa|x-expired=true", "aa", False),
    ("CN=alice", "", False),
])
def test_smime_serial_and_expiry_come_from_the_tokens_after_the_last_attr(detail, serial, expired):
    row = _old_row(detail)
    row.cert_pubkey_size = 1024
    fact = smime_row_fact(row)
    assert fact.serial == serial and fact.expired is expired


def test_smime_old_rows_without_a_fingerprint_group_by_serial_as_before():
    a, b, c = (D._smime_row(D._fam_host(182), attr, ser, "RSA", 1024, "sha256", "HIGH", ["weak-rsa-key"])
               for attr, ser in (("userCertificate", "7"), ("userSMIMECertificate", "7"), ("userCertificate", "8")))
    assert smime_row_fact(a).key == smime_row_fact(b).key != smime_row_fact(c).key
    assert smime_row_fact(a).key[2] == "serial:7"


_HOSTILE_JSON = [
    None, "", " ", "{", "[]", "[1]", "null", "7", '"x"', "true", "{}", '{"fingerprint_sha256": null}',
    '{"fingerprint_sha256": 5}', '{"fingerprint_sha256": ["a"]}', '{"fingerprint_sha256": {"a": 1}}',
    '{"fingerprint_sha256": "%s"}' % ("A" * 64), '{"fingerprint_sha256": "%s"}' % ("a" * 63),
    '{"fingerprint_sha256": "%s"}' % ("a" * 65), '{"fingerprint_sha256": "%s"}' % ("g" * 64),
    '{"fingerprint_sha256": "%s\\n"}' % ("a" * 64), '{"fingerprint_sha256": " %s"}' % ("a" * 64),
    "[" * 100000, '{"a":' * 50000, '{"fingerprint_sha256": "%s", "pad": "%s"}' % ("a" * 64, "x" * 70000),
    b"bytes", 12, ["list"],
]


@pytest.mark.parametrize("hostile", _HOSTILE_JSON)
def test_smime_hostile_json_is_ignored_and_the_serial_key_is_used(hostile):
    row = D._smime_row(D._fam_host(183), "userCertificate", "5b", "RSA", 1024, "sha256", "HIGH", ["weak-rsa-key"])
    row.smime_scan_json = hostile
    fact = smime_row_fact(row)
    assert fact is not None and fact.key[2] == "serial:5b"


def test_smime_the_two_key_forms_cannot_collide():
    fp = "d" * 64
    by_fp = D._smime_row(D._fam_host(184), "userCertificate", "1", "RSA", 1024, "sha256", "HIGH", [], fingerprint=fp)
    by_serial = D._smime_row(D._fam_host(184), "userCertificate", "sha256:" + fp, "RSA", 1024, "sha256", "HIGH", [])
    assert smime_row_fact(by_fp).key != smime_row_fact(by_serial).key


@pytest.mark.parametrize("derive", DERIVERS)
@pytest.mark.parametrize("family", ["smime_two_issuers_same_serial", "smime_same_certificate_two_users",
                                    "smime_hostile_dn_tokens"])
def test_smime_d58_families_counters_equal_findings(family, derive):
    _r, ev, findings = _measure(_clean() + F[family](), derive)
    n = _smime_equal(ev, findings)
    assert n == {"smime_two_issuers_same_serial": 2, "smime_same_certificate_two_users": 1,
                 "smime_hostile_dn_tokens": 1}[family]


@pytest.mark.parametrize("derive", DERIVERS)
@pytest.mark.parametrize("order", [(0, 1, 2), (2, 1, 0), (1, 0, 2), (1, 2, 0)])
def test_smime_rows_of_one_serial_key_that_disagree_report_the_most_severe_reason_in_any_order(derive, order):
    """Serial fallback only: weak hash, weak key and expired under one (host, port, serial)."""
    host = D._fam_host(185)
    rows = [D._smime_row(host, "userCertificate", "9", "RSA", 2048, "sha256", "MEDIUM", ["expired"], expired=True),
            D._smime_row(host, "userCertificate", "9", "RSA", 1024, "sha256", "HIGH", ["weak-rsa-key"]),
            D._smime_row(host, "userCertificate", "9", "RSA", 2048, "sha1", "HIGH", ["weak-signing-alg"])]
    rows = [rows[i] for i in order]
    _r, ev, findings = _measure(_clean() + rows, derive)
    (finding,) = _titles(findings, *SMIME_TITLES)
    assert finding["title"] == SMIME_HASH and _smime_counters(ev) == (1, 0, 0)
    mid = [r for r in rows if r.cert_pubkey_size == 1024 or r.service_detail.endswith("expired=true")]
    _r, ev, findings = _measure(_clean() + mid, derive)
    (finding,) = _titles(findings, *SMIME_TITLES)
    assert finding["title"] == SMIME_RSA and _smime_counters(ev) == (0, 1, 0)


def test_smime_classifier_and_representative_helpers_are_the_ones_the_counter_uses():
    src = pathlib.Path(D.__file__).resolve().parents[2].joinpath("quirk/intelligence/evidence.py").read_text()
    assert "smime_row_fact(" in src and "smime_representatives(" in src


@pytest.mark.parametrize("derive", DERIVERS)
def test_smime_instance_is_the_dn_before_the_last_attr_and_unchanged_for_an_ordinary_dn(derive):
    """Instance is stored finding identity: an ordinary DN reads exactly as before; a DN holding "|attr=" is
    read up to the scanner's own (last) "|attr=", not cut at its first."""
    ordinary = D._smime_row(D._fam_host(186), "userCertificate", "5c", "RSA", 1024, "sha256", "HIGH", [],
                            dn="CN=alice,OU=Users,DC=corp,DC=example")
    hostile = D._smime_row(D._fam_host(187), "userCertificate", "5d", "RSA", 1024, "sha256", "HIGH", [],
                           dn="uid=x|attr=y,ou=p")
    old_style = D._smime_row(D._fam_host(188), "userCertificate", "5e", "RSA", 1024, "sha256", "HIGH", [])
    old_style.service_detail = "CN=bare|serial=5e"  # no "|attr=": cut at the first "|serial=" as before
    _r, _e, findings = _measure(_clean() + [ordinary, hostile, old_style], derive)
    instances = {f["host"]: f.get("instance") for f in _titles(findings, *SMIME_TITLES)}
    assert instances[ordinary.host] == "CN=alice,OU=Users,DC=corp,DC=example"
    assert "ou=p" in (instances[hostile.host] or "") and "uid=x" in (instances[hostile.host] or "")
    assert instances[old_style.host] == "CN=bare"


@pytest.mark.parametrize("derive", DERIVERS)
def test_smime_one_certificate_for_two_users_names_the_same_instance_in_any_row_order(derive):
    rows = F["smime_same_certificate_two_users"]()
    instances = set()
    for order in (rows, list(reversed(rows))):
        _r, _e, findings = _measure(_clean() + list(order), derive)
        (finding,) = _titles(findings, *SMIME_TITLES)
        instances.add(finding.get("instance"))
    assert len(instances) == 1


def test_smime_the_same_row_object_passed_twice_is_one_certificate():
    row = CryptoEndpoint(
        host="ldap.example", port=389, protocol="SMIME", cert_pubkey_alg="RSA", cert_pubkey_size=1024,
        cert_sig_alg="sha256", service_detail="CN=a|attr=userCertificate|serial=1",
    )
    assert len(derive_report_findings([row, row])) == 1
    assert build_evidence_summary([row, row], [])["smime_weak_key_count"] == 1


def test_adcs_gap_finding_does_not_claim_a_charge_for_a_directory_without_ad_cs():
    gap = CryptoEndpoint(
        host="dc.example", port=389, protocol="ADCS",
        service_detail="coverage-gap|ESC4|reason=not-ldap-observable",
    )
    (finding,) = derive_report_findings([gap])
    assert finding["description"].endswith(
        "The gap counts in the identity score only where AD CS is installed."
    )
