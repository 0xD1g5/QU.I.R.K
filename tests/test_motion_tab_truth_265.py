"""Phase 265 DETECT-13 (D-16/D-17): the Data in Motion tab's email rows tell
the truth, and agree with the evaluator one-for-one.

Before Phase 265, ``_derive_motion_findings`` keyed the MEDIUM "SMTP STARTTLS
susceptible to stripping (port 25)" row on port 25 + ``SMTP-STARTTLS`` alone,
so a refused, timed-out or unreachable port-25 probe was listed as STARTTLS
stripping, and every other email row read "<proto> is using TLS" even when no
TLS was negotiated.

The Motion tab now decides email rows with the evaluator's own predicates
(``quirk.engine.findings_evaluator.is_starttls_downgrade_row`` /
``is_starttls_not_offered_row``) and the evidence predicate
(``quirk.intelligence.evidence.is_unanswered_email_probe``).

Mutation proofs (recorded in 265-04-SUMMARY.md):
- removing the ``tls_version`` condition from ``is_starttls_downgrade_row``
  turns the port-25 not-offered case and the parity leg red;
- disabling the ``is_unanswered_email_probe`` skip in
  ``_derive_motion_findings`` turns the refused/timeout/unreachable port-25
  and timed-out SMTPS cases red (the skip runs before the downgrade
  predicate, so the two guards are proved separately).
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from quirk.dashboard.api.routes.scan import _derive_motion_findings
from quirk.engine.findings_evaluator import (
    evaluate_email_endpoints,
    starttls_not_offered_text,
)

STRIP_TITLE = "SMTP STARTTLS susceptible to stripping (port 25)"
NOT_OFFERED_TITLE = "Mail service does not offer STARTTLS"
EVAL_DOWNGRADE_TITLE = "STARTTLS downgrade risk on SMTP"


def _ep(**kw):
    defaults = dict(
        host="mail.test", port=0, protocol="", tls_version=None,
        cipher_suite=None, cert_not_after=None, tls_blocker_reason=None,
        scan_error=None, sslyze_fallback=None, tls_pfs_supported=None,
    )
    defaults.update(kw)
    return SimpleNamespace(**defaults)


# ---- fixture rows -------------------------------------------------------

UNANSWERED_ROWS = [
    _ep(host="refused.test", port=25, protocol="SMTP-STARTTLS",
        tls_blocker_reason="CONNECTION_REFUSED"),
    _ep(host="timeout.test", port=25, protocol="SMTP-STARTTLS",
        tls_blocker_reason="TIMEOUT"),
    _ep(host="unreach.test", port=25, protocol="SMTP-STARTTLS",
        tls_blocker_reason="UNREACHABLE"),
    _ep(host="smtps-timeout.test", port=465, protocol="SMTPS",
        tls_blocker_reason="TIMEOUT"),
]

NEGOTIATED_25 = _ep(host="mx.test", port=25, protocol="SMTP-STARTTLS",
                    tls_version="TLSv1.2",
                    cipher_suite="TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256",
                    tls_pfs_supported=True)

NOT_OFFERED_ROWS = [
    _ep(host="no-starttls.test", port=25, protocol="SMTP-STARTTLS",
        tls_blocker_reason="STARTTLS_NOT_OFFERED"),
    _ep(host="no-starttls.test", port=587, protocol="SMTP-STARTTLS",
        tls_blocker_reason="STARTTLS_NOT_OFFERED"),
    _ep(host="no-starttls.test", port=143, protocol="IMAP-STARTTLS",
        tls_blocker_reason="STARTTLS_NOT_OFFERED"),
    _ep(host="no-starttls.test", port=110, protocol="POP3-STARTTLS",
        tls_blocker_reason="STARTTLS_NOT_OFFERED"),
]

IMAPS_FAILED = _ep(host="imap.test", port=993, protocol="IMAPS",
                   scan_error="exception: handshake reset by peer")

SMTPS_TLS13 = _ep(host="smtps.test", port=465, protocol="SMTPS",
                  tls_version="TLSv1.3", cipher_suite="TLS_AES_256_GCM_SHA384",
                  tls_pfs_supported=True)

ALL_EMAIL_ROWS = (UNANSWERED_ROWS + [NEGOTIATED_25] + NOT_OFFERED_ROWS
                  + [IMAPS_FAILED, SMTPS_TLS13])


# ---- unanswered probes: no row -----------------------------------------

@pytest.mark.parametrize("row", UNANSWERED_ROWS,
                         ids=[f"{r.protocol}-{r.port}-{r.tls_blocker_reason}"
                              for r in UNANSWERED_ROWS])
def test_unanswered_email_probe_yields_no_motion_row(row):
    assert _derive_motion_findings([row]) == []


# ---- stripping only when TLS was negotiated ------------------------------

def test_negotiated_port_25_is_medium_stripping_row():
    out = _derive_motion_findings([NEGOTIATED_25])
    assert len(out) == 1
    f = out[0]
    assert f.severity == "MEDIUM"
    assert f.title == STRIP_TITLE
    assert f.starttls_warning is True
    assert f.plaintext_exposed is False
    assert f.tls_version == "TLSv1.2"


# ---- STARTTLS not offered: HIGH -----------------------------------------

@pytest.mark.parametrize("row", NOT_OFFERED_ROWS,
                         ids=[f"{r.protocol}-{r.port}" for r in NOT_OFFERED_ROWS])
def test_not_offered_row_is_high(row):
    out = _derive_motion_findings([row])
    assert len(out) == 1
    f = out[0]
    assert f.severity == "HIGH"
    assert f.title == NOT_OFFERED_TITLE
    assert f.plaintext_exposed is True
    assert f.starttls_warning is False
    assert f.tls_version is None
    assert f.cipher_suite is None
    assert f.quantum_risk == "n/a (plaintext)"
    desc, rec = starttls_not_offered_text(row)
    assert f.description == desc
    assert f.remediation == rec
    assert f.protocol == row.protocol


# ---- answered without TLS: INFO "TLS not confirmed" ---------------------

def test_answered_failed_email_row_is_info_tls_not_confirmed():
    out = _derive_motion_findings([IMAPS_FAILED])
    assert len(out) == 1
    f = out[0]
    assert f.severity == "INFO"
    assert f.title == "IMAPS TLS not confirmed"
    assert f.quantum_risk == "unknown (TLS not confirmed)"
    assert f.plaintext_exposed is False
    assert f.starttls_warning is False
    assert f.description == (
        "No TLS session was recorded on the IMAPS probe of port 993. The scan "
        "recorded an error for this endpoint; see the scan log."
    )
    assert f.remediation == (
        "Re-run the scan; if the error repeats, check the server's TLS "
        "configuration on this port."
    )


def test_tls_not_confirmed_without_scan_error_omits_scan_log_sentence():
    row = _ep(host="pop.test", port=995, protocol="POP3S")
    out = _derive_motion_findings([row])
    assert len(out) == 1
    assert out[0].severity == "INFO"
    assert out[0].title == "POP3S TLS not confirmed"
    assert out[0].description == (
        "No TLS session was recorded on the POP3S probe of port 995."
    )


@pytest.mark.parametrize("scan_error", [
    "[Errno 65] No route to host",
    "[Errno 51] Network is unreachable",
    "[Errno 8] nodename nor servname provided, or not known",
    "STARTTLS extension not supported by server.",
])
def test_stored_pre265_error_row_never_claims_an_answer(scan_error):
    """Phase 265 review WR-04: under D-06 a stored pre-265 row for a no-route,
    ENETUNREACH or gaierror failure (or a STARTTLS-not-offered
    SMTPNotSupportedError) keeps its scan_error and has no blocker, so it lands
    on the "TLS not confirmed" branch. The Motion tab must not say the host
    answered: the probe never observed that.
    """
    row = _ep(host="stored.test", port=25, protocol="SMTP-STARTTLS",
              scan_error=scan_error)
    out = _derive_motion_findings([row])
    assert len(out) == 1
    f = out[0]
    assert f.severity == "INFO"
    assert f.title == "SMTP-STARTTLS TLS not confirmed"
    assert "answer" not in f.description.lower(), f.description
    assert f.description.startswith(
        "No TLS session was recorded on the SMTP-STARTTLS probe of port 25."
    )
    assert "scan recorded an error" in f.description


def test_no_email_row_without_tls_claims_is_using_tls():
    out = _derive_motion_findings(ALL_EMAIL_ROWS)
    assert out, "fixture should yield rows"
    for f in out:
        if "is using TLS" in f.description:
            assert f.tls_version, (f.host, f.port, f.title)


# ---- negotiated non-stripping email row unchanged -----------------------

def test_smtps_tls13_is_low_tls_endpoint_unchanged():
    out = _derive_motion_findings([SMTPS_TLS13])
    assert len(out) == 1
    f = out[0]
    assert f.severity == "LOW"
    assert f.title == "SMTPS TLS endpoint"
    assert f.description == (
        "SMTPS is using TLS. Verify cipher suite and certificate strength."
    )
    assert f.starttls_warning is False


# ---- broker rows unchanged ----------------------------------------------

@pytest.mark.parametrize("proto,port", [("KAFKA-PLAIN", 9092),
                                        ("REDIS-PLAIN", 6379)])
def test_broker_plaintext_rows_unchanged(proto, port):
    out = _derive_motion_findings([_ep(host="b.test", port=port, protocol=proto)])
    assert len(out) == 1
    f = out[0]
    assert f.severity == "HIGH"
    assert f.title == f"{proto} plaintext listener exposed"
    assert f.plaintext_exposed is True
    assert f.quantum_risk == "n/a (plaintext)"


def test_broker_azure_tls_label_verbatim():
    out = _derive_motion_findings([_ep(
        host="ns.servicebus.windows.net", port=5671,
        protocol="AMQPS/Azure-ServiceBus", tls_version="TLSv1.2",
        cipher_suite="TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384")])
    assert len(out) == 1
    f = out[0]
    assert f.protocol == "AMQPS/Azure-ServiceBus"
    assert f.severity == "LOW"
    assert f.title == "AMQPS/Azure-ServiceBus TLS endpoint"


def test_broker_tls_row_without_tls_version_is_tls_not_confirmed():
    # Phase 279 D-26/D-29 (was LOW "REDIS-TLS TLS endpoint", the pre-265 row): a broker TLS error row (not
    # the sslyze api_error marker) with no TLS version reads like a mail row, INFO "TLS not confirmed".
    out = _derive_motion_findings([_ep(host="r.test", port=6380,
                                       protocol="REDIS-TLS",
                                       scan_error="timeout")])
    assert len(out) == 1
    assert out[0].severity == "INFO"
    assert out[0].title == "REDIS-TLS TLS not confirmed"


# ---- D-17 parity: Motion tab vs evaluate_email_endpoints ----------------

def test_motion_and_evaluator_agree_one_for_one():
    motion = _derive_motion_findings(ALL_EMAIL_ROWS)
    evaluated = evaluate_email_endpoints(ALL_EMAIL_ROWS)

    motion_strip = {(f.host, f.port) for f in motion if f.title == STRIP_TITLE}
    eval_strip = {(f["host"], f["port"]) for f in evaluated
                  if f["title"] == EVAL_DOWNGRADE_TITLE}
    assert motion_strip == eval_strip == {("mx.test", 25)}

    motion_no = [(f.host, f.port) for f in motion if f.title == NOT_OFFERED_TITLE]
    eval_no = [(f["host"], f["port"]) for f in evaluated
               if f["title"] == NOT_OFFERED_TITLE]
    assert sorted(motion_no) == sorted(eval_no)
    assert len(motion_no) == len(set(motion_no)) == len(NOT_OFFERED_ROWS)

    # Byte-equal title and same description on both surfaces.
    eval_by_key = {(f["host"], f["port"]): f for f in evaluated
                   if f["title"] == NOT_OFFERED_TITLE}
    for f in motion:
        if f.title == NOT_OFFERED_TITLE:
            ev = eval_by_key[(f.host, f.port)]
            assert ev["title"] == f.title
            assert ev["description"] == f.description
