"""Phase 278-09b D-59: every endpoint row carries a naive UTC ``scanned_at``.

``rest_fuzzer._now_utc()`` returned an aware time while every other scanner writes
naive UTC. Since the fuzz rows join the final endpoint list (D-55), the report
writer's ``max()`` over ``scanned_at`` raised ``TypeError`` and a finished scan
wrote no report, findings JSON or score. These tests run the whole
``run_scan.main`` with the REAL fuzzer against a loopback server, and with a stub
scanner that returns an aware non-UTC time.
"""
from __future__ import annotations

import glob
import http.server
import os
import sys
import threading
from datetime import datetime, timedelta, timezone

import pytest

import run_scan
from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.scoring import compute_readiness_score
from quirk.models import CryptoEndpoint
from quirk.scanner import openapi_scanner, rest_fuzzer

from tests.test_fuzz_cli_findings_278 import Scan


class _Handler(http.server.BaseHTTPRequestHandler):
    def _answer(self):
        body = b"{}"
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = _answer

    def log_message(self, *a):  # keep the test output quiet
        pass


@pytest.fixture()
def loopback_server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        yield srv.server_address[1]
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(5)


class RealFuzzScan(Scan):
    """``run_scan.main`` with the real ``run_fuzz_scan``; only the target URL is the test's."""

    def run_real(self, port):
        mp = self.monkeypatch
        mp.setattr(openapi_scanner, "OPENAPI_AVAILABLE", True)
        real = rest_fuzzer.run_fuzz_scan
        self.fuzz_calls = 0

        def wrapper(*, spec_dict, base_url, **kw):
            self.fuzz_calls += 1
            kw.update(prompt_fn=lambda _p: "CONFIRM", is_tty=True)
            return real(spec_dict=spec_dict, base_url=f"http://127.0.0.1:{port}", **kw)

        mp.setattr("quirk.scanner.rest_fuzzer.run_fuzz_scan", wrapper)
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
        mp.setattr(sys, "argv", ["run_scan.py", "--config", str(self.cfg_path), "--fuzz",
                                 "--fuzz-budget", "4", "--quiet", "--db-path", str(self.db)])
        try:
            run_scan.main()
        except SystemExit as exc:
            if exc.code not in (None, 0):
                raise
        self.seen = seen
        return seen


def _out_files(tmp_path):
    return sorted(os.path.basename(p) for p in glob.glob(str(tmp_path / "out" / "*")))


def test_real_fuzzer_scan_writes_every_report_and_the_cli_score_equals_the_dashboards(
        tmp_path, monkeypatch, loopback_server):
    scan = RealFuzzScan(tmp_path, monkeypatch, True, [f"http://127.0.0.1:{loopback_server}"])
    seen = scan.run_real(loopback_server)
    assert scan.fuzz_calls == 1
    fuzz = [e for e in seen["endpoints"] if e.protocol == "REST_FUZZ"]
    assert fuzz, "the real fuzzer must have produced rows"
    # every row on the way to the writer is naive
    assert all(e.scanned_at is None or e.scanned_at.tzinfo is None for e in seen["endpoints"])
    files = _out_files(tmp_path)
    for prefix in ("findings-", "report-", "technical-"):
        assert any(f.startswith(prefix) for f in files), (prefix, files)
    assert any(f.endswith(".html") for f in files), files
    assert any(f.endswith(".docx") for f in files), files
    assert "score" in seen, "the readiness score was never computed"
    stored = scan.stored()
    web_items = derive_dashboard_finding_items(stored)
    evidence = build_evidence_summary(stored, [i.model_dump() for i in web_items])
    web_score = compute_readiness_score(evidence, profile="balanced")
    assert seen["score"]["score"] == web_score["score"]
    assert seen["score"]["rating"] == web_score["rating"]


def test_an_aware_non_utc_scanned_at_is_converted_not_stripped(tmp_path, monkeypatch):
    """A scanner that returns +05:00 wall time: the stored instant is the UTC one."""
    zone = timezone(timedelta(hours=5))
    aware = datetime(2026, 12, 28, 15, 30, 0, tzinfo=zone)   # 10:30 UTC

    def rows():
        return [CryptoEndpoint(host="fz-hsts.example", port=443, protocol="REST_FUZZ",
                               service_detail="hsts_missing", severity="MEDIUM",
                               tls_enum_notes="rest_fuzz_observed:https", scanned_at=aware)]

    scan = Scan(tmp_path, monkeypatch, True, ["https://api.example.com"], rows_factory=rows)
    seen = scan.run()
    row = next(e for e in seen["endpoints"] if e.protocol == "REST_FUZZ")
    assert row.scanned_at == datetime(2026, 12, 28, 10, 30, 0)
    assert row.scanned_at.tzinfo is None
    assert "score" in seen
    assert any(f.startswith("findings-") for f in _out_files(tmp_path))
    stored = next(r for r in scan.stored() if r.protocol == "REST_FUZZ")
    assert stored.scanned_at == datetime(2026, 12, 28, 10, 30, 0)


def test_stamp_scan_session_handles_naive_none_and_aware():
    naive = datetime(2026, 1, 2, 3, 4, 5)
    eps = [
        CryptoEndpoint(host="a", port=1, protocol="TLS", scanned_at=naive),
        CryptoEndpoint(host="b", port=1, protocol="TLS", scanned_at=None),
        CryptoEndpoint(host="c", port=1, protocol="TLS",
                       scanned_at=datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)),
        CryptoEndpoint(host="d", port=1, protocol="TLS",
                       scanned_at=datetime(2026, 1, 2, 8, 4, 5, tzinfo=timezone(timedelta(hours=5)))),
    ]
    run_scan._stamp_scan_session(eps, "run-1")
    assert eps[0].scanned_at == naive
    assert eps[1].scanned_at is not None and eps[1].scanned_at.tzinfo is None
    assert eps[2].scanned_at == naive and eps[2].scanned_at.tzinfo is None
    assert eps[3].scanned_at == datetime(2026, 1, 2, 3, 4, 5)
    assert max(e.scanned_at for e in eps)  # comparable


def test_the_fuzzer_itself_writes_naive_utc():
    now = rest_fuzzer._now_utc()
    assert now.tzinfo is None
    assert abs((datetime.now(timezone.utc).replace(tzinfo=None) - now).total_seconds()) < 5
