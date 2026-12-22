"""quirk sensor — Phase 108 SENSOR-01/02/03: distributed sensor agent CLI.

Subcommands
-----------
enroll          Bind sensor to a console; mint one-time enrollment token +
                persistent push credentials (hmac_key, console_api_token).
push            Run a local scan via subprocess, build the signed wire
                envelope, and POST over hard-verified HTTPS with tenacity
                retry.  Spools to disk when offline.
export-results  (stub for Plan 03) Export scan results to a .qpush file
                for air-gap transfer.

Security contract
-----------------
* verify=True is HARDCODED on the httpx.Client — no override parameter
  exists.  CI: tests/test_sensor_no_verify_false.py grep gate.
* follow_redirects=False prevents post-validation SSRF bypass.
* validate_external_url(console_url) is called before any network I/O.
* The one-time enrollment token is printed once and NEVER written to
  sensor.yaml; only the persistent push credentials (hmac_key,
  console_api_token) are stored.
* Spool filenames are {uuid4}.json.zst — no operator-controlled path
  components (T-108-08).
* v5.4 is single-process; no spool file lock required (RESEARCH Pitfall 7).
"""
from __future__ import annotations

import argparse
import hashlib
import hmac as _hmac
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

import yaml

from quirk.util.yaml_strict import DuplicateKeyError, safe_load_strict
from quirk.errors import format_error
import zstandard
from platformdirs import user_config_dir, user_data_dir
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

import quirk
from quirk.sensor_wire import (
    WIRE_BODY_LIMIT_BYTES,
    WIRE_DECOMPRESS_LIMIT_BYTES,
    encode_endpoint,
)
from quirk.tokens import PUSH_TAG_FIELD, PUSH_TAG_HEADER, push_tag, token_hash
from quirk.util.hosts import is_loopback_host
from quirk.util.no_redirect import _NoRedirectHandler          # STAB-02 prerequisite
from quirk.util.url_allowlist import validate_external_url

# ---------------------------------------------------------------------------
# UUID validation regex (CR-02: sensor_id from sensor.yaml used in filenames)
# ---------------------------------------------------------------------------

_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Spool constants (T-108-07: bounded dir prevents DoS via disk fill)
# ---------------------------------------------------------------------------

_SPOOL_MAX_FILES = 100
_SPOOL_MAX_BYTES = 500 * 1024 * 1024  # 500 MB


# ---------------------------------------------------------------------------
# Subparser + dispatch
# ---------------------------------------------------------------------------


def run_sensor(argv: list[str]) -> None:
    """Main entrypoint for ``quirk sensor`` subcommands.

    argv = sys.argv[2:] — does NOT include 'quirk' or 'sensor'.
    """
    parser = argparse.ArgumentParser(
        prog="quirk sensor",
        description="Distributed sensor management (Phase 108)",
    )
    sub = parser.add_subparsers(dest="action", required=True)

    enroll_p = sub.add_parser("enroll", help="Enroll sensor against a console")
    enroll_p.add_argument("console_url", help="Console base URL (https://...)")
    enroll_p.add_argument("--segment", required=True, help="Network segment label")
    enroll_p.add_argument(
        "--sensor-id",
        dest="sensor_id",
        default=None,
        help=(
            "Console-provisioned sensor UUID to bind this sensor to. Must match the "
            "sensor_id created by `quirk console enroll` so the console recognizes "
            "pushes from this sensor. If omitted, a random UUID is generated (the "
            "operator must then enroll that UUID console-side)."
        ),
    )
    enroll_p.add_argument("--engagement", default=None, help="Optional engagement tag")
    enroll_p.add_argument("--config", default=None, help="Override sensor.yaml path")
    enroll_p.add_argument(
        "--api-token",
        dest="api_token",
        default=None,
        help="Operator-provided console Bearer token for ongoing pushes",
    )
    enroll_p.add_argument(
        "--allow-internal-console",
        dest="allow_internal_console",
        action="store_true",
        default=False,
        help=(
            "Allow the console URL to resolve to a private/RFC1918 IP address. "
            "Use this only when the console is on a trusted on-prem or lab network. "
            "Cloud metadata service IPs (169.254.169.254) are ALWAYS blocked. "
            "This flag is persisted in sensor.yaml so subsequent `push` calls "
            "also allow the internal console URL without repeating the flag."
        ),
    )

    enroll_p.add_argument(
        "--allow-insecure-console",
        dest="allow_insecure_console",
        action="store_true",
        default=False,
        help=(
            "Accept an http:// console URL for a non-loopback host (for isolated "
            "lab networks). Persisted in sensor.yaml so later pushes accept it too."
        ),
    )

    push_p = sub.add_parser("push", help="Run local scan and push results to console")
    push_p.add_argument("--config", default=None, help="Override sensor.yaml path")
    push_p.add_argument(
        "--scan-config",
        dest="scan_config",
        default="config.yaml",
        help="Scan config.yaml path",
    )

    export_p = sub.add_parser(
        "export-results",
        help="Export results to .qpush file for air-gap transfer (Plan 03)",
    )
    export_p.add_argument("--config", default=None, help="Override sensor.yaml path")
    export_p.add_argument(
        "--scan-config",
        dest="scan_config",
        default="config.yaml",
        help="Scan config.yaml path",
    )
    export_p.add_argument("--output", default=".", help="Directory to write .qpush file")

    merge_p = sub.add_parser(
        "merge",
        help="Merge all sensor data and produce unified CBOM + score",
    )
    merge_p.add_argument("--db", default=None, help="Override console DB path")
    merge_p.add_argument(
        "--config",
        default=None,
        help=(
            "Console config.yaml whose intelligence.* calibration scores the "
            "merged view (default: as the console server resolves it, "
            "$QUIRK_CONFIG_PATH, else ./config.yaml when the database is "
            "this directory's default)"
        ),
    )
    merge_p.add_argument(
        "--stale-days",
        type=int,
        default=30,
        dest="stale_days",
        help="Exclude sensors silent for longer than this many days",
    )

    args = parser.parse_args(argv)
    try:
        if args.action == "enroll":
            _cmd_enroll(args)
        elif args.action == "push":
            _cmd_push(args)
        elif args.action == "export-results":
            _cmd_export_results(args)
        elif args.action == "merge":
            _cmd_merge(args)
    except KeyboardInterrupt:
        # Clean shutdown on Ctrl-C / SIGINT (SENSOR-06 Windows clean-shutdown invariant)
        print("\nInterrupted.", file=sys.stderr)
        sys.exit(130)


# ---------------------------------------------------------------------------
# Atomic YAML write (copy of token_cmd._write_token_to_config idiom)
# ---------------------------------------------------------------------------


def _write_sensor_config(config_path: str, sensor_cfg: dict) -> None:
    """Write sensor.yaml using atomic tempfile + os.replace (crash-safe).

    dir= param MUST be same directory as target so os.replace is same-filesystem.
    Parent directory must already exist (call os.makedirs(..., exist_ok=True) first).
    """
    dir_ = os.path.dirname(os.path.abspath(config_path))
    fd, tmp = tempfile.mkstemp(dir=dir_, prefix=".quirk_sensor_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            yaml.dump(sensor_cfg, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
        os.replace(tmp, config_path)  # atomic on POSIX; best-effort on Windows
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _default_sensor_yaml_path() -> str:
    """Return the default sensor.yaml path (platformdirs cross-OS config dir)."""
    return os.path.join(user_config_dir("quirk"), "sensor.yaml")


# ---------------------------------------------------------------------------
# SECH-02: console URL scheme policy
# ---------------------------------------------------------------------------


def _console_scheme_allowed(console_url: str, allow_insecure: bool) -> bool:
    """https always passes; http passes for loopback hosts or with the opt-in."""
    from urllib.parse import urlparse

    parsed = urlparse(console_url)
    scheme = (parsed.scheme or "").lower()
    if scheme == "http":
        return allow_insecure or is_loopback_host(parsed.hostname or "")
    # https and any other scheme: other schemes are rejected by validate_external_url.
    return True


# ---------------------------------------------------------------------------
# SENSOR-01: enroll
# ---------------------------------------------------------------------------


def _changed_enroll_settings(
    existing: dict,
    console_url: str,
    api_token: str,
    args: argparse.Namespace,
    allow_internal: bool,
    allow_insecure: bool,
) -> list[str]:
    """Names of supplied enroll settings that differ from a kept sensor.yaml.

    The token is compared in constant time and only its field name is ever
    returned.  Optional settings (token, engagement) count only when supplied."""
    changed: list[str] = []
    if existing.get("console_url") != console_url:
        changed.append("console_url")
    if api_token and not _hmac.compare_digest(
        str(existing.get("console_api_token") or "").encode(), api_token.encode()
    ):
        changed.append("console_api_token")
    if existing.get("segment") != args.segment:
        changed.append("segment")
    engagement = getattr(args, "engagement", None)
    if engagement is not None and existing.get("engagement") != engagement:
        changed.append("engagement")
    if bool(existing.get("allow_internal_console", False)) != allow_internal:
        changed.append("allow_internal_console")
    if bool(existing.get("allow_insecure_console", False)) != allow_insecure:
        changed.append("allow_insecure_console")
    return changed


def _cmd_enroll(args: argparse.Namespace) -> None:
    """Enroll sensor: write bound sensor.yaml + print one-time token."""
    console_url: str = args.console_url
    allow_internal: bool = bool(getattr(args, "allow_internal_console", False))

    # T-108-04: SSRF guard — validate before any network I/O.
    # allow_internal=True is permitted only when the operator explicitly opts in
    # via --allow-internal-console (on-prem / lab deployments where the console
    # is on a trusted private network).  Cloud metadata service IPs are ALWAYS
    # blocked regardless of allow_internal.
    result = validate_external_url(console_url, allow_internal=allow_internal)
    if not result.ok:
        print(
            f"ERROR: console URL blocked by SSRF allowlist — {result.reason}",
            file=sys.stderr,
        )
        if not allow_internal and result.reason == "internal_ip":
            print(
                "HINT: if the console is on a trusted private network (on-prem/lab), "
                "re-run with --allow-internal-console to permit RFC1918 console URLs.",
                file=sys.stderr,
            )
        sys.exit(1)

    allow_insecure: bool = bool(getattr(args, "allow_insecure_console", False))
    if not _console_scheme_allowed(console_url, allow_insecure):
        print(
            "ERROR: console URL must use https:// unless the host is loopback; "
            "pass --allow-insecure-console to accept http:// for this host.",
            file=sys.stderr,
        )
        sys.exit(1)
    if allow_insecure and not _console_scheme_allowed(console_url, False):
        print(
            "WARNING: --allow-insecure-console set; the console URL uses http://.",
            file=sys.stderr,
        )

    # Resolve config path
    config_path: str = args.config or _default_sensor_yaml_path()
    config_dir = os.path.dirname(os.path.abspath(config_path))

    # Ensure parent directory exists (fresh system support)
    os.makedirs(config_dir, exist_ok=True)

    # Prompt for api_token if not supplied
    api_token: str = getattr(args, "api_token", None) or ""

    # Bind sensor identity. The console provisions the authoritative sensor_id
    # (via `quirk console enroll`); the operator passes it here with --sensor-id
    # so the console recognizes pushes from this sensor. If omitted, generate a
    # random UUID (operator must then enroll that UUID console-side).
    sensor_id = getattr(args, "sensor_id", None) or str(uuid.uuid4())
    # 244-REVIEW WR-03: push refuses a non-UUID sensor_id (_UUID_RE), so an
    # enroll that wrote one would "succeed" and then fail every push.
    if not _UUID_RE.match(sensor_id):
        print("ERROR: --sensor-id must be a UUID (8-4-4-4-12 hex digits)", file=sys.stderr)
        sys.exit(1)
    if not getattr(args, "sensor_id", None):
        print(f"Generated sensor_id: {sensor_id}", file=sys.stderr)

    # STAB-01 / Pitfall 6: pre-check BEFORE generating hmac_key.
    # If sensor.yaml already exists with the same sensor_id, exit 0 without
    # regenerating credentials — prevents breaking existing pushes that rely on
    # the current hmac_key (D-02).  A malformed sensor.yaml falls through to a
    # fresh enroll.  T-115-02: fixed-string message; no exception text.
    if os.path.exists(config_path):
        try:
            _existing_cfg = safe_load_strict(Path(config_path).read_text()) or {}
            if _existing_cfg.get("sensor_id") == sensor_id:
                # 244-REVIEW WR-01: the kept file wins, so a setting the operator
                # supplied that differs from it would be silently dropped (an
                # install.ps1 -KeepConfig reinstall with a new console URL or a
                # re-minted token reported success and kept pushing to the old
                # console).  Refuse instead, naming the settings but never a token.
                _ignored = _changed_enroll_settings(
                    _existing_cfg, console_url, api_token, args, allow_internal, allow_insecure
                )
                if _ignored:
                    print(
                        f"ERROR: {config_path} is already enrolled as sensor_id {sensor_id} "
                        f"with different settings; these were NOT applied: "
                        f"{', '.join(_ignored)}. To re-enroll, remove that sensor.yaml "
                        "(or uninstall without -KeepConfig) and enroll again; that "
                        "issues a new hmac_key.",
                        file=sys.stderr,
                    )
                    sys.exit(1)
                print(
                    f"INFO: sensor already enrolled — sensor.yaml unchanged ({config_path})",
                    file=sys.stderr,
                )
                sys.exit(0)
        except DuplicateKeyError as exc:
            # SECG-02 / D-05: a repeated key must not rotate hmac_key. The
            # error text names the key path and line numbers, never a value.
            print(f"ERROR: {format_error('CONFIG-005')} ({exc})", file=sys.stderr)
            sys.exit(1)
        except Exception:
            # STAB-01: any other malformed sensor.yaml falls through to a fresh
            # enroll. Only a duplicate key refuses (handled above).
            pass

    # Persistent push credentials
    hmac_key = secrets.token_bytes(32).hex()

    # Build sensor.yaml dict — enrollment token is NEVER included.
    # allow_internal_console is persisted so subsequent `quirk sensor push`
    # calls automatically allow the internal console URL without requiring the
    # operator to pass --allow-internal-console on every invocation.
    sensor_cfg = {
        "console_url": console_url,
        "sensor_id": sensor_id,
        "segment": args.segment,
        "engagement": args.engagement,
        "sensor_version": quirk.__version__,
        "hmac_key": hmac_key,
        "console_api_token": api_token,
        "allow_internal_console": allow_internal,
        "allow_insecure_console": allow_insecure,
    }

    # Atomic write
    _write_sensor_config(config_path, sensor_cfg)

    # D-16: the sensor side mints no token. The push credential is the token
    # `quirk console enroll` prints; point the operator at it.
    print(
        "Push credential: put the token printed by `quirk console enroll` "
        "in console_api_token (or pass --api-token).",
        file=sys.stderr,
    )
    print(f"Sensor config written to: {config_path}", file=sys.stderr)

    sys.exit(0)


# ---------------------------------------------------------------------------
# Wire envelope + compression + signing helpers
# (canonical serializer — Plan 03 export-results MUST reuse these byte-for-byte)
# ---------------------------------------------------------------------------


def _endpoint_to_dict(ep) -> dict:
    """Serialize a CryptoEndpoint ORM row to a JSON-safe dict.

    Delegates to quirk.sensor_wire.encode_endpoint, which derives the pushed
    column set from the model (Phase 248 D-04a) so no hand-written key list
    can drift.  Path-like values are normalized to forward slashes except the
    verbatim columns (DNs, service_detail, *_json).
    """
    return encode_endpoint(ep)


def _hardware_device_to_dict(dev) -> dict:
    """Serialize a HardwareDevice ORM row to a JSON-safe dict.

    Reads columns explicitly (not __dict__/vars()) so no SQLAlchemy internal
    state leaks into the payload. Mirrors _endpoint_to_dict()'s shape exactly.

    Per D-158-E, `id` and `scan_id` are deliberately NOT serialized — the
    console assigns its own primary key on insert, and `scan_id` references
    the sensor's local scan run, meaningless in console-side storage.
    Per D-158-F, `sensor_id`/`segment` are also NOT serialized — HardwareDevice
    has no such columns; sensor identity already travels at the envelope's
    top level.
    """
    def _str(v) -> str | None:
        """Coerce to str; normalize any path-like value to forward slashes."""
        if v is None:
            return None
        s = str(v)
        # Replace OS-specific path separators (Windows) with forward slashes
        return s.replace("\\", "/")

    def _dt(v) -> str | None:
        """Coerce a datetime to ISO-8601 UTC string."""
        if v is None:
            return None
        if hasattr(v, "strftime"):
            return v.strftime("%Y-%m-%dT%H:%M:%SZ")
        return str(v)

    eol_date = getattr(dev, "eol_date", None)

    return {
        "host": _str(dev.host),
        "port": dev.port,
        "vendor": _str(dev.vendor),
        "model": _str(dev.model),
        "pqc_status": _str(dev.pqc_status),
        "eol_date": eol_date.isoformat() if eol_date is not None else None,
        "confidence": _str(dev.confidence),
        "fingerprint_method": _str(dev.fingerprint_method),
        "raw_banner": _str(dev.raw_banner),
        "scanned_at": _dt(dev.scanned_at),
        "remediation_tier": _str(dev.remediation_tier),
        "snmp_sysdescr": _str(getattr(dev, "snmp_sysdescr", None)),
        "snmp_sysname": _str(getattr(dev, "snmp_sysname", None)),
        "snmp_sysobjectid": _str(getattr(dev, "snmp_sysobjectid", None)),
        "snmp_vendor": _str(getattr(dev, "snmp_vendor", None)),
        "snmp_version": _str(getattr(dev, "snmp_version", None)),
        "snmp_auth_protocol": _str(getattr(dev, "snmp_auth_protocol", None)),
        "snmp_priv_protocol": _str(getattr(dev, "snmp_priv_protocol", None)),
        "bridge_evidence_json": _str(getattr(dev, "bridge_evidence_json", None)),
        "bridge_confirmed_at": _dt(getattr(dev, "bridge_confirmed_at", None)),
        "modbus_vendor": _str(getattr(dev, "modbus_vendor", None)),
        "modbus_model": _str(getattr(dev, "modbus_model", None)),
        "modbus_firmware": _str(getattr(dev, "modbus_firmware", None)),
        "modbus_probe_state": _str(getattr(dev, "modbus_probe_state", None)),
        "bacnet_vendor": _str(getattr(dev, "bacnet_vendor", None)),
        "bacnet_model": _str(getattr(dev, "bacnet_model", None)),
        "bacnet_firmware": _str(getattr(dev, "bacnet_firmware", None)),
        "bacnet_probe_state": _str(getattr(dev, "bacnet_probe_state", None)),
        "ssh_host_key_fingerprint": _str(getattr(dev, "ssh_host_key_fingerprint", None)),
        "match_confidence": _str(getattr(dev, "match_confidence", None)),
        "probe_status": _str(getattr(dev, "probe_status", None)),
        # Phase 159 HWLC-13: check-in re-probe marker — passed through as a
        # bare bool/None (not _str-coerced) since it is a true JSON boolean,
        # never a string enum like the fields above.
        "is_partial_scan": getattr(dev, "is_partial_scan", None),
        # Phase 259 HWCVE-01 (D-01/A-01): extracted OS family + version.
        # Optional keys; an older console ignores them, an older sensor omits
        # them and the console stores NULL.
        "firmware_version": _str(getattr(dev, "firmware_version", None)),
        "firmware_os_family": _str(getattr(dev, "firmware_os_family", None)),
    }


def _build_envelope(
    sensor_cfg: dict, endpoints: list, hardware_devices: list | None = None
) -> dict:
    """Build the canonical wire envelope dict.

    NOTE: received_at is NOT included — the console stamps it on ingest (Phase 109).
    NOTE: all values must be JSON-serializable primitives — no Path objects,
          no OS-specific datetime formatting, no backslash path separators.

    The `hardware_devices` key is ALWAYS present in the returned dict — a new
    sensor with zero fingerprinted devices emits `[]`, which the console reads
    as confirmed-zero (Phase 158 HWLC-15).
    """
    return {
        "payload_id": str(uuid.uuid4()),
        "pushed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        # Phase 258 A-04: 1.2.0 = findings include coverage-skip ADVISORY rows
        # (D-06). The console stores this so a 1.1.0 sensor reads "skips not
        # reported" on the merged view rather than "no skips".
        "schema_version": "1.2.0",
        "sensor_version": sensor_cfg["sensor_version"],
        "sensor_id": sensor_cfg["sensor_id"],
        "segment": sensor_cfg["segment"],
        "findings": [_endpoint_to_dict(ep) for ep in endpoints],
        "hardware_devices": [
            _hardware_device_to_dict(d) for d in (hardware_devices or [])
        ],
    }


def _encode_envelope(envelope: dict) -> tuple[bytes, bytes]:
    """Return (raw JSON bytes, zstd level-3 body) for the envelope."""
    raw = json.dumps(envelope, ensure_ascii=False).encode("utf-8")
    return raw, zstandard.ZstdCompressor(level=3).compress(raw)


def _build_compressed_payload(envelope: dict) -> bytes:
    """Serialize envelope to JSON and compress with zstd level-3."""
    return _encode_envelope(envelope)[1]


def _preflight_size_check(raw_len: int, body_len: int) -> None:
    """D-14: refuse an envelope the console would reject, before any I/O.

    Exit 6 (new; 1-5 are taken). Deliberately does NOT spool: an over-cap
    payload is rejected on every retry, so spooling it would re-send it forever.
    """
    if raw_len > WIRE_DECOMPRESS_LIMIT_BYTES:
        print(
            f"ERROR: envelope is {raw_len:,} bytes uncompressed; the console "
            f"accepts at most {WIRE_DECOMPRESS_LIMIT_BYTES:,} bytes. "
            "Nothing was pushed or spooled.",
            file=sys.stderr,
        )
        sys.exit(6)
    if body_len > WIRE_BODY_LIMIT_BYTES:
        print(
            f"ERROR: compressed envelope is {body_len:,} bytes; the console "
            f"accepts at most {WIRE_BODY_LIMIT_BYTES:,} bytes. "
            "Nothing was pushed or spooled.",
            file=sys.stderr,
        )
        sys.exit(6)


def _sign(body: bytes, key: bytes) -> str:
    """Return 'hmac-sha256=<hex>' HMAC-SHA256 signature over body."""
    return "hmac-sha256=" + _hmac.new(key, body, hashlib.sha256).hexdigest()


# ---------------------------------------------------------------------------
# SENSOR-02: push — tenacity retry + httpx hard-verified HTTPS
# ---------------------------------------------------------------------------


def _is_retryable(exc: BaseException) -> bool:
    """Return True for transient network errors and 5xx server errors.

    4xx client errors are permanent — never retry.
    ConnectError/TimeoutException are transient network failures.
    HTTPStatusError is raised by _do_push only for 5xx (server error) responses.
    """
    import httpx

    return isinstance(exc, (httpx.ConnectError, httpx.TimeoutException, httpx.HTTPStatusError))


@retry(
    stop=stop_after_attempt(5),
    wait=wait_exponential(multiplier=1, min=2, max=60),
    retry=retry_if_exception(_is_retryable),
    reraise=True,
)
def _do_push(client, url: str, headers: dict, content: bytes):
    """POST payload to console; retries on 5xx and transient connection errors.

    4xx responses are NOT retried — they indicate permanent rejection.
    verify=True and follow_redirects=False are enforced by the caller;
    there is no parameter to override them.
    """
    import httpx

    resp = client.post(url, headers=headers, content=content)
    if resp.status_code >= 500:
        resp.raise_for_status()  # raises HTTPStatusError → triggers tenacity retry
    return resp


def _run_local_scan(
    scan_config: str, output_dir: Path, allow_internal: bool = False
) -> int:
    """Invoke run_scan as subprocess. Returns proc.returncode.

    Uses list-form Popen — no shell=True, no metacharacter expansion (T-63-07 pattern).
    Never calls the run_scan main function directly — subprocess only (test-gated invariant).

    run_scan writes the scan DB to ``cfg.output.db_path`` resolved relative to the
    process CWD (it has no ``--output`` flag).  We therefore run the subprocess with
    ``cwd=output_dir`` so a relative ``output.db_path`` in the sensor scan config lands
    inside ``output_dir`` where ``_read_scan_endpoints`` (rglob ``*.db``) can find it.

    ``allow_internal`` (sourced from the sensor's persisted ``allow_internal_console``)
    forwards ``--allow-internal-targets`` so on-prem / lab sensors can scan private
    RFC1918 segment targets.  Cloud metadata IPs remain blocked by run_scan regardless.

    PKG-04 (Phase 244 D-06, D-06a): ``scan_config`` is made absolute first, because
    the scan runs with ``cwd=output_dir`` (a temp dir) and a relative path would
    otherwise resolve against that temp dir and fail to load.  In a frozen
    (PyInstaller) build ``sys.executable`` is ``quirk.exe``, whose entry script IS
    run_scan, so the module form ``-m run_scan`` is rejected with exit 2; frozen,
    the exe is invoked with the scan arguments directly.
    """
    scan_config = os.path.abspath(scan_config)
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--config", scan_config]
    else:
        cmd = [sys.executable, "-m", "run_scan", "--config", scan_config]
    if allow_internal:
        cmd.append("--allow-internal-targets")
    proc = subprocess.Popen(
        cmd, cwd=str(output_dir), stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    stdout, stderr = proc.communicate()
    if proc.returncode != 0:
        _print_scan_output_tail(stdout, stderr)
    return proc.returncode


_SCAN_OUTPUT_TAIL_LINES = 20


def _print_scan_output_tail(stdout: bytes | None, stderr: bytes | None) -> None:
    """Write the last lines of a failed scan's output to stderr.

    244-REVIEW WR-04: a failed local scan ends the push with exit 5, and under
    Task Scheduler there is no console, so the reason has to reach stderr.
    stderr is preferred (tracebacks, config errors, SSRF refusals); stdout is
    used only when stderr is empty.  Bounded so a chatty scan cannot flood it.
    """
    text = (stderr or b"").decode("utf-8", errors="replace").strip()
    label = "stderr"
    if not text:
        text = (stdout or b"").decode("utf-8", errors="replace").strip()
        label = "stdout"
    if not text:
        return
    tail = text.splitlines()[-_SCAN_OUTPUT_TAIL_LINES:]
    print(f"--- local scan {label} (last {len(tail)} lines) ---", file=sys.stderr)
    for line in tail:
        print(line, file=sys.stderr)
    print("--- end of local scan output ---", file=sys.stderr)


def _scan_db_or_exit(output_dir: Path, verb: str) -> str:
    """Return the scan DB the local scan wrote under ``output_dir``, or exit 5.

    244-REVIEW WR-02: run_scan writes to ``output.db_path`` relative to its cwd
    (``output_dir``).  An absolute ``output.db_path`` sends the DB elsewhere,
    and a DB outside the temp dir is not read on purpose: it may hold earlier
    scans, and ``_read_scan_endpoints`` reads every row.  Shipping an empty
    envelope instead is the false-healthy sensor D-06 forbids, so exit 5.
    """
    db_files = sorted(output_dir.rglob("*.db"))
    if not db_files:
        print(
            "ERROR: local scan wrote no database under its output directory "
            "(is output.db_path in the scan config absolute? it must be relative); "
            f"nothing was {verb}",
            file=sys.stderr,
        )
        sys.exit(5)
    return str(db_files[0])


def _read_scan_endpoints(db_path: str) -> list:
    """Open the scan SQLite DB produced by the local scan and return every CryptoEndpoint row.

    Phase 258 D-06 / A-04: coverage-skip ADVISORY sentinel rows (protocol
    ADVISORY, scan_error_category in COVERAGE_SKIP_ADVISORY_CATEGORIES:
    missing_extra, missing_binary and the 235.3 coverage-skip categories) are
    pushed too. STAB-04 used to drop them here, which made a sensor's skipped
    surface read as clean on the merged view. Since SCORE-15 these rows move
    neither the score nor any subscore, so pushing them changes disclosure
    only: the console lists them as coverage skips and merge_scan keeps them
    out of the merged endpoint_count. The envelope that carries them is
    schema_version 1.2.0.
    """
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from quirk.models import CryptoEndpoint

    engine = create_engine(f"sqlite:///{db_path}")
    with Session(engine) as session:
        return session.query(CryptoEndpoint).all()


def _read_scan_hardware_devices(db_path: str) -> list:
    """Open the scan SQLite DB produced by the local scan and return all HardwareDevice rows.

    Unlike _read_scan_endpoints(), no filter is applied — HardwareDevice has no
    scan_error_category advisory-sentinel column, so there is nothing to exclude.

    Any exception (e.g. a local DB predating the hardware tables) degrades to
    "zero devices" rather than crashing the push/export path.
    """
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from quirk.models import HardwareDevice

    try:
        engine = create_engine(f"sqlite:///{db_path}")
        with Session(engine) as session:
            return session.query(HardwareDevice).all()
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Spool helpers (SENSOR-03)
# ---------------------------------------------------------------------------


def _spool_dir() -> Path:
    """Return the spool directory path, creating it if needed."""
    d = Path(user_data_dir("quirk")) / "spool"
    os.makedirs(d, exist_ok=True)
    return d


def _evict_if_full(spool_dir: Path) -> None:
    """Evict oldest spool file(s) when max-file-count or max-total-bytes is exceeded.

    Emits a stderr warning per eviction so operators notice spool pressure.

    WR-01: sizes are captured in a single stat pass during the initial sort so
    a second stat() is never called after the loop starts.  unlink(missing_ok=True)
    prevents FileNotFoundError if another process removes the file between the
    glob and the unlink (the spool dir is in user_data_dir, accessible to any
    process running as the same user).
    """
    files: list = []
    for p in spool_dir.glob("*.json.zst"):
        try:
            st = p.stat()
            files.append((p, st.st_size, st.st_mtime))
        except FileNotFoundError:
            pass  # file removed by another process between glob and stat — skip it
    files.sort(key=lambda t: t[2])
    total_bytes = sum(sz for _, sz, _ in files)
    while (len(files) >= _SPOOL_MAX_FILES or total_bytes > _SPOOL_MAX_BYTES) and files:
        path, size, _ = files.pop(0)
        total_bytes -= size
        path.unlink(missing_ok=True)
        print(
            f"WARNING: spool full — evicted oldest payload: {path.name}",
            file=sys.stderr,
        )


def _spool_payload(payload_id: str, body: bytes) -> None:
    """Write compressed payload to the spool dir as {payload_id}.json.zst.

    Filename is UUID-only — no operator-controlled path components (T-108-08).
    """
    d = _spool_dir()
    os.makedirs(d, exist_ok=True)
    _evict_if_full(d)
    dest = d / f"{payload_id}.json.zst"
    dest.write_bytes(body)


def _flush_spool(client, push_url: str, headers_fn) -> None:
    """Re-push all spooled payloads FIFO (oldest-first) at the start of each push.

    Unlinks on 200 or 409 (duplicate → already accepted).
    Leaves the file in place on connection failure.

    v5.4 is single-process; no file lock is required (RESEARCH Pitfall 7).
    """
    import httpx

    d = _spool_dir()
    files = sorted(d.glob("*.json.zst"), key=lambda p: p.stat().st_mtime)
    for f in files:
        body = f.read_bytes()
        headers = headers_fn(body)
        try:
            resp = _do_push(client, push_url, headers, body)
            if resp.status_code in (200, 409):
                f.unlink(missing_ok=True)
            else:
                # 4xx/5xx permanent rejection after retries: log and leave file,
                # but do not retry forever — operator must investigate.
                import logging as _log
                _log.getLogger(__name__).warning(
                    "Spool re-push permanently rejected HTTP %d — leaving %s",
                    resp.status_code, f.name,
                )
        except (httpx.ConnectError, httpx.TimeoutException):
            # Transient network error — leave file for next push attempt
            pass
        except Exception as _exc:
            from tenacity import RetryError
            import logging as _log
            if isinstance(_exc, RetryError):
                _log.getLogger(__name__).warning(
                    "Spool re-push exhausted retries for %s: %s", f.name, _exc,
                )
            else:
                from quirk.util.safe_exc import safe_str as _safe_str
                _log.getLogger(__name__).warning(
                    "Spool re-push error for %s: %s", f.name, _safe_str(_exc),
                )


# ---------------------------------------------------------------------------
# SENSOR-02: _cmd_push
# ---------------------------------------------------------------------------


def _cmd_push(args: argparse.Namespace) -> None:
    """Run local scan, build and sign envelope, push over HTTPS; spool on failure."""
    import httpx

    config_path: str = args.config or _default_sensor_yaml_path()

    # Read sensor.yaml
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            sensor_cfg = safe_load_strict(f) or {}
    except FileNotFoundError:
        print(f"ERROR: sensor.yaml not found: {config_path}", file=sys.stderr)
        print("Run 'quirk sensor enroll' first.", file=sys.stderr)
        sys.exit(1)
    except DuplicateKeyError as exc:
        print(f"ERROR: {format_error('CONFIG-005')} ({exc})", file=sys.stderr)
        sys.exit(1)

    sensor_id: str = sensor_cfg.get("sensor_id", "")

    # AUDIT-10 / CR-02: re-validate sensor_id shape on the CLI push network path.
    # A tampered sensor.yaml with sensor_id: "../etc/evil" must not reach the wire.
    # Mirrors the guard in _cmd_export_results (~L743-745).
    if not _UUID_RE.match(sensor_id):
        print(
            "ERROR: sensor.yaml contains an invalid sensor_id (must be UUID)",
            file=sys.stderr,
        )
        sys.exit(1)

    console_url: str = sensor_cfg.get("console_url", "")
    # allow_internal_console is persisted by `quirk sensor enroll --allow-internal-console`
    # so on-prem/lab deployments that enrolled with a private console URL automatically
    # honour the same bypass on every subsequent push (no repeated flag required).
    allow_internal: bool = bool(sensor_cfg.get("allow_internal_console", False))

    # T-108-04: SSRF guard — honours allow_internal when operator opted in at enroll time
    result = validate_external_url(console_url, allow_internal=allow_internal)
    if not result.ok:
        print(
            f"ERROR: console URL blocked by SSRF allowlist — {result.reason}",
            file=sys.stderr,
        )
        sys.exit(1)

    # SECH-02: same scheme rule as enroll, applied before any header/client is built.
    if not _console_scheme_allowed(
        console_url, bool(sensor_cfg.get("allow_insecure_console", False))
    ):
        print(
            "ERROR: console URL in sensor.yaml must use https:// unless the host is "
            "loopback; re-enroll with https://, or with --allow-insecure-console "
            "for an isolated lab network.",
            file=sys.stderr,
        )
        sys.exit(1)

    push_url = console_url.rstrip("/") + "/api/sensor/push"
    hmac_key_hex: str = sensor_cfg.get("hmac_key", "")

    # CR-03: validate hmac_key before use — bytes.fromhex("") raises ValueError
    # which propagates as an unhandled traceback from _make_headers at line ~488.
    if not hmac_key_hex or len(hmac_key_hex) != 64:
        print(
            "ERROR: sensor.yaml is missing or has invalid hmac_key (must be 64-char hex)",
            file=sys.stderr,
        )
        print("Re-run 'quirk sensor enroll' to regenerate credentials.", file=sys.stderr)
        sys.exit(1)
    try:
        bytes.fromhex(hmac_key_hex)
    except ValueError:
        print("ERROR: sensor.yaml hmac_key is not valid hex", file=sys.stderr)
        sys.exit(1)

    # v5.5 per-sensor auth: console_api_token holds the per-sensor enrollment token
    # (printed once by `quirk console enroll`), NOT the shared QUIRK_API_TOKEN.
    # Place the enrollment token value here; it is sent as Authorization: Bearer.
    # Wire contract (Authorization: Bearer <token>) is unchanged (OS-agnostic).
    api_token: str = sensor_cfg.get("console_api_token", "")

    # Run local scan in a temp output dir
    output_dir = Path(tempfile.mkdtemp())
    try:
        scan_config: str = args.scan_config
        rc = _run_local_scan(scan_config, output_dir, allow_internal=allow_internal)
        if rc != 0:
            # PKG-04 (D-06): never ship an empty envelope for a failed scan.
            print(
                f"ERROR: local scan exited with code {rc}; nothing was pushed",
                file=sys.stderr,
            )
            sys.exit(5)

        # Find the scan DB file in output_dir (exit 5 if the scan left none)
        db_file = _scan_db_or_exit(output_dir, "pushed")
        endpoints = _read_scan_endpoints(db_file)
        hw_devices = _read_scan_hardware_devices(db_file)

        # Build canonical wire envelope
        envelope = _build_envelope(sensor_cfg, endpoints, hardware_devices=hw_devices)
        payload_id = envelope["payload_id"]
        raw_envelope, body = _encode_envelope(envelope)
        _preflight_size_check(len(raw_envelope), len(body))

        def _make_headers(b: bytes) -> dict:
            headers = {
                "Content-Type": "application/octet-stream",
                "X-Sensor-Signature": _sign(b, bytes.fromhex(hmac_key_hex)),
                "Authorization": f"Bearer {api_token}",
            }
            # Phase 260 SECG-03: per-sensor push value from the enrollment token.
            if api_token:
                headers[PUSH_TAG_HEADER] = push_tag(token_hash(api_token), b)
            return headers

        headers = _make_headers(body)

        # verify=True and follow_redirects=False HARDCODED — no override parameter
        with httpx.Client(verify=True, follow_redirects=False) as client:
            # Flush any spooled payloads FIFO before pushing the current one
            _flush_spool(client, push_url, _make_headers)

            try:
                resp = _do_push(client, push_url, headers, body)
                if resp.status_code in (200, 409):
                    pass  # Delivered (200) or already accepted (409)
                else:
                    # 4xx permanent error — spool for audit; exit non-zero
                    _spool_payload(payload_id, body)
                    print(
                        f"ERROR: push rejected with HTTP {resp.status_code}",
                        file=sys.stderr,
                    )
                    sys.exit(2)
            except (httpx.ConnectError, httpx.TimeoutException) as exc:
                # Terminal network failure after retries — spool for later delivery
                _spool_payload(payload_id, body)
                print(
                    f"WARNING: push failed (offline) — spooled payload {payload_id}: {exc}",
                    file=sys.stderr,
                )
                sys.exit(3)
            except Exception as exc:
                _spool_payload(payload_id, body)
                print(f"ERROR: push failed: {exc}", file=sys.stderr)
                sys.exit(4)
    finally:
        # Clean up temp output dir
        import shutil

        shutil.rmtree(output_dir, ignore_errors=True)

    sys.exit(0)


# ---------------------------------------------------------------------------
# SENSOR-04: export-results — air-gap .qpush file
# ---------------------------------------------------------------------------


def _cmd_export_results(args: argparse.Namespace) -> None:
    """Export scan results to a .qpush file for air-gap transfer (SENSOR-04).

    Reuses _build_envelope and _build_compressed_payload BYTE-FOR-BYTE so the
    compressed payload body is identical to an HTTPS push request body.
    No network I/O — no httpx, no validate_external_url call.

    .qpush file format (WR-03):
        <JSON header line>\\n<compressed payload bytes>

    The JSON header line carries the HMAC-SHA256 signature so Phase 109
    import-results can verify file integrity without out-of-band key transport:
        {"hmac-sha256": "hmac-sha256=<hex>"}\\n

    The compressed payload bytes that follow the header are byte-for-byte
    identical to the HTTPS push request body — _build_compressed_payload is
    shared by both paths (byte-identity invariant, T-108-06).

    Output file: {output}/{sensor_id}-{payload_id}.qpush
    """
    config_path: str = args.config or _default_sensor_yaml_path()

    # Read sensor.yaml
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            sensor_cfg = safe_load_strict(f) or {}
    except FileNotFoundError:
        print(f"ERROR: sensor.yaml not found: {config_path}", file=sys.stderr)
        print("Run 'quirk sensor enroll' first.", file=sys.stderr)
        sys.exit(1)
    except DuplicateKeyError as exc:
        print(f"ERROR: {format_error('CONFIG-005')} ({exc})", file=sys.stderr)
        sys.exit(1)

    sensor_id: str = sensor_cfg.get("sensor_id", "")

    # CR-02: validate sensor_id is a well-formed UUID before using it in the
    # output filename.  A tampered sensor.yaml with sensor_id: "../etc/evil"
    # would otherwise write the .qpush file to an arbitrary path outside --output.
    if not _UUID_RE.match(sensor_id):
        print(
            "ERROR: sensor.yaml contains an invalid sensor_id (must be UUID)",
            file=sys.stderr,
        )
        sys.exit(1)

    # WR-03: read hmac_key so the signature can be embedded in the .qpush file.
    # The key is validated here (same rules as _cmd_push CR-03 gate) before use.
    hmac_key_hex: str = sensor_cfg.get("hmac_key", "")
    if not hmac_key_hex or len(hmac_key_hex) != 64:
        print(
            "ERROR: sensor.yaml is missing or has invalid hmac_key (must be 64-char hex)",
            file=sys.stderr,
        )
        print("Re-run 'quirk sensor enroll' to regenerate credentials.", file=sys.stderr)
        sys.exit(1)
    try:
        hmac_key_bytes = bytes.fromhex(hmac_key_hex)
    except ValueError:
        print("ERROR: sensor.yaml hmac_key is not valid hex", file=sys.stderr)
        sys.exit(1)

    scan_config: str = args.scan_config

    # Run local scan in a temp output dir
    output_dir_path = Path(tempfile.mkdtemp())
    try:
        rc = _run_local_scan(
            scan_config,
            output_dir_path,
            allow_internal=bool(sensor_cfg.get("allow_internal_console", False)),
        )
        if rc != 0:
            # PKG-04 (D-06): never export an empty envelope for a failed scan.
            print(
                f"ERROR: local scan exited with code {rc}; nothing was exported",
                file=sys.stderr,
            )
            sys.exit(5)

        # Read scan endpoints from DB (exit 5 if the scan left none)
        db_file = _scan_db_or_exit(output_dir_path, "exported")
        endpoints = _read_scan_endpoints(db_file)
        hw_devices = _read_scan_hardware_devices(db_file)

        # Build canonical wire envelope — SAME helpers as push (byte-identity invariant)
        envelope = _build_envelope(sensor_cfg, endpoints, hardware_devices=hw_devices)
        payload_id = envelope["payload_id"]

        # Compress — SAME encoding as push (body byte-identity invariant)
        raw_envelope, body = _encode_envelope(envelope)
        _preflight_size_check(len(raw_envelope), len(body))

        # WR-03: embed HMAC signature in a JSON header line prepended to the file.
        # The header is a single newline-terminated JSON object; the compressed body
        # follows immediately after. This keeps the compressed body bytes unchanged
        # (preserving the byte-identity invariant) while adding verifiable integrity
        # for the air-gap transport path.
        signature = _sign(body, hmac_key_bytes)
        header_line = json.dumps({"hmac-sha256": signature}, ensure_ascii=True).encode("ascii") + b"\n"
        # Phase 260 SECG-03: add the per-sensor push value from the enrollment token.
        export_token = str(sensor_cfg.get("console_api_token") or "")
        if export_token:
            header_fields = json.loads(header_line)
            header_fields[PUSH_TAG_FIELD] = push_tag(token_hash(export_token), body)
            header_line = json.dumps(header_fields, ensure_ascii=True).encode("ascii") + b"\n"
        else:
            print(
                "WARNING: sensor.yaml has no console_api_token; the console accepts "
                "this file only until the sensor has sent a current-version push. "
                "Add the enrollment token as console_api_token.",
                file=sys.stderr,
            )
        qpush_content = header_line + body

        # Write to output file: {sensor_id}-{payload_id}.qpush
        output_path = Path(args.output)
        output_path.mkdir(parents=True, exist_ok=True)
        dest = output_path / f"{sensor_id}-{payload_id}.qpush"
        dest.write_bytes(qpush_content)

        print(str(dest), flush=True)
        print(
            f"Exported {len(endpoints)} finding(s) to: {dest}",
            file=sys.stderr,
        )
    finally:
        import shutil
        shutil.rmtree(output_dir_path, ignore_errors=True)

    sys.exit(0)


# ---------------------------------------------------------------------------
# MERGE-05: merge — thin wrapper over merge_scan() (D-06 auto-trigger seam)
# ---------------------------------------------------------------------------


def _cmd_merge(args: argparse.Namespace) -> None:
    """Merge all sensor data and produce a unified CBOM + score (MERGE-05).

    Thin wrapper over merge_scan() — no merge logic duplicated here.
    The standalone merge_scan() callable remains the v5.5 auto-trigger seam (D-06).
    """
    from quirk.merge.scan import merge_scan
    from quirk.dashboard.api.deps import _default_db_path
    from quirk.db import get_session, init_db

    db_path = args.db or _default_db_path()
    # Phase 258 D-04: the merged view is scored under the console's configured
    # intelligence.* read at merge time and recorded on the MergeRun. No
    # --profile flag: the calibration is a console setting the dashboard can
    # change, so a CLI-only override would break dashboard parity
    # (feedback_yaml_settings_need_dashboard_parity). 258 review-2 WR-03: the
    # config resolves exactly as the console server resolves it (and the DB
    # above as the server's _default_db_path does): --config, else
    # QUIRK_CONFIG_PATH, else ./config.yaml. With no readable config the merge
    # is scored balanced and recorded as not recorded (D-03 note).
    from quirk.intelligence.calibration import (
        db_pairs_with_cwd_config,
        load_console_calibration,
    )

    explicit_config = getattr(args, "config", None)
    cal_profile, cal_weights, cal_from_config = load_console_calibration(
        explicit_config, db_path=db_path,
    )
    if explicit_config and not cal_from_config:
        # 258 review-2 WR-04: a --config the operator named on purpose that is
        # missing, unreadable or not a console config (e.g. a sensor.yaml) must
        # not write a "not recorded" MergeRun, which A-05 would make the
        # calibration of every sensor surface. Exit before merging.
        print(
            f"ERROR: --config {explicit_config} could not be loaded as a console "
            "config.yaml (missing, unreadable, or not a console config); no "
            "merge was run.",
            file=sys.stderr,
        )
        sys.exit(2)
    if not cal_from_config and not (
        explicit_config or os.environ.get("QUIRK_CONFIG_PATH")
        or db_pairs_with_cwd_config(db_path)
    ):
        # 258 review-3 WR-02: the console server reads its DB and ./config.yaml
        # from one directory; a DB named by --db / QUIRK_DB_PATH is not paired
        # with this directory's config.yaml.
        print(
            f"WARNING: the database {db_path} was named by --db or "
            "QUIRK_DB_PATH, so ./config.yaml in this directory is not taken as "
            "its console config. Pass --config <console config.yaml> or set "
            "QUIRK_CONFIG_PATH. The merged view is scored as balanced and its "
            "calibration is recorded as not recorded.",
            file=sys.stderr,
        )
    elif not cal_from_config:
        print(
            "WARNING: no readable console config (pass --config, set "
            "QUIRK_CONFIG_PATH, or run beside the console's ./config.yaml); the "
            "merged view is scored as balanced and its calibration is recorded "
            "as not recorded.",
            file=sys.stderr,
        )
    # 258 review-3 IN-01: the database is created or migrated only after a bad
    # --config has been refused, so "no merge was run" leaves no DB behind.
    init_db(db_path)
    output_dir = os.path.dirname(os.path.abspath(db_path))
    # Phase 266 D-15: findings derived with the console's designated TLS
    # ports, from the same config path the calibration was read from.
    from quirk.util.server_config import console_tls_designated_ports

    designated = console_tls_designated_ports(explicit_config, db_path=db_path)
    with get_session(db_path) as db:
        result = merge_scan(
            db,
            stale_days=args.stale_days,
            profile=cal_profile,
            weights=cal_weights,
            output_dir=output_dir,
            calibration_recorded=cal_from_config,
            tls_designated_ports=designated,
        )

    print(f"Merged scan_id: {result['scan_id']}")
    print(f"Score: {result['score']} ({result['rating']})")
    if result.get("cbom_json_path"):
        print(f"CBOM (JSON): {result['cbom_json_path']}")
    if result.get("cbom_xml_path"):
        print(f"CBOM (XML):  {result['cbom_xml_path']}")
    if result.get("coverage_warning"):
        w = result["coverage_warning"]
        print(f"WARNING: {w['reason']}")
        for sid in w["missing_sensors"]:
            print(f"  - {sid}")
    sys.exit(0)
