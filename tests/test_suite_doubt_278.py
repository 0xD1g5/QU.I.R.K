"""Phase 278 plan 06 Task 4 (D-56): a suite sslyze could not judge is never read as refused, email and broker.

sslyze 6 puts a suite into ``rejected_cipher_suites`` also when the probe timed out, the connection was reset
or closed, or the handshake was interrupted, and still marks the command COMPLETED. ``clean`` needs conclusive
answers: an answer that means "no shared suite or version" is conclusive (D-62); a timeout, an unknown message or
an unreadable result is not; any other answer of a server, a reset or a close is conclusive only after a
confirmation (one handshake offering every flagged suite in doubt of that version, then one control handshake with
a suite known to be accepted, and the same again: it must happen twice).

Real loopback peers (``tests.email_tls_helpers.EmailPeer`` with a ``react`` hook that resets, closes or alerts per
ClientHello), through ``scan_one_email`` and the broker's ``_scan_one_sslyze_broker``. Margins on time are wide.
"""
from __future__ import annotations

import ssl
import time
import warnings
from types import SimpleNamespace

import pytest

import quirk.scanner.broker_scanner as bs
import quirk.scanner.email_scanner as es
import quirk.scanner.tls_suite_check as tsc
from quirk.util.weak_crypto import is_weak_tls_suite
from tests.email_tls_helpers import EmailPeer

pytestmark = pytest.mark.skipif(not (es.SSLYZE_AVAILABLE and bs.SSLYZE_AVAILABLE), reason="sslyze not installed")

with warnings.catch_warnings():
    warnings.simplefilter("ignore", DeprecationWarning)
    TLS10 = ssl.TLSVersion.TLSv1
TLS12 = ssl.TLSVersion.TLSv1_2
ALL_SUITES = "ALL:COMPLEMENTOFALL:@SECLEVEL=0"
WEAK_RSA = "TLS_RSA_WITH_AES_128_CBC_SHA"
FAMILIES = ("email", "broker")
_SCSV = {0x00FF, 0x5600}


def _unflagged_known_ids() -> frozenset:
    """Ids of the suites the local OpenSSL knows that the shared predicate does NOT flag. A suite the local
    table lacks (export, old 3DES variants) is assumed flagged: the peer only needs to tell a probe of a
    flagged suite from a probe of a sound one, and a hello of unknown suites is always the former here."""
    from tests.sslyze_names import tls_openssl_to_rfc

    to_rfc = tls_openssl_to_rfc()

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.set_ciphers(ALL_SUITES)
    out = set()
    for c in ctx.get_ciphers():
        rfc = to_rfc.get(c["name"])
        if not (rfc and is_weak_tls_suite(rfc)):
            out.add(c["id"] & 0xFFFF)
    return frozenset(out)


UNFLAGGED = _unflagged_known_ids()


def _suites(h):
    return [i for i in (h or {}).get("ids", ()) if i not in _SCSV]


def is_flagged_probe(h) -> bool:
    ids = _suites(h)
    return bool(ids) and not any(i in UNFLAGGED for i in ids)


def is_single_flagged(h) -> bool:
    return len(_suites(h)) == 1 and is_flagged_probe(h)


def is_confirmation(h) -> bool:
    """A hello that offers two or more suites, every one of them flagged: what the confirmation sends."""
    return len(_suites(h)) >= 2 and is_flagged_probe(h)


# A server with two sound-by-preference suites ahead of two flagged ones. A hello "ends in a weak suite" when
# the server would pick a flagged suite for it: it offers a flagged suite and none of the sound one. On
# sslyze 6 (one suite per probe) that is the probe of a flagged suite; on sslyze 7 (batches) it is the last
# batch of a walk. A throttle that resets exactly those hellos is the same peer on both versions (D-63).
THROTTLED_SERVER = dict(min_version=TLS10, ciphers="ECDHE-RSA-AES128-GCM-SHA256:AES128-SHA:DES-CBC3-SHA:@SECLEVEL=0")
_SERVER_FLAGGED_IDS = {0x002F, 0x000A}   # AES128-SHA, DES-CBC3-SHA
_SERVER_SOUND_IDS = {0xC02F}             # ECDHE-RSA-AES128-GCM-SHA256


def ends_in_a_weak_suite(h) -> bool:
    ids = set(_suites(h))
    return bool(ids & _SERVER_FLAGGED_IDS) and not (ids & _SERVER_SOUND_IDS)


def scan(family: str, peer: EmailPeer, timeout: int = 5):
    if family == "email":
        return es.scan_one_email(peer.host, peer.port, "SMTPS", None, timeout)
    return bs._scan_one_sslyze_broker(peer.host, peer.port, timeout)


class Confirming:
    """Watches the scanner's own confirming handshakes (``_handshake`` and the connectivity control) instead of
    guessing from the shape of a ClientHello. On sslyze 6 a confirmation is the only hello that offers two or
    more flagged suites; on sslyze 7 its own probes are batches, so the shape says nothing (D-63). ``count`` is
    the number of confirming handshakes made, ``active`` is True while one is open: a peer that must treat the
    confirmation differently from a probe asks ``active``."""

    def __init__(self, monkeypatch):
        self.count = 0
        self.active = False
        for name in ("_handshake", "_probing_handshake"):
            monkeypatch.setattr(tsc, name, self._wrap(getattr(tsc, name)))

    def _wrap(self, real):
        def watched(*a, **k):
            self.count += 1
            self.active = True
            try:
                return real(*a, **k)
            finally:
                self.active = False

        return watched


@pytest.fixture
def confirming(monkeypatch):
    return Confirming(monkeypatch)


def legacy_reset(kind):
    return lambda h, i: kind if h["max"] in ("1.0", "1.1") else None


def alert_proper_server(**kw):
    return EmailPeer("implicit", **kw)  # OpenSSL's own minimum: TLS 1.0/1.1 hellos get a real alert


# ---------------------------------------------------------------- a reset on a switched-off version is still clean
@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("kind", ["reset", "close"])
def test_a_server_that_resets_or_closes_every_tls10_and_tls11_hello_is_clean_after_the_confirmation(family, kind, confirming):
    with EmailPeer("implicit", react=legacy_reset(kind)) as peer:
        ep = scan(family, peer)
    assert ep is not None and ep.tls_suite_check == "clean", (family, kind)
    assert ep.tls_weak_suites is None
    assert (ep.tls_version, ep.tls_pfs_supported) == ("TLSv1.3", True)
    assert confirming.count >= 1  # the confirmation was made; it is the extra cost of the doubt


@pytest.mark.parametrize("family", FAMILIES)
def test_a_server_that_sends_proper_alerts_is_clean_with_no_extra_connection(family, confirming):
    with alert_proper_server(min_version=TLS12) as peer:
        ep = scan(family, peer)
    assert ep.tls_suite_check == "clean"
    assert confirming.count == 0


@pytest.mark.parametrize("family", FAMILIES)
def test_an_unflagged_suite_in_doubt_needs_no_confirmation(family, confirming):
    """Resets only for hellos of suites the predicate does not flag (sslyze 6 offers one suite per hello,
    sslyze 7 a batch): nothing in doubt can hide a weak suite."""
    def react(h, i):
        ids = _suites(h)
        sound_only = bool(ids) and all(x in UNFLAGGED for x in ids) and not any(x in (0xC02F, 0xC030, 0xCCA8) for x in ids)
        return "reset" if h["max"] == "1.2" and sound_only else None

    with EmailPeer("implicit", react=react) as peer:
        ep = scan(family, peer)
    assert ep.tls_suite_check == "clean"
    assert confirming.count == 0


# ---------------------------------------------------------------- throttle: later accepted means weak
@pytest.mark.parametrize("family", FAMILIES)
def test_a_throttle_that_resets_flagged_suites_but_accepts_them_in_the_confirmation_is_weak_with_the_name(family, confirming):
    def react(h, i):
        return "reset" if (ends_in_a_weak_suite(h) and not confirming.active) else None

    with EmailPeer("implicit", react=react, **THROTTLED_SERVER) as peer:
        ep = scan(family, peer)
    assert ep.tls_suite_check == "weak"
    names, _more = tsc.parse_weak_names(ep.tls_weak_suites)  # a trailing "+N more" entry is not a name
    assert names and all(is_weak_tls_suite(n) for n in names), ep.tls_weak_suites
    assert confirming.count >= 1  # it was the confirmation that found them: the probes were all reset


@pytest.mark.parametrize("family", FAMILIES)
def test_a_throttle_that_still_resets_the_control_gives_null_never_clean(family, confirming):
    def react(h, i):
        return "reset" if (confirming.active or ends_in_a_weak_suite(h)) else None

    with EmailPeer("implicit", react=react, **THROTTLED_SERVER) as peer:
        ep = scan(family, peer)
    assert ep is not None and ep.tls_suite_check is None
    assert ep.tls_version  # the stored fields are what the accepted suites show


@pytest.mark.parametrize("family", FAMILIES)
def test_a_timeout_on_one_flagged_suite_gives_null(family):
    """The probe of one flagged suite never gets an answer. sslyze 7 asks again with smaller batches, so every
    later probe that offers that suite stalls too: the suite is never answered on either version."""
    state = {"done": False, "target": None}

    def stall(phase, hello, index):
        if phase != "hello" or not is_flagged_probe(hello):
            return False
        ids = _suites(hello)
        if not state["done"]:
            state["done"], state["target"] = True, ids[0]
            return True
        return state["target"] in ids

    with EmailPeer("implicit", stall=stall, stall_cap=30.0) as peer:
        ep = scan(family, peer, timeout=3)
    assert state["done"]
    assert ep is not None and ep.tls_suite_check is None
    assert ep.tls_version == "TLSv1.3"


@pytest.mark.parametrize("family", FAMILIES)
def test_a_weak_suite_found_is_kept_whatever_else_failed_and_no_confirmation_is_made(family, confirming):
    with EmailPeer("implicit", max_version=TLS12, ciphers="AES128-SHA", react=legacy_reset("reset")) as peer:
        ep = scan(family, peer)
    assert ep.tls_suite_check == "weak" and ep.tls_weak_suites == WEAK_RSA
    assert confirming.count == 0


# ---------------------------------------------------------------- the classifier and the reading, no network
def test_the_classifier_names_the_four_kinds_of_sslyze_message():
    c = tsc.classify_rejection
    # D-62 (amends D-56): only an answer that means "no shared suite or version" is conclusive. A plain-text
    # line reads as "wrong version number" and a transient internal_error alert reads as "Internal error": a
    # throttle or a limit produces both, so they are CONFIRM (settled only when repeated), as are a reset and a
    # close. tests/test_suite_classes_278.py fixes the class of every message sslyze 6 and 7 words.
    for m in ("TLS alert: handshake failure", "TLS alert: protocol version ", "TLS error: insufficient security",
              "TLS error: unsupported protocol", "TLS error: peer error no cipher",
              "Server returned wrong certificate type"):
        assert c(m) == tsc.CONCLUSIVE, m
    for m in ("Server rejected the connection", "Server interrupted the TLS handshake",
              "Server closed the connection during the TLS handshake", "TLS error: wrong version number",
              "TLS alert: Internal error", "TLS error: no cipher match"):
        assert c(m) == tsc.CONFIRM, m
    for m in ("Connection to server timed out during the TLS handshake", "", None, "something else",
              "Connection to the server failed", "TLS error: a message a future sslyze adds"):
        assert c(m) == tsc.INCONCLUSIVE, m


def _rej(openssl_name, rfc_name, message):
    return SimpleNamespace(
        cipher_suite=SimpleNamespace(name=rfc_name, openssl_name=openssl_name), error_message=message)


def _attempt(accepted=(), rejected=(), status=True):
    ok = es.ScanCommandAttemptStatusEnum.COMPLETED if status else es.ScanCommandAttemptStatusEnum.ERROR
    acc = [SimpleNamespace(cipher_suite=SimpleNamespace(name=n, openssl_name=o)) for n, o in accepted]
    return SimpleNamespace(status=ok, result=SimpleNamespace(accepted_cipher_suites=acc, rejected_cipher_suites=list(rejected)))


def test_reading_a_command_sorts_each_refusal_by_what_it_proves():
    flagged = ("AES128-SHA", WEAK_RSA)
    sound = ("ECDHE-RSA-AES128-SHA", "TLS_ECDHE_RSA_WITH_AES_128_CBC_SHA")
    att = _attempt(
        accepted=[("TLS_AES_128_GCM_SHA256", "TLS_AES_128_GCM_SHA256")],
        rejected=[_rej(*flagged, "Server rejected the connection"),
                  _rej(*sound, "Server rejected the connection"),
                  _rej("DES-CBC3-SHA", "TLS_RSA_WITH_3DES_EDE_CBC_SHA", "TLS alert: handshake failure")],
    )
    rd = tsc.read_suite_command(att)
    assert rd.names == ("TLS_AES_128_GCM_SHA256",)
    assert [r for r, _ in rd.doubtful] == [WEAK_RSA]  # the flagged one in doubt only
    assert rd.inconclusive is False


@pytest.mark.parametrize("message", ["Connection to server timed out during the TLS handshake", "novel text", ""])
def test_a_timeout_or_unknown_message_makes_the_command_inconclusive_for_any_suite(message):
    att = _attempt(rejected=[_rej("ECDHE-RSA-AES128-SHA", "TLS_ECDHE_RSA_WITH_AES_128_CBC_SHA", message)])
    assert tsc.read_suite_command(att).inconclusive is True


def test_an_unreadable_rejected_list_is_inconclusive_and_not_finished_as_clean():
    class Boom:
        status = es.ScanCommandAttemptStatusEnum.COMPLETED

        @property
        def result(self):
            raise RuntimeError("boom")

    assert tsc.read_suite_command(Boom()) is None  # nothing readable at all: the command is missing
    att = _attempt()
    att.result.rejected_cipher_suites = 5  # not iterable
    assert tsc.read_suite_command(att).inconclusive is True


def test_a_reset_refusal_with_no_suite_object_is_inconclusive_not_ignored():
    att = _attempt(rejected=[SimpleNamespace(error_message="Server rejected the connection")])
    assert tsc.read_suite_command(att).inconclusive is True


def test_the_private_sslyze_api_failing_gives_null_never_clean_and_never_raises(monkeypatch):
    rd = tsc.SuiteReading(names=("TLS_AES_128_GCM_SHA256",), accepted=(("TLS_AES_128_GCM_SHA256", "TLS_AES_128_GCM_SHA256"),),
                          doubtful=((WEAK_RSA, "AES128-SHA"),), inconclusive=False)
    for exc in (ImportError("x"), AttributeError("x"), RuntimeError("x")):
        monkeypatch.setattr(tsc, "_handshake", lambda *a, **k: (_ for _ in ()).throw(exc))
        settled = tsc.settle_doubts(SimpleNamespace(), {"tls_1_2_cipher_suites": rd}, deadline_at=time.monotonic() + 30)
        assert settled == {"tls_1_2_cipher_suites": None}
    per, partial = tsc.per_command_from_readings({"tls_1_2_cipher_suites": rd}, {"tls_1_2_cipher_suites": None})
    assert per == {} and partial == set()  # not finished: the verdict cannot be clean


def test_a_settled_refusal_finishes_the_command_and_an_accepted_one_adds_the_weak_name():
    rd = tsc.SuiteReading(names=("TLS_AES_128_GCM_SHA256",), accepted=(), doubtful=((WEAK_RSA, "AES128-SHA"),), inconclusive=False)
    per, partial = tsc.per_command_from_readings({"a": rd}, {"a": ()})
    assert per == {"a": ["TLS_AES_128_GCM_SHA256"]} and partial == set()
    per, partial = tsc.per_command_from_readings({"a": rd}, {"a": (WEAK_RSA,)})
    assert per == {"a": ["TLS_AES_128_GCM_SHA256", WEAK_RSA]}


def test_a_weak_suite_seen_in_a_command_that_stayed_in_doubt_is_still_weak_never_null_or_clean():
    rd = tsc.SuiteReading(names=(WEAK_RSA,), accepted=(), doubtful=(), inconclusive=True)
    per, partial = tsc.per_command_from_readings({"a": rd}, {})
    assert per == {} and partial == {WEAK_RSA}  # not finished, but the flagged name it showed is kept
    verdict = tsc.judge_suite_commands(per, ["a"], {"a": "TLSv1.2"}, partial)
    assert verdict.verdict == "weak" and verdict.weak_names == (WEAK_RSA,)
    sound = tsc.SuiteReading(names=("TLS_AES_128_GCM_SHA256",), accepted=(), doubtful=(), inconclusive=True)
    per, partial = tsc.per_command_from_readings({"a": sound}, {})
    assert tsc.judge_suite_commands(per, ["a"], {"a": "TLSv1.2"}, partial).verdict is None


# ---------------------------------------------------------------- closure: one sequence per family, real scans
def _as_email_row(ep):
    ep.host, ep.port, ep.protocol, ep.service_detail = "mail.example.test", 465, "SMTPS", "SMTPS:465"
    return ep


def _as_broker_row(ep):
    ep.host, ep.port, ep.protocol, ep.service_detail = "10.0.0.5", 9093, "KAFKA-TLS", "KAFKA-TLS:9093"
    ep._family_confirmed = True
    return ep


def _throttle_that_resets_the_control(confirming):
    def react(h, i):
        return "reset" if (confirming.active or ends_in_a_weak_suite(h)) else None

    return EmailPeer("implicit", react=react, **THROTTLED_SERVER)


def _sequence(family, confirming):
    """weak server, then a server that resets the flagged probes and the control (NULL), then a clean one."""
    weak = lambda: EmailPeer("implicit", max_version=TLS12, ciphers="AES128-SHA")
    clean = lambda: EmailPeer("implicit", react=legacy_reset("reset"))
    out = []
    for make in (weak, lambda: _throttle_that_resets_the_control(confirming), clean):
        with make() as peer:
            out.append(scan(family, peer))
    return out


def test_closure_email_the_throttled_scan_does_not_close_the_finding_and_the_later_full_scan_does(tmp_path, confirming):
    from tests import test_email_closure_278 as tc

    db = str(tmp_path / "q.db")
    tc.init_db(db)
    weak, throttled, clean = (_as_email_row(e) for e in _sequence("email", confirming))
    assert (weak.tls_suite_check, throttled.tls_suite_check, clean.tls_suite_check) == ("weak", None, "clean")
    HIGH = "Weak cipher suite on email TLS endpoint"
    tc.scan(db, "s1", 0, [weak])
    assert tc.ports(db, "s1", HIGH, "open") == {465}
    tc.scan(db, "s2", 1, [throttled])
    assert tc.ports(db, "s2", HIGH, "closed") == set()
    tc.scan(db, "s3", 2, [clean])
    assert tc.ports(db, "s3", HIGH, "closed") == {465}


def test_closure_broker_the_throttled_scan_does_not_close_the_finding_and_the_later_full_scan_does(tmp_path, confirming):
    from tests import test_broker_closure_277 as tb

    db = str(tmp_path / "q.db")
    tb.init_db(db)
    weak, throttled, clean = (_as_broker_row(e) for e in _sequence("broker", confirming))
    assert (weak.tls_suite_check, throttled.tls_suite_check, clean.tls_suite_check) == ("weak", None, "clean")
    tb.scan(db, "s1", 0, kafka=[weak])
    assert tb.weak_finding_ports(db, "s1", "open") == {9093}
    tb.scan(db, "s2", 1, kafka=[throttled])
    assert tb.weak_finding_ports(db, "s2", "closed") == set()
    tb.scan(db, "s3", 2, kafka=[clean])
    assert tb.weak_finding_ports(db, "s3", "closed") == {9093}
