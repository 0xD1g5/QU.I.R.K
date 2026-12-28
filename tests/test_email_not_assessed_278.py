"""Phase 278 plan 06 Task 4 (D-57, review fix): a port that was never contacted is not a TIMEOUT.

Every port gets its one fallback handshake as far as its host's own cap is concerned. When no worker is free in
the process, the row records ``tls_blocker_reason = "NOT_ASSESSED"`` (an unanswered-probe value, so it is left out
of every counter, the score's coverage and the CBOM), never ``TIMEOUT``, which states an observation nobody made.
Such a row never closes a finding, never raises one, and the warning names it apart from ports that only missed
sslyze.
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from types import SimpleNamespace

import pytest

import quirk.scanner.email_scanner as es
from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.intelligence.evidence import build_evidence_summary
from tests import test_email_closure_278 as tc
from tests.email_tls_helpers import EmailPeer

pytestmark = pytest.mark.skipif(not es.SSLYZE_AVAILABLE, reason="sslyze not installed")

NOT_ASSESSED = "NOT_ASSESSED"
HIGH = "Weak cipher suite on email TLS endpoint"


def _stall_everything(phase, hello, index):
    return True


@pytest.fixture
def short_deadline(monkeypatch):
    monkeypatch.setattr(es, "EMAIL_PORT_DEADLINE_SECONDS", 8.0)


def _scan(port, timeout=2):
    return es.scan_one_email("127.0.0.1", port, "SMTPS", None, timeout)


def test_every_port_of_one_stalling_host_gets_its_one_fallback_handshake_attempt(monkeypatch, short_deadline):
    peers = [EmailPeer("implicit", stall=_stall_everything, stall_cap=60.0) for _ in range(7)]
    try:
        monkeypatch.setattr(es, "EMAIL_PORTS", [(p.port, "SMTPS", "SMTPS", None) for p in peers])
        monkeypatch.setattr(es, "_FALLBACK_HOST_CAP", es._PerHostCap(es.EMAIL_MAX_FALLBACK_PER_HOST))
        rows = es.scan_email_targets(["127.0.0.1"], 2)
        attempts = [p.accepted for p in peers]
    finally:
        for p in peers:
            p.close()
    assert len(rows) == 7
    assert all(n >= 1 for n in attempts), attempts  # no port is left untouched
    # a real stall is a TIMEOUT: the peer was contacted and never answered
    assert sorted(r.tls_blocker_reason for r in rows) == ["TIMEOUT"] * 7
    assert es.EMAIL_MAX_FALLBACK_PER_HOST >= len(es.EMAIL_PORTS)


def test_a_real_stall_of_one_port_is_still_a_timeout(short_deadline):
    with EmailPeer("implicit", stall=_stall_everything, stall_cap=60.0) as peer:
        row = _scan(peer.port)
    assert row.tls_blocker_reason == "TIMEOUT"


def _exhausted(monkeypatch):
    for name in ("_SSLYZE_SLOTS", "_FALLBACK_SLOTS"):
        sem = threading.BoundedSemaphore(1)
        sem.acquire()
        monkeypatch.setattr(es, name, sem)


def test_with_no_worker_free_in_the_process_the_row_is_not_assessed_and_not_a_timeout(monkeypatch, short_deadline):
    _exhausted(monkeypatch)
    with EmailPeer("implicit") as peer:
        row = _scan(peer.port)
        contacted = peer.accepted
    assert row.tls_blocker_reason == NOT_ASSESSED
    assert row.sslyze_fallback == "no_sslyze_slot"
    assert row.tls_version is None and row.tls_suite_check is None and not row.scan_error
    assert contacted == 0  # nothing was observed, nothing is claimed


def _not_assessed_row(monkeypatch):
    _exhausted(monkeypatch)
    with EmailPeer("implicit") as peer:
        return tc.row.__globals__["CryptoEndpoint"](  # a real scan row, relabelled to the finding's host:port
            **{**{c: getattr(r, c) for c in ("tls_blocker_reason", "sslyze_fallback")},
               "host": tc.HOST, "port": 465, "protocol": "SMTPS", "service_detail": "SMTPS:465"}
        ) if (r := _scan(peer.port)) else None


def test_a_not_assessed_row_never_closes_raises_or_counts(monkeypatch, tmp_path, short_deadline):
    na = _not_assessed_row(monkeypatch)
    assert na.tls_blocker_reason == NOT_ASSESSED
    db = str(tmp_path / "q.db")
    tc.init_db(db)
    tc.scan(db, "s1", 0, [tc.row(465, weak=True)])
    assert tc.ports(db, "s1", HIGH, "open") == {465}
    tc.scan(db, "s2", 1, [na])
    assert tc.ports(db, "s2", HIGH, "closed") == set()
    assert tc.ports(db, "s2", HIGH, "open") | tc.ports(db, "s2", HIGH, "not_observed") == {465}
    # no finding, no counter, no coverage
    assert derive_report_findings([na]) == [] and derive_dashboard_scoring_findings([na]) == []
    ev = build_evidence_summary([na], [], reference_utc=datetime(2026, 12, 28))
    assert ev["motion_email_plaintext_count"] == 0 and ev["motion_email_starttls_missing_count"] == 0
    assert ev["motion_email_weak_cipher_count"] == 0
    assert not ev.get("assessable_endpoint_count") and not ev.get("protocol_counts", {}).get("SMTPS")


def test_the_warning_names_unassessed_ports_apart_from_ports_that_only_missed_sslyze():
    def mk(port, blocker, reason):
        ep = es.CryptoEndpoint(host="m.example", port=port, protocol="SMTPS")
        ep.tls_blocker_reason, ep.sslyze_fallback = blocker, reason
        return ep

    rows = [mk(25, NOT_ASSESSED, "no_sslyze_slot"), mk(465, None, "no_sslyze_slot"), mk(587, "TIMEOUT", "no_connectivity")]
    log = SimpleNamespace(msgs=[], warning=lambda m: log.msgs.append(m))
    es._report_no_slot(rows, log)
    assert len(log.msgs) == 1
    msg = log.msgs[0]
    first, _, second = msg.partition("scanned with the built-in check only")
    assert "m.example:25" in msg and "m.example:465" in msg and "587" not in msg
    assert "could not be assessed" in first and "m.example:25" in first and "m.example:465" not in first
    assert "m.example:465" in second and "m.example:25" not in second


def test_a_missing_worker_for_step_two_or_the_confirmation_leaves_the_verdict_null_and_the_row_unchanged(monkeypatch):
    real = es._sslyze_results

    def results(request, wait):
        if es.ScanCommand.TLS_1_0_CIPHER_SUITES in request.scan_commands:
            raise es._SlotUnavailable("no worker for step two")
        return real(request, wait)

    with EmailPeer("implicit") as peer:
        full = _scan(peer.port)
    monkeypatch.setattr(es, "_sslyze_results", results)
    with EmailPeer("implicit") as peer:
        cut = _scan(peer.port)
    assert full.tls_suite_check == "clean" and cut.tls_suite_check is None
    for f in ("tls_version", "cipher_suite", "cert_subject", "cert_pubkey_alg", "tls_pfs_supported"):
        assert getattr(cut, f) == getattr(full, f), f
    assert cut.tls_blocker_reason is None and cut.sslyze_fallback is None
