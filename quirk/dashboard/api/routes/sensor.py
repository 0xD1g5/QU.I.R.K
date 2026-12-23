"""Phase 109 CONSOLE-01: sensor push ingestion endpoint + Phase 111 DASH-02: sensor registry.

POST /api/sensor/push — ingest a sensor push envelope.
GET  /api/sensor/registry — return all enrolled sensors with push-status.

POST /api/sensor/push — Phase 109 CONSOLE-01: sensor push ingestion endpoint.

Security contract (§6 locked failure ladder)
---------------------------------------------
Auth (401)      Router-level require_auth; no require_csrf (M2M, never browser).
Body size (413) Content-Length header check + actual body length check → 413 + audit.
Parse           zstd decompress (capped at _MAX_DECOMPRESS_BYTES) + PushEnvelope parse;
                schema_version / sensor_version mismatch is warn-only, never 422/500.
Replay (422)    pushed_at outside ±15 min of received_at → 422 + console_utc + audit.
Sensor (4xx)    Unknown sensor_id → 404 + audit.
Dedup (409)     DuplicatePayloadError from _ingest_envelope → 409 fixed string + audit.
OK (200)        Persists SensorPush + CryptoEndpoint rows; audit status="ok".

Threat mitigations
------------------
T-109-04  Router-level Depends(require_auth) — no per-handler bypass possible.
T-109-05  ±15-min replay window + payload_id UNIQUE constraint.
T-109-06  _BODY_LIMIT=10MB Content-Length + body-length checks + _MAX_DECOMPRESS_BYTES cap.
T-109-07  safe_str(exc) on all error paths; fixed strings for 409/unknown-sensor.
T-109-08  IntegrationDelivery row written on EVERY attempt, committed outside ingest try.
T-109-09  Sensor lookup before any persistence; unknown → 4xx + audit.
T-109-10  UNIQUE constraint + rollback-first → 409 fixed string (never stringify exc).
T-109-11  X-Sensor-Signature header read; its hmac-sha256=<hex> shape is checked and the
          value is carried as qpush_sig metadata.
T-260-20  The per-sensor push value (quirk.tokens.PUSH_TAG_HEADER) is checked against
          the stored hash of the push's bearer token before ingest; a mismatch, or its
          absence once the sensor has sent one, → 401 + audit, nothing ingested.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import List

import os

import yaml

from quirk.util.yaml_strict import DuplicateKeyError, safe_load_strict
import zstandard
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from quirk.cli.console_cmd import (
    DuplicatePayloadError,
    PushRefusedError,
    UnknownSensorError,
    _ingest_envelope,
)
from quirk.cli.sensor_cmd import _UUID_RE
from quirk.dashboard.api.deps import _default_db_path, get_db
from quirk.dashboard.api.middleware.auth import require_auth
from quirk.dashboard.api.middleware.sensor_auth import require_sensor_auth
from quirk.dashboard.api.schemas import SensorRegistryItem, SensorRegistryResponse
from quirk.models import IntegrationDelivery, MergeRun, Sensor, SensorToken
from quirk.tokens import PUSH_TAG_HEADER
from quirk.util.safe_exc import safe_str

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Routers — D-01/D-02: split push (sensor token) vs operator routes
# router           : operator require_auth — registry, merge, dashboard (D-02)
# sensor_push_router: per-sensor require_sensor_auth — POST /sensor/push only (D-01)
# ---------------------------------------------------------------------------
router = APIRouter(dependencies=[Depends(require_auth)])
sensor_push_router = APIRouter(dependencies=[Depends(require_sensor_auth)])

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
_BODY_LIMIT = 10 * 1024 * 1024           # 10 MB — Content-Length + body guard
_MAX_DECOMPRESS_BYTES = 20 * 1024 * 1024  # zstd cap (mirrors console_cmd.py D-09)
# Power-of-two C-layer window cap (zstd rounds max_window_size up to a window-log
# exponent; 20 MB would silently become 32 MB). The authoritative 20 MB limit is
# enforced by the post-read length check (WR-01).
_ZSTD_MAX_WINDOW = 32 * 1024 * 1024
_REPLAY_WINDOW = timedelta(minutes=15)    # pushed_at must be within ±15 min of received_at

# X-Sensor-Signature expected prefix (T-109-11)
_SIG_PREFIX = "hmac-sha256="

# ---------------------------------------------------------------------------
# Phase 111 DASH-02: sensor push-status constants + helper
# ---------------------------------------------------------------------------
# Sensors silent for more than _STALE_DAYS without any push are treated as
# decommissioned / forgotten — they become "unknown" rather than "stale" so
# the UI does not surface decade-old enrollments as perpetually overdue.
_STALE_DAYS = 30


def _sensor_status(s, now: datetime) -> str:
    """Compute push-status for a single Sensor row.

    Rules (replicate the per-sensor overdue logic from merge.scan._build_coverage_warning,
    but return a per-sensor string rather than an aggregate dict — Trap T7):

    - last_push_at is None → "unknown"  (never pushed, regardless of enrollment age)
    - last_push_at is set, now > last_push_at + 2×cadence → "stale"
    - otherwise → "current"

    ``expected_cadence_minutes`` defaults to 1440 (24h) when None.
    The 30-day decommissioned threshold from _build_coverage_warning is intentionally
    NOT applied here — _sensor_status reports each sensor's own status without
    suppressing old sensors (the UI can filter/sort as needed).
    """
    if s.last_push_at is None:
        return "unknown"

    last_push = s.last_push_at
    # Normalize: strip tzinfo if aware so comparison is always naive-UTC vs naive-UTC.
    # ``now`` is constructed as datetime.now(timezone.utc).replace(tzinfo=None) in the
    # caller — always naive.  If a future code path stores an aware datetime in
    # last_push_at, the mixed-tz comparison would raise TypeError at runtime (WR-01).
    if getattr(last_push, "tzinfo", None) is not None:
        last_push = last_push.replace(tzinfo=None)

    cadence_minutes = s.expected_cadence_minutes
    if cadence_minutes is None:
        cadence_minutes = 1440  # 24h fallback — architecture §6
    cadence = timedelta(minutes=cadence_minutes)

    if now > last_push + 2 * cadence:
        return "stale"
    return "current"


# ---------------------------------------------------------------------------
# Phase 114 AUTOMERGE-02: auto-merge config loader + trigger evaluator
# ---------------------------------------------------------------------------

def _load_auto_merge_config(config_path: str) -> dict:
    """Load console.auto_merge block from config.yaml.

    Priority: explicit path > QUIRK_CONFIG_PATH env var > ./config.yaml.
    Returns defaults when file absent, missing key, or malformed — never raises.
    Source: quirk/notify/config.py load_notifications_config L172-L184 pattern.
    """
    defaults: dict = {"enabled": True, "trigger_condition": "all-sensors-in"}
    effective_path = config_path or os.environ.get("QUIRK_CONFIG_PATH", "./config.yaml")
    if not effective_path or not os.path.isfile(effective_path):
        return defaults
    try:
        with open(effective_path, encoding="utf-8") as f:
            raw = safe_load_strict(f) or {}
        block = (raw.get("console") or {}).get("auto_merge") or {}
        return {**defaults, **block}
    except DuplicateKeyError as exc:
        logger.warning("console.auto_merge config ignored: CONFIG-005 %s", exc)
        return defaults
    except Exception:
        return defaults


def _eval_trigger_condition(db: Session, config_path: str) -> bool:
    """Return True if auto-merge should be scheduled for this push (D-03/D-04/D-09).

    Reads config first (fast exit when disabled). Evaluates against current DB
    state using the just-committed push (last_push_at is fresh).
    Source: _sensor_status (L84) + merge/scan._build_coverage_warning (L34) patterns.
    """
    cfg = _load_auto_merge_config(config_path)
    if not cfg.get("enabled", True):
        return False

    condition = cfg.get("trigger_condition", "all-sensors-in")

    if condition == "all-sensors-in":
        # Active sensors: Sensor rows that have AT LEAST ONE non-revoked SensorToken.
        # (D-04 + Pitfall 2): inclusion subquery — a sensor is "active" only when it has
        # a token with revoked_at IS NULL.  This correctly handles the re-key case where a
        # sensor has BOTH a revoked token (old) AND an active token (new) — the old exclusion
        # subquery would put such sensors in the excluded set even though they are still live.
        # Sensors with zero tokens produce no row in the inclusion set and are also
        # excluded, eliminating "ghost" enrollment half-rows that would block all merges.
        active_token_sensor_ids = (
            db.query(SensorToken.sensor_id)
            .filter(SensorToken.revoked_at.is_(None))
        )
        active_sensors = (
            db.query(Sensor)
            .filter(Sensor.sensor_id.in_(active_token_sensor_ids))
            .all()
        )
        if not active_sensors:
            return False
        if any(s.last_push_at is None for s in active_sensors):
            return False
        latest_merge = db.query(MergeRun).order_by(MergeRun.merged_at.desc()).first()
        if latest_merge is None:
            return True  # no prior merge — always trigger when all in
        # Normalize merged_at: strip tzinfo if aware (mirrors _sensor_status L111-112)
        # so a future code path that writes an aware datetime cannot raise TypeError.
        merged_at = latest_merge.merged_at
        if getattr(merged_at, "tzinfo", None) is not None:
            merged_at = merged_at.replace(tzinfo=None)
        latest_push = max(s.last_push_at for s in active_sensors)
        return latest_push > merged_at

    elif condition == "cadence-window":
        latest_merge = db.query(MergeRun).order_by(MergeRun.merged_at.desc()).first()
        if latest_merge is None:
            return True  # no prior merge — trigger immediately
        window_minutes = cfg.get("cadence_window_minutes")
        if window_minutes is None:
            first_sensor = db.query(Sensor).first()
            window_minutes = (
                (first_sensor.expected_cadence_minutes or 1440) if first_sensor else 1440
            )
        now = datetime.now(timezone.utc).replace(tzinfo=None)  # Pitfall 3: always naive UTC
        # Normalize merged_at: strip tzinfo if aware (mirrors _sensor_status L111-112)
        # so a future code path that writes an aware datetime cannot raise TypeError.
        merged_at_cw = latest_merge.merged_at
        if getattr(merged_at_cw, "tzinfo", None) is not None:
            merged_at_cw = merged_at_cw.replace(tzinfo=None)
        elapsed = (now - merged_at_cw).total_seconds() / 60
        return elapsed >= window_minutes

    return False  # unknown condition → safe default off (V5 input-validation)


# ---------------------------------------------------------------------------
# Phase 114 AUTOMERGE-01: auto-merge background task
# ---------------------------------------------------------------------------

def run_auto_merge(db_path: str, config_path: str) -> None:
    """Auto-merge background task — own session, own output_dir (D-02/D-11).

    Mirrors _cmd_merge's db_path/output_dir resolution exactly.
    Source: quirk/cli/sensor_cmd.py _cmd_merge L770-L797.
    All exceptions caught and surfaced via IntegrationDelivery audit row (D-10).
    Never propagates to the push transaction (D-11 structural isolation).
    """
    from quirk.db import get_session, init_db
    from quirk.intelligence.calibration import load_console_calibration
    from quirk.merge.scan import merge_scan
    from quirk.util.server_config import console_tls_designated_ports

    # Mirror _cmd_merge exactly (D-02)
    init_db(db_path)
    output_dir = os.path.dirname(os.path.abspath(db_path))

    try:
        with get_session(db_path) as db:
            # D-05: idempotent re-check — no-op if a MergeRun already covers latest pushes
            latest_merge = db.query(MergeRun).order_by(MergeRun.merged_at.desc()).first()
            if latest_merge is not None:
                latest_push = db.query(func.max(Sensor.last_push_at)).scalar()
                if latest_push is not None and latest_push <= latest_merge.merged_at:
                    return  # already covered — no-op (D-05)

            # D-12: reuse merge_scan() exactly as _cmd_merge does. No findings_deriver:
            # MergeRun.score must not depend on which entry point ran the merge
            # (228-REVIEW CR-01); /api/merge/latest recomputes its displayed score live.
            # Phase 258 D-04: score and record the console's configured
            # intelligence.* calibration, read at merge time from the same
            # config file the trigger evaluated (WR-01). Same calibration as
            # `quirk sensor merge`; no per-sensor profiles.
            # 258 review WR-03: a missing or unreadable config is scored
            # balanced but recorded as not recorded (D-03 note), never as a
            # configured balanced.
            cal_profile, cal_weights, cal_from_config = load_console_calibration(config_path)
            # Phase 266 D-15: same config file for the designated TLS ports.
            designated = console_tls_designated_ports(config_path)
            result = merge_scan(
                db, profile=cal_profile, weights=cal_weights, output_dir=output_dir,
                calibration_recorded=cal_from_config,
                tls_designated_ports=designated,
            )
            # get_session commit-on-exit persists MergeRun (merge_scan used flush)

            # D-10: success audit row in SAME session (Pitfall 6)
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            db.add(IntegrationDelivery(
                scan_id=result["scan_id"],
                finding_hash=None,
                destination="auto_merge",
                status="ok",
                attempted_at=now,
                error_summary=None,
            ))
            # get_session commit-on-exit persists both MergeRun + audit row atomically

    except Exception as exc:
        # D-10/D-11: failure surfaced via audit row; never touches push transaction
        logger.warning("Auto-merge failed: %s", safe_str(exc))
        try:
            init_db(db_path)
            with get_session(db_path) as audit_db:
                now = datetime.now(timezone.utc).replace(tzinfo=None)
                audit_db.add(IntegrationDelivery(
                    scan_id=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    finding_hash=None,
                    destination="auto_merge",
                    status="failed",
                    attempted_at=now,
                    error_summary=safe_str(exc),  # T-109-07: never str(exc)
                ))
        except Exception as audit_exc:
            logger.warning("Auto-merge audit row failed: %s", safe_str(audit_exc))


# ---------------------------------------------------------------------------
# Phase 111 DASH-02: GET /api/sensor/registry
# ---------------------------------------------------------------------------

@router.get("/sensor/registry")  # type: ignore[misc]
def get_sensor_registry(db: Session = Depends(get_db)) -> dict:
    """GET /api/sensor/registry — list all enrolled sensors with push status.

    Returns each Sensor row with a computed status: "current" | "stale" | "unknown".
    Read-only — no db.add/flush/commit.
    """
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    sensors: List[Sensor] = (
        db.query(Sensor).order_by(Sensor.enrolled_at.desc()).all()
    )
    items: List[SensorRegistryItem] = [
        SensorRegistryItem(
            sensor_id=s.sensor_id,
            segment=s.segment,
            sensor_version=s.sensor_version,
            last_push_at=s.last_push_at,
            status=_sensor_status(s, now),
            legacy_input_accepted=s.v2_push_at is None,
        )
        for s in sensors
    ]
    return SensorRegistryResponse(sensors=items).model_dump()


# ---------------------------------------------------------------------------
# Pydantic model
# ---------------------------------------------------------------------------
class PushEnvelope(BaseModel):
    """Wire model for a sensor push payload.

    extra='ignore': unknown fields from newer sensor versions are dropped
    silently (D-11, version-skew warn-only policy).
    """

    model_config = ConfigDict(extra="ignore")

    # 229-REVIEW WR-02: a blank id is unmatchable as the merge's latest-push key
    # and, being UNIQUE, would 409 every later blank push. 64 = column width.
    payload_id: str = Field(min_length=1, max_length=64, pattern=r"\S")
    pushed_at: str
    schema_version: str
    sensor_version: str
    sensor_id: str
    segment: str
    findings: list = Field(default_factory=list)
    # Phase 158 HWLC-15: bare `None` default (NOT default_factory=list) so the wire
    # invariant is structurally distinguishable: None = the sending sensor never sent
    # this field ("no observation", old binary); [] = a new sensor confirmed zero
    # hardware devices on its local scan.
    hardware_devices: list | None = None


# ---------------------------------------------------------------------------
# Audit helper
# ---------------------------------------------------------------------------
def _audit(
    db: Session,
    scan_id: str,
    status: str,
    error_summary: str | None = None,
    *,
    client_ip: str | None = None,
    sensor_id: str | None = None,
) -> None:
    """Write one IntegrationDelivery row for this push attempt.

    **Transactional contract:** This function ALWAYS calls ``db.commit()``
    internally.  Callers on the error path MUST call ``db.rollback()`` first
    (or otherwise be in a clean session state) so the audit row is not
    entangled with the failed transaction.  Callers on the success path add
    the ok row directly and commit outside this helper — two patterns exist
    intentionally so the success path commits ingest data + audit atomically.

    If the audit commit itself fails we log a WARNING and swallow the error —
    never mask the original error that triggered the audit write.
    """
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    row = IntegrationDelivery(
        scan_id=scan_id,
        finding_hash=None,
        destination="sensor_push",
        status=status,
        attempted_at=now,
        error_summary=error_summary,
        client_ip=client_ip,
        sensor_id=sensor_id,
    )
    db.add(row)
    try:
        db.commit()
    except Exception as exc:
        logger.warning("Audit row commit failed: %s", safe_str(exc))


def _origin(request: Request) -> dict:
    """Audit-row origin fields: source address, and sensor id once authenticated."""
    return {
        "client_ip": request.client.host if request.client else None,
        "sensor_id": getattr(request.state, "sensor_id", None),
    }


# ---------------------------------------------------------------------------
# Route handler — on sensor_push_router (require_sensor_auth, not require_auth)
# ---------------------------------------------------------------------------
@sensor_push_router.post("/sensor/push")
async def sensor_push(
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict:
    """POST /api/sensor/push — ingest a sensor push envelope.

    Full §6 failure ladder with IntegrationDelivery audit on every branch.
    """
    received_at = datetime.now(timezone.utc).replace(tzinfo=None)
    # scan_id used for audit rows — use received_at ISO string as surrogate
    scan_id = received_at.strftime("%Y-%m-%dT%H:%M:%SZ")

    # ------------------------------------------------------------------
    # T-109-06 — Body size guard (Content-Length header check)
    # ------------------------------------------------------------------
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            cl_int = int(content_length)
        except ValueError:
            cl_int = 0
        if cl_int > _BODY_LIMIT:
            _audit(db, scan_id, "failed", "payload_too_large", **_origin(request))
            raise HTTPException(status_code=413, detail="Payload too large (10 MB limit)")

    body = await request.body()
    if len(body) > _BODY_LIMIT:
        _audit(db, scan_id, "failed", "payload_too_large", **_origin(request))
        raise HTTPException(status_code=413, detail="Payload too large (10 MB limit)")

    # ------------------------------------------------------------------
    # T-109-11 — X-Sensor-Signature: read, check the hmac-sha256=<hex> shape,
    # carry the value as qpush_sig metadata
    # ------------------------------------------------------------------
    qpush_sig: str | None = None
    raw_sig = request.headers.get("X-Sensor-Signature")
    if raw_sig is not None:
        if isinstance(raw_sig, str) and raw_sig.startswith(_SIG_PREFIX):
            qpush_sig = raw_sig
        else:
            logger.warning(
                "X-Sensor-Signature present but malformed (expected '%s<hex>'): dropping",
                _SIG_PREFIX,
            )

    # ------------------------------------------------------------------
    # Decompress body (zstd cap — T-109-06)
    # ------------------------------------------------------------------
    try:
        dctx = zstandard.ZstdDecompressor(max_window_size=_ZSTD_MAX_WINDOW)
        raw = dctx.stream_reader(body).read(_MAX_DECOMPRESS_BYTES + 1)
        if len(raw) > _MAX_DECOMPRESS_BYTES:
            _audit(db, scan_id, "failed", "decompressed_payload_too_large", **_origin(request))
            raise HTTPException(
                status_code=413,
                detail="Decompressed payload exceeds 20 MB limit",
            )
    except HTTPException:
        raise
    except Exception as exc:
        _audit(db, scan_id, "failed", safe_str(exc), **_origin(request))
        raise HTTPException(status_code=400, detail="Body is not valid zstd-compressed data")

    # ------------------------------------------------------------------
    # Parse JSON + PushEnvelope (extra='ignore' — version-skew warn-only)
    # ------------------------------------------------------------------
    try:
        envelope_dict = json.loads(raw.decode("utf-8"))
        envelope = PushEnvelope(**envelope_dict)
    except Exception as exc:
        _audit(db, scan_id, "failed", safe_str(exc), **_origin(request))
        raise HTTPException(status_code=400, detail="Body could not be parsed as a push envelope")

    # Update scan_id to pushed_at once parsed (better traceability).
    # WR-03: clamp to 64 chars so untrusted pushed_at cannot overflow
    # IntegrationDelivery.scan_id String(64) or inject long strings into audit rows.
    scan_id = (envelope.pushed_at or scan_id)[:64]

    # schema_version / sensor_version mismatch → warn-only, never block
    # (logged at DEBUG so integration tests don't surface noise)
    logger.debug(
        "sensor_push: sensor_id=%s schema_version=%s sensor_version=%s",
        envelope.sensor_id,
        envelope.schema_version,
        envelope.sensor_version,
    )

    # ------------------------------------------------------------------
    # T-109-05 — Replay window check: pushed_at must be within ±15 min
    # ------------------------------------------------------------------
    pushed_at_dt: datetime | None = None
    try:
        pushed_at_dt = (
            datetime.fromisoformat(envelope.pushed_at.replace("Z", "+00:00"))
            .replace(tzinfo=None)
        )
    except (ValueError, AttributeError):
        pass

    if pushed_at_dt is None:
        _audit(db, scan_id, "failed", "unparseable_pushed_at", **_origin(request))
        raise HTTPException(status_code=422, detail="pushed_at is not a valid ISO-8601 timestamp")

    delta = abs(received_at - pushed_at_dt)
    if delta > _REPLAY_WINDOW:
        console_utc = received_at.strftime("%Y-%m-%dT%H:%M:%SZ")
        _audit(db, scan_id, "failed", "replay_window_exceeded", **_origin(request))
        raise HTTPException(
            status_code=422,
            detail={"error": "replay_window_exceeded", "console_utc": console_utc},
        )

    # ------------------------------------------------------------------
    # T-109-09 — Sensor lookup: use token-resolved sensor_id (D-04)
    # Token identity is authoritative; envelope.sensor_id is informational only.
    # ------------------------------------------------------------------
    token_sensor_id = request.state.sensor_id  # resolved by require_sensor_auth (D-04)

    # AUDIT-08: defense-in-depth — re-validate UUID shape before any DB access.
    # Enrollment already validates shape; this guard catches pathological edge cases
    # (legacy data, token store corruption) before they reach the ingest path.
    if not _UUID_RE.match(token_sensor_id):
        db.rollback()
        _audit(db, scan_id, "failed", "invalid_sensor_id_shape", **_origin(request))
        raise HTTPException(status_code=400, detail="Invalid sensor_id shape")

    sensor_row = db.query(Sensor).filter(Sensor.sensor_id == token_sensor_id).first()
    if sensor_row is None:
        _audit(db, scan_id, "failed", "unknown_sensor_id", **_origin(request))
        raise HTTPException(status_code=404, detail="Unknown sensor_id")

    # D-05: Envelope sensor_id mismatch check — token wins; body mismatch → 403
    if envelope.sensor_id != token_sensor_id:
        _audit(db, scan_id, "failed", "sensor_id_mismatch", **_origin(request))
        raise HTTPException(status_code=403, detail="sensor_id mismatch: token does not match envelope")

    # ------------------------------------------------------------------
    # Ingest: dedup + last_push_at + CryptoEndpoint rows
    # ------------------------------------------------------------------
    # Resolve config_path once here so _ingest_envelope, _eval_trigger_condition,
    # and run_auto_merge all read from the same file (WR-01).
    ingest_config_path = os.environ.get("QUIRK_CONFIG_PATH", "./config.yaml")
    try:
        tag_ok = _ingest_envelope(
            # WR-02 (Phase 158 review): pass the validated/coerced Pydantic
            # model's dump, not the original unvalidated envelope_dict --
            # today they happen to agree (a hardware_devices type mismatch
            # would already fail PushEnvelope validation above and
            # short-circuit before this point), but that is an implicit
            # invariant a future relaxation of PushEnvelope's field types
            # could silently break.
            envelope.model_dump(),
            config_path=ingest_config_path,
            skip_replay_window=False,
            qpush_sig=qpush_sig,
            db=db,
            push_body=body,
            push_tag=request.headers.get(PUSH_TAG_HEADER),
            token_hashes=[h for h in [getattr(request.state, "token_hash", None)] if h],
        )
    except PushRefusedError:
        # T-260-20 — fixed string; nothing ingested
        db.rollback()
        _audit(db, scan_id, "failed", "push_value_refused", **_origin(request))
        raise HTTPException(status_code=401, detail="Sensor push refused")
    except DuplicatePayloadError:
        # T-109-10 — fixed string, never stringify exception (LEAK-02)
        # CR-01: call db.rollback() before _audit so the session is in a clean state
        db.rollback()
        _audit(db, scan_id, "failed", "duplicate_payload_id", **_origin(request))
        raise HTTPException(status_code=409, detail="Duplicate payload_id")
    except UnknownSensorError:
        # CR-02: FK race — sensor deleted between route SELECT and _ingest_envelope INSERT.
        # Catch explicitly so this returns 404, not 500 (bare except).
        db.rollback()
        _audit(db, scan_id, "failed", "unknown_sensor_id", **_origin(request))
        raise HTTPException(status_code=404, detail="Unknown sensor_id")
    except Exception as exc:
        # CR-01: db.rollback() before _audit to ensure clean session state
        db.rollback()
        _audit(db, scan_id, "failed", safe_str(exc), **_origin(request))
        raise HTTPException(status_code=500, detail="Ingest failed")

    # ------------------------------------------------------------------
    # WR-02: write the "ok" audit row BEFORE the final commit so both the
    # ingest data and the audit row are committed atomically in one transaction.
    # The ok row is added directly via db.add() (success path does not call
    # _audit, which commits on its own); the final db.commit() below persists it.
    # ------------------------------------------------------------------
    now_audit = datetime.now(timezone.utc).replace(tzinfo=None)
    ok_row = IntegrationDelivery(
        scan_id=scan_id,
        finding_hash=None,
        destination="sensor_push",
        status="ok",
        attempted_at=now_audit,
        # Accepted without the per-sensor push value: still "ok", but marked
        # so the audit table tells it apart from a verified push.
        error_summary=None if tag_ok else "legacy_push_accepted",
        **_origin(request),
    )
    db.add(ok_row)

    # Commit (ingest used flush-only; ok audit row added above — single commit)
    try:
        db.commit()
    except Exception as exc:
        logger.warning("Final commit failed: %s", safe_str(exc))
        db.rollback()
        _audit(db, scan_id, "failed", safe_str(exc), **_origin(request))
        raise HTTPException(status_code=500, detail="Ingest commit failed")

    # ------------------------------------------------------------------
    # D-01/D-03: evaluate trigger AFTER final commit, BEFORE return.
    # Uses request-scoped db (still open; last_push_at just committed).
    # Pass only scalar str args — never ORM objects or request session (Pitfall 1).
    # ------------------------------------------------------------------
    db_path = _default_db_path()
    config_path = ingest_config_path  # IN-02: reuse the single resolution above
    if _eval_trigger_condition(db, config_path):
        background_tasks.add_task(run_auto_merge, db_path, config_path)

    return {"status": "accepted", "sensor_id": envelope.sensor_id, "payload_id": envelope.payload_id}
