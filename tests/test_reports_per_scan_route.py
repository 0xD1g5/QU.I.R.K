"""Phase 251-02 (RPT-06/RPT-07, D-01..D-05, A-07): per-scan report routes.

GET /api/scans/{scan_id}/reports/manifest and /reports/{fmt}, plus "latest" now
meaning latest across dashboard jobs, the configured output dir and schedules.

``scan_id`` is an INDEX KEY ONLY: every ``test_containment_*`` test proves a
traversal-shaped id never reaches a file outside the index. Every fixture
chdirs into tmp_path and uses an isolated DB (see _isolated_app) so the
developer's real output/jobs and quirk.db never leak in.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from quirk.dashboard.api.routes import reports
from quirk.models import CryptoEndpoint, ScanJob
from tests.test_reports_download_route import (
    _ALL_FORMATS,
    _FORMAT_FILENAMES,
    _FORMAT_MEDIA_TYPES,
    _artifact_bytes,
    _client,
    _isolated_app,
    _seed_scan_ids,
    _write_stamp_group,
)

ID = "2026-12-05T12:00:00.000000+00:00"
ID2 = "2026-12-04T09:00:00.000000+00:00"
SECRET = b"TOP-SECRET-DO-NOT-SERVE"


def _url(scan_id: str, tail: str) -> str:
    return f"/api/scans/{quote(scan_id, safe='')}/reports/{tail}"


def _add_job(client, job_id: str, scan_id: str, status: str = "completed") -> None:
    db = client.session_factory()
    try:
        db.add(
            ScanJob(
                job_id=job_id, status=status, target="t", profile="quick",
                calibration="balanced", scan_run_id=scan_id,
                completed_at=datetime(2026, 12, 5, 12, 30),
            )
        )
        db.commit()
    finally:
        db.close()


# ---------------------------------------------------------------- happy paths


def test_job_scan_manifest_and_latest_point_at_it(tmp_path, monkeypatch):
    outdir = tmp_path / "quirk-output"
    outdir.mkdir()
    jid = str(uuid.uuid4())
    _write_stamp_group(
        tmp_path / "output" / "jobs" / jid, "20261205-120000",
        formats=_ALL_FORMATS, started_utc=ID,
    )
    client = _client(monkeypatch, tmp_path, outdir)
    _add_job(client, jid, ID)

    data = client.get(_url(ID, "manifest")).json()
    assert data["stamp"] == "20261205-120000"
    assert data["scan_time"]
    assert all(data["formats"][f]["available"] for f in _ALL_FORMATS)

    latest = client.get("/api/reports/latest/manifest").json()
    assert latest["stamp"] == "20261205-120000"
    assert all(latest["formats"][f]["available"] for f in _ALL_FORMATS)
    dl = client.get("/api/reports/latest/html")
    assert dl.status_code == 200 and dl.content == _artifact_bytes("20261205-120000", "html")


@pytest.mark.parametrize("fmt", _ALL_FORMATS)
def test_cli_scan_download_exact_bytes(tmp_path, monkeypatch, fmt):
    outdir = tmp_path / "quirk-output"
    _write_stamp_group(outdir, "20261205-120000", formats=_ALL_FORMATS, started_utc=ID)
    client = _client(monkeypatch, tmp_path, outdir)
    _seed_scan_ids(client, ID)

    resp = client.get(_url(ID, fmt))
    assert resp.status_code == 200
    assert resp.headers["content-type"].split(";")[0] == _FORMAT_MEDIA_TYPES[fmt]
    assert resp.content == _artifact_bytes("20261205-120000", fmt)
    assert _FORMAT_FILENAMES[fmt].format(stamp="20261205-120000") in resp.headers[
        "content-disposition"
    ]


def test_resumed_scan_serves_newest_stamp(tmp_path, monkeypatch):
    outdir = tmp_path / "quirk-output"
    _write_stamp_group(outdir, "20261205-110000", formats=_ALL_FORMATS, started_utc=ID)
    _write_stamp_group(outdir, "20261205-130000", formats=_ALL_FORMATS, started_utc=ID)
    client = _client(monkeypatch, tmp_path, outdir)
    _seed_scan_ids(client, ID)
    assert client.get(_url(ID, "manifest")).json()["stamp"] == "20261205-130000"


def test_latest_is_newest_across_two_scans(tmp_path, monkeypatch):
    outdir = tmp_path / "quirk-output"
    _write_stamp_group(outdir, "20261204-090000", formats=_ALL_FORMATS, started_utc=ID2)
    jid = str(uuid.uuid4())
    _write_stamp_group(
        tmp_path / "output" / "jobs" / jid, "20261205-120000",
        formats=_ALL_FORMATS, started_utc=ID,
    )
    client = _client(monkeypatch, tmp_path, outdir)
    _seed_scan_ids(client, ID2)
    _add_job(client, jid, ID)
    assert client.get("/api/reports/latest/manifest").json()["stamp"] == "20261205-120000"


# ---------------------------------------------------------------- misses


@pytest.mark.parametrize(
    "scan_id", ["2026-12-05T12:00:00.000000 00:00", "unknown-id", ID2]
)
def test_unknown_or_legacy_id_manifest_all_unavailable_and_download_404(
    tmp_path, monkeypatch, scan_id
):
    outdir = tmp_path / "quirk-output"
    _write_stamp_group(outdir, "20261205-120000", formats=_ALL_FORMATS, started_utc=ID)
    client = _client(monkeypatch, tmp_path, outdir)
    _seed_scan_ids(client, ID)

    resp = client.get(_url(scan_id, "manifest"))
    assert resp.status_code == 200
    data = resp.json()
    assert data["stamp"] is None
    for fmt in _ALL_FORMATS:
        assert data["formats"][fmt]["available"] is False
        assert data["formats"][fmt]["reason"] == reports.REASON_NO_FILES_FOR_SCAN
    assert client.get(_url(scan_id, "html")).status_code == 404


def test_running_scan_manifest_uses_running_reason(tmp_path, monkeypatch):
    outdir = tmp_path / "quirk-output"
    outdir.mkdir()
    client = _client(monkeypatch, tmp_path, outdir)
    _add_job(client, str(uuid.uuid4()), ID, status="running")
    data = client.get(_url(ID, "manifest")).json()
    for fmt in _ALL_FORMATS:
        assert data["formats"][fmt]["available"] is False
        assert data["formats"][fmt]["reason"] == reports.REASON_SCAN_RUNNING
    assert client.get(_url(ID, "html")).status_code == 404


def test_non_member_fmt_is_404(tmp_path, monkeypatch):
    outdir = tmp_path / "quirk-output"
    _write_stamp_group(outdir, "20261205-120000", formats=_ALL_FORMATS, started_utc=ID)
    client = _client(monkeypatch, tmp_path, outdir)
    _seed_scan_ids(client, ID)
    assert client.get(_url(ID, "exe")).status_code == 404
    assert client.get(_url(ID, "html%2F..%2Fx")).status_code == 404


def test_per_scan_manifest_wording_says_this_scan(tmp_path, monkeypatch):
    outdir = tmp_path / "quirk-output"
    _write_stamp_group(
        outdir, "20261205-120000",
        formats=[f for f in _ALL_FORMATS if f != "pdf"], started_utc=ID,
    )
    client = _client(monkeypatch, tmp_path, outdir)
    _seed_scan_ids(client, ID)
    reason = client.get(_url(ID, "manifest")).json()["formats"]["pdf"]["reason"]
    assert "this scan" in reason and "latest" not in reason


# ---------------------------------------------------------------- containment

_TRAVERSAL_IDS = [
    # A raw "../" id is normalised away by httpx before it is sent (same as the
    # 209 xfail disposition), so only encoded / odd-separator forms are expressible.
    "..;/..;/etc/passwd",
    "%252e%252e%252fetc%252fpasswd",
    "..%2F..%2Fetc%2Fpasswd",
    "%2e%2e%2f%2e%2e%2fetc%2fpasswd",
    "20260914-041322",
    "a/reports/html",
    "legacy id with spaces",
    "/etc/passwd",
]


def _plant_secrets(tmp_path: Path) -> None:
    (tmp_path / "etc").mkdir(exist_ok=True)
    (tmp_path / "etc" / "passwd").write_bytes(SECRET)
    (tmp_path / "passwd").write_bytes(SECRET)
    (tmp_path.parent / "passwd").write_bytes(SECRET)


@pytest.mark.parametrize("scan_id", _TRAVERSAL_IDS)
def test_containment_traversal_id_manifest_never_available(tmp_path, monkeypatch, scan_id):
    outdir = tmp_path / "quirk-output"
    _write_stamp_group(outdir, "20261205-120000", formats=_ALL_FORMATS, started_utc=ID)
    _plant_secrets(tmp_path)
    client = _client(monkeypatch, tmp_path, outdir)
    _seed_scan_ids(client, ID)

    resp = client.get(f"/api/scans/{scan_id}/reports/manifest")
    assert resp.status_code in (200, 404)
    assert SECRET not in resp.content
    if resp.status_code == 200:
        data = resp.json()
        if "stamp" in data:
            assert data["stamp"] is None
            assert not any(v["available"] for v in data["formats"].values())


@pytest.mark.parametrize("scan_id", _TRAVERSAL_IDS)
@pytest.mark.parametrize("fmt", ["html", "cbom-json"])
def test_containment_traversal_id_download_404(tmp_path, monkeypatch, scan_id, fmt):
    outdir = tmp_path / "quirk-output"
    _write_stamp_group(outdir, "20261205-120000", formats=_ALL_FORMATS, started_utc=ID)
    _plant_secrets(tmp_path)
    client = _client(monkeypatch, tmp_path, outdir)
    _seed_scan_ids(client, ID)

    resp = client.get(f"/api/scans/{scan_id}/reports/{fmt}")
    assert resp.status_code == 404
    assert SECRET not in resp.content


def test_containment_empty_id_never_serves_a_file(tmp_path, monkeypatch):
    outdir = tmp_path / "quirk-output"
    _write_stamp_group(outdir, "20261205-120000", formats=_ALL_FORMATS, started_utc=ID)
    _plant_secrets(tmp_path)
    client = _client(monkeypatch, tmp_path, outdir)
    _seed_scan_ids(client, ID)
    for tail in ("manifest", "html"):
        resp = client.get(f"/api/scans//reports/{tail}")
        assert SECRET not in resp.content
        assert resp.status_code in (200, 404)
        if resp.status_code == 200 and tail == "manifest":
            assert resp.json()["stamp"] is None


def test_containment_lookup_only_property_scan_id_never_in_a_path():
    """Source-level companion to the planted-file tests: scan_id is never joined
    into a filesystem path in reports.py or report_index.py."""
    from tests.test_reports_download_route import _naive_join_offenders

    api = Path(reports.__file__).resolve().parent.parent
    for src in (api / "routes" / "reports.py", api / "report_index.py"):
        assert _naive_join_offenders(src.read_text()) == []


# ---------------------------------------------------------------- auth / docs


def test_per_scan_routes_require_auth(tmp_path, monkeypatch):
    outdir = tmp_path / "quirk-output"
    _write_stamp_group(outdir, "20261205-120000", formats=_ALL_FORMATS, started_utc=ID)
    monkeypatch.setenv("QUIRK_API_TOKEN", "test-token")
    app, Session = _isolated_app(monkeypatch, tmp_path, outdir)
    client = TestClient(app)
    assert client.get(_url(ID, "manifest")).status_code == 401
    assert client.get(_url(ID, "html")).status_code == 401
    ok = TestClient(app, headers={"X-API-Key": "test-token"})
    assert ok.get(_url(ID, "manifest")).status_code == 200


def test_module_docstring_describes_per_scan_lookup():
    doc = reports.__doc__ or ""
    assert "started_utc" in doc and "scan_id" in doc
    assert "latest-scan-only" not in doc
    assert "would need a filename or scan-id path parameter" not in doc


def test_routes_declared_manifest_before_fmt():
    paths = [getattr(r, "path", "") for r in reports.router.routes]
    m = paths.index("/scans/{scan_id:path}/reports/manifest")
    f = paths.index("/scans/{scan_id:path}/reports/{fmt:path}")
    assert m < f


def test_per_scan_schemas_expose_no_path_field(tmp_path, monkeypatch):
    outdir = tmp_path / "quirk-output"
    _write_stamp_group(outdir, "20261205-120000", formats=_ALL_FORMATS, started_utc=ID)
    client = _client(monkeypatch, tmp_path, outdir)
    _seed_scan_ids(client, ID)
    text = client.get(_url(ID, "manifest")).text
    assert str(tmp_path) not in text
    assert set(client.get(_url(ID, "manifest")).json()) == {"scan_time", "stamp", "formats"}
    _ = CryptoEndpoint  # imported for fixtures symmetry


# ---------------------------------------------------------------- 251 review WR-07


def _add_endpoint(client, scan_id: str, scanned_at: datetime) -> None:
    db = client.session_factory()
    try:
        db.add(CryptoEndpoint(host="h", port=443, scan_run_id=scan_id, scanned_at=scanned_at))
        db.commit()
    finally:
        db.close()


def test_wr07_latest_follows_the_shown_scan_not_the_newest_render(tmp_path, monkeypatch):
    outdir = tmp_path / "quirk-output"
    outdir.mkdir()
    ja, jb = str(uuid.uuid4()), str(uuid.uuid4())
    _write_stamp_group(tmp_path / "output" / "jobs" / ja, "20261205-123000",
                       formats=_ALL_FORMATS, started_utc=ID)
    _write_stamp_group(tmp_path / "output" / "jobs" / jb, "20261205-130000",
                       formats=_ALL_FORMATS, started_utc=ID2)
    client = _client(monkeypatch, tmp_path, outdir)
    _add_job(client, ja, ID)
    _add_job(client, jb, ID2)
    _add_endpoint(client, ID2, datetime(2026, 12, 5, 11, 0))
    _add_endpoint(client, ID, datetime(2026, 12, 5, 12, 5))

    assert client.get("/api/reports/latest/manifest").json()["stamp"] == "20261205-123000"
    dl = client.get("/api/reports/latest/pdf")
    assert dl.status_code == 200 and dl.content == _artifact_bytes("20261205-123000", "pdf")


def test_wr07_shown_scan_without_files_is_unavailable_not_another_scan(tmp_path, monkeypatch):
    outdir = tmp_path / "quirk-output"
    _write_stamp_group(outdir, "20261205-130000", formats=_ALL_FORMATS, started_utc=ID2)
    client = _client(monkeypatch, tmp_path, outdir)
    _add_endpoint(client, ID2, datetime(2026, 12, 5, 11, 0))
    _add_endpoint(client, ID, datetime(2026, 12, 5, 12, 5))

    data = client.get("/api/reports/latest/manifest").json()
    assert data["stamp"] is None
    for f in _ALL_FORMATS:
        assert data["formats"][f] == {
            "available": False, "reason": reports.REASON_NO_FILES_FOR_LATEST,
        }
    assert client.get("/api/reports/latest/html").status_code == 404


# ---------------------------------------------------------------- 251 review IN-03


def test_in03_bracketed_outdir_never_takes_the_legacy_branch(tmp_path, monkeypatch):
    """`out[x]` as a glob is the class `outx`. Unescaped, the has-run-stats
    check missed out[x]'s own (DB-unknown) run-stats and the legacy branch
    served its report, bypassing A-02."""
    outdir = tmp_path / "out[x]"
    _write_stamp_group(outdir, "20261205-120000", formats=_ALL_FORMATS,
                       started_utc="2001-01-01T00:00:00+00:00")  # unknown to the DB
    decoy = tmp_path / "outx"
    _write_stamp_group(decoy, "20261205-120000", formats=["html"], run_stats=False)
    client = _client(monkeypatch, tmp_path, outdir)

    data = client.get("/api/reports/latest/manifest").json()
    assert data["stamp"] is None
    assert not any(data["formats"][f]["available"] for f in _ALL_FORMATS)
    assert client.get("/api/reports/latest/html").status_code == 404


def test_in03_bracketed_outdir_legacy_reports_still_served(tmp_path, monkeypatch):
    outdir = tmp_path / "out[x]"
    _write_stamp_group(outdir, "20261205-120000", formats=_ALL_FORMATS, run_stats=False)
    client = _client(monkeypatch, tmp_path, outdir)
    assert client.get("/api/reports/latest/manifest").json()["stamp"] == "20261205-120000"
