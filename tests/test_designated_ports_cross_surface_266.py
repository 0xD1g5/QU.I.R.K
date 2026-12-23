"""Phase 266 D-16 (DETECT-14): every surface derives the same finding for a
plaintext HTTP row on an operator-designated TLS port.

One plaintext HTTP endpoint on port 8444. With the console config setting
``scan.tls_designated_ports: [8444]`` (exported as QUIRK_CONFIG_PATH), the
per-scan report, ``quirk sensor merge``, the dashboard auto-merge, the notify
dispatcher's trend report, the dashboard Trends route, the dashboard per-scan
findings and the finding-by-id detail all show "HTTP on TLS-designated port"
at the same severity. With a console config that sets no ports, every one
shows its pipeline's plaintext title instead (non-vacuous: the two legs
differ only in the config file).
"""
from __future__ import annotations

import argparse
from datetime import datetime
from types import SimpleNamespace

import pytest

from quirk.db import get_session, init_db
from quirk.models import CryptoEndpoint, IntegrationDelivery, ScheduledRun, ScheduledScan

DESIGNATED = "HTTP on TLS-designated port"
REPORT_PLAIN = "Plaintext HTTP service detected"
DASH_PLAIN = "Unencrypted HTTP service"
HTTP_TITLES = {DESIGNATED, REPORT_PLAIN, DASH_PLAIN}
HOST = "10.66.0.5"
PORT = 8444
PREV_TS = datetime(2026, 12, 1, 9, 0, 0)
CURR_TS = datetime(2026, 12, 2, 9, 0, 0)

# Which plaintext title each surface's pipeline uses without designation.
SURFACES = {
    "per_scan_report": REPORT_PLAIN,
    "merge_cli": REPORT_PLAIN,
    "merge_auto": REPORT_PLAIN,
    "notify_trend": DASH_PLAIN,
    "dashboard_trends": DASH_PLAIN,
    "dashboard_scan_latest": DASH_PLAIN,
    "dashboard_finding_by_id": DASH_PLAIN,
}


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    for var in ("QUIRK_CONFIG_PATH", "QUIRK_API_TOKEN", "QUIRK_DB_PATH"):
        monkeypatch.delenv(var, raising=False)
    # cwd holds no config.yaml, so the repo's ./config.yaml is never read.
    work = tmp_path / "cwd"
    work.mkdir()
    monkeypatch.chdir(work)


def _console_config(tmp_path, designated: bool) -> str:
    body = "intelligence:\n  profile: balanced\n"
    if designated:
        body += f"scan:\n  tls_designated_ports: [{PORT}]\n"
    else:
        body += "scan:\n  timeout: 5\n"
    path = tmp_path / ("console-designated.yaml" if designated else "console-plain.yaml")
    path.write_text(body, encoding="utf-8")
    return str(path)


def _seed(tmp_path) -> str:
    db_path = str(tmp_path / "surfaces.db")
    init_db(db_path)
    with get_session(db_path) as db:
        db.add(CryptoEndpoint(host="prev.example", port=443, protocol="TLS",
                              tls_version="TLSv1.3", scanned_at=PREV_TS))
        db.add(CryptoEndpoint(host=HOST, port=PORT, protocol="HTTP",
                              scanned_at=CURR_TS))
    return db_path


def _http_finding(findings):
    hits = [f for f in findings
            if int(f.get("port") or 0) == PORT and f.get("host") == HOST
            and f.get("title") in HTTP_TITLES]
    assert len(hits) == 1, f"expected one HTTP finding on {HOST}:{PORT}, got {hits}"
    return hits[0]["title"], hits[0]["severity"]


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


def _surface(name, tmp_path, monkeypatch, db_path, config_path, designated):
    """Return (title, severity) of the 8444 HTTP finding on one surface."""
    if name == "per_scan_report":
        from quirk.engine.findings_evaluator import derive_report_findings

        with get_session(db_path) as db:
            eps = db.query(CryptoEndpoint).filter(
                CryptoEndpoint.scanned_at == CURR_TS).all()
            ports = [PORT] if designated else []
            cfg = SimpleNamespace(scan=SimpleNamespace(tls_designated_ports=ports))
            return _http_finding(derive_report_findings(eps, cfg))

    if name == "merge_cli":
        from quirk.cli.sensor_cmd import _cmd_merge

        captured = _spy_report_deriver(monkeypatch)
        try:
            _cmd_merge(argparse.Namespace(db=db_path, config=None, stale_days=30))
        except SystemExit as exc:  # the CLI exits 0 after printing the merge
            assert exc.code in (0, None), exc.code
        assert captured, "merge never derived findings"
        return _http_finding(captured[-1])

    if name == "merge_auto":
        from quirk.dashboard.api.routes.sensor import run_auto_merge

        captured = _spy_report_deriver(monkeypatch)
        run_auto_merge(db_path, config_path)
        with get_session(db_path) as db:
            statuses = [r.status for r in db.query(IntegrationDelivery).filter_by(
                destination="auto_merge")]
        assert statuses == ["ok"], statuses
        assert captured, "auto-merge never derived findings"
        return _http_finding(captured[-1])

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
            sched = ScheduledScan(name="s266", cron_expr="* * * * *",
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
        return _http_finding(sample)

    client, engine = _client(db_path)
    try:
        if name == "dashboard_trends":
            resp = client.get("/api/trends")
            assert resp.status_code == 200, resp.text
            return _http_finding(resp.json()["new_findings_sample"])
        if name == "dashboard_scan_latest":
            resp = client.get("/api/scan/latest")
            assert resp.status_code == 200, resp.text
            return _http_finding(resp.json()["findings"])
    finally:
        engine.dispose()

    assert name == "dashboard_finding_by_id"
    from quirk.dashboard.api.finding_derivation import finding_by_id_and_title

    with get_session(db_path) as db:
        ep_id = db.query(CryptoEndpoint.id).filter(
            CryptoEndpoint.port == PORT).scalar()
        found = []
        for title in (DESIGNATED, DASH_PLAIN):
            ep, finding = finding_by_id_and_title(db, ep_id, title)
            assert ep is not None
            if finding is not None:
                found.append((finding.title, finding.severity))
    # The detail view resolves the title the list view renders. It also
    # resolves the row's own pre-rewrite title (finding_by_id_and_title checks
    # its own findings first, as for a well-known port), so the designated
    # title wins when present and must be absent without designation.
    titles = [t for t, _sev in found]
    if DESIGNATED in titles:
        return found[titles.index(DESIGNATED)]
    assert found, "finding-by-id resolved no HTTP title"
    return found[0]


@pytest.mark.parametrize("designated", [True, False], ids=["with_config", "without_config"])
@pytest.mark.parametrize("surface", list(SURFACES))
def test_surface_designated_port_title(surface, designated, tmp_path, monkeypatch):
    config_path = _console_config(tmp_path, designated)
    monkeypatch.setenv("QUIRK_CONFIG_PATH", config_path)
    db_path = _seed(tmp_path)

    title, severity = _surface(surface, tmp_path, monkeypatch, db_path,
                               config_path, designated)

    expected = DESIGNATED if designated else SURFACES[surface]
    assert title == expected, f"{surface}: {title!r} != {expected!r}"
    # Same severity on every surface (HIGH for both the plaintext and the
    # designated-port variant of an unblocked plaintext service).
    assert severity == "HIGH", f"{surface}: severity {severity!r}"
