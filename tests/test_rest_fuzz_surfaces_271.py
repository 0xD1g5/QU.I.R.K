"""Phase 271 D-09 (FUZZ-10): every surface lists the same REST fuzz findings.

One estate: the five post-fix fuzz rows (alg_confusion, observed cipher_weak,
observed tls_downgrade_accepted, observed hsts_missing, http_creds), the INFO
rows and the stored-unmarked rows from the 271-02 divergence builders. The per-scan
report, ``quirk sensor merge``, the dashboard auto-merge, the notify trend, the
Trends route, ``/api/scan/latest`` (the API the /print page renders), Compare
and finding-by-id all show exactly the five D-01 (title, severity) pairs for the
fuzz hosts and nothing for the INFO or stored-unmarked hosts. A spy on the one
shared builder proves each surface got its findings from the derivers.
"""
from __future__ import annotations

import argparse
from datetime import datetime
from types import SimpleNamespace

import pytest

from quirk.db import get_session, init_db
from quirk.models import CryptoEndpoint, IntegrationDelivery, ScheduledRun, ScheduledScan
from tests.fixtures import divergence_rows as d

PREV_TS = datetime(2026, 12, 1, 9, 0, 0)
CURR_TS = datetime(2026, 12, 2, 9, 0, 0)

ALG = "JWT algorithm confusion: server accepted a forged HS256 token"
CIPHER = "Weak TLS cipher suites accepted"
LEGACY = "Legacy TLS versions allowed (TLS 1.0/1.1)"
HSTS = "HSTS header missing on HTTPS API"
HTTP_CREDS = ("Spec sends authenticated requests to a plaintext HTTP server "
              "(declared in the spec, not tested)")

# host -> (title, severity): the five D-01 findings.
EXPECTED = {
    d._fam_host(128): (ALG, "CRITICAL"),
    d._fam_host(129): (CIPHER, "HIGH"),
    d._fam_host(130): (LEGACY, "LOW"),
    d._fam_host(131): (HSTS, "MEDIUM"),
    d._fam_host(132): (HTTP_CREDS, "MEDIUM"),
}
# INFO rows and stored-unmarked rows: inventory only, no finding.
SILENT_HOSTS = {d._fam_host(133), d._fam_host(134)}
FUZZ_HOSTS = set(EXPECTED) | SILENT_HOSTS

SURFACES = [
    "per_scan_report",
    "merge_cli",
    "merge_auto",
    "notify_trend",
    "dashboard_trends",
    "dashboard_scan_latest",
    "dashboard_compare",
    "dashboard_finding_by_id",
]


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    for var in ("QUIRK_CONFIG_PATH", "QUIRK_API_TOKEN", "QUIRK_DB_PATH"):
        monkeypatch.delenv(var, raising=False)
    work = tmp_path / "cwd"
    work.mkdir()
    monkeypatch.chdir(work)


@pytest.fixture
def builder_calls(monkeypatch):
    """Count calls to the one shared fuzz builder, as seen by both derivers."""
    import quirk.dashboard.api.finding_derivation as fd
    import quirk.engine.findings_evaluator as fe

    calls = {"n": 0}
    real = fe.rest_fuzz_findings

    def counting(e):
        calls["n"] += 1
        return real(e)

    monkeypatch.setattr(fe, "rest_fuzz_findings", counting)
    monkeypatch.setattr(fd, "rest_fuzz_findings", counting)
    return calls


def _fuzz_rows():
    rows = (d._rest_fuzz_alg_confusion() + d._rest_fuzz_cipher_weak_observed()
            + d._rest_fuzz_tls_downgrade_observed()
            + d._rest_fuzz_hsts_missing_observed() + d._rest_fuzz_http_creds()
            + d._rest_fuzz_info_rows() + d._rest_fuzz_stored_unmarked())
    for r in rows:
        r.id = None  # let the DB assign ids
        r.scanned_at = CURR_TS
    return rows


def _seed(tmp_path) -> str:
    db_path = str(tmp_path / "fuzz271.db")
    init_db(db_path)
    with get_session(db_path) as db:
        db.add(CryptoEndpoint(host="prev.example", port=443, protocol="TLS",
                              tls_version="TLSv1.3", scanned_at=PREV_TS))
        for r in _fuzz_rows():
            db.add(r)
    return db_path


def _spy_report_deriver(monkeypatch):
    import quirk.engine.findings_evaluator as fe

    captured: list = []
    real = fe.derive_report_findings

    def spy(*a, **kw):
        out = real(*a, **kw)
        captured.append(list(out))
        return out

    monkeypatch.setattr(fe, "derive_report_findings", spy)
    return captured


def _client(db_path):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db

    engine = create_engine(f"sqlite:///{db_path}",
                           connect_args={"check_same_thread": False})
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _override():
        s = factory()
        try:
            yield s
        finally:
            s.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override
    return TestClient(app), engine


def _pairs(findings):
    """{host: [(title, severity), ...]} for findings on the fuzz hosts."""
    out: dict = {}
    for f in findings:
        host = f.get("host")
        if host in FUZZ_HOSTS:
            out.setdefault(host, []).append((f.get("title"), f.get("severity")))
    return out


def _surface(name, tmp_path, monkeypatch, db_path):
    if name == "per_scan_report":
        from quirk.engine.findings_evaluator import derive_report_findings

        with get_session(db_path) as db:
            eps = db.query(CryptoEndpoint).filter(
                CryptoEndpoint.scanned_at == CURR_TS).all()
            return _pairs(derive_report_findings(eps))

    if name == "merge_cli":
        from quirk.cli.sensor_cmd import _cmd_merge

        captured = _spy_report_deriver(monkeypatch)
        try:
            _cmd_merge(argparse.Namespace(db=db_path, config=None, stale_days=30))
        except SystemExit as exc:
            assert exc.code in (0, None), exc.code
        assert captured, "merge never derived findings"
        return _pairs(captured[-1])

    if name == "merge_auto":
        from quirk.dashboard.api.routes.sensor import run_auto_merge

        captured = _spy_report_deriver(monkeypatch)
        run_auto_merge(db_path, None)
        with get_session(db_path) as db:
            statuses = [r.status for r in db.query(IntegrationDelivery).filter_by(
                destination="auto_merge")]
        assert statuses == ["ok"], statuses
        assert captured, "auto-merge never derived findings"
        return _pairs(captured[-1])

    if name == "notify_trend":
        from quirk.notify import dispatcher
        from quirk.notify.config import NotifyCfg

        captured = {}
        real = dispatcher.compute_trend_report

        def spy(*a, **kw):
            captured["report"] = real(*a, **kw)
            return captured["report"]

        monkeypatch.setattr(dispatcher, "compute_trend_report", spy)
        monkeypatch.setattr(dispatcher, "load_notifications_config",
                            lambda: NotifyCfg(trigger_score_floor=-1000))
        with get_session(db_path) as db:
            sched = ScheduledScan(name="s271", cron_expr="* * * * *",
                                  target="127.0.0.1", enabled=True,
                                  created_at=CURR_TS)
            db.add(sched)
            db.flush()
            run = ScheduledRun(schedule_id=sched.id, dispatched_at=CURR_TS,
                               status="completed")
            db.add(run)
            db.flush()
            dispatcher.dispatch_notifications(run=run, schedule=sched, db=db)
        assert "report" in captured, "dispatcher never reached compute_trend_report"
        sample = [s.model_dump() if hasattr(s, "model_dump") else dict(vars(s))
                  for s in captured["report"].new_findings_sample]
        return _pairs(sample)

    client, engine = _client(db_path)
    try:
        if name == "dashboard_trends":
            resp = client.get("/api/trends")
            assert resp.status_code == 200, resp.text
            return _pairs(resp.json()["new_findings_sample"])
        if name == "dashboard_scan_latest":
            resp = client.get("/api/scan/latest")
            assert resp.status_code == 200, resp.text
            return _pairs(resp.json()["findings"])
        if name == "dashboard_compare":
            resp = client.get("/api/compare", params={
                "a": CURR_TS.isoformat(), "b": PREV_TS.isoformat()})
            assert resp.status_code == 200, resp.text
            body = resp.json()
            # The earlier scan had no fuzz rows, so nothing is removed or
            # shared: every fuzz finding is "added" on the newer side.
            assert not [f for f in body["removed_findings"]
                        if f.get("host") in FUZZ_HOSTS]
            return _pairs(body["added_findings"])
    finally:
        engine.dispose()

    assert name == "dashboard_finding_by_id"
    from quirk.dashboard.api.finding_derivation import finding_by_id_and_title

    out: dict = {}
    with get_session(db_path) as db:
        titles = {t for t, _sev in EXPECTED.values()}
        for host in sorted(FUZZ_HOSTS):
            for (eid,) in db.query(CryptoEndpoint.id).filter(
                    CryptoEndpoint.host == host).all():
                for title in sorted(titles):
                    ep, finding = finding_by_id_and_title(db, eid, title)
                    assert ep is not None
                    if finding is not None:
                        out.setdefault(host, []).append(
                            (finding.title, finding.severity))
    return out


@pytest.mark.parametrize("surface", SURFACES)
def test_surface_lists_the_five_fuzz_findings(surface, tmp_path, monkeypatch,
                                              builder_calls):
    db_path = _seed(tmp_path)
    got = _surface(surface, tmp_path, monkeypatch, db_path)

    assert builder_calls["n"] > 0, f"{surface}: the shared fuzz builder was never called"
    assert set(got) == set(EXPECTED), f"{surface}: hosts {sorted(got)}"
    for host, pair in EXPECTED.items():
        assert got[host] == [pair], f"{surface}: {host} -> {got[host]!r}, want {pair!r}"
    for host in SILENT_HOSTS:
        assert host not in got, f"{surface}: INFO/unmarked host {host} raised {got[host]!r}"


def test_storyline_scan_latest_findings_resolve_by_id_and_title(tmp_path, builder_calls):
    """D-09(5): each fuzz finding /api/scan/latest renders resolves by (id, title)."""
    from quirk.dashboard.api.finding_derivation import finding_by_id_and_title

    db_path = _seed(tmp_path)
    client, engine = _client(db_path)
    try:
        resp = client.get("/api/scan/latest")
        assert resp.status_code == 200, resp.text
        listed = [f for f in resp.json()["findings"] if f.get("host") in EXPECTED]
    finally:
        engine.dispose()
    assert len(listed) == len(EXPECTED), listed

    with get_session(db_path) as db:
        for f in listed:
            ep, found = finding_by_id_and_title(db, f["id"], f["title"])
            assert ep is not None and found is not None, f
            assert (found.title, found.severity) == EXPECTED[f["host"]], f
            assert found.severity == f["severity"]
