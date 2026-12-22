"""DETECT-08 / DETECT-13 (Phase 265 D-02, D-04, D-16): a mail server that
answers without offering STARTTLS raises one HIGH "Mail service does not offer
STARTTLS" finding, on the report and on the dashboard.

Since 265-01 the email scanner records such a server as an assessed
``STARTTLS_NOT_OFFERED`` row (no scan_error, no tls_version). Before this plan
that row raised nothing. D-02 rates it HIGH, the same as plaintext HTTP and
plaintext broker listeners, and maps it to the transmission-encryption controls
those broker titles already carry.

D-16: the row tests are public predicates (``is_starttls_downgrade_row`` and
``is_starttls_not_offered_row``) so the Motion tab can call the same rule
instead of re-deriving it, and one text source
(``starttls_not_offered_text``) gives both surfaces the same wording.

Mutation proofs (recorded in 265-03-SUMMARY.md):
  (a) delete the D-02 branch in ``evaluate_email_endpoints`` -> every HIGH
      case here goes red;
  (b) remove the COMPLIANCE_MAP entry -> tests/test_compliance_title_join.py
      goes red (and the compliance case here).
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from quirk.compliance import COMPLIANCE_MAP
from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
from quirk.engine.findings_evaluator import (
    NIST_IR_8547_DEPRECATION,
    derive_report_findings,
    evaluate_email_endpoints,
    is_starttls_downgrade_row,
    is_starttls_not_offered_row,
    starttls_not_offered_text,
)
from quirk.models import CryptoEndpoint
from quirk.scanner.email_scanner import _scan_one_fallback_email
from tests.test_email_starttls_not_offered_265 import (  # noqa: F401 (fixture)
    _smtp_handler,
    serve,
)

TITLE = "Mail service does not offer STARTTLS"
DOWNGRADE = "STARTTLS downgrade risk on SMTP"

_NOT_OFFERED_CASES = [
    ("SMTP-STARTTLS", 25),
    ("SMTP-STARTTLS", 587),
    ("IMAP-STARTTLS", 143),
    ("POP3-STARTTLS", 110),
]


def _row(protocol, port, **kw):
    base = dict(host="10.265.3.1", port=port, protocol=protocol)
    base.update(kw)
    return SimpleNamespace(**{
        "tls_version": None, "cipher_suite": None, "tls_pfs_supported": None,
        "tls_blocker_reason": None, "scan_error": None, **base,
    })


def _not_offered(protocol, port):
    return _row(protocol, port, tls_blocker_reason="STARTTLS_NOT_OFFERED")


def _titled(findings, title):
    return [f for f in findings if f["title"] == title]


# ---------------------------------------------------------------------------
# D-02: the HIGH per row
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("protocol,port", _NOT_OFFERED_CASES)
def test_not_offered_row_raises_one_high(protocol, port):
    out = evaluate_email_endpoints([_not_offered(protocol, port)])
    hits = _titled(out, TITLE)
    assert len(hits) == 1, out
    f = hits[0]
    assert f["severity"] == "HIGH"
    # quantum_vulnerable=False: _build_finding appends the NIST IR 8547
    # deprecation sentence only for quantum-vulnerable findings.
    assert NIST_IR_8547_DEPRECATION not in f["recommendation"]
    assert {c["control"] for c in f["compliance"]} >= {"4.2.1", "CC6.7"}
    assert str(port) in f["description"]
    assert "cleartext" in f["description"]
    assert f["port"] == port
    assert not _titled(out, DOWNGRADE)


def test_port_25_text_names_server_to_server_mail_and_mta_sts():
    f = _titled(evaluate_email_endpoints([_not_offered("SMTP-STARTTLS", 25)]), TITLE)[0]
    assert "Mail between servers on port 25" in f["description"]
    assert "MTA-STS" in f["recommendation"]
    assert "DANE" in f["recommendation"]


@pytest.mark.parametrize("protocol,port,label", [
    ("SMTP-STARTTLS", 587, "SMTP submission"),
    ("IMAP-STARTTLS", 143, "IMAP"),
    ("POP3-STARTTLS", 110, "POP3"),
])
def test_client_port_text_names_credentials_and_implicit_tls_ports(protocol, port, label):
    desc, rec = starttls_not_offered_text(_not_offered(protocol, port))
    assert desc == (
        "User credentials and message content on port %d (%s) travel in "
        "cleartext because this server does not offer STARTTLS." % (port, label)
    )
    assert rec == (
        "Enable STARTTLS and require it, or move clients to the implicit-TLS "
        "port (465, 993 or 995)."
    )


def test_negotiated_port_25_keeps_downgrade_medium_only():
    out = evaluate_email_endpoints([_row("SMTP-STARTTLS", 25, tls_version="TLSv1.3",
                                         cipher_suite="TLS_AES_256_GCM_SHA384",
                                         tls_pfs_supported=True)])
    assert [f["severity"] for f in _titled(out, DOWNGRADE)] == ["MEDIUM"]
    assert not _titled(out, TITLE)


@pytest.mark.parametrize("blocker", ["CONNECTION_REFUSED", "TIMEOUT", "UNREACHABLE"])
def test_unanswered_port_25_raises_neither(blocker):
    out = evaluate_email_endpoints([_row("SMTP-STARTTLS", 25, tls_blocker_reason=blocker)])
    assert not _titled(out, TITLE)
    assert not _titled(out, DOWNGRADE)


def test_pre_265_stored_scan_error_row_raises_no_high():
    row = _row("SMTP-STARTTLS", 587,
               scan_error="SMTPNotSupportedError: STARTTLS extension not supported by server.")
    assert not _titled(evaluate_email_endpoints([row]), TITLE)


def test_implicit_tls_row_with_not_offered_blocker_raises_no_high():
    assert not _titled(evaluate_email_endpoints([_not_offered("SMTPS", 465)]), TITLE)


# ---------------------------------------------------------------------------
# D-16: predicate truth tables
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("row,expected", [
    (_row("SMTP-STARTTLS", 25, tls_version="TLSv1.2"), True),
    (_row("SMTP-STARTTLS", 587, tls_version="TLSv1.2"), False),
    (_row("SMTPS", 25, tls_version="TLSv1.2"), False),
    (_row("SMTP-STARTTLS", 25), False),
    (_row("SMTP-STARTTLS", 25, tls_blocker_reason="STARTTLS_NOT_OFFERED"), False),
    (_row("SMTP-STARTTLS", 25, tls_blocker_reason="CONNECTION_REFUSED"), False),
])
def test_is_starttls_downgrade_row(row, expected):
    assert is_starttls_downgrade_row(row) is expected


@pytest.mark.parametrize("row,expected", [
    (_not_offered("SMTP-STARTTLS", 25), True),
    (_not_offered("SMTP-STARTTLS", 587), True),
    (_not_offered("IMAP-STARTTLS", 143), True),
    (_not_offered("POP3-STARTTLS", 110), True),
    (_not_offered("SMTPS", 465), False),
    (_row("SMTP-STARTTLS", 25, tls_blocker_reason="STARTTLS_NOT_OFFERED",
          tls_version="TLSv1.2"), False),
    (_row("SMTP-STARTTLS", 25, tls_blocker_reason="TIMEOUT"), False),
    (_row("SMTP-STARTTLS", 25), False),
])
def test_is_starttls_not_offered_row(row, expected):
    assert is_starttls_not_offered_row(row) is expected


def test_predicates_tolerate_bare_objects():
    assert is_starttls_downgrade_row(object()) is False
    assert is_starttls_not_offered_row(object()) is False


# ---------------------------------------------------------------------------
# D-02: both surfaces through the shared partition
# ---------------------------------------------------------------------------

def _companion():
    return CryptoEndpoint(
        host="10.265.3.2", port=443, protocol="TLS",
        tls_version="TLSv1.3", tls_supported_versions="TLSv1.3",
        cert_subject="CN=ok.example", cert_issuer="CN=Real CA",
        cert_pubkey_alg="RSA", cert_pubkey_size=2048, chain_verified=True,
    )


def _assert_one_high_on_both_surfaces(rows):
    rep = _titled(derive_report_findings(rows), TITLE)
    dash = [f for f in derive_dashboard_finding_items(rows) if f.title == TITLE]
    assert [f["severity"] for f in rep] == ["HIGH"], rep
    assert [f.severity for f in dash] == ["HIGH"], dash
    assert rep[0]["description"] == dash[0].description
    assert rep[0]["recommendation"] == dash[0].remediation


def test_both_surfaces_carry_one_high_for_pop3_row():
    row = CryptoEndpoint(host="10.265.3.1", port=110, protocol="POP3-STARTTLS",
                         tls_blocker_reason="STARTTLS_NOT_OFFERED")
    _assert_one_high_on_both_surfaces([row, _companion()])


def test_scanner_produced_row_raises_one_high_on_both_surfaces(serve):
    """D-04 surfaces leg: the 265-01 scanner against a fake SMTP server whose
    EHLO omits STARTTLS, relabelled to port 25."""
    port = serve(_smtp_handler(offer_starttls=False))
    ep = _scan_one_fallback_email("127.0.0.1", port, "SMTP-STARTTLS", timeout=2)
    assert ep.tls_blocker_reason == "STARTTLS_NOT_OFFERED"
    ep.port = 25
    _assert_one_high_on_both_surfaces([ep, _companion()])
    f = _titled(derive_report_findings([ep]), TITLE)[0]
    assert "MTA-STS" in f["recommendation"]


# ---------------------------------------------------------------------------
# D-02: compliance mapping mirrors the plaintext broker entries
# ---------------------------------------------------------------------------

def test_compliance_mapping_mirrors_plaintext_broker_controls():
    amqp = "Plaintext AMQP listener detected"

    def pairs(title):
        return sorted((c["framework"], c["control"]) for c in COMPLIANCE_MAP[title])

    assert pairs(TITLE) == pairs(amqp)
    assert {c["control"] for c in COMPLIANCE_MAP[TITLE]} == {
        "4.2.1", "\u00a7164.312(e)(1)", "CC6.7", "8.26"}
    # Same verified dates as the mirrored entries: no fresh attestation.
    assert sorted(c["last_verified"] for c in COMPLIANCE_MAP[TITLE]) == sorted(
        c["last_verified"] for c in COMPLIANCE_MAP[amqp])


# ---------------------------------------------------------------------------
# Review WR-05: the CBOM does not declare TLS for a row asserted plaintext
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("protocol,port", _NOT_OFFERED_CASES)
def test_cbom_emits_no_tls_protocol_component_for_not_offered_row(protocol, port):
    """Phase 265 review WR-05: a STARTTLS_NOT_OFFERED row is a positive
    observation that TLS is NOT offered on that port, and the report raises a
    HIGH for it. Before the fix Pass 3 fell through to the default TLS branch
    and emitted ``crypto/protocol/tls/<host>:<port>``, contradicting the report
    on the same row. Like the plaintext broker rows, it now registers no
    component; the TLS 1.3 companion row still emits its own.
    """
    from quirk.cbom.builder import build_cbom

    rows = [
        CryptoEndpoint(
            host="mail.example", port=port, protocol=protocol,
            tls_blocker_reason="STARTTLS_NOT_OFFERED",
        ),
        CryptoEndpoint(
            host="web.example", port=443, protocol="TLS", tls_version="TLSv1.3",
            cipher_suite="TLS_AES_256_GCM_SHA384", cert_pubkey_alg="RSA",
            cert_pubkey_size=2048, cert_sig_alg="sha256WithRSAEncryption",
            cert_subject="CN=web.example", cert_issuer="CN=Example CA",
        ),
    ]
    bom = build_cbom(rows)
    refs = [
        getattr(getattr(c, "bom_ref", None), "value", "") or "" for c in bom.components
    ]
    assert "crypto/protocol/tls/web.example:443" in refs, refs
    assert not [r for r in refs if "mail.example" in r], refs
