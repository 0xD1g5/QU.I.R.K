"""DETECT-09 (Phase 265 D-05/D-06/D-07): an unreachable mail port is an
unanswered ``UNREACHABLE`` row, never plaintext mail.

Before Phase 265 only errno 111/113 mapped to ``CONNECTION_REFUSED``; every
other connect-time ``OSError`` (``ENETUNREACH``, macOS ``EHOSTUNREACH`` 65,
``socket.gaierror``) was stored as a ``scan_error`` with no blocker. Such a row
was not "unanswered", so an implicit-TLS row ticked
``motion_email_plaintext_count`` and a STARTTLS row ticked
``motion_email_starttls_missing_count``. Linux errno 113 is ``EHOSTUNREACH``,
so it was also mislabelled as refused.

The scanner now classifies by exception type and ``errno`` constant (never by
message text, never by literal numbers: macOS and Linux disagree), and
``UNREACHABLE`` is a no-response blocker in ``quirk.intelligence.evidence``.

Every error here is built from ``errno`` constants and raised from a patched
connect step; no network is touched.

Mutation proof: removing ``"UNREACHABLE"`` from
``evidence._NO_RESPONSE_BLOCKERS`` turns the counter, unanswered-predicate and
CBOM cases red; reverting the scanner's OSError branch to the old
``(111, 113)`` tuple turns the classification cases red.
"""
from __future__ import annotations

import errno
import socket
from unittest.mock import MagicMock, patch

import pytest

from quirk.cbom.builder import build_cbom
from quirk.intelligence.evidence import build_evidence_summary, is_unanswered_email_probe
from quirk.models import CryptoEndpoint
from quirk.scanner.email_scanner import _scan_one_fallback_email, scan_one_email

_UNREACHABLE_NAMES = ["ENETUNREACH", "EHOSTUNREACH", "ENETDOWN", "EHOSTDOWN"]

_LABEL_PORTS = {
    "SMTP-STARTTLS": 25,
    "SMTPS": 465,
    "IMAP-STARTTLS": 143,
    "IMAPS": 993,
    "POP3-STARTTLS": 110,
    "POP3S": 995,
}


def _oserror(code: int) -> OSError:
    """A plain OSError carrying ``code`` (the constructor may pick a subclass)."""
    return OSError(code, "synthetic " + errno.errorcode.get(code, str(code)))


def _bare_oserror(code: int) -> OSError:
    """A plain ``OSError`` whose errno is set after construction.

    ``OSError(errno.ECONNREFUSED, ...)`` builds a ``ConnectionRefusedError``,
    which the scanner catches before its ``except OSError`` branch. Setting the
    attribute afterwards exercises the errno classification itself.
    """
    e = OSError("synthetic")
    e.errno = code
    return e


def _probe(label: str, exc: BaseException) -> CryptoEndpoint:
    """Run the fallback for ``label`` with its connect step raising ``exc``."""
    port = _LABEL_PORTS[label]
    if label == "SMTP-STARTTLS":
        mod = MagicMock()
        mod.SMTP.side_effect = exc
        with patch("quirk.scanner.email_scanner.smtplib", mod):
            return _scan_one_fallback_email("mail.example", port, label, timeout=1)
    if label == "IMAP-STARTTLS":
        mod = MagicMock()
        mod.IMAP4.side_effect = exc
        with patch("quirk.scanner.email_scanner.imaplib", mod):
            return _scan_one_fallback_email("mail.example", port, label, timeout=1)
    if label == "POP3-STARTTLS":
        mod = MagicMock()
        mod.POP3.side_effect = exc
        with patch("quirk.scanner.email_scanner.poplib", mod):
            return _scan_one_fallback_email("mail.example", port, label, timeout=1)
    with patch("quirk.scanner.email_scanner.socket.create_connection", side_effect=exc):
        return _scan_one_fallback_email("mail.example", port, label, timeout=1)


def _assert_unreachable(ep: CryptoEndpoint) -> None:
    assert ep.tls_blocker_reason == "UNREACHABLE", (ep.tls_blocker_reason, ep.scan_error)
    assert ep.scan_error is None
    assert not ep.tls_version


# ---------------------------------------------------------------------------
# D-05 classification
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", _UNREACHABLE_NAMES)
def test_unreachable_errno_records_unreachable(name):
    code = getattr(errno, name, None)
    if code is None:
        pytest.skip(f"errno.{name} is not defined on this platform")
    _assert_unreachable(_probe("SMTP-STARTTLS", _oserror(code)))
    _assert_unreachable(_probe("SMTP-STARTTLS", _bare_oserror(code)))


@pytest.mark.parametrize("label", sorted(_LABEL_PORTS))
def test_every_helper_family_classifies_unreachable(label):
    _assert_unreachable(_probe(label, _oserror(errno.ENETUNREACH)))


@pytest.mark.parametrize("label", ["SMTP-STARTTLS", "SMTPS"])
def test_dns_failure_records_unreachable(label):
    exc = socket.gaierror(socket.EAI_NONAME, "Name or service not known")
    _assert_unreachable(_probe(label, exc))


def test_econnrefused_stays_connection_refused():
    ep = _probe("SMTP-STARTTLS", _bare_oserror(errno.ECONNREFUSED))
    assert ep.tls_blocker_reason == "CONNECTION_REFUSED"
    assert ep.scan_error is None
    ep = _probe("SMTPS", ConnectionRefusedError(errno.ECONNREFUSED, "refused"))
    assert ep.tls_blocker_reason == "CONNECTION_REFUSED"


@pytest.mark.skipif(errno.EHOSTUNREACH != 113, reason="Linux errno numbering only")
def test_linux_errno_113_is_unreachable_not_refused():
    ep = _probe("SMTP-STARTTLS", _bare_oserror(113))
    assert ep.tls_blocker_reason == "UNREACHABLE"
    assert ep.tls_blocker_reason != "CONNECTION_REFUSED"


@pytest.mark.parametrize(
    "exc",
    [
        ConnectionResetError(errno.ECONNRESET, "reset"),
        ConnectionAbortedError(errno.ECONNABORTED, "aborted"),
        BrokenPipeError(errno.EPIPE, "broken pipe"),
    ],
    ids=["reset", "aborted", "broken-pipe"],
)
def test_something_answered_keeps_scan_error(exc):
    ep = _probe("SMTP-STARTTLS", exc)
    assert ep.scan_error, "an error after TCP answered must stay a scan error"
    assert ep.tls_blocker_reason is None


def test_timeout_still_timeout():
    ep = _probe("SMTPS", socket.timeout("timed out"))
    assert ep.tls_blocker_reason == "TIMEOUT"
    assert ep.scan_error is None


def test_scan_one_email_unreachable_through_sslyze_none_path():
    mod = MagicMock()
    mod.SMTP.side_effect = _oserror(errno.EHOSTUNREACH)
    with patch("quirk.scanner.email_scanner._scan_one_sslyze_email", return_value=None), \
            patch("quirk.scanner.email_scanner.smtplib", mod):
        ep = scan_one_email("mail.example", 25, "SMTP-STARTTLS", None, 1)
    _assert_unreachable(ep)
    assert ep.service_detail == "SMTP-STARTTLS:25"


# ---------------------------------------------------------------------------
# D-06 representation: unanswered everywhere is_unanswered_email_probe is read
# ---------------------------------------------------------------------------

def _row(label: str, port: int, **kw) -> CryptoEndpoint:
    return CryptoEndpoint(host="mail.example", port=port, protocol=label, **kw)


def test_unreachable_rows_tick_no_motion_counter_and_no_coverage():
    rows = [
        _row("SMTPS", 465, tls_blocker_reason="UNREACHABLE"),
        _row("SMTP-STARTTLS", 25, tls_blocker_reason="UNREACHABLE"),
    ]
    ev = build_evidence_summary(rows, [])
    assert ev["motion_email_plaintext_count"] == 0
    assert ev["motion_email_starttls_missing_count"] == 0
    assert ev["assessable_endpoint_count"] == 0


def test_is_unanswered_true_for_unreachable_and_pre265_shape_unchanged():
    assert is_unanswered_email_probe(_row("SMTPS", 465, tls_blocker_reason="UNREACHABLE"))
    # A row stored before Phase 265 for the same failure: no blocker, a scan_error.
    stored = _row("SMTPS", 465, tls_blocker_reason=None,
                  scan_error="[Errno 65] No route to host")
    assert not is_unanswered_email_probe(stored)
    ev = build_evidence_summary([stored], [])
    assert ev["motion_email_plaintext_count"] == 1  # derives exactly as before


def test_cbom_emits_no_component_for_unreachable_row():
    rows = [
        _row("SMTPS", 465, tls_blocker_reason="UNREACHABLE"),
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
    assert refs, "the TLS 1.3 companion row should still emit components"
    assert not [r for r in refs if "mail.example" in r], refs
