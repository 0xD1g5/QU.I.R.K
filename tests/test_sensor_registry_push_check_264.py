"""Phase 264: the sensor registry reports which sensors have not yet sent a
verified push (the Sensors page "Push check" column)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from quirk.dashboard.api.app import create_app
from quirk.dashboard.api.deps import get_db
from tests.conftest import make_isolated_memory_engine


def _client(monkeypatch):
    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)
    engine = make_isolated_memory_engine()
    factory = sessionmaker(engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app), factory


def _add(factory, sensor_id: str, v2_push_at) -> None:
    from quirk.models import Sensor

    db = factory()
    try:
        db.add(Sensor(
            sensor_id=sensor_id,
            segment="seg-a",
            enrolled_at=datetime.now(timezone.utc).replace(tzinfo=None),
            expected_cadence_minutes=1440,
            v2_push_at=v2_push_at,
        ))
        db.commit()
    finally:
        db.close()


def test_registry_reports_legacy_input_accepted(monkeypatch):
    client, factory = _client(monkeypatch)
    pending, verified = str(uuid.uuid4()), str(uuid.uuid4())
    _add(factory, pending, None)
    _add(factory, verified, datetime.now(timezone.utc).replace(tzinfo=None))

    resp = client.get("/api/sensor/registry")

    assert resp.status_code == 200, resp.text
    rows = {r["sensor_id"]: r for r in resp.json()["sensors"]}
    assert rows[pending]["legacy_input_accepted"] is True
    assert rows[verified]["legacy_input_accepted"] is False
