"""Phase 279 plan 06 (D-13, D-23, D-26, D-29, D-33): the Data in Motion tab says what the Findings list says
about weak and unconfirmed TLS.

Before this plan a broker row with a weak suite read LOW "is using TLS" on the tab while Findings raised a HIGH;
mail with a version and a weak verdict was LOW against HIGH; non-PFS mail was LOW against MEDIUM; and a broker
TLS row without a TLS version was LOW. The tab now asks the evaluator's own predicates and text.

The expected severity never comes from a table in this file: it is read from ``derive_dashboard_finding_items``
(the dashboard's own Findings list) for the same row. A difference is allowed only where it is one of the named
exceptions below, each with its reason.
"""
from __future__ import annotations

import itertools
from types import SimpleNamespace

import pytest

from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
from quirk.dashboard.api.routes.scan import _derive_motion_findings
from quirk.engine.findings_evaluator import (
    BROKER_TLS_PROTOCOLS,
    EMAIL_PROTOCOLS,
    evaluate_broker_endpoints,
    evaluate_email_endpoints,
)
import quirk.engine.findings_evaluator as _fe  # the predicate is read as an attribute so a missing one is a test failure
from quirk.models import CryptoEndpoint
from quirk.util.broker_detail import UNCONFIRMED_SENTENCE
from quirk.util.weak_crypto import has_weak_tls_suite

RANK = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}
WEAK_SUITE = "TLS_RSA_WITH_3DES_EDE_CBC_SHA"
GOOD_SUITE = "TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256"
FALLBACK_MARKERS = ("api_error", "no_sslyze_slot", "sslyze_timeout")

MAIL_ROWS = [
    ("SMTP-STARTTLS", 25), ("SMTP-STARTTLS", 587), ("SMTPS", 465),
    ("IMAP-STARTTLS", 143), ("IMAPS", 993), ("POP3-STARTTLS", 110), ("POP3S", 995),
]
BROKER_ROWS = [
    ("KAFKA-TLS", 9093), ("AMQPS", 5671), ("AMQPS/Azure-ServiceBus", 5671),
    ("HTTPS/AWS-SQS", 443), ("REDIS-TLS", 6380),
]


def _ep(**kw):
    base = dict(host="m.test", port=465, protocol="SMTPS", tls_version=None, cipher_suite=None, cert_not_after=None,
                tls_blocker_reason=None, scan_error=None, sslyze_fallback=None, tls_pfs_supported=None,
                tls_suite_check=None, tls_weak_suites=None, service_detail=None)
    base.update(kw)
    return CryptoEndpoint(**base)


def _worst(severities):
    severities = [s for s in severities if s]
    return min(severities, key=lambda s: RANK.get(s, 99)) if severities else None


def _tab(ep):
    return _worst(f.severity for f in _derive_motion_findings([ep]))


def _findings(ep):
    return _worst(f.severity for f in derive_dashboard_finding_items([ep])
                  if f.host == ep.host and f.port == ep.port)


# ---------------------------------------------------------------------------
# the named exceptions: (tab, Findings) and why they differ, decided from the row's own facts
# ---------------------------------------------------------------------------
def _exception(ep, tab, findings):
    """The id of the named exception that explains tab != Findings for this row, or None."""
    version = bool(ep.tls_version)
    weak = has_weak_tls_suite(ep)
    broker_legacy = (ep.protocol in BROKER_TLS_PROTOCOLS
                     and ep.tls_version in ("TLSv1", "TLSv1.0", "TLSv1.1"))
    plain_row = not weak
    # (3) D-24: a broker on a legacy TLS version is HIGH on the tab and has no finding in the list (a new finding is
    # needed to change that; ledger row). Findings has nothing, or only the scan-error INFO.
    if broker_legacy and plain_row and tab == "HIGH" and findings in (None, "INFO"):
        return 3
    # (1) the tab lists every TLS endpoint it saw, Findings only problems.
    if version and plain_row and tab == "LOW" and findings is None and not ep.scan_error:
        return 1
    # (2) with a scan error Findings reports the error (INFO), the tab the session that was seen.
    if version and plain_row and tab == "LOW" and findings == "INFO" and ep.scan_error:
        return 2
    # (4) D-29: no TLS version and no scan error: the tab says nothing was recorded, Findings has nothing to say.
    if not version and plain_row and tab == "INFO" and findings is None and not ep.scan_error:
        return 4
    return None


def _left_out_on_purpose(ep):
    """Rows the tab leaves out today and keeps leaving out, only when no weak verdict holds (D-33)."""
    if has_weak_tls_suite(ep):
        return False
    if ep.protocol in BROKER_TLS_PROTOCOLS and ep.sslyze_fallback in FALLBACK_MARKERS and not ep.tls_version:
        return True
    if (ep.protocol in EMAIL_PROTOCOLS and not ep.tls_version
            and ep.tls_blocker_reason in ("CONNECTION_REFUSED", "TIMEOUT", "UNREACHABLE")):
        return True  # a row that negotiated TLS is never an unanswered probe
    return False


def _mail_matrix():
    for (proto, port), version, verdict, error, suite, pfs, blocker in itertools.product(
        MAIL_ROWS,
        (None, "TLSv1.1", "TLSv1.2", "TLSv1.3"),
        (None, "clean", "weak"),
        (None, "exception: x"),
        (None, GOOD_SUITE, WEAK_SUITE),
        (None, True, False),
        (None, "CONNECTION_REFUSED", "STARTTLS_NOT_OFFERED"),
    ):
        if suite and not version:
            continue  # every scanner stores a suite only with the version it came from
        if version and blocker == "STARTTLS_NOT_OFFERED":
            continue  # not offered means no session, so no version (is_starttls_not_offered_row)
        yield _ep(protocol=proto, port=port, tls_version=version, cipher_suite=suite, scan_error=error,
                  tls_pfs_supported=pfs, tls_blocker_reason=blocker, tls_suite_check=verdict,
                  tls_weak_suites=WEAK_SUITE if verdict == "weak" else None)


def _broker_matrix():
    for (proto, port), version, verdict, error, suite, fallback in itertools.product(
        BROKER_ROWS,
        (None, "TLSv1.1", "TLSv1.2", "TLSv1.3"),
        (None, "clean", "weak"),
        (None, "exception: x"),
        (None, GOOD_SUITE, WEAK_SUITE),
        (None, "api_error", "no_sslyze_slot", "sslyze_timeout", "error"),
    ):
        if suite and not version:
            continue
        yield _ep(protocol=proto, port=port, tls_version=version, cipher_suite=suite, scan_error=error,
                  sslyze_fallback=fallback, tls_suite_check=verdict,
                  tls_weak_suites=WEAK_SUITE if verdict == "weak" else None)


def _check_matrix(rows):
    wrong, seen_exceptions, shown = [], set(), 0
    for ep in rows:
        tab, findings = _tab(ep), _findings(ep)
        if tab is None:
            if not _left_out_on_purpose(ep):
                wrong.append(("no tab row", ep.protocol, ep.port, ep.tls_version, ep.tls_suite_check,
                              ep.tls_blocker_reason, ep.sslyze_fallback, tab, findings))
            continue
        if _left_out_on_purpose(ep):
            wrong.append(("tab row shown for a row left out on purpose", ep.protocol, ep.port, tab))
            continue
        shown += 1
        if tab == findings:
            continue
        ex = _exception(ep, tab, findings)
        if ex is None:
            wrong.append(("unexplained difference", ep.protocol, ep.port, ep.tls_version, ep.cipher_suite,
                          ep.tls_suite_check, ep.scan_error, ep.tls_pfs_supported, ep.tls_blocker_reason,
                          ep.sslyze_fallback, "tab", tab, "findings", findings))
        else:
            seen_exceptions.add(ex)
    return wrong, seen_exceptions, shown


def test_mail_tab_severity_equals_findings_except_for_named_exceptions():
    wrong, seen, shown = _check_matrix(_mail_matrix())
    assert not wrong, wrong[:5]
    assert shown > 500
    assert seen >= {1, 2, 4}


def test_broker_tab_severity_equals_findings_except_for_named_exceptions():
    wrong, seen, shown = _check_matrix(_broker_matrix())
    assert not wrong, wrong[:5]
    assert shown > 300
    assert seen >= {1, 2, 3, 4}


# ---------------------------------------------------------------------------
# the rows the claim names, one by one
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("proto,port", BROKER_ROWS)
@pytest.mark.parametrize("version", [None, "TLSv1.2", "TLSv1.3"])
def test_a_broker_row_with_a_weak_verdict_is_high_never_low(proto, port, version):
    ep = _ep(protocol=proto, port=port, tls_version=version, tls_suite_check="weak", tls_weak_suites=WEAK_SUITE)
    out = _derive_motion_findings([ep])
    assert [f.severity for f in out] == ["HIGH"]
    assert out[0].title == f"{proto} weak cipher suite"
    assert "is using TLS" not in out[0].description


@pytest.mark.parametrize("proto,port", MAIL_ROWS)
def test_a_mail_row_with_a_weak_verdict_is_high_on_every_port(proto, port):
    ep = _ep(protocol=proto, port=port, tls_version="TLSv1.2", cipher_suite=GOOD_SUITE, tls_pfs_supported=True,
             tls_suite_check="weak", tls_weak_suites=WEAK_SUITE)
    out = _derive_motion_findings([ep])
    assert [f.severity for f in out] == ["HIGH"]
    assert out[0].title == f"{proto} weak cipher suite"
    assert out[0].starttls_warning is (port == 25 and proto == "SMTP-STARTTLS")


def test_the_weak_text_is_the_evaluators_text_for_a_broker_and_for_mail():
    broker = _ep(protocol="KAFKA-TLS", port=9093, tls_version="TLSv1.2", cipher_suite=WEAK_SUITE)
    mail = _ep(protocol="SMTP-STARTTLS", port=25, tls_version="TLSv1.2", cipher_suite=WEAK_SUITE,
               tls_pfs_supported=False)
    for ep, evaluate in ((broker, evaluate_broker_endpoints), (mail, evaluate_email_endpoints)):
        (f,) = _derive_motion_findings([ep])
        (g,) = [d for d in evaluate([ep]) if d["severity"] == "HIGH"]
        assert f.description == g["description"]
        assert f.remediation == g["recommendation"]


@pytest.mark.parametrize("suite,verdict,names,expected", [
    (WEAK_SUITE, "weak", WEAK_SUITE, "quantum-vulnerable"),                                  # static RSA kex: Vulnerable
    ("TLS_ECDHE_RSA_WITH_3DES_EDE_CBC_SHA", None, None, "at risk"),                          # broken cipher only: At Risk
    ("TLS_ECDHE_RSA_WITH_NULL_SHA", None, None, "n/a (weak suite)"),                         # NULL only: no class
    (None, "weak", None, "unknown (suite names not recorded)"),                              # names not recorded
])
def test_weak_suite_quantum_risk_text_follows_the_class(suite, verdict, names, expected):
    ep = _ep(protocol="KAFKA-TLS", port=9093, tls_version="TLSv1.2" if suite else None, cipher_suite=suite,
             tls_suite_check=verdict, tls_weak_suites=names)
    (f,) = _derive_motion_findings([ep])
    assert f.severity == "HIGH" and f.quantum_risk == expected


def test_a_stored_weak_verdict_is_tested_before_the_sslyze_fallback_exclusion_d33():
    for marker in FALLBACK_MARKERS:
        weak = _ep(protocol="KAFKA-TLS", port=9093, sslyze_fallback=marker, scan_error="x",
                   tls_suite_check="weak", tls_weak_suites=WEAK_SUITE)
        assert [f.severity for f in _derive_motion_findings([weak])] == ["HIGH"], marker
        plain = _ep(protocol="KAFKA-TLS", port=9093, sslyze_fallback=marker, scan_error="x")
        assert _derive_motion_findings([plain]) == [], marker


def test_an_unanswered_mail_row_with_a_stored_weak_verdict_is_high_as_in_findings():
    ep = _ep(protocol="SMTPS", port=465, tls_blocker_reason="CONNECTION_REFUSED",
             tls_suite_check="weak", tls_weak_suites=WEAK_SUITE)
    assert _tab(ep) == _findings(ep) == "HIGH"
    quiet = _ep(protocol="SMTPS", port=465, tls_blocker_reason="CONNECTION_REFUSED")
    assert _derive_motion_findings([quiet]) == []


def test_weak_port_25_keeps_the_starttls_marker_and_is_high():
    ep = _ep(protocol="SMTP-STARTTLS", port=25, tls_version="TLSv1.2", cipher_suite=WEAK_SUITE, tls_pfs_supported=False)
    (f,) = _derive_motion_findings([ep])
    assert f.severity == "HIGH" and f.starttls_warning is True and f.title == "SMTP-STARTTLS weak cipher suite"


def test_non_pfs_mail_is_medium_with_its_own_title_and_port_25_keeps_the_stripping_title():
    ep = _ep(protocol="SMTPS", port=465, tls_version="TLSv1.2", cipher_suite=GOOD_SUITE, tls_pfs_supported=False)
    (f,) = _derive_motion_findings([ep])
    assert (f.severity, f.title, f.quantum_risk) == ("MEDIUM", "SMTPS non-PFS cipher suite", "quantum-vulnerable")
    assert _tab(ep) == _findings(ep) == "MEDIUM"
    p25 = _ep(protocol="SMTP-STARTTLS", port=25, tls_version="TLSv1.2", cipher_suite=GOOD_SUITE,
              tls_pfs_supported=False)
    (g,) = _derive_motion_findings([p25])
    assert g.severity == "MEDIUM" and g.title == "SMTP STARTTLS susceptible to stripping (port 25)"


def test_no_pill_reads_ok_for_a_family_row_the_findings_list_calls_a_problem():
    for ep in itertools.chain(_mail_matrix(), _broker_matrix()):
        if has_weak_tls_suite(ep) or _fe.is_non_pfs_email_row(ep) and ep.protocol in EMAIL_PROTOCOLS:
            out = _derive_motion_findings([ep])
            for f in out:
                assert f.severity in ("HIGH", "MEDIUM"), (ep.protocol, ep.port, f.severity, f.title)


@pytest.mark.parametrize("proto,port", MAIL_ROWS + BROKER_ROWS)
@pytest.mark.parametrize("error", [None, "exception: reset"])
def test_a_tls_row_without_a_version_and_without_a_weak_suite_says_not_confirmed(proto, port, error):
    ep = _ep(protocol=proto, port=port, scan_error=error)
    (f,) = _derive_motion_findings([ep])
    assert f.severity == "INFO"
    assert f.title == f"{proto} TLS not confirmed"
    assert f.quantum_risk == "unknown (TLS not confirmed)"
    expected = f"No TLS session was recorded on the {proto} probe of port {port}."
    if error:
        expected += " The scan recorded an error for this endpoint; see the scan log."
    assert f.description == expected
    assert "is using TLS" not in f.description and "was not negotiated" not in f.description


def test_the_unconfirmed_type_sentence_comes_last_on_a_not_confirmed_broker_row():
    ep = _ep(protocol="KAFKA-TLS", port=9093, scan_error="x", service_detail="KAFKA-TLS:9093:UNCONFIRMED")
    (f,) = _derive_motion_findings([ep])
    assert f.description.endswith(UNCONFIRMED_SENTENCE)
    assert f.description.startswith("No TLS session was recorded on the KAFKA-TLS probe of port 9093.")


def test_ledger_rows_stay_what_they_were_d24():
    broker = _ep(protocol="KAFKA-TLS", port=9093, tls_version="TLSv1.1", cipher_suite=GOOD_SUITE)
    assert _tab(broker) == "HIGH" and _findings(broker) is None
    mail = _ep(protocol="SMTPS", port=465, tls_version="TLSv1.1", cipher_suite=GOOD_SUITE, tls_pfs_supported=True)
    assert _tab(mail) == "LOW"


def test_the_non_pfs_predicate_is_the_one_condition_of_the_evaluator():
    mk = lambda **kw: SimpleNamespace(**{"tls_version": "TLSv1.2", "tls_pfs_supported": False,
                                         "cipher_suite": GOOD_SUITE, **kw})
    assert _fe.is_non_pfs_email_row(mk())
    assert not _fe.is_non_pfs_email_row(mk(tls_version="TLSv1.3"))
    assert not _fe.is_non_pfs_email_row(mk(tls_version=None))
    assert not _fe.is_non_pfs_email_row(mk(tls_pfs_supported=None))
    assert not _fe.is_non_pfs_email_row(mk(cipher_suite=WEAK_SUITE))
