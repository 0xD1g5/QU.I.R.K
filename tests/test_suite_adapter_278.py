"""Phase 278 D-62 and D-63: the confirmation's rule and the one adapter that opens its handshake.

No network. ``settle_doubts`` is driven with a scripted ``_handshake``; the adapter is driven with fake
connectivity info objects that have the call signature of sslyze 6 (``should_use_legacy_openssl``) or sslyze 7
(``openssl_version``), whichever sslyze is installed. The adapter chooses by feature detection (the signature
and the names that exist), never by a version string, and a name or attribute that is missing means
"unknown", never a wrong verdict.
"""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

import quirk.scanner.tls_suite_check as tsc

WEAK = "TLS_RSA_WITH_AES_128_CBC_SHA"
GOOD = "TLS_AES_128_GCM_SHA256"
ATTR = "tls_1_2_cipher_suites"


def _reading(doubtful=((WEAK, "AES128-SHA"),), accepted=((GOOD, GOOD),)):
    return tsc.SuiteReading(names=tuple(n for n, _ in accepted), accepted=tuple(accepted), doubtful=tuple(doubtful),
                            inconclusive=False)


class Script:
    """A scripted ``_handshake``: answers in order, records what was asked."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, info, attr, names, deadline_at, *a, **k):
        self.calls.append((attr, tuple(names)))
        return self.answers.pop(0)


class ProbeScript:
    """A scripted ``_probing_handshake`` (the connectivity test's own handshake)."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, info, deadline_at):
        self.calls.append(info)
        return self.answers.pop(0)


def settle(monkeypatch, script, reading=None):
    monkeypatch.setattr(tsc, "_handshake", script)
    monkeypatch.setattr(tsc, "_server_connectivity_info", lambda server_result: object())
    r = reading or _reading()
    return tsc.settle_doubts(SimpleNamespace(), {ATTR: r}, deadline_at=time.monotonic() + 30)


ACC = ("accepted", None)
REF = ("refused", None)      # a conclusive answer: "no shared suite or version"
DOUBT = ("doubt", None)      # a refusal of the CONFIRM kind
UNK = ("unknown", None)


# ---------------------------------------------------------------- D-62: the twice-confirmed rule
def test_a_conclusive_refusal_settles_at_once_with_no_control(monkeypatch):
    s = Script(REF)
    assert settle(monkeypatch, s) == {ATTR: ()}
    assert len(s.calls) == 1


def test_a_confirm_kind_refusal_settles_only_when_it_happens_twice_each_time_followed_by_an_accepted_control(monkeypatch):
    s = Script(DOUBT, ACC, DOUBT, ACC)
    assert settle(monkeypatch, s) == {ATTR: ()}
    assert [c[1] for c in s.calls] == [("AES128-SHA",), (GOOD,), ("AES128-SHA",), (GOOD,)]


@pytest.mark.parametrize(
    "answers",
    [
        (DOUBT, ACC, UNK),                 # the second confirmation timed out
        (DOUBT, ACC, DOUBT, UNK),          # the second control did not answer
        (DOUBT, ACC, DOUBT, DOUBT),        # the second control was refused as well: the server is not answering
        (DOUBT, UNK),                      # the first control did not answer
        (DOUBT, DOUBT),                    # the first control was refused: a limit, not a refusal of the suite
        (DOUBT, REF),                      # a control answered "no shared suite" is no control
        (UNK,),                            # the first confirmation timed out
    ],
)
def test_anything_but_two_refusals_each_followed_by_an_accepted_control_is_null(monkeypatch, answers):
    assert settle(monkeypatch, Script(*answers)) == {ATTR: None}


def test_an_accepted_confirmation_is_a_weak_suite_whichever_round_it_comes(monkeypatch):
    assert settle(monkeypatch, Script(("accepted", "AES128-SHA"))) == {ATTR: (WEAK,)}
    assert settle(monkeypatch, Script(DOUBT, ACC, ("accepted", "AES128-SHA"))) == {ATTR: (WEAK,)}


def test_a_conclusive_answer_in_the_second_round_settles_it(monkeypatch):
    assert settle(monkeypatch, Script(DOUBT, ACC, REF)) == {ATTR: ()}


def test_with_no_accepted_suite_to_take_a_control_from_the_connectivity_handshake_is_the_control(monkeypatch):
    """A server that speaks only TLS 1.0 or 1.1 accepted nothing in TLS 1.2 or 1.3: its modern-hello refusals
    ("wrong version number") are settled with the handshake sslyze's connectivity test succeeded with."""
    probing = ProbeScript(ACC, ACC)
    monkeypatch.setattr(tsc, "_probing_handshake", probing)
    rd = _reading(accepted=())
    assert settle(monkeypatch, Script(DOUBT, DOUBT), rd) == {ATTR: ()}
    assert len(probing.calls) == 2  # one after each refusal


def test_a_connectivity_control_that_is_not_accepted_leaves_the_refusal_unsettled(monkeypatch):
    monkeypatch.setattr(tsc, "_probing_handshake", ProbeScript(DOUBT))
    assert settle(monkeypatch, Script(DOUBT), _reading(accepted=())) == {ATTR: None}


# ---------------------------------------------------------------- D-63: the adapter
class Client:
    def __init__(self, cipher="ECDHE-RSA-AES128-GCM-SHA256"):
        self.sets = []
        self.cipher = cipher

    def set_cipher_list(self, s):
        self.sets.append(("list", s))

    def set_ciphersuites(self, s):
        self.sets.append(("suites", s))

    def get_current_cipher_name(self):
        return self.cipher


class Conn:
    def __init__(self, outcome=None, client=None):
        self.ssl_client = client or Client()
        self.outcome = outcome
        self.closed = False

    def connect(self):
        if self.outcome is not None:
            raise self.outcome

    def close(self):
        self.closed = True


def _rejected(message):
    from sslyze.errors import ServerRejectedTlsHandshake

    return ServerRejectedTlsHandshake(None, None, message)


class Info7:
    """Signature of sslyze 7: ``openssl_version``."""

    def __init__(self, *conns):
        self.conns, self.calls = list(conns), []

    def get_preconfigured_tls_connection(self, override_tls_version=None, ca_certificates_path=None,
                                         openssl_version=None, should_enable_server_name_indication=True):
        self.calls.append({"version": override_tls_version, "openssl_version": openssl_version})
        return self.conns.pop(0)


class Info6:
    """Signature of sslyze 6: ``should_use_legacy_openssl``."""

    def __init__(self, *conns):
        self.conns, self.calls = list(conns), []

    def get_preconfigured_tls_connection(self, override_tls_version=None, ca_certificates_path=None,
                                         should_use_legacy_openssl=None, should_enable_server_name_indication=True):
        self.calls.append({"version": override_tls_version, "legacy": should_use_legacy_openssl})
        return self.conns.pop(0)


class InfoNeither:
    def get_preconfigured_tls_connection(self, override_tls_version=None):
        raise AssertionError("must not be called: the adapter does not know this signature")


def hs(info, attr, names, versions=None):
    return tsc._handshake(info, attr, names, time.monotonic() + 30, versions or {})


def test_the_sslyze7_signature_is_used_with_the_openssl_version_of_each_suite():
    info = Info7(Conn(), Conn())
    marker_a, marker_b = object(), object()
    status, name = hs(info, ATTR, ["AES128-SHA", "DES-CBC3-SHA"], {"AES128-SHA": marker_a, "DES-CBC3-SHA": marker_b})
    assert status == "accepted"
    assert sorted(id(c["openssl_version"]) for c in info.calls) == sorted([id(marker_a), id(marker_b)])  # one per OpenSSL build
    assert all(c["version"] is not None for c in info.calls)


def test_a_suite_without_an_openssl_version_on_sslyze7_is_unknown_never_a_verdict():
    info = Info7(Conn())
    assert hs(info, ATTR, ["AES128-SHA"], {}) == ("unknown", None)
    assert info.calls == []  # nothing was opened with a guessed OpenSSL


def test_the_sslyze6_signature_groups_by_the_legacy_flag():
    info = Info6(Conn(), Conn())
    status, _ = hs(info, ATTR, ["AES128-SHA", "ECDHE-RSA-CHACHA20-POLY1305"])  # the second exists only in the modern build
    try:
        import sslyze.plugins.openssl_cipher_suites._tls12_workaround  # noqa: F401
    except ImportError:
        # sslyze 7 has no such module: a 6.x-shaped client then reads "unknown", never a guessed verdict
        assert status == "unknown" and info.calls == []
        return
    assert status == "accepted"
    assert {c["legacy"] for c in info.calls} == {True, False}


def test_a_signature_the_adapter_does_not_know_is_unknown_and_never_opens_a_connection():
    assert hs(InfoNeither(), ATTR, ["AES128-SHA"], {"AES128-SHA": object()}) == ("unknown", None)


def _info(*conns):
    import inspect
    from sslyze.server_connectivity import ServerConnectivityInfo

    params = inspect.signature(ServerConnectivityInfo.get_preconfigured_tls_connection).parameters
    return (Info7 if "openssl_version" in params else Info6)(*conns)


def _versions(names):
    return {n: object() for n in names}


@pytest.mark.parametrize(
    "message,expected",
    [
        ("TLS alert: handshake failure", ("refused", None)),
        ("TLS error: unsupported protocol", ("refused", None)),
        ("Server returned wrong certificate type", ("refused", None)),
        ("TLS error: wrong version number", ("doubt", None)),
        ("TLS alert: Internal error", ("doubt", None)),
        ("Server rejected the connection", ("doubt", None)),
        ("Server closed the connection during the TLS handshake", ("doubt", None)),
        ("Connection to server timed out during the TLS handshake", ("unknown", None)),
        ("TLS error: bad mac decode", ("unknown", None)),
        ("a message nobody classified", ("unknown", None)),
    ],
)
def test_a_refusal_is_returned_by_its_class_on_the_installed_sslyze(message, expected):
    info = _info(Conn(_rejected(message)))
    assert hs(info, ATTR, ["ECDHE-RSA-AES128-GCM-SHA256"], _versions(["ECDHE-RSA-AES128-GCM-SHA256"])) == expected


def test_a_handshake_that_succeeds_returns_what_was_negotiated_and_closes():
    conn = Conn(client=Client("AES128-SHA"))
    info = _info(conn)
    assert hs(info, ATTR, ["AES128-SHA"], _versions(["AES128-SHA"])) == ("accepted", "AES128-SHA")
    assert conn.closed


def test_tls13_offers_its_suites_through_set_ciphersuites_only_where_the_client_has_it():
    conn = Conn()
    info = _info(conn)
    status, _ = hs(info, "tls_1_3_cipher_suites", [GOOD], _versions([GOOD]))
    assert status == "accepted"
    assert conn.ssl_client.sets == [("suites", GOOD)]

    class NoSuites:  # a client class without the TLS 1.3 call: unknown, never a wrong verdict
        def set_cipher_list(self, s):
            raise AssertionError("a TLS 1.3 suite string must not go to set_cipher_list")

    bare = Conn(client=NoSuites())
    assert hs(_info(bare), "tls_1_3_cipher_suites", [GOOD], _versions([GOOD])) == ("unknown", None)


def test_an_accepted_group_wins_over_a_group_that_failed():
    """The first group is accepted, the second connection blows up (or, on one OpenSSL build, is never opened)."""
    info = _info(Conn(client=Client("AES128-SHA")), Conn(RuntimeError("boom")))
    status, negotiated = hs(info, ATTR, ["AES128-SHA", "DES-CBC3-SHA"], _versions(["AES128-SHA", "DES-CBC3-SHA"]))
    assert (status, negotiated) == ("accepted", "AES128-SHA")


def test_a_group_that_failed_with_another_refused_is_unknown_not_refused():
    info = _info(Conn(_rejected("TLS alert: handshake failure")), Conn(RuntimeError("boom")))
    status, _ = hs(info, ATTR, ["AES128-SHA", "DES-CBC3-SHA"], _versions(["AES128-SHA", "DES-CBC3-SHA"]))
    assert status in ("refused", "unknown")
    if len(info.calls) == 2:  # two groups: the failed one makes the answer unknown
        assert status == "unknown"


def test_the_connectivity_handshake_is_the_preconfigured_connection_with_no_override_and_no_time_is_unknown():
    conn = Conn(client=Client("AES128-SHA"))
    info = _info(conn)
    assert tsc._probing_handshake(info, time.monotonic() + 30) == ("accepted", "AES128-SHA")
    assert list(info.calls[0].values()) == [None, None]  # no TLS version and no OpenSSL build chosen
    assert tsc._probing_handshake(_info(Conn()), time.monotonic() - 1) == ("unknown", None)
