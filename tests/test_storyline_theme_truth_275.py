"""Phase 275 (STORY-04): the drawer's theme matches the persisted themes.

Before 275 the theme join gave up on every title ``canonical_cli_title`` does not
translate, including titles that already ARE the report's title, so the drawer
said "not linked to a remediation theme" while the database held the link.

The population test runs every divergence fixture family through the real
snapshot writer and compares the route's answer with the stored rows, so a new
finding type is covered without editing a list here.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from quirk.dashboard.api.app import create_app
from quirk.dashboard.api.deps import get_db
from quirk.dashboard.api.finding_title_bridge import canonical_cli_title
from quirk.db import init_db
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.intelligence.remediation import REMEDIATION_CONSTITUENCY
from quirk.intelligence.remediation_persist import (
    _select_constituent_findings,
    persist_remediation_snapshot,
)
from quirk.models import CryptoEndpoint, RemediationItem, RemediationItemFingerprint
from tests.fixtures.divergence_rows import FAMILY_ROWS

CFG = SimpleNamespace(scan=SimpleNamespace(tls_designated_ports=[]))
CATCHALL = "high-impact-findings"


@pytest.fixture
def estate(tmp_path, monkeypatch):
    for var in ("QUIRK_CONFIG_PATH", "QUIRK_API_TOKEN", "QUIRK_DB_PATH"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.chdir(tmp_path)
    path = str(tmp_path / "t.db")
    init_db(path)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = _get_db
    yield SimpleNamespace(
        path=path, Session=Session,
        client=TestClient(app, headers={"X-Quirk-Request": "1"}),
    )
    engine.dispose()


def _store(estate, rows, run, *, snapshot=True):
    with estate.Session() as db:
        for r in rows:
            vals = {
                c.name: getattr(r, c.name)
                for c in CryptoEndpoint.__table__.columns
                if c.name != "id" and getattr(r, c.name) is not None
            }
            vals.update(scan_run_id=run, scanned_at=datetime.fromisoformat(run))
            db.add(CryptoEndpoint(**vals))
        db.commit()
        if snapshot:
            eps = db.query(CryptoEndpoint).filter_by(scan_run_id=run).all()
            counters = persist_remediation_snapshot(
                estate.path, run, eps, derive_report_findings(eps, CFG))
            assert "failed" not in counters


def _family(name):
    return list(FAMILY_ROWS[name]())


def _latest(estate, run):
    resp = estate.client.get("/api/scan/latest", params={"scan_id": run})
    assert resp.status_code == 200, resp.text
    return resp.json()["findings"]


def _story(estate, finding, run):
    resp = estate.client.get(
        f"/api/findings/by-key/{finding['finding_key']}/storyline", params={"scan_id": run})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_every_finding_type_shows_the_theme_the_database_holds(estate):
    seen = Counter()
    untranslated_themed = set()
    wrong = []
    start = datetime(2026, 12, 1, 0, 0, 0)
    for i, name in enumerate(sorted(FAMILY_ROWS)):
        run = (start + timedelta(minutes=5 * i)).isoformat()
        rows = _family(name)
        if not rows:
            continue
        _store(estate, rows, run)
        with estate.Session() as db:
            stored = {}
            for r in db.query(RemediationItemFingerprint).filter_by(scan_run_id=run):
                stored.setdefault((r.host, r.port, r.finding_title), set()).add(r.slug)
        for f in _latest(estate, run):
            title = canonical_cli_title(f["title"]) or f["title"]
            # Phase 277 D-06: the snapshot stores the report's own title, which
            # for an alias ("Plaintext Redis listener") differs from its
            # canonical form, so look the row up under either.
            slugs = (stored.get((f["host"], f["port"], title), set())
                     | stored.get((f["host"], f["port"], f["title"]), set()))
            story = _story(estate, f, run)
            type_has_theme = any(
                _select_constituent_findings(kind, titles, [{**f, "title": title}])
                for kind, titles in REMEDIATION_CONSTITUENCY.values())
            expected = ("themed" if slugs
                        else "undeterminable" if type_has_theme else "no_theme")
            seen[expected] += 1
            specific = slugs - {CATCHALL}
            if story["theme_status"] != expected or (
                slugs and story["theme_slug"] not in (specific or slugs)
            ):
                wrong.append((name, f["title"], expected, sorted(slugs),
                              story["theme_status"], story["theme_slug"]))
            if slugs and canonical_cli_title(f["title"]) is None:
                untranslated_themed.add(f["title"])
    assert not wrong, wrong
    # Non-vacuity: both outcomes occur, and the class this phase fixes is present.
    assert seen["themed"] and seen["no_theme"]
    assert "Plaintext Kafka listener detected" in untranslated_themed
    assert len(untranslated_themed) >= 20


def test_fuzz_row_merging_into_a_tls_finding_keeps_the_theme(estate):
    run = "2026-12-02T09:00:00"
    # The downgrade family raises the legacy-TLS theme on this scan's roadmap.
    _store(estate, _family("rest_fuzz_cipher_weak_with_tls_twin")
           + _family("rest_fuzz_downgrade_with_tls_twin"), run)
    hits = [f for f in _latest(estate, run)
            if (canonical_cli_title(f["title"]) or f["title"]) == "Weak TLS cipher suites accepted"]
    assert len(hits) == 1
    story = _story(estate, hits[0], run)
    assert (story["theme_status"], story["theme_slug"]) == ("themed", "legacy-tls-versions")


def test_older_roadmap_without_the_theme_is_undeterminable(estate):
    """A stored roadmap that never raised the theme does not prove there is none."""
    run = "2026-12-05T09:00:00"
    _store(estate, _family("broker"), run)
    with estate.Session() as db:
        db.query(RemediationItemFingerprint).filter_by(scan_run_id=run).delete()
        assert db.query(RemediationItem).filter_by(scan_run_id=run, slug=CATCHALL).delete()
        left = {i.slug for i in db.query(RemediationItem).filter_by(scan_run_id=run)}
        assert left and "plaintext-http-exposure" not in left
        db.commit()
    finding = next(f for f in _latest(estate, run) if f["title"] == "Plaintext Kafka listener detected")
    assert _story(estate, finding, run)["theme_status"] == "undeterminable"


@pytest.mark.parametrize("family", ["broker", "kerberos_rc4", "tls_self_signed"])
def test_no_stored_snapshot_is_undeterminable_never_no_theme(estate, family):
    """The finding's type has a theme, but this scan stored none (legacy scan,
    sensor push, or a failed snapshot write): the drawer may not say it is unmapped."""
    run = "2026-12-03T09:00:00"
    _store(estate, _family(family), run, snapshot=False)
    findings = [f for f in _latest(estate, run) if f["severity"] in ("HIGH", "CRITICAL")
                or f["title"] == "TLS certificate is self-signed"]
    assert findings
    for f in findings:
        story = _story(estate, f, run)
        assert story["theme_slug"] is None
        assert story["theme_status"] == "undeterminable", f["title"]


def test_theme_stored_without_this_finding_is_undeterminable(estate):
    """A scan stored under an older title: the theme is on the roadmap, the link is not."""
    run = "2026-12-04T09:00:00"
    _store(estate, _family("broker"), run)
    with estate.Session() as db:
        assert db.query(RemediationItemFingerprint).filter_by(scan_run_id=run).delete()
        db.commit()
    finding = next(f for f in _latest(estate, run) if f["title"] == "Plaintext Kafka listener detected")
    story = _story(estate, finding, run)
    assert (story["theme_slug"], story["theme_status"]) == (None, "undeterminable")
