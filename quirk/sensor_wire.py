"""Model-derived sensor push wire codec (Phase 248, SENSOR-07 / SENSOR-08).

One place decides which ``CryptoEndpoint`` columns travel sensor -> console.
The pushed set is derived from ``CryptoEndpoint.__table__.columns`` minus
``CONSOLE_ASSIGNED``, so a new model column is pushed automatically instead of
being silently dropped by a hand-maintained key list (SPKI-01, N1).

This module is imported by the frozen sensor build: it must never import
fastapi or ``quirk.dashboard``.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer

from quirk.models import CryptoEndpoint

# Columns the console assigns itself; a sensor never supplies them (a forged
# value in a finding is ignored, see decode_finding).
CONSOLE_ASSIGNED: dict[str, str] = {
    "id": "console autoincrement primary key; the console assigns its own on insert",
    "push_payload_id": (
        "console stamps SensorPush.payload_id on ingest; _assemble_union selects "
        "on it (WR-02)"
    ),
    "scan_run_id": (
        "sensor rows never carry one; closure, burndown and scope signature treat "
        "its absence as sensor-origin (scope_signature.py)"
    ),
}

# Envelope top-level values override these per-finding keys on ingest.
ENVELOPE_AUTHORITATIVE = frozenset({"sensor_id", "segment"})

PUSHED_COLUMNS = tuple(
    c for c in CryptoEndpoint.__table__.columns if c.name not in CONSOLE_ASSIGNED
)

# Passed through byte-for-byte: never path-normalised, parsed or re-dumped (D-12).
VERBATIM_COLUMNS = frozenset(
    {c.name for c in PUSHED_COLUMNS if c.name.endswith("_json")}
    | {"cert_subject", "cert_issuer", "service_detail", "tls_enum_notes"}
)

# Mirror routes/sensor.py _BODY_LIMIT / _MAX_DECOMPRESS_BYTES and
# console_cmd._MAX_DECOMPRESS_BYTES (pinned by tests/test_sensor_wire_column_gate.py).
WIRE_BODY_LIMIT_BYTES = 10 * 1024 * 1024
WIRE_DECOMPRESS_LIMIT_BYTES = 20 * 1024 * 1024


def _str(v) -> str | None:
    """Coerce to str; normalize any path-like value to forward slashes."""
    if v is None:
        return None
    return str(v).replace("\\", "/")


def _dt(v) -> str | None:
    """Coerce a datetime to ISO-8601 UTC string."""
    if v is None:
        return None
    if hasattr(v, "strftime"):
        return v.strftime("%Y-%m-%dT%H:%M:%SZ")
    return str(v)


def parse_dt(value: object) -> datetime | None:
    """Parse an ISO-8601 datetime string to tz-naive UTC; None on any failure."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return (
            datetime.fromisoformat(value.replace("Z", "+00:00"))
            .replace(tzinfo=None)
        )
    except (ValueError, TypeError):
        return None


def encode_endpoint(ep) -> dict:
    """Serialize a CryptoEndpoint to a JSON-safe dict (None values omitted)."""
    out: dict = {}
    for col in PUSHED_COLUMNS:
        v = getattr(ep, col.name, None)
        if v is None:
            continue
        t = col.type
        if isinstance(t, DateTime):
            out[col.name] = _dt(v)
        elif isinstance(t, Boolean):
            out[col.name] = bool(v)
        elif isinstance(t, Integer):
            out[col.name] = int(v)
        elif col.name in VERBATIM_COLUMNS:
            out[col.name] = v if isinstance(v, str) else str(v)
        else:
            out[col.name] = _str(v)
    return out


def decode_finding(finding: dict) -> dict:
    """Decode a wire finding to CryptoEndpoint kwargs; never raises.

    Iterates PUSHED_COLUMNS, never the finding's keys, so console-assigned and
    unknown keys in a (forged) finding are ignored. Wrong-typed values decode to
    None (omitted so column defaults apply); NOT NULL host/port fall back to
    "" / 0.
    """
    out: dict = {}
    for col in PUSHED_COLUMNS:
        if col.name in ENVELOPE_AUTHORITATIVE:
            continue
        v = finding.get(col.name)
        t = col.type
        if isinstance(t, DateTime):
            v = parse_dt(v)
        elif isinstance(t, Boolean):
            v = v if isinstance(v, bool) else None
        elif isinstance(t, Integer):
            v = v if isinstance(v, int) and not isinstance(v, bool) else None
        else:
            v = v if isinstance(v, str) else None
        if v is not None:
            out[col.name] = v
    out["host"] = out.get("host") or ""
    out["port"] = out.get("port") or 0
    return out
