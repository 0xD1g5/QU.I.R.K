"""Admin server-settings router — Phase 250 / ADMIN-04.

  GET    /api/settings            effective value + source for every admin key
  PUT    /api/settings            set overrides ({"changes": {key: value}}), audited
  DELETE /api/settings/{key}      clear an override, audited
  GET    /api/settings/history    newest-first audit rows (max 50)

D-14: every route (GET included) needs a configured API token. With none
configured the router refuses with 403 ``admin_requires_token`` rather than
passing through like ``require_auth`` does. Secret values are never stored or
returned: notifications hold env-var names only (D-15).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from quirk.dashboard.api._timestamp_utils import stamp_utc_iso
from quirk.dashboard.api.deps import get_db
from quirk.dashboard.api.middleware.auth import require_auth
from quirk.dashboard.api.middleware.csrf import require_csrf
from quirk.errors import format_error
from quirk.models import ServerSetting, ServerSettingAudit
from quirk.util.server_config import resolve_operator_token
from quirk.util.server_settings import (
    ADMIN_KEYS,
    ENV_VARS,
    YAML_ONLY_REASONS,
    resolve_server_settings,
    token_fingerprint,
    validate_admin_value,
)

logger = logging.getLogger(__name__)


def require_admin_token() -> None:
    """D-14: refuse unless an API token is configured (GET included)."""
    state = resolve_operator_token()
    if state.error:
        logger.error("Operator auth configuration could not be read: %s", state.error)
        raise HTTPException(status_code=503, detail=format_error("DASHBOARD-014"))
    if not state.token:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "admin_requires_token",
                "message": format_error("DASHBOARD-015"),
            },
        )


router = APIRouter(
    dependencies=[Depends(require_auth), Depends(require_csrf), Depends(require_admin_token)]
)


class SettingsPutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    changes: Dict[str, Any]


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True)


def _resolved_or_503(db: Session):
    resolved = resolve_server_settings(db)
    if resolved.error:
        logger.error("Server configuration could not be read: %s", resolved.error)
        raise HTTPException(status_code=503, detail=format_error("DASHBOARD-014"))
    return resolved


def _payload(db: Session) -> dict:
    resolved = _resolved_or_503(db)
    return {
        "settings": [
            {
                "key": key,
                "value": resolved.values[key],
                "source": resolved.sources[key],
                "env_var": ENV_VARS.get(key),
            }
            for key in ADMIN_KEYS
        ],
        "yaml_only": [{"key": k, "reason": r} for k, r in YAML_ONLY_REASONS.items()],
    }


def _actor() -> str:
    # Re-read, because the file can change between the dependency check and
    # the write. Never fingerprint an unreadable state as the empty token:
    # an audit row must name the token that made the change, or nothing is
    # written at all.
    state = resolve_operator_token()
    if state.error or not state.token:
        if state.error:
            logger.error("Operator auth configuration could not be read: %s", state.error)
        raise HTTPException(status_code=503, detail=format_error("DASHBOARD-014"))
    return token_fingerprint(state.token)


@router.get("/settings")
def get_settings(db: Session = Depends(get_db)) -> dict:
    return _payload(db)


@router.put("/settings")
def put_settings(body: SettingsPutRequest, db: Session = Depends(get_db)) -> dict:
    if len(body.changes) > len(ADMIN_KEYS):
        raise HTTPException(status_code=422, detail="too many keys")
    validated: Dict[str, Any] = {}
    for key, value in body.changes.items():
        if key not in ADMIN_KEYS:
            raise HTTPException(status_code=422, detail=f"{key}: not an admin-settable key")
        try:
            validated[key] = validate_admin_value(key, value)
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None

    resolved = _resolved_or_503(db)
    actor = _actor()
    now = _utcnow_naive()
    try:
        for key, new in validated.items():
            row = db.get(ServerSetting, key)
            new_json = _dumps(new)
            if row is not None and _dumps(json.loads(row.value_json)) == new_json:
                continue
            db.add(
                ServerSettingAudit(
                    key=key,
                    action="set",
                    old_value_json=_dumps(resolved.values[key]),
                    new_value_json=new_json,
                    changed_by=actor,
                    changed_at=now,
                )
            )
            if row is None:
                db.add(ServerSetting(key=key, value_json=new_json, updated_at=now))
            else:
                row.value_json = new_json
                row.updated_at = now
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Settings changed concurrently; retry.") from None
    return _payload(db)


@router.delete("/settings/{key}", status_code=204)
def delete_setting(key: str, db: Session = Depends(get_db)) -> None:
    row = db.get(ServerSetting, key) if key in ADMIN_KEYS else None
    if row is None:
        raise HTTPException(status_code=404, detail="No override for that setting.")
    try:
        db.add(
            ServerSettingAudit(
                key=key,
                action="clear",
                old_value_json=row.value_json,
                new_value_json=None,
                changed_by=_actor(),
                changed_at=_utcnow_naive(),
            )
        )
        db.delete(row)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Settings changed concurrently; retry.") from None


def _load(raw: Optional[str]) -> Any:
    return None if raw is None else json.loads(raw)


@router.get("/settings/history")
def settings_history(
    limit: int = Query(50, ge=1, le=50), db: Session = Depends(get_db)
) -> dict:
    rows = (
        db.query(ServerSettingAudit)
        .order_by(ServerSettingAudit.changed_at.desc(), ServerSettingAudit.id.desc())
        .limit(limit)
        .all()
    )
    return {
        "entries": [
            {
                "when": stamp_utc_iso(r.changed_at),
                "key": r.key,
                "old_value": _load(r.old_value_json),
                "new_value": _load(r.new_value_json),
                "changed_by": r.changed_by,
                "action": r.action,
            }
            for r in rows
        ]
    }
