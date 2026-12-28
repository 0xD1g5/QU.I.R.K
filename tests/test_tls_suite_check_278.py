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
