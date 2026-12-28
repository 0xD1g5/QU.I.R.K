"""Phase 278 plan 06 Task 3 (D-19, D-36, D-39): an email finding closes on its own row, port by port.

Real rows, the real evidence writer shape (``email_scan_json`` on the row of the LOWEST port of a host, written
even when that port did not answer), the real finding evaluator, the real snapshot writer and the real
``compute_closure``. Only the network is replaced.

Both email suite titles, "Weak cipher suite on email TLS endpoint" (HIGH) and "Non-PFS cipher suite on email TLS
endpoint" (MEDIUM), close only when the scan of that port gave the verdict ``clean``; NULL and ``weak`` refuse.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from quirk.db import get_session, init_db
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.intelligence.closure import compute_closure
from quirk.intelligence.remediation_persist import persist_remediation_snapshot
from quirk.intelligence.scope_signature import (
    SCOPE_SIGNATURE_VERSION,
    assess_probe_health,
    endpoint_has_family_evidence,
    tls_suite_check_allows_closure,
)
from quirk.models import CryptoEndpoint, RemediationItemFingerprint, ScanScopeSignature

HOST = "mail.example.test"
HIGH = "Weak cipher suite on email TLS endpoint"
MEDIUM = "Non-PFS cipher suite on email TLS endpoint"
NO_STARTTLS = "Mail service does not offer STARTTLS"
WEAK = "TLS_RSA_WITH_AES_256_CBC_SHA"
STRONG = "TLS_AES_256_GCM_SHA384"
SOUND12 = "TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256"
S1, S2, S3 = "scan-e278-1", "scan-e278-2", "scan-e278-3"
_T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)
LABEL = {25: "SMTP-STARTTLS", 587: "SMTP-STARTTLS", 465: "SMTPS", 143: "IMAP-STARTTLS", 993: "IMAPS"}


def row(port, *, weak=False, verdict="__auto__", suite=None, version=None, pfs=None, **kw):
    """An email TLS row the way the scanner writes it (verdict clean/weak/None; ``weak`` = a weak stored suite)."""
    if verdict == "__auto__":
        verdict = "weak" if weak else "clean"
    return CryptoEndpoint(
        host=HOST, port=port, protocol=LABEL[port], service_detail=f"{LABEL[port]}:{port}",
        tls_version=version or ("TLSv1.2" if weak else "TLSv1.3"),
        cipher_suite=suite or (WEAK if weak else STRONG),
        tls_pfs_supported=False if weak else (True if pfs is None else pfs),
        tls_suite_check=verdict, tls_weak_suites=WEAK if verdict == "weak" else None, **kw,
    )


def refused(port):
    return CryptoEndpoint(host=HOST, port=port, protocol=LABEL[port], service_detail=f"{LABEL[port]}:{port}",
                          tls_blocker_reason="CONNECTION_REFUSED")


def not_offered(port):
    return CryptoEndpoint(host=HOST, port=port, protocol=LABEL[port], service_detail=f"{LABEL[port]}:{port}",
                          tls_blocker_reason="STARTTLS_NOT_OFFERED")


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "q.db")
    init_db(path)
    return path


def scan(db, sid, order, rows):
    """One scan: the evidence json sits on the lowest port's row, as ``scan_email_targets`` writes it."""
    rows = sorted(rows, key=lambda e: e.port)
    rows[0].email_scan_json = json.dumps({"host": HOST, "ports": [{"port": r.port} for r in rows]})
    with get_session(db) as s:
        for ep in rows:
            ep.scan_run_id = sid
            s.add(ep)
        s.commit()
        for ep in rows:
            s.refresh(ep)
        s.expunge_all()
    persist_remediation_snapshot(db, sid, rows, derive_report_findings(rows))
    cfg = SimpleNamespace(scan=SimpleNamespace(tls_enum_mode="fast"), connectors=SimpleNamespace(enable_email=True))
    health = assess_probe_health(cfg, rows, {"timings_sec": {"email_scanning": 1.0}})
    with get_session(db) as s:
        s.add(ScanScopeSignature(scan_run_id=sid, signature_version=SCOPE_SIGNATURE_VERSION, digest="same",
                                 target_set_digest="tsd", probe_health_json=json.dumps(health),
                                 created_at=_T0 + timedelta(days=order)))
        s.commit()
    return compute_closure(db, sid)


def ports(db, sid, title, state):
    with get_session(db) as s:
        return {r.port for r in s.query(RemediationItemFingerprint).filter_by(scan_run_id=sid, state=state)
                if (r.finding_title or "") == title}


# ---------------------------------------------------------------- closes (the verdict is clean)
def test_a_real_fix_on_465_closes_while_25_refused_the_connection(db):
    scan(db, S1, 0, [row(25, weak=True), row(465, weak=True)])
    assert ports(db, S1, HIGH, "open") == {25, 465}
    scan(db, S2, 1, [refused(25), row(465)])
    assert ports(db, S2, HIGH, "closed") == {465}
    assert 25 not in ports(db, S2, HIGH, "closed")


def test_each_port_closes_on_its_own_row_not_on_the_row_that_carries_the_json(db):
    rows1 = [row(25, weak=True), row(587, weak=True), row(993, weak=True)]
    scan(db, S1, 0, rows1)
    scan(db, S2, 1, [row(25), row(587), row(993)])
    assert ports(db, S2, HIGH, "closed") == {25, 587, 993}


def test_one_port_fixed_and_another_not_only_the_fixed_one_closes(db):
    scan(db, S1, 0, [row(587, weak=True), row(993, weak=True)])
    scan(db, S2, 1, [row(587), row(993, weak=True)])
    assert ports(db, S2, HIGH, "closed") == {587}
    assert ports(db, S2, HIGH, "open") == {993}


def test_a_row_from_before_this_phase_followed_by_a_clean_scan_closes(db):
    scan(db, S1, 0, [row(465, weak=True, verdict=None)])  # no verdict column then
    assert ports(db, S1, HIGH, "open") == {465}
    scan(db, S2, 1, [row(465)])
    assert ports(db, S2, HIGH, "closed") == {465}


# ---------------------------------------------------------------- refusals (a false 'fixed' is the worst outcome)
def test_tls13_enabled_but_the_weak_suite_still_accepted_stays_open_on_25_and_on_465(db):
    scan(db, S1, 0, [row(25, weak=True), row(465, weak=True)])
    # TLS 1.3 now enabled: the stored suite is strong, the complete check still finds the weak TLS 1.2 suite
    res = scan(db, S2, 1, [row(25, verdict="weak", version="TLSv1.3", suite=STRONG, pfs=True),
                           row(465, verdict="weak", version="TLSv1.3", suite=STRONG, pfs=True)])
    assert ports(db, S2, HIGH, "closed") == set(), res
    assert ports(db, S2, HIGH, "open") == {25, 465}


@pytest.mark.parametrize("why", ["old row, never enumerated", "deadline, step two did not finish", "sslyze fallback"])
def test_a_null_verdict_never_closes_the_high(db, why):
    scan(db, S1, 0, [row(465, weak=True)])
    extra = {"sslyze_fallback": "no_connectivity"} if why == "sslyze fallback" else {}
    scan(db, S2, 1, [row(465, verdict=None, **extra)])
    assert ports(db, S2, HIGH, "closed") == set()


def test_the_non_pfs_medium_never_enters_the_closure_snapshot_so_nothing_can_close_it_wrongly(db):
    """D-39 names the MEDIUM, but a remediation row is written only for HIGH/CRITICAL findings and for
    fingerprint titles, and this MEDIUM is neither. Pinned as a fact (SUMMARY deviation): there is no row to
    close, with any verdict. The refusal in closure.py for the title is kept for the day it becomes one."""
    scan(db, S1, 0, [row(465, verdict="clean", suite=SOUND12, version="TLSv1.2", pfs=False)])
    assert derive_report_findings([row(465, verdict="clean", suite=SOUND12, version="TLSv1.2", pfs=False)])
    assert ports(db, S1, MEDIUM, "open") == set()
    scan(db, S2, 1, [row(465, verdict=None)])
    assert ports(db, S2, MEDIUM, "closed") == set()


def test_a_suite_the_medium_used_to_name_is_a_high_now_and_stays_open_until_clean(db):
    """A NULL suite was the MEDIUM 'advertises ECDHE' (never a row). It is the HIGH now: open while accepted."""
    scan(db, S1, 0, [row(465, verdict="weak", suite="TLS_ECDHE_RSA_WITH_NULL_SHA", version="TLSv1.2", pfs=False)])
    assert ports(db, S1, HIGH, "open") == {465}
    scan(db, S2, 1, [row(465, verdict="weak", suite="TLS_ECDHE_RSA_WITH_NULL_SHA", version="TLSv1.2", pfs=False)])
    assert ports(db, S2, HIGH, "closed") == set()
    scan(db, S3, 2, [row(465)])
    assert ports(db, S3, HIGH, "closed") == {465}


def test_a_server_that_dropped_starttls_is_not_fixed_and_the_pair_of_findings_reads_truthfully(db):
    scan(db, S1, 0, [row(25, weak=True)])
    scan(db, S2, 1, [not_offered(25)])
    assert ports(db, S2, HIGH, "closed") == set()  # no TLS row was observed: not proven fixed
    assert ports(db, S2, NO_STARTTLS, "open") == {25}  # its own HIGH is raised


def test_the_older_carried_scan_does_not_close_either(db):
    scan(db, S1, 0, [row(465, weak=True)])
    scan(db, S2, 1, [row(465, verdict=None)])
    scan(db, S3, 2, [row(465, verdict="weak", version="TLSv1.3", suite=STRONG, pfs=True)])
    assert ports(db, S3, HIGH, "closed") == set()


# ---------------------------------------------------------------- the per-row evidence changes no other email title
def test_the_per_row_evidence_lets_the_not_offered_finding_close_on_587(db):
    """Before: only the lowest port's row carried evidence, so a finding on 587 stayed open for ever."""
    scan(db, S1, 0, [row(25), not_offered(587)])
    assert ports(db, S1, NO_STARTTLS, "open") == {587}
    scan(db, S2, 1, [row(25), row(587)])
    assert ports(db, S2, NO_STARTTLS, "closed") == {587}


def test_a_port_that_is_refused_or_still_not_offered_keeps_the_not_offered_finding_open(db):
    scan(db, S1, 0, [row(25), not_offered(587)])
    scan(db, S2, 1, [row(25), refused(587)])
    assert ports(db, S2, NO_STARTTLS, "closed") == set()
    scan(db, S3, 2, [row(25), not_offered(587)])
    assert ports(db, S3, NO_STARTTLS, "closed") == set()


def test_the_row_predicate_of_email_evidence():
    ok = row(465)
    assert endpoint_has_family_evidence(ok, "email") is True
    assert endpoint_has_family_evidence(row(465, scan_error="x"), "email") is False
    assert endpoint_has_family_evidence(refused(465), "email") is False
    assert endpoint_has_family_evidence(row(465, sslyze_fallback="error"), "email") is False
    no_version = CryptoEndpoint(host=HOST, port=465, protocol="SMTPS")
    assert endpoint_has_family_evidence(no_version, "email") is False
    carrier = CryptoEndpoint(host=HOST, port=25, protocol="SMTP-STARTTLS",
                             email_scan_json=json.dumps({"ports": [{"port": 25}]}), tls_blocker_reason="TIMEOUT")
    assert endpoint_has_family_evidence(carrier, "email") is True  # the evidence field alone, as before


def test_the_suite_check_function_with_the_email_labels():
    labels = frozenset(LABEL.values())
    assert tls_suite_check_allows_closure([row(465)], labels) is True
    assert tls_suite_check_allows_closure([row(465, verdict=None)], labels) is False
    assert tls_suite_check_allows_closure([row(465, weak=True)], labels) is False
    assert tls_suite_check_allows_closure([], labels) is True
