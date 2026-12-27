"""CLI tests for quirk.cli.ticket_cmd — Phase 104 TICKET-01, Phase 105 TICKET-02.

Covers:
  1. Missing [tickets] extra → advisory to stderr + exit 2 (no ImportError traceback)
  2. No findings file in output dir → exit 2
  3. --input flag reads specified file (mocked dispatch confirms file is read)
  4. Missing ticketing config → exit 2
  5. Happy path — all dispatched → exit 0
  6. --backend servicenow dispatches through ServiceNowChannel
  7. --backend servicenow with missing servicenow block → exit 2
  8. Default (no --backend) routes to JiraChannel (regression)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from quirk.cli.ticket_cmd import run_ticket


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A-05: every test runs against a tmp QUIRK_DB_PATH, never the canonical DB."""
    db = tmp_path / "q.db"
    monkeypatch.setenv("QUIRK_DB_PATH", str(db))
    return db


# ---------------------------------------------------------------------------
# Test 1: missing [tickets] extra
# ---------------------------------------------------------------------------


def test_missing_extra_advisory(capsys: pytest.CaptureFixture) -> None:
    """When [tickets] is not installed, exit 2 and emit pip-install advisory."""
    with patch("quirk.cli.ticket_cmd.is_extra_available", return_value=False):
        with pytest.raises(SystemExit) as exc_info:
            run_ticket(["create"])
        assert exc_info.value.code == 2

    captured = capsys.readouterr()
    assert "pip install 'quirk-scanner[tickets]'" in captured.err


# ---------------------------------------------------------------------------
# Test 2: no findings file in output dir
# ---------------------------------------------------------------------------


def test_no_findings_file(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    """Empty output dir (no findings-*.json) → exit 2."""
    with patch("quirk.cli.ticket_cmd.is_extra_available", return_value=True):
        with pytest.raises(SystemExit) as exc_info:
            run_ticket(["create", "--output-dir", str(tmp_path)])
        assert exc_info.value.code == 2

    captured = capsys.readouterr()
    assert "no findings file" in captured.err.lower()


# ---------------------------------------------------------------------------
# Test 3: --input flag reads specified file
# ---------------------------------------------------------------------------


def test_input_flag(tmp_path: Path) -> None:
    """--input <path> reads the specified file; dispatch is called for each finding."""
    findings = [
        {"host": "example.com", "port": 443, "title": "Weak TLS", "severity": "high"},
        {"host": "other.com", "port": 8443, "title": "Expired Cert", "severity": "medium"},
    ]
    findings_file = tmp_path / "findings-20260525-120000.json"
    findings_file.write_text(json.dumps(findings), encoding="utf-8")

    mock_cfg = MagicMock()
    mock_cfg.jira = MagicMock()

    mock_channel = MagicMock()
    mock_channel.dispatch_finding.return_value = "ok"
    mock_db_ctx = MagicMock()
    mock_db_ctx.__enter__ = MagicMock(return_value=MagicMock())
    mock_db_ctx.__exit__ = MagicMock(return_value=False)

    with patch("quirk.cli.ticket_cmd.is_extra_available", return_value=True), \
         patch("quirk.cli.ticket_cmd.load_ticketing_config", return_value=mock_cfg), \
         patch("quirk.db.get_session", return_value=mock_db_ctx), \
         patch("quirk.ticketing.jira.JiraChannel", return_value=mock_channel):
        # Should complete without raising SystemExit
        try:
            run_ticket(["create", "--input", str(findings_file)])
        except SystemExit as e:
            pytest.fail(f"run_ticket raised SystemExit({e.code}) on happy path with --input")


# ---------------------------------------------------------------------------
# Test 4: missing ticketing config
# ---------------------------------------------------------------------------


def test_missing_config(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    """When load_ticketing_config() returns None, exit 2."""
    findings = [{"host": "h", "port": 443, "title": "T", "severity": "high"}]
    findings_file = tmp_path / "findings-20260525-120000.json"
    findings_file.write_text(json.dumps(findings), encoding="utf-8")

    with patch("quirk.cli.ticket_cmd.is_extra_available", return_value=True), \
         patch("quirk.cli.ticket_cmd.load_ticketing_config", return_value=None):
        with pytest.raises(SystemExit) as exc_info:
            run_ticket(["create", "--input", str(findings_file)])
        assert exc_info.value.code == 2

    captured = capsys.readouterr()
    assert "config" in captured.err.lower() or "QUIRK_CONFIG_PATH" in captured.err


# ---------------------------------------------------------------------------
# Test 5: happy path — all dispatched, exits 0
# ---------------------------------------------------------------------------


def test_exit_0_all_dispatched(tmp_path: Path) -> None:
    """Happy path: mocked JiraChannel.dispatch_finding; exits 0 (no SystemExit raised)."""
    findings = [
        {"host": "example.com", "port": 443, "title": "Weak TLS", "severity": "high"},
    ]
    findings_file = tmp_path / "findings-20260525-120000.json"
    findings_file.write_text(json.dumps(findings), encoding="utf-8")

    mock_cfg = MagicMock()
    mock_cfg.jira = MagicMock()

    mock_channel_instance = MagicMock()
    mock_channel_instance.dispatch_finding.return_value = "ok"
    mock_channel_cls = MagicMock(return_value=mock_channel_instance)

    mock_db = MagicMock()
    mock_db_ctx = MagicMock()
    mock_db_ctx.__enter__ = MagicMock(return_value=mock_db)
    mock_db_ctx.__exit__ = MagicMock(return_value=False)

    with patch("quirk.cli.ticket_cmd.is_extra_available", return_value=True), \
         patch("quirk.cli.ticket_cmd.load_ticketing_config", return_value=mock_cfg), \
         patch("quirk.db.get_session", return_value=mock_db_ctx), \
         patch("quirk.ticketing.jira.JiraChannel", mock_channel_cls):
        # Happy path should NOT raise SystemExit
        try:
            run_ticket(["create", "--input", str(findings_file)])
        except SystemExit as e:
            pytest.fail(f"Happy path raised SystemExit({e.code})")

    # dispatch_finding should have been called once per finding
    assert mock_channel_instance.dispatch_finding.call_count == len(findings)


# ---------------------------------------------------------------------------
# Test 6: --backend servicenow dispatches through ServiceNowChannel
# ---------------------------------------------------------------------------


def test_backend_servicenow(tmp_path: Path) -> None:
    """--backend servicenow constructs ServiceNowChannel and calls dispatch_finding per finding."""
    findings = [
        {"host": "example.com", "port": 443, "title": "Weak TLS", "severity": "high"},
        {"host": "other.com", "port": 8443, "title": "Expired Cert", "severity": "medium"},
    ]
    findings_file = tmp_path / "findings-20260525-120000.json"
    findings_file.write_text(json.dumps(findings), encoding="utf-8")

    mock_cfg = MagicMock()
    mock_cfg.jira = MagicMock()
    mock_cfg.servicenow = MagicMock()  # servicenow block is present

    mock_channel_instance = MagicMock()
    mock_channel_instance.dispatch_finding.return_value = "ok"
    mock_channel_cls = MagicMock(return_value=mock_channel_instance)

    mock_db = MagicMock()
    mock_db_ctx = MagicMock()
    mock_db_ctx.__enter__ = MagicMock(return_value=mock_db)
    mock_db_ctx.__exit__ = MagicMock(return_value=False)

    with patch("quirk.cli.ticket_cmd.is_extra_available", return_value=True), \
         patch("quirk.cli.ticket_cmd.load_ticketing_config", return_value=mock_cfg), \
         patch("quirk.db.get_session", return_value=mock_db_ctx), \
         patch("quirk.ticketing.servicenow.ServiceNowChannel", mock_channel_cls):
        try:
            run_ticket(["create", "--input", str(findings_file), "--backend", "servicenow"])
        except SystemExit as e:
            pytest.fail(f"--backend servicenow raised SystemExit({e.code}) on happy path")

    # ServiceNowChannel should have been constructed with cfg.servicenow
    mock_channel_cls.assert_called_once_with(mock_cfg.servicenow)
    # dispatch_finding should have been called once per finding
    assert mock_channel_instance.dispatch_finding.call_count == len(findings)


# ---------------------------------------------------------------------------
# Test 7: --backend servicenow with missing servicenow config block → exit 2
# ---------------------------------------------------------------------------


def test_backend_servicenow_missing_config(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    """--backend servicenow but cfg.servicenow is None → exit 2 with clear error."""
    findings = [{"host": "h", "port": 443, "title": "T", "severity": "high"}]
    findings_file = tmp_path / "findings-20260525-120000.json"
    findings_file.write_text(json.dumps(findings), encoding="utf-8")

    mock_cfg = MagicMock()
    mock_cfg.servicenow = None  # servicenow block is absent

    with patch("quirk.cli.ticket_cmd.is_extra_available", return_value=True), \
         patch("quirk.cli.ticket_cmd.load_ticketing_config", return_value=mock_cfg):
        with pytest.raises(SystemExit) as exc_info:
            run_ticket(["create", "--input", str(findings_file), "--backend", "servicenow"])
        assert exc_info.value.code == 2

    captured = capsys.readouterr()
    assert "servicenow" in captured.err.lower()
    assert "QUIRK_CONFIG_PATH" in captured.err


# ---------------------------------------------------------------------------
# Test 8: Default (no --backend) still routes to JiraChannel (regression)
# ---------------------------------------------------------------------------


def test_default_backend_uses_jira(tmp_path: Path) -> None:
    """No --backend flag → JiraChannel is constructed (backward-compat regression)."""
    findings = [
        {"host": "example.com", "port": 443, "title": "Weak TLS", "severity": "high"},
    ]
    findings_file = tmp_path / "findings-20260525-120000.json"
    findings_file.write_text(json.dumps(findings), encoding="utf-8")

    mock_cfg = MagicMock()
    mock_cfg.jira = MagicMock()
    mock_cfg.servicenow = MagicMock()  # present but must NOT be used

    mock_channel_instance = MagicMock()
    mock_channel_instance.dispatch_finding.return_value = "ok"
    mock_channel_cls = MagicMock(return_value=mock_channel_instance)

    mock_snow_cls = MagicMock()

    mock_db = MagicMock()
    mock_db_ctx = MagicMock()
    mock_db_ctx.__enter__ = MagicMock(return_value=mock_db)
    mock_db_ctx.__exit__ = MagicMock(return_value=False)

    with patch("quirk.cli.ticket_cmd.is_extra_available", return_value=True), \
         patch("quirk.cli.ticket_cmd.load_ticketing_config", return_value=mock_cfg), \
         patch("quirk.db.get_session", return_value=mock_db_ctx), \
         patch("quirk.ticketing.jira.JiraChannel", mock_channel_cls), \
         patch("quirk.ticketing.servicenow.ServiceNowChannel", mock_snow_cls):
        try:
            run_ticket(["create", "--input", str(findings_file)])
        except SystemExit as e:
            pytest.fail(f"Default backend raised SystemExit({e.code})")

    # JiraChannel must have been constructed with cfg.jira
    mock_channel_cls.assert_called_once_with(mock_cfg.jira)
    # ServiceNowChannel must NOT have been constructed
    mock_snow_cls.assert_not_called()


# ---------------------------------------------------------------------------
# Test 9: ServiceNowChannel init ValueError (SSRF) → correct error message (WR-02)
# ---------------------------------------------------------------------------


def test_servicenow_init_error_labelled_correctly(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    """ValueError from ServiceNowChannel.__init__ (SSRF) must produce 'ticketing backend init
    failed', NOT 'audit-row persistence failed' (WR-02 regression).
    """
    findings = [{"host": "h", "port": 443, "title": "T", "severity": "high"}]
    findings_file = tmp_path / "findings-20260525-120000.json"
    findings_file.write_text(json.dumps(findings), encoding="utf-8")

    mock_cfg = MagicMock()
    mock_cfg.servicenow = MagicMock()  # servicenow block present

    def _raising_init(cfg):
        raise ValueError("SSRF blocked (loopback) for ServiceNow URL")

    with patch("quirk.cli.ticket_cmd.is_extra_available", return_value=True), \
         patch("quirk.cli.ticket_cmd.load_ticketing_config", return_value=mock_cfg), \
         patch("quirk.ticketing.servicenow.ServiceNowChannel", side_effect=_raising_init):
        with pytest.raises(SystemExit) as exc_info:
            run_ticket(["create", "--input", str(findings_file), "--backend", "servicenow"])
        assert exc_info.value.code == 2

    captured = capsys.readouterr()
    assert "ticketing backend init failed" in captured.err, (
        f"Expected 'ticketing backend init failed' in stderr, got: {captured.err!r}"
    )
    assert "audit-row persistence" not in captured.err, (
        f"'audit-row persistence' must not appear for an init error: {captured.err!r}"
    )


# ---------------------------------------------------------------------------
# Phase 270 (TICKET-05 / TICKET-06): exit codes, one-line errors, init_db
# ---------------------------------------------------------------------------


def _setup(tmp_path: Path, n: int, name: str = "findings-20260525-120000.json") -> Path:
    findings = [
        {"host": f"h{i}.example.com", "port": 443, "title": f"T{i}", "severity": "high"}
        for i in range(n)
    ]
    f = tmp_path / name
    f.write_text(json.dumps(findings), encoding="utf-8")
    return f


def _run_with_statuses(tmp_path: Path, statuses, n=None):
    f = _setup(tmp_path, len(statuses) if n is None else n)
    cfg = MagicMock()
    cfg.jira = MagicMock()
    chan = MagicMock()
    chan.dispatch_finding.side_effect = list(statuses)
    ctx = MagicMock()
    ctx.__enter__ = MagicMock(return_value=MagicMock())
    ctx.__exit__ = MagicMock(return_value=False)
    with patch("quirk.cli.ticket_cmd.is_extra_available", return_value=True), \
         patch("quirk.cli.ticket_cmd.load_ticketing_config", return_value=cfg), \
         patch("quirk.db.get_session", return_value=ctx), \
         patch("quirk.ticketing.jira.JiraChannel", MagicMock(return_value=chan)):
        try:
            run_ticket(["create", "--input", str(f)])
        except SystemExit as e:
            return e.code
    return None


def test_exit_3_when_some_dispatches_failed(tmp_path, capsys) -> None:
    code = _run_with_statuses(tmp_path, ["ok", "failed", "ok"])
    assert code == 3
    cap = capsys.readouterr()
    assert "3 finding(s): 2 ok, 1 failed" in cap.out
    assert "integration_deliveries" in cap.err


def test_exit_2_when_every_dispatch_failed(tmp_path, capsys) -> None:
    code = _run_with_statuses(tmp_path, ["failed", "failed"])
    assert code == 2
    assert "0 ok, 2 failed" in capsys.readouterr().out


def test_exit_0_on_empty_findings(tmp_path, capsys) -> None:
    code = _run_with_statuses(tmp_path, [], n=0)
    assert code is None
    assert "0 finding(s): 0 ok, 0 failed" in capsys.readouterr().out


def _jira_cfg():
    from quirk.ticketing.config import JiraTicketingCfg

    cfg = MagicMock()
    cfg.jira = JiraTicketingCfg(
        jira_url="https://jira.example.com",
        jira_user_env="X_JIRA_USER",
        jira_token_env="X_JIRA_TOKEN",
        project_key="SEC",
    )
    return cfg


def _run_real_jira(tmp_path, side_effect):
    pytest.importorskip("jira")
    f = _setup(tmp_path, 1)
    ok_url = MagicMock()
    ok_url.ok = True
    with patch("quirk.cli.ticket_cmd.is_extra_available", return_value=True), \
         patch("quirk.cli.ticket_cmd.load_ticketing_config", return_value=_jira_cfg()), \
         patch("quirk.ticketing.jira.validate_external_url", return_value=ok_url), \
         patch("jira.JIRA", side_effect=side_effect):
        with pytest.raises(SystemExit) as ei:
            run_ticket(["create", "--input", str(f)])
    return ei.value.code


def test_unreachable_backend_one_error_line_no_traceback(tmp_path, capsys) -> None:
    import requests

    code = _run_real_jira(tmp_path, requests.exceptions.ConnectionError("refused"))
    assert code == 2
    err = capsys.readouterr().err
    assert err.count("ERROR:") == 1
    assert "Traceback" not in err
    assert len([ln for ln in err.splitlines() if ln.strip()]) == 1


def test_jira_error_text_collapsed_to_one_line(tmp_path, capsys) -> None:
    from jira.exceptions import JIRAError

    exc = JIRAError(status_code=401, text="Unauthorized", url="https://jira.example.com/rest")
    code = _run_real_jira(tmp_path, exc)
    assert code == 2
    err = capsys.readouterr().err
    assert err.count("ERROR:") == 1
    assert "\t" not in err
    assert len([ln for ln in err.splitlines() if ln.strip()]) == 1


def test_init_db_failure_one_error_line_before_dispatch(tmp_path, capsys) -> None:
    f = _setup(tmp_path, 2)
    cls = MagicMock()
    with patch("quirk.cli.ticket_cmd.is_extra_available", return_value=True), \
         patch("quirk.cli.ticket_cmd.load_ticketing_config", return_value=MagicMock()), \
         patch("quirk.db.init_db", side_effect=OSError("disk")), \
         patch("quirk.ticketing.jira.JiraChannel", cls):
        with pytest.raises(SystemExit) as ei:
            run_ticket(["create", "--input", str(f)])
    assert ei.value.code == 2
    err = capsys.readouterr().err
    assert err.count("ERROR:") == 1
    cls.assert_not_called()


def test_uninitialised_db_failed_rows_persist(tmp_path, monkeypatch) -> None:
    import sqlite3

    from quirk.ticketing.base import TicketingChannel

    db = tmp_path / "fresh" / "never-initialised.db"
    db.parent.mkdir()
    monkeypatch.setenv("QUIRK_DB_PATH", str(db))
    assert not db.exists()

    class _Stub(TicketingChannel):
        destination = "jira"

        def __init__(self, cfg):
            pass

        def find_by_fingerprint(self, fp):
            raise RuntimeError("backend down")

        def create_issue_from_finding(self, finding, fp, evidence):
            raise RuntimeError("backend down")

        def add_rediscovery_comment(self, issue_key, fp):
            raise RuntimeError("backend down")

    f = _setup(tmp_path, 2)
    cfg = MagicMock()
    cfg.jira = MagicMock()
    with patch("quirk.cli.ticket_cmd.is_extra_available", return_value=True), \
         patch("quirk.cli.ticket_cmd.load_ticketing_config", return_value=cfg), \
         patch("quirk.ticketing.jira.JiraChannel", _Stub):
        with pytest.raises(SystemExit) as ei:
            run_ticket(["create", "--input", str(f)])
    assert ei.value.code == 2
    conn = sqlite3.connect(str(db))
    try:
        rows = conn.execute("SELECT status FROM integration_deliveries").fetchall()
    finally:
        conn.close()
    assert [r[0] for r in rows] == ["failed", "failed"]


# ---------------------------------------------------------------------------
# 270 review WR-02: a malformed finding is one failed dispatch, not a crash
# ---------------------------------------------------------------------------


def _write_raw(tmp_path: Path, data) -> Path:
    f = tmp_path / "findings-20260525-120000.json"
    f.write_text(json.dumps(data), encoding="utf-8")
    return f


def _creating_stub(created: list):
    from quirk.ticketing.base import TicketingChannel

    class _Stub(TicketingChannel):
        destination = "jira"

        def __init__(self, cfg):
            pass

        def find_by_fingerprint(self, fp):
            return None

        def create_issue_from_finding(self, finding, fp, evidence):
            created.append(finding["title"])

        def add_rediscovery_comment(self, issue_key, fp):
            raise AssertionError("no rediscovery expected")

    return _Stub


def test_malformed_finding_mid_run_exits_3_and_commits_other_rows(
    tmp_path, monkeypatch, capsys
) -> None:
    import sqlite3

    db = tmp_path / "wr02.db"
    monkeypatch.setenv("QUIRK_DB_PATH", str(db))
    created: list = []
    f = _write_raw(
        tmp_path,
        [
            {"host": "a.example.com", "port": 443, "title": "T0", "severity": "high"},
            "garbage",
            {"host": "b.example.com", "port": 443, "title": "T2", "severity": "high"},
        ],
    )
    cfg = MagicMock()
    cfg.jira = MagicMock()
    with patch("quirk.cli.ticket_cmd.is_extra_available", return_value=True), \
         patch("quirk.cli.ticket_cmd.load_ticketing_config", return_value=cfg), \
         patch("quirk.ticketing.jira.JiraChannel", _creating_stub(created)):
        with pytest.raises(SystemExit) as ei:
            run_ticket(["create", "--input", str(f)])
    assert ei.value.code == 3
    assert created == ["T0", "T2"]
    cap = capsys.readouterr()
    assert "3 finding(s): 2 ok, 1 failed" in cap.out
    assert "no audit records were saved" not in cap.err
    conn = sqlite3.connect(str(db))
    try:
        rows = conn.execute(
            "SELECT status FROM integration_deliveries ORDER BY id"
        ).fetchall()
    finally:
        conn.close()
    assert [r[0] for r in rows] == ["ok", "failed", "ok"]


@pytest.mark.parametrize("bad", ["garbage", None, 42, ["list"]])
def test_dispatch_finding_never_raises_on_a_non_dict(bad) -> None:
    created: list = []
    chan = _creating_stub(created)(None)
    db = MagicMock()
    assert chan.dispatch_finding(bad, db, scan_id="s") == "failed"
    row = db.add.call_args[0][0]
    assert row.status == "failed"
    assert row.finding_hash is None
    assert created == []


def test_persistence_failure_after_dispatch_does_not_claim_nothing_was_saved(
    tmp_path, capsys
) -> None:
    from sqlalchemy.exc import OperationalError

    f = _setup(tmp_path, 2)
    cfg = MagicMock()
    cfg.jira = MagicMock()
    chan = MagicMock()
    chan.dispatch_finding.side_effect = ["ok", "ok"]

    class _Ctx:
        def __enter__(self):
            return MagicMock()

        def __exit__(self, *a):
            raise OperationalError("commit", {}, Exception("disk full"))

    with patch("quirk.cli.ticket_cmd.is_extra_available", return_value=True), \
         patch("quirk.cli.ticket_cmd.load_ticketing_config", return_value=cfg), \
         patch("quirk.db.get_session", return_value=_Ctx()), \
         patch("quirk.ticketing.jira.JiraChannel", MagicMock(return_value=chan)):
        with pytest.raises(SystemExit) as ei:
            run_ticket(["create", "--input", str(f)])
    assert ei.value.code == 2
    err = capsys.readouterr().err
    assert "no audit records were saved" not in err
    assert "2 ok, 0 failed" in err
    assert err.count("ERROR:") == 1


def test_persistence_failure_before_dispatch_says_nothing_was_saved(
    tmp_path, capsys
) -> None:
    f = _setup(tmp_path, 2)
    cfg = MagicMock()
    cfg.jira = MagicMock()
    chan = MagicMock()

    class _Ctx:
        def __enter__(self):
            raise OSError("cannot open")

        def __exit__(self, *a):
            return False

    with patch("quirk.cli.ticket_cmd.is_extra_available", return_value=True), \
         patch("quirk.cli.ticket_cmd.load_ticketing_config", return_value=cfg), \
         patch("quirk.db.get_session", return_value=_Ctx()), \
         patch("quirk.ticketing.jira.JiraChannel", MagicMock(return_value=chan)):
        with pytest.raises(SystemExit) as ei:
            run_ticket(["create", "--input", str(f)])
    assert ei.value.code == 2
    assert "no audit records were saved" in capsys.readouterr().err
    chan.dispatch_finding.assert_not_called()


@pytest.mark.parametrize("backend", ["jira", "servicenow"])
def test_missing_backend_block_exits_before_db_is_created(
    tmp_path, monkeypatch, capsys, backend
) -> None:
    """270 review IN-02: a run that exits 2 on a missing backend block must
    not create or migrate the audit database first."""
    db = tmp_path / "never" / "created.db"
    db.parent.mkdir()
    monkeypatch.setenv("QUIRK_DB_PATH", str(db))
    f = _setup(tmp_path, 1)
    cfg = MagicMock()
    cfg.jira = None
    cfg.servicenow = None
    with patch("quirk.cli.ticket_cmd.is_extra_available", return_value=True), \
         patch("quirk.cli.ticket_cmd.load_ticketing_config", return_value=cfg), \
         patch("quirk.db.init_db") as init:
        with pytest.raises(SystemExit) as ei:
            run_ticket(["create", "--input", str(f), "--backend", backend])
    assert ei.value.code == 2
    assert f"[ticketing.{backend}] block not configured" in capsys.readouterr().err
    init.assert_not_called()
    assert not db.exists()
