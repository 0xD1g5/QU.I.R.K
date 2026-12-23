"""Shared query helpers over ``quirk.models`` used by more than one call site.

Phase 154 WR-02: the "latest successful HardwareDevice row per (host, port)"
subquery + join + same-second tie-break dedupe block was hand-duplicated
verbatim across four call sites (dashboard findings/components projections,
merge/CBOM, CLI/PDF/DOCX report writer). Factoring it into a single helper
means there is now exactly one place that documents the
``HardwareDevice``-projection contract ("every reader filters on
``probe_status == 'success'``"), and exactly one place to unit-test the
tie-break/dedup logic instead of four.
"""

from __future__ import annotations

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from quirk.models import HardwareDevice


def latest_successful_hardware_devices(session: Session) -> list[HardwareDevice]:
    """Fleet query: return one ``HardwareDevice`` row per ``(host, port)``:
    the most recent row with ``probe_status == "success"``, across every scan.
    Fleet surfaces use this; per-scan surfaces use
    ``scan_hardware_devices()`` (Phase 262 D-03).

    Phase 154 D-13/D-14: a currently-failing re-probe never displaces a
    device's last-known-good state — the device stays present with its most
    recent successful observation instead of vanishing. Pre-Phase-154 rows
    (``probe_status IS NULL``) are excluded until the device is re-scanned
    (D-06 append-only; no backfill). Scope is therefore "every device with a
    successful observation on record", not just the latest scan run —
    bounded by ``scan.hardware_history_retention_days``'s retention purge.

    Two rows for the same ``(host, port)`` can share an identical
    ``scanned_at`` (same-second writes); the highest-``id`` row is kept so
    the join never emits both (Phase 154 D-13 tie-break dedupe).

    Every writer of ``HardwareDevice`` must set ``probe_status`` for its
    rows to be visible here — see run_scan.py's SNMP-only bulk-fingerprint
    branch (Phase 154 CR-01) for the shape of a bug this contract catches.
    """
    latest_success = (
        session.query(
            HardwareDevice.host,
            HardwareDevice.port,
            func.max(HardwareDevice.scanned_at).label("max_ts"),
        )
        .filter(HardwareDevice.probe_status == "success")
        .group_by(HardwareDevice.host, HardwareDevice.port)
        .subquery()
    )
    devices = (
        session.query(HardwareDevice)
        .join(latest_success, and_(
            HardwareDevice.host == latest_success.c.host,
            HardwareDevice.port == latest_success.c.port,
            HardwareDevice.scanned_at == latest_success.c.max_ts,
        ))
        .all()
    )

    by_key: dict[tuple, HardwareDevice] = {}
    for device in devices:
        key = (device.host, device.port)
        if key not in by_key or device.id > by_key[key].id:
            by_key[key] = device
    return list(by_key.values())


def scan_hardware_devices(
    session: Session,
    *,
    scan_run_ids=(),
    push_payload_ids=(),
) -> list[HardwareDevice]:
    """Per-scan query: one ``HardwareDevice`` row per ``(host, port)``, the
    newest ``probe_status == "success"`` row inside the given scan scope.

    Phase 262 HWSCOPE-01 D-03: a scan's report shows that scan's own
    successful rows only. There is no carry-forward from another scan: a
    device whose only in-scope row failed is absent, even if an earlier or
    later scan has a success row for it. The scope filter is applied inside
    the ``max(scanned_at)`` subquery AND on the outer query, so a later
    check-in row (or a same-second out-of-scope row with a higher id) can
    never hide or replace the in-scope row. Highest-``id`` tie-break as in
    ``latest_successful_hardware_devices()``.

    D-04: rows with NULL ``scan_run_id`` / ``push_payload_id`` (written before
    5.33) never match. An empty scope returns ``[]``, never the fleet.
    """
    run_ids = tuple(sorted({v for v in scan_run_ids if v}))
    payload_ids = tuple(sorted({v for v in push_payload_ids if v}))
    clauses = []
    if run_ids:
        clauses.append(HardwareDevice.scan_run_id.in_(run_ids))
    if payload_ids:
        clauses.append(HardwareDevice.push_payload_id.in_(payload_ids))
    if not clauses:
        return []
    scope = or_(*clauses)

    latest_success = (
        session.query(
            HardwareDevice.host,
            HardwareDevice.port,
            func.max(HardwareDevice.scanned_at).label("max_ts"),
        )
        .filter(HardwareDevice.probe_status == "success", scope)
        .group_by(HardwareDevice.host, HardwareDevice.port)
        .subquery()
    )
    devices = (
        session.query(HardwareDevice)
        .join(latest_success, and_(
            HardwareDevice.host == latest_success.c.host,
            HardwareDevice.port == latest_success.c.port,
            HardwareDevice.scanned_at == latest_success.c.max_ts,
        ))
        .filter(HardwareDevice.probe_status == "success", scope)
        .all()
    )

    by_key: dict[tuple, HardwareDevice] = {}
    for device in devices:
        key = (device.host, device.port)
        if key not in by_key or device.id > by_key[key].id:
            by_key[key] = device
    return list(by_key.values())


def recent_successful_hardware_rows(session: Session, host: str, port: int, limit: int = 3) -> list[HardwareDevice]:
    """Return up to *limit* most recent ``HardwareDevice`` rows for one
    ``(host, port)``, newest first — the last M rows with
    ``probe_status == "success"`` (single home alongside
    ``latest_successful_hardware_devices()``, Phase 154 WR-02 lesson).
    Ordered ``scanned_at`` desc then ``id`` desc (highest-id tie-break).
    Extends LIMIT-1 to LIMIT M for Phase 155's N-of-M window (D-02).
    Returns ``[]`` when empty.
    """
    q = session.query(HardwareDevice).filter(HardwareDevice.host == host, HardwareDevice.port == port, HardwareDevice.probe_status == "success")
    return (
        q.order_by(HardwareDevice.scanned_at.desc(), HardwareDevice.id.desc())
        .limit(limit)
        .all()
    )


def scan_hardware_rows(
    session: Session,
    host: str,
    port: int,
    *,
    scan_run_ids=(),
    push_payload_ids=(),
    limit: int = 3,
) -> list[HardwareDevice]:
    """Scoped form of ``recent_successful_hardware_rows()``: up to *limit*
    successful rows for one ``(host, port)``, newest first, drawn only from
    the given scan scope (Phase 262 D-05 amendment, review WR-02).

    A per-scan report derives its lifecycle drift from these rows, so an old
    value can never come from another scan or engagement that probed the same
    address. Same scope rules as ``scan_hardware_devices()``: legacy NULL-key
    rows never match (D-04) and an empty scope returns ``[]``, never the
    fleet.
    """
    run_ids = tuple(sorted({v for v in scan_run_ids if v}))
    payload_ids = tuple(sorted({v for v in push_payload_ids if v}))
    clauses = []
    if run_ids:
        clauses.append(HardwareDevice.scan_run_id.in_(run_ids))
    if payload_ids:
        clauses.append(HardwareDevice.push_payload_id.in_(payload_ids))
    if not clauses:
        return []
    return (
        session.query(HardwareDevice)
        .filter(
            HardwareDevice.host == host,
            HardwareDevice.port == port,
            HardwareDevice.probe_status == "success",
            or_(*clauses),
        )
        .order_by(HardwareDevice.scanned_at.desc(), HardwareDevice.id.desc())
        .limit(limit)
        .all()
    )


def vendor_fleet_snapshot(session: Session, vendor: str, limit: int = 3) -> list[HardwareDevice]:
    """Return up to *limit* ``HardwareDevice`` rows for one ``vendor``,
    newest-first, deduped to exactly ONE row per distinct ``(host, port)``
    (Phase 160 HWLC-17).

    This is the vendor-level analogue of
    ``latest_successful_hardware_devices()`` — NOT a raw row-history query
    like ``recent_successful_hardware_rows()``. Deduping to one row per
    distinct ``(host, port)`` FIRST is what prevents a single
    repeatedly-rescanned host (e.g. under Phase 159's check-in cadence) from
    occupying multiple slots of the N-of-M window and defeating the
    fleet-wide confirmation gate (RESEARCH.md Pitfall 1).

    Excludes rows whose ``probe_status != "success"`` and rows whose
    ``vendor`` does not exactly equal the requested ``vendor`` string
    (including the literal ``"Unknown"`` vendor — no special-casing).
    Returns ``[]`` for a vendor with no successful rows. Deterministic when
    two devices share an identical ``scanned_at`` (tie-broken by ``id``
    desc), matching ``latest_successful_hardware_devices()``'s tie-break
    convention.
    """
    latest_success = (
        session.query(
            HardwareDevice.host,
            HardwareDevice.port,
            func.max(HardwareDevice.scanned_at).label("max_ts"),
        )
        .filter(HardwareDevice.probe_status == "success", HardwareDevice.vendor == vendor)
        .group_by(HardwareDevice.host, HardwareDevice.port)
        .subquery()
    )
    devices = (
        session.query(HardwareDevice)
        .join(latest_success, and_(
            HardwareDevice.host == latest_success.c.host,
            HardwareDevice.port == latest_success.c.port,
            HardwareDevice.scanned_at == latest_success.c.max_ts,
        ))
        .order_by(HardwareDevice.scanned_at.desc(), HardwareDevice.id.desc())
        .all()
    )

    by_key: dict[tuple, HardwareDevice] = {}
    for device in devices:
        key = (device.host, device.port)
        if key not in by_key or device.id > by_key[key].id:
            by_key[key] = device
    result = list(by_key.values())
    result.sort(key=lambda d: (d.scanned_at, d.id), reverse=True)
    return result[:limit]
