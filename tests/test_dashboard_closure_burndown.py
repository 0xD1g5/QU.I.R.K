"""Phase 181 Plan 04 (SURF-03): closure state and burndown surfaced on the
dashboard's existing roadmap surface, behind the existing advisory-only
`_derive_*` firewall (`quirk/dashboard/api/routes/scan.py`).

Covers:
- `_derive_roadmap()` join-by-slug behavior, including the no-db backward
  compatibility path and lookup-failure degradation.
- `_derive_closure_burndown()` honest-absence and firewall behavior.
- The `/api/scan/latest` route: 200 (never 500) on a closure-lookup failure,
  and no `total`/`percent` key anywhere in the serialized burndown payload.

Phase 258 CAL-05 D-10: with fingerprints present, the burndown reads the
persisted `scan_closure_state` row. A scan-level refusal there yields no
buckets and the refusal sentence from `closure_disclosure` (the same builder
the reports use); a missing row yields "Closure state was not recorded for
this scan."; only a row with a NULL reason_key (closure ran comparably) yields
the bucket table. Fixtures that expect buckets therefore seed a NULL-reason
row (`_closure_ran`). Mutation M4 (ignore the stored refusal) turns the
refusal tests red.
"""
from __future__ import annotations

import datetime
import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from quirk.dashboard.api.routes.scan import _derive_closure_burndown, _derive_roadmap
from quirk.models import (
    Base,
    CryptoEndpoint,
    RemediationItem,
    RemediationItemFingerprint,
    ScanClosureState,
)


def _closure_ran(db, scan_run_id: str, reason_key=None) -> None:
    """258 D-10: the closure-state row run_scan writes when closure runs."""
    db.add(ScanClosureState(
        scan_run_id=scan_run_id,
        reason_key=reason_key,
        computed_at=datetime.datetime(2026, 12, 1, 0, 0, 0),
    ))


def _make_session():
    db_name = f"test_closure_burndown_{uuid.uuid4().hex}"
    engine = create_engine(
        f"sqlite:///file:{db_name}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    return engine, TestingSession


# ---------------------------------------------------------------------------
# _derive_roadmap — join-by-slug behavior
# ---------------------------------------------------------------------------


def _fake_roadmap_items(titles_and_phases):
    return {
        "items": [
            {"phase": phase, "title": title, "why": "because", "timeframe": None}
            for title, phase in titles_and_phases
        ]
    }


def test_derive_roadmap_no_db_backward_compat(monkeypatch):
    """No db/scan_run_id supplied — every node's closure_state/slug stay None,
    matching pre-Phase-181 behavior exactly (every existing 2-arg call site)."""
    monkeypatch.setattr(
        "quirk.intelligence.roadmap.build_phased_roadmap",
        lambda evidence, scoring: _fake_roadmap_items(
            [("Remove plaintext HTTP exposure", "NOW")]
        ),
    )
    result = _derive_roadmap({}, {})
    assert len(result.nodes) == 1
    assert result.nodes[0].closure_state is None


def test_derive_roadmap_joins_known_title_to_persisted_state(monkeypatch):
    """A node whose raw title maps through slug_for_title() to a persisted
    RemediationItem row carries that row's state."""
    monkeypatch.setattr(
        "quirk.intelligence.roadmap.build_phased_roadmap",
        lambda evidence, scoring: _fake_roadmap_items(
            [("Remove plaintext HTTP exposure", "NOW")]
        ),
    )
    engine, TestingSession = _make_session()
    db = TestingSession()
    try:
        db.add(RemediationItem(
            slug="plaintext-http-exposure",
            scan_run_id="scan-1",
            title="Remove plaintext HTTP exposure",
            phase="NOW",
            state="closed",
        ))
        db.commit()

        result = _derive_roadmap({}, {}, db=db, scan_run_id="scan-1")
        assert len(result.nodes) == 1
        assert result.nodes[0].slug == "plaintext-http-exposure"
        assert result.nodes[0].closure_state == "closed"
    finally:
        db.close()
        engine.dispose()


def test_derive_roadmap_unmapped_title_stays_none(monkeypatch):
    """A node whose title has no slug carries closure_state=None and slug=None,
    even with a db and scan_run_id supplied."""
    monkeypatch.setattr(
        "quirk.intelligence.roadmap.build_phased_roadmap",
        lambda evidence, scoring: _fake_roadmap_items(
            [("Some brand-new title never mapped", "NOW")]
        ),
    )
    engine, TestingSession = _make_session()
    db = TestingSession()
    try:
        result = _derive_roadmap({}, {}, db=db, scan_run_id="scan-1")
        assert len(result.nodes) == 1
        assert result.nodes[0].slug is None
        assert result.nodes[0].closure_state is None
    finally:
        db.close()
        engine.dispose()


def test_derive_roadmap_node_id_never_used_as_lookup_key(monkeypatch):
    """The generated display node_id (phase-prefixed, truncated) must never be
    used as the closure-state lookup key — only slug_for_title() output is."""
    monkeypatch.setattr(
        "quirk.intelligence.roadmap.build_phased_roadmap",
        lambda evidence, scoring: _fake_roadmap_items(
            [("Remove plaintext HTTP exposure", "NOW")]
        ),
    )
    engine, TestingSession = _make_session()
    db = TestingSession()
    try:
        # Seed a row keyed by the NODE_ID string rather than the real slug —
        # if the lookup ever used node_id, this would (wrongly) match.
        db.add(RemediationItem(
            slug="now-remove-plaintext-http-e",  # node_id-shaped, NOT the real slug
            scan_run_id="scan-1",
            title="Remove plaintext HTTP exposure",
            phase="NOW",
            state="closed",
        ))
        db.commit()

        result = _derive_roadmap({}, {}, db=db, scan_run_id="scan-1")
        # Real slug has no persisted row under it, so closure_state stays None.
        assert result.nodes[0].slug == "plaintext-http-exposure"
        assert result.nodes[0].closure_state is None
    finally:
        db.close()
        engine.dispose()


def test_derive_roadmap_lookup_failure_degrades_to_no_closure_state(monkeypatch):
    """Any exception inside the closure lookup leaves closure_state as None and
    never propagates past _derive_roadmap — the roadmap itself still renders."""
    monkeypatch.setattr(
        "quirk.intelligence.roadmap.build_phased_roadmap",
        lambda evidence, scoring: _fake_roadmap_items(
            [("Remove plaintext HTTP exposure", "NOW")]
        ),
    )

    class _ExplodingSession:
        def query(self, *args, **kwargs):
            raise RuntimeError("simulated DB failure")

    result = _derive_roadmap({}, {}, db=_ExplodingSession(), scan_run_id="scan-1")
    assert len(result.nodes) == 1
    assert result.nodes[0].closure_state is None
    assert result.nodes[0].slug == "plaintext-http-exposure"


# ---------------------------------------------------------------------------
# _derive_closure_burndown — honest absence + firewall
# ---------------------------------------------------------------------------


def test_derive_closure_burndown_no_scan_run_id_returns_unavailable():
    engine, TestingSession = _make_session()
    db = TestingSession()
    try:
        result = _derive_closure_burndown(db, None)
        assert result is not None
        assert result.buckets == []
        assert result.unavailable_reason
    finally:
        db.close()
        engine.dispose()


def test_derive_closure_burndown_zero_fingerprint_rows_returns_unavailable():
    """compute_burndown() always returns all three buckets even with zero rows
    (D-35) — the explicit row-existence check is what prevents a zero-filled
    table being shown as a measured clean result."""
    engine, TestingSession = _make_session()
    db = TestingSession()
    try:
        result = _derive_closure_burndown(db, "scan-empty")
        assert result is not None
        assert result.buckets == []
        assert result.unavailable_reason
        assert "not" in result.unavailable_reason.lower() or "no" in result.unavailable_reason.lower()
    finally:
        db.close()
        engine.dispose()


def test_derive_closure_burndown_with_fingerprints_returns_unmapped_bucket():
    """Fingerprint rows exist, but no matching CryptoEndpoint (or unmapped
    algorithms) resolves to unmapped — and unmapped must be present, not
    filtered out."""
    engine, TestingSession = _make_session()
    db = TestingSession()
    try:
        db.add(RemediationItemFingerprint(
            scan_run_id="scan-2",
            slug="plaintext-http-exposure",
            finding_fingerprint="abc123",
            host="10.0.0.1",
            port=80,
            state="open",
        ))
        _closure_ran(db, "scan-2")
        db.commit()

        result = _derive_closure_burndown(db, "scan-2")
        assert result is not None
        assert result.unavailable_reason is None
        bucket_names = {b.bucket for b in result.buckets}
        assert "unmapped" in bucket_names
        assert "key_establishment" in bucket_names
        assert "digital_signature" in bucket_names

        unmapped = next(b for b in result.buckets if b.bucket == "unmapped")
        assert unmapped.fingerprints == 1
        assert unmapped.open == 1
    finally:
        db.close()
        engine.dispose()


def test_derive_closure_burndown_raise_injection_returns_none(monkeypatch):
    """A raise inside compute_burndown logs and returns None — never raises,
    proving the advisory firewall on the aggregation path."""
    engine, TestingSession = _make_session()
    db = TestingSession()
    try:
        db.add(RemediationItemFingerprint(
            scan_run_id="scan-3",
            slug="plaintext-http-exposure",
            finding_fingerprint="def456",
            host="10.0.0.1",
            port=80,
            state="open",
        ))
        _closure_ran(db, "scan-3")
        db.commit()

        def _boom(session, *, scan_run_id):
            raise RuntimeError("simulated burndown aggregation failure")

        monkeypatch.setattr("quirk.intelligence.burndown.compute_burndown", _boom)

        result = _derive_closure_burndown(db, "scan-3")
        assert result is None
    finally:
        db.close()
        engine.dispose()


# ---------------------------------------------------------------------------
# Route-level: firewall proven end-to-end, and no total/percent key
# ---------------------------------------------------------------------------


def _client_and_session():
    from fastapi.testclient import TestClient

    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db

    engine, TestingSession = _make_session()

    def _override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app, headers={"X-Quirk-Request": "1"})
    return client, TestingSession, engine


def _seed_scan(TestingSession, scan_run_id: str, scanned_at: datetime.datetime, with_fingerprint: bool = True):
    db = TestingSession()
    try:
        db.add(CryptoEndpoint(
            host="10.0.0.1",
            port=443,
            protocol="TLS",
            scanned_at=scanned_at,
            scan_run_id=scan_run_id,
        ))
        if with_fingerprint:
            db.add(RemediationItemFingerprint(
                scan_run_id=scan_run_id,
                slug="plaintext-http-exposure",
                finding_fingerprint="ghi789",
                host="10.0.0.1",
                port=443,
                state="open",
            ))
            _closure_ran(db, scan_run_id)
        db.commit()
    finally:
        db.close()


def test_scan_latest_returns_200_with_burndown_on_closure_failure(monkeypatch):
    """Raise-injection at the route level: compute_burndown blows up, and the
    endpoint still returns 200 (never 500) with burndown null."""
    client, TestingSession, engine = _client_and_session()
    try:
        scanned_at = datetime.datetime(2026, 9, 1, 12, 0, 0)
        scan_run_id = scanned_at.isoformat()
        _seed_scan(TestingSession, scan_run_id, scanned_at)

        def _boom(session, *, scan_run_id):
            raise RuntimeError("simulated burndown aggregation failure")

        monkeypatch.setattr("quirk.intelligence.burndown.compute_burndown", _boom)

        resp = client.get("/api/scan/latest")
        assert resp.status_code == 200
        data = resp.json()
        assert data["burndown"] is None
    finally:
        client.close()
        engine.dispose()


def test_scan_latest_burndown_has_no_total_or_percent_key():
    client, TestingSession, engine = _client_and_session()
    try:
        scanned_at = datetime.datetime(2026, 9, 1, 13, 0, 0)
        scan_run_id = scanned_at.isoformat()
        _seed_scan(TestingSession, scan_run_id, scanned_at)

        resp = client.get("/api/scan/latest")
        assert resp.status_code == 200
        data = resp.json()
        assert data["burndown"] is not None
        assert "total" not in data["burndown"]
        assert "percent" not in data["burndown"]
        for bucket in data["burndown"]["buckets"]:
            assert "total" not in bucket
            assert "percent" not in bucket
            assert "severity" not in bucket
            assert "host" not in bucket
            assert "port" not in bucket
    finally:
        client.close()
        engine.dispose()


def test_scan_latest_no_fingerprint_rows_yields_unavailable_reason_not_zero_table():
    client, TestingSession, engine = _client_and_session()
    try:
        scanned_at = datetime.datetime(2026, 9, 1, 14, 0, 0)
        scan_run_id = scanned_at.isoformat()
        _seed_scan(TestingSession, scan_run_id, scanned_at, with_fingerprint=False)

        resp = client.get("/api/scan/latest")
        assert resp.status_code == 200
        data = resp.json()
        assert data["burndown"]["buckets"] == []
        assert data["burndown"]["unavailable_reason"]
    finally:
        client.close()
        engine.dispose()


def test_scan_latest_roadmap_nodes_carry_closure_state_field():
    """RoadmapNode entries in the live route response include the new
    closure_state/slug keys (even if None), proving the schema round-trips."""
    client, TestingSession, engine = _client_and_session()
    try:
        scanned_at = datetime.datetime(2026, 9, 1, 15, 0, 0)
        scan_run_id = scanned_at.isoformat()
        _seed_scan(TestingSession, scan_run_id, scanned_at, with_fingerprint=False)

        resp = client.get("/api/scan/latest")
        assert resp.status_code == 200
        data = resp.json()
        assert "roadmap" in data
        for node in data["roadmap"]["nodes"]:
            assert "closure_state" in node
            assert "slug" in node
    finally:
        client.close()
        engine.dispose()


# ---------------------------------------------------------------------------
# Phase 258 CAL-05 D-10: the stored closure outcome decides the payload
# ---------------------------------------------------------------------------


def _seed_fingerprint(db, scan_run_id: str) -> None:
    db.add(RemediationItemFingerprint(
        scan_run_id=scan_run_id,
        slug="plaintext-http-exposure",
        finding_fingerprint=f"fp-{scan_run_id}",
        host="10.0.0.1",
        port=80,
        state="open",
    ))


def test_stored_scan_level_refusal_yields_refusal_not_a_table():
    engine, TestingSession = _make_session()
    db = TestingSession()
    try:
        _seed_fingerprint(db, "scan-r")
        _closure_ran(db, "scan-r", "refused_scope_mismatch")
        db.commit()
        result = _derive_closure_burndown(db, "scan-r")
        assert result is not None
        assert result.buckets == []
        assert result.unavailable_reason == (
            "Closure not computed: scan scope differs from the prior scan."
        )
        assert result.refusal_reason_key == "refused_scope_mismatch"
    finally:
        db.close()
        engine.dispose()


def test_refusal_sentence_is_the_shared_builder_for_every_scan_level_key():
    from quirk.intelligence.closure_disclosure import (
        _SCAN_LEVEL_REFUSAL_KEYS,
        closure_refusal_from_counters,
    )

    engine, TestingSession = _make_session()
    db = TestingSession()
    try:
        for i, key in enumerate(_SCAN_LEVEL_REFUSAL_KEYS):
            sid = f"scan-k{i}"
            _seed_fingerprint(db, sid)
            _closure_ran(db, sid, key)
        db.commit()
        for i, key in enumerate(_SCAN_LEVEL_REFUSAL_KEYS):
            result = _derive_closure_burndown(db, f"scan-k{i}")
            assert result.buckets == []
            assert result.unavailable_reason == closure_refusal_from_counters({key: 1})["statement"]
            assert result.refusal_reason_key == key
    finally:
        db.close()
        engine.dispose()


def test_fingerprints_without_a_stored_row_read_not_recorded():
    engine, TestingSession = _make_session()
    db = TestingSession()
    try:
        _seed_fingerprint(db, "scan-n")
        db.commit()
        result = _derive_closure_burndown(db, "scan-n")
        assert result is not None
        assert result.buckets == []
        assert result.unavailable_reason == "Closure state was not recorded for this scan."
        assert result.refusal_reason_key is None
    finally:
        db.close()
        engine.dispose()


def test_null_reason_row_yields_the_bucket_table():
    engine, TestingSession = _make_session()
    db = TestingSession()
    try:
        _seed_fingerprint(db, "scan-ok")
        _closure_ran(db, "scan-ok", None)
        db.commit()
        result = _derive_closure_burndown(db, "scan-ok")
        assert result.unavailable_reason is None
        assert result.refusal_reason_key is None
        assert {b.bucket for b in result.buckets} >= {"unmapped", "key_establishment"}
    finally:
        db.close()
        engine.dispose()


def test_non_scan_level_reason_key_is_never_a_table():
    engine, TestingSession = _make_session()
    db = TestingSession()
    try:
        _seed_fingerprint(db, "scan-x")
        _closure_ran(db, "scan-x", "refused_missing_snapshot")
        db.commit()
        result = _derive_closure_burndown(db, "scan-x")
        assert result.buckets == []
        assert result.unavailable_reason == "Closure state was not computed for this scan."
        assert result.refusal_reason_key is None
    finally:
        db.close()
        engine.dispose()


def test_zero_fingerprints_with_a_refusal_row_read_the_refusal():
    """267-02 D-15: the stored refusal is read before the fingerprint count.

    A scan stored as refused_scope_mismatch with no remediation fingerprints
    showed the generic "not computed" sentence on the dashboard while the CLI
    report printed the refusal (258 UAT re-run). Both now give the refusal.
    """
    engine, TestingSession = _make_session()
    db = TestingSession()
    try:
        for sid, key, sentence in (
            ("scan-z", "refused_no_prior",
             "Closure not computed: no comparable prior scan exists."),
            ("scan-s", "refused_scope_mismatch",
             "Closure not computed: scan scope differs from the prior scan."),
        ):
            _closure_ran(db, sid, key)
            db.commit()
            result = _derive_closure_burndown(db, sid)
            assert result.buckets == []
            assert result.unavailable_reason == sentence
            assert result.refusal_reason_key == key
    finally:
        db.close()
        engine.dispose()


def test_zero_fingerprints_without_a_refusal_keep_not_computed():
    """267-02 D-15: only a stored scan-level refusal moves ahead of the count.

    No row, a NULL reason (closure ran comparably, nothing to close) or a
    non-scan-level key with zero fingerprints keep the generic sentence.
    """
    engine, TestingSession = _make_session()
    db = TestingSession()
    try:
        _closure_ran(db, "scan-null", None)
        _closure_ran(db, "scan-x0", "refused_missing_snapshot")
        db.commit()
        for sid in ("scan-none", "scan-null", "scan-x0"):
            result = _derive_closure_burndown(db, sid)
            assert result.buckets == []
            assert result.unavailable_reason == "Closure state was not computed for this scan."
            assert result.refusal_reason_key is None
    finally:
        db.close()
        engine.dispose()


def test_scan_latest_route_zero_fingerprints_carries_the_stored_refusal():
    """267-02 D-15: the route gives the CLI's sentence for the 258 UAT shape."""
    client, TestingSession, engine = _client_and_session()
    try:
        scanned_at = datetime.datetime(2026, 9, 1, 16, 0, 0)
        scan_run_id = scanned_at.isoformat()
        _seed_scan(TestingSession, scan_run_id, scanned_at, with_fingerprint=False)
        db = TestingSession()
        _closure_ran(db, scan_run_id, "refused_scope_mismatch")
        db.commit()
        db.close()

        burndown = client.get("/api/scan/latest").json()["burndown"]
        assert burndown["buckets"] == []
        assert burndown["unavailable_reason"] == (
            "Closure not computed: scan scope differs from the prior scan."
        )
        assert burndown["refusal_reason_key"] == "refused_scope_mismatch"
    finally:
        client.close()
        engine.dispose()


def test_scan_latest_route_carries_the_stored_refusal():
    client, TestingSession, engine = _client_and_session()
    try:
        scanned_at = datetime.datetime(2026, 9, 1, 16, 0, 0)
        scan_run_id = scanned_at.isoformat()
        _seed_scan(TestingSession, scan_run_id, scanned_at, with_fingerprint=False)
        db = TestingSession()
        _seed_fingerprint(db, scan_run_id)
        _closure_ran(db, scan_run_id, "refused_no_prior")
        db.commit()
        db.close()

        burndown = client.get("/api/scan/latest").json()["burndown"]
        assert burndown["buckets"] == []
        assert burndown["unavailable_reason"] == (
            "Closure not computed: no comparable prior scan exists."
        )
        assert burndown["refusal_reason_key"] == "refused_no_prior"
    finally:
        client.close()
        engine.dispose()


# ---------------------------------------------------------------------------
# 258-07 post-plan fix: the route keys closure on the real scan_run_id
# ---------------------------------------------------------------------------
#
# run_scan writes RemediationItem, RemediationItemFingerprint and
# ScanClosureState under the run's scan_run_id (started_utc, tz-aware ISO).
# /api/scan/latest with no scan_id anchors on MAX(scanned_at), a different
# instant. Every route fixture above sets scan_run_id = scanned_at.isoformat(),
# which made the two keys equal and hid the route joining on the wrong one.
# These fixtures keep them apart the way a real scan does.

_REAL_RUN_ID = "2026-09-02T09:58:03.412907+00:00"
_REAL_SCANNED_AT = datetime.datetime(2026, 9, 2, 10, 4, 17, 250000)


def _seed_realistic_scan(TestingSession, reason_key) -> None:
    assert _REAL_RUN_ID != _REAL_SCANNED_AT.isoformat()
    db = TestingSession()
    try:
        db.add(CryptoEndpoint(
            host="10.0.0.1", port=443, protocol="TLS",
            scanned_at=_REAL_SCANNED_AT, scan_run_id=_REAL_RUN_ID,
        ))
        db.add(RemediationItem(
            slug="plaintext-http-exposure", scan_run_id=_REAL_RUN_ID,
            title="Remove plaintext HTTP exposure", phase="NOW", state="closed",
        ))
        _seed_fingerprint(db, _REAL_RUN_ID)
        _closure_ran(db, _REAL_RUN_ID, reason_key)
        db.commit()
    finally:
        db.close()


def test_scan_latest_without_scan_id_shows_stored_refusal_for_real_run_id():
    client, TestingSession, engine = _client_and_session()
    try:
        _seed_realistic_scan(TestingSession, "refused_no_prior")
        data = client.get("/api/scan/latest").json()
        assert data["meta"]["scan_id"] == _REAL_SCANNED_AT.isoformat()
        burndown = data["burndown"]
        assert burndown["buckets"] == []
        assert burndown["refusal_reason_key"] == "refused_no_prior"
        assert burndown["unavailable_reason"] == (
            "Closure not computed: no comparable prior scan exists."
        )
    finally:
        client.close()
        engine.dispose()


def test_scan_latest_without_scan_id_shows_burndown_for_null_reason_row():
    client, TestingSession, engine = _client_and_session()
    try:
        _seed_realistic_scan(TestingSession, None)
        burndown = client.get("/api/scan/latest").json()["burndown"]
        assert burndown["unavailable_reason"] is None
        assert burndown["refusal_reason_key"] is None
        assert {b["bucket"] for b in burndown["buckets"]} >= {"unmapped"}
    finally:
        client.close()
        engine.dispose()


def test_scan_latest_without_scan_id_roadmap_node_carries_real_run_state(monkeypatch):
    monkeypatch.setattr(
        "quirk.intelligence.roadmap.build_phased_roadmap",
        lambda evidence, scoring: _fake_roadmap_items(
            [("Remove plaintext HTTP exposure", "NOW")]
        ),
    )
    client, TestingSession, engine = _client_and_session()
    try:
        _seed_realistic_scan(TestingSession, None)
        nodes = client.get("/api/scan/latest").json()["roadmap"]["nodes"]
        node = next(n for n in nodes if n["slug"] == "plaintext-http-exposure")
        assert node["closure_state"] == "closed"
    finally:
        client.close()
        engine.dispose()
