"""ADCS-12 / DNSSEC-10 (Phase 276 D-04, D-10, D-21, D-24, D-30, D-31): a failed
AD CS or DNSSEC check reads as a lost check on the report AND the dashboard,
built by the one shared ``scan_error_findings`` builder.

Row contract (plans 06 and 07 emit exactly this):
  * ADCS rows carry ``adcs_scan_json["not_assessed"]`` in {all, ca-enumeration,
    template-enumeration, ca-certificate, ca-attributes, template-attributes},
    plus ``ca_cn``/``cause`` for ca-certificate, ``missing_attributes`` /
    ``lost_checks`` / ``partial_checks`` for the schema gaps, and (D-31)
    ``cause == "container-not-found"`` with ``bases`` on all /
    ca-enumeration / template-enumeration.
  * DNSSEC rows carry ``dnssec_scan_json["not_checked"]``, a list of
    ``{"check": "DS" | "NSEC", "reason": str}``.

Mutation proof (recorded in 276-02-SUMMARY.md): removing ``instance=`` from
``_evaluator_item`` turns the two-findings-on-both-surfaces tests red.
"""
from __future__ import annotations

import json

import pytest

from quirk.compliance import COMPLIANCE_MAP, UNMAPPED_TITLES
from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
from quirk.engine.findings_evaluator import (
    derive_report_findings,
    report_dedupe_key,
    scan_error_findings,
)
from quirk.intelligence.evidence import build_evidence_summary
from quirk.models import CryptoEndpoint
from tests.fixtures.divergence_rows import FAMILY_ROWS

ADCS_TITLE = "AD CS checks not completed"
DNSSEC_TITLE = "DNSSEC checks not completed"
NEW_FAMILIES = [
    "adcs_ca_not_assessed", "adcs_two_cas_not_assessed", "adcs_schema_gap",
    "adcs_ca_named_esc1_not_assessed", "adcs_container_not_found",
    "adcs_template_container_not_found", "dnssec_not_checked",
]


def _rep(rows, title):
    return [f for f in derive_report_findings(rows) if f["title"] == title]


def _dash(rows, title):
    return [f for f in derive_dashboard_finding_items(rows) if f.title == title]


def _both(rows, title):
    return _rep(rows, title), _dash(rows, title)


def _old_adcs_row(base, host="10.276.9.1"):
    return CryptoEndpoint(
        id=27690, host=host, port=389, protocol="ADCS",
        service_detail="adcs-unreachable|base=" + base, severity="LOW",
        scan_error="LDAPOperationResult: noSuchObject",
        scan_error_category="exception")


def test_new_families_registered_with_distinct_hosts():
    assert set(NEW_FAMILIES) <= set(FAMILY_ROWS)
    hosts = {}
    for name, build in FAMILY_ROWS.items():
        for host in {r.host for r in build()}:
            assert hosts.setdefault(host, name) == name, (host, name, hosts[host])


@pytest.mark.parametrize("family", [
    "adcs_ca_not_assessed", "adcs_schema_gap", "adcs_ca_named_esc1_not_assessed",
    "adcs_container_not_found", "adcs_template_container_not_found"])
def test_ca_row_reads_as_checks_not_completed(family):
    """D-04: INFO, exact title, no quantum-risk sentence, no category, the
    error text in detail, on both surfaces."""
    rows = FAMILY_ROWS[family]()
    rep, dash = _both(rows, ADCS_TITLE)
    assert len(rep) == 1 and len(dash) == 1, (rep, dash)
    f, d = rep[0], dash[0]
    assert f["severity"] == d.severity == "INFO"
    assert not f.get("quantum_risk") and not d.quantum_risk
    assert not f.get("category") and not d.category
    assert f["detail"] == rows[0].scan_error
    assert f["description"] == d.description
    assert f["recommendation"] == d.remediation
    assert f["source"] == d.source == "adcs"
    assert f.get("instance") == d.instance and d.instance
    assert "clean result" in f["description"]
    text = (f["description"] + " " + f["recommendation"]).lower()
    for word in ("safe", "passed", "is clean", "no issues"):
        assert word not in text, word
    assert "certificate" in f["recommendation"].lower() or \
        "template" in f["recommendation"].lower()


def test_ca_row_names_the_ca_and_the_lost_check():
    rows = FAMILY_ROWS["adcs_ca_not_assessed"]()
    f = _rep(rows, ADCS_TITLE)[0]
    assert "Corp-Issuing-CA" in f["description"]
    assert "Corp-Issuing-CA" in f["recommendation"]
    assert f["instance"] == "Corp-Issuing-CA"


def test_schema_gap_names_attribute_and_checks():
    f = _rep(FAMILY_ROWS["adcs_schema_gap"](), ADCS_TITLE)[0]
    assert "msPKI-RA-Signature" in f["description"]
    assert "ESC3" in f["description"] and "ESC2" in f["description"]
    assert "template" in f["recommendation"].lower()


def test_two_cas_give_two_findings_on_both_surfaces():
    """D-24: two lost CA certificates at one host:port are two findings, since
    the recommendation names the CA; report_dedupe_key is unchanged."""
    rows = FAMILY_ROWS["adcs_two_cas_not_assessed"]()
    rep, dash = _both(rows, ADCS_TITLE)
    assert sorted(f["instance"] for f in rep) == ["Corp-Issuing-CA", "Corp-Root-CA"]
    assert sorted(d.instance for d in dash) == ["Corp-Issuing-CA", "Corp-Root-CA"]
    assert len({f["recommendation"] for f in rep}) == 2
    assert report_dedupe_key("h", 389, "t", "r") == ("h", 389, "t", "r")


def test_ca_search_and_template_search_lost_give_two_findings():
    """D-24: a lost CA search beside a lost template search (old-style rows)."""
    rows = FAMILY_ROWS["adcs_two_errored_rows"]()
    rep, dash = _both(rows, ADCS_TITLE)
    assert len(rep) == 2 and len(dash) == 2, (rep, dash)
    assert sorted(f["instance"] for f in rep) == sorted(d.instance for d in dash)
    assert len({f["recommendation"] for f in rep}) == 2


def test_evaluator_item_carries_instance_and_source():
    """D-24: instance and source='adcs' reach the dashboard item."""
    d = _dash(FAMILY_ROWS["adcs_ca_not_assessed"](), ADCS_TITLE)[0]
    assert d.instance == "Corp-Issuing-CA"
    assert d.source == "adcs"


@pytest.mark.parametrize("base,lost", [
    ("CN=Enrollment Services,CN=Public Key Services,CN=Services,"
     "CN=Configuration,DC=corp,DC=example", "certificate authorities"),
    ("CN=Certificate Templates,CN=Public Key Services,CN=Services,"
     "CN=Configuration,DC=corp,DC=example", "certificate templates"),
    ("CN=Configuration,DC=corp,DC=example", "all AD CS checks"),
    ("unknown", "all AD CS checks"),
])
def test_old_rows_are_worded_from_the_base_dn(base, lost):
    """D-21: a row stored before adcs_scan_json existed gets the new wording."""
    out = scan_error_findings(_old_adcs_row(base))
    assert len(out) == 1
    assert out[0]["title"] == ADCS_TITLE
    assert lost in out[0]["description"]
    # The cause is only read from the JSON, never inferred from error text.
    assert "does not exist" not in out[0]["description"]


@pytest.mark.parametrize("family,n_bases", [
    ("adcs_container_not_found", 2), ("adcs_template_container_not_found", 1)])
def test_container_not_found_text_on_both_surfaces(family, n_bases):
    """D-31: own text under the same title, on both surfaces, one finding."""
    rows = FAMILY_ROWS[family]()
    assert len(rows) == 1
    rep, dash = _both(rows, ADCS_TITLE)
    assert len(rep) == 1 and len(dash) == 1
    f = rep[0]
    d = dash[0]
    assert f["description"] == d.description
    assert f["recommendation"] == d.remediation
    desc = f["description"]
    for base in json.loads(rows[0].adcs_scan_json)["bases"]:
        assert base in desc
    assert ("do not exist" if n_bases > 1 else "does not exist") in desc
    assert "could not run all" not in desc
    assert "AD CS may not be installed here" in desc
    assert "search base may be wrong" in desc
    assert "cannot tell which" in desc
    assert "neither a scan failure nor a clean result" in desc
    assert "scan failed" not in (desc + f["recommendation"]).lower()
    rec = f["recommendation"]
    assert "not used here" in rec
    # The scanner takes the base from the rootDSE; adcs_search_base is a
    # fallback, so "correct adcs_search_base" was advice that changes nothing.
    assert "can read CN=Public Key Services" in rec
    assert "adcs_search_base matters only when the directory does not publish" in rec
    assert "reports a hidden object as missing" in desc
    # differs from an ordinary failed search
    ordinary = scan_error_findings(
        _old_adcs_row("CN=Certificate Templates,CN=Configuration"))[0]
    assert ordinary["description"] != desc
    assert ordinary["recommendation"] != rec


def test_container_not_found_sanitises_the_base():
    row = FAMILY_ROWS["adcs_container_not_found"]()[0]
    body = json.loads(row.adcs_scan_json)
    body["bases"] = ["CN=Evil<script>alert(1)</script>,DC=x"]
    row.adcs_scan_json = json.dumps(body)
    f = scan_error_findings(row)[0]
    assert "<script>" not in f["description"]
    assert "CN=Evilalert(1),DC=x" in f["description"]


def test_container_not_found_counts_once_as_scan_error_never_assessed():
    rows = FAMILY_ROWS["adcs_container_not_found"]()
    ev = build_evidence_summary(rows, [])
    # Phase 278 D-15 (was scan_error 1): a target with no AD CS container is not a failed scan; it stays a
    # probe error and is never assessed. The test name is kept: a UAT citation may name it.
    assert ev["scan_error"]["count"] == 0
    assert ev["probe_error"]["count"] == 1
    assert ev["assessed_crypto_count"] == 0
    for key in ("adcs_weak_template_count", "adcs_misconfig_count",
                "adcs_weak_signing_count", "adcs_coverage_gap_count"):
        assert ev[key] == 0, key


def test_ca_named_esc1_ticks_no_counter():
    """D-30: a CA named ESC1-CA with a scan_error ticks no AD CS counter; the
    scan error is still counted once."""
    rows = FAMILY_ROWS["adcs_ca_named_esc1_not_assessed"]()
    ev = build_evidence_summary(rows, [])
    for key in ("adcs_weak_template_count", "adcs_misconfig_count",
                "adcs_weak_signing_count", "adcs_coverage_gap_count"):
        assert ev[key] == 0, key
    assert ev["scan_error"]["count"] == 1
    # without a scan_error the same detail is counted exactly as before
    row = CryptoEndpoint(id=27691, host="10.276.9.2", port=389, protocol="ADCS",
                         service_detail="template|cn=x|esc1-san", severity="HIGH")
    assert build_evidence_summary([row], [])["adcs_weak_template_count"] == 1


def test_hostile_ca_name_is_sanitised_everywhere():
    row = FAMILY_ROWS["adcs_ca_not_assessed"]()[0]
    body = json.loads(row.adcs_scan_json)
    body["ca_cn"] = "Evil<img src=x onerror=alert(1)>CA"
    row.adcs_scan_json = json.dumps(body)
    f = scan_error_findings(row)[0]
    for key in ("description", "recommendation", "instance"):
        assert "<img" not in f[key] and "onerror" not in f[key], key


def test_bad_json_means_no_structure():
    row = FAMILY_ROWS["adcs_ca_not_assessed"]()[0]
    row.adcs_scan_json = "{not json"
    f = scan_error_findings(row)[0]
    assert f["title"] == ADCS_TITLE


def test_dnssec_not_checked_title_on_both_surfaces():
    """D-10: DS and NSEC named; never 'Informational protocol observation'."""
    rows = FAMILY_ROWS["dnssec_not_checked"]()
    rep, dash = _both(rows, DNSSEC_TITLE)
    assert len(rep) == 1 and len(dash) == 1, (rep, dash)
    f, d = rep[0], dash[0]
    assert f["severity"] == d.severity == "INFO"
    assert not f.get("quantum_risk") and not d.quantum_risk
    assert "DS" in f["description"] and "NSEC" in f["description"]
    assert f["description"] == d.description
    assert f["recommendation"] == d.remediation
    assert "not a clean result" in f["description"]
    assert f["detail"] == rows[0].scan_error
    assert not _rep(rows, "Informational protocol observation")
    assert not _dash(rows, "Informational protocol observation")


def test_old_dnssec_error_row_gets_the_title_with_generic_wording():
    rows = FAMILY_ROWS["dnssec_scan_error"]()
    rep, dash = _both(rows, DNSSEC_TITLE)
    assert len(rep) == 1 and len(dash) == 1
    assert "DS" not in rep[0]["description"].replace("DNSSEC", "")
    assert rep[0]["description"] == dash[0].description


def test_titles_are_unmapped():
    for t in (ADCS_TITLE, DNSSEC_TITLE):
        assert t in UNMAPPED_TITLES
        assert t not in COMPLIANCE_MAP
