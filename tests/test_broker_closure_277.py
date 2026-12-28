"""Phase 277 D-30: a broker finding closes on its own row, port by port.

Before this change ``broker_scan_json`` sat on ONE row per scan and closure asked
for it on the row at the finding's own host:port, so with several broker ports in
one scan only one could ever close; AMQPS had no probe family at all, so a
RabbitMQ TLS finding could never close. Now a broker row is its own evidence: no
``scan_error`` and either a TLS version or a plaintext broker label. Estate-wide
probe health keeps its rule.

Real rows, the real dedupe, the real evidence writer (``_attach_broker_scan_json``),
the real finding evaluator, the real snapshot writer and the real
``compute_closure``. The only thing replaced is the network.

A wrong closure is the worst outcome, so half of this file is the refusals: a
broker finding may close only on a successful re-check of the same host and port.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import run_scan
from quirk.db import get_session, init_db
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.intelligence.closure import compute_closure
from quirk.intelligence.remediation_persist import persist_remediation_snapshot
from quirk.intelligence.scope_signature import (
    SCOPE_SIGNATURE_VERSION,
    assess_probe_health,
    build_scope_signature,
    compute_signature_digest,
    endpoint_has_family_evidence,
    family_for_protocol,
)
from quirk.models import CryptoEndpoint, RemediationItemFingerprint, ScanScopeSignature
from quirk.scanner.broker_scanner import _sslyze_api_error_row

HOST = "10.0.0.5"
WEAK = "TLS_RSA_WITH_AES_256_CBC_SHA"
STRONG = "TLS_AES_256_GCM_SHA384"
S1, S2, S3 = "scan-b277-1", "scan-b277-2", "scan-b277-3"
_T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)


def row(label, port, *, weak, confirmed=None, host=HOST, version=None, error=None):
    """A broker TLS row the way a driver writes it (``_family_confirmed`` is the greeting)."""
    ep = CryptoEndpoint(
        host=host, port=port, protocol=label, service_detail=f"{label}:{port}",
        tls_version=version if version is not None else ("TLSv1.2" if weak else "TLSv1.3"),
        cipher_suite=WEAK if weak else STRONG, scan_error=error,
        # Phase 277 review D-36: the verdict a complete enumeration of this row would record.
        broker_suite_check="weak" if weak else "clean",
    )
    if confirmed is not None:
        ep._family_confirmed = confirmed
    return ep


def three_driver_rows(port, answered, *, weak, host=HOST):
    """What the three drivers write for one listed port that answered as ``answered``."""
    label = {"kafka": "KAFKA-TLS", "amqp": "AMQPS", "redis": "REDIS-TLS"}
    return {
        fam: row(lab, port, weak=weak, confirmed=(fam == answered), host=host)
        for fam, lab in label.items()
    }


def scan(db, sid, order, *, kafka=(), amqp=(), redis=(), timings=True, listed=None, aliases=None):
    """One scan in pipeline order, through the real dedupe and evidence writer."""
    k, r, rd = run_scan._dedupe_broker_api_error_rows(
        list(kafka), list(amqp), list(redis), port_overrides=listed)
    run_scan._attach_broker_scan_json(k, r, rd, datetime(2026, 12, 28))
    eps = k + r + rd
    with get_session(db) as s:
        for ep in eps:
            ep.scan_run_id = sid
            s.add(ep)
        s.commit()
        for ep in eps:
            s.refresh(ep)
        s.expunge_all()
    persist_remediation_snapshot(db, sid, eps, derive_report_findings(eps))
    cfg = SimpleNamespace(
        scan=SimpleNamespace(tls_enum_mode="fast"),
        connectors=SimpleNamespace(enable_broker=True),
    )
    health = assess_probe_health(cfg, eps, {"timings_sec": {"broker_scanning": 1.0} if timings else {}})
    with get_session(db) as s:
        s.add(ScanScopeSignature(
            scan_run_id=sid, signature_version=SCOPE_SIGNATURE_VERSION, digest="same",
            target_set_digest="tsd", probe_health_json=json.dumps(health),
            created_at=_T0 + timedelta(days=order),
        ))
        s.commit()
    return compute_closure(db, sid, aliases=aliases), eps


def by_driver(rows_by_port):
    """Split ``{port: three_driver_rows}`` into the three driver lists."""
    out = {"kafka": [], "amqp": [], "redis": []}
    for rows in rows_by_port:
        for fam, ep in rows.items():
            out[fam].append(ep)
    return out


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "q.db")
    init_db(path)
    return path


def weak_finding_ports(db, sid, state):
    with get_session(db) as s:
        return {
            r.port for r in s.query(RemediationItemFingerprint)
            .filter_by(scan_run_id=sid, state=state)
            .all()
            if "Weak cipher suite on broker TLS endpoint" in (r.finding_title or "")
        }


# --------------------------------------------------------------------------
# closes
# --------------------------------------------------------------------------
def test_closure_amqps_5671_and_redis_tls_6380_in_one_scan_both_close(db):
    s1 = by_driver([three_driver_rows(5671, "amqp", weak=True),
                    three_driver_rows(6380, "redis", weak=True)])
    scan(db, S1, 0, kafka=s1["kafka"], amqp=s1["amqp"], redis=s1["redis"])
    assert weak_finding_ports(db, S1, "open") == {5671, 6380}
    s2 = by_driver([three_driver_rows(5671, "amqp", weak=False),
                    three_driver_rows(6380, "redis", weak=False)])
    result, eps = scan(db, S2, 1, kafka=s2["kafka"], amqp=s2["amqp"], redis=s2["redis"])
    assert {e.protocol for e in eps} == {"AMQPS", "REDIS-TLS"}
    assert weak_finding_ports(db, S2, "closed") == {5671, 6380}, result


def test_closure_three_relabelled_lab_ports_all_close(db):
    """25671, 26380, 29093 were all stored KAFKA-TLS; they are now what they are."""
    s1 = [row("KAFKA-TLS", p, weak=True) for p in (25671, 26380, 29093)]
    scan(db, S1, 0, kafka=s1)
    assert weak_finding_ports(db, S1, "open") == {25671, 26380, 29093}
    s2 = by_driver([three_driver_rows(25671, "amqp", weak=False),
                    three_driver_rows(26380, "redis", weak=False),
                    three_driver_rows(29093, "kafka", weak=False)])
    result, eps = scan(db, S2, 1, kafka=s2["kafka"], amqp=s2["amqp"], redis=s2["redis"])
    assert {(e.port, e.protocol) for e in eps} == {
        (25671, "AMQPS"), (26380, "REDIS-TLS"), (29093, "KAFKA-TLS")}
    assert weak_finding_ports(db, S2, "closed") == {25671, 26380, 29093}, result


def test_closure_a_scan_with_only_an_amqps_row_closes(db):
    scan(db, S1, 0, amqp=[row("AMQPS", 5671, weak=True, confirmed=True)])
    result, eps = scan(db, S2, 1, amqp=[row("AMQPS", 5671, weak=False, confirmed=True)])
    assert [e.protocol for e in eps] == ["AMQPS"]
    assert eps[0].broker_scan_json  # the evidence falls back to the AMQPS row
    assert weak_finding_ports(db, S2, "closed") == {5671}, result


def test_closure_amqps_beside_another_broker_row_leaves_the_evidence_where_it_was(db):
    """The evidence still prefers a non-AMQPS row (test_evidence_skips_rows_the_health_check_never_inspects)."""
    amqps = row("AMQPS", 5671, weak=False, confirmed=True)
    redis = row("REDIS-TLS", 6380, weak=False, confirmed=True)
    run_scan._attach_broker_scan_json([], [amqps], [redis], datetime(2026, 12, 28))
    assert redis.broker_scan_json and not getattr(amqps, "broker_scan_json", None)


def test_closure_a_plaintext_broker_row_counts_for_its_own_port(db):
    """9092 spoke TLS (listed explicitly) and now answers plaintext: the TLS finding is gone."""
    scan(db, S1, 0, kafka=[row("KAFKA-TLS", 9092, weak=True, confirmed=True)])
    plain = CryptoEndpoint(host=HOST, port=9092, protocol="KAFKA-PLAIN", service_detail="KAFKA-PLAIN:9092")
    result, _eps = scan(db, S2, 1, kafka=[plain])
    assert weak_finding_ports(db, S2, "closed") == {9092}, result
    assert endpoint_has_family_evidence(plain, "broker")


# --------------------------------------------------------------------------
# refuses
# --------------------------------------------------------------------------
def _scan1_two_ports(db):
    s1 = by_driver([three_driver_rows(25671, "amqp", weak=True),
                    three_driver_rows(26380, "redis", weak=True)])
    scan(db, S1, 0, kafka=s1["kafka"], amqp=s1["amqp"], redis=s1["redis"])
    assert weak_finding_ports(db, S1, "open") == {25671, 26380}


def test_closure_refused_when_the_row_at_the_port_has_a_scan_error(db):
    _scan1_two_ports(db)
    good = three_driver_rows(26380, "redis", weak=False)
    failed = _sslyze_api_error_row(HOST, 25671, "AMQPS", "TypeError", None)
    result, _eps = scan(db, S2, 1, kafka=[good["kafka"]], amqp=[failed, good["amqp"]], redis=[good["redis"]])
    assert 25671 not in weak_finding_ports(db, S2, "closed"), result
    assert weak_finding_ports(db, S2, "closed") == {26380}


def test_closure_refused_when_the_row_at_the_port_has_no_tls_version(db):
    _scan1_two_ports(db)
    good = three_driver_rows(26380, "redis", weak=False)
    # A row with no error and no handshake: it proves nothing about the port.
    bare = row("AMQPS", 25671, weak=False, confirmed=True, version="")
    bare.tls_version = None
    assert not endpoint_has_family_evidence(bare, "broker")
    result, _eps = scan(db, S2, 1, kafka=[good["kafka"]], amqp=[bare, good["amqp"]], redis=[good["redis"]])
    assert weak_finding_ports(db, S2, "closed") == {26380}, result
    assert 25671 in weak_finding_ports(db, S2, "not_observed") | weak_finding_ports(db, S2, "open")


def test_closure_refused_when_every_broker_row_is_an_error_row(db):
    _scan1_two_ports(db)
    errs = [_sslyze_api_error_row(HOST, 25671, "AMQPS", "TypeError", None),
            _sslyze_api_error_row(HOST, 26380, "REDIS-TLS", "TypeError", None)]
    result, eps = scan(db, S2, 1, amqp=[errs[0]], redis=[errs[1]])
    assert not any(getattr(e, "broker_scan_json", None) for e in eps)
    assert weak_finding_ports(db, S2, "closed") == set(), result


def test_closure_refused_when_the_finding_is_still_there_under_a_new_label(db):
    _scan1_two_ports(db)
    s2 = by_driver([three_driver_rows(25671, "kafka", weak=True),   # relabelled, still weak
                    three_driver_rows(26380, "redis", weak=False)])
    result, eps = scan(db, S2, 1, kafka=s2["kafka"], amqp=s2["amqp"], redis=s2["redis"])
    assert (25671, "KAFKA-TLS") in {(e.port, e.protocol) for e in eps}
    assert weak_finding_ports(db, S2, "closed") == {26380}, result
    assert 25671 in weak_finding_ports(db, S2, "open")


def test_closure_refused_for_a_port_the_rescan_did_not_reach_while_the_others_close(db):
    _scan1_two_ports(db)
    s2 = by_driver([three_driver_rows(26380, "redis", weak=False)])
    result, _eps = scan(db, S2, 1, kafka=s2["kafka"], amqp=s2["amqp"], redis=s2["redis"])
    assert weak_finding_ports(db, S2, "closed") == {26380}, result
    assert result["refused_absent_endpoint"] >= 1


def test_closure_refused_another_ports_row_is_not_evidence_for_this_port(db):
    _scan1_two_ports(db)
    # The scan reached 26380 only; a clean row elsewhere on the host proves nothing about 25671.
    s2 = by_driver([three_driver_rows(26380, "redis", weak=False),
                    three_driver_rows(9093, "kafka", weak=False)])
    result, _eps = scan(db, S2, 1, kafka=s2["kafka"], amqp=s2["amqp"], redis=s2["redis"])
    assert 25671 not in weak_finding_ports(db, S2, "closed"), result


def test_closure_refused_when_the_broker_phase_did_not_run(db):
    _scan1_two_ports(db)
    s2 = by_driver([three_driver_rows(25671, "amqp", weak=False),
                    three_driver_rows(26380, "redis", weak=False)])
    result, _eps = scan(db, S2, 1, kafka=s2["kafka"], amqp=s2["amqp"], redis=s2["redis"], timings=False)
    assert weak_finding_ports(db, S2, "closed") == set(), result


def test_closure_refused_a_marked_unconfirmed_row_that_is_still_weak_stays_open(db):
    """A port nobody answered keeps its finding: the marker changes the text, never the identity."""
    scan(db, S1, 0, kafka=[row("KAFKA-TLS", 25671, weak=True, confirmed=False)])
    result, eps = scan(db, S2, 1, kafka=[row("KAFKA-TLS", 25671, weak=True, confirmed=False)])
    assert eps[0].service_detail.endswith(":UNCONFIRMED")
    assert weak_finding_ports(db, S2, "closed") == set(), result
    assert weak_finding_ports(db, S2, "open") == {25671}


# --------------------------------------------------------------------------
# the family set and the scope signature
# --------------------------------------------------------------------------
def test_closure_amqps_is_a_broker_protocol_now():
    assert family_for_protocol("AMQPS") == "broker"
    # The cloud labels were not asked for and stay outside every family.
    assert family_for_protocol("AMQPS/Azure-ServiceBus") is None
    assert family_for_protocol("HTTPS/AWS-SQS") is None


def test_closure_per_row_rule_is_for_the_broker_family_only():
    tls = CryptoEndpoint(host=HOST, port=443, protocol="TLS", tls_version="TLSv1.3")
    assert not endpoint_has_family_evidence(tls, "tls")  # still needs tls_capabilities_json
    ok = row("REDIS-TLS", 6380, weak=False)
    assert endpoint_has_family_evidence(ok, "broker")
    assert not endpoint_has_family_evidence(row("REDIS-TLS", 6380, weak=False, error="x"), "broker")
    assert not endpoint_has_family_evidence(ok, "no-such-family")


def test_closure_scope_signature_digest_does_not_depend_on_the_broker_family_set():
    cfg = SimpleNamespace(
        scan=SimpleNamespace(nmap_port_scope="top", ports_tls=[443]),
        intelligence=SimpleNamespace(profile="standard"),
        connectors=SimpleNamespace(enable_broker=True),
        broker_credentials={},
        targets=["10.0.0.0/24"],
    )
    base = compute_signature_digest(build_scope_signature(cfg, []))
    with_rows = compute_signature_digest(build_scope_signature(
        cfg, [row("AMQPS", 5671, weak=False), row("REDIS-TLS", 6380, weak=False)]))
    assert base == with_rows
    # Probe health is outside the digest: AMQPS rows now count as seen, nothing else moves.
    health = assess_probe_health(
        cfg, [row("AMQPS", 5671, weak=False)], {"timings_sec": {"broker_scanning": 1.0}})
    assert health["broker"]["endpoints_seen"] == 1
    assert compute_signature_digest(build_scope_signature(cfg, [])) == base


# --------------------------------------------------------------------------
# a weaker measurement never closes what the cipher enumeration found
# --------------------------------------------------------------------------
LISTED = {HOST: [25000]}


def _enumerated(ep, complete=True):
    ep._enumerated = complete
    return ep


def test_closure_refused_when_only_the_redis_handshake_answered_a_listed_port(db):
    """sslyze enumerated a weak suite; the rescan's sslyze timed out without a row.

    The Redis probe sees the one suite it negotiated, so its strong suite says
    nothing about the weak one. The next complete scan closes.
    """
    scan(db, S1, 0, listed=LISTED,
         kafka=[_enumerated(row("KAFKA-TLS", 25000, weak=True, confirmed=True))])
    assert weak_finding_ports(db, S1, "open") == {25000}
    result, eps = scan(db, S2, 1, listed=LISTED,
                       redis=[row("REDIS-TLS", 25000, weak=False, confirmed=False)])
    assert weak_finding_ports(db, S2, "closed") == set(), result
    assert [e.sslyze_fallback for e in eps] == ["error"]
    result, _ = scan(db, S3, 2, listed=LISTED,
                     kafka=[_enumerated(row("KAFKA-TLS", 25000, weak=False, confirmed=True))],
                     redis=[row("REDIS-TLS", 25000, weak=False, confirmed=False)])
    assert weak_finding_ports(db, S3, "closed") == {25000}, result


def test_closure_refused_when_a_cipher_command_did_not_complete(db):
    """TLS 1.3 was enumerated, the TLS 1.2 command failed: the weak TLS 1.2 suite was not looked for."""
    scan(db, S1, 0, kafka=[_enumerated(row("KAFKA-TLS", 9093, weak=True, confirmed=True))])
    result, eps = scan(db, S2, 1, kafka=[
        _enumerated(row("KAFKA-TLS", 9093, weak=False, confirmed=True), complete=False)])
    assert weak_finding_ports(db, S2, "closed") == set(), result
    assert eps[0].sslyze_fallback == "error"


def test_closure_one_complete_enumeration_is_enough(db):
    """Two drivers enumerate a listed port; one of them completing is a full measurement."""
    scan(db, S1, 0, listed=LISTED,
         kafka=[_enumerated(row("KAFKA-TLS", 25000, weak=True, confirmed=True))])
    result, eps = scan(
        db, S2, 1, listed=LISTED,
        kafka=[_enumerated(row("KAFKA-TLS", 25000, weak=False, confirmed=True), complete=False)],
        amqp=[_enumerated(row("AMQPS", 25000, weak=False, confirmed=False))])
    assert not eps[0].sslyze_fallback
    assert weak_finding_ports(db, S2, "closed") == {25000}, result


def test_closure_a_default_redis_port_is_measured_the_same_way_each_time(db):
    """6380 is not listed, so no sslyze driver asks it: handshake against handshake closes."""
    scan(db, S1, 0, redis=[row("REDIS-TLS", 6380, weak=True, confirmed=True)])
    result, _ = scan(db, S2, 1, redis=[row("REDIS-TLS", 6380, weak=False, confirmed=True)])
    assert weak_finding_ports(db, S2, "closed") == {6380}, result
