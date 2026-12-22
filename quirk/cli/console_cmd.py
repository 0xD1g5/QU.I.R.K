"""quirk console — Phase 108 SENSOR-04 / Phase 109 CONSOLE-01: console-side CLI.

Subcommands
-----------
enroll          Provision a sensor: write a sensors row + a sensor_tokens row
                (SHA-256 hash of the minted bearer token) to the console DB,
                and print the raw bearer token once to stdout.

import-results  Read a .qpush air-gap file, decompress and validate the wire
                envelope, and route through the single ingest entry point
                (_ingest_envelope).  The ±15-min replay window is SKIPPED for
                air-gap imports per D-15 transport carve-out; payload_id dedup
                is preserved (full DB dedup → 409 is Phase 109).

Security contract
-----------------
* enroll: raw bearer token is printed once to stdout; only the SHA-256 hex
  digest is stored in sensor_tokens.token_hash — raw token NEVER persisted
  (T-109-01 mitigation).  IntegrityError on duplicate sensor_id triggers a
  clean rollback + fixed error message + sys.exit(1); exception text is never
  printed (T-109-03 / LEAK-02 mitigation).
* All decompress + envelope key validation is wrapped in try/except →
  clean SystemExit(1) on malformed/oversized input; never a raw traceback
  (T-108-09 mitigation).
* Decompression is bounded by _MAX_DECOMPRESS_BYTES (20 MB) to prevent zstd
  decompression-bomb attacks (CR-01).  2× the 10 MB HTTPS body limit (D-09).
* payload_id dedup intent preserved: skip_replay_window=True skips only the
  ±15-min clock window; Phase 109 will enforce the payload_id uniqueness check
  against the sensor_pushes table (T-108-10 mitigation).
* TLS: this module contains no httpx usage; the grep gate
  (tests/test_sensor_no_verify_false.py) will scan this file but there is no
  network I/O here — air-gap import is purely local file I/O.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import uuid
from datetime import datetime, timezone

import zstandard

from quirk.tokens import PUSH_TAG_FIELD

logger = logging.getLogger(__name__)

# 20 MB decompression cap — 2× the 10 MB HTTPS body limit (D-09, CR-01).
# A .qpush file that expands beyond this is rejected; prevents zstd bomb attacks.
_MAX_DECOMPRESS_BYTES = 20 * 1024 * 1024
# C-layer zstd window cap. Must be a power of two — zstd rounds max_window_size
# up to the next window-log exponent, so a non-power-of-two (e.g. 20 MB) would
# silently become 32 MB. We set it explicitly to 32 MB (the next valid window
# above the 20 MB application cap); the authoritative 20 MB limit is still
# enforced by the post-read length check below (WR-01).
_ZSTD_MAX_WINDOW = 32 * 1024 * 1024

# Required envelope keys (subset that must be present for Phase 108 validation)
_REQUIRED_ENVELOPE_KEYS = frozenset({
    "payload_id",
    "pushed_at",          # required by §3.1; needed for D-08 replay window (WR-02)
    "schema_version",
    "sensor_version",
    "sensor_id",
    "segment",
    "findings",
})


# 229-REVIEW WR-02: SensorPush.payload_id and CryptoEndpoint.push_payload_id are
# both String(64). An empty id used to be stored as "" on SensorPush but NULL on the
# endpoint rows, so the merge's latest-push key matched nothing.
_PAYLOAD_ID_MAX_LEN = 64


def _valid_payload_id(payload_id: object) -> bool:
    """True for a non-blank string of at most ``_PAYLOAD_ID_MAX_LEN`` characters."""
    return (
        isinstance(payload_id, str)
        and bool(payload_id.strip())
        and len(payload_id) <= _PAYLOAD_ID_MAX_LEN
    )


def run_console(argv: list[str]) -> None:
    """Main entrypoint for ``quirk console`` subcommands.

    argv = sys.argv[2:] — does NOT include 'quirk' or 'console'.
    """
    parser = argparse.ArgumentParser(
        prog="quirk console",
        description="Console-side management for distributed sensors (Phase 108)",
    )
    sub = parser.add_subparsers(dest="action", required=True)

    import_p = sub.add_parser(
        "import-results",
        help="Import a .qpush air-gap file into the console",
    )
    import_p.add_argument("file", help="Path to .qpush file")
    import_p.add_argument(
        "--config",
        default=None,
        help="Console config.yaml path (default: QUIRK_CONFIG_PATH, else ./config.yaml)",
    )

    enroll_p = sub.add_parser(
        "enroll",
        help="Provision a new sensor: write sensors + sensor_tokens rows and mint bearer token",
    )
    enroll_p.add_argument(
        "--sensor-id",
        default=None,
        help="Sensor UUID (generated if omitted; printed to stderr so operator can copy to sensor.yaml)",
    )
    enroll_p.add_argument(
        "--segment",
        required=True,
        help="Network segment label (e.g. dmz, corp, prod)",
    )
    enroll_p.add_argument(
        "--engagement",
        default=None,
        help="Optional engagement tag",
    )
    enroll_p.add_argument(
        "--config",
        default="config.yaml",
        help="Console config.yaml path",
    )

    revoke_p = sub.add_parser(
        "revoke-sensor",
        help="Revoke the active token(s) for a sensor (AUTH-02 / D-07)",
    )
    revoke_p.add_argument("sensor_id", help="Sensor UUID to revoke")
    revoke_p.add_argument(
        "--config",
        default="config.yaml",
        help="Console config.yaml path",
    )

    args = parser.parse_args(argv)
    if args.action == "import-results":
        _cmd_import_results(args)
    elif args.action == "enroll":
        _cmd_enroll(args)
    elif args.action == "revoke-sensor":
        _cmd_revoke_sensor(args)


def _cmd_enroll(args: argparse.Namespace) -> None:
    """Provision a sensor in the console DB and mint a one-time bearer token.

    Writes exactly two rows atomically within a SINGLE session/transaction:
      - sensors:       sensor_id, segment, engagement, enrolled_at, expected_cadence_minutes=1440
      - sensor_tokens: sensor_id (FK), token_hash (SHA-256 hex of raw token), created_at

    The raw bearer token is printed once to stdout; only its SHA-256 hex digest is
    persisted.  The raw token is never stored or logged (T-109-01 mitigation).

    On IntegrityError (duplicate sensor_id or token_hash collision): rollback first,
    emit a fixed error string to stderr, exit 1.  The raw exception is never printed
    (T-109-03 / LEAK-02).

    DB path resolution: QUIRK_DB_PATH env var → canonical quirk-output/quirk.db
    (via _default_db_path()).  --config is accepted for CLI parity with import-results
    but DB path is resolved through the env-var / canonical logic, not config.yaml
    parsing (RESEARCH Open Question 1 recommendation: avoid a YAML dep on the enroll
    path; operators set QUIRK_DB_PATH for non-default locations).

    Single-session design (AUDIT-12):
      The existence check (STAB-01 / D-01) and the two-row insert run in ONE session
      so that check + write are atomic.  The IntegrityError backstop (D-02) is retained
      as the final guard for the true-concurrent race that SQLite serialisation does not
      prevent at the application layer.
    """
    import hashlib
    from datetime import datetime, timezone

    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.orm import sessionmaker

    from quirk.dashboard.api.deps import _default_db_path
    from quirk.db import init_db
    from quirk.models import Sensor, SensorToken
    from quirk.tokens import mint_token

    # Resolve sensor_id: use provided value or generate a UUID4
    sensor_id = args.sensor_id or str(uuid.uuid4())
    if not args.sensor_id:
        print(f"Generated sensor_id: {sensor_id}", file=sys.stderr)

    segment: str = args.segment
    engagement: str | None = args.engagement

    # Mint raw token; derive hash — raw token never persisted (T-109-01).
    # Minted before the session so the value is available for both the early-return
    # path (D-01) and the success output path without re-entering the session.
    raw_token = mint_token()
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    # AUDIT-12: single init_db() call → one engine → one session.
    # STAB-01 existence check and the two-row insert are both in this session so
    # check + write are atomic (no separate pre-check engine / TOCTOU window).
    # D-02: IntegrityError backstop retained for the true-concurrent race.
    # WR-04: return normally on "already enrolled" (no SystemExit in unit tests).
    # T-115-02: fixed-string messages; no exception text serialised.
    db_path = _default_db_path()
    engine = init_db(db_path)
    Session = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )

    with Session() as db:
        # D-01: if sensor_id already exists, return without minting a new token.
        _existing = db.query(Sensor).filter(Sensor.sensor_id == sensor_id).first()
        if _existing is not None:
            print(
                f"INFO: sensor already enrolled — sensor_id={sensor_id}",
                file=sys.stderr,
            )
            print(f"sensor_id: {sensor_id}", file=sys.stderr)
            return  # D-01: no new token minted; WR-04: return, not sys.exit(0)

        try:
            db.add(
                Sensor(
                    sensor_id=sensor_id,
                    segment=segment,
                    engagement=engagement,
                    enrolled_at=now,
                    last_push_at=None,
                    expected_cadence_minutes=1440,
                    sensor_version=None,
                )
            )
            db.flush()
            db.add(
                SensorToken(
                    sensor_id=sensor_id,
                    token_hash=token_hash,
                    created_at=now,
                )
            )
            db.commit()
        except IntegrityError:
            db.rollback()
            print("ERROR: sensor_id already enrolled", file=sys.stderr)
            sys.exit(1)

    # Print the raw enrollment token once to stdout.
    #
    # v5.5 PER-SENSOR TOKEN MODEL (T-113-09):
    #   This token IS the per-sensor push credential.  It is shown ONCE and never
    #   recoverable — only its SHA-256 hash is persisted in sensor_tokens.
    #   Place this raw value in the sensor's `console_api_token` field in
    #   sensor.yaml on the sensor host.
    #
    #   If this token is lost, run `quirk console revoke-sensor <sensor_id>` and
    #   then re-enroll (`quirk console enroll`) to mint a fresh token + sensor_id.
    #
    #   The shared QUIRK_API_TOKEN still governs operator/dashboard auth; it is
    #   unaffected by this per-sensor push credential (D-02).
    print(f"Bearer token (copy now — shown once, never recoverable):\n{raw_token}")
    print(
        "\nNOTE: This token IS the per-sensor push credential (v5.5 per-sensor auth).\n"
        "      Place this raw value in console_api_token in the sensor's sensor.yaml.\n"
        "      If lost: quirk console revoke-sensor <sensor_id> then re-enroll.",
        file=sys.stderr,
    )
    print(f"sensor_id: {sensor_id}", file=sys.stderr)
    # WR-04: return normally — run_console returns after dispatch; sys.exit(0) is
    # unnecessary and prevents atexit handlers + unit test without SystemExit monkeypatching.


def _cmd_revoke_sensor(args: argparse.Namespace) -> None:
    """Stamp revoked_at = now on active token row(s) for the target sensor.

    AUTH-02 / D-07: Revocation is isolated to a single sensor's active token
    row(s); other sensors' token rows are untouched.

    D-08: Revocation only — there is no token-reissue path. A revoked sensor
    must be re-enrolled as a fresh sensor to resume pushes.

    On no active (non-revoked) token: prints an error to stderr and exits 1
    (mirrors _cmd_enroll's IntegrityError/sys.exit(1) pattern — T-109-03).

    WR-04: return normally on success — no sys.exit(0).
    """
    from datetime import datetime, timezone

    from sqlalchemy.orm import sessionmaker

    from quirk.dashboard.api.deps import _default_db_path
    from quirk.db import init_db
    from quirk.models import SensorToken

    sensor_id: str = args.sensor_id

    db_path = _default_db_path()
    engine = init_db(db_path)
    Session = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )

    with Session() as db:
        active_rows = (
            db.query(SensorToken)
            .filter(
                SensorToken.sensor_id == sensor_id,
                SensorToken.revoked_at.is_(None),
            )
            .all()
        )
        if not active_rows:
            print(
                f"ERROR: no active token found for sensor_id {sensor_id!r}",
                file=sys.stderr,
            )
            sys.exit(1)

        now = datetime.now(timezone.utc).replace(tzinfo=None)
        for row in active_rows:
            row.revoked_at = now
        db.commit()

    print(f"Revoked token(s) for sensor_id: {sensor_id}")
    # WR-04: return normally


def _cmd_import_results(args: argparse.Namespace) -> None:
    """Import a .qpush air-gap file: decompress, validate, and route to ingest stub.

    .qpush file format (WR-03 framing):
        <JSON header line>\\n<compressed payload bytes>

    The JSON header carries the HMAC-SHA256 signature embedded by export-results:
        {"hmac-sha256": "hmac-sha256=<hex>"}\\n

    The header is read, its field shape is checked, and the value is carried
    as ``qpush_sig`` metadata.

    Phase 260 SECG-03: the header may also carry the per-sensor push value
    (``quirk.tokens.PUSH_TAG_FIELD``), checked against the sensor's active
    token rows before ingest (see ``_check_push_tag``).

    Air-gap carve-out (D-15): skip_replay_window=True — the ±15-min clock window
    check is omitted because file transit time is unbounded for sneakernet paths.
    payload_id dedup is preserved — Phase 109 will enforce uniqueness.
    """
    file_path: str = args.file
    # None resolves to the server's config file, as the push route does.
    config_path: str | None = getattr(args, "config", None)

    # Read .qpush file (IN-01: use context manager to ensure fd is closed promptly)
    try:
        with open(file_path, "rb") as fh:
            raw_file = fh.read()
    except OSError as exc:
        print(f"ERROR: cannot read .qpush file: {exc}", file=sys.stderr)
        sys.exit(1)

    # WR-03: parse framing header if present.
    # New format: {"hmac-sha256": "hmac-sha256=<hex>"}\n<compressed-body>
    # Legacy format (no header): raw compressed bytes (first byte is not '{').
    qpush_sig: str | None = None
    push_tag: object = None
    if raw_file.startswith(b"{"):
        newline_pos = raw_file.find(b"\n")
        if newline_pos == -1:
            print("ERROR: .qpush file has malformed framing header (no newline)", file=sys.stderr)
            sys.exit(1)
        header_bytes = raw_file[:newline_pos]
        data = raw_file[newline_pos + 1:]
        try:
            header = json.loads(header_bytes.decode("ascii"))
        except (ValueError, UnicodeDecodeError) as exc:
            print(f"ERROR: .qpush framing header is not valid JSON: {exc}", file=sys.stderr)
            sys.exit(1)
        if "hmac-sha256" not in header:
            print(
                "ERROR: .qpush framing header missing 'hmac-sha256' field",
                file=sys.stderr,
            )
            sys.exit(1)
        qpush_sig = header["hmac-sha256"]
        push_tag = header.get(PUSH_TAG_FIELD)
        if not isinstance(qpush_sig, str) or not qpush_sig.startswith("hmac-sha256="):
            print(
                "ERROR: .qpush 'hmac-sha256' field has invalid format (expected 'hmac-sha256=<hex>')",
                file=sys.stderr,
            )
            sys.exit(1)
    else:
        # Legacy format: entire file is the compressed body (no embedded signature)
        data = raw_file

    # Decompress with output-size cap (CR-01: prevent zstd decompression bomb).
    # WR-01: max_window_size enforces the cap at the C layer before Python allocates.
    # stream_reader().read(N+1) is a secondary Python-level check.
    try:
        dctx = zstandard.ZstdDecompressor(max_window_size=_ZSTD_MAX_WINDOW)
        raw = dctx.stream_reader(data).read(_MAX_DECOMPRESS_BYTES + 1)
        if len(raw) > _MAX_DECOMPRESS_BYTES:
            print(
                f"ERROR: .qpush decompressed size exceeds {_MAX_DECOMPRESS_BYTES} bytes",
                file=sys.stderr,
            )
            sys.exit(1)
    except SystemExit:
        raise
    except Exception as exc:
        print(
            f"ERROR: .qpush file is not valid zstd-compressed data: {exc}",
            file=sys.stderr,
        )
        sys.exit(1)

    # Parse JSON
    try:
        envelope = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        print(f"ERROR: .qpush envelope is not valid JSON: {exc}", file=sys.stderr)
        sys.exit(1)

    # Validate required keys (T-108-09: key whitelist enforced before ingest)
    missing = _REQUIRED_ENVELOPE_KEYS - set(envelope.keys())
    if missing:
        print(
            f"ERROR: .qpush envelope missing required key(s): {sorted(missing)}",
            file=sys.stderr,
        )
        sys.exit(1)

    if not _valid_payload_id(envelope.get("payload_id")):
        print(
            "ERROR: .qpush envelope payload_id must be a non-empty string of at "
            f"most {_PAYLOAD_ID_MAX_LEN} characters",
            file=sys.stderr,
        )
        sys.exit(1)

    # Route to ingest entry point — Phase 108 stub (Phase 109 replaces the body)
    # skip_replay_window=True: air-gap carve-out per D-15
    # qpush_sig is the embedded HMAC-SHA256 value from the WR-03 framing header,
    # carried through as metadata.
    _ingest_envelope(
        envelope,
        config_path,
        skip_replay_window=True,
        qpush_sig=qpush_sig,
        push_body=data,
        push_tag=push_tag,
    )

    # Success summary (SENSOR-04 operator confirmation of what was ingested).
    finding_count = len(envelope.get("findings", []) or [])
    print(
        "Imported: sensor_id={sid} segment={seg} payload_id={pid} findings={n}".format(
            sid=envelope.get("sensor_id", ""),
            seg=envelope.get("segment", ""),
            pid=envelope.get("payload_id", ""),
            n=finding_count,
        )
    )
    # WR-04: return normally — run_console returns after dispatch; sys.exit(0) is
    # unnecessary and prevents atexit handlers + unit test without SystemExit monkeypatching.


class DuplicatePayloadError(Exception):
    """Raised when a payload_id already exists in sensor_pushes (dedup gate)."""


class PushRefusedError(Exception):
    """Raised when a push/import fails the per-sensor push value check."""


def _require_current_push(db, config_path: str | None) -> bool:
    """Effective ``security.require_current_sensor_push`` (admin > config.yaml).

    A read failure logs ERROR and counts as on: pushes without the value are
    refused, pushes carrying a matching value still ingest (the caller
    returns on a match before asking).
    """
    from quirk.util import server_settings
    from quirk.util.safe_exc import safe_str

    key = "security.require_current_sensor_push"
    try:
        resolved = server_settings.resolve_server_settings(db, config_path or None)
        if resolved.error:
            raise ValueError(resolved.error)
        return bool(resolved.values[key])
    except Exception as exc:
        logger.error("Could not read %s; treating it as on: %s", key, safe_str(exc))
        return True


def _check_push_tag(
    db,
    sensor_id: str,
    body: bytes,
    tag: object,
    token_hashes: list[str] | None,
    config_path: str | None = None,
) -> bool:
    """Phase 260 SECG-03: check the per-sensor push value for one push/import.

    ``token_hashes`` holds the stored hash of the bearer token an HTTPS push
    presented; None (air-gap import) uses every active token row of
    ``sensor_id`` and refuses a sensor whose token rows are all revoked.

    Returns True when ``tag`` is a matching push value, False for a push
    without one from a sensor that has not yet sent one (accepted, WARNING).
    Raises PushRefusedError otherwise, and for any push without the value
    when ``security.require_current_sensor_push`` is on.
    """
    from quirk.models import Sensor, SensorToken
    from quirk.tokens import push_tag_matches

    if token_hashes is None:
        rows = db.query(SensorToken).filter(SensorToken.sensor_id == sensor_id).all()
        active = [r for r in rows if r.revoked_at is None]
        if rows and not active:
            raise PushRefusedError("revoked")
        if not rows:
            # Production enroll always records a token. An enrolled sensor
            # without one must be re-enrolled before its files are imported.
            # An unenrolled id falls through to the UnknownSensorError path.
            enrolled = db.query(Sensor).filter(Sensor.sensor_id == sensor_id).first()
            if enrolled is not None:
                logger.error(
                    "Sensor has no enrollment token on record (sensor_id=%s); "
                    "its files are refused. Enroll it again as a new sensor "
                    "(quirk console enroll, then quirk sensor enroll with the "
                    "new id and token)",
                    enrolled.sensor_id,
                )
                raise PushRefusedError("no token")
        token_hashes = [r.token_hash for r in active]

    if tag is not None:
        if any(push_tag_matches(h, body, tag) for h in token_hashes):
            return True
        raise PushRefusedError("no match")

    if _require_current_push(db, config_path):
        raise PushRefusedError("current version required")
    sensor_row = db.query(Sensor).filter(Sensor.sensor_id == sensor_id).first()
    if sensor_row is not None and sensor_row.v2_push_at is not None:
        raise PushRefusedError("current version required")
    if sensor_row is not None:
        # Named from the enrolled Sensor row.
        logger.warning(
            "Sensor push accepted without the per-sensor push value "
            "(sensor_id=%s); upgrade the sensor and set console_api_token "
            "in its sensor.yaml",
            sensor_row.sensor_id,
        )
    else:
        logger.warning(
            "Sensor push accepted without the per-sensor push value; "
            "upgrade the sensor and set console_api_token in its sensor.yaml"
        )
    return False


class UnknownSensorError(Exception):
    """Raised when a push/import references a sensor_id with no enrolled row.

    Surfaced when the SensorPush insert trips the FOREIGN KEY constraint —
    the sensor must be provisioned via `quirk console enroll` before its data
    can be ingested (HTTPS push or air-gap import alike).
    """


def _network_os_family(value: str | None) -> str | None:
    """``value`` when it is a ``hw_cve.NETWORK_OS_FAMILIES`` member, else
    ``None`` (259 review WR-04 / D-02)."""
    from quirk.scanner.hw_cve import NETWORK_OS_FAMILIES

    return value if value in NETWORK_OS_FAMILIES else None


def _bounded_str(value: object, max_len: int) -> str | None:
    """Return ``value`` if it is a str of at most ``max_len`` characters,
    else None (Phase 259 T-259-07: sensor envelope fields are untrusted)."""
    if isinstance(value, str) and len(value) <= max_len:
        return value
    return None


def _parse_dt(value: object) -> datetime | None:
    """Parse an ISO-8601 datetime string to tz-naive UTC.

    Returns None on any parse failure — malformed strings must not crash ingest.
    """
    if not isinstance(value, str) or not value:
        return None
    try:
        return (
            datetime.fromisoformat(value.replace("Z", "+00:00"))
            .replace(tzinfo=None)
        )
    except (ValueError, TypeError):
        return None


#: Default for ``_ingest_envelope(push_body=...)``: a caller that leaves the
#: argument out is refused rather than ingested unchecked.
_PUSH_BODY_UNSET = object()

#: The one way to ingest without the push check: tests that exercise unrelated
#: ingest behaviour pass this. ``None`` is refused like an omitted argument,
#: and a source scan test keeps this name out of every other module in quirk/.
SKIP_PUSH_CHECK_FOR_TESTS = object()


def _ingest_envelope(
    envelope: dict,
    config_path: str | None,
    skip_replay_window: bool = False,
    qpush_sig: str | None = None,
    db=None,  # Session | None — injected by HTTPS route; created internally for CLI
    push_body: object = _PUSH_BODY_UNSET,
    push_tag: object = None,
    token_hashes: list[str] | None = None,
) -> bool:
    """Shared ingest path for HTTPS push and air-gap import.

    Returns True when the push carried a matching per-sensor push value,
    False when it was accepted without one (or the check was skipped).

    Performs:
    - sensor_pushes dedup (payload_id UNIQUE → DuplicatePayloadError on replay)
    - sensors.last_push_at update
    - CryptoEndpoint row creation per finding (tagged with envelope sensor_id/segment)

    Parameters
    ----------
    envelope:
        Decoded push envelope dict (must contain payload_id, sensor_id, segment,
        findings).
    config_path:
        Console config.yaml path; None means the server's config file
        (QUIRK_CONFIG_PATH, else ./config.yaml). Its server settings, under
        the admin layer, decide whether a push without the per-sensor push
        value is accepted. DB path resolved via _default_db_path().
    skip_replay_window:
        When True the ±15-min clock-window is bypassed (air-gap D-15 carve-out).
        Replay-window enforcement lives in the HTTPS route, not here.
    qpush_sig:
        HMAC-SHA256 signature string from WR-03 framing header (air-gap) or the
        X-Sensor-Signature header (HTTPS path).  Carried as metadata (T-109-11).
    db:
        An injected SQLAlchemy Session (HTTPS path) or None (CLI path, which opens
        and closes its own session).  When injected the caller owns commit/rollback.
    push_body, push_tag, token_hashes:
        Phase 260 SECG-03: the compressed body as received, its per-sensor push
        value (None when absent) and, for HTTPS, the stored hash of the bearer
        token the push presented. Checked by ``_check_push_tag`` before anything is written;
        a refusal raises PushRefusedError (air-gap: ERROR line, exit 1).
        Required: leaving it out, or passing None, raises TypeError. Tests that
        do not exercise the check pass ``SKIP_PUSH_CHECK_FOR_TESTS``.
    """
    if push_body is _PUSH_BODY_UNSET or push_body is None:
        raise TypeError(
            "_ingest_envelope requires push_body (tests: SKIP_PUSH_CHECK_FOR_TESTS)"
        )
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.orm import sessionmaker

    from quirk.dashboard.api.deps import _default_db_path
    from quirk.db import init_db
    from quirk.models import CryptoEndpoint, HardwareDevice, Sensor, SensorPush
    from quirk.sensor_wire import decode_finding
    from quirk.util.safe_exc import safe_str

    _own_session = db is None
    if _own_session:
        engine = init_db(_default_db_path())
        _Session = sessionmaker(
            bind=engine,
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )
        db = _Session()

    try:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        sensor_id: str = envelope.get("sensor_id", "")
        segment: str = envelope.get("segment", "")
        payload_id: str = envelope.get("payload_id", "")
        findings: list = envelope.get("findings", []) or []
        if not _valid_payload_id(payload_id):
            # WR-02: both callers validate first; this keeps the ingest
            # contract itself from ever storing an unmatchable push key.
            raise ValueError("invalid payload_id")

        tag_ok = False
        if push_body is not SKIP_PUSH_CHECK_FOR_TESTS:
            tag_ok = _check_push_tag(
                db, sensor_id, push_body, push_tag, token_hashes, config_path
            )

        # --- Dedup: insert SensorPush row; flush to trigger UNIQUE constraint ---
        # SQLite enforces PRAGMA foreign_keys=ON (quirk/db.py), so an unenrolled
        # sensor_id raises an FK IntegrityError here too. Discriminate: only the
        # UNIQUE(payload_id) violation is a true duplicate; an FK failure means the
        # sensor was never enrolled and must surface as UnknownSensorError, not a
        # misleading "payload_id already imported".
        try:
            # Phase 258 A-04: record the envelope version so the merged view can
            # tell "this sensor reports skips" (>= 1.2.0) from "not reported".
            # Informational only, never gates acceptance (T-258-21/22).
            _schema = envelope.get("schema_version")
            push_row = SensorPush(
                payload_id=payload_id,
                sensor_id=sensor_id,
                received_at=now,
                schema_version=_schema[:16] if isinstance(_schema, str) else None,
            )
            db.add(push_row)
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            orig = str(getattr(exc, "orig", "") or exc).upper()
            if "UNIQUE" in orig:
                raise DuplicatePayloadError(payload_id)
            if "FOREIGN KEY" in orig:
                raise UnknownSensorError(sensor_id)
            raise

        # --- Update sensors.last_push_at (+ sensor_version from the push) ---
        sensor_row = db.query(Sensor).filter(Sensor.sensor_id == sensor_id).first()
        if sensor_row is not None:
            sensor_row.last_push_at = now
            # DASH-02: populate sensor_version from the push envelope so the
            # registry shows a real version instead of always "—".
            _sv = envelope.get("sensor_version")
            if isinstance(_sv, str) and _sv:
                sensor_row.sensor_version = _sv
            if tag_ok and sensor_row.v2_push_at is None:
                sensor_row.v2_push_at = now

        # --- Persist CryptoEndpoint rows (envelope sensor_id/segment are authoritative) ---
        max_scanned_at = None
        for finding in findings:
            if not isinstance(finding, dict):
                continue
            decoded = decode_finding(finding)
            _found_at = decoded.get("scanned_at")
            if _found_at is not None and _found_at > now:
                # A sensor clock running ahead must not date a row in the
                # future (the dashboard's latest scan reads row scan times).
                _found_at = decoded["scanned_at"] = now
            if _found_at is not None and (
                max_scanned_at is None or _found_at > max_scanned_at
            ):
                max_scanned_at = _found_at
            # ** is safe: decode_finding iterates the allowlisted PUSHED_COLUMNS,
            # never the finding's keys (D-158-H anti-mass-assignment).
            ep = CryptoEndpoint(
                **decoded,
                # Envelope top-level values override per-finding sensor_id/segment
                # (forward-compat — older sensors may emit None in per-finding dict)
                sensor_id=sensor_id,
                segment=segment,
                # Phase 229 D-12: push identity. The SensorPush row above was flushed
                # first, so a duplicate payload never writes a tagged row.
                # WR-02: stamped verbatim (no `or None`) so it always equals
                # SensorPush.payload_id, the key _assemble_union selects on.
                push_payload_id=payload_id,
            )
            db.add(ep)

        # Phase 264 SENSOR-11 D-10: the push's scan time orders "latest push"
        # (quirk.merge.scan.latest_push_per_sensor). Latest finding scan time,
        # else the envelope's pushed_at, else NULL (receipt-time ordering).
        # Capped at receipt time: a sensor clock running ahead must not keep a
        # push "latest" until real time catches up with it.
        _scan_time = max_scanned_at or _parse_dt(envelope.get("pushed_at"))
        if _scan_time is not None and _scan_time > now:
            _scan_time = now
        push_row.scanned_at = _scan_time

        # --- Persist sensor-supplied hardware devices (Phase 158 HWLC-15) ---
        # `hw_dicts` is read with a None-preserving accessor — NOT `or []` like
        # `findings` above — because the phase's central invariant is that
        # `None` (key absent, old sensor) must never collapse into `[]`
        # (key present, confirmed-zero observation). The guard below is an
        # explicit `is not None` identity check, never a truthy check, so a
        # genuine confirmed-empty `[]` batch still runs the helper.
        hw_dicts = envelope.get("hardware_devices")
        if hw_dicts is not None:
            from quirk.scanner.hardware_drift import persist_and_reconcile

            hw_rows: list = []
            for d in hw_dicts:
                if not isinstance(d, dict):
                    continue
                eol_date = None
                _eol_raw = d.get("eol_date")
                if isinstance(_eol_raw, str) and _eol_raw:
                    try:
                        import datetime as _datetime_mod
                        eol_date = _datetime_mod.date.fromisoformat(_eol_raw)
                    except (ValueError, TypeError):
                        eol_date = None
                # Explicit field-by-field kwargs (D-158-H) — never dict
                # unpacking into the constructor — so unrecognized/forged
                # envelope keys (e.g. sensor_id/segment, which have no
                # columns here) are inertly ignored instead of raising
                # TypeError.
                hw_rows.append(HardwareDevice(
                    host=d.get("host") or "",
                    port=d.get("port") or 0,
                    vendor=d.get("vendor") or "Unknown",
                    model=d.get("model"),
                    pqc_status=d.get("pqc_status") or "unknown",
                    eol_date=eol_date,
                    confidence=d.get("confidence") or "unknown",
                    fingerprint_method=d.get("fingerprint_method") or "unknown",
                    raw_banner=d.get("raw_banner"),
                    # scanned_at is NOT NULL on HardwareDevice — a malformed
                    # or missing wire value falls back to ingest time (`now`,
                    # already computed above) rather than dropping the whole
                    # row, unlike eol_date which has no such constraint and
                    # is allowed to stay None on a parse failure.
                    scanned_at=_parse_dt(d.get("scanned_at")) or now,
                    remediation_tier=d.get("remediation_tier") or "Tier N/A",
                    snmp_sysdescr=d.get("snmp_sysdescr"),
                    snmp_sysname=d.get("snmp_sysname"),
                    snmp_sysobjectid=d.get("snmp_sysobjectid"),
                    snmp_vendor=d.get("snmp_vendor"),
                    snmp_version=d.get("snmp_version"),
                    snmp_auth_protocol=d.get("snmp_auth_protocol"),
                    snmp_priv_protocol=d.get("snmp_priv_protocol"),
                    bridge_evidence_json=d.get("bridge_evidence_json"),
                    bridge_confirmed_at=_parse_dt(d.get("bridge_confirmed_at")),
                    modbus_vendor=d.get("modbus_vendor"),
                    modbus_model=d.get("modbus_model"),
                    modbus_firmware=d.get("modbus_firmware"),
                    modbus_probe_state=d.get("modbus_probe_state"),
                    bacnet_vendor=d.get("bacnet_vendor"),
                    bacnet_model=d.get("bacnet_model"),
                    bacnet_firmware=d.get("bacnet_firmware"),
                    bacnet_probe_state=d.get("bacnet_probe_state"),
                    ssh_host_key_fingerprint=d.get("ssh_host_key_fingerprint"),
                    match_confidence=d.get("match_confidence"),
                    probe_status=d.get("probe_status"),
                    # Phase 159 HWLC-13: check-in re-probe marker; None (never
                    # backfilled) unless the sensor explicitly sent True/False.
                    is_partial_scan=d.get("is_partial_scan"),
                    # Phase 259 HWCVE-01 (D-01/A-01): absent from a pre-259
                    # sensor's envelope -> NULL. T-259-07: SQLite does not
                    # enforce VARCHAR(n), so a non-string or over-length
                    # value is stored as NULL (never truncated into a
                    # different, possibly parseable, version).
                    firmware_version=_bounded_str(
                        d.get("firmware_version"), 64
                    ),
                    # 259 review WR-04 (D-02): only a NETWORK_OS_FAMILIES
                    # member is stored; any other value (a forged OT key
                    # such as "Facility Explorer") is stored as NULL.
                    firmware_os_family=_network_os_family(
                        _bounded_str(d.get("firmware_os_family"), 32)
                    ),
                ))

            # D-158-G: cfg=None is deliberate — the retention lookup inside
            # persist_and_reconcile()/purge_stale_hardware_history() is
            # None-tolerant and falls back to the 180-day default. Loading
            # real config here would risk an unguarded FileNotFoundError on
            # this advisory-only hot path (which also runs inside a FastAPI
            # request handler). DOCUMENTED LIMITATION: sensor-ingested
            # hardware rows always use the 180-day default retention window,
            # never the operator's configured
            # scan.hardware_history_retention_days. A future phase may thread
            # a fail-closed config loader (mirroring
            # sensor.py::_load_auto_merge_config()) if per-ingestion-path
            # retention parity is ever required.
            #
            # D-158-A: persist_and_reconcile() always commits internally, so
            # in the HTTPS-injected-session case this commits the pending
            # SensorPush/CryptoEndpoint rows slightly ahead of this
            # function's own terminal db.flush() below. Accepted — the
            # DuplicatePayloadError/UnknownSensorError gates both fire before
            # this point, so the inconsistency window is not practically
            # reachable; worst case is advisory-only data committing early.
            persist_and_reconcile(
                db,
                hw_rows,
                None,
                logger,
                owns_session=_own_session,
                push_payload_id=payload_id,
            )

        if _own_session:
            db.commit()
        else:
            # Injected session: flush so rows are visible; caller owns final commit
            db.flush()
        return tag_ok

    except PushRefusedError:
        if _own_session:
            try:
                db.rollback()
            except Exception:
                pass
            print("ERROR: .qpush file refused for this sensor", file=sys.stderr)
            sys.exit(1)
        raise
    except DuplicatePayloadError:
        # Re-raise after rollback already done above (or by outer caller)
        if _own_session:
            # Air-gap path: surface as operator message
            print(
                f"ERROR: payload_id already imported: {envelope.get('payload_id', '')}",
                file=sys.stderr,
            )
            sys.exit(1)
        raise
    except UnknownSensorError:
        # Rollback already done at the FK catch above.
        if _own_session:
            # Air-gap path: surface as operator message
            # The id comes from an untrusted file; it is not echoed.
            print(
                "ERROR: the file names a sensor that is not enrolled on this console",
                file=sys.stderr,
            )
            sys.exit(1)
        raise
    except Exception as exc:
        if _own_session:
            try:
                db.rollback()
            except Exception:
                pass
            logger.warning("Ingest failed: %s", safe_str(exc))
            print(f"ERROR: ingest failed", file=sys.stderr)
            sys.exit(1)
        raise
    finally:
        if _own_session:
            db.close()
