"""Phase 278-04 (SPEC-04, SPEC-05, D-05, D-51): one scan, every surface.

The estate: a spec read by the real scanner (an http server with a port, three
unauthenticated operations one of which carries markup, a security scheme), the
fuzzer's ``http_creds`` row of the same scan, and an old-format twin of the same
spec stored by an earlier version. On every surface the HIGH "API spec declares a
plaintext HTTP server" appears once with host ``api.example.com`` and port 8080, the
MEDIUM "API operations without authentication" once with its total, no
``http_creds`` title and no quantum-risk sentence; each assertion reads a value
from the surface's own output (a parsed table row, a JSON field), not from the
shared finding list.

D-51 is the sentinel half: ``zuser:zpw9@api.example.com:8080`` in a stored row
must reach no surface that lists endpoints or hosts.
"""
from __future__ import annotations

import argparse
import glob
import json
import re
from datetime import datetime
from html.parser import HTMLParser
from types import SimpleNamespace

import pytest

from quirk.db import get_session, init_db
from quirk.engine.findings_evaluator import (
    TITLE_OPENAPI_PLAINTEXT,
    TITLE_OPENAPI_UNAUTH,
    derive_report_findings,
)
from quirk.models import CryptoEndpoint, IntegrationDelivery, ScheduledRun, ScheduledScan
from quirk.scanner.openapi_scanner import extract_crypto_posture

HOST = "api.example.com"
PORT = 8080
PREV_TS = datetime(2026, 12, 1, 9, 0, 0)
CURR_TS = datetime(2026, 12, 2, 9, 0, 0)
PREV_RUN = "2026-12-01T09:00:00"
CURR_RUN = "2026-12-02T09:00:00"
HTTP_CREDS = ("Spec sends authenticated requests to a plaintext HTTP server "
              "(declared in the spec, not tested)")
QUANTUM_SENTENCE = "quantum-capable adversaries"
MARKUP_PATH = "/c<script>alert(1)</script>"
SENTINEL = "zuser:zpw9@"
OPENAPI_TITLES = (TITLE_OPENAPI_PLAINTEXT, TITLE_OPENAPI_UNAUTH)


def _spec_doc():
    return {
        "openapi": "3.0.3", "info": {"title": "t", "version": "1"},
        "servers": [{"url": f"http://{HOST}:{PORT}/v1"}],
        "paths": {"/a": {"get": {}}, "/b": {"post": {}}, MARKUP_PATH: {"delete": {}}},
        "components": {"securitySchemes": {"k": {"type": "apiKey", "in": "header", "name": "x"}}},
    }


def _new_rows(run=CURR_RUN, ts=CURR_TS):
    rows = extract_crypto_posture(_spec_doc())
    for r in rows:
        r.scan_run_id, r.scanned_at = run, ts
    return rows


def _old_twin(run, ts, userinfo=""):
    """What versions before 278 stored for the same spec: host:port in the host column, port 80,
    one row per operation (port 443), optionally with userinfo in the host."""
    host = f"{userinfo}{HOST}:{PORT}"
    rows = [CryptoEndpoint(host=host, port=80, protocol="OPENAPI", service_detail="plaintext_server",
                           severity="HIGH")]
    for op in ("GET /a", "POST /b", f"DELETE {MARKUP_PATH}"):
        rows.append(CryptoEndpoint(host=host, port=443, protocol="OPENAPI",
                                   service_detail=f"unauthenticated_endpoint:{op}", severity="MEDIUM"))
    rows.append(CryptoEndpoint(host=host, port=443, protocol="OPENAPI", cert_pubkey_alg="JWT",
                               service_detail="security_scheme:bearer", severity="INFO"))
    for r in rows:
        r.scan_run_id, r.scanned_at = run, ts
    return rows


def _fuzz_creds(run=CURR_RUN, ts=CURR_TS):
    return CryptoEndpoint(host="127.0.0.1", port=443, protocol="REST_FUZZ", service_detail="http_creds",
                          severity="MEDIUM", scan_run_id=run, scanned_at=ts)


def _tls(host, run, ts):
    return CryptoEndpoint(host=host, port=443, protocol="TLS", tls_version="TLSv1.3", scan_run_id=run,
                          scanned_at=ts, cipher_suite="TLS_AES_256_GCM_SHA384")


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    for var in ("QUIRK_CONFIG_PATH", "QUIRK_API_TOKEN", "QUIRK_DB_PATH"):
        monkeypatch.delenv(var, raising=False)
    work = tmp_path / "cwd"
    work.mkdir()
    monkeypatch.chdir(work)


def _seed(tmp_path, previous="none", sentinel=False):
    """CURR: the real scanner's rows + the fuzzer's http_creds row (+ a sentinel old row when asked).
    PREV: a TLS row, or the old-format twin of the same spec."""
    db_path = str(tmp_path / "o278.db")
    init_db(db_path)
    with get_session(db_path) as db:
        db.add(_tls("prev.example", PREV_RUN, PREV_TS))
        if previous == "old_twin":
            for r in _old_twin(PREV_RUN, PREV_TS, userinfo=SENTINEL if sentinel else ""):
                db.add(r)
        for r in _new_rows() + [_fuzz_creds()]:
            db.add(r)
        if sentinel:
            for r in _old_twin(CURR_RUN, CURR_TS, userinfo=SENTINEL):
                r.host = r.host.replace(HOST, "old.example.com")
                db.add(r)
    return db_path


def _client(db_path):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db

    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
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


# ---------------------------------------------------------------------------
# what every surface must show
# ---------------------------------------------------------------------------

def _check(surface, found, *, total_ops=3):
    """``found`` is a list of dicts the surface itself printed: host, port, title, severity, description."""
    highs = [f for f in found if f["title"] == TITLE_OPENAPI_PLAINTEXT]
    mediums = [f for f in found if f["title"] == TITLE_OPENAPI_UNAUTH]
    assert len(highs) == 1, f"{surface}: HIGH x{len(highs)} {highs}"
    assert len(mediums) == 1, f"{surface}: MEDIUM x{len(mediums)} {mediums}"
    h, m = highs[0], mediums[0]
    assert (h["host"], int(h["port"]), h["severity"]) == (HOST, PORT, "HIGH"), (surface, h)
    assert (m["host"], int(m["port"]), m["severity"]) == (HOST, PORT, "MEDIUM"), (surface, m)
    if h.get("description") is not None:
        assert f"{HOST}:{PORT}" in h["description"], (surface, h)
        if not h["description"].endswith("\u2026"):  # the HTML table cuts a description at 200 characters
            assert "was not tested against the server" in h["description"], (surface, h)
    if m.get("description") is not None:
        assert f"for {total_ops} operations" in m["description"], (surface, m)
    assert not [f for f in found if f["title"] == HTTP_CREDS], f"{surface}: http_creds shown beside the spec"
    for f in found:
        assert QUANTUM_SENTENCE not in (f.get("description") or "") + (f.get("quantum_risk") or ""), surface


def _pairs(rows):
    return [r for r in rows if r.get("title") in OPENAPI_TITLES or r.get("title") == HTTP_CREDS]


# ---------------------------------------------------------------------------
# surface 1: the data surfaces (findings lists)
# ---------------------------------------------------------------------------

DATA_SURFACES = ["per_scan_report", "merge_cli", "merge_auto", "notify_trend", "dashboard_trends",
                 "dashboard_scan_latest", "dashboard_compare"]


def _data_surface(name, tmp_path, monkeypatch):
    db_path = _seed(tmp_path)

    def as_dicts(findings):
        return _pairs([{"host": f.get("host"), "port": f.get("port"), "title": f.get("title"),
                        "severity": f.get("severity"), "description": f.get("description"),
                        "quantum_risk": f.get("quantum_risk")} for f in findings])

    if name == "per_scan_report":
        with get_session(db_path) as db:
            eps = db.query(CryptoEndpoint).filter(CryptoEndpoint.scanned_at == CURR_TS).all()
            return as_dicts(derive_report_findings(eps))
    if name == "merge_cli":
        from quirk.cli.sensor_cmd import _cmd_merge

        captured = _spy_report_deriver(monkeypatch)
        try:
            _cmd_merge(argparse.Namespace(db=db_path, config=None, stale_days=30))
        except SystemExit as exc:
            assert exc.code in (0, None), exc.code
        assert captured, "merge never derived findings"
        return as_dicts(captured[-1])
    if name == "merge_auto":
        from quirk.dashboard.api.routes.sensor import run_auto_merge

        captured = _spy_report_deriver(monkeypatch)
        run_auto_merge(db_path, None)
        with get_session(db_path) as db:
            statuses = [r.status for r in db.query(IntegrationDelivery).filter_by(destination="auto_merge")]
        assert statuses == ["ok"], statuses
        return as_dicts(captured[-1])
    if name == "notify_trend":
        from quirk.notify import dispatcher
        from quirk.notify.config import NotifyCfg

        captured = {}
        real = dispatcher.compute_trend_report

        def spy(*a, **kw):
            captured["report"] = real(*a, **kw)
            return captured["report"]

        monkeypatch.setattr(dispatcher, "compute_trend_report", spy)
        monkeypatch.setattr(dispatcher, "load_notifications_config", lambda: NotifyCfg(trigger_score_floor=-1000))
        with get_session(db_path) as db:
            sched = ScheduledScan(name="s278", cron_expr="* * * * *", target="127.0.0.1", enabled=True,
                                  created_at=CURR_TS)
            db.add(sched)
            db.flush()
            run = ScheduledRun(schedule_id=sched.id, dispatched_at=CURR_TS, status="completed")
            db.add(run)
            db.flush()
            dispatcher.dispatch_notifications(run=run, schedule=sched, db=db)
        assert "report" in captured, "dispatcher never reached compute_trend_report"
        return as_dicts([s.model_dump() if hasattr(s, "model_dump") else dict(vars(s))
                         for s in captured["report"].new_findings_sample])

    client, engine = _client(db_path)
    try:
        if name == "dashboard_trends":
            resp = client.get("/api/trends")
            assert resp.status_code == 200, resp.text
            return as_dicts(resp.json()["new_findings_sample"])
        if name == "dashboard_scan_latest":
            resp = client.get("/api/scan/latest")
            assert resp.status_code == 200, resp.text
            return as_dicts(resp.json()["findings"])
        assert name == "dashboard_compare"
        resp = client.get("/api/compare", params={"a": CURR_TS.isoformat(), "b": PREV_TS.isoformat()})
        assert resp.status_code == 200, resp.text
        return as_dicts(resp.json()["added_findings"])
    finally:
        engine.dispose()


@pytest.mark.parametrize("surface", DATA_SURFACES)
def test_surface_lists_both_findings_once(surface, tmp_path, monkeypatch):
    found = _data_surface(surface, tmp_path, monkeypatch)
    if surface in ("dashboard_trends", "notify_trend"):
        # a trend sample is a bounded sample: it carries identity, not always the text
        found = [dict(f, description=f.get("description")) for f in found]
    _check(surface, found)


def test_dashboard_list_and_storyline_by_finding_key(tmp_path):
    db_path = _seed(tmp_path)
    client, engine = _client(db_path)
    try:
        listed = {f["title"]: f for f in client.get("/api/scan/latest").json()["findings"]
                  if f["title"] in OPENAPI_TITLES}
        assert set(listed) == set(OPENAPI_TITLES)
        for title, f in listed.items():
            assert f["protocol"] == "OPENAPI" and f["source"] == "openapi"
            assert f["quantum_risk"] == ""
            resp = client.get(f"/api/findings/by-key/{f['finding_key']}/storyline")
            assert resp.status_code == 200, (title, resp.text)
            assert resp.json()["finding_key"] == f["finding_key"]
    finally:
        engine.dispose()


def test_old_twin_and_new_scan_are_one_finding_in_compare_and_trends(tmp_path):
    """The same spec stored by the old version (previous scan) and read now is one finding: nothing
    added, nothing removed, none counted as resolved or new."""
    db_path = _seed(tmp_path, previous="old_twin")
    client, engine = _client(db_path)
    try:
        body = client.get("/api/compare", params={"a": CURR_TS.isoformat(), "b": PREV_TS.isoformat()}).json()
        for key in ("added_findings", "removed_findings"):
            assert not [f for f in body[key] if f["title"] in OPENAPI_TITLES], (key, body[key])
        trend = client.get("/api/trends").json()
        for key in ("new_findings_sample", "resolved_findings_sample"):
            assert not [f for f in trend[key] if f["title"] in OPENAPI_TITLES], (key, trend[key])
    finally:
        engine.dispose()


# ---------------------------------------------------------------------------
# surface 2: the rendered reports (HTML, DOCX, Markdown, JSON), read back from their own files
# ---------------------------------------------------------------------------

class _Rows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self._cur, self._cell = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._cur = []
        elif tag in ("td", "th") and self._cur is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cur is not None and self._cell is not None:
            self._cur.append(re.sub(r"\s+", " ", "".join(self._cell)).strip())
            self._cell = None
        elif tag == "tr" and self._cur is not None:
            self.rows.append(self._cur)
            self._cur = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def _render(tmp_path, monkeypatch, rows=None):
    from quirk.reports.writer import write_reports

    monkeypatch.setattr("quirk.reports.writer.render_pdf_report", lambda html_path, pdf_path: False)
    out = tmp_path / "out"
    out.mkdir()
    db = str(out / "t.db")
    init_db(db)
    rows = rows if rows is not None else (_new_rows() + [_fuzz_creds()])
    findings = derive_report_findings(rows)
    cfg = SimpleNamespace(
        output=SimpleNamespace(directory=str(out), db_path=db),
        assessment=SimpleNamespace(name="278-04", report_owner="T", data_classification="Internal",
                                   timezone="UTC"),
        intelligence=SimpleNamespace(profile="balanced", calibration_overrides=None),
    )
    write_reports(cfg, rows, findings)
    return out


def _table_rows_html(path):
    parser = _Rows()
    parser.feed(open(path, encoding="utf-8").read())
    return parser.rows


def _as_found(cells_list, columns):
    """Rows (list of cell texts) -> dicts, for rows whose cells carry one of our titles."""
    found = []
    for cells in cells_list:
        d = dict(zip(columns, cells))
        if d.get("title") in OPENAPI_TITLES or d.get("title") == HTTP_CREDS:
            found.append(d)
    return found


def test_rendered_reports_show_both_findings_once(tmp_path, monkeypatch):
    out = _render(tmp_path, monkeypatch)

    # findings JSON: the exporter's own field values
    data = json.loads(open(glob.glob(str(out / "findings-*.json"))[0], encoding="utf-8").read())
    _check("findings.json", _pairs(data))
    assert all(f["quantum_risk"] == "" for f in data if f["title"] in OPENAPI_TITLES)

    # Technical markdown: the Findings table row, split into its own cells
    md = open(glob.glob(str(out / "technical-findings-*.md"))[0], encoding="utf-8").read()
    findings_section = md.split("## Findings", 1)[1].split("\n## ", 1)[0]
    md_rows = [[c.strip() for c in ln.strip().strip("|").split(" | ")]
               for ln in findings_section.splitlines() if ln.startswith("| ") and "---" not in ln]
    cols = ["severity", "host", "port", "title", "description", "quantum_risk", "recommendation"]
    found = _as_found(md_rows, cols)
    _check("technical.md", found)
    # no quantum-risk sentence in the Quantum Risk cell of either OPENAPI row
    assert all(f["quantum_risk"] == "" for f in found if f["title"] in OPENAPI_TITLES), found
    # the Service Inventory prints the row's own host and port
    inv = md.split("## Service Inventory", 1)[1].split("\n## ", 1)[0]
    assert f"| {HOST} | {PORT} | OPENAPI | plaintext_server |" in inv
    assert f"| {HOST} | {PORT} | OPENAPI | unauthenticated_operations |" in inv

    # HTML: both findings tables, read from their own cells. "Top Findings" has four cells
    # (severity, title, host:port, description); "All Findings" has seven (severity, title, host,
    # port, description, recommendation, quantum risk).
    html_path = glob.glob(str(out / "report-*.html"))[0]
    rows = _table_rows_html(html_path)
    top = [r for r in rows if len(r) == 4 and r[1] in OPENAPI_TITLES + (HTTP_CREDS,)]
    _check("report.html top findings", [{"severity": r[0], "title": r[1], "host": r[2].rsplit(":", 1)[0],
                                          "port": r[2].rsplit(":", 1)[1], "description": None} for r in top])
    full = [r for r in rows if len(r) == 7 and r[1] in OPENAPI_TITLES + (HTTP_CREDS,)]
    _check("report.html all findings", [{"severity": r[0], "title": r[1], "host": r[2], "port": r[3],
                                          "description": r[4], "quantum_risk": r[6].replace("Quantum Risk:", "").strip()}
                                         for r in full])
    assert all(r[6].replace("Quantum Risk:", "").strip() == "" for r in full if r[1] in OPENAPI_TITLES), full
    medium = [r for r in full if r[1] == TITLE_OPENAPI_UNAUTH][0]
    assert "for 3 operations" in medium[4] and "GET /a" in medium[4], medium
    text = open(html_path, encoding="utf-8").read()
    assert HTTP_CREDS not in text
    # the markup in the operation path is escaped, never live
    assert "<script>alert(1)" not in text
    # the description keeps its meaning after the sanitiser (it strips anything shaped like a URL scheme)
    high = [r for r in full if r[1] == TITLE_OPENAPI_PLAINTEXT][0]
    assert "lists a plain-HTTP server at api.example.com:8080" in high[4], high
    assert "to the HTTPS scheme" in high[5], high
    # Endpoint Inventory rows of the three OPENAPI rows
    inv_rows = [r for r in rows if r[:3] == [HOST, str(PORT), "OPENAPI"]]
    assert len(inv_rows) == 3, inv_rows  # security scheme, plaintext server, unauthenticated operations

    # DOCX: its own tables
    from docx import Document

    doc = Document(glob.glob(str(out / "report-*.docx"))[0])
    cells = [[c.text for c in r.cells] for t in doc.tables for r in t.rows]
    docx_found = []
    for r in cells:
        if len(r) == 7 and r[1] in OPENAPI_TITLES + (HTTP_CREDS,):  # Severity, Title, Host, Port, ...
            docx_found.append({"severity": r[0], "title": r[1], "host": r[2], "port": r[3],
                               "description": r[4], "quantum_risk": r[6]})
    _check("report.docx", docx_found)
    assert all(f["quantum_risk"] == "" for f in docx_found if f["title"] in OPENAPI_TITLES), docx_found
    # DOCX holds plain text (markup is inert there); a cell with an operation path has no line break or pipe
    assert any("DELETE /c" in c for r in cells for c in r), "the operation list must reach the DOCX"
    assert all("\n" not in c and "|" not in c for r in cells for c in r if "DELETE /c" in c)

    # Executive summary: the counts it prints (HIGH 1, MEDIUM 1: no http_creds finding beside the spec)
    ex = open(glob.glob(str(out / "executive-summary-*.md"))[0], encoding="utf-8").read()
    assert "- **HIGH:** 1" in ex and "- **MEDIUM:** 1" in ex and "- **CRITICAL:** 0" in ex, ex
    assert QUANTUM_SENTENCE not in ex


# ---------------------------------------------------------------------------
# D-51: no userinfo of an old row on any surface that lists endpoints or hosts
# ---------------------------------------------------------------------------

def _no_sentinel(label, text):
    assert "zpw9" not in text and "zuser" not in text, f"{label}: userinfo of a stored OPENAPI row is shown"


def test_sentinel_in_a_stored_row_reaches_no_report_format(tmp_path, monkeypatch):
    rows = (_new_rows() + [_fuzz_creds()]
            + [r for r in _old_twin(CURR_RUN, CURR_TS, userinfo=SENTINEL)])
    for r in rows[-5:]:
        r.host = r.host.replace(HOST, "old.example.com")
    out = _render(tmp_path, monkeypatch, rows)
    names = sorted(p for p in glob.glob(str(out / "*")) if not p.endswith(".db"))
    assert len(names) >= 8, names
    for path in names:
        if path.endswith(".docx"):
            from docx import Document

            doc = Document(path)
            text = "\n".join([p.text for p in doc.paragraphs]
                            + [c.text for t in doc.tables for r in t.rows for c in r.cells])
        elif path.endswith((".md", ".json", ".html", ".xml")):
            text = open(path, encoding="utf-8").read()
        else:
            continue
        _no_sentinel(path.rsplit("/", 1)[-1], text)
    # the host still shows, without the userinfo, in the Service Inventory and the Endpoint Inventory
    md = open(glob.glob(str(out / "technical-findings-*.md"))[0], encoding="utf-8").read()
    assert "| old.example.com:8080 | 80 | OPENAPI | plaintext_server |" in md
    html = open(glob.glob(str(out / "report-*.html"))[0], encoding="utf-8").read()
    assert "old.example.com:8080" in html


def test_sentinel_in_a_stored_row_reaches_no_api_response_or_export(tmp_path, monkeypatch):
    db_path = _seed(tmp_path, previous="old_twin", sentinel=True)
    client, engine = _client(db_path)
    seen = {}
    try:
        paths = ["/api/scan/latest", "/api/scans", "/api/exposure-map", "/api/trends", "/api/trends/timeline",
                 "/api/merge/latest", "/api/hardware/fleet", "/api/hardware/drift", "/api/hardware/vendor-trends",
                 "/api/sensor/registry", "/api/reports/latest/manifest",
                 f"/api/compare?a={CURR_TS.isoformat()}&b={PREV_TS.isoformat()}",
                 f"/api/compare?a={PREV_TS.isoformat()}&b={CURR_TS.isoformat()}"]
        for path in paths:
            resp = client.get(path)
            seen[path] = resp.status_code
            _no_sentinel(path, resp.text)
        # every GET route that takes no path parameter answers without echoing the userinfo either
        routes = [r.path for r in client.app.routes
                  if "GET" in (getattr(r, "methods", None) or ()) and "{" not in r.path
                  and r.path.startswith("/api/") and r.path not in paths]
        for path in routes:
            resp = client.get(path)
            seen[path] = resp.status_code
            _no_sentinel(path, resp.text)
        listing = client.get("/api/scans").json()
        assert listing, "the sessions listing must hold the scans"
        compare = client.get("/api/compare", params={"a": CURR_TS.isoformat(), "b": PREV_TS.isoformat()}).json()
        shown = set(compare["endpoints_only_in_a"]) | set(compare["endpoints_only_in_b"])
        assert shown, compare
        assert "old.example.com" in shown, shown  # the host stays, without its userinfo or port
    finally:
        engine.dispose()
    assert seen["/api/scan/latest"] == 200 and seen["/api/scans"] == 200


def test_sentinel_in_a_stored_row_is_not_rewritten(tmp_path):
    db_path = _seed(tmp_path, previous="old_twin", sentinel=True)
    with get_session(db_path) as db:
        stored = {r.host for r in db.query(CryptoEndpoint).filter(CryptoEndpoint.protocol == "OPENAPI").all()}
    assert any(h.startswith(SENTINEL) for h in stored), stored


def test_session_target_fallback_and_compare_hosts_show_no_userinfo(tmp_path):
    db_path = _seed(tmp_path, previous="old_twin", sentinel=True)
    client, engine = _client(db_path)
    try:
        sessions = client.get("/api/scans").json()
        blob = json.dumps(sessions)
        _no_sentinel("/api/scans", blob)
        assert "old.example.com:8080" in blob or "api.example.com:8080" in blob, sessions
        compare = client.get("/api/compare", params={"a": CURR_TS.isoformat(), "b": PREV_TS.isoformat()}).json()
        _no_sentinel("/api/compare", json.dumps(compare))
    finally:
        engine.dispose()
