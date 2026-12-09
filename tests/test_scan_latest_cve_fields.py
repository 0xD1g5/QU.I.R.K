"""Phase 259 D-09 / HWCVE-04: /api/scan/latest carries the CVE snapshot staleness.

The dashboard Export PDF (/print) renders the Hardware PQC Advisory from
/api/scan/latest alone (one fetch, one data-ready check), so the scan-level
``cve_snapshot_stale`` flag and the catalog's ``cve_last_verified`` date must be
on that response. Both come from the same hw_cve calls quirk/reports/writer.py
uses for the CLI report's staleness caveat.
"""
from __future__ import annotations

import datetime
import uuid
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from quirk.models import Base, CryptoEndpoint
from quirk.scanner import hw_cve


def _client():
    from fastapi.testclient import TestClient

    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db

    engine = create_engine(
        f"sqlite:///file:scan_latest_cve_{uuid.uuid4().hex}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    db = session_factory()
    try:
        scanned_at = datetime.datetime(2026, 12, 9, 12, 0, 0)
        db.add(CryptoEndpoint(
            host="10.0.0.1", port=443, protocol="TLS",
            scanned_at=scanned_at, scan_run_id=scanned_at.isoformat(),
            cert_subject="CN=a.example", scan_error=None,
        ))
        db.commit()
    finally:
        db.close()

    def _override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    return TestClient(app, headers={"X-Quirk-Request": "1"}), engine


def _latest(stale: bool | None = None) -> dict:
    client, engine = _client()
    try:
        if stale is None:
            resp = client.get("/api/scan/latest")
        else:
            with patch.object(hw_cve, "is_cve_table_stale", return_value=stale):
                resp = client.get("/api/scan/latest")
        assert resp.status_code == 200, resp.text
        return resp.json()
    finally:
        client.close()
        engine.dispose()


def test_scan_latest_carries_cve_last_verified_from_the_catalog():
    data = _latest()
    assert "cve_last_verified" in data
    assert data["cve_last_verified"] == hw_cve.CVE_TABLE_META["last_verified"]


def test_scan_latest_cve_snapshot_stale_mirrors_is_cve_table_stale():
    data = _latest()
    assert isinstance(data["cve_snapshot_stale"], bool)
    assert data["cve_snapshot_stale"] is hw_cve.is_cve_table_stale()


def test_scan_latest_cve_snapshot_stale_true_when_catalog_is_stale():
    assert _latest(stale=True)["cve_snapshot_stale"] is True


def test_scan_latest_cve_snapshot_stale_false_when_catalog_is_fresh():
    assert _latest(stale=False)["cve_snapshot_stale"] is False


def test_schema_defaults_are_additive():
    from quirk.dashboard.api.schemas import ScanLatestResponse

    fields = ScanLatestResponse.model_fields
    assert fields["cve_snapshot_stale"].default is False
    assert fields["cve_last_verified"].default is None
