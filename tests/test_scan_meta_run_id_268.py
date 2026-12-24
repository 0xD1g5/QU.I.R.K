"""Phase 268-01 (D-01 / D-02 / D-04 / A-02): ScanMeta.scan_run_id.

`meta.scan_id` is MAX(endpoint.scanned_at) (naive local time), which is NOT a
scan_run_id (tz-aware run start). Feeding it back as ?scan_id= therefore
404s; `meta.scan_run_id` is the key that round-trips.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from tests.test_dashboard_scan_history import (
    _make_client_and_session,
    _seed_session,
)

RUN = "2026-11-10T10:00:00.123456+00:00"
RUN2 = "2026-11-10T11:00:00.654321+00:00"
T_START = datetime(2026, 11, 10, 10, 0, 0)
T_ROW1 = datetime(2026, 11, 10, 10, 7, 0)
T_ROW2 = datetime(2026, 11, 10, 10, 9, 30)
FAR = datetime(2036, 1, 1)


def _http(host, run, port=80):
    return dict(host=host, port=port, protocol="HTTP", severity=None, scan_run_id=run)


def _selfsigned(host, run, port=443):
    return dict(
        host=host, port=port, protocol="TLS", severity=None, scan_run_id=run,
        tls_version="TLSv1.3", cert_subject="CN=x", cert_issuer="CN=x",
        cert_not_after=FAR,
    )


def _seed_realistic(Session, run=RUN, shift=timedelta(0)):
    """A keyed scan whose rows land minutes after the run key (Pitfall 7)."""
    _seed_session(Session, T_ROW1 + shift, [_http(f"web-{run[:13]}", run)])
    _seed_session(Session, T_ROW2 + shift, [_selfsigned(f"tls-{run[:13]}", run)])


def test_meta_scan_run_id_is_the_run_key():
    client, Session = _make_client_and_session()
    _seed_realistic(Session)
    body = client.get("/api/scan/latest").json()
    assert body["meta"]["scan_run_id"] == RUN
    assert body["meta"]["scan_id"] == T_ROW2.isoformat()


def test_meta_scan_id_does_not_round_trip():
    """D-01 witness: the ledger's proposed fix (use meta.scan_id as the pin)
    would 404, because meta.scan_id is the last row time, not the run key."""
    client, Session = _make_client_and_session()
    _seed_realistic(Session)
    meta = client.get("/api/scan/latest").json()["meta"]
    r = client.get("/api/scan/latest", params={"scan_id": meta["scan_id"]})
    assert r.status_code == 404, r.text


def test_scan_run_id_round_trip_matches_latest():
    client, Session = _make_client_and_session()
    _seed_realistic(Session)
    bare = client.get("/api/scan/latest").json()
    pinned_r = client.get(
        "/api/scan/latest", params={"scan_id": bare["meta"]["scan_run_id"]}
    )
    assert pinned_r.status_code == 200, pinned_r.text
    pinned = pinned_r.json()
    assert bare["findings"], "fixture must produce findings"
    for key in ("score", "findings", "coverage", "hardware_findings"):
        assert pinned[key] == bare[key], key
    assert pinned["score"]["rating"] == bare["score"]["rating"]
    assert pinned["meta"]["scan_run_id"] == RUN


def test_newer_scan_does_not_move_the_pinned_run():
    client, Session = _make_client_and_session()
    _seed_realistic(Session, RUN)
    first = client.get("/api/scan/latest").json()
    assert first["meta"]["scan_run_id"] == RUN
    _seed_realistic(Session, RUN2, shift=timedelta(hours=1))
    latest = client.get("/api/scan/latest").json()
    assert latest["meta"]["scan_run_id"] == RUN2
    pinned = client.get(
        "/api/scan/latest", params={"scan_id": first["meta"]["scan_run_id"]}
    ).json()
    assert pinned["meta"]["scan_run_id"] == RUN
    assert pinned["findings"] == first["findings"]
    assert {f["host"] for f in pinned["findings"]} == {f["host"] for f in first["findings"]}


def test_null_key_session_has_no_scan_run_id():
    client, Session = _make_client_and_session()
    _seed_session(Session, T_ROW1, [_http("legacy", None)])
    body = client.get("/api/scan/latest").json()
    assert body["meta"]["scan_run_id"] is None


def test_explicit_path_scanned_at_difference_is_recorded():
    """A-02 measurement (not a fix): explicit path reports run start,
    bare path reports last row time."""
    client, Session = _make_client_and_session()
    _seed_realistic(Session)
    bare = client.get("/api/scan/latest").json()["meta"]
    explicit = client.get("/api/scan/latest", params={"scan_id": RUN}).json()["meta"]
    b = datetime.fromisoformat(bare["scanned_at"].replace("Z", "+00:00"))
    e = datetime.fromisoformat(explicit["scanned_at"].replace("Z", "+00:00"))
    diff = abs((b - e).total_seconds())
    seeded = (T_ROW2 - T_START).total_seconds()
    print(f"[268-A02] bare.scanned_at={bare['scanned_at']} explicit.scanned_at={explicit['scanned_at']} diff_s={diff}")
    print(f"[268-A02] seeded duration (run start -> last row) s={seeded}")
    # Today's behaviour: the two differ (explicit = run start, bare = last row).
    assert diff > 0
    # Explicit scanned_at is the earliest row time of the run (first row).
    assert e <= b
