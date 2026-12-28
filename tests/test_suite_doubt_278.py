"""Phase 278 plan 06 Task 4 (D-56): a suite sslyze could not judge is never read as refused, email and broker.

sslyze 6 puts a suite into ``rejected_cipher_suites`` also when the probe timed out, the connection was reset
or closed, or the handshake was interrupted, and still marks the command COMPLETED. ``clean`` needs conclusive
answers: a TLS alert or protocol error is conclusive; a timeout, an unknown message or an unreadable result is
not; a reset or close is conclusive only after a confirmation (one handshake offering every flagged suite in
doubt of that version, then one control handshake with a suite known to be accepted).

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
    from sslyze.plugins.openssl_cipher_suites.cipher_suites import _TLS_OPENSSL_TO_RFC_NAMES_MAPPING as to_rfc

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


def scan(family: str, peer: EmailPeer, timeout: int = 5):
    if family == "email":
        return es.scan_one_email(peer.host, peer.port, "SMTPS", None, timeout)
    return bs._scan_one_sslyze_broker(peer.host, peer.port, timeout)


def confirmations(peer: EmailPeer) -> int:
    return sum(1 for c in peer.connections if c.get("ids") and is_confirmation({"ids": c["ids"]}))


def legacy_reset(kind):
    return lambda h, i: kind if h["max"] in ("1.0", "1.1") else None


def alert_proper_server(**kw):
    return EmailPeer("implicit", **kw)  # OpenSSL's own minimum: TLS 1.0/1.1 hellos get a real alert


# ---------------------------------------------------------------- a reset on a switched-off version is still clean
@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("kind", ["reset", "close"])
def test_a_server_that_resets_or_closes_every_tls10_and_tls11_hello_is_clean_after_the_confirmation(family, kind):
    with EmailPeer("implicit", react=legacy_reset(kind)) as peer:
        ep = scan(family, peer)
        n_confirm = confirmations(peer)
    assert ep is not None and ep.tls_suite_check == "clean", (family, kind)
    assert ep.tls_weak_suites is None
    assert (ep.tls_version, ep.tls_pfs_supported) == ("TLSv1.3", True)
    assert n_confirm >= 1  # the confirmation was made; it is the extra cost of the doubt


@pytest.mark.parametrize("family", FAMILIES)
def test_a_server_that_sends_proper_alerts_is_clean_with_no_extra_connection(family):
    with alert_proper_server(min_version=TLS12) as peer:
        ep = scan(family, peer)
        n_confirm = confirmations(peer)
    assert ep.tls_suite_check == "clean"
    assert n_confirm == 0


@pytest.mark.parametrize("family", FAMILIES)
def test_an_unflagged_suite_in_doubt_needs_no_confirmation(family):
    """Resets only for suites the predicate does not flag: nothing in doubt can hide a weak suite."""
    def react(h, i):
        ids = _suites(h)
        return "reset" if h["max"] == "1.2" and len(ids) == 1 and ids[0] in UNFLAGGED and ids[0] not in (0xC02F, 0xC030, 0xCCA8) else None

    with EmailPeer("implicit", react=react) as peer:
        ep = scan(family, peer)
        n_confirm = confirmations(peer)
    assert ep.tls_suite_check == "clean"
    assert n_confirm == 0


# ---------------------------------------------------------------- throttle: later accepted means weak
@pytest.mark.parametrize("family", FAMILIES)
def test_a_throttle_that_resets_flagged_suites_but_accepts_them_in_the_confirmation_is_weak_with_the_name(family):
    def react(h, i):
        return "reset" if is_single_flagged(h) else None

    with EmailPeer("implicit", min_version=TLS10, ciphers=ALL_SUITES, react=react) as peer:
        ep = scan(family, peer)
    assert ep.tls_suite_check == "weak"
    names = [n for n in (ep.tls_weak_suites or "").split(",") if n]
    assert names and all(is_weak_tls_suite(n) for n in names), ep.tls_weak_suites


@pytest.mark.parametrize("family", FAMILIES)
def test_a_throttle_that_still_resets_the_control_gives_null_never_clean(family):
    state = {"confirmed": False}

    def react(h, i):
        if is_confirmation(h):
            state["confirmed"] = True
            return "reset"
        if is_single_flagged(h) or state["confirmed"]:
            return "reset"
        return None

    with EmailPeer("implicit", min_version=TLS10, ciphers=ALL_SUITES, react=react) as peer:
        ep = scan(family, peer)
    assert ep is not None and ep.tls_suite_check is None
    assert ep.tls_version  # the stored fields are what the accepted suites show


@pytest.mark.parametrize("family", FAMILIES)
def test_a_timeout_on_one_flagged_suite_gives_null(family):
    state = {"done": False}

    def stall(phase, hello, index):
        if phase == "hello" and not state["done"] and is_single_flagged(hello):
            state["done"] = True
            return True
        return False

    with EmailPeer("implicit", stall=stall, stall_cap=30.0) as peer:
        ep = scan(family, peer, timeout=3)
    assert state["done"]
    assert ep is not None and ep.tls_suite_check is None
    assert ep.tls_version == "TLSv1.3"


@pytest.mark.parametrize("family", FAMILIES)
def test_a_weak_suite_found_is_kept_whatever_else_failed_and_no_confirmation_is_made(family):
    with EmailPeer("implicit", max_version=TLS12, ciphers="AES128-SHA", react=legacy_reset("reset")) as peer:
        ep = scan(family, peer)
        n_confirm = confirmations(peer)
    assert ep.tls_suite_check == "weak" and ep.tls_weak_suites == WEAK_RSA
    assert n_confirm == 0


# ---------------------------------------------------------------- the classifier and the reading, no network
def test_the_classifier_names_the_four_kinds_of_sslyze_message():
    c = tsc.classify_rejection
    for m in ("TLS alert: handshake failure", "TLS alert: protocol version ", "TLS error: no cipher match",
              "TLS error: wrong version number", "Server returned wrong certificate type"):
        assert c(m) == tsc.CONCLUSIVE, m
    for m in ("Server rejected the connection", "Server interrupted the TLS handshake",
              "Server closed the connection during the TLS handshake"):
        assert c(m) == tsc.CONFIRM, m
    for m in ("Connection to server timed out during the TLS handshake", "", None, "something else",
              "Connection to the server failed"):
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


def _throttle_that_resets_the_control():
    state = {"confirmed": False}

    def react(h, i):
        if is_confirmation(h):
            state["confirmed"] = True
            return "reset"
        return "reset" if (is_single_flagged(h) or state["confirmed"]) else None

    return EmailPeer("implicit", min_version=TLS10, ciphers=ALL_SUITES, react=react)


def _sequence(family):
    """weak server, then a server that resets the flagged probes and the control (NULL), then a clean one."""
    weak = lambda: EmailPeer("implicit", max_version=TLS12, ciphers="AES128-SHA")
    clean = lambda: EmailPeer("implicit", react=legacy_reset("reset"))
    out = []
    for make in (weak, _throttle_that_resets_the_control, clean):
        with make() as peer:
            out.append(scan(family, peer))
    return out


def test_closure_email_the_throttled_scan_does_not_close_the_finding_and_the_later_full_scan_does(tmp_path):
    from tests import test_email_closure_278 as tc

    db = str(tmp_path / "q.db")
    tc.init_db(db)
    weak, throttled, clean = (_as_email_row(e) for e in _sequence("email"))
    assert (weak.tls_suite_check, throttled.tls_suite_check, clean.tls_suite_check) == ("weak", None, "clean")
    HIGH = "Weak cipher suite on email TLS endpoint"
    tc.scan(db, "s1", 0, [weak])
    assert tc.ports(db, "s1", HIGH, "open") == {465}
    tc.scan(db, "s2", 1, [throttled])
    assert tc.ports(db, "s2", HIGH, "closed") == set()
    tc.scan(db, "s3", 2, [clean])
    assert tc.ports(db, "s3", HIGH, "closed") == {465}


def test_closure_broker_the_throttled_scan_does_not_close_the_finding_and_the_later_full_scan_does(tmp_path):
    from tests import test_broker_closure_277 as tb

    db = str(tmp_path / "q.db")
    tb.init_db(db)
    weak, throttled, clean = (_as_broker_row(e) for e in _sequence("broker"))
    assert (weak.tls_suite_check, throttled.tls_suite_check, clean.tls_suite_check) == ("weak", None, "clean")
    tb.scan(db, "s1", 0, kafka=[weak])
    assert tb.weak_finding_ports(db, "s1", "open") == {9093}
    tb.scan(db, "s2", 1, kafka=[throttled])
    assert tb.weak_finding_ports(db, "s2", "closed") == set()
    tb.scan(db, "s3", 2, kafka=[clean])
    assert tb.weak_finding_ports(db, "s3", "closed") == {9093}
