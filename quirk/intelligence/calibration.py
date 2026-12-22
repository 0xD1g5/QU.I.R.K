"""Phase 258 CAL-01 / CAL-02: the one source of a scan's scoring calibration.

D-01: each scan records the calibration profile and applied
``intelligence.calibration_overrides`` it was scored under in
``scan_calibration`` (written by ``record_scan_calibration``).

D-02: ``resolve_scan_calibration`` is the only way a surface (headline,
history, Trends, Compare, notifications) learns a scan's calibration.

D-03: resolution order is the scan's own stored row, then
``ScanJob.calibration`` for the same scan_run_id (name only, no overrides),
then balanced. It never reads an intelligence JSON file and never borrows
another scan's row. When the answer is not from a stored row, the surface
shows ``calibration_note(profile, recorded=False)``.

D-04 / A-03 / A-05: the merged view is scored under the console's configured
calibration at merge time, recorded on ``MergeRun`` and read back by
``resolve_merge_calibration``. Every dashboard surface that scores a sensor
session (``is_sensor_origin``) uses ``resolve_sensor_session_calibration``:
the first MergeRun at or after the session's last sensor scan (Phase 264
D-01/D-02), with or without ``?segment=``. Only the merged view uses the
newest run.

This module imports only the stdlib, sqlalchemy and quirk.models /
quirk.config / quirk.util, never the web framework or the dashboard package, so the CLI,
scheduler and report writer can use it without the [dashboard] extra.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Dict, Optional, Tuple

from quirk.models import MergeRun, ScanCalibration, ScanJob

logger = logging.getLogger(__name__)

VALID_PROFILES: tuple[str, ...] = ("strict", "balanced", "lenient")
DEFAULT_PROFILE = "balanced"

# D-03: shown wherever a scan's calibration did not come from its stored row.
CALIBRATION_NOT_RECORDED_NOTE = "Calibration not recorded for this scan; scored as {profile}."

Overrides = Optional[Dict[str, Any]]


def calibration_note(profile: str, recorded: bool) -> Optional[str]:
    """D-03: the disclosure sentence, or None when the calibration was recorded."""
    if recorded:
        return None
    return CALIBRATION_NOT_RECORDED_NOTE.format(profile=profile)


# 258 review WR-05: shown wherever a score delta compares two scans scored
# under different calibrations (Trends, the scheduled-scan notification).
CALIBRATION_CHANGED_NOTE = (
    "Scored under different calibrations ({previous} -> {current}); "
    "the score delta is not a like-for-like posture change."
)


def _calibration_label(profile: str, overrides: Overrides) -> str:
    return f"{profile} + overrides" if overrides else profile


def calibration_change_note(
    previous_profile: str, previous_overrides: Overrides,
    current_profile: str, current_overrides: Overrides,
) -> Optional[str]:
    """WR-05: the disclosure for a delta across two calibrations, else None.

    The comparison is on the calibration actually applied (profile and
    overrides), not on whether each side was recorded.
    """
    prev_ov = _normalise_overrides(previous_overrides)
    cur_ov = _normalise_overrides(current_overrides)
    if (previous_profile, prev_ov) == (current_profile, cur_ov):
        return None
    prev_label = _calibration_label(previous_profile, prev_ov)
    cur_label = _calibration_label(current_profile, cur_ov)
    if prev_label == cur_label:
        cur_label = f"{current_profile} + different overrides"
    return CALIBRATION_CHANGED_NOTE.format(previous=prev_label, current=cur_label)


def _normalise_overrides(overrides: Any) -> Overrides:
    if not overrides or not isinstance(overrides, dict):
        return None
    return dict(overrides)


def _parse_overrides(raw: Optional[str]) -> Tuple[Overrides, bool]:
    """Return (overrides, ok). NULL is a valid "no overrides"; junk is not ok."""
    if raw is None:
        return None, True
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return None, False
    if not isinstance(value, dict):
        return None, False
    return (value or None), True


def resolve_scan_calibration(session, scan_run_id: Optional[str]) -> Tuple[str, Overrides, bool]:
    """D-02 / D-03: (profile, overrides, recorded) for exactly this scan.

    A malformed stored ``overrides_json`` returns (row.profile, None, False)
    so the surface discloses it rather than failing (T-258-01). A stored
    profile that is not a valid profile marks the whole row corrupt (258
    review IN-04): it is not a record, none of its overrides apply, and the
    resolver continues down the D-03 chain (review-2 IN-02): the exact
    ScanJob.calibration step, then balanced, each with the D-03 note.
    """
    if not scan_run_id:
        return DEFAULT_PROFILE, None, False

    row = session.get(ScanCalibration, scan_run_id)
    if row is not None and row.profile not in VALID_PROFILES:
        logger.warning(
            "scan_calibration row for %s has invalid profile %r; "
            "treating it as not recorded", scan_run_id, row.profile,
        )
        row = None
    if row is not None:
        overrides, ok = _parse_overrides(row.overrides_json)
        if not ok:
            logger.warning(
                "scan_calibration row for %s has malformed overrides_json; "
                "scoring without overrides", scan_run_id,
            )
            return row.profile, None, False
        return row.profile, overrides, True

    job = (
        session.query(ScanJob)
        .filter(ScanJob.scan_run_id == scan_run_id)
        .order_by(ScanJob.completed_at.desc())
        .first()
    )
    if job is not None and job.calibration in VALID_PROFILES:
        return job.calibration, None, False
    return DEFAULT_PROFILE, None, False


def record_scan_calibration(
    session, scan_run_id: str, profile: str, overrides: Overrides,
) -> ScanCalibration:
    """D-01: upsert this scan's calibration row. The caller commits."""
    norm = _normalise_overrides(overrides)
    overrides_json = json.dumps(norm, sort_keys=True) if norm else None
    now = datetime.now(timezone.utc)
    row = session.get(ScanCalibration, scan_run_id)
    if row is None:
        row = ScanCalibration(scan_run_id=scan_run_id)
        session.add(row)
    row.profile = profile
    row.overrides_json = overrides_json
    row.recorded_at = now
    return row


def calibration_from_cfg(cfg: Any) -> Tuple[str, Overrides]:
    """The one normalisation of a loaded config's calibration (D-01).

    Used by run_scan's recorder and the report writer so both score and record
    the same (profile, overrides).
    """
    intel = getattr(cfg, "intelligence", None)
    if intel is None:
        return DEFAULT_PROFILE, None
    profile = str(getattr(intel, "profile", DEFAULT_PROFILE) or DEFAULT_PROFILE).strip().lower()
    if profile not in VALID_PROFILES:
        profile = DEFAULT_PROFILE
    return profile, _normalise_overrides(getattr(intel, "calibration_overrides", None))


def resolve_merge_calibration(
    session,
    merge_run: Optional[MergeRun] = None,
    *,
    as_of: Optional[datetime] = None,
) -> Tuple[str, Overrides, bool]:
    """D-04 / A-03: the calibration a merged view was scored under.

    Uses ``merge_run`` when given. Phase 264 D-01: with ``as_of`` (a naive
    UTC datetime) it uses the FIRST MergeRun whose ``merged_at`` is on or
    after ``as_of`` (ordered merged_at, then id), the merge that was in force
    for a sensor session scanned at ``as_of``. It never moves on to a later
    run when that first run has NULL or invalid columns, and no eligible run
    gives balanced, not recorded (D-03). With neither argument it uses the
    newest MergeRun: that path is for the merged view only (D-04); a sensor
    session goes through resolve_sensor_session_calibration.
    NULL columns (pre-258 runs) or no run at all -> ('balanced', None, False).
    """
    if merge_run is None:
        query = session.query(MergeRun)
        if as_of is not None:
            # D-03: a None result falls to the balanced return below; it is
            # never replaced by the newest run.
            merge_run = (
                query.filter(MergeRun.merged_at >= as_of)
                .order_by(MergeRun.merged_at.asc(), MergeRun.id.asc())
                .first()
            )
        else:
            merge_run = query.order_by(MergeRun.merged_at.desc()).first()
    if merge_run is None or merge_run.calibration_profile not in VALID_PROFILES:
        return DEFAULT_PROFILE, None, False
    overrides, ok = _parse_overrides(merge_run.calibration_overrides_json)
    if not ok:
        return merge_run.calibration_profile, None, False
    return merge_run.calibration_profile, overrides, True


def is_sensor_origin(endpoints: Any) -> bool:
    """A-05: True when the scored rows include a pushed sensor row.

    Sensor rows carry ``sensor_id`` and no ``scan_run_id`` (the console assigns
    none, ``sensor_wire.CONSOLE_ASSIGNED``). A scored set that includes one is
    a merged view, so the dashboard scores it with a MergeRun's recorded
    calibration (Phase 264 D-02: the first run at or after the session's last
    sensor scan, resolve_sensor_session_calibration), with or without
    ``?segment=``. 258 review-2 WR-01: this includes a mixed set (the latest
    headline's 5-minute window can hold sensor rows and a local scan's rows);
    deciding on "every row" scored the mixed set balanced unsegmented and under
    the merge calibration with ``?segment=``, two calibrations for the same
    sensor rows. Rows from local scans only, and empty sets, resolve per scan
    (resolve_scan_calibration, D-02).
    """
    return any(
        getattr(ep, "sensor_id", None) and not getattr(ep, "scan_run_id", None)
        for ep in (endpoints or ())
    )


def _naive_utc(value: Any) -> Optional[datetime]:
    """A ``scanned_at`` value as a naive UTC datetime, or None when absent or
    unparseable (never raises)."""
    if isinstance(value, str):
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            value = datetime.fromisoformat(text)
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def resolve_sensor_session_calibration(session, endpoints: Any) -> Tuple[str, Overrides, bool]:
    """Phase 264 D-02: (profile, overrides, recorded) for a sensor session.

    The session's time is the latest ``scanned_at`` over its sensor-origin
    rows only (``sensor_id`` set, no ``scan_run_id``, the is_sensor_origin
    predicate), so a local scan's rows in the same window never move it. The
    calibration is the first MergeRun at or after that time
    (resolve_merge_calibration ``as_of``). A session with no sensor row that
    has a usable ``scanned_at`` cannot be placed in time and scores balanced,
    not recorded (D-03).
    """
    times = []
    for ep in endpoints or ():
        if getattr(ep, "sensor_id", None) and not getattr(ep, "scan_run_id", None):
            when = _naive_utc(getattr(ep, "scanned_at", None))
            if when is not None:
                times.append(when)
    if not times:
        return DEFAULT_PROFILE, None, False
    return resolve_merge_calibration(session, as_of=max(times))


# Top-level keys `quirk sensor enroll` writes to every sensor.yaml and no
# console config.yaml has (258 review-3 WR-01).
SENSOR_YAML_KEYS = frozenset({"sensor_id", "hmac_key", "console_api_token", "console_url"})


def db_pairs_with_cwd_config(db_path: Optional[str]) -> bool:
    """258 review-3 WR-02: True when ``db_path`` is a database the console
    server would open from this working directory with no QUIRK_DB_PATH
    (``deps.CWD_DB_CANDIDATES``). Only then is ./config.yaml here that
    console's config: the server reads its DB and ./config.yaml from one
    directory, while ``quirk sensor merge --db X`` / ``QUIRK_DB_PATH=X`` can
    be run from any project directory. ``None`` means the caller resolved no
    DB, so the server's own fallback applies unchanged."""
    if db_path is None:
        return True
    from quirk.dashboard.api.deps import CWD_DB_CANDIDATES

    target = os.path.realpath(db_path)
    return any(os.path.realpath(c) == target for c in CWD_DB_CANDIDATES)


def load_console_calibration(
    config_path: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Tuple[str, Overrides, bool]:
    """D-04: the console's configured calibration, read at merge time.

    Returns ``(profile, overrides, from_config)``. Path priority is the
    console server's own (258 review-2 WR-03): the explicit path, else
    ``server_config_path()`` (QUIRK_CONFIG_PATH, else ./config.yaml), so
    ``quirk sensor merge`` run beside the console's ./quirk-output/quirk.db
    reads the same config the console server and its auto-merge read.
    258 review-3 WR-02: given the merge's ``db_path``, the ./config.yaml
    fallback applies only when that DB is this directory's default
    (db_pairs_with_cwd_config); otherwise it is not recorded.

    258 review WR-03: when the config is missing, unreadable or not a mapping
    this returns ('balanced', None, False). The caller scores balanced but
    records NO calibration on the MergeRun, so the merged view shows the D-03
    "not recorded" note rather than a silent fallback claiming to be recorded.
    258 review-3 WR-01: only the ``intelligence:`` block is read (a push-only
    console's config.yaml needs no scanner blocks); a file holding a
    sensor.yaml's enrolment keys (SENSOR_YAML_KEYS) is not a console config
    and is not recorded either. This never raises.
    """
    from quirk.util.server_config import server_config_path

    if (
        not config_path
        and not os.environ.get("QUIRK_CONFIG_PATH")
        and not db_pairs_with_cwd_config(db_path)
    ):
        # 258 review-3 WR-02: a DB named by --db / QUIRK_DB_PATH is never
        # paired with this directory's ./config.yaml.
        logger.warning(
            "console calibration: database %r is not this directory's default "
            "database, so ./config.yaml is not read as its console config; "
            "merged view scored as balanced and recorded as not recorded",
            db_path,
        )
        return DEFAULT_PROFILE, None, False
    effective = config_path or server_config_path()
    if not effective or not os.path.isfile(effective):
        logger.warning(
            "console calibration: no console config at %r; merged view scored "
            "as balanced and recorded as not recorded", effective,
        )
        return DEFAULT_PROFILE, None, False
    try:
        from quirk.config import intelligence_from_dict
        from quirk.util.yaml_strict import safe_load_strict

        with open(effective, encoding="utf-8") as fh:
            raw = safe_load_strict(fh) or {}
        if not isinstance(raw, dict):
            logger.warning(
                "console calibration: %s is not a mapping; using balanced, "
                "not recorded", effective,
            )
            return DEFAULT_PROFILE, None, False
        # 258 review-3 WR-01: only intelligence.* is read. A push-only
        # console's config.yaml need not hold the scanner's assessment:/scan:
        # blocks, so building a full AppConfig wrongly rejected it. A
        # sensor.yaml is told apart by the enrolment keys it always carries
        # and a console config never does.
        sensor_keys = sorted(SENSOR_YAML_KEYS.intersection(raw))
        if sensor_keys:
            logger.warning(
                "console calibration: %s is a sensor.yaml (has %s), not a "
                "console config; using balanced, not recorded",
                effective, ", ".join(sensor_keys),
            )
            return DEFAULT_PROFILE, None, False
        intel_raw = raw.get("intelligence") or {}
        if not isinstance(intel_raw, dict):
            logger.warning(
                "console calibration: %s intelligence: is not a mapping; "
                "using balanced, not recorded", effective,
            )
            return DEFAULT_PROFILE, None, False
        # The scanner's own parser and normaliser (config_from_dict ->
        # calibration_from_cfg), so the merge and a local scan read the same
        # keys the same way.
        intel = intelligence_from_dict(intel_raw)
        profile, overrides = calibration_from_cfg(SimpleNamespace(intelligence=intel))
        return profile, overrides, True
    except Exception:  # noqa: BLE001 - a bad console config must not break a merge
        logger.warning(
            "console calibration unreadable at %s; using balanced, not recorded",
            effective,
        )
        return DEFAULT_PROFILE, None, False
