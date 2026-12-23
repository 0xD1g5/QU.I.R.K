"""DETECT-10 (Phase 265 D-09, RESEARCH Pattern 4): the operator is told which
target hosts the email scanner did not probe, on the report AND the dashboard.

265-06 makes run_scan.py append one ADVISORY row (pseudo-host
``email-scanner``, port 0, ``scan_error_category="email_hosts_not_probed"``)
when some host in ``targets`` was not in the email host list. This plan builds
the finding that row raises: one INFO ``coverage_gap`` notice titled "Email
scanner did not probe some target hosts", whose description is the row's
scan_error text.

Pattern 4: an ``evaluate_endpoints`` ADVISORY branch would reach the report
only, so the notice is built in ``scan_error_findings`` (the one builder both
surfaces call, 256 D-15). The category is advisory-only (a configuration limit
of the scan, not a failed probe), so it neither ticks ``probe_error`` nor
lowers confidence; it is kept OUT of COVERAGE_SKIP_ADVISORY_CATEGORIES (which
the dashboard hides) and LIVENESS_PREPASS_CATEGORIES (which yield nothing).

Copy rule (UI-SPEC): these hosts are "not probed", never safe/clean/passed.

Mutation proof (recorded in 265-03-SUMMARY.md): removing the
``scan_error_findings`` branch turns the both-surfaces cases red.
"""
from __future__ import annotations

import pytest

from quirk.compliance import COMPLIANCE_MAP, UNMAPPED_TITLES
from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
from quirk.engine.findings_evaluator import (
    COVERAGE_SKIP_ADVISORY_CATEGORIES,
    derive_report_findings,
    scan_error_findings,
)
from quirk.intelligence.confidence import compute_confidence
from quirk.intelligence.evidence import build_evidence_summary
from quirk.models import CryptoEndpoint
from quirk.scanner.target_outcome import (
    ADVISORY_ONLY_ERROR_CATEGORIES,
    LIVENESS_PREPASS_CATEGORIES,
    is_advisory_only_error_row,
)

TITLE = "Email scanner did not probe some target hosts"
CATEGORY = "email_hosts_not_probed"
ERROR = (
    "2 target host(s) were not probed for mail: 10.0.0.5, 10.0.0.6. None of "
    "their scanned ports answered, so the email scanner had no evidence they "
    "are live. To probe a mail-only host, add its mail ports 25, 465, 587, "
    "143, 993, 110 and 995 to scan.ports_tls."
)
RECOMMENDATION = (
    "Add the mail ports to scan.ports_tls for any host that should be checked "
    "for mail, then re-scan."
)


def _advisory():
    return CryptoEndpoint(id=26531, host="email-scanner", port=0,
                          protocol="ADVISORY", scan_error=ERROR,
                          scan_error_category=CATEGORY)


def _companion():
    return CryptoEndpoint(
        id=26532, host="10.265.3.9", port=443, protocol="TLS",
        tls_version="TLSv1.3", tls_supported_versions="TLSv1.3",
        cert_subject="CN=ok.example", cert_issuer="CN=Real CA",
        cert_pubkey_alg="RSA", cert_pubkey_size=2048, chain_verified=True,
    )


def test_category_is_advisory_only_and_visible_on_both_surfaces():
    assert CATEGORY in ADVISORY_ONLY_ERROR_CATEGORIES
    assert CATEGORY not in COVERAGE_SKIP_ADVISORY_CATEGORIES
    assert CATEGORY not in LIVENESS_PREPASS_CATEGORIES
    assert is_advisory_only_error_row(_advisory()) is True


def test_scan_error_findings_builds_one_info_coverage_gap():
    out = scan_error_findings(_advisory())
    assert len(out) == 1, out
    f = out[0]
    assert f["severity"] == "INFO"
    assert f["category"] == "coverage_gap"
    assert f["title"] == TITLE
    assert f["description"] == ERROR
    assert f["recommendation"] == RECOMMENDATION
    assert f["host"] == "email-scanner"
    assert f["port"] == 0


def test_report_carries_the_notice_once():
    rep = [f for f in derive_report_findings([_advisory(), _companion()])
           if f["title"] == TITLE]
    assert [(f["severity"], f.get("category")) for f in rep] == [("INFO", "coverage_gap")]


def test_dashboard_carries_the_notice_once():
    dash = [f for f in derive_dashboard_finding_items([_advisory(), _companion()])
            if f.title == TITLE]
    assert [(f.severity, f.category) for f in dash] == [("INFO", "coverage_gap")]
    assert dash[0].description == ERROR
    assert dash[0].remediation == RECOMMENDATION


def test_notice_does_not_lower_confidence_or_tick_probe_error():
    with_row = build_evidence_summary([_advisory(), _companion()], [])
    without = build_evidence_summary([_companion()], [])
    assert with_row["probe_error"]["count"] == 0
    assert compute_confidence(with_row) == compute_confidence(without)


def test_title_is_explicitly_unmapped():
    assert TITLE in UNMAPPED_TITLES
    assert TITLE not in COMPLIANCE_MAP


@pytest.mark.parametrize("word", ["safe", "clean", "passed", "no mail service"])
def test_copy_never_calls_unprobed_hosts_safe(word):
    f = scan_error_findings(_advisory())[0]
    text = " ".join((f["title"], f["recommendation"])).lower()
    assert word not in text


def test_divergence_family_emits_the_notice_on_both_surfaces():
    """The divergence gate excludes coverage_gap from its legs, so the family's
    both-surfaces expectation is asserted here."""
    from tests.fixtures.divergence_rows import FAMILY_ROWS

    rows = FAMILY_ROWS["email_hosts_not_probed"]()
    rep = [f["severity"] for f in derive_report_findings(rows) if f["title"] == TITLE]
    dash = [f.severity for f in derive_dashboard_finding_items(rows) if f.title == TITLE]
    assert rep == ["INFO"]
    assert dash == ["INFO"]
