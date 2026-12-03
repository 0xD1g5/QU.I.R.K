"""Phase 241 CONN-04: a DB client-library crash reaches the recorded outcome as
``unexpected_response`` through the real scanner path, not ``unreachable``."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from quirk.scanner import db_connector
from quirk.scanner.target_outcome import OUTCOME_UNEXPECTED_RESPONSE, TargetOutcomes


def test_mysql_library_crash_is_unexpected_response():
    target = "127.0.0.1:23306"
    outcomes = TargetOutcomes([target])
    fake = MagicMock()
    fake.connect.side_effect = AttributeError(
        "'NoneType' object has no attribute 'is_auth_switch_request'"
    )
    with patch.object(db_connector, "PYMYSQL_AVAILABLE", True), \
            patch.object(db_connector, "pymysql", fake):
        rows = db_connector.scan_mysql_targets(
            targets=[target], user="u", password="p", outcomes=outcomes
        )
    assert len(rows) == 1
    assert rows[0].scan_error.startswith("unexpected-response:")
    resolved = outcomes.resolved()
    assert [r.kind for r in resolved] == [OUTCOME_UNEXPECTED_RESPONSE]


def test_pg_library_crash_is_unexpected_response():
    target = "127.0.0.1:25432"
    outcomes = TargetOutcomes([target])
    fake = MagicMock()
    fake.connect.side_effect = type("InterfaceError", (Exception,), {})(
        "connection already closed"
    )
    with patch.object(db_connector, "PSYCOPG2_AVAILABLE", True), \
            patch.object(db_connector, "psycopg2", fake):
        rows = db_connector.scan_pg_targets(
            targets=[target], user="u", password="p", outcomes=outcomes
        )
    assert len(rows) == 1
    assert rows[0].scan_error.startswith("unexpected-response:")
    resolved = outcomes.resolved()
    assert [r.kind for r in resolved] == [OUTCOME_UNEXPECTED_RESPONSE]
