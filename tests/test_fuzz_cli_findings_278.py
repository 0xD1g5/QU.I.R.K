"""Phase 278-04 D-55: REST fuzz rows reach the CLI's final endpoint list.

``run_scan.main`` flushed the fuzzer's rows to the database but never added them
to the final ``endpoints`` list, so the CLI report, its score, the CBOM input and
the exports missed every REST fuzz finding that the dashboard (which reads the
database) showed. These tests run the whole ``main`` with a stubbed fuzzer and no
network, with and without a database path, and compare with the dashboard.
"""
from __future__ import annotations

import socket
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import pytest
import yaml
from sqlalchemy.exc import OperationalError

import run_scan
from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
from quirk.db import get_session, init_db
from quirk.engine.findings_evaluator import (
    TITLE_OPENAPI_PLAINTEXT,
    derive_report_findings,
)
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.scoring import compute_readiness_score
from quirk.models import CryptoEndpoint, ScanCheckpoint
from quirk.scanner import openapi_scanner

MARK = "rest_fuzz_observed:"
HTTP_CREDS = ("Spec sends authenticated requests to a plaintext HTTP server "
              "(declared in the spec, not tested)")
ALG = "JWT algorithm confusion: server accepted a forged HS256 token"
CIPHER = "Weak TLS cipher suites accepted"
LEGACY = "Legacy TLS versions allowed (TLS 1.0/1.1)"
HSTS = "HSTS header missing on HTTPS API"


def _fuzz_rows(when=None):
    """One row of every kind that raises a finding, on five hosts, plus an INFO row."""
    def row(host, kind, sev, notes=None):
        return CryptoEndpoint(host=host, port=443, protocol="REST_FUZZ", service_detail=kind,
                              severity=sev, tls_enum_notes=notes, scanned_at=when)
    return [
        row("fz-alg.example", "alg_confusion", "CRITICAL", MARK + "control=401;forged=200"),
        row("fz-cipher.example", "cipher_weak", "HIGH", MARK + "negotiated=ECDHE-RSA-NULL-SHA"),
        row("fz-legacy.example", "tls_downgrade_accepted", "LOW", MARK + "accepted=TLSv1"),
        row("fz-hsts.example", "hsts_missing", "MEDIUM", MARK + "https"),
        row("fz-creds.example", "http_creds", "MEDIUM"),
        row("fz-info.example", "probe_skipped", "INFO"),
    ]


def _spec(servers):
    return {"openapi": "3.0.3", "info": {"title": "t", "version": "1"},
            "servers": [{"url": s} for s in servers],
            "paths": {"/a": {"get": {}}},
            "components": {"securitySchemes": {"k": {"type": "apiKey"}}}}


class Scan:
    """One whole ``run_scan.main`` against a stub fuzzer; what it saw is kept here."""

    def __init__(self, tmp_path, monkeypatch, with_db, servers, rows_factory=_fuzz_rows):
        self.tmp_path, self.monkeypatch, self.with_db = tmp_path, monkeypatch, with_db
        self.fuzz_calls = 0
        self.rows_factory = rows_factory
        repo = Path(run_scan.__file__).resolve().parent
        cfg = yaml.safe_load((repo / "quirk" / "config_template.yaml").read_text(encoding="utf-8"))
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        closed = sock.getsockname()[1]
        sock.close()
        spec = tmp_path / "spec.yaml"
        spec.write_text(yaml.safe_dump(_spec(servers)), encoding="utf-8")
        self.db = tmp_path / "quirk.db"
        cfg["output"] = {"directory": str(tmp_path / "out"), "db_path": str(self.db) if with_db else ""}
        cfg["targets"] = {"include_ips": [], "fqdns": ["127.0.0.1"], "cidrs": [], "exclude_ips": []}
        cfg["scan"]["ports_tls"] = [closed]
        cfg["scan"]["timeout_seconds"] = 1
        cfg["scan"]["openapi_spec_path"] = str(spec)
        cfg["security"] = {"allow_internal_targets": True}
        for key in list(cfg["connectors"]):
            if key.startswith("enable_"):
                cfg["connectors"][key] = False
        self.cfg_path = tmp_path / "config.yaml"
        self.cfg_path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
        if with_db:
            init_db(str(self.db))

    def run(self, extra=()):
        mp = self.monkeypatch
        mp.setattr(openapi_scanner, "OPENAPI_AVAILABLE", True)

        def stub(*a, **k):
            self.fuzz_calls += 1
            return self.rows_factory()

        mp.setattr("quirk.scanner.rest_fuzzer.run_fuzz_scan", stub)
        mp.setattr(run_scan, "_fuzz_requires_interactive_refusal", lambda *a, **k: False)
        seen = {}
        real_derive = run_scan.derive_report_findings

        def spy(endpoints, cfg_=None):
            seen["endpoints"] = list(endpoints)
            seen["findings"] = real_derive(endpoints, cfg_)
            return seen["findings"]

        mp.setattr(run_scan, "derive_report_findings", spy)
        import quirk.reports.writer as writer
        real_score = writer.compute_readiness_score

        def score_spy(*a, **k):
            seen["score"] = real_score(*a, **k)
            return seen["score"]

        mp.setattr(writer, "compute_readiness_score", score_spy)
        mp.chdir(self.tmp_path)
        argv = ["run_scan.py", "--config", str(self.cfg_path), "--fuzz", "--quiet", *extra]
        if self.with_db:
            argv += ["--db-path", str(self.db)]
        mp.setattr(sys, "argv", argv)
        try:
            run_scan.main()
        except SystemExit as exc:
            if exc.code not in (None, 0):
                raise
        except OperationalError:
            if self.with_db:
                raise
        self.seen = seen
        return seen

    def stored(self):
        with get_session(str(self.db)) as session:
            rows = session.query(CryptoEndpoint).all()
            session.expunge_all()
        return rows


def _key(f):
    return (f["host"], f["port"], f["title"], f["severity"], f["description"])


def _dkey(i):
    return (i.host, i.port, i.title, i.severity, i.description)


FUZZ_TITLES = {ALG: "CRITICAL", CIPHER: "HIGH", LEGACY: "LOW", HSTS: "MEDIUM", HTTP_CREDS: "MEDIUM"}


@pytest.mark.parametrize("with_db", [True, False])
def test_every_fuzz_kind_that_raises_a_finding_is_in_the_cli_findings(tmp_path, monkeypatch, with_db):
    scan = Scan(tmp_path, monkeypatch, with_db, ["https://api.example.com"])
    seen = scan.run()
    assert scan.fuzz_calls == 1
    fuzz_in_list = [e for e in seen["endpoints"] if e.protocol == "REST_FUZZ"]
    assert len(fuzz_in_list) == 6
    got = {f["title"]: f["severity"] for f in seen["findings"] if f["host"].startswith("fz-")}
    assert got == FUZZ_TITLES
    # the INFO row raises nothing
    assert not [f for f in seen["findings"] if f["host"] == "fz-info.example"]


def test_cli_findings_equal_the_dashboards_by_field_and_the_scores_are_equal(tmp_path, monkeypatch):
    scan = Scan(tmp_path, monkeypatch, True, ["https://api.example.com"])
    seen = scan.run()
    stored = scan.stored()
    cli = sorted(_key(f) for f in seen["findings"])
    web_items = derive_dashboard_finding_items(stored)
    web = sorted(_dkey(i) for i in web_items)
    assert cli == web
    assert any(f["host"] == "fz-alg.example" for f in seen["findings"])
    evidence = build_evidence_summary(stored, [i.model_dump() for i in web_items])
    web_score = compute_readiness_score(evidence, profile="balanced")
    assert seen["score"]["score"] == web_score["score"]
    assert seen["score"]["rating"] == web_score["rating"]


def test_no_fuzz_row_is_stored_twice(tmp_path, monkeypatch):
    scan = Scan(tmp_path, monkeypatch, True, ["https://api.example.com"])
    scan.run()
    stored = [r for r in scan.stored() if r.protocol == "REST_FUZZ"]
    assert len(stored) == 6
    assert len({(r.host, r.port, r.service_detail) for r in stored}) == 6
    ids = [r.id for r in scan.stored()]
    assert len(ids) == len(set(ids))


def test_http_creds_is_still_suppressed_beside_an_openapi_plaintext_row(tmp_path, monkeypatch):
    scan = Scan(tmp_path, monkeypatch, True, ["http://api.example.com:8080"])
    seen = scan.run()
    titles = [f["title"] for f in seen["findings"]]
    assert titles.count(TITLE_OPENAPI_PLAINTEXT) == 1
    assert HTTP_CREDS not in titles
    # the other four kinds are not affected by the suppression
    for t in (ALG, CIPHER, LEGACY, HSTS):
        assert t in titles
    web = [i.title for i in derive_dashboard_finding_items(scan.stored())]
    assert web.count(TITLE_OPENAPI_PLAINTEXT) == 1 and HTTP_CREDS not in web
    assert sorted(_key(f) for f in seen["findings"]) == sorted(_dkey(i) for i in derive_dashboard_finding_items(scan.stored()))


def test_no_fuzz_flag_adds_nothing(tmp_path, monkeypatch):
    scan = Scan(tmp_path, monkeypatch, True, ["https://api.example.com"], rows_factory=lambda: [])
    seen = scan.run()
    assert not [e for e in seen["endpoints"] if e.protocol == "REST_FUZZ"]


def test_resumed_scan_keeps_the_fuzz_findings(tmp_path, monkeypatch):
    """A resume that skips the completed api stage reloads the fuzz rows from the database."""
    scan = Scan(tmp_path, monkeypatch, True, ["https://api.example.com"])
    first = scan.run()
    first_keys = sorted(_key(f) for f in first["findings"])
    stored = scan.stored()
    run_id = next(r.scan_run_id for r in stored if r.scan_run_id)
    when = datetime.fromisoformat(run_id).replace(tzinfo=None)
    con = sqlite3.connect(str(scan.db))
    try:
        # the resume reader loads rows scanned within one second of the run id
        con.execute("UPDATE crypto_endpoints SET scanned_at = ? WHERE scan_run_id = ?",
                    (when.isoformat(sep=" "), run_id))
        con.execute("DELETE FROM scan_checkpoints WHERE scan_run_id = ? AND stage = 'reports'", (run_id,))
        con.commit()
        stages = {r[0] for r in con.execute(
            "SELECT stage FROM scan_checkpoints WHERE scan_run_id = ? AND status IN ('completed','partial')",
            (run_id,))}
    finally:
        con.close()
    assert "api" in stages, stages
    scan.fuzz_calls = 0
    second = scan.run(extra=("--resume-scan-id", run_id))
    assert scan.fuzz_calls == 0, "the api stage was completed: the fuzzer must not run again"
    fuzz_rows = [e for e in second["endpoints"] if e.protocol == "REST_FUZZ"]
    assert len(fuzz_rows) == 6
    assert sorted(_key(f) for f in second["findings"] if f["host"].startswith("fz-")) == \
        sorted(k for k in first_keys if k[0].startswith("fz-"))
    # still stored once
    assert len([r for r in scan.stored() if r.protocol == "REST_FUZZ"]) == 6
