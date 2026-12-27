"""Phase 268-01 (D-08 / D-12): /api/compare per-side status and finding instance."""
from __future__ import annotations

from datetime import datetime

from quirk.models import ScanCheckpoint, ScanJob
from tests.test_dashboard_scan_history import (
    _make_client_and_session,
    _seed_session,
)

RUN_A = "2026-11-10T10:00:00"
RUN_B = "2026-11-09T10:00:00"
T_A = datetime(2026, 11, 10, 10, 0, 0)
T_B = datetime(2026, 11, 9, 10, 0, 0)


def _http(host, run, port=80, **extra):
    return dict(host=host, port=port, protocol="HTTP", severity=None,
                scan_run_id=run, **extra)


def _compare(client, a, b):
    r = client.get("/api/compare", params={"a": a, "b": b})
    assert r.status_code == 200, r.text
    return r.json()


def _checkpoint(Session, run, stage, status):
    db = Session()
    try:
        db.add(ScanCheckpoint(scan_run_id=run, stage=stage, status=status,
                              completed_at=datetime(2026, 11, 10, 12, 0, 0),
                              endpoint_count=1))
        db.commit()
    finally:
        db.close()


def _job(Session, run, status):
    db = Session()
    try:
        db.add(ScanJob(job_id=f"job-{status}-{run[-2:]}", status=status,
                       target="10.0.0.0/24", profile="quick",
                       calibration="balanced", scan_run_id=run))
        db.commit()
    finally:
        db.close()


def _two(Session):
    _seed_session(Session, T_A, [_http("keep", RUN_A), _http("new", RUN_A, port=8080)])
    _seed_session(Session, T_B, [_http("keep", RUN_B)])


def test_compare_status_complete_by_default():
    client, Session = _make_client_and_session()
    _two(Session)
    _checkpoint(Session, RUN_A, "reports", "completed")
    _checkpoint(Session, RUN_B, "reports", "completed")
    body = _compare(client, RUN_A, RUN_B)
    assert body["scan_a"]["status"] == "complete"
    assert body["scan_b"]["status"] == "complete"


def test_compare_status_incomplete_side():
    client, Session = _make_client_and_session()
    _two(Session)
    _checkpoint(Session, RUN_A, "reports", "completed")
    _checkpoint(Session, RUN_B, "tls", "completed")  # no reports checkpoint
    body = _compare(client, RUN_A, RUN_B)
    assert body["scan_a"]["status"] == "complete"
    assert body["scan_b"]["status"] == "incomplete"
    # The server keeps sending numbers; the client withholds.
    assert "score" in body["scan_b"] and "subscores" in body["scan_b"]
    assert "score_delta" in body
    assert [f["host"] for f in body["added_findings"]]


def test_compare_status_running_side():
    client, Session = _make_client_and_session()
    _two(Session)
    _checkpoint(Session, RUN_A, "tls", "completed")
    _job(Session, RUN_A, "running")
    _checkpoint(Session, RUN_B, "reports", "completed")
    body = _compare(client, RUN_A, RUN_B)
    assert body["scan_a"]["status"] == "running"
    assert body["scan_b"]["status"] == "complete"


def test_compare_status_null_key_side_is_complete():
    client, Session = _make_client_and_session()
    # Legacy NULL-key rows are addressed by the 1-second window on scanned_at.
    _seed_session(Session, T_A, [_http("keep", None)])
    _seed_session(Session, T_B, [_http("keep", RUN_B)])
    _checkpoint(Session, RUN_B, "reports", "completed")
    body = _compare(client, T_A.isoformat(), RUN_B)
    assert body["scan_a"]["status"] == "complete"


def test_compare_status_query_failure_is_non_fatal(monkeypatch):
    client, Session = _make_client_and_session()
    _two(Session)
    _checkpoint(Session, RUN_B, "tls", "completed")

    def boom(db):
        raise RuntimeError("status store down")

    monkeypatch.setattr("quirk.dashboard.api.routes.scan.incomplete_scan_run_ids", boom)
    body = _compare(client, RUN_A, RUN_B)
    # WR-03: still a 200 (never fatal), but keyed sides fail closed.
    assert body["scan_a"]["status"] == "incomplete"
    assert body["scan_b"]["status"] == "incomplete"


def test_compare_status_failure_logs_warning_and_keeps_null_key_complete(
    monkeypatch, caplog
):
    import logging

    client, Session = _make_client_and_session()
    _seed_session(Session, T_A, [_http("keep", None)])
    _seed_session(Session, T_B, [_http("keep", RUN_B)])

    def boom(db):
        raise RuntimeError("status store down")

    monkeypatch.setattr("quirk.dashboard.api.routes.scan.incomplete_scan_run_ids", boom)
    with caplog.at_level(logging.WARNING, logger="quirk.dashboard.api.routes.scan"):
        body = _compare(client, T_A.isoformat(), RUN_B)
    assert body["scan_a"]["status"] == "complete"  # NULL key: nothing to consult
    assert body["scan_b"]["status"] == "incomplete"  # keyed: unknown, so withheld
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert any("Compare status lookup failed" in r.getMessage() for r in warnings)


def _inst_rows(run, instances):
    return [
        dict(host="idp", port=443, protocol="TLS", severity=None, scan_run_id=run,
             tls_version="TLSv1.3", cert_subject="CN=a", cert_issuer="CN=a",
             cert_not_after=datetime(2026, 11, 12, 0, 0, 0))
        for _ in instances
    ]


def test_compare_instance_on_added_findings():
    """Same host/port/title findings differing only by instance (service rows)."""
    from quirk.dashboard.api.routes import scan as scan_mod

    orders = []
    for order in (("bbbb000000000002", "aaaa000000000001"),
                  ("aaaa000000000001", "bbbb000000000002")):
        client, Session = _make_client_and_session()
        _seed_session(Session, T_A, [_http("keep", RUN_A)])
        _seed_session(Session, T_B, [_http("keep", RUN_B)])

        def fake_derive(eps, _order=order):
            base = [dict(host="keep", port=80, title="Plain HTTP", severity="HIGH",
                         protocol="HTTP", description="d")]
            if eps and eps[0].scan_run_id == RUN_A:
                base += [dict(host="idp", port=443, title="Weak JWKS key",
                              severity="HIGH", protocol="API", description="d",
                              instance=i) for i in _order]
            return base

        orig = scan_mod.derive_dashboard_scoring_findings
        scan_mod.derive_dashboard_scoring_findings = fake_derive
        try:
            body = _compare(client, RUN_A, RUN_B)
        finally:
            scan_mod.derive_dashboard_scoring_findings = orig
        orders.append([f["instance"] for f in body["added_findings"]])
    assert orders[0] == orders[1] == ["aaaa000000000001", "bbbb000000000002"]
