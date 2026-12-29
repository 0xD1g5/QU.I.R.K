"""Phase 278 D-62 (review part A, A-CR-01 and A-WR-03): what each sslyze refusal message proves.

``classify_rejection`` uses an allowlist, not a prefix. A plain-text line ("421 too many connections") or a
transient ``internal_error`` alert reaches sslyze as ``TLS error: wrong version number`` or
``TLS alert: Internal error``; neither says the server refuses the suite, so neither may be conclusive.

The table below fixes the class of EVERY message in the ``_HANDSHAKE_REJECTED_TLS_ERRORS`` of sslyze 6.3.1 and of
sslyze 7.1.0, plus the messages sslyze raises from a socket error. A test then reads the installed sslyze's own
dictionary and fails when it holds a message the table does not know: whoever upgrades has to decide the class.
A message nobody classified lands in INCONCLUSIVE, which can only leave a verdict NULL, never ``clean``.
"""
from __future__ import annotations

import pytest

import quirk.scanner.tls_suite_check as tsc

C, F, I = tsc.CONCLUSIVE, tsc.CONFIRM, tsc.INCONCLUSIVE

# message (as sslyze words it) -> class. "6" = in sslyze 6.3.1, "7" = in sslyze 7.1.0.
CLASSES = {
    # the server says "no shared suite or version": conclusive at once (D-62)
    "TLS alert: handshake failure": C,                      # 6 7
    "TLS alert: protocol version ": C,                      # 6 7 (sslyze words it with a trailing space)
    "TLS error: insufficient security": C,                  # 6 7
    "TLS error: unsupported protocol": C,                   # 7
    "TLS error: peer error no cipher": C,                   # 6 7
    "Server returned wrong certificate type": C,            # 6 7
    # a real server answer that a throttle, a limit or a fault can also produce: true only when it happens twice
    "TLS error: wrong version number": F,                   # 6 7 (a plain-text line reads like this)
    "TLS alert: Internal error": F,                         # 6 7 (a server under load sends it)
    "TLS error: no cipher match": F,                        # 6 7
    "TLS error: no ciphers list": F,                        # 6 7
    "TLS error: wrong SSL version": F,                      # 6 7
    "TLS alert: Decrypt error": F,                          # 6 7
    "TLS alert: Decode error": F,                           # 6 7
    "TLS alert: Illegal parameter": F,                      # 6 7
    "TLS alert: certificate unknown": F,                    # 6 7
    "Server rejected the connection": F,                    # a ConnectionError: reset or closed
    "Server interrupted the TLS handshake": F,
    "Server closed the connection during the TLS handshake": F,  # 6 7
    # record-layer garbage, or a message that only some servers use: proves nothing about the suite
    "TLS error: excessive message size": I,                 # 6 7
    "TLS error: bad mac decode": I,                         # 6 7
    "TLS error: bad decompression": I,                      # 6 7
    "TLS error: block type is not 01": I,                   # 6 7
    "TLS error: digest check failed": I,                    # 6 7
    "TLS error: Invalid encoding": I,                       # 6 7
    "TLS alert: bad record mac": I,                         # 6 7
    "TLS alert: Illegal padding": I,                        # 6 7
    "TLS alert: Invalid padding": I,                        # 6 7
    "TLS error: unexpected message": I,                     # 7
    "TLS error: invalid alert": I,                          # 7
    "TLS alert: unexpected message": I,                     # 7
    "TLS error: bad key share": I,                          # 7
    # not an answer of the server at all
    "Connection to server timed out during the TLS handshake": I,
    "Connection to the server failed": I,
}


@pytest.mark.parametrize("message,expected", sorted(CLASSES.items()))
def test_every_known_sslyze_message_has_its_class(message, expected):
    assert tsc.classify_rejection(message) == expected, message


def test_the_class_does_not_depend_on_case_or_padding():
    for message, expected in CLASSES.items():
        assert tsc.classify_rejection(message.upper()) == expected, message
        assert tsc.classify_rejection("  " + message.lower() + "\n") == expected, message


def test_the_table_covers_every_message_of_the_installed_sslyze():
    """A message a new sslyze adds has no class here yet: this fails so that someone decides, and until
    then it is INCONCLUSIVE (next test), which is safe."""
    from sslyze.connection_helpers.tls_connection import _HANDSHAKE_REJECTED_TLS_ERRORS

    known = {m.strip().lower() for m in CLASSES}
    missing = sorted(v for v in _HANDSHAKE_REJECTED_TLS_ERRORS.values() if v.strip().lower() not in known)
    assert not missing, f"sslyze words these refusals and this table has no class for them: {missing}"


@pytest.mark.parametrize(
    "message",
    ["TLS error: a message a future sslyze adds", "TLS alert: some future alert", "TLS error: ", "TLS alert:",
     "tls error", "Server returned a message nobody classified", "", None, 0, [], "   "],
)
def test_a_message_nobody_classified_is_inconclusive_never_conclusive(message):
    assert tsc.classify_rejection(message) == tsc.INCONCLUSIVE


def test_only_the_allowlist_is_conclusive():
    conclusive = {m for m, c in CLASSES.items() if c == C}
    assert conclusive == {
        "TLS alert: handshake failure", "TLS alert: protocol version ", "TLS error: insufficient security",
        "TLS error: unsupported protocol", "TLS error: peer error no cipher", "Server returned wrong certificate type",
    }
