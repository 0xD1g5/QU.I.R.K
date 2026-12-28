"""Phase 265 DETECT-12 (D-15a, D-15b): a Redis listener found by the
fingerprint stage is exactly one REDIS-PLAIN row, on live and resumed scans,
without degrading broker probe health.

Before this change ``fingerprint_service`` turned a plaintext Redis port into a
TLS candidate, which produced "TLS handshake blocked assessment" instead of the
plaintext-Redis HIGH. 265-02 made the fingerprint stage return
``Fingerprint(True, "REDIS", kind)``; this plan wires the orchestrator:

* the fingerprint loop builds the row with ``build_redis_plain_endpoint`` and
  puts it in ``inventory_endpoints`` (never ``tls_targets``);
* the broker stage passes ``skip_pairs`` (the fingerprint REDIS-PLAIN pairs) to
  ``scan_redis_targets`` so the DB never gets a second row for that pair;
* fingerprint-born rows are candidates for the broker evidence row, so a Redis
  that exists only on a non-default port does not read "unhealthy"
  (RESEARCH Pitfall 8); a chosen fingerprint row is re-flushed with the broker
  stage (merge by id, no duplicate);
* ``_inv_protocols`` restores REDIS-PLAIN on resume, and one final (host, port)
  dedupe keeps the row exactly once when both stages restore it.

Mutation proof (recorded in 265-05-SUMMARY.md): removing the
``_dedupe_redis_plain_rows`` call turns the both-complete resume case red
(the row appears twice).
"""
from __future__ import annotations

import ast
import json
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import run_scan
from quirk.models import CryptoEndpoint
from quirk.scanner import broker_scanner
from quirk.scanner.broker_scanner import build_redis_plain_endpoint

_REPO_ROOT = Path(__file__).resolve().parent.parent
_RUN_SCAN_PATH = _REPO_ROOT / "run_scan.py"
_SCAN_TS = datetime(2026, 12, 22, 11, 0, 0)
_HOST = "cache.example"


def _fp_row(port=16379):
    return build_redis_plain_endpoint(_HOST, port, session_start=_SCAN_TS)


def _main_func():
    tree = ast.parse(_RUN_SCAN_PATH.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "main":
            return node
    raise AssertionError("main() not found")


def _inv_protocols():
    for n in ast.walk(_main_func()):
        if (
            isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "_inv_protocols" for t in n.targets)
        ):
            return tuple(ast.literal_eval(n.value))
    raise AssertionError("_inv_protocols not found")


def _scratch_db(tmp_path):
    from quirk.db import init_db

    db_path = str(tmp_path / "redis-265.db")
    init_db(db_path)
    return db_path


def _resume_query(db_path):
    from quirk.db import get_session

    with get_session(db_path) as session:
        return (
            session.query(CryptoEndpoint)
            .filter(
                CryptoEndpoint.scanned_at >= _SCAN_TS,
                CryptoEndpoint.scanned_at < _SCAN_TS + timedelta(seconds=1),
            )
            .all()
        )


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------

def test_redis_plain_pairs_collects_only_redis_plain():
    rows = [
        _fp_row(16379),
        CryptoEndpoint(host=_HOST, port=6380, protocol="REDIS-TLS"),
        CryptoEndpoint(host=_HOST, port=80, protocol="HTTP"),
    ]
    assert run_scan._redis_plain_pairs(rows) == {(_HOST, 16379)}
    assert run_scan._redis_plain_pairs([]) == set()


def test_dedupe_keeps_one_row_prefers_broker_evidence_and_is_idempotent():
    first = _fp_row(16379)
    second = _fp_row(16379)
    second.broker_scan_json = json.dumps({"redis": []})
    other = _fp_row(16380)
    tls = CryptoEndpoint(host=_HOST, port=443, protocol="TLS", tls_version="TLSv1.3")
    rows = [tls, first, other, second]
    out = run_scan._dedupe_redis_plain_rows(rows)
    # The kept row stays at its own position; every other row keeps its order.
    assert [id(e) for e in out] == [id(tls), id(other), id(second)]
    redis_16379 = [e for e in out if e.port == 16379]
    assert len(redis_16379) == 1 and redis_16379[0] is second
    assert any(e is tls for e in out) and any(e is other for e in out)
    assert [id(e) for e in run_scan._dedupe_redis_plain_rows(out)] == [id(e) for e in out]


def test_dedupe_without_evidence_keeps_first_and_preserves_order():
    a, b = _fp_row(16379), _fp_row(16379)
    tls = CryptoEndpoint(host=_HOST, port=443, protocol="TLS")
    out = run_scan._dedupe_redis_plain_rows([a, tls, b])
    assert [id(e) for e in out] == [id(a), id(tls)]


def test_dedupe_same_object_twice_collapses():
    a = _fp_row(16379)
    assert [id(e) for e in run_scan._dedupe_redis_plain_rows([a, a])] == [id(a)]


# ---------------------------------------------------------------------------
# Live path: skip set, evidence, re-flush
# ---------------------------------------------------------------------------

def test_skip_pairs_from_fingerprint_rows_suppress_broker_reprobe(monkeypatch):
    probed = []

    def _fake_scan_one_redis(h, p, *a, **k):
        probed.append((h, p))
        return None

    monkeypatch.setattr(broker_scanner, "scan_one_redis", _fake_scan_one_redis)
    skip = run_scan._redis_plain_pairs([_fp_row(16379)])
    broker_scanner.scan_redis_targets(
        hosts=[_HOST], timeout=1, port_overrides={_HOST: [16379]}, skip_pairs=skip,
    )
    assert (_HOST, 16379) not in probed
    assert (_HOST, 6379) in probed


def test_fingerprint_row_carries_broker_evidence_and_family_not_unhealthy():
    from quirk.intelligence.scope_signature import assess_probe_health

    fp = _fp_row(16379)
    evidence = run_scan._attach_broker_scan_json(
        [], [], [], _SCAN_TS, fingerprint_redis=[fp],
    )
    assert evidence is fp
    payload = json.loads(fp.broker_scan_json)
    assert [r["port"] for r in payload["redis"]] == [16379]

    cfg = SimpleNamespace(
        connectors=SimpleNamespace(enable_broker=True),
        scan=SimpleNamespace(profile="standard", deep=False),
    )
    health = assess_probe_health(cfg, [fp], {"timings_sec": {"broker_scanning": 0.1}})
    assert health["broker"]["status"] == "healthy"

    # Control: without the fingerprint row as a candidate the family reads
    # unhealthy (Pitfall 8), which is what this wiring prevents.
    bare = _fp_row(16379)
    health = assess_probe_health(cfg, [bare], {"timings_sec": {"broker_scanning": 0.1}})
    assert health["broker"]["status"] == "unhealthy"


def test_broker_born_row_still_preferred_for_evidence():
    fp = _fp_row(16379)
    kafka = CryptoEndpoint(host=_HOST, port=9092, protocol="KAFKA-PLAIN")
    evidence = run_scan._attach_broker_scan_json(
        [kafka], [], [], _SCAN_TS, fingerprint_redis=[fp],
    )
    assert evidence is kafka
    assert getattr(fp, "broker_scan_json", None) is None


def test_no_candidates_attaches_nothing():
    assert run_scan._attach_broker_scan_json([], [], [], _SCAN_TS, fingerprint_redis=[]) is None


def test_reflush_of_fingerprint_row_updates_not_duplicates(tmp_path):
    from quirk.db import get_session

    db_path = _scratch_db(tmp_path)
    fp = _fp_row(16379)
    run_scan._flush_stage_endpoints(db_path, [fp], "2026-12-22T11:00:00")
    assert fp.id is not None
    run_scan._attach_broker_scan_json([], [], [], _SCAN_TS, fingerprint_redis=[fp])
    run_scan._flush_stage_endpoints(db_path, [fp], "2026-12-22T11:00:00")
    with get_session(db_path) as session:
        rows = session.query(CryptoEndpoint).filter(CryptoEndpoint.protocol == "REDIS-PLAIN").all()
        assert len(rows) == 1
        assert rows[0].broker_scan_json


# ---------------------------------------------------------------------------
# Resume path
# ---------------------------------------------------------------------------

def test_inventory_resume_restores_redis_plain():
    assert "REDIS-PLAIN" in _inv_protocols()


def test_resume_inventory_complete_broker_incomplete_one_row(tmp_path):
    db_path = _scratch_db(tmp_path)
    run_scan._flush_stage_endpoints(db_path, [_fp_row(16379)], "2026-12-22T11:00:00")
    resumed = _resume_query(db_path)
    inv = [e for e in resumed if e.protocol in _inv_protocols()]
    assert [(e.host, e.port) for e in inv] == [(_HOST, 16379)]
    # The live broker stage is skipped for this pair, so it adds no row.
    skip = run_scan._redis_plain_pairs(inv)
    assert skip == {(_HOST, 16379)}
    evidence = run_scan._attach_broker_scan_json([], [], [], _SCAN_TS, fingerprint_redis=inv)
    assert evidence is inv[0]
    endpoints = run_scan._dedupe_redis_plain_rows(inv + [])
    assert len([e for e in endpoints if e.protocol == "REDIS-PLAIN"]) == 1


def test_resume_both_complete_row_appears_once(tmp_path):
    db_path = _scratch_db(tmp_path)
    fp = _fp_row(16379)
    fp.broker_scan_json = json.dumps({"redis": []})
    run_scan._flush_stage_endpoints(db_path, [fp], "2026-12-22T11:00:00")
    resumed = _resume_query(db_path)
    inventory = [e for e in resumed if e.protocol in _inv_protocols()]
    _email, kafka, rabbit, redis = run_scan._restore_broker_email_rows(resumed)
    assembled = inventory + kafka + rabbit + redis
    assert len([e for e in assembled if e.protocol == "REDIS-PLAIN"]) == 2
    endpoints = run_scan._dedupe_redis_plain_rows(assembled)
    redis_rows = [e for e in endpoints if e.protocol == "REDIS-PLAIN"]
    assert len(redis_rows) == 1 and redis_rows[0].broker_scan_json


# ---------------------------------------------------------------------------
# D-15b: both surfaces
# ---------------------------------------------------------------------------

def _surface_rows():
    return [
        _fp_row(16379),
        CryptoEndpoint(
            host=_HOST, port=443, protocol="TLS", tls_version="TLSv1.3",
            cipher_suite="TLS_AES_256_GCM_SHA384", scanned_at=_SCAN_TS,
        ),
    ]


def test_report_surface_plaintext_redis_high_no_handshake_blocked():
    from quirk.engine.findings_evaluator import derive_report_findings

    findings = derive_report_findings(_surface_rows())
    redis = [
        f for f in findings
        # Phase 277 D-04: this row records no reply kind, so it reads "Plaintext Redis listener".
        if f.get("title") == "Plaintext Redis listener" and f.get("port") == 16379
    ]
    assert len(redis) == 1 and redis[0]["severity"] == "HIGH"
    assert not [f for f in findings if f.get("title") == "TLS handshake blocked assessment"]


def test_dashboard_surface_plaintext_redis_high_no_handshake_blocked():
    from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items

    items = derive_dashboard_finding_items(_surface_rows())
    redis = [
        i for i in items
        if i.title == "Plaintext Redis listener" and i.port == 16379
    ]
    assert len(redis) == 1 and redis[0].severity == "HIGH"
    assert not [i for i in items if i.title == "TLS handshake blocked assessment"]


# ---------------------------------------------------------------------------
# Structural wiring in run_scan.main
# ---------------------------------------------------------------------------

def _calls(node, name):
    return [
        n for n in ast.walk(node)
        if isinstance(n, ast.Call)
        and (
            (isinstance(n.func, ast.Name) and n.func.id == name)
            or (isinstance(n.func, ast.Attribute) and n.func.attr == name)
        )
    ]


def test_fingerprint_loop_branches_on_redis_and_uses_shared_constructor():
    main = _main_func()
    redis_ifs = [
        n for n in ast.walk(main)
        if isinstance(n, ast.If)
        and isinstance(n.test, ast.Compare)
        and isinstance(n.test.left, ast.Name) and n.test.left.id == "proto"
        and any(isinstance(c, ast.Constant) and c.value == "REDIS" for c in n.test.comparators)
    ]
    assert len(redis_ifs) == 1
    body = ast.Module(body=redis_ifs[0].body, type_ignores=[])
    assert _calls(body, "build_redis_plain_endpoint")
    appends = [
        c for c in _calls(body, "append")
        if isinstance(c.func.value, ast.Name)
    ]
    assert {c.func.value.id for c in appends} == {"inventory_endpoints"}
    assert any(isinstance(n, ast.Continue) for n in ast.walk(body))


def test_broker_stage_passes_skip_pairs_to_scan_redis_targets():
    calls = _calls(_main_func(), "scan_redis_targets")
    assert calls
    for c in calls:
        kw = {k.arg: k.value for k in c.keywords}
        assert "skip_pairs" in kw
        assert _calls(kw["skip_pairs"], "_redis_plain_pairs")


def test_dedupe_applied_to_assembled_endpoints():
    main = _main_func()
    assigns = [
        n for n in ast.walk(main)
        if isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "endpoints" for t in n.targets)
    ]
    assembly = [
        n for n in assigns
        if "inventory_endpoints" in {x.id for x in ast.walk(n.value) if isinstance(x, ast.Name)}
    ]
    assert len(assembly) == 1
    deduped = [
        n for n in assigns
        if _calls(n.value, "_dedupe_redis_plain_rows") and n.lineno > assembly[0].lineno
    ]
    assert deduped, "_dedupe_redis_plain_rows must be applied to the assembled endpoints"
    # Nothing reads `endpoints` between the assembly and the dedupe.
    between = [
        n for n in ast.walk(main)
        if isinstance(n, ast.Name) and n.id == "endpoints"
        and isinstance(n.ctx, ast.Load)
        and assembly[0].end_lineno < n.lineno < deduped[0].lineno
    ]
    assert not between


def test_all_error_broker_stage_stays_unhealthy_despite_fingerprint_row():
    """Phase 265 review WR-01: a fingerprint-born REDIS-PLAIN row must not
    override an all-error broker stage (e.g. a broken sslyze that turns every
    KAFKA-TLS / REDIS-TLS probe into an api_error row). The fallback to a
    fingerprint row applies only when the broker stage produced no health-family
    rows of its own; otherwise a failed broker stage would read "healthy" and
    could close broker findings through probe_family_rechecked.
    """
    from quirk.intelligence.scope_signature import assess_probe_health

    fp = _fp_row(16379)
    kafka_err = CryptoEndpoint(
        host=_HOST, port=9093, protocol="KAFKA-TLS", scan_error="sslyze api_error",
    )
    redis_err = CryptoEndpoint(
        host=_HOST, port=6380, protocol="REDIS-TLS", scan_error="sslyze api_error",
    )
    evidence = run_scan._attach_broker_scan_json(
        [kafka_err], [], [redis_err], _SCAN_TS, fingerprint_redis=[fp],
    )
    assert evidence is None
    assert getattr(fp, "broker_scan_json", None) is None

    cfg = SimpleNamespace(
        connectors=SimpleNamespace(enable_broker=True),
        scan=SimpleNamespace(profile="standard", deep=False),
    )
    health = assess_probe_health(
        cfg, [kafka_err, redis_err, fp], {"timings_sec": {"broker_scanning": 0.1}},
    )
    assert health["broker"]["status"] == "unhealthy"


def test_redis_only_host_stays_in_broker_host_set(monkeypatch):
    """Phase 265 review WR-02: before D-15a a plaintext Redis port fingerprinted
    TLS/TIMEOUT, which put its host into tls_targets and so into the broker
    stage's host list. A Redis-only host (the multihost mh-cache-session shape)
    must still reach the broker stage, so its default-port probes (REDIS-TLS on
    6380, Kafka, AMQP) still run. skip_pairs keeps 6379 from a second row.
    """
    fp = _fp_row(6379)
    seed = run_scan._broker_seed_targets([], [fp])
    broker_hosts, _overrides, _pairs = run_scan._build_broker_scan_inputs(seed, [])
    assert broker_hosts == [_HOST]

    # Order: TLS-derived hosts first, no duplicates.
    other = CryptoEndpoint(host="web.example", port=443, protocol="TLS")
    seed = run_scan._broker_seed_targets([("web.example", 443)], [other, fp, fp])
    hosts, _o, _p = run_scan._build_broker_scan_inputs(seed, [])
    assert hosts == ["web.example", _HOST]

    probed = []

    def _fake_scan_one_redis(h, p, *a, **k):
        probed.append((h, p))
        return None

    monkeypatch.setattr(broker_scanner, "scan_one_redis", _fake_scan_one_redis)
    broker_scanner.scan_redis_targets(
        hosts=broker_hosts, timeout=1, skip_pairs=run_scan._redis_plain_pairs([fp]),
    )
    assert (_HOST, 6380) in probed
    assert (_HOST, 6379) not in probed


def test_main_feeds_fingerprint_redis_hosts_to_broker_inputs():
    """Phase 265 review WR-02: main() passes the fingerprint seed, not bare
    tls_targets, to _build_broker_scan_inputs."""
    calls = [
        n for n in ast.walk(_main_func())
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Name)
        and n.func.id == "_build_broker_scan_inputs"
    ]
    assert calls, "_build_broker_scan_inputs call not found in main()"
    for call in calls:
        first = call.args[0]
        assert (
            isinstance(first, ast.Call)
            and isinstance(first.func, ast.Name)
            and first.func.id == "_broker_seed_targets"
        ), ast.dump(first)


def _broker_health(rows):
    from quirk.intelligence.scope_signature import assess_probe_health

    cfg = SimpleNamespace(
        connectors=SimpleNamespace(enable_broker=True),
        scan=SimpleNamespace(profile="standard", deep=False),
    )
    return assess_probe_health(
        cfg, rows, {"timings_sec": {"broker_scanning": 0.1}},
    )["broker"]["status"]


def test_skipped_default_port_fingerprint_row_counts_like_broker_born_row():
    """Phase 265 review iteration 2 WR-01: a fingerprint REDIS-PLAIN row on a
    pair the broker stage would itself have probed (6379 on a broker host) but
    skipped through skip_pairs counts like the broker-born row it replaces.
    Before the phase the broker stage probed 6379, its clean REDIS-PLAIN row
    carried the evidence, and one unrelated error row (a KAFKA-TLS handshake
    reset elsewhere) left the broker family healthy. It must stay healthy.
    """
    fp = _fp_row(6379)
    kafka_err = CryptoEndpoint(
        host="kafka.example", port=9093, protocol="KAFKA-TLS",
        scan_error="Connection reset by peer",
    )
    probe_pairs = broker_scanner.redis_probe_pairs([_HOST, "kafka.example"])
    evidence = run_scan._attach_broker_scan_json(
        [kafka_err], [], [], _SCAN_TS,
        fingerprint_redis=[fp], redis_probe_pairs=probe_pairs,
    )
    assert evidence is fp
    assert _broker_health([kafka_err, fp]) == "healthy"

    # Pre-phase parity: the broker-born 6379 row is what _broker_evidence_row
    # chose on the same rows.
    born = build_redis_plain_endpoint(_HOST, 6379, session_start=_SCAN_TS)
    assert run_scan._broker_evidence_row([kafka_err, born]) is born


def test_unprobed_port_fingerprint_row_stays_fallback_only_with_probe_pairs():
    """Iteration-1 WR-01 behaviour is kept when the probe pairs are passed:
    a fingerprint row on a port the broker stage never probes (16379, no
    override) does not rescue an all-error broker stage."""
    fp = _fp_row(16379)
    kafka_err = CryptoEndpoint(
        host=_HOST, port=9093, protocol="KAFKA-TLS", scan_error="sslyze api_error",
    )
    redis_err = CryptoEndpoint(
        host=_HOST, port=6380, protocol="REDIS-TLS", scan_error="sslyze api_error",
    )
    evidence = run_scan._attach_broker_scan_json(
        [kafka_err], [], [redis_err], _SCAN_TS,
        fingerprint_redis=[fp],
        redis_probe_pairs=broker_scanner.redis_probe_pairs([_HOST]),
    )
    assert evidence is None
    assert getattr(fp, "broker_scan_json", None) is None
    assert _broker_health([kafka_err, redis_err, fp]) == "unhealthy"


def test_tls_port_fingerprint_row_does_not_rescue_all_error_broker_stage():
    """Phase 265 review iteration 3 WR-01: the broker stage TLS-probes 6380,
    so before the phase a plaintext Redis there gave a REDIS-TLS row with a
    scan_error, which never carried the health evidence. A fingerprint
    REDIS-PLAIN row on 6380 is therefore not a handed-off broker row, and an
    all-error broker stage must stay unhealthy."""
    fp = _fp_row(6380)
    kafka_err = CryptoEndpoint(
        host=_HOST, port=9093, protocol="KAFKA-TLS", scan_error="sslyze api_error",
    )
    pairs = broker_scanner.redis_probe_pairs([_HOST])
    assert (_HOST, 6380) not in pairs
    evidence = run_scan._attach_broker_scan_json(
        [kafka_err], [], [], _SCAN_TS,
        fingerprint_redis=[fp], redis_probe_pairs=pairs,
    )
    assert evidence is None
    assert getattr(fp, "broker_scan_json", None) is None
    assert _broker_health([kafka_err, fp]) == "unhealthy"


def test_override_port_fingerprint_row_counts_as_delegated():
    """A broker_targets override port is in the broker stage's Redis task set,
    so a fingerprint row there counts like a broker-born row too."""
    fp = _fp_row(16379)
    kafka_err = CryptoEndpoint(
        host="kafka.example", port=9093, protocol="KAFKA-TLS", scan_error="reset",
    )
    pairs = broker_scanner.redis_probe_pairs([_HOST], {_HOST: [16379]})
    assert (_HOST, 16379) in pairs
    evidence = run_scan._attach_broker_scan_json(
        [kafka_err], [], [], _SCAN_TS, fingerprint_redis=[fp], redis_probe_pairs=pairs,
    )
    assert evidence is fp


def test_redis_probe_pairs_match_scan_redis_targets_task_list(monkeypatch):
    """redis_probe_pairs is the pre-skip (host, port) set scan_redis_targets
    probes in plaintext mode, so the two cannot drift. TLS-mode probes (6380,
    and the TLS leg of an override port) are excluded: a plaintext Redis there
    never produced a clean broker row (iteration-3 WR-01)."""
    probed = set()

    def _fake_scan_one_redis(h, p, *a, probe_mode=None, **k):
        if probe_mode == "plaintext" or (probe_mode is None and p == 6379):
            probed.add((h, p))
        return None

    monkeypatch.setattr(broker_scanner, "scan_one_redis", _fake_scan_one_redis)
    hosts = [_HOST, "other.example"]
    overrides = {_HOST: [16379, 6379], "other.example": [7000]}
    broker_scanner.scan_redis_targets(hosts=hosts, timeout=1, port_overrides=overrides)
    assert broker_scanner.redis_probe_pairs(hosts, overrides) == probed
    probed.clear()
    broker_scanner.scan_redis_targets(hosts=hosts, timeout=1)
    assert broker_scanner.redis_probe_pairs(hosts) == probed


def test_main_passes_redis_probe_pairs_to_attach_broker_scan_json():
    calls = _calls(_main_func(), "_attach_broker_scan_json")
    assert calls
    for c in calls:
        kw = {k.arg for k in c.keywords}
        assert "redis_probe_pairs" in kw
