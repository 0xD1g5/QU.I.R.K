"""Tests for database connector -- PostgreSQL, MySQL, RDS (DB-01, DB-02, DB-03).

Tests mock psycopg2, PyMySQL, and boto3 to avoid network/DB connections.
Scanner modules: quirk/scanner/db_connector.py (Phase 27 -- not yet created, tests RED),
                 quirk/scanner/aws_connector.py (RDS extension)
"""
import pytest
from unittest.mock import patch, MagicMock, call
from sqlalchemy import create_engine, inspect as sa_inspect
from quirk.models import Base


# ---------------------------------------------------------------------------
# Schema / infrastructure tests (DB-01 / DB-02 -- dat_scan_json column)
# ---------------------------------------------------------------------------

def test_schema_fresh_db_has_dat_scan_json():
    """CryptoEndpoint model must have dat_scan_json column (D-07)."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    col_names = {c["name"] for c in sa_inspect(engine).get_columns("crypto_endpoints")}
    assert "dat_scan_json" in col_names, "CryptoEndpoint model missing dat_scan_json column"


def test_v43_columns_idempotent():
    """_ensure_columns(crypto_endpoints, _V43_COLUMNS) must not raise on second
    call (idempotent guard).

    Phase 77 D-21: prior `_ensure_v43_columns` helper was consolidated into the
    generic `_ensure_columns` entry point + `_V43_COLUMNS` tuple constant.
    Idempotency semantic is unchanged.
    """
    from quirk.db import _V43_COLUMNS, _ensure_columns
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    _ensure_columns(engine, "crypto_endpoints", _V43_COLUMNS)
    _ensure_columns(engine, "crypto_endpoints", _V43_COLUMNS)  # second call must not raise


# ---------------------------------------------------------------------------
# PostgreSQL tests (DB-01)
# ---------------------------------------------------------------------------

def test_pg_unavailable_returns_empty():
    """scan_pg_targets must return [] when psycopg2 is not installed (PSYCOPG2_AVAILABLE=False)."""
    with patch("quirk.scanner.db_connector.PSYCOPG2_AVAILABLE", False):
        from quirk.scanner.db_connector import scan_pg_targets
        result = scan_pg_targets(targets=["localhost:5432"])
        assert result == []


def test_pg_ssl_off_produces_high():
    """PostgreSQL SHOW ssl = 'off' must produce a HIGH finding with protocol=POSTGRESQL and service_detail containing 'ssl-off'."""
    mock_cursor = MagicMock()
    mock_cursor.fetchone.return_value = ("off",)
    mock_conn = MagicMock()
    mock_conn.__enter__ = MagicMock(return_value=mock_conn)
    mock_conn.__exit__ = MagicMock(return_value=False)
    mock_conn.cursor.return_value.__enter__ = MagicMock(return_value=mock_cursor)
    mock_conn.cursor.return_value.__exit__ = MagicMock(return_value=False)

    mock_psycopg2 = MagicMock()
    mock_psycopg2.connect.return_value = mock_conn

    with patch("quirk.scanner.db_connector.PSYCOPG2_AVAILABLE", True), \
         patch("quirk.scanner.db_connector.psycopg2", mock_psycopg2):
        from quirk.scanner.db_connector import scan_pg_targets
        results = scan_pg_targets(targets=["localhost:5432"], user="u", password="p")

    assert len(results) >= 1
    ep = results[0]
    assert ep.protocol == "POSTGRESQL"
    assert ep.severity == "HIGH"
    assert "ssl-off" in str(ep.service_detail)


def test_pg_no_privilege_produces_scan_error():
    """PostgreSQL with ssl=on but pg_read_all_stats absent must produce scan_error='insufficient-privilege' with INFO severity."""
    call_count = [0]

    mock_cursor = MagicMock()

    def fetchone_side(*args):
        call_count[0] += 1
        if call_count[0] == 1:
            return ("on",)   # SHOW ssl -> on
        return (False,)       # pg_has_role -> False (no privilege)

    mock_cursor.fetchone.side_effect = fetchone_side
    mock_conn = MagicMock()
    mock_conn.__enter__ = MagicMock(return_value=mock_conn)
    mock_conn.__exit__ = MagicMock(return_value=False)
    mock_conn.cursor.return_value.__enter__ = MagicMock(return_value=mock_cursor)
    mock_conn.cursor.return_value.__exit__ = MagicMock(return_value=False)

    mock_psycopg2 = MagicMock()
    mock_psycopg2.connect.return_value = mock_conn

    with patch("quirk.scanner.db_connector.PSYCOPG2_AVAILABLE", True), \
         patch("quirk.scanner.db_connector.psycopg2", mock_psycopg2):
        from quirk.scanner.db_connector import scan_pg_targets
        results = scan_pg_targets(targets=["localhost:5432"], user="u", password="p")

    assert len(results) >= 1
    ep = results[0]
    assert ep.protocol == "POSTGRESQL"
    assert ep.scan_error == "insufficient-privilege"
    assert ep.severity == "INFO"


def test_pg_plaintext_connections_high():
    """PostgreSQL with ssl=on, pg_read_all_stats present, non-SSL connections found must produce HIGH finding."""
    call_count = [0]

    mock_cursor = MagicMock()

    def fetchone_side(*args):
        call_count[0] += 1
        if call_count[0] == 1:
            return ("on",)   # SHOW ssl -> on
        if call_count[0] == 2:
            return (True,)   # pg_has_role -> True (privilege present)
        return (3,)           # COUNT of non-SSL rows -> 3

    mock_cursor.fetchone.side_effect = fetchone_side
    mock_conn = MagicMock()
    mock_conn.__enter__ = MagicMock(return_value=mock_conn)
    mock_conn.__exit__ = MagicMock(return_value=False)
    mock_conn.cursor.return_value.__enter__ = MagicMock(return_value=mock_cursor)
    mock_conn.cursor.return_value.__exit__ = MagicMock(return_value=False)

    mock_psycopg2 = MagicMock()
    mock_psycopg2.connect.return_value = mock_conn

    with patch("quirk.scanner.db_connector.PSYCOPG2_AVAILABLE", True), \
         patch("quirk.scanner.db_connector.psycopg2", mock_psycopg2):
        from quirk.scanner.db_connector import scan_pg_targets
        results = scan_pg_targets(targets=["localhost:5432"], user="u", password="p")

    assert any(ep.severity == "HIGH" for ep in results), "Expected HIGH finding for non-SSL connections"


def test_pg_session_start_used_for_scanned_at():
    """scan_pg_targets must pass session_start to scanned_at timestamp (ISSUE-3 pattern)."""
    from datetime import datetime, timezone
    session_start = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)

    mock_cursor = MagicMock()
    mock_cursor.fetchone.return_value = ("off",)
    mock_conn = MagicMock()
    mock_conn.__enter__ = MagicMock(return_value=mock_conn)
    mock_conn.__exit__ = MagicMock(return_value=False)
    mock_conn.cursor.return_value.__enter__ = MagicMock(return_value=mock_cursor)
    mock_conn.cursor.return_value.__exit__ = MagicMock(return_value=False)

    mock_psycopg2 = MagicMock()
    mock_psycopg2.connect.return_value = mock_conn

    with patch("quirk.scanner.db_connector.PSYCOPG2_AVAILABLE", True), \
         patch("quirk.scanner.db_connector.psycopg2", mock_psycopg2):
        from quirk.scanner.db_connector import scan_pg_targets
        results = scan_pg_targets(targets=["localhost:5432"], session_start=session_start)

    assert len(results) >= 1
    assert results[0].scanned_at == datetime(2026, 1, 1, 12, 0, 0)  # tzinfo stripped


# ---------------------------------------------------------------------------
# MySQL tests (DB-02)
# ---------------------------------------------------------------------------

def test_mysql_unavailable_returns_empty():
    """scan_mysql_targets must return [] when PyMySQL is not installed (PYMYSQL_AVAILABLE=False)."""
    with patch("quirk.scanner.db_connector.PYMYSQL_AVAILABLE", False):
        from quirk.scanner.db_connector import scan_mysql_targets
        result = scan_mysql_targets(targets=["localhost:3306"])
        assert result == []


def test_mysql_ssl_off_high():
    """MySQL Ssl_cipher empty must produce HIGH finding with service_detail='MySQL/ssl-off'."""
    mock_cursor = MagicMock()
    mock_cursor.fetchone.return_value = ("Ssl_cipher", "")  # empty cipher = SSL disabled
    mock_conn = MagicMock()
    mock_conn.__enter__ = MagicMock(return_value=mock_conn)
    mock_conn.__exit__ = MagicMock(return_value=False)
    mock_conn.cursor.return_value.__enter__ = MagicMock(return_value=mock_cursor)
    mock_conn.cursor.return_value.__exit__ = MagicMock(return_value=False)

    mock_pymysql = MagicMock()
    mock_pymysql.connect.return_value = mock_conn

    with patch("quirk.scanner.db_connector.PYMYSQL_AVAILABLE", True), \
         patch("quirk.scanner.db_connector.pymysql", mock_pymysql):
        from quirk.scanner.db_connector import scan_mysql_targets
        results = scan_mysql_targets(targets=["localhost:3306"], user="u", password="p")

    assert len(results) >= 1
    ep = results[0]
    assert ep.protocol == "MYSQL"
    assert ep.severity == "HIGH"
    assert ep.service_detail == "MySQL/ssl-off"


def test_mysql_weak_cipher_medium():
    """MySQL Ssl_cipher with RC4 prefix must produce MEDIUM finding with service_detail containing '-weak'."""
    mock_cursor = MagicMock()
    mock_cursor.fetchone.return_value = ("Ssl_cipher", "RC4-SHA")
    mock_conn = MagicMock()
    mock_conn.__enter__ = MagicMock(return_value=mock_conn)
    mock_conn.__exit__ = MagicMock(return_value=False)
    mock_conn.cursor.return_value.__enter__ = MagicMock(return_value=mock_cursor)
    mock_conn.cursor.return_value.__exit__ = MagicMock(return_value=False)

    mock_pymysql = MagicMock()
    mock_pymysql.connect.return_value = mock_conn

    with patch("quirk.scanner.db_connector.PYMYSQL_AVAILABLE", True), \
         patch("quirk.scanner.db_connector.pymysql", mock_pymysql):
        from quirk.scanner.db_connector import scan_mysql_targets
        results = scan_mysql_targets(targets=["localhost:3306"], user="u", password="p")

    assert len(results) >= 1
    ep = results[0]
    assert ep.protocol == "MYSQL"
    assert ep.severity == "MEDIUM"
    assert "-weak" in str(ep.service_detail)


def test_mysql_strong_cipher_no_finding():
    """MySQL with AES-256-GCM cipher must produce no finding (informational only -- no severity)."""
    mock_cursor = MagicMock()
    mock_cursor.fetchone.return_value = ("Ssl_cipher", "ECDHE-RSA-AES256-GCM-SHA384")
    mock_conn = MagicMock()
    mock_conn.__enter__ = MagicMock(return_value=mock_conn)
    mock_conn.__exit__ = MagicMock(return_value=False)
    mock_conn.cursor.return_value.__enter__ = MagicMock(return_value=mock_cursor)
    mock_conn.cursor.return_value.__exit__ = MagicMock(return_value=False)

    mock_pymysql = MagicMock()
    mock_pymysql.connect.return_value = mock_conn

    with patch("quirk.scanner.db_connector.PYMYSQL_AVAILABLE", True), \
         patch("quirk.scanner.db_connector.pymysql", mock_pymysql):
        from quirk.scanner.db_connector import scan_mysql_targets
        results = scan_mysql_targets(targets=["localhost:3306"], user="u", password="p")

    # No findings with severity HIGH or MEDIUM
    assert all(
        getattr(ep, "severity", None) not in ("HIGH", "MEDIUM") for ep in results
    ), "Strong cipher should not produce HIGH or MEDIUM finding"


# ---------------------------------------------------------------------------
# RDS tests (DB-03) -- test _scan_rds_encryption via scan_aws_targets mock
# ---------------------------------------------------------------------------

def test_rds_unencrypted_high():
    """RDS instance with StorageEncrypted=False must produce HIGH finding with service_detail='RDS/none'."""
    mock_page = {"DBInstances": [{"DBInstanceIdentifier": "mydb", "DBInstanceArn": "arn:aws:rds:us-east-1:123:db:mydb", "StorageEncrypted": False, "KmsKeyId": ""}]}
    mock_paginator = MagicMock()
    mock_paginator.paginate.return_value = [mock_page]
    mock_rds = MagicMock()
    mock_rds.get_paginator.return_value = mock_paginator
    mock_session = MagicMock()
    mock_session.client.return_value = mock_rds

    with patch("quirk.scanner.aws_connector.BOTO3_AVAILABLE", True), \
         patch("quirk.scanner.aws_connector.boto3") as mock_boto3:
        mock_boto3.Session.return_value = mock_session
        from quirk.scanner.aws_connector import scan_aws_targets
        results = scan_aws_targets(region="us-east-1", profile=None)

    rds_results = [ep for ep in results if getattr(ep, "protocol", "") == "RDS"]
    assert len(rds_results) >= 1
    ep = rds_results[0]
    assert ep.severity == "HIGH"
    assert ep.service_detail == "RDS/none"


def test_rds_sse_rds_service_detail():
    """RDS instance with StorageEncrypted=True and no KmsKeyId must produce service_detail='RDS/sse-rds'."""
    mock_page = {"DBInstances": [{"DBInstanceIdentifier": "mydb", "DBInstanceArn": "arn:aws:rds:us-east-1:123:db:mydb", "StorageEncrypted": True, "KmsKeyId": ""}]}
    mock_paginator = MagicMock()
    mock_paginator.paginate.return_value = [mock_page]
    mock_rds = MagicMock()
    mock_rds.get_paginator.return_value = mock_paginator
    mock_session = MagicMock()
    mock_session.client.return_value = mock_rds

    with patch("quirk.scanner.aws_connector.BOTO3_AVAILABLE", True), \
         patch("quirk.scanner.aws_connector.boto3") as mock_boto3:
        mock_boto3.Session.return_value = mock_session
        from quirk.scanner.aws_connector import scan_aws_targets
        results = scan_aws_targets(region="us-east-1", profile=None)

    rds_results = [ep for ep in results if getattr(ep, "protocol", "") == "RDS"]
    assert len(rds_results) >= 1
    assert rds_results[0].service_detail == "RDS/sse-rds"


def test_rds_cmk_service_detail():
    """RDS instance with StorageEncrypted=True and CMK ARN must produce service_detail='RDS/sse-kms-cmk'."""
    mock_page = {"DBInstances": [{"DBInstanceIdentifier": "mydb", "DBInstanceArn": "arn:aws:rds:us-east-1:123:db:mydb", "StorageEncrypted": True, "KmsKeyId": "arn:aws:kms:us-east-1:123456789012:key/mrk-abc123def456"}]}
    mock_paginator = MagicMock()
    mock_paginator.paginate.return_value = [mock_page]
    mock_rds = MagicMock()
    mock_rds.get_paginator.return_value = mock_paginator
    mock_session = MagicMock()
    mock_session.client.return_value = mock_rds

    with patch("quirk.scanner.aws_connector.BOTO3_AVAILABLE", True), \
         patch("quirk.scanner.aws_connector.boto3") as mock_boto3:
        mock_boto3.Session.return_value = mock_session
        from quirk.scanner.aws_connector import scan_aws_targets
        results = scan_aws_targets(region="us-east-1", profile=None)

    rds_results = [ep for ep in results if getattr(ep, "protocol", "") == "RDS"]
    assert len(rds_results) >= 1
    assert rds_results[0].service_detail == "RDS/sse-kms-cmk"


# ---------------------------------------------------------------------------
# Phase 72 D-20 / WR-07: password=None kwarg handling
# Phase 72 D-21 / WR-08: mysql safe_str exception coverage
# ---------------------------------------------------------------------------

def _capture_pg_kwargs(captured):
    """Build a psycopg2.connect mock that captures kwargs and raises after."""
    def _fake_connect(**kwargs):
        captured.update(kwargs)
        raise RuntimeError("stop-after-capture")
    return _fake_connect


def _capture_my_kwargs(captured):
    def _fake_connect(**kwargs):
        captured.update(kwargs)
        raise RuntimeError("stop-after-capture")
    return _fake_connect


def _pg_dbname_for(**kw):
    captured = {}
    mock_pg = MagicMock()
    mock_pg.connect.side_effect = _capture_pg_kwargs(captured)
    with patch("quirk.scanner.db_connector.PSYCOPG2_AVAILABLE", True), \
         patch("quirk.scanner.db_connector.psycopg2", mock_pg):
        from quirk.scanner.db_connector import scan_pg_targets
        scan_pg_targets(targets=["localhost:5432"], user="u", password="p", **kw)
    return captured


def test_pg_connect_dbname_defaults_to_postgres():
    assert _pg_dbname_for().get("dbname") == "postgres"


def test_pg_connect_dbname_uses_configured_database():
    assert _pg_dbname_for(database="quirk_db").get("dbname") == "quirk_db"


def test_pg_connect_dbname_whitespace_treated_as_unset():
    assert _pg_dbname_for(database="   ").get("dbname") == "postgres"


def test_pg_connect_dbname_is_stripped():
    assert _pg_dbname_for(database=" quirk_db ").get("dbname") == "quirk_db"


def test_pg_connect_dbname_blank_treated_as_unset():
    assert _pg_dbname_for(database="").get("dbname") == "postgres"


def test_connectors_cfg_pg_scanner_database_field():
    from quirk.config import ConnectorsCfg
    assert ConnectorsCfg().pg_scanner_database is None
    assert ConnectorsCfg(pg_scanner_database="quirk_db").pg_scanner_database == "quirk_db"


def test_pg_connect_password_none_omits_kwarg():
    """password=None must omit the password kwarg entirely (libpq reads .pgpass)."""
    captured = {}
    mock_pg = MagicMock()
    mock_pg.connect.side_effect = _capture_pg_kwargs(captured)
    with patch("quirk.scanner.db_connector.PSYCOPG2_AVAILABLE", True), \
         patch("quirk.scanner.db_connector.psycopg2", mock_pg):
        from quirk.scanner.db_connector import scan_pg_targets
        scan_pg_targets(targets=["localhost:5432"], user="u", password=None)
    assert "password" not in captured, f"password kwarg must be omitted; got {captured}"


def test_pg_connect_password_empty_string_passes_through():
    """password='' must be passed through (explicit empty-password attempt)."""
    captured = {}
    mock_pg = MagicMock()
    mock_pg.connect.side_effect = _capture_pg_kwargs(captured)
    with patch("quirk.scanner.db_connector.PSYCOPG2_AVAILABLE", True), \
         patch("quirk.scanner.db_connector.psycopg2", mock_pg):
        from quirk.scanner.db_connector import scan_pg_targets
        scan_pg_targets(targets=["localhost:5432"], user="u", password="")
    assert captured.get("password") == "", f"password='' must pass through; got {captured}"


def test_pg_connect_password_nonempty_passes_through():
    """password='secret' must be passed through normally."""
    captured = {}
    mock_pg = MagicMock()
    mock_pg.connect.side_effect = _capture_pg_kwargs(captured)
    with patch("quirk.scanner.db_connector.PSYCOPG2_AVAILABLE", True), \
         patch("quirk.scanner.db_connector.psycopg2", mock_pg):
        from quirk.scanner.db_connector import scan_pg_targets
        scan_pg_targets(targets=["localhost:5432"], user="u", password="secret")
    assert captured.get("password") == "secret"


def test_mysql_connect_password_none_omits_kwarg():
    """MySQL: password=None must omit the password kwarg."""
    captured = {}
    mock_my = MagicMock()
    mock_my.connect.side_effect = _capture_my_kwargs(captured)
    with patch("quirk.scanner.db_connector.PYMYSQL_AVAILABLE", True), \
         patch("quirk.scanner.db_connector.pymysql", mock_my):
        from quirk.scanner.db_connector import scan_mysql_targets
        scan_mysql_targets(targets=["localhost:3306"], user="u", password=None)
    assert "password" not in captured, f"password kwarg must be omitted; got {captured}"


def test_mysql_exception_uses_safe_str():
    """MySQL exception with credential-bearing message must be sanitized via safe_str.
    safe_str (Phase 59) matches long base64-shaped tokens and Authorization headers;
    when triggered it returns just the exception class name, dropping the message."""
    leaky_token = "AAAABBBBCCCCDDDDEEEEFFFFGGGGHHHHIIIIJJJJKKKKLLLLMMMM"
    mock_my = MagicMock()
    mock_my.connect.side_effect = RuntimeError(
        f"Access denied — token leaked in error: {leaky_token}"
    )
    with patch("quirk.scanner.db_connector.PYMYSQL_AVAILABLE", True), \
         patch("quirk.scanner.db_connector.pymysql", mock_my):
        from quirk.scanner.db_connector import scan_mysql_targets
        results = scan_mysql_targets(targets=["localhost:3306"], user="u", password="secret")
    err_endpoints = [r for r in results if getattr(r, "scan_error", None)]
    assert err_endpoints, "expected at least one scan_error endpoint"
    for ep in err_endpoints:
        assert leaky_token not in (ep.scan_error or ""), (
            f"safe_str must strip credentials; got: {ep.scan_error}"
        )


# ---------------------------------------------------------------------------
# Phase 235.3-06: per-target outcomes (COVTRUTH-01)
# ---------------------------------------------------------------------------

def _pg_conn(ssl="on"):
    cur = MagicMock()
    cur.fetchone.return_value = (ssl,)
    conn = MagicMock()
    conn.__enter__ = MagicMock(return_value=conn)
    conn.__exit__ = MagicMock(return_value=False)
    conn.cursor.return_value.__enter__ = MagicMock(return_value=cur)
    conn.cursor.return_value.__exit__ = MagicMock(return_value=False)
    return conn


def _run_pg(connect_effect, targets, **kw):
    from quirk.scanner.db_connector import scan_pg_targets
    mock_pg = MagicMock()
    mock_pg.connect.side_effect = connect_effect
    with patch("quirk.scanner.db_connector.PSYCOPG2_AVAILABLE", True), \
         patch("quirk.scanner.db_connector.psycopg2", mock_pg):
        return scan_pg_targets(targets=targets, **kw)


def _run_my(connect_effect, targets, **kw):
    from quirk.scanner.db_connector import scan_mysql_targets
    mock_my = MagicMock()
    mock_my.connect.side_effect = connect_effect
    with patch("quirk.scanner.db_connector.PYMYSQL_AVAILABLE", True), \
         patch("quirk.scanner.db_connector.pymysql", mock_my):
        return scan_mysql_targets(targets=targets, **kw)


def test_pg_outcome_unreachable_keeps_row():
    from quirk.scanner.target_outcome import TargetOutcomes
    sink = TargetOutcomes(["127.0.0.1:1"])
    res = _run_pg(OSError("connection refused"), ["127.0.0.1:1"], outcomes=sink)
    assert len(res) == 1 and res[0].scan_error.startswith("connection-error:")
    (o,) = sink.resolved()
    assert o.kind == "unreachable" and o.row_emitted is True


def test_pg_outcome_auth_failed():
    from quirk.scanner.target_outcome import TargetOutcomes
    sink = TargetOutcomes(["h:5432"])
    res = _run_pg(
        RuntimeError("FATAL: password authentication failed for user x"),
        ["h:5432"], outcomes=sink,
    )
    assert res[0].scan_error.startswith("auth-failed:")
    (o,) = sink.resolved()
    assert o.kind == "auth_failed" and o.row_emitted is True


def test_mysql_outcome_auth_failed_1045():
    from quirk.scanner.target_outcome import TargetOutcomes
    sink = TargetOutcomes(["h:3306"])
    res = _run_my(Exception(1045, "Access denied"), ["h:3306"], outcomes=sink)
    assert res[0].scan_error.startswith("auth-failed:")
    (o,) = sink.resolved()
    assert o.kind == "auth_failed" and o.row_emitted is True


def test_pg_outcome_answered_with_no_findings_rows():
    from quirk.scanner.target_outcome import TargetOutcomes
    sink = TargetOutcomes(["h:5432"])
    _run_pg([_pg_conn("on")], ["h:5432"], outcomes=sink)
    (o,) = sink.resolved()
    assert o.kind == "answered"


def test_mysql_outcome_answered():
    from quirk.scanner.target_outcome import TargetOutcomes
    cur = MagicMock()
    cur.fetchone.return_value = ("Ssl_cipher", "")
    conn = MagicMock()
    conn.__enter__ = MagicMock(return_value=conn)
    conn.__exit__ = MagicMock(return_value=False)
    conn.cursor.return_value.__enter__ = MagicMock(return_value=cur)
    conn.cursor.return_value.__exit__ = MagicMock(return_value=False)
    sink = TargetOutcomes(["h:3306"])
    _run_my([conn], ["h:3306"], outcomes=sink)
    assert sink.resolved()[0].kind == "answered"


def test_pg_outcome_mixed_targets():
    from quirk.scanner.target_outcome import TargetOutcomes
    sink = TargetOutcomes(["a:5432", "b:5432"])
    res = _run_pg([_pg_conn("off"), OSError("down")], ["a:5432", "b:5432"], outcomes=sink)
    kinds = {o.target: o for o in sink.resolved()}
    assert kinds["a:5432"].kind == "answered"
    assert kinds["b:5432"].kind == "unreachable" and kinds["b:5432"].row_emitted
    assert sum(1 for r in res if r.scan_error and "connection-error" in r.scan_error) == 1


def test_db_outcomes_none_unchanged():
    res = _run_pg(OSError("down"), ["h:5432"])
    assert len(res) == 1 and res[0].scan_error.startswith("connection-error:")
    res = _run_my(OSError("down"), ["h:3306"])
    assert len(res) == 1 and res[0].scan_error.startswith("connection-error:")


@pytest.mark.parametrize("runner,target", [(_run_pg, "h:5432"), (_run_my, "h:3306")])
@pytest.mark.parametrize("exc,prefix", [
    (AttributeError("'NoneType' object has no attribute 'x'"), "unexpected-response:"),
    (RuntimeError("password authentication failed for user x"), "auth-failed:"),
    (OSError("down"), "connection-error:"),
])
def test_db_scan_error_prefix_without_sink(runner, target, exc, prefix):
    """CONN-07: prefix is the same whether or not an outcomes sink is passed."""
    res = runner(exc, [target])
    assert len(res) == 1 and res[0].scan_error.startswith(prefix)


def test_db_outcome_no_credentials_still_attempts_connect():
    """D-04: no credential pre-gate; connect is attempted with password omitted."""
    from quirk.scanner.target_outcome import TargetOutcomes
    sink = TargetOutcomes(["h:5432"])
    mock_pg = MagicMock()
    mock_pg.connect.side_effect = OSError("down")
    with patch("quirk.scanner.db_connector.PSYCOPG2_AVAILABLE", True), \
         patch("quirk.scanner.db_connector.psycopg2", mock_pg):
        from quirk.scanner.db_connector import scan_pg_targets
        scan_pg_targets(targets=["h:5432"], outcomes=sink)
    assert mock_pg.connect.call_count == 1


def test_db_outcome_dsn_password_not_leaked_to_sink():
    from quirk.scanner.target_outcome import TargetOutcomes
    sink = TargetOutcomes(["h:3306"])
    _run_my(RuntimeError("Access denied for postgres://u:hunter2pw@h/db"),
            ["h:3306"], outcomes=sink)
    (o,) = sink.resolved()
    assert "hunter2pw" not in o.detail


def test_db_contract_error_propagates():
    from quirk.scanner.target_outcome import TargetOutcomes, TargetOutcomeContractError
    with pytest.raises(TargetOutcomeContractError):
        _run_pg([_pg_conn("on")], ["h:5432"], outcomes=TargetOutcomes(["not-this-target"]))
    with pytest.raises(TargetOutcomeContractError):
        _run_pg(OSError("down"), ["h:5432"], outcomes=TargetOutcomes(["not-this-target"]))
    with pytest.raises(TargetOutcomeContractError):
        _run_my(OSError("down"), ["h:3306"], outcomes=TargetOutcomes(["not-this-target"]))
