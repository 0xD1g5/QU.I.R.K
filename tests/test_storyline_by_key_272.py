"""Phase 272-04 (FIND-15, XSURF-15; D-07/D-08/A-03/A-08): the storyline by key.

``GET /api/findings/by-key/{finding_key}/storyline`` resolves one finding inside
the selected scan's derived list, so findings with no row id (identity,
container) and the service findings open exactly like TLS ones.  Every DB here
is an in-memory shared SQLite; no scan, no network.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from quirk.dashboard.api.app import create_app
from quirk.dashboard.api.deps import get_db
from quirk.dashboard.api.finding_title_bridge import canonical_cli_title
from quirk.dashboard.api.finding_derivation import (
    FINDING_KEY_RE,
    base_finding_key,
)
from quirk.models import Base, CryptoEndpoint, RemediationItemFingerprint
from quirk.ticketing.base import TicketingChannel
from tests.fixtures.divergence_rows import FAMILY_ROWS

ELEVEN_KEYS = {
    "finding_id", "finding_key", "narrative", "quantum_impact",
    "remediation_guidance", "theme_slug", "theme_title", "theme_score_lift",
    "theme_finding_count", "theme_closed_count", "finding_position",
    "theme_status",
}
RUN = "2026-10-15T12:00:00"
KEY = "a" * 64


def _client():
    engine = create_engine(
        f"sqlite:///file:bykey_{uuid.uuid4().hex}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = _get_db
    return TestClient(app, headers={"X-Quirk-Request": "1"}), Session


def _persist(Session, rows, *, run=RUN, segment=None):
    """Copy fixture rows (transient, fixture ids) into the DB as new rows."""
    db = Session()
    try:
        for r in rows:
            vals = {
                c.name: getattr(r, c.name)
                for c in CryptoEndpoint.__table__.columns
                if c.name != "id" and getattr(r, c.name) is not None
            }
            vals["scan_run_id"] = run
            if segment is not None:
                vals["segment"] = segment
            db.add(CryptoEndpoint(**vals))
        db.commit()
    finally:
        db.close()


def _fam(name):
    r = FAMILY_ROWS[name]
    return list(r() if callable(r) else r)


def _by_key(client, key, **params):
    return client.get(f"/api/findings/by-key/{key}/storyline", params=params)


def _latest(client, **params):
    resp = client.get("/api/scan/latest", params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()["findings"]


def _union_client():
    client, Session = _client()
    for name in sorted(FAMILY_ROWS):
        _persist(Session, _fam(name))
    return client, Session


def test_contract_eleven_keys_and_null_id_for_idless():
    client, Session = _client()
    _persist(Session, _fam("kerberos_rc4"))
    _persist(Session, _fam("legacy_max_tls10"))
    findings = _latest(client, scan_id=RUN)
    idless = [f for f in findings if f["id"] is None]
    withid = [f for f in findings if f["id"] is not None]
    assert idless and withid
    for f in idless + withid:
        resp = _by_key(client, f["finding_key"], scan_id=RUN)
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert set(data.keys()) == ELEVEN_KEYS
        assert data["finding_key"] == f["finding_key"]
        assert data["finding_id"] == f["id"]


@pytest.mark.parametrize("family", [
    "kerberos_rc4",            # identity
    "dnssec_none",             # identity
    "saml_weak_encryption",    # identity (id-less)
])
def test_opens_for_identity_findings(family):
    assert family in FAMILY_ROWS
    client, Session = _client()
    _persist(Session, _fam(family))
    findings = _latest(client, scan_id=RUN)
    assert findings
    for f in findings:
        resp = _by_key(client, f["finding_key"], scan_id=RUN)
        assert resp.status_code == 200, (f["title"], resp.text)


def test_opens_for_container_findings():
    client, Session = _client()
    _persist(Session, [CryptoEndpoint(
        host="img:latest", port=0, protocol="CONTAINER", cipher_suite="openssl",
        tls_version="1.0.2k", scanned_at=datetime(2026, 10, 15, 12, 0, 0))])
    findings = [f for f in _latest(client, scan_id=RUN) if f["protocol"] == "CONTAINER"]
    assert findings and all(f["id"] is None for f in findings)
    for f in findings:
        resp = _by_key(client, f["finding_key"], scan_id=RUN)
        assert resp.status_code == 200
        assert resp.json()["finding_id"] is None


def _service_rows():
    now = datetime(2026, 10, 15, 12, 0, 0)
    import json
    return [
        CryptoEndpoint(host="10.272.1.1", port=465, protocol="SMTPS",
                       tls_version="TLSv1.2", cipher_suite="TLS_RSA_WITH_AES_128_CBC_SHA",
                       scanned_at=now),
        CryptoEndpoint(host="10.272.1.2", port=9092, protocol="KAFKA-PLAIN",
                       scanned_at=now),
        CryptoEndpoint(host="10.272.1.3", port=0, protocol="CODE_SIGNING",
                       cert_subject="CN=Signer", cert_not_after=datetime(2020, 1, 1),
                       codesign_scan_json=json.dumps({"reasons": ["expired"]}),
                       scanned_at=now),
        CryptoEndpoint(host="10.272.1.4", port=0, protocol="BEARER_TOKEN",
                       cert_pubkey_alg="none", service_detail="bearer",
                       scanned_at=now),
    ]


def test_opens_for_email_broker_codesigning_bearer_findings():
    client, Session = _client()
    _persist(Session, _service_rows())
    findings = _latest(client, scan_id=RUN)
    hosts = {f["host"] for f in findings}
    assert {"10.272.1.1", "10.272.1.2", "10.272.1.3", "10.272.1.4"} <= hosts
    for f in findings:
        resp = _by_key(client, f["finding_key"], scan_id=RUN)
        assert resp.status_code == 200, (f["title"], resp.text)
        assert resp.json()["finding_key"] == f["finding_key"]


def test_collided_suffix_keys_resolve_to_different_findings():
    client, Session = _client()
    _persist(Session, _fam("expired_two_dates_one_address"))
    findings = _latest(client, scan_id=RUN)
    keys = [f["finding_key"] for f in findings]
    suffixed = [k for k in keys if k.endswith("-2")]
    assert len(suffixed) == 1
    bare = suffixed[0][:-2]
    assert bare in keys
    r1 = _by_key(client, bare, scan_id=RUN)
    r2 = _by_key(client, suffixed[0], scan_id=RUN)
    assert r1.status_code == r2.status_code == 200
    assert r1.json()["finding_key"] == bare
    assert r2.json()["finding_key"] == suffixed[0]
    # WR-05 (272 review): the two keys resolve to two different findings, each
    # the list item carrying that key (the echoed key alone proves nothing).
    by_key = {f["finding_key"]: f for f in findings}
    assert by_key[bare]["id"] is not None
    assert by_key[suffixed[0]]["id"] is not None
    assert r1.json()["finding_id"] == by_key[bare]["id"]
    assert r2.json()["finding_id"] == by_key[suffixed[0]]["id"]
    assert r1.json()["finding_id"] != r2.json()["finding_id"]


def test_unknown_well_formed_key_is_404():
    client, Session = _client()
    _persist(Session, _fam("legacy_max_tls10"))
    resp = _by_key(client, KEY, scan_id=RUN)
    assert resp.status_code == 404
    assert resp.json()["detail"] == "Finding not found"


@pytest.mark.parametrize("bad", [
    "SECRETMARK<script>",
    "A" * 64,                       # upper case
    "a" * 64 + "junkSECRETMARK",
    "a" * 63,
    "a" * 64 + "-0",
    "a" * 64 + "-01",
    "SECRETMARK",
])
def test_malformed_key_is_422_and_never_echoed(bad):
    client, Session = _client()
    _persist(Session, _fam("legacy_max_tls10"))
    resp = _by_key(client, bad, scan_id=RUN)
    assert resp.status_code == 422
    assert resp.json() == {"detail": "Invalid finding key"}
    assert "SECRETMARK" not in resp.text
    assert bad not in resp.text


def test_malformed_key_does_not_touch_the_db():
    client, _Session = _client()
    resp = _by_key(client, "x'; DROP TABLE crypto_endpoints;--")
    assert resp.status_code == 422
    assert "DROP" not in resp.text


def test_bad_and_unknown_scan_use_the_resolver_errors():
    client, Session = _client()
    _persist(Session, _fam("legacy_max_tls10"))
    bad = _by_key(client, KEY, scan_id="not-a-date")
    assert bad.status_code == 400
    unknown = _by_key(client, KEY, scan_id="2001-01-01T00:00:00")
    assert unknown.status_code == 404
    assert unknown.json()["detail"] != "Finding not found"


def test_segment_filter_and_unfiltered_lift():
    client, Session = _client()
    _persist(Session, _fam("legacy_max_tls10"), segment="corp")
    _persist(Session, _fam("kerberos_rc4"), segment="dmz")
    corp = [f for f in _latest(client, scan_id=RUN, segment="corp")]
    assert corp
    # WR-04 (272 review): seed a theme row for a bridged corp finding, so the
    # theme join finds a slug and the lift really runs.
    f = next(x for x in corp if canonical_cli_title(x["title"]) is not None)
    db = Session()
    db.add(RemediationItemFingerprint(
        slug="high-impact-findings", scan_run_id=RUN,
        finding_fingerprint=TicketingChannel.compute_fingerprint({
            "host": f["host"], "port": f["port"],
            "title": canonical_cli_title(f["title"]),
        }),
        host=f["host"], port=f["port"],
        finding_title=canonical_cli_title(f["title"]), state="open"))
    db.commit()
    total_rows = db.query(CryptoEndpoint).filter(
        CryptoEndpoint.scan_run_id == RUN).count()
    corp_rows = db.query(CryptoEndpoint).filter(
        CryptoEndpoint.scan_run_id == RUN, CryptoEndpoint.segment == "corp").count()
    db.close()
    assert total_rows > corp_rows > 0
    ok = _by_key(client, f["finding_key"], scan_id=RUN, segment="corp")
    assert ok.status_code == 200
    assert ok.json()["finding_key"] == f["finding_key"]
    nosuch = _by_key(client, f["finding_key"], scan_id=RUN, segment="nosuch")
    assert nosuch.status_code == 404
    assert nosuch.json()["detail"] != "Finding not found"  # DASHBOARD-006
    # the lift comes from the UNFILTERED endpoints (A-08)
    seen = {}
    import quirk.dashboard.api.routes.storyline as mod
    real = mod.lift_context_for_endpoints

    def spy(db, eps, run):
        seen.setdefault("n", []).append(len(eps))
        return real(db, eps, run)

    with patch.object(mod, "lift_context_for_endpoints", spy):
        filtered = _by_key(client, f["finding_key"], scan_id=RUN, segment="corp")
        unfiltered = _by_key(client, f["finding_key"], scan_id=RUN)
    assert filtered.status_code == unfiltered.status_code == 200
    assert filtered.json()["theme_status"] == "themed"
    # one lift per request, each over every row in the scan (corp + dmz)
    assert seen.get("n") == [total_rows, total_rows], (seen, total_rows, corp_rows)


def test_parity_with_legacy_route_for_id_bearing_findings():
    client, Session = _client()
    _persist(Session, _fam("legacy_max_tls10") + _fam("expired_two_dates_one_address"))
    compared = 0
    for f in _latest(client, scan_id=RUN):
        if f["id"] is None:
            continue
        legacy = client.get(
            f"/api/findings/{f['id']}/storyline",
            params={"title": f["title"], "scan_id": RUN},
        )
        if legacy.status_code != 200:
            continue
        new = _by_key(client, f["finding_key"], scan_id=RUN)
        assert new.status_code == 200
        a, b = legacy.json(), new.json()
        assert set(a) == set(b) == ELEVEN_KEYS
        for k in ELEVEN_KEYS - {"finding_key"}:
            assert a[k] == b[k], (f["title"], k)
        assert FINDING_KEY_RE.fullmatch(a["finding_key"])
        assert "-" not in a["finding_key"]
        compared += 1
    assert compared >= 2


def test_theme_join_uses_compute_fingerprint_not_finding_key():
    client, Session = _client()
    cli_title = "TLS certificate uses undersized RSA key"
    _persist(Session, [CryptoEndpoint(
        host="10.0.0.1", port=443, protocol="TLS", cert_pubkey_alg="RSA",
        cert_pubkey_size=1024, scanned_at=datetime(2026, 10, 15, 12, 0, 0))])
    fp = TicketingChannel.compute_fingerprint(
        {"host": "10.0.0.1", "port": 443, "title": cli_title})
    db = Session()
    db.add(RemediationItemFingerprint(
        slug="high-impact-findings", scan_run_id=RUN, finding_fingerprint=fp,
        host="10.0.0.1", port=443, finding_title=cli_title, state="open"))
    db.commit()
    db.close()
    f = next(x for x in _latest(client, scan_id=RUN) if x["title"] == cli_title)
    assert f["finding_key"] == base_finding_key("10.0.0.1", 443, cli_title, None)
    data = _by_key(client, f["finding_key"], scan_id=RUN).json()
    assert data["theme_slug"] == "high-impact-findings"
    assert data["theme_status"] == "themed"
    assert data["theme_finding_count"] == 1


def test_internal_error_is_fixed_500_without_leak(caplog):
    client, Session = _client()
    _persist(Session, _fam("legacy_max_tls10"))
    tc = TestClient(client.app, headers={"X-Quirk-Request": "1"},
                    raise_server_exceptions=False)
    with patch(
        "quirk.dashboard.api.routes.storyline.derive_dashboard_finding_items",
        side_effect=RuntimeError("/Users/someone/secret/path.db exploded"),
    ):
        resp = _by_key(tc, KEY, scan_id=RUN)
    assert resp.status_code == 500
    assert resp.json() == {"detail": "Storyline lookup failed"}
    assert "/Users" not in resp.text
    for rec in caplog.records:
        msg = rec.getMessage()
        assert KEY not in msg and RUN not in msg


def test_auth_rejects_unauthenticated(monkeypatch):
    monkeypatch.setenv("QUIRK_API_TOKEN", "test-token")
    client, _Session = _client()
    tc = TestClient(client.app, raise_server_exceptions=False)
    resp = tc.get(f"/api/findings/by-key/{KEY}/storyline")
    assert resp.status_code == 401


def test_by_key_path_is_not_parsed_as_the_legacy_int_route():
    client, Session = _client()
    _persist(Session, _fam("legacy_max_tls10"))
    resp = _by_key(client, KEY, scan_id=RUN)
    # a legacy-route parse would be a 422 int_parsing error on 'by-key'
    assert resp.status_code == 404
    assert resp.json()["detail"] == "Finding not found"


def test_every_key_in_the_union_scan_opens():
    client, _Session = _union_client()
    findings = _latest(client, scan_id=RUN)
    assert len(findings) > 100
    for f in findings:
        resp = _by_key(client, f["finding_key"], scan_id=RUN)
        assert resp.status_code == 200, (f["title"], f["finding_key"])
        assert resp.json()["finding_key"] == f["finding_key"]
