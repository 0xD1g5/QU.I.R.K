"""Phase 248 plan 01 (SENSOR-08 / D-04b): run-time column gate for the push wire.

Why this guard exists: the sensor push wire used to be a hand-written key list,
and a column added to ``CryptoEndpoint`` was silently never pushed (SPKI-01, then
the N1 error fields). The wire is now derived from ``CryptoEndpoint.__table__``;
this gate regenerates the column set from the model at test time, so a new column
is either pushed automatically or must be named in ``CONSOLE_ASSIGNED`` with a
reason. A written list of known columns is not a safeguard; this scan is.
"""
from __future__ import annotations

import pytest

from quirk import sensor_wire as w
from quirk.models import CryptoEndpoint

MODEL_COLUMNS = {c.name for c in CryptoEndpoint.__table__.columns}


def test_console_assigned_is_exactly_the_three_console_columns() -> None:
    assert set(w.CONSOLE_ASSIGNED) == {"id", "push_payload_id", "scan_run_id"}
    for name, reason in w.CONSOLE_ASSIGNED.items():
        assert isinstance(reason, str) and reason.strip(), name


def test_every_column_is_pushed_or_console_assigned() -> None:
    pushed = {c.name for c in w.PUSHED_COLUMNS}
    assert not (pushed & set(w.CONSOLE_ASSIGNED))
    assert pushed | set(w.CONSOLE_ASSIGNED) == MODEL_COLUMNS
    assert len(MODEL_COLUMNS) >= 52  # non-vacuity


def test_verbatim_columns_are_json_dn_and_service_detail() -> None:
    expected = {n for n in MODEL_COLUMNS if n.endswith("_json")} | {
        "cert_subject", "cert_issuer", "service_detail", "tls_enum_notes",
    }
    assert set(w.VERBATIM_COLUMNS) == expected


def test_encode_omits_none_and_console_assigned() -> None:
    d = w.encode_endpoint(CryptoEndpoint(host="h", port=1))
    assert all(v is not None for v in d.values())
    assert not (set(d) & set(w.CONSOLE_ASSIGNED))


def test_cap_constants_match_console_cmd() -> None:
    from quirk.cli import console_cmd

    assert w.WIRE_BODY_LIMIT_BYTES == 10 * 1024 * 1024
    assert w.WIRE_DECOMPRESS_LIMIT_BYTES == console_cmd._MAX_DECOMPRESS_BYTES


def test_cap_constants_match_http_route() -> None:
    pytest.importorskip("fastapi")
    from quirk.dashboard.api.routes import sensor as route

    assert w.WIRE_BODY_LIMIT_BYTES == route._BODY_LIMIT
    assert w.WIRE_DECOMPRESS_LIMIT_BYTES == route._MAX_DECOMPRESS_BYTES
