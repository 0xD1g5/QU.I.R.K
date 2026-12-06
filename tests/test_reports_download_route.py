"""Phase 209 Plan 01 (DELIV-01) — GET /api/reports/latest/* route tests.

Covers:
  - manifest legs: all-five-available, DOCX-extra-missing reason, DOCX-render-failed
    reason, empty-output-directory "No scan has run yet." (D-10), no-run-stats
    fallback with scan_time explicitly null (D-03), newest-run-stats-group selection
    over newest-file-per-format (D-01)
  - download legs: exact byte-for-byte content per format (RESEARCH Pitfall 1), and
    an unavailable format never serves a substitute file (D-07/D-10 server-side form)
  - containment legs: traversal-payload 404 sweep (a regression tripwire, NOT proof of
    a patched exploit — see that test's docstring), a run-time route-signature
    assertion that the path parameter is Literal/Enum-typed (not bare str), and an
    isolated negative control proving os.path.join WOULD escape a directory absent
    the enum's structural protection (D-04)
  - auth leg: both new endpoints require auth when it is configured (T-209-02)

This file is written RED, before quirk/dashboard/api/routes/reports.py exists
(Wave 0 scaffolding). It must collect cleanly with no top-level import of that
module. Every manifest/download/containment(route-level)/auth leg is expected to
fail until Plan 03 (Wave 1) builds the route. Only the negative-control leg is
expected to pass today.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from quirk.dashboard.api.app import create_app
from quirk.dashboard.api.deps import get_db
from quirk.dashboard.api.routes.reports import ReportFormat  # noqa: F401  (scratch-route hints)
from quirk.models import Base, CryptoEndpoint
from tests.conftest import make_isolated_memory_engine

_REPO_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yaml"

_FORMAT_FILENAMES = {
    "html": "report-{stamp}.html",
    "pdf": "report-{stamp}.pdf",
    "docx": "report-{stamp}.docx",
    "cbom-json": "cbom-{stamp}.cdx.json",
    "cbom-xml": "cbom-{stamp}.cdx.xml",
}

_FORMAT_MEDIA_TYPES = {
    "html": "text/html",
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "cbom-json": "application/json",
    "cbom-xml": "application/xml",
}

_ALL_FORMATS = ("html", "pdf", "docx", "cbom-json", "cbom-xml")


def _artifact_bytes(stamp: str, fmt: str) -> bytes:
    return f"CONTENT-{stamp}-{fmt}".encode()


def _synth_started(stamp: str) -> str:
    """The started_utc _write_stamp_group synthesizes from a stamp by default."""
    return f"2026-09-14T04:{stamp[-4:-2]}:00.000000+00:00"


def _write_stamp_group(
    outdir: Path,
    stamp: str,
    *,
    formats,
    run_stats: bool = True,
    started_utc: str | None = None,
) -> None:
    """Write real-shaped artifact files for `stamp` into `outdir`.

    Only the format kinds named in `formats` are written, so a caller can build
    a docx-absent (or otherwise partial) group. Each artifact's bytes are unique
    and derivable so a download leg can assert byte-for-byte fidelity.
    """
    outdir.mkdir(parents=True, exist_ok=True)
    for fmt in formats:
        filename = _FORMAT_FILENAMES[fmt].format(stamp=stamp)
        (outdir / filename).write_bytes(_artifact_bytes(stamp, fmt))

    if run_stats:
        run_stats_payload = {
            "started_utc": started_utc or _synth_started(stamp),
            "ended_utc": f"2026-09-14T04:{stamp[-4:-2]}:13.439767+00:00",
            "profile": "standard",
            "score_profile": "balanced",
            "safe_mode": False,
            "cache_enabled": False,
            "discovery_mode": "builtin",
            "rate_limit": 0.0,
        }
        (outdir / f"run-stats-{stamp}.json").write_text(json.dumps(run_stats_payload))


def _write_minimal_config(tmp_path: Path, outdir: Path) -> Path:
    """Derive a config.yaml fixture from the repo's real config.yaml.

    config_from_dict() requires the full top-level schema (assessment/scan/
    targets/...), so a minimal stub is not viable — mirrors the fixture
    discipline tests/test_api_auth.py already uses. Only output.directory is
    overridden, to point at the isolated tmp_path output dir.
    """
    config_text = _REPO_CONFIG_PATH.read_text()
    outdir_str = str(outdir).replace("\\", "\\\\")
    # Replace whatever output.directory holds rather than pinning its literal
    # value: this fixture overrides the directory regardless, so pinning bought
    # no drift signal and turned any config.yaml edit into a failing test here.
    config_text, _subs = re.subn(
        r'^(\s*)directory:\s*"[^"]*"',
        lambda m: f'{m.group(1)}directory: "{outdir_str}"',
        config_text,
        count=1,
        flags=re.MULTILINE,
    )
    assert _subs == 1, (
        "fixture could not find an output.directory line in the repo config.yaml"
    )
    config_path = tmp_path / "config.yaml"
    config_path.write_text(config_text)
    return config_path


def _isolated_app(monkeypatch, tmp_path: Path, outdir: Path):
    """Build an app isolated from the developer's data (Phase 251 Pitfall 1).

    chdir into tmp_path (so CWD-relative output/jobs and ./quirk-output never
    leak in), point QUIRK_CONFIG_PATH at a tmp config, and override get_db with
    a private in-memory engine. Returns ``(app, Session)``.
    """
    monkeypatch.chdir(tmp_path)
    config_path = _write_minimal_config(tmp_path, outdir)
    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(config_path))
    monkeypatch.setenv("QUIRK_DB_PATH", str(tmp_path / "quirk.db"))
    from quirk.dashboard.api import report_index

    report_index.clear_cache()
    engine = make_isolated_memory_engine()
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _override():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override
    return app, Session


def _client(monkeypatch, tmp_path: Path, outdir: Path) -> TestClient:
    app, Session = _isolated_app(monkeypatch, tmp_path, outdir)
    client = TestClient(app, headers={"X-Quirk-Request": "1"})
    client.session_factory = Session  # type: ignore[attr-defined]
    return client


def _seed_scan_ids(client: TestClient, *ids: str) -> None:
    """Make scan ids DB-known (A-02): one CryptoEndpoint row per id."""
    db = client.session_factory()  # type: ignore[attr-defined]
    try:
        for i, scan_id in enumerate(ids):
            db.add(CryptoEndpoint(host=f"h{i}", port=443, scan_run_id=scan_id))
        db.commit()
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Manifest legs
# ---------------------------------------------------------------------------


def test_manifest_reports_all_five_formats_available(tmp_path, monkeypatch):
    outdir = tmp_path / "out"
    stamp = "20260914-041322"
    _write_stamp_group(outdir, stamp, formats=_ALL_FORMATS, run_stats=True)

    client = _client(monkeypatch, tmp_path, outdir)
    _seed_scan_ids(client, _synth_started(stamp))
    resp = client.get("/api/reports/latest/manifest")

    assert resp.status_code == 200
    data = resp.json()
    assert data["stamp"] == stamp
    for fmt in _ALL_FORMATS:
        assert data["formats"][fmt]["available"] is True
        assert data["formats"][fmt]["reason"] is None
    assert data["scan_time"] == "2026-09-14T04:13:13.439767+00:00"


def test_manifest_docx_missing_extra_reason(tmp_path, monkeypatch):
    outdir = tmp_path / "out"
    stamp = "20260914-041322"
    other_formats = [f for f in _ALL_FORMATS if f != "docx"]
    _write_stamp_group(outdir, stamp, formats=other_formats, run_stats=True)

    def _fake_find_spec(name, *args, **kwargs):
        if name == "docx":
            return None
        return importlib.util.find_spec(name, *args, **kwargs)

    monkeypatch.setattr(importlib.util, "find_spec", _fake_find_spec)

    client = _client(monkeypatch, tmp_path, outdir)
    _seed_scan_ids(client, _synth_started(stamp))
    resp = client.get("/api/reports/latest/manifest")

    assert resp.status_code == 200
    data = resp.json()
    assert data["formats"]["docx"]["available"] is False
    assert (
        data["formats"]["docx"]["reason"]
        == "DOCX requires the optional extra: pip install 'quirk-scanner[docx]'"
    )


def test_manifest_docx_render_failed_reason(tmp_path, monkeypatch):
    outdir = tmp_path / "out"
    stamp = "20260914-041322"
    other_formats = [f for f in _ALL_FORMATS if f != "docx"]
    _write_stamp_group(outdir, stamp, formats=other_formats, run_stats=True)

    # python-docx IS installed on this machine per 209-RESEARCH.md — leave
    # importlib.util.find_spec unpatched so the "extra missing" branch does
    # not fire, isolating the "render failed" reason instead.
    client = _client(monkeypatch, tmp_path, outdir)
    _seed_scan_ids(client, _synth_started(stamp))
    resp = client.get("/api/reports/latest/manifest")

    assert resp.status_code == 200
    data = resp.json()
    assert data["formats"]["docx"]["available"] is False
    assert (
        data["formats"]["docx"]["reason"]
        == "This format failed to render for the latest scan. Check server logs."
    )


def test_manifest_empty_output_directory_reports_no_scan_yet(tmp_path, monkeypatch):
    outdir = tmp_path / "out"
    outdir.mkdir(parents=True, exist_ok=True)

    client = _client(monkeypatch, tmp_path, outdir)
    resp = client.get("/api/reports/latest/manifest")

    assert resp.status_code == 200
    data = resp.json()
    assert data["scan_time"] is None
    assert set(data["formats"].keys()) == set(_ALL_FORMATS)
    for fmt in _ALL_FORMATS:
        assert data["formats"][fmt]["available"] is False
        assert data["formats"][fmt]["reason"] == "No scan has run yet."


def test_manifest_fallback_group_without_run_stats_reports_unknown_scan_time(
    tmp_path, monkeypatch
):
    outdir = tmp_path / "out"
    stamp = "20260914-041322"
    _write_stamp_group(outdir, stamp, formats=_ALL_FORMATS, run_stats=False)

    client = _client(monkeypatch, tmp_path, outdir)
    resp = client.get("/api/reports/latest/manifest")

    assert resp.status_code == 200
    data = resp.json()
    assert data["stamp"] == stamp
    assert data["scan_time"] is None
    for fmt in _ALL_FORMATS:
        assert data["formats"][fmt]["available"] is True


def test_manifest_picks_newest_run_stats_group_not_newest_file(tmp_path, monkeypatch):
    outdir = tmp_path / "out"
    older_stamp = "20260914-030000"
    newer_stamp = "20260914-050000"
    _write_stamp_group(outdir, older_stamp, formats=_ALL_FORMATS, run_stats=True)
    _write_stamp_group(outdir, newer_stamp, formats=["html"], run_stats=False)

    client = _client(monkeypatch, tmp_path, outdir)
    _seed_scan_ids(client, _synth_started(older_stamp))
    resp = client.get("/api/reports/latest/manifest")

    assert resp.status_code == 200
    data = resp.json()
    assert data["stamp"] == older_stamp


# ---------------------------------------------------------------------------
# Download legs
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("fmt", _ALL_FORMATS)
def test_download_serves_exact_bytes_for_each_format(tmp_path, monkeypatch, fmt):
    outdir = tmp_path / "out"
    stamp = "20260914-041322"
    _write_stamp_group(outdir, stamp, formats=_ALL_FORMATS, run_stats=True)

    client = _client(monkeypatch, tmp_path, outdir)
    _seed_scan_ids(client, _synth_started(stamp))
    resp = client.get(f"/api/reports/latest/{fmt}")

    assert resp.status_code == 200
    assert resp.headers["content-type"].split(";")[0] == _FORMAT_MEDIA_TYPES[fmt]
    assert resp.content == _artifact_bytes(stamp, fmt)
    disposition = resp.headers.get("content-disposition", "")
    assert "attachment" in disposition
    assert _FORMAT_FILENAMES[fmt].format(stamp=stamp) in disposition


def test_download_unavailable_format_does_not_serve_a_wrong_file(tmp_path, monkeypatch):
    outdir = tmp_path / "out"
    stamp = "20260914-041322"
    other_formats = [f for f in _ALL_FORMATS if f != "docx"]
    _write_stamp_group(outdir, stamp, formats=other_formats, run_stats=True)

    client = _client(monkeypatch, tmp_path, outdir)
    _seed_scan_ids(client, _synth_started(stamp))
    resp = client.get("/api/reports/latest/docx")

    assert resp.status_code == 404
    for fmt in other_formats:
        assert resp.content != _artifact_bytes(stamp, fmt)


# ---------------------------------------------------------------------------
# Containment legs
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(
            "../../../etc/passwd",
            marks=pytest.mark.xfail(
                reason=(
                    "209-CONTAINMENT-GATE.md disposition (a): httpx (and every "
                    "RFC 3986 §5.3/6.2.2.3-compliant HTTP client, browsers "
                    "included) removes dot-segments from this payload BEFORE "
                    "constructing the request — the client sends a literal "
                    "GET /etc/passwd, indistinguishable server-side from a "
                    "direct request to that path. Not expressible over HTTP "
                    "against this server; not a server-side containment gap. "
                    "See 209-CONTAINMENT-GATE.md for the full disposition."
                ),
                strict=True,
            ),
        ),
        "%2e%2e%2f%2e%2e%2fconfig.yaml",
        "..%2F..%2Fetc%2Fpasswd",
        "report-20260914-041322.html",
        "nonexistent",
        "",
    ],
)
def test_containment_traversal_payloads_404(tmp_path, monkeypatch, payload):
    """Regression tripwire, not proof of a patched exploit.

    D-04 makes traversal structurally unrepresentable via a fixed Literal path
    enum — of course an unlisted string 404s; that is what the type system
    does. This leg's value is as a regression tripwire against a SPECIFIC
    future mistake: a later refactor swapping the Literal/Enum-typed path
    parameter for a bare `str` path parameter. If that mistake is ever made,
    this exact test goes from 404 to 200-with-arbitrary-file (or a 500). It is
    not, and was never meant to be, a demonstration that traversal was
    attempted and blocked by application logic.
    """
    outdir = tmp_path / "out"
    stamp = "20260914-041322"
    _write_stamp_group(outdir, stamp, formats=_ALL_FORMATS, run_stats=True)

    client = _client(monkeypatch, tmp_path, outdir)
    _seed_scan_ids(client, _synth_started(stamp))

    resp = client.get(f"/api/reports/latest/{payload}")
    assert resp.status_code == 404

    # Also exercise httpx's raw path so URL-encoded forms are not normalised
    # away by the client library before reaching Starlette's router.
    raw_resp = client.get(f"/api/reports/latest/{payload}", follow_redirects=False)
    assert raw_resp.status_code in (404, 307, 308)
    if raw_resp.status_code in (307, 308):
        followed = client.get(raw_resp.headers["location"])
        assert followed.status_code == 404


# Phase 251 A-07: the ONLY bare-str path param the gate admits is the per-scan
# INDEX KEY ``scan_id``, and only on the per-scan report routes. scan_id is a
# lookup key into report_index, never a path component; every other param keeps
# the exact five-member Literal/Enum check.
INDEX_KEY_PARAMS = {"scan_id"}
INDEX_KEY_ROUTE_RE = r"^/scans/\{scan_id:path\}/reports/"
_EXPECTED_MEMBERS = {"html", "pdf", "docx", "cbom-json", "cbom-xml"}


def _signature_violations(router, index_key_params=None) -> list[str]:
    """Return one message per path param on ``router`` that breaks D-04/A-07."""
    import enum
    import typing

    allowed = INDEX_KEY_PARAMS if index_key_params is None else index_key_params
    violations: list[str] = []
    for route in router.routes:
        path = getattr(route, "path", "")
        if "{" not in path:
            continue
        hints = typing.get_type_hints(route.endpoint, include_extras=True)
        for name in getattr(route, "param_convertors", {}).keys():
            annotation = hints.get(name)
            if (
                annotation is str
                and name in allowed
                and re.match(INDEX_KEY_ROUTE_RE, path)
            ):
                continue
            if annotation is str:
                violations.append(f"{path!r} param {name!r} is bare str")
                continue
            origin = typing.get_origin(annotation)
            if origin is typing.Literal:
                members = set(typing.get_args(annotation))
            elif isinstance(annotation, type) and issubclass(annotation, enum.Enum):
                members = {m.value for m in annotation}
            else:
                violations.append(f"{path!r} param {name!r} annotation {annotation!r}")
                continue
            if members != _EXPECTED_MEMBERS:
                violations.append(f"{path!r} param {name!r} members {members}")
    return violations


def test_containment_route_signature_has_no_str_path_param():
    """Non-vacuity: fails loudly (named message) if no parameterised route is
    found. Goes RED if someone loosens fmt to a bare str, adds a second str
    param, or lets scan_id be a str anywhere but the per-scan report routes."""
    from quirk.dashboard.api.routes import reports

    parameterised_routes = [
        route for route in reports.router.routes if "{" in getattr(route, "path", "")
    ]
    assert parameterised_routes, (
        "VACUOUS GUARD: no parameterised route found on reports.router — "
        "this assertion cannot protect anything if the walk finds zero routes"
    )
    assert _signature_violations(reports.router) == []


def _scratch_router(path: str, endpoint):
    from fastapi import APIRouter

    r = APIRouter()
    r.get(path)(endpoint)
    return r


def test_containment_mutation_second_str_param_is_flagged():
    def ep(scan_id: str, other: str) -> dict:  # pragma: no cover
        return {}

    r = _scratch_router("/scans/{scan_id:path}/reports/{other:path}", ep)
    assert _signature_violations(r) == [
        "'/scans/{scan_id:path}/reports/{other:path}' param 'other' is bare str"
    ]


def test_containment_mutation_str_fmt_is_flagged():
    def ep(scan_id: str, fmt: str) -> dict:  # pragma: no cover
        return {}

    r = _scratch_router("/scans/{scan_id:path}/reports/{fmt:path}", ep)
    assert any("'fmt' is bare str" in v for v in _signature_violations(r))


def test_containment_mutation_planted_scan_id_on_other_path_is_flagged():
    def ep(scan_id: str) -> dict:  # pragma: no cover
        return {}

    r = _scratch_router("/reports/{scan_id:path}/x", ep)
    assert _signature_violations(r)


def test_containment_mutation_valid_per_scan_shape_passes_and_empty_allowlist_fails():
    def ep(scan_id: str, fmt: ReportFormat) -> dict:  # pragma: no cover
        return {}

    r = _scratch_router("/scans/{scan_id:path}/reports/{fmt:path}", ep)
    assert _signature_violations(r) == []
    # Emptying the allow-list must make the same router fail: the allow-list is
    # what admits scan_id, so the gate is genuinely consulting it.
    assert _signature_violations(r, index_key_params=set()) != []


def test_containment_negative_control_naive_join_does_escape(tmp_path):
    """Isolated unit test, touches no route and depends on no route code —
    must be green immediately. Proves the traversal class is real in this
    stdlib absent the enum's structural protection — so the route-level 404s
    elsewhere in this file are meaningful rather than tautological, and the
    two-part demonstration (this leg + the route-source check below) is a
    genuine contrast rather than a single trivially-true assertion."""
    traversal_payload = "../../../etc/passwd"
    naive_path = os.path.realpath(os.path.join(str(tmp_path), traversal_payload))

    assert not naive_path.startswith(str(tmp_path)), (
        "VACUOUS NEGATIVE CONTROL: naive os.path.join+realpath did not escape "
        "tmp_path — the traversal class would not be real, and the route-level "
        "404 tests elsewhere in this file would prove nothing"
    )
    assert naive_path == "/etc/passwd" or naive_path.endswith("/etc/passwd")


def test_containment_negative_control_route_never_takes_naive_join_path():
    """Second half of the two-part demonstration (RESEARCH §Containment Guard
    Test Shape): having proven above that a naive os.path.join(outdir,
    user_supplied_string) DOES escape the directory, this leg proves the
    route's actual code never takes that vulnerable code path — it only ever
    joins a server-resolved filename looked up from its own enum->filename
    mapping, never the client-supplied path segment directly. Depends on
    reports.py existing, so it is RED (via a named, non-vacuous failure) until
    Plan 03 lands, unlike the sibling test above which is intentionally
    independent of the route module."""
    api_dir = Path(__file__).resolve().parent.parent / "quirk" / "dashboard" / "api"
    for module_path in (api_dir / "routes" / "reports.py", api_dir / "report_index.py"):
        if not module_path.is_file():
            pytest.fail(f"{module_path} does not exist — cannot source-check the join pattern")
        source_text = module_path.read_text()
        assert source_text.strip(), f"VACUOUS SOURCE CHECK: {module_path} is empty"
        assert _naive_join_offenders(source_text) == []


def _naive_join_offenders(source_text: str) -> list[str]:
    """Joins that put a client-supplied name (fmt / scan_id) into a path."""
    forbidden = {"fmt", "scan_id"}
    offenders: list[str] = []
    for call_args in re.findall(r"os\.path\.join\(([^)]*)\)", source_text):
        args = {a.strip() for a in call_args.split(",")}
        if args & forbidden:
            offenders.append(f"os.path.join({call_args})")
    for var in re.findall(r"Path\([^)]*\)\s*/\s*(\w+)", source_text):
        if var in forbidden:
            offenders.append(f"Path(...) / {var}")
    for var in re.findall(r"[\w)\]]\s*/\s*(fmt|scan_id)\b", source_text):
        offenders.append(f"/ {var}")
    for m in re.findall(r"\b(?:Path|PurePath)\(\s*(fmt|scan_id)\b", source_text):
        offenders.append(f"Path({m})")
    return offenders


def test_containment_negative_control_mutation_join_is_detected():
    assert _naive_join_offenders("p = os.path.join(outdir, scan_id)")
    assert _naive_join_offenders("p = outdir / fmt")
    assert _naive_join_offenders("p = Path(scan_id)")
    assert _naive_join_offenders("p = os.path.join(outdir, filename)") == []


# ---------------------------------------------------------------------------
# Auth leg
# ---------------------------------------------------------------------------


def test_auth_required_without_token_401(tmp_path, monkeypatch):
    outdir = tmp_path / "out"
    stamp = "20260914-041322"
    _write_stamp_group(outdir, stamp, formats=_ALL_FORMATS, run_stats=True)
    monkeypatch.setenv("QUIRK_API_TOKEN", "test-token")

    app, Session = _isolated_app(monkeypatch, tmp_path, outdir)
    db = Session()
    db.add(CryptoEndpoint(host="h", port=443, scan_run_id=_synth_started(stamp)))
    db.commit()
    db.close()
    client = TestClient(app)  # no X-Quirk-Request / X-API-Key headers

    manifest_resp = client.get("/api/reports/latest/manifest")
    assert manifest_resp.status_code == 401

    download_resp = client.get("/api/reports/latest/pdf")
    assert download_resp.status_code == 401

    ok_client = TestClient(app, headers={"X-API-Key": "test-token"})
    ok_resp = ok_client.get("/api/reports/latest/manifest")
    assert ok_resp.status_code == 200
