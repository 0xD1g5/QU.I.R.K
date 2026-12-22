"""SECG-03 regression cases for ledger item 999.124 (sensor result ingest)."""
from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
import zstandard
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from quirk.cli.sensor_cmd import _sign
from quirk.dashboard.api.app import create_app
from quirk.dashboard.api.deps import get_db
from tests.conftest import make_isolated_memory_engine

# Wire names for the current-version push value (HTTP header, file header field).
_TAG_HEADER = "X-Sensor-Push-V2"
_TAG_FIELD = "qpush-v2"
_TAG_PREFIX = "qpush-v2="
_TAG_LABEL = b"quirk-qpush-v2"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _mac(secret: bytes, msg: bytes) -> bytes:
    """SHA-256 MAC written out with hashlib alone, independent of quirk code."""
    block = 64
    if len(secret) > block:
        secret = hashlib.sha256(secret).digest()
    secret = secret.ljust(block, b"\0")
    inner = hashlib.sha256(bytes(b ^ 0x36 for b in secret) + msg).digest()
    return hashlib.sha256(bytes(b ^ 0x5C for b in secret) + inner).digest()


def _tag(raw_token: str, body: bytes) -> str:
    """The current-version push value a sensor holding raw_token sends."""
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    derived = _mac(bytes.fromhex(token_hash), _TAG_LABEL)
    return _TAG_PREFIX + _mac(derived, body).hex()


def _body(sensor_id: str) -> bytes:
    envelope = {
        "payload_id": str(uuid.uuid4()),
        "pushed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_version": "1.0.0",
        "sensor_version": "5.4.0",
        "sensor_id": sensor_id,
        "segment": "seg-a",
        "findings": [],
    }
    raw = json.dumps(envelope, ensure_ascii=False).encode("utf-8")
    return zstandard.ZstdCompressor(level=3).compress(raw)


def _seed(session_factory, sensor_id: str, revoked: bool = False) -> str:
    """Enroll sensor_id with one token; return the raw token."""
    from quirk.models import Sensor, SensorToken

    raw_token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    db = session_factory()
    try:
        db.add(Sensor(
            sensor_id=sensor_id,
            segment="seg-a",
            engagement=None,
            enrolled_at=now,
            last_push_at=None,
            expected_cadence_minutes=1440,
            sensor_version="5.4.0",
        ))
        db.add(SensorToken(
            sensor_id=sensor_id,
            token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
            created_at=now,
            revoked_at=now if revoked else None,
        ))
        db.commit()
    finally:
        db.close()
    return raw_token


def _push_rows(session_factory, sensor_id: str) -> int:
    from quirk.models import SensorPush

    db = session_factory()
    try:
        return db.query(SensorPush).filter(SensorPush.sensor_id == sensor_id).count()
    finally:
        db.close()


# --- HTTP transport ---------------------------------------------------------


def _http(monkeypatch):
    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)
    engine = make_isolated_memory_engine()
    factory = sessionmaker(engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app, raise_server_exceptions=False), factory


def _post(client, raw_token: str, body: bytes, tag: str | None):
    headers = {
        "Content-Type": "application/octet-stream",
        "Authorization": f"Bearer {raw_token}",
    }
    if tag is not None:
        headers[_TAG_HEADER] = tag
    return client.post("/api/sensor/push", content=body, headers=headers)


# --- File transport ---------------------------------------------------------


def _file_factory():
    from quirk.dashboard.api.deps import _default_db_path
    from quirk.db import init_db

    return sessionmaker(init_db(_default_db_path()))


def _write(tmp_path: Path, body: bytes, header: dict | None) -> Path:
    path = tmp_path / f"{uuid.uuid4()}.qpush"
    if header is None:
        path.write_bytes(body)
    else:
        line = json.dumps(header, ensure_ascii=True).encode("ascii") + b"\n"
        path.write_bytes(line + body)
    return path


def _header(body: bytes, tag: str | None) -> dict:
    """File header as a sensor writes it: the legacy field, plus tag if given."""
    legacy = _sign(body, secrets.token_bytes(32))
    header = {legacy.split("=", 1)[0]: legacy}
    if tag is not None:
        header[_TAG_FIELD] = tag
    return header


def _import(path: Path, config: str | None = None) -> int:
    from quirk.cli.console_cmd import _cmd_import_results

    class Args:
        pass

    Args.file = str(path)
    Args.config = config

    try:
        _cmd_import_results(Args())
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 1
    return 0


def _sid() -> str:
    return str(uuid.uuid4())


# ---------------------------------------------------------------------------
# Cases
# ---------------------------------------------------------------------------


def test_secg03_case_1(monkeypatch):
    """SECG-03 case 1: HTTP ingest, refusal path."""
    client, factory = _http(monkeypatch)
    sid = _sid()
    raw_token = _seed(factory, sid)
    body = _body(sid)
    other = _body(sid)

    resp = _post(client, raw_token, body, _tag(raw_token, other))

    assert resp.status_code == 401, resp.text
    assert _push_rows(factory, sid) == 0


def test_secg03_case_2(tmp_path):
    """SECG-03 case 2: file import, refusal path."""
    factory = _file_factory()
    sid = _sid()
    raw_token = _seed(factory, sid)
    body = _body(sid)
    header = _header(body, _tag(raw_token, body))
    altered = _body(sid)

    rc = _import(_write(tmp_path, altered, header))

    assert rc == 1
    assert _push_rows(factory, sid) == 0


def test_secg03_case_3(tmp_path):
    """SECG-03 case 3: file import, refusal path for another sensor's input."""
    factory = _file_factory()
    sid = _sid()
    _seed(factory, sid)
    other_token = _seed(factory, _sid())
    body = _body(sid)

    rc = _import(_write(tmp_path, body, _header(body, _tag(other_token, body))))

    assert rc == 1
    assert _push_rows(factory, sid) == 0


def test_secg03_case_4(monkeypatch, tmp_path):
    """SECG-03 case 4: both transports, refusal path after a sensor upgrade."""
    client, factory = _http(monkeypatch)
    sid = _sid()
    raw_token = _seed(factory, sid)
    first = _body(sid)
    assert _post(client, raw_token, first, _tag(raw_token, first)).status_code == 200
    resp = _post(client, raw_token, _body(sid), None)
    assert resp.status_code == 401, resp.text
    assert _push_rows(factory, sid) == 1

    file_factory = _file_factory()
    fsid = _sid()
    ftoken = _seed(file_factory, fsid)
    fbody = _body(fsid)
    assert _import(_write(tmp_path, fbody, _header(fbody, _tag(ftoken, fbody)))) == 0
    assert _import(_write(tmp_path, _body(fsid), None)) == 1
    later = _body(fsid)
    assert _import(_write(tmp_path, later, _header(later, None))) == 1
    assert _push_rows(file_factory, fsid) == 1


def test_secg03_case_5(tmp_path):
    """SECG-03 case 5: file import, refusal path for a revoked sensor."""
    factory = _file_factory()
    sid = _sid()
    raw_token = _seed(factory, sid, revoked=True)
    body = _body(sid)

    rc = _import(_write(tmp_path, body, _header(body, _tag(raw_token, body))))

    assert rc == 1
    assert _push_rows(factory, sid) == 0


def test_secg03_case_6(monkeypatch, tmp_path):
    """SECG-03 case 6: positive control, both transports accept current-version input."""
    client, factory = _http(monkeypatch)
    sid = _sid()
    raw_token = _seed(factory, sid)
    body = _body(sid)
    resp = _post(client, raw_token, body, _tag(raw_token, body))
    assert resp.status_code == 200, resp.text
    assert _push_rows(factory, sid) == 1

    file_factory = _file_factory()
    fsid = _sid()
    ftoken = _seed(file_factory, fsid)
    fbody = _body(fsid)
    assert _import(_write(tmp_path, fbody, _header(fbody, _tag(ftoken, fbody)))) == 0
    assert _push_rows(file_factory, fsid) == 1


def test_secg03_case_7(monkeypatch, tmp_path):
    """SECG-03 case 7: control, both transports accept input from a not-yet-upgraded sensor."""
    client, factory = _http(monkeypatch)
    sid = _sid()
    raw_token = _seed(factory, sid)
    resp = _post(client, raw_token, _body(sid), None)
    assert resp.status_code == 200, resp.text
    assert _push_rows(factory, sid) == 1

    file_factory = _file_factory()
    fsid = _sid()
    _seed(file_factory, fsid)
    assert _import(_write(tmp_path, _body(fsid), None)) == 0
    framed = _body(fsid)
    assert _import(_write(tmp_path, framed, _header(framed, None))) == 0
    assert _push_rows(file_factory, fsid) == 2


def _sensor_yaml(tmp_path: Path, sensor_id: str, raw_token: str) -> Path:
    import yaml

    path = tmp_path / f"sensor-{sensor_id}.yaml"
    path.write_text(yaml.safe_dump({
        "console_url": "https://127.0.0.1:8512",
        "allow_internal_console": True,
        "sensor_id": sensor_id,
        "segment": "seg-a",
        "engagement": None,
        "sensor_version": "5.4.0",
        "hmac_key": secrets.token_bytes(32).hex(),
        "console_api_token": raw_token,
    }))
    return path


def _stub_local_scan(monkeypatch, tmp_path: Path) -> None:
    import quirk.cli.sensor_cmd as sensor_cmd

    monkeypatch.setattr(sensor_cmd, "_run_local_scan", lambda *a, **kw: 0)
    monkeypatch.setattr(sensor_cmd, "_scan_db_or_exit", lambda *a, **kw: "unused.db")
    monkeypatch.setattr(sensor_cmd, "_read_scan_endpoints", lambda *a, **kw: [])
    monkeypatch.setattr(sensor_cmd, "_read_scan_hardware_devices", lambda *a, **kw: [])
    monkeypatch.setattr(sensor_cmd, "_flush_spool", lambda *a, **kw: None)
    monkeypatch.setattr(sensor_cmd, "_spool_payload", lambda *a, **kw: None)
    scratch = tmp_path / "scan-out"
    scratch.mkdir()
    monkeypatch.setattr("tempfile.mkdtemp", lambda *a, **kw: str(scratch))


def test_secg03_case_8(monkeypatch, tmp_path):
    """SECG-03 case 8: both transports, sensor-built input counts as current-version input."""
    import httpx

    from quirk.cli.sensor_cmd import _cmd_export_results, _cmd_push

    _stub_local_scan(monkeypatch, tmp_path)
    client, factory = _http(monkeypatch)
    sid = _sid()
    raw_token = _seed(factory, sid)

    class _Forward:
        def __init__(self, **kwargs):
            pass

        def post(self, url, headers, content):
            return client.post("/api/sensor/push", content=content, headers=headers)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

    monkeypatch.setattr(httpx, "Client", _Forward)

    class PushArgs:
        config = str(_sensor_yaml(tmp_path, sid, raw_token))
        scan_config = "config.yaml"

    with pytest.raises(SystemExit) as exc:
        _cmd_push(PushArgs())
    assert exc.value.code == 0
    assert _push_rows(factory, sid) == 1
    resp = _post(client, raw_token, _body(sid), None)
    assert resp.status_code == 401, resp.text

    file_factory = _file_factory()
    fsid = _sid()
    ftoken = _seed(file_factory, fsid)
    out = tmp_path / "export"

    class ExportArgs:
        config = str(_sensor_yaml(tmp_path, fsid, ftoken))
        scan_config = "config.yaml"
        output = str(out)

    try:
        _cmd_export_results(ExportArgs())
    except SystemExit as exc_export:
        assert exc_export.code in (0, None)
    exported = list(out.glob("*.qpush"))
    assert len(exported) == 1
    assert _import(exported[0]) == 0
    assert _import(_write(tmp_path, _body(fsid), None)) == 1
    assert _push_rows(file_factory, fsid) == 1


@pytest.fixture(autouse=True)
def _quiet_auto_merge(monkeypatch, tmp_path):
    """Point the push route's config lookup at an empty file in tmp_path."""
    cfg = tmp_path / "config.yaml"
    cfg.write_text("{}\n")
    monkeypatch.setenv("QUIRK_CONFIG_PATH", str(cfg))


def test_secg03_case_9():
    """The shared ingest helper refuses a call that leaves out push_body."""
    from quirk.cli.console_cmd import _ingest_envelope

    envelope = {"payload_id": str(uuid.uuid4()), "sensor_id": "s", "segment": "a", "findings": []}
    with pytest.raises(TypeError, match="push_body"):
        _ingest_envelope(envelope, config_path="", db=object())


def test_secg03_case_11():
    """An explicit None is refused too; tests use the named opt-out."""
    from quirk.cli.console_cmd import _ingest_envelope

    envelope = {"payload_id": str(uuid.uuid4()), "sensor_id": "s", "segment": "a", "findings": []}
    with pytest.raises(TypeError, match="push_body"):
        _ingest_envelope(envelope, config_path="", db=object(), push_body=None)


_HELPER_FILE = "quirk/cli/console_cmd.py"


def test_secg03_case_10():
    """Every production caller of the shared ingest helper passes push_body,
    and none passes a literal None. Call sites are found from source at run
    time, not from a list."""
    import ast

    root = Path(__file__).resolve().parent.parent / "quirk"
    sites = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if name != "_ingest_envelope":
                continue
            kw = {k.arg: k.value for k in node.keywords if k.arg}
            where = f"{path.relative_to(root.parent)}:{node.lineno}"
            sites.append(where)
            assert "push_body" in kw, f"{where} leaves out push_body"
            value = kw["push_body"]
            assert not (isinstance(value, ast.Constant) and value.value is None), (
                f"{where} passes push_body=None"
            )
    assert len(sites) >= 2, sites  # the HTTP route and the file import

    # Indirect forms the call scan cannot follow: an import alias, or any
    # reference to the helper that is not a direct call. The test opt-out
    # may only be named where it is defined.
    other = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        rel = f"{path.relative_to(root.parent)}"
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        called = {
            id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.alias) and node.name == "_ingest_envelope" and node.asname:
                other.append(f"{rel}: import alias {node.asname}")
            elif isinstance(node, (ast.Name, ast.Attribute)):
                name = node.id if isinstance(node, ast.Name) else node.attr
                if name == "_ingest_envelope" and id(node) not in called:
                    if not (rel == _HELPER_FILE and isinstance(node, ast.Name)
                            and isinstance(node.ctx, ast.Store)):
                        other.append(f"{rel}:{node.lineno} non-call reference")
                if name == "SKIP_PUSH_CHECK_FOR_TESTS" and rel != _HELPER_FILE:
                    other.append(f"{rel}:{node.lineno} uses the test opt-out")
            elif isinstance(node, ast.Constant) and node.value == "_ingest_envelope":
                other.append(f"{rel}:{node.lineno} names the helper as a string")
    assert other == [], other


# --- Push value bookkeeping (Phase 264) -------------------------------------


def _seed_without_token(session_factory, sensor_id: str) -> None:
    """Enroll sensor_id with no token row on record."""
    from quirk.models import Sensor

    db = session_factory()
    try:
        db.add(Sensor(
            sensor_id=sensor_id,
            segment="seg-a",
            engagement=None,
            enrolled_at=datetime.now(timezone.utc).replace(tzinfo=None),
            last_push_at=None,
            expected_cadence_minutes=1440,
            sensor_version="5.4.0",
        ))
        db.commit()
    finally:
        db.close()


def _push_audit(session_factory, status: str = "ok") -> list:
    from quirk.models import IntegrationDelivery

    db = session_factory()
    try:
        return [
            r.error_summary
            for r in db.query(IntegrationDelivery)
            .filter(IntegrationDelivery.destination == "sensor_push")
            .filter(IntegrationDelivery.status == status)
            .order_by(IntegrationDelivery.id)
            .all()
        ]
    finally:
        db.close()


def test_import_warning_names_the_enrolled_sensor(tmp_path, caplog):
    """A file without the per-sensor push value logs the enrolled sensor id."""
    factory = _file_factory()
    sid = _sid()
    _seed(factory, sid)

    with caplog.at_level("WARNING", logger="quirk.cli.console_cmd"):
        assert _import(_write(tmp_path, _body(sid), None)) == 0

    warnings = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert any(sid in m for m in warnings), warnings


def test_import_log_never_carries_an_unenrolled_sensor_id(tmp_path, caplog, capsys):
    """A file naming a sensor that is not enrolled is refused; the console
    output names only enrolled sensors."""
    _file_factory()
    marker = "not-enrolled-" + secrets.token_hex(8)

    with caplog.at_level("DEBUG"):
        assert _import(_write(tmp_path, _body(marker), None)) == 1

    assert all(marker not in r.getMessage() for r in caplog.records)
    captured = capsys.readouterr()
    assert marker not in captured.err + captured.out


def test_http_push_without_value_is_marked_in_the_audit_row(monkeypatch):
    """An accepted HTTPS push without the per-sensor push value is marked in
    its ok audit row; a push carrying the value is not."""
    client, factory = _http(monkeypatch)
    sid = _sid()
    raw_token = _seed(factory, sid)

    assert _post(client, raw_token, _body(sid), None).status_code == 200
    assert _push_audit(factory) == ["legacy_push_accepted"]

    body = _body(sid)
    assert _post(client, raw_token, body, _tag(raw_token, body)).status_code == 200
    assert _push_audit(factory) == ["legacy_push_accepted", None]


def test_import_refuses_a_sensor_with_no_token_on_record(tmp_path, caplog):
    """An enrolled sensor with no enrollment token on record has its files
    refused, with or without the push value, and the ERROR names it."""
    factory = _file_factory()
    sid = _sid()
    _seed_without_token(factory, sid)

    with caplog.at_level("ERROR", logger="quirk.cli.console_cmd"):
        assert _import(_write(tmp_path, _body(sid), None)) == 1
        body = _body(sid)
        tagged = _header(body, _tag(secrets.token_urlsafe(32), body))
        assert _import(_write(tmp_path, body, tagged)) == 1

    errors = [r.getMessage() for r in caplog.records if r.levelname == "ERROR"]
    assert any(sid in m for m in errors), errors
    assert _push_rows(factory, sid) == 0


def _http_on(monkeypatch, factory):
    """A TestClient whose requests use the same DB as ``factory``."""
    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)

    def override_get_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app, raise_server_exceptions=False)


def test_secg03_case_12(monkeypatch, tmp_path):
    """A v2 push over HTTPS makes the sensor refuse legacy files on import."""
    factory = _file_factory()
    client = _http_on(monkeypatch, factory)
    sid = _sid()
    raw_token = _seed(factory, sid)
    body = _body(sid)

    resp = _post(client, raw_token, body, _tag(raw_token, body))
    assert resp.status_code == 200, resp.text

    assert _import(_write(tmp_path, _body(sid), None)) == 1
    framed = _body(sid)
    assert _import(_write(tmp_path, framed, _header(framed, None))) == 1
    assert _push_rows(factory, sid) == 1


# --- Require current sensor pushes (server setting) --------------------------

_REQUIRE_KEY = "security.require_current_sensor_push"


def _set_admin(session_factory, key: str, value) -> None:
    from quirk.models import ServerSetting

    db = session_factory()
    try:
        db.add(ServerSetting(
            key=key,
            value_json=json.dumps(value),
            updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
        ))
        db.commit()
    finally:
        db.close()


def _config(tmp_path: Path, require: bool) -> str:
    path = tmp_path / f"console-{uuid.uuid4()}.yaml"
    path.write_text(
        "security:\n  require_current_sensor_push: "
        + ("true" if require else "false") + "\n"
    )
    return str(path)


def test_require_current_sensor_push_refuses_absent_value_http(monkeypatch):
    """With the setting on, an HTTPS push without the value is refused even
    from a sensor that has never sent one."""
    client, factory = _http(monkeypatch)
    sid = _sid()
    raw_token = _seed(factory, sid)
    _set_admin(factory, _REQUIRE_KEY, True)

    resp = _post(client, raw_token, _body(sid), None)

    assert resp.status_code == 401, resp.text
    assert _push_audit(factory, "failed") == ["push_value_refused"]
    assert _push_rows(factory, sid) == 0
    body = _body(sid)
    assert _post(client, raw_token, body, _tag(raw_token, body)).status_code == 200


def test_require_current_sensor_push_refuses_absent_value_import(tmp_path):
    """With the setting on, a file without the value is refused on import."""
    factory = _file_factory()
    sid = _sid()
    raw_token = _seed(factory, sid)
    _set_admin(factory, _REQUIRE_KEY, True)

    assert _import(_write(tmp_path, _body(sid), None)) == 1
    framed = _body(sid)
    assert _import(_write(tmp_path, framed, _header(framed, None))) == 1
    assert _push_rows(factory, sid) == 0
    body = _body(sid)
    assert _import(_write(tmp_path, body, _header(body, _tag(raw_token, body)))) == 0


def test_require_current_sensor_push_off_keeps_accepting(monkeypatch, tmp_path):
    """With the setting off, a sensor that has never sent the value is still
    accepted on both transports."""
    client, factory = _http(monkeypatch)
    sid = _sid()
    raw_token = _seed(factory, sid)
    _set_admin(factory, _REQUIRE_KEY, False)
    assert _post(client, raw_token, _body(sid), None).status_code == 200

    file_factory = _file_factory()
    fsid = _sid()
    _seed(file_factory, fsid)
    _set_admin(file_factory, _REQUIRE_KEY, False)
    assert _import(_write(tmp_path, _body(fsid), None)) == 0


def test_require_current_sensor_push_config_yaml_and_admin_precedence(tmp_path):
    """config.yaml turns the setting on; an admin setting overrides it."""
    factory = _file_factory()
    on = _config(tmp_path, True)

    sid = _sid()
    _seed(factory, sid)
    assert _import(_write(tmp_path, _body(sid), None), on) == 1

    _set_admin(factory, _REQUIRE_KEY, False)
    assert _import(_write(tmp_path, _body(sid), None), on) == 0
    assert _push_rows(factory, sid) == 1


def test_require_current_sensor_push_read_error_refuses_untagged(
    tmp_path, monkeypatch, caplog
):
    """If the setting cannot be read, the console logs an ERROR and refuses
    files without the per-sensor push value; files carrying it still import."""
    import quirk.util.server_settings as server_settings

    def _broken(*a, **kw):
        raise RuntimeError("settings unavailable")

    monkeypatch.setattr(server_settings, "resolve_server_settings", _broken)
    factory = _file_factory()
    sid = _sid()
    raw_token = _seed(factory, sid)

    with caplog.at_level("ERROR", logger="quirk.cli.console_cmd"):
        assert _import(_write(tmp_path, _body(sid), None)) == 1
        body = _body(sid)
        tagged = _header(body, _tag(raw_token, body))
        assert _import(_write(tmp_path, body, tagged)) == 0

    errors = [r.getMessage() for r in caplog.records if r.levelname == "ERROR"]
    assert any(_REQUIRE_KEY in m for m in errors), errors
    assert _push_rows(factory, sid) == 1


def test_require_current_sensor_push_import_reads_the_server_config(
    tmp_path, monkeypatch
):
    """The import command reads the same config file the server does
    (QUIRK_CONFIG_PATH), whatever directory it runs from."""
    from quirk.cli.console_cmd import run_console

    factory = _file_factory()
    sid = _sid()
    _seed(factory, sid)
    monkeypatch.setenv("QUIRK_CONFIG_PATH", _config(tmp_path, True))
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    path = _write(tmp_path, _body(sid), None)
    with pytest.raises(SystemExit) as exc:
        run_console(["import-results", str(path)])
    assert exc.value.code == 1
    assert _push_rows(factory, sid) == 0


def test_require_current_sensor_push_config_yaml_on_http(monkeypatch, tmp_path):
    """The server's config.yaml turns the setting on for HTTPS pushes."""
    client, factory = _http(monkeypatch)
    monkeypatch.setenv("QUIRK_CONFIG_PATH", _config(tmp_path, True))
    sid = _sid()
    raw_token = _seed(factory, sid)

    assert _post(client, raw_token, _body(sid), None).status_code == 401
    assert _push_rows(factory, sid) == 0


def test_require_current_sensor_push_unusable_config_refuses_untagged(tmp_path):
    """A server config that cannot be used counts as the setting on."""
    bad = tmp_path / "bad.yaml"
    bad.write_text("security: [1]\n")
    factory = _file_factory()
    sid = _sid()
    raw_token = _seed(factory, sid)

    assert _import(_write(tmp_path, _body(sid), None), str(bad)) == 1
    body = _body(sid)
    tagged = _header(body, _tag(raw_token, body))
    assert _import(_write(tmp_path, body, tagged), str(bad)) == 0


def test_require_current_sensor_push_loads_from_config_dict():
    """The config loader keeps the value config.yaml sets."""
    from tests.test_broker_config_and_profile import _MINIMAL_RAW

    from quirk.config import config_from_dict

    raw = dict(_MINIMAL_RAW)
    raw["security"] = {"require_current_sensor_push": True}
    assert config_from_dict(raw).security.require_current_sensor_push is True
