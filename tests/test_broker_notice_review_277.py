"""Phase 277 review WR-02 / WR-03 (D-40): a notice says only what holds on its path.

* Early end (no host has an open port): the scan ends before the broker check, so
  advising "name it in connectors.broker_targets" is wrong for a host that is already
  named and changes nothing for one that is not.
* Resumed scan: the open-port list of the interrupted run was not kept (TLS and SSH
  candidates live in memory until the TLS stage flushes), so "No open port was found"
  is false; what holds is "no open port is on record".

The printed line, the stored phase detail, the report finding and the dashboard finding
all read the one text built by ``run_scan._broker_not_probed_text``.
"""
from __future__ import annotations

import logging
from types import SimpleNamespace

import run_scan
from quirk.engine.findings_evaluator import derive_report_findings

from tests.test_broker_host_derivation_277 import (  # noqa: F401
    _broker_rows, _nmap, _notice_rows, _Plain, NOTICE_TITLE,
)

NAMED_ADVICE = "name it in connectors.broker_targets"


def test_early_end_text_does_not_advise_naming_and_says_the_scan_ended_before_the_broker_check():
    text = run_scan._broker_not_probed_text(["10.0.0.9"], "early")
    assert NAMED_ADVICE not in text
    assert "No open port was found" not in text
    assert "ended before the broker check" in text
    assert "connectors.broker_targets was not probed either" in text
    assert "scan.ports_tls" in text


def test_resumed_text_says_no_open_port_is_on_record_not_that_none_was_found():
    text = run_scan._broker_not_probed_text(["10.0.0.9"], "resumed")
    assert "No open port was found" not in text
    assert "No open port is on record" in text and "resumed scan" in text


def test_the_ordinary_text_is_unchanged():
    assert run_scan._broker_not_probed_text(["b.test"]) == (
        "1 target host(s) were not probed for message brokers: b.test. No open port was "
        "found on them among the ports this scan checked, so the broker scanner did not "
        "contact them. To probe a broker-only host, name it in connectors.broker_targets "
        "(host, or host:port for a non-default port)."
    )


def test_early_end_with_a_named_host_prints_and_stores_the_same_text(caplog):
    rows = []
    rec = SimpleNamespace(
        skip=lambda reason, detail: rows.append((reason, detail)) or object(),
        record_skipped=lambda *a: None)
    log = logging.getLogger("wr02")
    cfg = SimpleNamespace(connectors=SimpleNamespace(enable_broker=True, broker_targets=["10.0.0.9:9093"]))
    printed = []
    log.warning = lambda m, *a: printed.append(m)
    orig = (run_scan._broker_missing_extra, run_scan._flush_scan_phase_records)
    run_scan._broker_missing_extra = lambda *a: False
    run_scan._flush_scan_phase_records = lambda *a: None
    try:
        notice = run_scan._record_nothing_open_end(cfg, rec, None, "s", ["10.0.0.9"], log)
    finally:
        run_scan._broker_missing_extra, run_scan._flush_scan_phase_records = orig
    expected = run_scan._broker_not_probed_text(["10.0.0.9"], "early")
    assert printed == [expected] and rows == [("no-eligible-targets", expected)]
    assert notice.scan_error == expected and NAMED_ADVICE not in expected


def test_early_end_through_main_stores_the_early_text(tmp_path, monkeypatch, capsys):
    s = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test"], up={"a.test", "b.test"},
              broker_targets=["a.test"])
    expected = run_scan._broker_not_probed_text(["a.test", "b.test"], "early")
    assert _broker_rows(s)[0]["detail"] == expected
    assert expected in capsys.readouterr().out.replace("\n", " ")
    assert NAMED_ADVICE not in expected


def test_resumed_scan_names_hosts_with_the_resumed_text_in_every_surface(tmp_path, monkeypatch):
    with _Plain("kafka") as kafka:
        routes = {("a.test", 9092): kafka.port}
        first = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test"], up={"a.test", "b.test"},
                      open_ports=[("a.test", 9092)], routes=routes)
        run_id = _broker_rows(first)[0]["scan_run_id"]
        # An interrupted run: the inventory stage is complete, nothing after it is.
        import sqlite3
        with sqlite3.connect(first.db) as con:
            assert con.execute(
                "SELECT count(*) FROM scan_checkpoints WHERE scan_run_id=? AND stage='inventory'",
                (run_id,)).fetchone()[0] >= 1
            con.execute(
                "DELETE FROM scan_checkpoints WHERE scan_run_id=? AND stage<>'inventory'", (run_id,))
        second = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test"], up={"a.test", "b.test"},
                       open_ports=[("a.test", 9092)], routes=routes,
                       argv_extra=("--resume-scan-id", run_id))
    expected = run_scan._broker_not_probed_text(["b.test"], "resumed")
    notice = _notice_rows(second)
    assert notice and notice[-1][4] == expected
    # the findings read the stored text (the database also holds the first run's row)
    from quirk.models import CryptoEndpoint
    from tests.test_broker_host_derivation_277 import derive_dashboard_finding_items

    stored = CryptoEndpoint(host=notice[-1][0], port=notice[-1][1], protocol=notice[-1][2],
                            scan_error_category=notice[-1][3], scan_error=notice[-1][4])
    assert [f["description"] for f in derive_report_findings([stored]) if f["title"] == NOTICE_TITLE] == [expected]
    assert [f.description for f in derive_dashboard_finding_items([stored]) if f.title == NOTICE_TITLE] == [expected]


def test_the_finding_description_is_the_stored_text():
    row = run_scan._build_broker_not_probed_advisory(["x.test"], "resumed")
    found = [f for f in derive_report_findings([row]) if f["title"] == NOTICE_TITLE]
    assert found and found[0]["description"] == run_scan._broker_not_probed_text(["x.test"], "resumed")
