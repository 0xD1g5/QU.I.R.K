"""Phase 70 BLOCK-08/CR-07: tests for `_SAFE_COL_TYPE_RE` allowlist + ValueError
guard in the column-adding migration path.

Phase 77 D-21 update: the four per-feature helpers (_ensure_v43_columns,
_ensure_phase41_columns, _ensure_phase46_columns, _ensure_phase54_qramm_columns)
were consolidated into a single generic `_ensure_columns(engine, table, expected)`
helper. The allowlist guard semantics are unchanged — these tests now exercise
the same guard via the new entry point and the migrated tuple constants.

Coverage:
    - Parametrized accept/reject matrix on `_SAFE_COL_TYPE_RE` (regex coverage).
    - Poisoned-tuple tests on the generic helper — confirming a bad `col_type`
      raises ValueError before any DDL is interpolated, exercised once per
      original migration feature for parity.
    - Regression test that `init_db()` still works against the real DDL values
      now flowing through the generic guard.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from quirk.db import (
    _ADDITIVE_MIGRATIONS,
    _BROKER_COLUMNS,
    _CHECKIN_HW_COLUMNS,
    _EMAIL_COLUMNS,
    _GCP_COLUMNS,
    _IDENTITY_COLUMNS,
    _IDENTITY_HW_COLUMNS,
    _PHASE41_COLUMNS,
    _PHASE46_COLUMNS,
    _PHASE54_QRAMM_ANSWER_COLUMNS,
    _PHASE146_SCANJOB_COLUMNS,
    _PHASE191_COLUMNS,
    _PHASE229_COLUMNS,
    _PHASE230_COLUMNS,
    _PHASE246_COLUMNS,
    _SAFE_COL_TYPE_RE,
    _V43_COLUMNS,
    _ensure_columns,
    get_engine,
    init_db,
    run_additive_migration,
)


# ---------------------------------------------------------------------------
# Regex matrix
# ---------------------------------------------------------------------------

_ACCEPT_VALUES = [
    "TEXT",
    "INTEGER",
    "REAL",
    "BOOLEAN",
    "DATETIME",
    "VARCHAR(16)",
    "VARCHAR(32)",
    "VARCHAR(9999)",
]

_REJECT_VALUES = [
    "TEXT; DROP TABLE x",
    "VARCHAR(99999)",
    "varchar(16)",
    "",
    "TEXT NOT NULL",
    "INTEGER PRIMARY KEY",
    "BLOB",
    "VARCHAR()",
]


@pytest.mark.parametrize("value", _ACCEPT_VALUES)
def test_safe_col_type_re_accepts_real_values(value: str) -> None:
    """Every real DDL fragment in current quirk/db.py dicts must match."""
    assert _SAFE_COL_TYPE_RE.match(value) is not None, (
        f"Allowlist regex unexpectedly rejected real value: {value!r}"
    )


@pytest.mark.parametrize("value", _REJECT_VALUES)
def test_safe_col_type_re_rejects_unsafe_values(value: str) -> None:
    """Injection canaries and out-of-band values must NOT match."""
    assert _SAFE_COL_TYPE_RE.match(value) is None, (
        f"Allowlist regex unexpectedly accepted unsafe value: {value!r}"
    )


# ---------------------------------------------------------------------------
# Poisoned-tuple tests — one per original migration feature.
# Pattern: spin up a fresh DB via init_db (so the existing migrations complete
# before we poison), then invoke `_ensure_columns` with a poisoned (col, ddl)
# tuple. The guard must raise ValueError before any DDL is interpolated.
# (Phase 77 D-21: the 4 prior dict-based helpers collapsed into a single
# generic helper; the poisoned-dict pattern becomes a poisoned-tuple pattern.)
# ---------------------------------------------------------------------------


_POISON = (("evil_col", "TEXT; DROP TABLE x"),)


def test_v43_path_rejects_poisoned_col_type(tmp_path: Path) -> None:
    engine = init_db(str(tmp_path / "poison_v43.db"))
    with pytest.raises(ValueError, match="Unsafe column type"):
        _ensure_columns(engine, "crypto_endpoints", _POISON)


def test_phase41_path_rejects_poisoned_col_type(tmp_path: Path) -> None:
    engine = init_db(str(tmp_path / "poison_p41.db"))
    with pytest.raises(ValueError, match="Unsafe column type"):
        _ensure_columns(engine, "crypto_endpoints", _POISON)


def test_phase46_path_rejects_poisoned_col_type(tmp_path: Path) -> None:
    engine = init_db(str(tmp_path / "poison_p46.db"))
    with pytest.raises(ValueError, match="Unsafe column type"):
        _ensure_columns(engine, "crypto_endpoints", _POISON)


def test_phase54_qramm_path_rejects_poisoned_col_type(tmp_path: Path) -> None:
    engine = init_db(str(tmp_path / "poison_p54.db"))
    with pytest.raises(ValueError, match="Unsafe column type"):
        _ensure_columns(engine, "qramm_answers", _POISON)


def test_phase146_scanjob_path_rejects_poisoned_col_type(tmp_path: Path) -> None:
    engine = init_db(str(tmp_path / "poison_p146.db"))
    with pytest.raises(ValueError, match="Unsafe column type"):
        _ensure_columns(engine, "scan_jobs", _POISON)


# ---------------------------------------------------------------------------
# Regression: real values still pass after the guard lands.
# ---------------------------------------------------------------------------


def test_all_guarded_paths_accept_real_values(tmp_path: Path) -> None:
    """init_db() must complete cleanly, and re-running every consolidated
    migration tuple through the generic guard must remain idempotent."""
    db_path = tmp_path / "real.db"
    engine = init_db(str(db_path))
    # Re-run the consolidated migrations explicitly to exercise the generic
    # guard a second time on real values (idempotent).
    _ensure_columns(engine, "crypto_endpoints", _IDENTITY_COLUMNS)
    _ensure_columns(engine, "crypto_endpoints", _GCP_COLUMNS)
    _ensure_columns(engine, "crypto_endpoints", _V43_COLUMNS)
    _ensure_columns(engine, "crypto_endpoints", _EMAIL_COLUMNS)
    _ensure_columns(engine, "crypto_endpoints", _BROKER_COLUMNS)
    _ensure_columns(engine, "crypto_endpoints", _PHASE41_COLUMNS)
    _ensure_columns(engine, "crypto_endpoints", _PHASE46_COLUMNS)
    _ensure_columns(engine, "qramm_answers", _PHASE54_QRAMM_ANSWER_COLUMNS)
    _ensure_columns(engine, "scan_jobs", _PHASE146_SCANJOB_COLUMNS)


# ---------------------------------------------------------------------------
# Phase 140 BRIDGE-02: bridge-evidence columns migrate additively/idempotently.
# ---------------------------------------------------------------------------


def test_bridge_evidence_columns_migrate_additively(tmp_path: Path) -> None:
    """`bridge_evidence_json`/`bridge_confirmed_at` land on hardware_devices
    via the additive migration and re-running it is a safe no-op."""
    import sqlite3

    db_path = tmp_path / "bridge.db"
    init_db(str(db_path))

    def _table_info_names() -> set[str]:
        conn = sqlite3.connect(str(db_path))
        try:
            rows = conn.execute("PRAGMA table_info(hardware_devices)").fetchall()
        finally:
            conn.close()
        return {row[1] for row in rows}

    cols = _table_info_names()
    assert "bridge_evidence_json" in cols
    assert "bridge_confirmed_at" in cols

    # Second run must be a no-op: no exception, columns unchanged.
    engine = get_engine(str(db_path))
    results = run_additive_migration(engine, dry_run=False)
    bridge_results = [
        r for r in results if r.table == "hardware_devices" and r.column.startswith("bridge_")
    ]
    assert len(bridge_results) == 2
    assert all(r.status == "already-present" for r in bridge_results)

    cols_after = _table_info_names()
    assert cols_after == cols


# ---------------------------------------------------------------------------
# Phase 141 OTICS-06: modbus/bacnet columns migrate additively onto a
# pre-existing hardware_devices table (the exact scenario that silently
# broke live — a DB created before Phase 141 landed).
# ---------------------------------------------------------------------------


def test_otics_columns_migrate_onto_pre_existing_table(tmp_path: Path) -> None:
    """modbus_*/bacnet_* columns must retrofit onto a hardware_devices table
    that predates Phase 141 (not just get created fresh via create_all).

    Regression test: _OTICS_HW_COLUMNS was added to quirk/models.py (141-01)
    but not registered in _ADDITIVE_MIGRATIONS, so init_db() against an
    existing database never added the columns — the Modbus/BACnet scanner's
    DB write silently failed with 'no such column: modbus_vendor' on any
    database created before this migration entry existed.
    """
    import sqlite3

    from quirk.db import _OTICS_HW_COLUMNS

    db_path = tmp_path / "otics.db"

    # Simulate a pre-Phase-141 database: init_db(), then drop the OTICS
    # columns back out so the table matches what a real legacy DB looks like.
    init_db(str(db_path))
    conn = sqlite3.connect(str(db_path))
    try:
        for col, _ in _OTICS_HW_COLUMNS:
            conn.execute(f"ALTER TABLE hardware_devices DROP COLUMN {col}")
        conn.commit()
    finally:
        conn.close()

    def _table_info_names() -> set[str]:
        conn = sqlite3.connect(str(db_path))
        try:
            rows = conn.execute("PRAGMA table_info(hardware_devices)").fetchall()
        finally:
            conn.close()
        return {row[1] for row in rows}

    assert "modbus_vendor" not in _table_info_names()

    # Re-running init_db (as any CLI/dashboard invocation does at startup)
    # must retrofit the missing columns onto the existing table.
    init_db(str(db_path))

    cols = _table_info_names()
    for col, _ in _OTICS_HW_COLUMNS:
        assert col in cols, f"{col} not retrofitted onto pre-existing hardware_devices table"

    # Idempotent: a second run reports already-present, not an error.
    engine = get_engine(str(db_path))
    results = run_additive_migration(engine, dry_run=False)
    otics_results = [
        r for r in results
        if r.table == "hardware_devices" and (r.column.startswith("modbus_") or r.column.startswith("bacnet_"))
    ]
    assert len(otics_results) == len(_OTICS_HW_COLUMNS)
    assert all(r.status == "already-present" for r in otics_results)


# ---------------------------------------------------------------------------
# Phase 154 HWLC-01/02: ssh_host_key_fingerprint/match_confidence/probe_status
# columns migrate additively onto a pre-existing hardware_devices table (the
# same legacy-DB retrofit scenario as the Phase 141 OTICS test above).
# ---------------------------------------------------------------------------


def test_identity_columns_migrate_onto_pre_existing_table(tmp_path: Path) -> None:
    """ssh_host_key_fingerprint/match_confidence/probe_status must retrofit onto
    a hardware_devices table that predates Phase 154 (not just get created
    fresh via create_all), and report already-present on a second run."""
    import sqlite3

    db_path = tmp_path / "identity.db"

    # Simulate a pre-Phase-154 database: init_db(), then drop the identity
    # columns back out so the table matches what a real legacy DB looks like.
    init_db(str(db_path))
    conn = sqlite3.connect(str(db_path))
    try:
        for col, _ in _IDENTITY_HW_COLUMNS:
            conn.execute(f"ALTER TABLE hardware_devices DROP COLUMN {col}")
        conn.commit()
    finally:
        conn.close()

    def _table_info_names() -> set[str]:
        conn = sqlite3.connect(str(db_path))
        try:
            rows = conn.execute("PRAGMA table_info(hardware_devices)").fetchall()
        finally:
            conn.close()
        return {row[1] for row in rows}

    assert "ssh_host_key_fingerprint" not in _table_info_names()

    # Re-running init_db (as any CLI/dashboard invocation does at startup)
    # must retrofit the missing columns onto the existing table.
    init_db(str(db_path))

    cols = _table_info_names()
    for col, _ in _IDENTITY_HW_COLUMNS:
        assert col in cols, f"{col} not retrofitted onto pre-existing hardware_devices table"

    # Idempotent: a second run reports already-present, not an error.
    engine = get_engine(str(db_path))
    results = run_additive_migration(engine, dry_run=False)
    identity_results = [
        r for r in results
        if r.table == "hardware_devices" and r.column in {c for c, _ in _IDENTITY_HW_COLUMNS}
    ]
    assert len(identity_results) == len(_IDENTITY_HW_COLUMNS)
    assert all(r.status == "already-present" for r in identity_results)


# ---------------------------------------------------------------------------
# Phase 146 DISC-04: scan_jobs is the first "pure" table (created only via
# Base.metadata.create_all, never a bespoke ALTER TABLE) to also require an
# additive migration — a legacy pre-Phase-146 scan_jobs table must gain the
# three new batch-progress columns via init_db(), without data loss.
# ---------------------------------------------------------------------------


def test_legacy_scan_jobs_table_gains_batch_progress_columns(tmp_path: Path) -> None:
    """A hand-created legacy scan_jobs table (no batch-progress columns)
    gains all three Phase 146 columns after init_db(), with prior rows intact."""
    import sqlite3

    from sqlalchemy import inspect as sa_inspect

    db_path = tmp_path / "legacy_scan_jobs.db"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            """
            CREATE TABLE scan_jobs (
                job_id TEXT PRIMARY KEY,
                status TEXT,
                target TEXT,
                profile TEXT,
                calibration TEXT,
                enable_nmap INTEGER
            )
            """
        )
        conn.execute(
            "INSERT INTO scan_jobs (job_id, status, target, profile, calibration, enable_nmap) "
            "VALUES ('job-1', 'queued', '10.0.0.0/24', 'standard', 'balanced', 1)"
        )
        conn.commit()
    finally:
        conn.close()

    engine = init_db(str(db_path))

    columns = {c["name"] for c in sa_inspect(engine).get_columns("scan_jobs")}
    for col, _ in _PHASE146_SCANJOB_COLUMNS:
        assert col in columns, f"{col} not migrated onto legacy scan_jobs table"

    # No data loss: the pre-existing row survives with its original values.
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute(
            "SELECT job_id, status, target FROM scan_jobs WHERE job_id = 'job-1'"
        ).fetchone()
    finally:
        conn.close()
    assert row == ("job-1", "queued", "10.0.0.0/24")


def test_scan_jobs_migration_idempotent(tmp_path: Path) -> None:
    """A second init_db() call is a safe no-op; run_additive_migration then
    reports all three scan_jobs columns as already-present."""
    db_path = tmp_path / "scan_jobs_idempotent.db"
    init_db(str(db_path))
    init_db(str(db_path))  # second call must not raise

    engine = get_engine(str(db_path))
    results = run_additive_migration(engine, dry_run=False)
    scanjob_results = [r for r in results if r.table == "scan_jobs"]
    assert len(scanjob_results) == len(_PHASE146_SCANJOB_COLUMNS)
    assert all(r.status == "already-present" for r in scanjob_results)


# ---------------------------------------------------------------------------
# Phase 159 HWLC-13: check-in scan mode's is_partial_scan marker column on
# hardware_devices.
# ---------------------------------------------------------------------------


def test_checkin_is_partial_scan_column_registered() -> None:
    """("is_partial_scan", "BOOLEAN") must be present in _ADDITIVE_MIGRATIONS
    under table hardware_devices."""
    assert _CHECKIN_HW_COLUMNS == (("is_partial_scan", "BOOLEAN"),)
    assert ("hardware_devices", _CHECKIN_HW_COLUMNS) in _ADDITIVE_MIGRATIONS


def test_checkin_is_partial_scan_migration_idempotent(tmp_path: Path) -> None:
    """A hand-created legacy hardware_devices table (no is_partial_scan
    column) gains the column via the additive-migration entry point, and a
    second run reports it as already-present without raising."""
    import sqlite3

    from sqlalchemy import inspect as sa_inspect

    db_path = tmp_path / "checkin.db"

    # Simulate a pre-Phase-159 database: init_db(), then drop the column back
    # out so the table matches what a real legacy DB looks like.
    init_db(str(db_path))
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("ALTER TABLE hardware_devices DROP COLUMN is_partial_scan")
        conn.commit()
    finally:
        conn.close()

    engine = get_engine(str(db_path))
    columns = {c["name"] for c in sa_inspect(engine).get_columns("hardware_devices")}
    assert "is_partial_scan" not in columns

    # First migration entry point run retrofits the column.
    run_additive_migration(engine, dry_run=False)
    columns = {c["name"] for c in sa_inspect(engine).get_columns("hardware_devices")}
    assert "is_partial_scan" in columns

    # Second run is idempotent — no exception, reports already-present.
    results = run_additive_migration(engine, dry_run=False)
    checkin_results = [
        r for r in results
        if r.table == "hardware_devices" and r.column == "is_partial_scan"
    ]
    assert len(checkin_results) == 1
    assert checkin_results[0].status == "already-present"


# ---------------------------------------------------------------------------
# Phase 191 SPKI-01: cert_spki_fingerprint column on crypto_endpoints.
# ---------------------------------------------------------------------------


def test_phase191_spki_fingerprint_column_registered() -> None:
    """("cert_spki_fingerprint", "VARCHAR(64)") must be present in
    _ADDITIVE_MIGRATIONS under table crypto_endpoints."""
    assert _PHASE191_COLUMNS == (("cert_spki_fingerprint", "VARCHAR(64)"),)
    assert ("crypto_endpoints", _PHASE191_COLUMNS) in _ADDITIVE_MIGRATIONS


def test_phase191_spki_fingerprint_migration_idempotent(tmp_path: Path) -> None:
    """A hand-created pre-Phase-191 crypto_endpoints table (no
    cert_spki_fingerprint column) gains the column via the additive-migration
    entry point, and a second run reports it as already-present without
    raising."""
    import sqlite3

    from sqlalchemy import inspect as sa_inspect

    db_path = tmp_path / "spki.db"

    # Simulate a pre-Phase-191 database: init_db(), then drop the column back
    # out so the table matches what a real legacy DB looks like.
    init_db(str(db_path))
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("ALTER TABLE crypto_endpoints DROP COLUMN cert_spki_fingerprint")
        conn.commit()
    finally:
        conn.close()

    engine = get_engine(str(db_path))
    columns = {c["name"] for c in sa_inspect(engine).get_columns("crypto_endpoints")}
    assert "cert_spki_fingerprint" not in columns

    # First migration entry point run retrofits the column.
    run_additive_migration(engine, dry_run=False)
    columns = {c["name"] for c in sa_inspect(engine).get_columns("crypto_endpoints")}
    assert "cert_spki_fingerprint" in columns

    # Second run is idempotent — no exception, reports already-present.
    results = run_additive_migration(engine, dry_run=False)
    spki_results = [
        r for r in results
        if r.table == "crypto_endpoints" and r.column == "cert_spki_fingerprint"
    ]
    assert len(spki_results) == 1
    assert spki_results[0].status == "already-present"


# ---------------------------------------------------------------------------
# Phase 229 FIND-13 D-12: push_payload_id column on crypto_endpoints.
# ---------------------------------------------------------------------------


def test_phase229_push_payload_id_column_registered() -> None:
    assert _PHASE229_COLUMNS == (("push_payload_id", "VARCHAR(64)"),)
    assert ("crypto_endpoints", _PHASE229_COLUMNS) in _ADDITIVE_MIGRATIONS


def test_phase229_push_payload_id_migration_idempotent(tmp_path: Path) -> None:
    import sqlite3

    from sqlalchemy import inspect as sa_inspect

    db_path = tmp_path / "p229.db"
    init_db(str(db_path))
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("ALTER TABLE crypto_endpoints DROP COLUMN push_payload_id")
        conn.commit()
    finally:
        conn.close()

    engine = get_engine(str(db_path))
    cols = {c["name"] for c in sa_inspect(engine).get_columns("crypto_endpoints")}
    assert "push_payload_id" not in cols

    run_additive_migration(engine, dry_run=False)
    cols = {c["name"] for c in sa_inspect(engine).get_columns("crypto_endpoints")}
    assert "push_payload_id" in cols

    results = run_additive_migration(engine, dry_run=False)
    rows = [
        r for r in results
        if r.table == "crypto_endpoints" and r.column == "push_payload_id"
    ]
    assert len(rows) == 1
    assert rows[0].status == "already-present"


# ---------------------------------------------------------------------------
# Phase 230 DETECT-01 D-02a: cert_eku_oids column on crypto_endpoints.
# ---------------------------------------------------------------------------


def test_phase230_cert_eku_oids_column_registered() -> None:
    assert _PHASE230_COLUMNS == (("cert_eku_oids", "TEXT"),)
    assert ("crypto_endpoints", _PHASE230_COLUMNS) in _ADDITIVE_MIGRATIONS


def test_phase230_cert_eku_oids_migration_idempotent(tmp_path: Path) -> None:
    import sqlite3

    from sqlalchemy import inspect as sa_inspect

    db_path = tmp_path / "p230.db"
    init_db(str(db_path))
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("ALTER TABLE crypto_endpoints DROP COLUMN cert_eku_oids")
        conn.commit()
    finally:
        conn.close()

    engine = get_engine(str(db_path))
    cols = {c["name"] for c in sa_inspect(engine).get_columns("crypto_endpoints")}
    assert "cert_eku_oids" not in cols

    run_additive_migration(engine, dry_run=False)
    cols = {c["name"] for c in sa_inspect(engine).get_columns("crypto_endpoints")}
    assert "cert_eku_oids" in cols

    results = run_additive_migration(engine, dry_run=False)
    rows = [
        r for r in results
        if r.table == "crypto_endpoints" and r.column == "cert_eku_oids"
    ]
    assert len(rows) == 1
    assert rows[0].status == "already-present"


# ---------------------------------------------------------------------------
# Phase 246 TLSENG-02 D-19: sslyze_fallback column on crypto_endpoints.
# ---------------------------------------------------------------------------


def test_phase246_sslyze_fallback_column_registered() -> None:
    assert _PHASE246_COLUMNS == (("sslyze_fallback", "VARCHAR(32)"),)
    assert ("crypto_endpoints", _PHASE246_COLUMNS) in _ADDITIVE_MIGRATIONS


def test_phase246_sslyze_fallback_migration_idempotent(tmp_path: Path) -> None:
    import sqlite3

    from sqlalchemy import inspect as sa_inspect

    db_path = tmp_path / "p246.db"
    init_db(str(db_path))
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("ALTER TABLE crypto_endpoints DROP COLUMN sslyze_fallback")
        conn.commit()
    finally:
        conn.close()

    engine = get_engine(str(db_path))
    cols = {c["name"] for c in sa_inspect(engine).get_columns("crypto_endpoints")}
    assert "sslyze_fallback" not in cols

    run_additive_migration(engine, dry_run=False)
    cols = {c["name"] for c in sa_inspect(engine).get_columns("crypto_endpoints")}
    assert "sslyze_fallback" in cols

    results = run_additive_migration(engine, dry_run=False)
    rows = [
        r for r in results
        if r.table == "crypto_endpoints" and r.column == "sslyze_fallback"
    ]
    assert len(rows) == 1
    assert rows[0].status == "already-present"


def test_phase246_sslyze_fallback_roundtrip(tmp_path: Path) -> None:
    from sqlalchemy.orm import sessionmaker

    from quirk.models import CryptoEndpoint

    db_path = tmp_path / "p246rt.db"
    init_db(str(db_path))
    engine = get_engine(str(db_path))
    Session = sessionmaker(bind=engine)
    with Session() as s:
        s.add(CryptoEndpoint(host="h", port=1, protocol="TLS", sslyze_fallback="api_error"))
        s.commit()
    with Session() as s:
        ep = s.query(CryptoEndpoint).filter_by(host="h").one()
        assert ep.sslyze_fallback == "api_error"


# ---------------------------------------------------------------------------
# Phase 277 review D-36 / Phase 278 D-20: tls_suite_check (renamed from the never-released
# broker_suite_check) and tls_weak_suites on crypto_endpoints.
# ---------------------------------------------------------------------------


def test_phase277_tls_suite_check_columns_registered() -> None:
    import quirk.db as qdb

    assert qdb._PHASE277_COLUMNS == (
        ("tls_suite_check", "VARCHAR(8)"),
        ("tls_weak_suites", "VARCHAR(900)"),
    )
    assert ("crypto_endpoints", qdb._PHASE277_COLUMNS) in _ADDITIVE_MIGRATIONS


def test_phase277_tls_suite_check_migration_idempotent_and_old_rows_read_null(
    tmp_path: Path,
) -> None:
    """A database from before the columns keeps its rows; they read NULL (not enumerated)."""
    import sqlite3

    from sqlalchemy import inspect as sa_inspect
    from sqlalchemy.orm import sessionmaker

    from quirk.models import CryptoEndpoint

    db_path = tmp_path / "p277.db"
    init_db(str(db_path))
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            "INSERT INTO crypto_endpoints (host, port, protocol) VALUES ('old', 9093, 'KAFKA-TLS')"
        )
        conn.execute("ALTER TABLE crypto_endpoints DROP COLUMN tls_suite_check")
        conn.execute("ALTER TABLE crypto_endpoints DROP COLUMN tls_weak_suites")
        conn.commit()
    finally:
        conn.close()

    engine = get_engine(str(db_path))
    names = {c["name"] for c in sa_inspect(engine).get_columns("crypto_endpoints")}
    assert not ({"tls_suite_check", "tls_weak_suites"} & names)
    run_additive_migration(engine, dry_run=False)
    names = {c["name"] for c in sa_inspect(engine).get_columns("crypto_endpoints")}
    assert {"tls_suite_check", "tls_weak_suites"} <= names
    again = run_additive_migration(engine, dry_run=False)
    assert sorted(
        r.status for r in again
        if r.table == "crypto_endpoints" and r.column in ("tls_suite_check", "tls_weak_suites")
    ) == ["already-present", "already-present"]

    Session = sessionmaker(bind=engine)
    with Session() as s:
        old = s.query(CryptoEndpoint).filter_by(host="old").one()
        assert old.tls_suite_check is None and old.tls_weak_suites is None
        s.add(CryptoEndpoint(host="new", port=9093, protocol="KAFKA-TLS",
                             tls_suite_check="weak", tls_weak_suites="TLS_RSA_WITH_NULL_SHA"))
        s.commit()
    with Session() as s:
        new = s.query(CryptoEndpoint).filter_by(host="new").one()
        assert (new.tls_suite_check, new.tls_weak_suites) == ("weak", "TLS_RSA_WITH_NULL_SHA")


def test_phase278_a_development_database_keeps_the_old_column_unread(tmp_path: Path) -> None:
    """D-20: a database made while the column was still called broker_suite_check opens on this
    tree, gains both new columns, keeps the old one as an unread leftover and writes new rows."""
    import sqlite3

    from sqlalchemy import inspect as sa_inspect
    from sqlalchemy.orm import sessionmaker

    from quirk.models import CryptoEndpoint

    db_path = tmp_path / "dev.db"
    init_db(str(db_path))
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("ALTER TABLE crypto_endpoints DROP COLUMN tls_suite_check")
        conn.execute("ALTER TABLE crypto_endpoints DROP COLUMN tls_weak_suites")
        conn.execute("ALTER TABLE crypto_endpoints ADD COLUMN broker_suite_check VARCHAR(8)")
        conn.execute(
            "INSERT INTO crypto_endpoints (host, port, protocol, broker_suite_check) "
            "VALUES ('dev', 9093, 'KAFKA-TLS', 'weak')"
        )
        conn.commit()
    finally:
        conn.close()
    engine = get_engine(str(db_path))
    run_additive_migration(engine, dry_run=False)
    names = {c["name"] for c in sa_inspect(engine).get_columns("crypto_endpoints")}
    assert {"tls_suite_check", "tls_weak_suites", "broker_suite_check"} <= names
    Session = sessionmaker(bind=engine)
    with Session() as s:
        row = s.query(CryptoEndpoint).filter_by(host="dev").one()
        assert row.tls_suite_check is None and row.tls_weak_suites is None  # nothing is copied
        s.add(CryptoEndpoint(host="new", port=9093, protocol="KAFKA-TLS", tls_suite_check="clean"))
        s.commit()


# ---------------------------------------------------------------------------
# Phase 258 CAL-01 D-01 / CAL-05 D-10 / D-04 / A-04: per-scan calibration and
# closure-state tables, merge-run calibration columns, push schema_version.
# The quirk.db names are imported inside each test so a missing name is a red
# test, not a collection error for the whole module.
# ---------------------------------------------------------------------------


def _phase258_names():
    import quirk.db as qdb

    return qdb._PHASE258_MERGE_RUN_COLUMNS, qdb._PHASE258_SENSOR_PUSH_COLUMNS


def test_phase258_columns_registered() -> None:
    merge_cols, push_cols = _phase258_names()
    assert merge_cols == (
        ("calibration_profile", "VARCHAR(16)"),
        ("calibration_overrides_json", "TEXT"),
    )
    assert push_cols == (("schema_version", "VARCHAR(16)"),)
    assert ("merge_runs", merge_cols) in _ADDITIVE_MIGRATIONS
    assert ("sensor_pushes", push_cols) in _ADDITIVE_MIGRATIONS


def test_phase258_fresh_init_creates_tables_idempotently(tmp_path: Path) -> None:
    from sqlalchemy import inspect as sa_inspect

    import quirk.db as qdb

    assert callable(qdb._ensure_scan_calibration_table)
    assert callable(qdb._ensure_scan_closure_state_table)
    db_path = tmp_path / "p258_fresh.db"
    init_db(str(db_path))
    init_db(str(db_path))  # second call is a no-op
    insp = sa_inspect(get_engine(str(db_path)))
    cal = {c["name"]: c for c in insp.get_columns("scan_calibration")}
    assert set(cal) == {"scan_run_id", "profile", "overrides_json", "recorded_at"}
    assert insp.get_pk_constraint("scan_calibration")["constrained_columns"] == ["scan_run_id"]
    assert cal["overrides_json"]["nullable"] is True
    assert cal["profile"]["nullable"] is False
    closure = {c["name"]: c for c in insp.get_columns("scan_closure_state")}
    assert set(closure) == {"scan_run_id", "reason_key", "computed_at"}
    assert insp.get_pk_constraint("scan_closure_state")["constrained_columns"] == ["scan_run_id"]
    assert closure["reason_key"]["nullable"] is True


def _seed_pre258(db_path: Path) -> None:
    """A pre-258 database: merge_runs and sensor_pushes without the new columns,
    and neither new table."""
    import sqlite3

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            "CREATE TABLE merge_runs (id INTEGER PRIMARY KEY, scan_id VARCHAR(64) NOT NULL, "
            "merged_at DATETIME NOT NULL, endpoint_count INTEGER NOT NULL, "
            "sensor_count INTEGER NOT NULL, score INTEGER, coverage_warning_json TEXT)"
        )
        conn.execute(
            "INSERT INTO merge_runs (scan_id, merged_at, endpoint_count, sensor_count, score) "
            "VALUES ('m1', '2026-12-01 00:00:00', 3, 1, 70)"
        )
        conn.execute(
            "CREATE TABLE sensor_pushes (id INTEGER PRIMARY KEY, payload_id VARCHAR(64) NOT NULL, "
            "sensor_id VARCHAR(36) NOT NULL, received_at DATETIME NOT NULL)"
        )
        conn.commit()
    finally:
        conn.close()


def test_phase258_pre258_db_gains_columns_via_init_db(tmp_path: Path) -> None:
    import sqlite3

    from sqlalchemy import inspect as sa_inspect

    db_path = tmp_path / "p258_legacy_init.db"
    _seed_pre258(db_path)
    engine = init_db(str(db_path))
    insp = sa_inspect(engine)
    merge = {c["name"] for c in insp.get_columns("merge_runs")}
    assert {"calibration_profile", "calibration_overrides_json"} <= merge
    assert "schema_version" in {c["name"] for c in insp.get_columns("sensor_pushes")}
    assert insp.has_table("scan_calibration")
    assert insp.has_table("scan_closure_state")
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute(
            "SELECT scan_id, score, calibration_profile FROM merge_runs"
        ).fetchone()
    finally:
        conn.close()
    assert row == ("m1", 70, None)


def test_phase258_pre258_db_migrate_dry_run_then_apply_idempotent(tmp_path: Path) -> None:
    from sqlalchemy import inspect as sa_inspect

    db_path = tmp_path / "p258_legacy_migrate.db"
    _seed_pre258(db_path)
    engine = get_engine(str(db_path))
    wanted = {
        ("merge_runs", "calibration_profile"),
        ("merge_runs", "calibration_overrides_json"),
        ("sensor_pushes", "schema_version"),
    }

    dry = run_additive_migration(engine, dry_run=True)
    dry_status = {(r.table, r.column): r.status for r in dry if (r.table, r.column) in wanted}
    assert dry_status == {k: "added" for k in wanted}
    cols = {c["name"] for c in sa_inspect(engine).get_columns("merge_runs")}
    assert "calibration_profile" not in cols  # dry-run wrote nothing

    run_additive_migration(engine, dry_run=False)
    insp = sa_inspect(engine)
    assert {"calibration_profile", "calibration_overrides_json"} <= {
        c["name"] for c in insp.get_columns("merge_runs")
    }
    assert "schema_version" in {c["name"] for c in insp.get_columns("sensor_pushes")}

    again = run_additive_migration(engine, dry_run=False)
    again_status = {(r.table, r.column): r.status for r in again if (r.table, r.column) in wanted}
    assert again_status == {k: "already-present" for k in wanted}


# ---------------------------------------------------------------------------
# Phase 259 HWCVE-01 (D-01 / A-01): firmware_version + firmware_os_family on
# hardware_devices. Nullable, additive, never backfilled.
# ---------------------------------------------------------------------------

_FIRMWARE_COLS = ("firmware_version", "firmware_os_family")


def test_phase259_firmware_columns_registered() -> None:
    from quirk.db import _FIRMWARE_HW_COLUMNS

    assert _FIRMWARE_HW_COLUMNS == (
        ("firmware_version", "VARCHAR(64)"),
        ("firmware_os_family", "VARCHAR(32)"),
    )
    assert ("hardware_devices", _FIRMWARE_HW_COLUMNS) in _ADDITIVE_MIGRATIONS


def test_phase259_firmware_model_columns_nullable_and_bounded() -> None:
    from quirk.models import HardwareDevice

    cols = HardwareDevice.__table__.c
    assert cols.firmware_version.nullable is True
    assert cols.firmware_version.type.length == 64
    assert cols.firmware_os_family.nullable is True
    assert cols.firmware_os_family.type.length == 32


def test_phase259_firmware_migration_idempotent(tmp_path: Path) -> None:
    """A legacy hardware_devices table without the two columns gains both via
    the additive-migration entry point; a second run reports already-present."""
    import sqlite3

    from sqlalchemy import inspect as sa_inspect

    db_path = tmp_path / "firmware.db"
    init_db(str(db_path))
    conn = sqlite3.connect(str(db_path))
    try:
        for col in _FIRMWARE_COLS:
            conn.execute(f"ALTER TABLE hardware_devices DROP COLUMN {col}")
        conn.commit()
    finally:
        conn.close()

    engine = get_engine(str(db_path))
    columns = {c["name"] for c in sa_inspect(engine).get_columns("hardware_devices")}
    assert not columns & set(_FIRMWARE_COLS)

    run_additive_migration(engine, dry_run=False)
    columns = {c["name"] for c in sa_inspect(engine).get_columns("hardware_devices")}
    assert set(_FIRMWARE_COLS) <= columns

    results = run_additive_migration(engine, dry_run=False)
    status = {
        r.column: r.status for r in results
        if r.table == "hardware_devices" and r.column in _FIRMWARE_COLS
    }
    assert status == {col: "already-present" for col in _FIRMWARE_COLS}


# ---------------------------------------------------------------------------
# Phase 260 SECG-07 (D-15): scheduled_runs.failure_reason. Nullable, additive,
# never backfilled; the scheduler daemon records why a dispatch failed.
# ---------------------------------------------------------------------------

_LEGACY_SCHEDULED_RUNS_DDL = (
    "CREATE TABLE scheduled_runs ("
    "id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "schedule_id INTEGER NOT NULL, "
    "dispatched_at DATETIME NOT NULL, "
    "completed_at DATETIME, "
    "status VARCHAR(16) NOT NULL, "
    "scan_output_path TEXT, "
    "scan_id VARCHAR(64))"
)


def _seed_pre260_scheduled_runs(db_path: Path) -> None:
    import sqlite3

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(_LEGACY_SCHEDULED_RUNS_DDL)
        conn.execute(
            "INSERT INTO scheduled_runs (schedule_id, dispatched_at, status) "
            "VALUES (1, '2026-12-01 00:00:00', 'failed')"
        )
        conn.commit()
    finally:
        conn.close()


def test_phase260_scheduled_run_failure_reason_registered() -> None:
    from quirk.db import _PHASE260_SCHEDULED_RUN_COLUMNS

    assert _PHASE260_SCHEDULED_RUN_COLUMNS == (("failure_reason", "TEXT"),)
    assert ("scheduled_runs", _PHASE260_SCHEDULED_RUN_COLUMNS) in _ADDITIVE_MIGRATIONS


def test_phase260_failure_reason_model_column_nullable() -> None:
    from quirk.models import ScheduledRun

    assert ScheduledRun.__table__.c.failure_reason.nullable is True


def test_phase260_failure_reason_migration_idempotent(tmp_path: Path) -> None:
    """A legacy scheduled_runs table without failure_reason gains it through
    init_db, and through ``quirk db migrate`` (dry-run lists it, apply adds it,
    a second run reports already-present). Existing rows read NULL."""
    import sqlite3

    from sqlalchemy import inspect as sa_inspect

    # Leg 1: init_db upgrades a legacy DB.
    init_path = tmp_path / "p260_legacy_init.db"
    _seed_pre260_scheduled_runs(init_path)
    engine = init_db(str(init_path))
    cols = {c["name"] for c in sa_inspect(engine).get_columns("scheduled_runs")}
    assert "failure_reason" in cols
    conn = sqlite3.connect(str(init_path))
    try:
        row = conn.execute(
            "SELECT schedule_id, status, failure_reason FROM scheduled_runs"
        ).fetchone()
    finally:
        conn.close()
    assert row == (1, "failed", None)

    # Leg 2: run_additive_migration (quirk db migrate) on a legacy DB.
    mig_path = tmp_path / "p260_legacy_migrate.db"
    _seed_pre260_scheduled_runs(mig_path)
    engine = get_engine(str(mig_path))
    key = ("scheduled_runs", "failure_reason")

    dry = run_additive_migration(engine, dry_run=True)
    assert {(r.table, r.column): r.status for r in dry}.get(key) == "added"
    cols = {c["name"] for c in sa_inspect(engine).get_columns("scheduled_runs")}
    assert "failure_reason" not in cols  # dry-run wrote nothing

    run_additive_migration(engine, dry_run=False)
    cols = {c["name"] for c in sa_inspect(engine).get_columns("scheduled_runs")}
    assert "failure_reason" in cols

    again = run_additive_migration(engine, dry_run=False)
    assert {(r.table, r.column): r.status for r in again}.get(key) == "already-present"


# Phase 260 SECG-03: the sensors column (260 review WR-07; same shape as the
# scheduled_runs test above and the 258/259 additive-column tests).
_LEGACY_SENSORS_DDL = (
    "CREATE TABLE sensors ("
    "sensor_id VARCHAR(36) PRIMARY KEY, "
    "segment VARCHAR(255) NOT NULL, "
    "engagement VARCHAR(255), "
    "enrolled_at DATETIME NOT NULL, "
    "last_push_at DATETIME, "
    "expected_cadence_minutes INTEGER NOT NULL, "
    "sensor_version VARCHAR(255))"
)
_LEGACY_SENSOR_ID = "11111111-1111-4111-8111-111111111111"


def _seed_pre260_sensors(db_path: Path) -> None:
    import sqlite3

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(_LEGACY_SENSORS_DDL)
        conn.execute(
            "INSERT INTO sensors (sensor_id, segment, enrolled_at, expected_cadence_minutes) "
            f"VALUES ('{_LEGACY_SENSOR_ID}', 'seg-a', '2026-12-01 00:00:00', 60)"
        )
        conn.commit()
    finally:
        conn.close()


def test_phase260_sensors_column_registered() -> None:
    from quirk.db import _PHASE260_SENSOR_COLUMNS
    from quirk.models import Sensor

    assert _PHASE260_SENSOR_COLUMNS == (("v2_push_at", "DATETIME"),)
    assert ("sensors", _PHASE260_SENSOR_COLUMNS) in _ADDITIVE_MIGRATIONS
    assert Sensor.__table__.c.v2_push_at.nullable is True


def test_phase260_sensors_column_migration_idempotent(tmp_path: Path) -> None:
    """A sensors table from before Phase 260 gains the new column through
    init_db, and through ``quirk db migrate`` (dry-run lists it, apply adds it,
    a second run reports already-present). The enrolled row reads NULL, and an
    ORM query on Sensor works after the upgrade."""
    import sqlite3

    from sqlalchemy import inspect as sa_inspect
    from sqlalchemy.orm import Session

    from quirk.models import Sensor

    # Leg 1: init_db upgrades a legacy DB.
    init_path = tmp_path / "p260_legacy_sensors_init.db"
    _seed_pre260_sensors(init_path)
    engine = init_db(str(init_path))
    cols = {c["name"] for c in sa_inspect(engine).get_columns("sensors")}
    assert "v2_push_at" in cols
    conn = sqlite3.connect(str(init_path))
    try:
        row = conn.execute("SELECT sensor_id, v2_push_at FROM sensors").fetchone()
    finally:
        conn.close()
    assert row == (_LEGACY_SENSOR_ID, None)
    with Session(engine) as session:
        sensor = session.get(Sensor, _LEGACY_SENSOR_ID)
        assert sensor is not None and sensor.v2_push_at is None

    # Leg 2: run_additive_migration (quirk db migrate) on a legacy DB.
    mig_path = tmp_path / "p260_legacy_sensors_migrate.db"
    _seed_pre260_sensors(mig_path)
    engine = get_engine(str(mig_path))
    col_id = ("sensors", "v2_push_at")

    dry = run_additive_migration(engine, dry_run=True)
    assert {(r.table, r.column): r.status for r in dry}.get(col_id) == "added"
    cols = {c["name"] for c in sa_inspect(engine).get_columns("sensors")}
    assert "v2_push_at" not in cols  # dry-run wrote nothing

    added = run_additive_migration(engine, dry_run=False)
    assert {(r.table, r.column): r.status for r in added}.get(col_id) == "added"
    cols = {c["name"] for c in sa_inspect(engine).get_columns("sensors")}
    assert "v2_push_at" in cols

    again = run_additive_migration(engine, dry_run=False)
    assert {(r.table, r.column): r.status for r in again}.get(col_id) == "already-present"


# ---------------------------------------------------------------------------
# Phase 262 HWSCOPE-01 (D-01/D-04): hardware_devices per-scan keys
# ---------------------------------------------------------------------------


def test_phase262_scope_columns_registered() -> None:
    from quirk.db import _PHASE262_HW_SCOPE_COLUMNS

    assert _PHASE262_HW_SCOPE_COLUMNS == (
        ("scan_run_id", "VARCHAR(64)"),
        ("push_payload_id", "VARCHAR(64)"),
    )
    assert ("hardware_devices", _PHASE262_HW_SCOPE_COLUMNS) in _ADDITIVE_MIGRATIONS


def test_phase262_model_columns_nullable_and_bounded() -> None:
    from sqlalchemy import Integer, String

    from quirk.models import HardwareDevice

    cols = HardwareDevice.__table__.c
    for name in ("scan_run_id", "push_payload_id"):
        assert cols[name].nullable is True
        assert isinstance(cols[name].type, String)
        assert cols[name].type.length == 64
    assert cols.scan_run_id.index is True
    assert not cols.push_payload_id.index
    assert "scan_id" in cols
    assert isinstance(cols.scan_id.type, Integer)


def test_phase262_pre262_db_upgrades_in_place(tmp_path: Path) -> None:
    import sqlite3

    db_path = tmp_path / "p262_legacy.db"
    init_db(str(db_path)).dispose()

    conn = sqlite3.connect(str(db_path))
    try:
        # SQLite refuses to drop an indexed column: drop the index first.
        conn.execute("DROP INDEX ix_hardware_devices_scan_run_id")
        conn.execute("ALTER TABLE hardware_devices DROP COLUMN scan_run_id")
        conn.execute("ALTER TABLE hardware_devices DROP COLUMN push_payload_id")
        for i in range(3):
            conn.execute(
                "INSERT INTO hardware_devices (host, port, vendor, pqc_status,"
                " confidence, fingerprint_method, scanned_at, remediation_tier)"
                " VALUES (?, 443, 'Acme', 'unknown', 'low', 'banner',"
                " '2026-01-01 00:00:00', 'Tier N/A')",
                (f"10.0.0.{i}",),
            )
        conn.commit()
    finally:
        conn.close()

    init_db(str(db_path)).dispose()

    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute(
            "SELECT scan_run_id, push_payload_id FROM hardware_devices"
        ).fetchall()
        idx = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index'"
            " AND name='ix_hardware_devices_scan_run_id'"
        ).fetchall()
    finally:
        conn.close()
    assert len(rows) == 3
    assert all(r == (None, None) for r in rows)
    assert idx == [("ix_hardware_devices_scan_run_id",)]


def test_phase262_migration_idempotent(tmp_path: Path) -> None:
    import sqlite3

    db_path = tmp_path / "p262_idem.db"
    init_db(str(db_path)).dispose()
    init_db(str(db_path)).dispose()
    conn = sqlite3.connect(str(db_path))
    try:
        idx = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index'"
            " AND name='ix_hardware_devices_scan_run_id'"
        ).fetchall()
    finally:
        conn.close()
    assert len(idx) == 1


# ---------------------------------------------------------------------------
# Phase 264 SENSOR-11 D-10: scanned_at on sensor_pushes. Nullable, additive,
# never backfilled (pre-264 rows order by received_at).
# ---------------------------------------------------------------------------


def _phase264_names():
    import quirk.db as qdb

    return qdb._PHASE264_SENSOR_PUSH_COLUMNS


def test_phase264_columns_registered() -> None:
    push_cols = _phase264_names()
    assert push_cols == (("scanned_at", "DATETIME"),)
    assert ("sensor_pushes", push_cols) in _ADDITIVE_MIGRATIONS


def _seed_pre264(db_path: Path) -> None:
    """A pre-264 database: sensor_pushes with schema_version but no scanned_at,
    holding one accepted push."""
    import sqlite3

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            "CREATE TABLE sensor_pushes (id INTEGER PRIMARY KEY, payload_id VARCHAR(64) NOT NULL, "
            "sensor_id VARCHAR(36) NOT NULL, received_at DATETIME NOT NULL, "
            "schema_version VARCHAR(16))"
        )
        conn.execute(
            "INSERT INTO sensor_pushes (payload_id, sensor_id, received_at, schema_version) "
            "VALUES ('p1', 's1', '2026-12-01 00:00:00', '1.2.0')"
        )
        conn.commit()
    finally:
        conn.close()


def test_phase264_pre264_db_gains_column_via_init_db(tmp_path: Path) -> None:
    import sqlite3

    from sqlalchemy import inspect as sa_inspect

    db_path = tmp_path / "p264_legacy_init.db"
    _seed_pre264(db_path)
    engine = init_db(str(db_path))
    insp = sa_inspect(engine)
    cols = {c["name"]: c for c in insp.get_columns("sensor_pushes")}
    assert "scanned_at" in cols
    assert cols["scanned_at"]["nullable"] is True
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute(
            "SELECT payload_id, received_at, scanned_at FROM sensor_pushes"
        ).fetchone()
    finally:
        conn.close()
    assert row == ("p1", "2026-12-01 00:00:00", None)  # kept, not backfilled


def test_phase264_pre264_db_migrate_dry_run_then_apply_idempotent(tmp_path: Path) -> None:
    from sqlalchemy import inspect as sa_inspect

    db_path = tmp_path / "p264_legacy_migrate.db"
    _seed_pre264(db_path)
    engine = get_engine(str(db_path))
    key = ("sensor_pushes", "scanned_at")

    dry = run_additive_migration(engine, dry_run=True)
    assert {(r.table, r.column): r.status for r in dry}.get(key) == "added"
    cols = {c["name"] for c in sa_inspect(engine).get_columns("sensor_pushes")}
    assert "scanned_at" not in cols  # dry-run wrote nothing

    run_additive_migration(engine, dry_run=False)
    cols = {c["name"] for c in sa_inspect(engine).get_columns("sensor_pushes")}
    assert "scanned_at" in cols

    again = run_additive_migration(engine, dry_run=False)
    assert {(r.table, r.column): r.status for r in again}.get(key) == "already-present"
