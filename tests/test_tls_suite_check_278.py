"""Phase 278 plan 05 (D-20, D-21, D-38, D-45): the TLS suite verdict and the names that made it weak.

``tls_suite_check`` (renamed from the never-released ``broker_suite_check``) holds the verdict of a
complete enumeration; ``tls_weak_suites`` holds the weak suite names beside it. A ``weak`` verdict
always travels with its names (every broker driver, the Redis path, the row merge), names never
appear without ``weak``, and a stored name is bounded by the writer.
"""
from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import quirk.scanner.broker_scanner as bs
from quirk.models import CryptoEndpoint
from quirk.scanner import tls_suite_check as tsc

OK = bs.ScanCommandAttemptStatusEnum.COMPLETED
ERR = bs.ScanCommandAttemptStatusEnum.ERROR
STRONG12 = "TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384"
STRONG13 = "TLS_AES_256_GCM_SHA384"
WEAK_A = "TLS_RSA_WITH_AES_128_CBC_SHA"
WEAK_B = "TLS_RSA_WITH_3DES_EDE_CBC_SHA"
SORTED_AB = ",".join(sorted([WEAK_A, WEAK_B]))
ATTRS = {"1.0": "tls_1_0_cipher_suites", "1.1": "tls_1_1_cipher_suites",
         "1.2": "tls_1_2_cipher_suites", "1.3": "tls_1_3_cipher_suites"}
FULL_CLEAN = {"1.0": [], "1.1": [], "1.2": [STRONG12], "1.3": [STRONG13]}


def _attempt(names, status=OK):
    a = MagicMock()
    a.status = status
    a.result.accepted_cipher_suites = [SimpleNamespace(cipher_suite=SimpleNamespace(name=n)) for n in names]
    return a


def _fake_scanner(monkeypatch, versions):
    result = MagicMock()
    result.scan_status = bs.ServerScanStatusEnum.COMPLETED
    scan = SimpleNamespace(certificate_info=MagicMock(status=ERR))
    for key, attr in ATTRS.items():
        spec = versions.get(key)
        if spec is None:
            setattr(scan, attr, None)
        elif isinstance(spec, tuple):
            setattr(scan, attr, _attempt(*spec))
        else:
            setattr(scan, attr, _attempt(spec))
    result.scan_result = scan
    scanner = MagicMock()
    scanner.get_results.side_effect = lambda: iter([result])
    monkeypatch.setattr(bs, "SslyzeScanner", MagicMock(return_value=scanner))


# --------------------------------------------------------------------------
# the shared helper
# --------------------------------------------------------------------------
REQUIRED = ("tls_1_0_cipher_suites", "tls_1_1_cipher_suites", "tls_1_2_cipher_suites", "tls_1_3_cipher_suites")
VERSION_OF = {"tls_1_0_cipher_suites": "TLSv1.0", "tls_1_1_cipher_suites": "TLSv1.1",
              "tls_1_2_cipher_suites": "TLSv1.2", "tls_1_3_cipher_suites": "TLSv1.3"}


def _judge(**by_attr):
    per = {a: by_attr.get(a) for a in REQUIRED}
    return tsc.judge_suite_commands(per, REQUIRED, VERSION_OF)


def test_judge_clean_needs_every_required_command_and_one_accepted_suite():
    ok = _judge(tls_1_0_cipher_suites=[], tls_1_1_cipher_suites=[],
                tls_1_2_cipher_suites=[STRONG12], tls_1_3_cipher_suites=[STRONG13])
    assert ok.verdict == "clean" and ok.weak_names == ()
    assert ok.accepted_versions == {"TLSv1.2", "TLSv1.3"}
    partial = _judge(tls_1_0_cipher_suites=None, tls_1_1_cipher_suites=[],
                     tls_1_2_cipher_suites=[STRONG12], tls_1_3_cipher_suites=[STRONG13])
    assert partial.verdict is None and partial.weak_names == ()
    nothing = _judge(tls_1_0_cipher_suites=[], tls_1_1_cipher_suites=[],
                     tls_1_2_cipher_suites=[], tls_1_3_cipher_suites=[])
    assert nothing.verdict is None


def test_judge_weak_is_weak_whatever_else_failed_and_carries_sorted_unique_names():
    v = _judge(tls_1_0_cipher_suites=[WEAK_B, WEAK_A], tls_1_1_cipher_suites=[WEAK_A],
               tls_1_2_cipher_suites=None, tls_1_3_cipher_suites=[STRONG13])
    assert v.verdict == "weak"
    assert v.weak_names == tuple(sorted({WEAK_A, WEAK_B}))


def test_judge_names_only_the_flagged_suites():
    v = _judge(tls_1_2_cipher_suites=[STRONG12, WEAK_A], tls_1_3_cipher_suites=[STRONG13])
    assert v.weak_names == (WEAK_A,)


# --------------------------------------------------------------------------
# the writer bounds the names (D-20, D-45)
# --------------------------------------------------------------------------
def test_encode_sorts_dedupes_and_joins_by_comma():
    assert tsc.encode_weak_names([WEAK_B, WEAK_A, WEAK_A]) == SORTED_AB


def test_encode_keeps_at_most_twelve_and_counts_the_rest():
    names = [f"TLS_RSA_WITH_X{i:02d}_CBC_SHA" for i in range(15)]
    out = tsc.encode_weak_names(names)
    parts = out.split(",")
    assert parts[:12] == sorted(names)[:12] and parts[12] == "+3 more" and len(parts) == 13


@pytest.mark.parametrize("bad", ["TLS RSA", "TLS_RSA<script>", "A\nB", "A|B", "A,B", "x" * 65, "", "é_WITH"])
def test_encode_drops_names_outside_the_shape(bad):
    assert tsc.encode_weak_names([bad, WEAK_A]) == WEAK_A


def test_encode_returns_none_when_no_valid_name_is_left():
    assert tsc.encode_weak_names([]) is None
    assert tsc.encode_weak_names(["<b>", "x" * 100]) is None


def test_encode_ten_thousand_names_is_bounded_and_fast():
    names = ["TLS_RSA_WITH_N%05d_CBC_SHA" % i for i in range(10_000)]
    t0 = time.monotonic()
    out = tsc.encode_weak_names(names)
    assert time.monotonic() - t0 < 2.0
    assert len(out) <= 12 * 65 + 20 and out.endswith("+9988 more")


# --------------------------------------------------------------------------
# every broker driver: weak never without names, names never without weak (D-38)
# --------------------------------------------------------------------------
def _assert_pair(ep):
    verdict, names = ep.tls_suite_check, ep.tls_weak_suites
    assert (verdict == "weak") == bool(names), (verdict, names)


def _stub_greeting(monkeypatch):
    monkeypatch.setattr(bs, "_tls_greeting", lambda *a, **k: True)
    monkeypatch.setattr(bs, "_enrich_kafka_admin", lambda *a, **k: None)


CASES = {
    "weak_on_tls10": {**FULL_CLEAN, "1.0": [WEAK_A]},
    "weak_behind_tls13": {**FULL_CLEAN, "1.2": [STRONG12, WEAK_B]},
    "two_weak": {**FULL_CLEAN, "1.1": [WEAK_A], "1.2": [STRONG12, WEAK_B]},
    "clean": FULL_CLEAN,
    "partial": {**FULL_CLEAN, "1.1": ([], ERR)},
    "weak_and_partial": {**FULL_CLEAN, "1.0": [WEAK_A], "1.2": ([], ERR)},
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_kafka_and_rabbitmq_rows_pair_verdict_and_names(monkeypatch, case):
    _stub_greeting(monkeypatch)
    _fake_scanner(monkeypatch, CASES[case])
    for ep in (bs.scan_one_kafka("127.0.0.1", 9093, 2, probe_mode="tls"),
               bs.scan_one_rabbitmq("127.0.0.1", 5671, 2, probe_mode="tls")):
        _assert_pair(ep)
        if "weak" in case:
            assert ep.tls_suite_check == "weak"
            assert WEAK_A in ep.tls_weak_suites or WEAK_B in ep.tls_weak_suites
        elif case == "clean":
            assert ep.tls_suite_check == "clean" and ep.tls_weak_suites is None
        else:
            assert ep.tls_suite_check is None and ep.tls_weak_suites is None


def test_the_stored_row_is_unchanged_by_the_names(monkeypatch):
    """D-21: version, suite and flags are those of the highest version; the names add nothing else."""
    _fake_scanner(monkeypatch, {**FULL_CLEAN, "1.0": [WEAK_A, WEAK_B], "1.2": [STRONG12, WEAK_A]})
    ep = bs._scan_one_sslyze_broker("127.0.0.1", 9093, 2)
    assert (ep.tls_version, ep.cipher_suite) == ("TLSv1.3", STRONG13)
    assert ep.tls_weak_suites == SORTED_AB


# --------------------------------------------------------------------------
# the Redis path copies verdict AND names, and clears both when it withdraws (D-38)
# --------------------------------------------------------------------------
def _redis_row(version="TLSv1.3"):
    ep = CryptoEndpoint(host="127.0.0.1", port=6380, protocol="REDIS-TLS", tls_version=version,
                        cipher_suite=STRONG13)
    ep._family_confirmed = True
    return ep


def test_redis_tls13_handshake_with_a_weak_suite_behind_it_stores_weak_and_names(monkeypatch):
    _fake_scanner(monkeypatch, {**FULL_CLEAN, "1.2": [STRONG12, WEAK_A, WEAK_B]})
    ep = _redis_row("TLSv1.3")
    bs._redis_suite_check(ep, "127.0.0.1", 6380, 2)
    assert ep.tls_suite_check == "weak"
    assert ep.tls_weak_suites == SORTED_AB
    assert (ep.tls_version, ep.cipher_suite) == ("TLSv1.3", STRONG13)


def test_redis_clean_case_has_no_names(monkeypatch):
    _fake_scanner(monkeypatch, FULL_CLEAN)
    ep = _redis_row("TLSv1.3")
    bs._redis_suite_check(ep, "127.0.0.1", 6380, 2)
    assert ep.tls_suite_check == "clean" and ep.tls_weak_suites is None


def test_redis_withdrawn_verdict_clears_both(monkeypatch):
    enumerated = CryptoEndpoint(host="127.0.0.1", port=6380, protocol="KAFKA-TLS", tls_suite_check="clean")
    enumerated._accepted_versions = {"TLSv1.3"}
    monkeypatch.setattr(bs, "_scan_one_sslyze_broker", lambda *a, **k: enumerated)
    ep = _redis_row("TLSv1.2")
    ep.tls_suite_check, ep.tls_weak_suites = "weak", WEAK_A  # an earlier value on the row
    bs._redis_suite_check(ep, "127.0.0.1", 6380, 2)
    assert ep.tls_suite_check is None and ep.tls_weak_suites is None


def test_redis_failed_enumeration_clears_both(monkeypatch):
    monkeypatch.setattr(bs, "_scan_one_sslyze_broker", lambda *a, **k: None)
    ep = _redis_row()
    ep.tls_suite_check, ep.tls_weak_suites = "weak", WEAK_A
    bs._redis_suite_check(ep, "127.0.0.1", 6380, 2)
    assert ep.tls_suite_check is None and ep.tls_weak_suites is None


def test_redis_docstring_no_longer_says_it_copies_only_the_verdict():
    assert "copies only" not in (bs._redis_suite_check.__doc__ or "")


# --------------------------------------------------------------------------
# the old column is gone from the model; both new ones travel the push wire
# --------------------------------------------------------------------------
def test_model_has_the_renamed_and_the_names_column_and_not_the_old_one():
    cols = {c.name for c in CryptoEndpoint.__table__.columns}
    assert {"tls_suite_check", "tls_weak_suites"} <= cols and "broker_suite_check" not in cols


def test_both_columns_round_trip_through_the_wire_and_the_console_ingest(tmp_path, monkeypatch):
    import json
    import uuid
    from datetime import datetime, timezone

    from quirk.cli.console_cmd import SKIP_PUSH_CHECK_FOR_TESTS, _ingest_envelope
    from quirk.cli.sensor_cmd import _endpoint_to_dict
    from quirk.db import get_session, init_db
    from quirk.models import Sensor

    db_path = str(tmp_path / "wire.db")
    init_db(db_path)
    sensor_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    with get_session(db_path) as s:
        s.add(Sensor(sensor_id=sensor_id, segment="dmz", enrolled_at=now, expected_cadence_minutes=60))
        s.commit()
    monkeypatch.setattr("quirk.dashboard.api.deps._default_db_path", lambda: db_path)
    ep = CryptoEndpoint(host="b.example", port=9093, protocol="KAFKA-TLS", scanned_at=now,
                        tls_version="TLSv1.3", cipher_suite=STRONG13,
                        tls_suite_check="weak", tls_weak_suites=f"{WEAK_A},{WEAK_B}")
    findings = json.loads(json.dumps([_endpoint_to_dict(ep)]))
    env = {"payload_id": str(uuid.uuid4()), "pushed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "schema_version": "1.1.0", "sensor_version": "5.35.0", "sensor_id": sensor_id, "segment": "dmz",
           "findings": findings}
    _ingest_envelope(env, config_path="", skip_replay_window=True, push_body=SKIP_PUSH_CHECK_FOR_TESTS)
    with get_session(db_path) as s:
        row = s.query(CryptoEndpoint).filter_by(host="b.example", port=9093).one()
        assert row.tls_suite_check == "weak" and row.tls_weak_suites == f"{WEAK_A},{WEAK_B}"


# ==========================================================================
# Task 2: one predicate (D-35), the row merge keeps verdict and names (D-38, D-47), kinds
# ==========================================================================
import itertools

import run_scan
from quirk.util import weak_crypto as wc


def _all_suite_names():
    from sslyze.plugins.openssl_cipher_suites import cipher_suites as cs

    names = set()
    for m in (cs._SSLV2_OPENSSL_TO_RFC_NAMES_MAPPING, cs._TLS_OPENSSL_TO_RFC_NAMES_MAPPING):
        names |= set(m) | set(m.values())
    names |= {"DES-CBC3-SHA", "EDH-RSA-DES-CBC3-SHA", "AES128-SHA", "AES256-SHA", "ECDHE-RSA-AES128-SHA",
              "ECDHE-RSA-AES256-SHA", "DHE-RSA-AES128-SHA", "ECDHE-RSA-AES128-GCM-SHA256", "AES128-GCM-SHA256",
              "ECDHE-RSA-DES-CBC3-SHA", "RC4-SHA", "ECDHE-RSA-RC4-SHA", "TLS_AES_256_GCM_SHA384",
              "TLS_CHACHA20_POLY1305_SHA256", "NULL-SHA", "EXP-RC4-MD5", "ADH-AES128-SHA", "AECDH-NULL-SHA"}
    return sorted(names)


def _old_narrow(cipher):
    """The Phase 277 broker FINDING rule (is_weak_broker_cipher, removed in Phase 278 plan 05 task 3), copied
    here as the reference the new predicate must cover."""
    c = (cipher or "").upper()
    return (
        c.startswith("TLS_RSA_WITH_")
        or any(s in c for s in ("AES128-SHA", "AES256-SHA", "3DES", "RC4", "DES-CBC"))
    ) and "ECDHE" not in c and "DHE" not in c


def _old_counter(cipher):
    """The Phase 277 counter rule, copied here as the reference the new predicate must equal."""
    c = str(cipher or "").upper()
    return bool(c) and (
        c.startswith("TLS_RSA_WITH_")
        or wc.is_weak_cipher(c)
        or (any(s in c for s in ("AES128-SHA", "AES256-SHA")) and "ECDHE" not in c and "DHE" not in c)
    )


def test_the_shared_predicate_answers_like_the_old_counter_for_every_name():
    names = _all_suite_names()
    assert len(names) > 400  # non-vacuity
    assert [n for n in names if wc.is_weak_tls_suite(n) != _old_counter(n)] == []
    assert wc.is_weak_tls_suite(None) is False and wc.is_weak_tls_suite("") is False


def test_nothing_the_old_broker_or_email_finding_flagged_is_lost():
    from datetime import datetime

    from quirk.engine.findings_evaluator import _email_pairs

    ref = datetime(2026, 12, 28)
    lost = []
    for n in _all_suite_names():
        old_broker = _old_narrow(n)
        email_rows = [CryptoEndpoint(id=1, host="m", port=25, protocol="SMTP-STARTTLS", tls_version="TLSv1.2",
                                     cipher_suite=n, scanned_at=ref)]
        old_email = any(f.get("title") == "Weak cipher suite on email TLS endpoint" for f, _ in _email_pairs(email_rows))
        if (old_broker or old_email) and not wc.is_weak_tls_suite(n):
            lost.append(n)
    assert lost == []


@pytest.mark.parametrize("name", [
    "TLS_ECDHE_RSA_WITH_AES_128_CBC_SHA", "TLS_DHE_RSA_WITH_AES_128_CBC_SHA", "ECDHE-RSA-AES128-SHA",
    "DHE-RSA-AES256-SHA", "TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384", "TLS_AES_256_GCM_SHA384",
])
def test_ecdhe_and_dhe_with_aes_cbc_and_aead_suites_stay_unflagged(name):
    assert wc.is_weak_tls_suite(name) is False


def test_scanner_verdict_uses_the_wide_predicate(monkeypatch):
    """A NULL or anonymous suite the old finding rule did not flag makes the verdict weak now."""
    null = "TLS_ECDHE_RSA_WITH_NULL_SHA"
    anon = "TLS_DH_anon_WITH_AES_256_CBC_SHA256"
    _fake_scanner(monkeypatch, {**FULL_CLEAN, "1.2": [STRONG12, null, anon]})
    ep = bs._scan_one_sslyze_broker("127.0.0.1", 9093, 2)
    assert ep.tls_suite_check == "weak"
    assert ep.tls_weak_suites == ",".join(sorted([null, anon]))
    assert (ep.tls_version, ep.cipher_suite) == ("TLSv1.3", STRONG13)  # D-21: stored suite untouched
    _fake_scanner(monkeypatch, {**FULL_CLEAN, "1.2": [STRONG12, "TLS_ECDHE_RSA_WITH_AES_128_CBC_SHA"]})
    assert bs._scan_one_sslyze_broker("127.0.0.1", 9093, 2).tls_suite_check == "clean"


# --- kinds (the texts) ----------------------------------------------------
@pytest.mark.parametrize("name,kinds", [
    ("TLS_RSA_WITH_AES_128_CBC_SHA", {"no_forward_secrecy"}),
    ("TLS_RSA_WITH_NULL_SHA", {"no_encryption", "no_forward_secrecy"}),
    ("TLS_ECDHE_RSA_WITH_NULL_SHA", {"no_encryption"}),
    ("TLS_ECDH_anon_WITH_NULL_SHA", {"no_encryption", "no_authentication"}),
    ("TLS_DH_anon_WITH_AES_128_CBC_SHA", {"no_authentication"}),
    ("ADH-AES128-SHA", {"no_authentication"}),
    ("AECDH-AES256-SHA", {"no_authentication"}),
    ("TLS_RSA_EXPORT_WITH_RC4_40_MD5", {"export", "broken_cipher", "no_forward_secrecy"}),
    ("TLS_RSA_EXPORT_WITH_RC2_CBC_40_MD5", {"export", "broken_cipher", "no_forward_secrecy"}),
    ("TLS_DHE_RSA_EXPORT_WITH_DES40_CBC_SHA", {"export", "broken_cipher"}),
    ("TLS_RSA_WITH_DES_CBC_SHA", {"broken_cipher", "no_forward_secrecy"}),
    ("TLS_RSA_WITH_3DES_EDE_CBC_SHA", {"broken_cipher", "no_forward_secrecy"}),
    ("TLS_ECDHE_RSA_WITH_3DES_EDE_CBC_SHA", {"broken_cipher"}),
    ("TLS_DHE_RSA_WITH_3DES_EDE_CBC_SHA", {"broken_cipher"}),
    ("TLS_RSA_WITH_RC4_128_SHA", {"broken_cipher", "no_forward_secrecy"}),
    ("TLS_ECDHE_RSA_WITH_RC4_128_SHA", {"broken_cipher"}),
    ("TLS_RSA_WITH_IDEA_CBC_SHA", {"broken_cipher", "no_forward_secrecy"}),
    ("TLS_RSA_WITH_RC4_128_MD5", {"broken_cipher", "no_forward_secrecy"}),
    ("DES-CBC3-SHA", {"broken_cipher", "no_forward_secrecy"}),
    ("AES128-SHA", {"no_forward_secrecy"}),
    ("NULL-SHA", {"no_encryption", "no_forward_secrecy"}),
    ("EXP-RC4-MD5", {"export", "broken_cipher", "no_forward_secrecy"}),
    ("EDH-RSA-DES-CBC3-SHA", {"broken_cipher"}),
    ("ECDHE-RSA-DES-CBC3-SHA", {"broken_cipher"}),
    ("DH-RSA-AES128-SHA", {"no_forward_secrecy"}),
    ("ECDH-ECDSA-AES256-SHA", {"no_forward_secrecy"}),
    ("TLS_ECDH_RSA_WITH_3DES_EDE_CBC_SHA", {"broken_cipher", "no_forward_secrecy"}),
])
def test_kinds_of_a_suite(name, kinds):
    assert wc.is_weak_tls_suite(name)
    assert wc.weak_tls_suite_kinds(name) == frozenset(kinds)


def test_every_flagged_name_has_a_kind_and_no_kind_is_claimed_for_an_unflagged_name():
    flagged = [n for n in _all_suite_names() if wc.is_weak_tls_suite(n)]
    assert len(flagged) > 100
    assert [n for n in flagged if not wc.weak_tls_suite_kinds(n)] == []
    assert [n for n in _all_suite_names() if not wc.is_weak_tls_suite(n) and wc.weak_tls_suite_kinds(n)] == []


def test_forward_secrecy_is_never_denied_to_an_ephemeral_suite_and_rsa_is_never_claimed_for_other_key_exchange():
    for n in (x for x in _all_suite_names() if wc.is_weak_tls_suite(x)):
        up = n.upper()
        kinds = wc.weak_tls_suite_kinds(n)
        if "ECDHE" in up or "DHE" in up or "EDH" in up or "ANON" in up or up.startswith(("ADH", "AECDH")):
            assert "no_forward_secrecy" not in kinds, n
        if up.startswith("TLS_RSA_"):
            assert "no_forward_secrecy" in kinds, n


def test_rsa_key_exchange_is_claimed_only_for_a_static_rsa_suite():
    for n in _all_suite_names():
        if not wc.is_weak_tls_suite(n):
            continue
        up = n.upper()
        if wc.is_rsa_key_exchange_suite(n):
            assert "ECDHE" not in up and "DHE" not in up and "EDH" not in up and "ANON" not in up, n
            assert not up.startswith(("ADH", "AECDH", "DH-", "ECDH-", "TLS_DH_", "TLS_ECDH_")), n
        if up.startswith("TLS_RSA_"):
            assert wc.is_rsa_key_exchange_suite(n), n
    assert wc.is_rsa_key_exchange_suite("AES128-SHA") and not wc.is_rsa_key_exchange_suite("DH-RSA-AES128-SHA")
    assert not wc.is_rsa_key_exchange_suite("TLS_ECDHE_RSA_WITH_NULL_SHA")
    assert not wc.is_rsa_key_exchange_suite("TLS_DH_anon_WITH_AES_128_CBC_SHA")


def test_the_kind_function_is_fast_on_hostile_input():
    t0 = time.monotonic()
    for s in ("A" * 1_000_000, "_" * 1_000_000, "TLS_RSA_WITH_" * 100_000):
        wc.weak_tls_suite_kinds(s[:5000])
        wc.is_weak_tls_suite(s)
    assert time.monotonic() - t0 < 5.0


# --- the row merge --------------------------------------------------------
HOSTM = "127.0.0.1"
OK_TLS12 = "TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256"


def _mrow(label, *, version="TLSv1.2", suite=OK_TLS12, check=None, names=None, confirmed=None, **kw):
    ep = CryptoEndpoint(host=HOSTM, port=9093, protocol=label, tls_version=version, cipher_suite=suite,
                        tls_suite_check=check, tls_weak_suites=names, **kw)
    if confirmed is not None:
        ep._family_confirmed = confirmed
    return ep


def _dedupe(rows3):
    k, r, rd = run_scan._dedupe_broker_api_error_rows(*[list(x) for x in rows3])
    return k + r + rd


LABELS = ("KAFKA-TLS", "AMQPS", "REDIS-TLS")


def _place(rows_by_driver):
    """rows_by_driver: three lists (kafka, rabbit, redis)."""
    return [list(x) for x in rows_by_driver]


def test_merge_a_stored_weak_suite_without_names_beside_a_clean_row_is_weak_with_that_suite():
    for a_slot, b_slot in itertools.permutations(range(3), 2):
        d = [[], [], []]
        d[a_slot].append(_mrow(LABELS[a_slot], suite=WEAK_A))
        d[b_slot].append(_mrow(LABELS[b_slot], check="clean"))
        kept = _dedupe(d)
        assert len(kept) == 1
        assert kept[0].tls_suite_check == "weak" and kept[0].tls_weak_suites == WEAK_A


def test_merge_two_rows_with_different_names_keep_the_union():
    for a_slot, b_slot in itertools.permutations(range(3), 2):
        d = [[], [], []]
        d[a_slot].append(_mrow(LABELS[a_slot], check="weak", names=WEAK_A))
        d[b_slot].append(_mrow(LABELS[b_slot], check="weak", names=f"{WEAK_A},{WEAK_B}"))
        kept = _dedupe(d)
        assert len(kept) == 1 and kept[0].tls_suite_check == "weak"
        assert kept[0].tls_weak_suites == SORTED_AB


def test_merge_never_lists_an_unflagged_stored_suite():
    d = [[_mrow("KAFKA-TLS", suite=OK_TLS12, check="clean")], [], [_mrow("REDIS-TLS", check="weak", names=WEAK_B)]]
    kept = _dedupe(d)
    assert kept[0].tls_weak_suites == WEAK_B and OK_TLS12 not in kept[0].tls_weak_suites


def test_merge_ignores_names_a_row_carries_that_the_predicate_does_not_flag():
    d = [[_mrow("KAFKA-TLS", check="weak", names=f"{OK_TLS12},<b>,{WEAK_A}")], [], [_mrow("REDIS-TLS")]]
    kept = _dedupe(d)
    assert kept[0].tls_weak_suites == WEAK_A


def test_merge_a_clean_group_stays_clean_without_names():
    d = [[_mrow("KAFKA-TLS", check="clean")], [], [_mrow("REDIS-TLS")]]
    kept = _dedupe(d)
    assert kept[0].tls_suite_check == "clean" and kept[0].tls_weak_suites is None


def test_merge_the_stored_suite_choice_changes_only_for_two_different_weak_suites_that_the_old_rule_ranked_apart():
    names = [n for n in _all_suite_names() if wc.is_weak_tls_suite(n)] + [OK_TLS12, "TLS_AES_256_GCM_SHA384"]

    def old_pick(a, b):
        return min((a, b), key=lambda c: (not _old_narrow(c), not _old_counter(c), not c, c))

    def new_pick(a, b):
        return min((a, b), key=lambda c: (not wc.is_weak_tls_suite(c), not c, c))

    changed = []
    for a, b in itertools.combinations(names, 2):
        if old_pick(a, b) != new_pick(a, b):
            changed.append((a, b))
            f, c = (a, b) if _old_narrow(a) else (b, a)
            assert _old_narrow(f) and not _old_narrow(c) and wc.is_weak_tls_suite(c)
            assert c < f
    assert changed  # the ECDHE NULL beside TLS_RSA_WITH_AES_128_CBC_SHA case exists
    # and the real merge makes exactly the new choice, whatever the driver order
    for first, second in itertools.permutations(
            ["TLS_ECDHE_RSA_WITH_NULL_SHA", "TLS_RSA_WITH_AES_128_CBC_SHA"], 2):
        for a_slot, b_slot in itertools.permutations(range(3), 2):
            d = [[], [], []]
            d[a_slot].append(_mrow(LABELS[a_slot], suite=first))
            d[b_slot].append(_mrow(LABELS[b_slot], suite=second))
            kept = _dedupe(d)
            assert kept[0].cipher_suite == "TLS_ECDHE_RSA_WITH_NULL_SHA"
            assert kept[0].tls_weak_suites == ",".join(sorted(["TLS_ECDHE_RSA_WITH_NULL_SHA", "TLS_RSA_WITH_AES_128_CBC_SHA"]))


# --- rows without a version (D-40, D-47) ------------------------------------
def _bare(label, *, check="weak", names=WEAK_A, **kw):
    return _mrow(label, version=None, suite=None, check=check, names=names, **kw)


def test_a_version_less_weak_row_beside_a_row_with_a_version_hands_over_verdict_and_names():
    for bare_slot, ok_slot in itertools.permutations(range(3), 2):
        d = [[], [], []]
        d[bare_slot].append(_bare(LABELS[bare_slot]))
        d[ok_slot].append(_mrow(LABELS[ok_slot]))
        kept = _dedupe(d)
        assert len(kept) == 1, (bare_slot, ok_slot)
        assert kept[0].tls_version == "TLSv1.2" and kept[0].cipher_suite == OK_TLS12  # stored row unchanged
        assert kept[0].tls_suite_check == "weak" and kept[0].tls_weak_suites == WEAK_A


def test_two_version_less_rows_hand_over_verdict_and_union_of_names():
    for a_slot, b_slot in itertools.permutations(range(3), 2):
        d = [[], [], []]
        d[a_slot].append(_bare(LABELS[a_slot], names=WEAK_A))
        d[b_slot].append(_bare(LABELS[b_slot], names=WEAK_B))
        kept = _dedupe(d)
        assert len(kept) == 1 and kept[0].tls_version is None
        assert kept[0].tls_suite_check == "weak" and kept[0].tls_weak_suites == SORTED_AB


def test_a_version_less_weak_row_beside_a_version_less_clean_row():
    for a_slot, b_slot in itertools.permutations(range(3), 2):
        d = [[], [], []]
        d[a_slot].append(_bare(LABELS[a_slot], check="clean", names=None))
        d[b_slot].append(_bare(LABELS[b_slot]))
        kept = _dedupe(d)
        assert len(kept) == 1
        assert kept[0].tls_suite_check == "weak" and kept[0].tls_weak_suites == WEAK_A


def test_the_carry_never_hands_over_clean_D47():
    for bare_slot, ok_slot in itertools.permutations(range(3), 2):
        d = [[], [], []]
        d[bare_slot].append(_bare(LABELS[bare_slot], check="clean", names=None))
        d[ok_slot].append(_mrow(LABELS[ok_slot], check=None))
        kept = _dedupe(d)
        assert len(kept) == 1 and kept[0].tls_suite_check is None and kept[0].tls_weak_suites is None


def test_rows_that_all_lack_a_version_do_not_crash_whatever_they_carry():
    for checks in itertools.product([None, "clean", "weak"], repeat=3):
        d = [[_bare(LABELS[i], check=c, names=WEAK_A if c == "weak" else None)] for i, c in enumerate(checks)]
        kept = _dedupe(d)
        assert len(kept) == 1
        assert (kept[0].tls_suite_check == "weak") == ("weak" in checks)
        assert (kept[0].tls_weak_suites == WEAK_A) == ("weak" in checks)


# --- the CBOM does not change (D-21) ------------------------------------------
def test_the_cbom_of_a_row_with_a_better_stored_suite_does_not_depend_on_the_new_columns():
    from quirk.cbom.builder import build_cbom
    from tests.test_cbom_motion_golden import _normalize_bom_for_snapshot

    def rows(**extra):
        return [CryptoEndpoint(id=1, host="b.example", port=9093, protocol="KAFKA-TLS", tls_version="TLSv1.3",
                               cipher_suite=STRONG13, cert_pubkey_alg="RSA", cert_pubkey_size=2048,
                               cert_subject="CN=b.example", cert_issuer="CN=CA", **extra)]

    def full(bom):
        out = []
        for c in bom.components:
            props = sorted((p.name, str(p.value)) for p in (getattr(c, "properties", None) or []))
            out.append((str(c.bom_ref.value), c.name, props))
        return sorted(out)

    plain = build_cbom(rows())
    flagged = build_cbom(rows(tls_suite_check="weak", tls_weak_suites=f"{WEAK_A},{WEAK_B}"))
    assert _normalize_bom_for_snapshot(plain) == _normalize_bom_for_snapshot(flagged)
    assert full(plain) == full(flagged)
    assert not any("suite_check" in n or "weak_suites" in n for _, _, ps in full(flagged) for n, _ in ps)
