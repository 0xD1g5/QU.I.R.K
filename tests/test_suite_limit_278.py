"""Phase 278 D-62 (review part A, A-CR-01): a server over its connection limit is never read as "suite refused".

A mail server over a per-client connection limit writes a plain-text ``421 ...`` line, also on an implicit TLS
port, and closes. OpenSSL reports that as ``wrong version number``, sslyze words it ``TLS error: wrong version
number``, and the old classifier called every ``TLS error`` conclusive: the probe that would have found a weak
suite counted as a refusal, the port read ``clean`` and the HIGH finding closed while the server still accepted
the suite. The same holds for a transient ``internal_error`` alert.

Real loopback peers (``tests.email_tls_helpers.EmailPeer``), through ``scan_one_email`` and the broker's
``_scan_one_sslyze_broker``, on whichever sslyze is installed (6.x and 7.x both). The peer takes the hello of
the suite that is weak (``AES128-SHA``, id 0x002F) and answers it wrongly a number of times; afterwards it
accepts the suite as it always did. So the right answer is ``weak`` and ``clean`` is the defect.
"""
from __future__ import annotations

import ssl

import pytest

import quirk.scanner.broker_scanner as bs
import quirk.scanner.email_scanner as es
from tests.email_tls_helpers import EmailPeer

pytestmark = pytest.mark.skipif(not (es.SSLYZE_AVAILABLE and bs.SSLYZE_AVAILABLE), reason="sslyze not installed")

FAMILIES = ("email", "broker")
WEAK_RSA = "TLS_RSA_WITH_AES_128_CBC_SHA"
AES128_SHA = 0x002F
TLS12 = ssl.TLSVersion.TLSv1_2
TLS13 = ssl.TLSVersion.TLSv1_3


def scan(family: str, peer: EmailPeer, timeout: int = 5):
    if family == "email":
        return es.scan_one_email(peer.host, peer.port, "SMTPS", None, timeout)
    return bs._scan_one_sslyze_broker(peer.host, peer.port, timeout)


_SCSV = {0x00FF, 0x5600}
MAX_PROBE_SUITES = 40  # sslyze 7 offers at most 40 suites in one probe; the certificate handshake offers more


def _react_to_the_probes_of_the_weak_suite(n: int, action: str):
    """React ``action`` to the first ``n`` enumeration probes that offer AES128-SHA, then behave.

    The server speaks TLS 1.3, so sslyze's connectivity test is a TLS 1.3 hello with no AES128-SHA in it. The
    probes of the TLS 1.2 enumeration (a hello whose highest version is 1.2) offer at most 40 suites (sslyze 6 one suite, sslyze 7 a batch); the
    certificate handshake offers more and is let through."""
    import threading

    state = {"left": n}
    lock = threading.Lock()

    def react(hello, index):
        ids = [i for i in hello.get("ids", ()) if i not in _SCSV]
        if hello.get("max") != "1.2" or AES128_SHA not in ids or len(ids) > MAX_PROBE_SUITES:
            return None
        with lock:
            if state["left"] > 0:
                state["left"] -= 1
                return action
        return None

    return react, state


def weak_server(react):
    """TLS 1.2 accepts AES128-SHA only; TLS 1.3 is on, so a suite known to be accepted exists for the control."""
    return EmailPeer("implicit", ciphers="AES128-SHA", react=react)


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("action", ["text", "internal_error"])
def test_one_plain_text_or_internal_error_answer_to_the_weak_probe_does_not_make_the_port_clean(family, action):
    react, state = _react_to_the_probes_of_the_weak_suite(1, action)
    with weak_server(react) as peer:
        ep = scan(family, peer)
    assert state["left"] == 0  # the fault was really injected
    assert ep is not None and ep.tls_suite_check == "weak", (family, action, ep.tls_suite_check)
    assert ep.tls_weak_suites == WEAK_RSA


@pytest.mark.parametrize("family", FAMILIES)
def test_a_refusal_of_the_confirm_kind_settles_only_when_it_happens_twice(family):
    """The probe AND the first confirmation get the 421; the second confirmation is answered. Settling on the
    first repeated refusal (the once-only rule) would read this port as clean."""
    react, state = _react_to_the_probes_of_the_weak_suite(2, "text")
    with weak_server(react) as peer:
        ep = scan(family, peer)
    assert state["left"] == 0
    assert ep is not None and ep.tls_suite_check == "weak", (family, ep.tls_suite_check)


@pytest.mark.parametrize("family", FAMILIES)
def test_a_server_that_answers_every_probe_in_plain_text_is_never_clean_and_the_row_says_why(family):
    """The port is found (the first two hellos are the connectivity test), then every connection is over the
    limit. The row is no observation of the suites; for mail, D-61: it carries a version, a verdict or a reason."""
    with EmailPeer("implicit", ciphers="AES128-SHA", react=lambda h, i: "text" if i > 2 else None) as peer:
        ep = scan(family, peer)
    assert ep is not None
    assert ep.tls_suite_check is None
    if family == "email":  # D-61 is the rule for mail rows; a broker row has no reason field to carry
        reason = ep.scan_error or ep.tls_blocker_reason or ep.tls_version
        assert reason, (family, vars(ep))


# ---------------------------------------------------------------- sound servers still read clean
SOUND = {
    "tls12-only": dict(min_version=TLS12, max_version=TLS12),
    "tls13-only": dict(min_version=TLS13),
    "tls12-and-tls13": dict(min_version=TLS12),
}


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("kind", sorted(SOUND))
def test_a_sound_server_reads_clean(family, kind):
    with EmailPeer("implicit", **SOUND[kind]) as peer:
        ep = scan(family, peer)
    assert ep is not None and ep.tls_suite_check == "clean", (family, kind, ep.tls_suite_check)
    assert ep.tls_weak_suites is None
