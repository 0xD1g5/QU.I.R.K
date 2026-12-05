"""Phase 249-02 (CFG-02, D-05/D-08/A-05): aliases make a host move one finding."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from quirk.db import get_session, init_db
from quirk.intelligence.burndown import compute_burndown
from quirk.intelligence.closure import compute_closure
from quirk.intelligence.remediation_persist import persist_remediation_snapshot
from quirk.models import CryptoEndpoint, RemediationItemFingerprint, ScanScopeSignature
from quirk.ticketing.base import TicketingChannel

PRIOR = "scan-alias-prior"
CURRENT = "scan-alias-current"
OLD, NEW, PORT = "10.0.0.4", "10.0.0.5", 443
TITLE = "Plaintext HTTP service detected"
HEALTHY_TLS = {
    "tls": {
        "status": "healthy",
        "evidence_field": "tls_capabilities_json",
        "endpoints_seen": 1,
        "endpoints_with_evidence": 1,
    }
}


def _finding(host):
    return {"host": host, "port": PORT, "title": TITLE, "severity": "MEDIUM",
            "recommendation": "Terminate TLS at this endpoint."}


def _seed(tmp_path, *, current_digest="digest-a"):
    db = str(tmp_path / "quirk.db")
    init_db(db)
    now = datetime.now(timezone.utc)
    with get_session(db) as s:
        for sid, digest, ts, health in (
            (PRIOR, "digest-a", now - timedelta(days=1), {}),
            (CURRENT, current_digest, now, HEALTHY_TLS),
        ):
            s.add(ScanScopeSignature(
                scan_run_id=sid, signature_version="2.0.0", digest=digest,
                target_set_digest="tsd-a", probe_health_json=json.dumps(health), created_at=ts))
        s.add(CryptoEndpoint(host=OLD, port=PORT, protocol="TLS", scan_run_id=PRIOR))
        s.add(CryptoEndpoint(host=NEW, port=PORT, protocol="TLS", scan_run_id=CURRENT,
                             tls_capabilities_json='{"ok": true}'))
        s.commit()
    persist_remediation_snapshot(db, PRIOR, [CryptoEndpoint(host=OLD, port=PORT, protocol="TLS")],
                                 [_finding(OLD)])
    persist_remediation_snapshot(db, CURRENT, [CryptoEndpoint(host=NEW, port=PORT, protocol="TLS")],
                                 [_finding(NEW)])
    return db


def _burndown_total(db, scan):
    with get_session(db) as s:
        return sum(b["fingerprints"] for b in compute_burndown(s, scan_run_id=scan).values())


def test_seeded_fingerprints_match_compute_fingerprint(tmp_path):
    db = _seed(tmp_path)
    with get_session(db) as s:
        for sid, host in ((PRIOR, OLD), (CURRENT, NEW)):
            fps = {r.finding_fingerprint for r in s.query(RemediationItemFingerprint)
                   .filter(RemediationItemFingerprint.scan_run_id == sid).all()}
            assert TicketingChannel.compute_fingerprint(_finding(host)) in fps


def test_unaliased_host_move_is_carried_plus_new(tmp_path):
    db = _seed(tmp_path)
    counters = compute_closure(db, CURRENT)
    assert counters["refused_absent_endpoint"] == 1
    assert counters["closed"] == 0
    assert _burndown_total(db, CURRENT) == 2


def test_aliased_host_move_is_one_finding(tmp_path):
    db = _seed(tmp_path)
    counters = compute_closure(db, CURRENT, aliases={OLD: NEW})
    assert counters["unchanged"] >= 1
    assert counters["closed"] == 0
    assert counters["refused_absent_endpoint"] == 0
    assert _burndown_total(db, CURRENT) == 1


def test_scope_mismatch_fixture_is_not_vacuous(tmp_path):
    db = _seed(tmp_path, current_digest="digest-b")
    for aliases in (None, {OLD: NEW}):
        counters = compute_closure(db, CURRENT, aliases=aliases)
        assert counters["refused_scope_mismatch"] == 1
        assert counters["refused_absent_endpoint"] == 0
        assert counters["unchanged"] == 0


def test_aliased_host_still_reporting_finding_stays_unchanged(tmp_path, caplog):
    """249 review CR-01: the old host is still scanned and still has the finding.

    Clause (e) must see the unaliased fingerprint before the aliased one; checking
    only the aliased one closed a live finding, and the close insert collided with
    the current scan's own row and rolled the whole closure back.
    """
    db = str(tmp_path / "quirk.db")
    init_db(db)
    now = datetime.now(timezone.utc)
    health = {"tls": dict(HEALTHY_TLS["tls"], endpoints_seen=2, endpoints_with_evidence=2)}
    with get_session(db) as s:
        for sid, ts, h in ((PRIOR, now - timedelta(days=1), {}), (CURRENT, now, health)):
            s.add(ScanScopeSignature(
                scan_run_id=sid, signature_version="2.0.0", digest="digest-a",
                target_set_digest="tsd-a", probe_health_json=json.dumps(h), created_at=ts))
        s.add(CryptoEndpoint(host=OLD, port=PORT, protocol="TLS", scan_run_id=PRIOR))
        for host in (OLD, NEW):
            s.add(CryptoEndpoint(host=host, port=PORT, protocol="TLS", scan_run_id=CURRENT,
                                 tls_capabilities_json='{"ok": true}'))
        s.commit()
    persist_remediation_snapshot(db, PRIOR, [CryptoEndpoint(host=OLD, port=PORT, protocol="TLS")],
                                 [_finding(OLD)])
    persist_remediation_snapshot(
        db, CURRENT,
        [CryptoEndpoint(host=h, port=PORT, protocol="TLS") for h in (OLD, NEW)],
        [_finding(OLD)])

    with caplog.at_level("ERROR"):
        counters = compute_closure(db, CURRENT, aliases={OLD: NEW})

    assert not [r for r in caplog.records if "failed to compute closure" in r.getMessage()]
    assert counters["unchanged"] == 1
    assert counters["closed"] == 0
    with get_session(db) as s:
        states = {(r.scan_run_id, r.host): r.state
                  for r in s.query(RemediationItemFingerprint).all()}
    assert states == {(PRIOR, OLD): "open", (CURRENT, OLD): "open"}
