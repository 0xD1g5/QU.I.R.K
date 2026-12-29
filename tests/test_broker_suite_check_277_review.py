"""Phase 277 review CR-01 / CR-02 (D-36, D-37, D-38): "Weak cipher suite on broker TLS endpoint"
closes only on a complete suite enumeration that found nothing weak.

Before, closure took any broker row with a TLS version and no error as proof that the
weak suite was gone. Two sequences closed the HIGH while the server still accepted the
same weak suite:

* CR-01: a listed port gains TLS 1.3 and keeps its weak TLS 1.2 suite. The row stores
  only the first suite of the highest version (a TLS 1.3 suite), so it read as fixed.
* CR-02: a listed port 6380 is unlisted. Only the Redis handshake asks it afterwards and
  negotiates a strong suite; the enumeration that saw the weak one never ran.

Real drivers (Kafka, RabbitMQ, Redis), the real sslyze, the real dedupe, the real snapshot
writer and the real ``compute_closure`` against loopback TLS peers
(tests/broker_tls_helpers.py). Only the peers' suites change between two scans. The
default Redis TLS port is a free ephemeral port patched into ``REDIS_DEFAULT_PORTS`` so a
test never binds 6380.
"""
from __future__ import annotations

import re
import ssl
from pathlib import Path
from types import SimpleNamespace

import pytest

import quirk.scanner.broker_scanner as bs
from tests.broker_tls_helpers import TlsPeer
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.intelligence.scope_signature import (
    tls_suite_check_allows_closure,
    endpoint_has_family_evidence,
)
from quirk.models import CryptoEndpoint
from tests.test_broker_closure_277 import (  # noqa: F401
    HOST, S1, S2, db, row, scan, weak_finding_ports,
)

TLS12 = ssl.TLSVersion.TLSv1_2
RSA_ONLY = "AES256-GCM-SHA384"
ECDHE_ONLY = "ECDHE-RSA-AES256-GCM-SHA384"
BOTH = f"{RSA_ONLY}:{ECDHE_ONLY}"


def _drive(host, port, *, listed):
    """The three real drivers for one port; ``listed`` puts it in broker_targets."""
    ov = {host: [port]} if listed else {}
    kw = {"port_overrides": ov}
    k = bs.scan_kafka_targets([host], 5, "standard", **kw)
    r = bs.scan_rabbitmq_targets([host], None, None, 5, **kw)
    rd = bs.scan_redis_targets([host], 5, **kw)

    def own(rows):
        return [e for e in rows if e.port == port]

    return own(k), own(r), own(rd), ov


def _one_scan(db, sid, order, peer, *, listed):
    k, r, rd, ov = _drive(peer.host, peer.port, listed=listed)
    return scan(db, sid, order, kafka=k, amqp=r, redis=rd, listed=ov)


def _check(eps):
    return {getattr(e, "tls_suite_check", None) for e in eps}


@pytest.fixture(autouse=True)
def _no_enrichment(monkeypatch):
    """Admin-client and CONFIG GET enrichment have their own tests and cost minutes here."""
    monkeypatch.setattr(bs, "_enrich_kafka_admin", lambda *a, **k: {})
    monkeypatch.setattr(bs, "_enrich_redis_config", lambda *a, **k: {})


@pytest.fixture
def default_redis_port(monkeypatch):
    """A free port that plays 6380: only the Redis driver asks it, and only by default."""
    def make(peer):
        monkeypatch.setattr(bs, "REDIS_DEFAULT_PORTS", (6379, peer.port))
    return make


# --------------------------------------------------------------------------
# CR-01: TLS 1.3 enabled, the weak TLS 1.2 suite is still accepted
# --------------------------------------------------------------------------
def test_cr01_enabling_tls13_with_the_weak_tls12_suite_left_does_not_close(db):
    first = TlsPeer("kafka", max_version=TLS12, ciphers=BOTH)
    port = first.port
    with first:
        _one_scan(db, S1, 0, first, listed=True)
    assert weak_finding_ports(db, S1, "open") == {port}
    with TlsPeer("kafka", port=port, ciphers=BOTH) as second:
        result, eps = _one_scan(db, S2, 1, second, listed=True)
    assert [e.tls_version for e in eps] == ["TLSv1.3"], "the row stores the TLS 1.3 suite"
    assert weak_finding_ports(db, S2, "closed") == set(), result
    # Phase 278 D-18: the weak verdict now raises the finding itself, so scan 2 still has it open
    # (it used to be carried as refused_probe only because scan 2 raised no finding of its own).
    assert weak_finding_ports(db, S2, "open") == {port}, result
    assert result["closed"] == 0, result
    assert _check(eps) == {"weak"}


# --------------------------------------------------------------------------
# CR-02: unlisting 6380, and an RSA-only 6380 that gains an ECDHE suite
# --------------------------------------------------------------------------
def test_cr02_a_listed_port_unlisted_later_does_not_close(db, default_redis_port):
    with TlsPeer("redis", max_version=TLS12, ciphers=BOTH) as peer:
        default_redis_port(peer)
        _one_scan(db, S1, 0, peer, listed=True)
        assert weak_finding_ports(db, S1, "open") == {peer.port}
        result, eps = _one_scan(db, S2, 1, peer, listed=False)
    assert [e.protocol for e in eps] == ["REDIS-TLS"]
    assert "ECDHE" in eps[0].cipher_suite, "the handshake alone looks strong"
    assert weak_finding_ports(db, S2, "closed") == set(), result
    assert _check(eps) == {"weak"}


def test_cr02_an_rsa_only_default_port_that_gains_an_ecdhe_suite_does_not_close(db, default_redis_port):
    first = TlsPeer("redis", max_version=TLS12, ciphers=RSA_ONLY)
    port = first.port
    with first:
        default_redis_port(first)
        _one_scan(db, S1, 0, first, listed=False)
        assert weak_finding_ports(db, S1, "open") == {port}
    with TlsPeer("redis", port=port, max_version=TLS12, ciphers=BOTH) as second:
        result, eps = _one_scan(db, S2, 1, second, listed=False)
    assert "ECDHE" in eps[0].cipher_suite
    assert weak_finding_ports(db, S2, "closed") == set(), result
    assert _check(eps) == {"weak"}


# --------------------------------------------------------------------------
# a real fix still closes
# --------------------------------------------------------------------------
def test_a_real_fix_on_a_listed_port_closes(db):
    first = TlsPeer("kafka", max_version=TLS12, ciphers=BOTH)
    port = first.port
    with first:
        _one_scan(db, S1, 0, first, listed=True)
    assert weak_finding_ports(db, S1, "open") == {port}
    with TlsPeer("kafka", port=port, ciphers=ECDHE_ONLY) as fixed:
        result, eps = _one_scan(db, S2, 1, fixed, listed=True)
    assert weak_finding_ports(db, S2, "closed") == {port}, result
    assert _check(eps) == {"clean"}


def test_a_real_fix_on_a_default_redis_port_closes(db, default_redis_port):
    first = TlsPeer("redis", max_version=TLS12, ciphers=RSA_ONLY)
    port = first.port
    with first:
        default_redis_port(first)
        _one_scan(db, S1, 0, first, listed=False)
        assert weak_finding_ports(db, S1, "open") == {port}
    with TlsPeer("redis", port=port, ciphers=ECDHE_ONLY) as fixed:
        result, eps = _one_scan(db, S2, 1, fixed, listed=False)
    assert weak_finding_ports(db, S2, "closed") == {port}, result
    assert _check(eps) == {"clean"}


def test_sslyze_failing_on_a_default_redis_port_refuses(db, default_redis_port, monkeypatch):
    first = TlsPeer("redis", max_version=TLS12, ciphers=RSA_ONLY)
    port = first.port
    with first:
        default_redis_port(first)
        _one_scan(db, S1, 0, first, listed=False)
        assert weak_finding_ports(db, S1, "open") == {port}
    monkeypatch.setattr(bs, "_scan_one_sslyze_broker", lambda *a, **k: None)
    with TlsPeer("redis", port=port, ciphers=ECDHE_ONLY) as fixed:
        result, eps = _one_scan(db, S2, 1, fixed, listed=False)
    assert [e.protocol for e in eps] == ["REDIS-TLS"]
    assert weak_finding_ports(db, S2, "closed") == set(), result
    assert _check(eps) == {None}


# --------------------------------------------------------------------------
# the scope of D-37: one enumeration, only where no sslyze driver asks
# --------------------------------------------------------------------------
def _count_enumerations(monkeypatch):
    calls = []

    def fake(host, port, timeout, logger=None, *, outcome=None):
        calls.append(port)
        return None

    monkeypatch.setattr(bs, "_scan_one_sslyze_broker", fake)
    return calls


def test_redis_driver_enumerates_a_default_port_once_after_the_ping(default_redis_port, monkeypatch):
    calls = _count_enumerations(monkeypatch)
    with TlsPeer("redis", max_version=TLS12, ciphers=BOTH) as peer:
        default_redis_port(peer)
        rows = bs.scan_redis_targets([peer.host], 5, port_overrides={})
    assert [r.protocol for r in rows if r.port == peer.port] == ["REDIS-TLS"]
    assert calls == [peer.port]


def test_redis_driver_does_not_enumerate_a_listed_port(default_redis_port, monkeypatch):
    """A listed port is enumerated by the Kafka and RabbitMQ drivers already."""
    calls = _count_enumerations(monkeypatch)
    with TlsPeer("redis", max_version=TLS12, ciphers=BOTH) as peer:
        default_redis_port(peer)
        bs.scan_redis_targets([peer.host], 5, port_overrides={peer.host: [peer.port]})
    assert calls == []


@pytest.mark.parametrize("family", ["kafka", "amqp", "silent"])
def test_redis_driver_does_not_enumerate_a_port_that_did_not_answer_the_ping(
    family, default_redis_port, monkeypatch,
):
    calls = _count_enumerations(monkeypatch)
    with TlsPeer(family, max_version=TLS12, ciphers=BOTH) as peer:
        default_redis_port(peer)
        bs.scan_redis_targets([peer.host], 2, port_overrides={})
    assert calls == []


def test_redis_driver_does_not_enumerate_a_guessed_host_that_stayed_silent(default_redis_port, monkeypatch):
    calls = _count_enumerations(monkeypatch)
    with TlsPeer("silent", max_version=TLS12, ciphers=BOTH) as peer:
        default_redis_port(peer)
        rows = bs.scan_redis_targets([peer.host], 2, speculative_hosts=[peer.host])
    assert rows == [] and calls == []


def test_redis_row_keeps_the_handshakes_version_suite_and_certificate(default_redis_port):
    """D-37 fills one column; nothing a score or finding reads changes."""
    with TlsPeer("redis", max_version=TLS12, ciphers=BOTH) as peer:
        default_redis_port(peer)
        enumerated = bs.scan_redis_targets([peer.host], 5, port_overrides={})
        bs_off = []
        orig = bs._scan_one_sslyze_broker
        try:
            bs._scan_one_sslyze_broker = lambda *a, **k: None
            bs_off = bs.scan_redis_targets([peer.host], 5, port_overrides={})
        finally:
            bs._scan_one_sslyze_broker = orig
    cols = [c.name for c in CryptoEndpoint.__table__.columns if c.name not in ("id", "tls_suite_check", "tls_weak_suites", "scanned_at")]
    a = next(e for e in enumerated if e.port == peer.port)
    b = next(e for e in bs_off if e.port == peer.port)
    assert a.tls_suite_check == "weak" and b.tls_suite_check is None
    assert {c: getattr(a, c) for c in cols} == {c: getattr(b, c) for c in cols}


# --------------------------------------------------------------------------
# rows and the verdict: merge, closure predicate, aliases, old rows
# --------------------------------------------------------------------------
def _tls(label="KAFKA-TLS", check=None, **kw):
    return CryptoEndpoint(host=HOST, port=9093, protocol=label, tls_suite_check=check, **kw)


@pytest.mark.parametrize("verdicts,expected", [
    (["weak"], False), (["clean"], True), ([None], False), ([], True),
    (["clean", "weak"], False), (["clean", None], True), (["weak", None], False),
    (["junk"], False),
], ids=lambda v: str(v))
def test_predicate_truth_table(verdicts, expected):
    rows = [_tls(check=v) for v in verdicts]
    assert tls_suite_check_allows_closure(rows) is expected


def test_predicate_plaintext_rows_do_not_vouch_for_a_tls_row():
    plain = CryptoEndpoint(host=HOST, port=9093, protocol="KAFKA-PLAIN")
    assert tls_suite_check_allows_closure([plain]) is True
    assert tls_suite_check_allows_closure([plain, _tls(check=None)]) is False
    assert tls_suite_check_allows_closure([plain, _tls(check="weak")]) is False


@pytest.mark.parametrize("checks,expected", [
    (["clean", "weak"], "weak"), (["weak", "clean"], "weak"), (["clean", None], "clean"),
    ([None, "clean"], "clean"), ([None, None], None), (["clean", "clean"], "clean"),
])
def test_merge_keeps_the_verdict_of_the_whole_group(checks, expected):
    import run_scan

    rows = [row(("KAFKA-TLS", "AMQPS", "REDIS-TLS")[i], 9093, weak=False, confirmed=i == 0)
            for i in range(len(checks))]
    for ep, c in zip(rows, checks):
        ep.tls_suite_check = c
        ep._enumerated = c == "clean"
    k, r, rd = run_scan._dedupe_broker_api_error_rows(rows[:1], rows[1:2], rows[2:])
    kept = k + r + rd
    assert len(kept) == 1 and kept[0].tls_suite_check == expected


def test_merge_a_row_that_stored_a_flagged_suite_is_weak_even_when_another_says_clean():
    import run_scan

    a = row("KAFKA-TLS", 9093, weak=False, confirmed=True)
    b = row("REDIS-TLS", 9093, weak=True, confirmed=False)
    a.tls_suite_check = "clean"
    a._enumerated = True
    k, r, rd = run_scan._dedupe_broker_api_error_rows([a], [], [b])
    assert (k + r + rd)[0].tls_suite_check == "weak"


def test_closure_a_row_from_before_the_column_never_closes_the_weak_cipher_finding(db):
    """The suite looks fine, the enumeration is complete, but no verdict was recorded."""
    scan(db, S1, 0, kafka=[row("KAFKA-TLS", 9093, weak=True, confirmed=True)])
    old = row("KAFKA-TLS", 9093, weak=False, confirmed=True)
    old.tls_suite_check = None
    old._enumerated = True
    result, _ = scan(db, S2, 1, kafka=[old])
    assert weak_finding_ports(db, S2, "closed") == set(), result
    assert result["refused_probe"] >= 1


def test_closure_a_verdict_of_weak_never_closes_even_when_the_stored_suite_is_strong(db):
    scan(db, S1, 0, kafka=[row("KAFKA-TLS", 9093, weak=True, confirmed=True)])
    ep = row("KAFKA-TLS", 9093, weak=False, confirmed=True)
    ep.tls_suite_check = "weak"
    result, _ = scan(db, S2, 1, kafka=[ep])
    assert weak_finding_ports(db, S2, "closed") == set(), result


def test_closure_host_aliases_are_read_on_the_current_name(db):
    """A renamed host: the verdict that counts is the one of the current name's rows."""
    old_name, new_name = "10.0.0.5", "broker-new.example"
    scan(db, S1, 0, kafka=[row("KAFKA-TLS", 9093, weak=True, confirmed=True, host=old_name)])
    bad = row("KAFKA-TLS", 9093, weak=False, confirmed=True, host=new_name)
    bad.tls_suite_check = "weak"
    result, _ = scan(db, S2, 1, kafka=[bad], aliases={old_name: new_name})
    assert weak_finding_ports(db, S2, "closed") == set(), result


def test_closure_host_aliases_close_on_a_clean_verdict_of_the_current_name(db):
    old_name, new_name = "10.0.0.5", "broker-new.example"
    scan(db, S1, 0, kafka=[row("KAFKA-TLS", 9093, weak=True, confirmed=True, host=old_name)])
    good = row("KAFKA-TLS", 9093, weak=False, confirmed=True, host=new_name)
    result, _ = scan(db, S2, 1, kafka=[good], aliases={old_name: new_name})
    assert weak_finding_ports(db, S2, "closed") == {9093}, result


def test_closure_other_titles_of_the_port_keep_todays_rule(db):
    """Only this one title needs the verdict: a plaintext listener finding closes without it."""
    plain = CryptoEndpoint(host=HOST, port=9092, protocol="KAFKA-PLAIN", service_detail="KAFKA-PLAIN:9092")
    scan(db, S1, 0, kafka=[plain])
    tls = row("KAFKA-TLS", 9092, weak=False, confirmed=True)
    tls.tls_suite_check = None
    result, _ = scan(db, S2, 1, kafka=[tls])
    from quirk.db import get_session
    from quirk.models import RemediationItemFingerprint as F

    with get_session(db) as s:
        closed = {r.finding_title for r in s.query(F).filter_by(scan_run_id=S2, state="closed")}
    assert "Plaintext Kafka listener detected" in closed, result


def test_a_row_with_sslyze_fallback_set_closes_no_title():
    """Decided, not loosened: a partial measurement is not evidence for any title.

    The weak-cipher title now has its own verdict check, so the per-row rule could
    be relaxed for other titles, but a broker row carries no other title today and
    ``sslyze_fallback`` also marks an sslyze API error. It stays a refusal.
    """
    ep = row("KAFKA-TLS", 9093, weak=False, confirmed=True)
    ep.tls_suite_check = "clean"
    assert endpoint_has_family_evidence(ep, "broker")
    ep.sslyze_fallback = "error"
    assert not endpoint_has_family_evidence(ep, "broker")


def test_the_closure_title_is_the_title_the_evaluator_emits():
    from quirk.intelligence import closure

    titles = {f["title"] for f in derive_report_findings([row("KAFKA-TLS", 9093, weak=True, confirmed=True)])}
    assert closure._BROKER_WEAK_CIPHER_TITLE in titles


def test_the_predicate_lives_in_weak_crypto_and_the_narrow_one_is_gone():
    """Phase 278 D-35: one predicate, in weak_crypto; the evaluator no longer re-exports a second."""
    from quirk.engine import findings_evaluator as fe
    from quirk.util import weak_crypto

    assert not hasattr(fe, "is_weak_broker_cipher") and not hasattr(weak_crypto, "is_weak_broker_cipher")
    assert weak_crypto.is_weak_tls_suite("TLS_RSA_WITH_AES_256_GCM_SHA384")
    assert not weak_crypto.is_weak_tls_suite("TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384")
    assert not weak_crypto.is_weak_tls_suite("TLS_AES_256_GCM_SHA384")


# --------------------------------------------------------------------------
# D-38: nothing a score, finding or finding text reads changes
# --------------------------------------------------------------------------
@pytest.mark.parametrize("verdict", [None, "clean"])
def test_findings_and_their_texts_do_not_depend_on_the_verdict(verdict):
    """Phase 278 D-18 replaced the 277 D-38 rule for ``weak`` (it now raises the finding, see
    tests/test_broker_weak_suite_finding_278.py); NULL and ``clean`` still change nothing."""
    base = [row("KAFKA-TLS", 9093, weak=True, confirmed=True), row("REDIS-TLS", 6380, weak=False, confirmed=True)]
    plain = [e for e in derive_report_findings(base)]
    for e in base:
        e.tls_suite_check = verdict
    assert derive_report_findings(base) == plain


def test_only_the_named_modules_read_the_column():
    """Phase 278 D-18 changed the 277 rule: the weak verdict now raises the finding and the charge, but
    only through ONE reader, ``weak_crypto.has_weak_tls_suite``; the evaluator and the evidence builder
    call it and never name the column themselves."""
    root = Path(__file__).resolve().parent.parent
    readers = {
        str(p.relative_to(root)).replace("\\", "/")
        for p in list((root / "quirk").rglob("*.py")) + [root / "run_scan.py"]
        if re.search(r"\btls_suite_check\b", p.read_text(encoding="utf-8", errors="replace"))
    }
    assert readers == {
        "quirk/db.py", "quirk/models.py", "quirk/scanner/broker_scanner.py",
        "quirk/scanner/tls_suite_check.py", "quirk/util/weak_crypto.py",
        "quirk/scanner/email_scanner.py",  # Phase 278 plan 06: writes the verdict of its own enumeration
        "quirk/engine/findings_evaluator.py",  # imports the text helper from quirk.scanner.tls_suite_check
        "quirk/intelligence/scope_signature.py", "run_scan.py",
        "quirk/dashboard/api/routes/scan.py",  # Phase 278 A-IN-01: imports parse_weak_names from the module; the column is read through it
    }
