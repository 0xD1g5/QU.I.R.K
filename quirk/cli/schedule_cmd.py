"""quirk schedule — Phase 63 SCHED-01: CLI CRUD for scheduled scans."""
from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import datetime, timezone
from typing import Any

from rich.console import Console
from rich.table import Table
from sqlalchemy.exc import IntegrityError
from croniter import croniter

from quirk.cli._db_path import resolve_cli_db_path
from quirk.db import get_session, init_db
from quirk.errors import format_error
from quirk.models import ScheduledScan

# Phase 162 HWLC-20 / D-02: stored in ScheduledScan.target for check-in
# schedules, which have no target of their own.
CHECK_IN_TARGET_SENTINEL = "(known fleet)"
from quirk.otics_cadence import floor_advisory
from quirk.util.yaml_strict import DuplicateKeyError, safe_load_strict

# T-63-02: validate name to prevent path traversal (no path separators, bounded length)
_NAME_RE = re.compile(r"^[A-Za-z0-9_\-\.]{1,255}$")


def _duplicate_key_message(exc: DuplicateKeyError) -> str:
    """One coded line: key path and line numbers only, never a value."""
    return (
        f"{format_error('CONFIG-005')} "
        f"(key={exc.path!r}, lines {exc.first_line} and {exc.second_line})"
    )


def _config_has_authenticated_mode(config_path: str | None) -> bool:
    """Return True if the config at config_path has connectors.enable_authenticated_mode set truthy.

    Uses yaml.safe_load only — does NOT import load_config to avoid pulling in scanner deps.

    Phase 97 / D-05 (WR-06): parse-based, fail-closed contract.
      - config_path is None → False (nothing to parse).
      - config_path names a non-existent path → False (nothing to parse).
      - config_path names an existing file → attempt yaml.safe_load regardless of
        file extension (the former .yml/.yaml extension gate is removed, D-05).
        • Parses to a dict with connectors.enable_authenticated_mode truthy → True (reject).
        • Parses to a dict without the auth flag → False (allow).
        • File exists but cannot be definitively classified as non-authenticated
          (parse raises, result is not a dict, or structure is ambiguous) → True (fail
          closed, D-11). This is intentionally stricter than the prior fail-open False.
    """
    if config_path is None:
        return False
    # D-05: existence check — non-existent path is not authenticated; nothing to parse.
    if not os.path.exists(config_path):
        return False
    # D-05 carve-out: `--config` is overloaded — `_resolve_db_path` also accepts a
    # raw SQLite .db path. A binary SQLite database is categorically NOT an
    # authenticated-mode YAML config, so it must not trip the fail-closed branch
    # below (feeding the binary to yaml.safe_load otherwise raises → false reject).
    # Detect the 16-byte SQLite header magic ("SQLite format 3\x00") and allow.
    try:
        with open(config_path, "rb") as bfh:
            if bfh.read(16) == b"SQLite format 3\x00":
                return False
    except OSError:
        # If we cannot even read the file header, fall through to the YAML
        # attempt, whose except-clause fails closed per D-11.
        pass
    # D-05: attempt YAML parse for any existing file regardless of extension.
    try:
        with open(config_path, encoding="utf-8") as fh:
            data: Any = safe_load_strict(fh)
        if not isinstance(data, dict):
            # Non-dict result (list, scalar, None) — cannot be classified as
            # non-authenticated; fail closed per D-11.
            return True
        connectors = data.get("connectors")
        if not isinstance(connectors, dict):
            return False
        return bool(connectors.get("enable_authenticated_mode", False))
    except DuplicateKeyError:
        # 249 D-10: a duplicate key is a CONFIG-005 refusal naming the key, not a
        # fail-closed SCHED-AUTH-001 that hides it. Callers exit non-zero coded.
        raise
    except Exception:
        # D-11: fail closed — an unreadable or unparseable existing config file
        # cannot be ruled out as authenticated; reject to protect the invariant.
        return True


def _resolve_db_path(config_arg: str | None) -> str:
    """Resolve DB path: --config arg > deps._default_db_path().

    The default is QUIRK_DB_PATH, else the single existing legacy DB, else the
    canonical ./quirk-output/quirk.db; several DBs exit 2 (PKG-07).
    For Phase 63 CLI use, --config accepts a raw .db path or :memory: directly.
    Note (Phase 97 / D-05): the same --config value is also inspected by
    `_config_has_authenticated_mode`, which now attempts a YAML parse of any
    existing file to enforce the D-11 authenticated-mode reject. A real SQLite
    .db path is detected by header magic there and exempted, so passing the DB
    path here remains valid; this resolver itself does no YAML parsing.
    """
    return resolve_cli_db_path(config_arg)


def _cmd_add(args: argparse.Namespace, console: Console) -> None:
    """Handle `quirk schedule add` — validate and insert a new ScheduledScan row."""
    # T-63-02: validate name against allowlist regex before any DB write
    if not _NAME_RE.match(args.name):
        console.print(f"[red]{format_error('SCHED-001')}[/red]")
        sys.exit(2)

    # T-63-01: validate cron expression using croniter before any DB write
    if not croniter.is_valid(args.cron):
        console.print(f"[red]{format_error('SCHED-002')}[/red]")
        sys.exit(2)

    # T-93-09: reject authenticated-mode configs — credentials are ephemeral (D-11)
    try:
        _authenticated = _config_has_authenticated_mode(args.config)
    except DuplicateKeyError as exc:
        console.print(f"[red]{_duplicate_key_message(exc)}[/red]", highlight=False)
        sys.exit(1)
    if _authenticated:
        console.print(f"[red]{format_error('SCHED-AUTH-001')}[/red]")
        sys.exit(2)

    db_path = _resolve_db_path(args.config)

    # Phase 162 HWLC-20 / D-02: a check-in ignores `target` entirely — it
    # re-probes whatever latest_successful_hardware_devices() returns. The column
    # is NOT NULL, so rather than relax the constraint (and every read path that
    # assumes a target is present) we store a self-describing sentinel that reads
    # correctly in both `quirk schedule list` and the dashboard Target column.
    check_in = bool(getattr(args, "check_in", False))
    if check_in:
        target = args.target or CHECK_IN_TARGET_SENTINEL
    else:
        if not args.target:
            console.print(
                "[red]--target is required unless --check-in is given[/red]"
            )
            sys.exit(2)
        target = args.target

        # 225.1 / D-08: check against the SERVER config (QUIRK_CONFIG_PATH /
        # ./config.yaml), never --config, which is a DB path here.
        from quirk.util.server_config import load_server_security
        from quirk.util.target_trust import is_target_trusted, refusal_message

        # Phase 250 D-13: admin-aware. Only an EXISTING scheduler DB is opened
        # (a short-lived session); a missing one cannot hold admin rows and is
        # never created just to refuse a target.
        if db_path != ":memory:" and os.path.isfile(db_path):
            init_db(db_path)
            with get_session(db_path) as _sec_db:
                sec = load_server_security(db=_sec_db)
        else:
            sec = load_server_security()
        if sec.error:
            console.print(f"[red]{format_error('DASHBOARD-014')}[/red]")
            sys.exit(2)
        if sec.trusted_targets:
            result = is_target_trusted(target, sec.trusted_targets)
            if not result.ok:
                console.print(f"[red]{refusal_message(result)}[/red]")
                sys.exit(2)

    # Ensure tables exist (idempotent)
    init_db(db_path)

    row = ScheduledScan(
        name=args.name,
        cron_expr=args.cron,
        target=target,
        profile=args.profile,
        check_in=check_in,
        enabled=True,
        created_at=datetime.now(timezone.utc),
    )

    try:
        with get_session(db_path) as db:
            db.add(row)
            # commit() is called by the context manager on clean exit
    except IntegrityError:
        # T-63-03: fixed message — never stringify the exception (LEAK-02 pattern)
        console.print(f"[red]{format_error('SCHED-003')}[/red]")
        sys.exit(2)

    console.print(f"[green]Schedule '{args.name}' added.[/]")

    # D-26: write-time WARNS via a console advisory — never sys.exit(2). Dispatch-time
    # (scheduler_cmd.py::_materialize_scan_config) is the sole hard gate.
    advisory = floor_advisory(args.cron)
    if advisory is not None:
        console.print(f"[yellow]{advisory}[/yellow]")


def _cmd_list(args: argparse.Namespace, console: Console) -> None:
    """Handle `quirk schedule list` — print all ScheduledScan rows as a Rich table."""
    db_path = _resolve_db_path(args.config)
    init_db(db_path)

    with get_session(db_path) as db:
        rows = db.query(ScheduledScan).order_by(ScheduledScan.id).all()

    table = Table(title="Scheduled Scans", show_header=True, header_style="bold")
    table.add_column("Name", style="bold")
    table.add_column("Target")
    table.add_column("Profile")
    table.add_column("Cron")
    table.add_column("Enabled")
    table.add_column("Last Run")
    table.add_column("Created")

    for r in rows:
        last_run = r.last_run_at.isoformat() if r.last_run_at else "—"
        created = r.created_at.isoformat() if r.created_at else "—"
        enabled_str = "[green]yes[/]" if r.enabled else "[red]no[/]"
        table.add_row(
            r.name,
            r.target,
            # SCHED-02: show what will actually run. This displayed "balanced",
            # which is a --score-profile value and not a valid --profile at all;
            # the dispatcher now falls back to run_scan's own "standard" default.
            r.profile or "standard",
            r.cron_expr,
            enabled_str,
            last_run,
            created,
        )

    console.print(table)


def _cmd_enable_disable(args: argparse.Namespace, console: Console, *, enable: bool) -> None:
    """Handle `quirk schedule enable/disable <name>`."""
    db_path = _resolve_db_path(args.config)
    init_db(db_path)

    with get_session(db_path) as db:
        row = db.query(ScheduledScan).filter_by(name=args.name).first()
        if row is None:
            console.print(f"[red]{format_error('SCHED-004')}[/red]")
            sys.exit(2)
        row.enabled = enable
        # commit() called automatically by context manager

    action = "enabled" if enable else "disabled"
    console.print(f"[green]Schedule '{args.name}' {action}.[/]")


def _cmd_remove(args: argparse.Namespace, console: Console) -> None:
    """Handle `quirk schedule remove <name>`."""
    db_path = _resolve_db_path(args.config)
    init_db(db_path)

    with get_session(db_path) as db:
        row = db.query(ScheduledScan).filter_by(name=args.name).first()
        if row is None:
            console.print(f"[red]{format_error('SCHED-004')}[/red]")
            sys.exit(2)
        db.delete(row)
        # commit() called automatically by context manager

    console.print(f"[green]Schedule '{args.name}' removed.[/]")


def run_schedule(argv: list[str]) -> None:
    """Main entrypoint for `quirk schedule` subcommands.

    argv = sys.argv[2:] — does NOT include 'quirk' or 'schedule'.
    """
    console = Console()

    parser = argparse.ArgumentParser(
        prog="quirk schedule",
        description="Manage scheduled scans (Phase 63 SCHED-01)",
    )
    subparsers = parser.add_subparsers(dest="action", required=True)

    # --- add ---
    add_parser = subparsers.add_parser("add", help="Add a new scheduled scan")
    add_parser.add_argument("--name", required=True, help="Unique schedule name")
    add_parser.add_argument("--cron", required=True, help="Cron expression (5-field)")
    add_parser.add_argument(
        "--target", default=None,
        help="Scan target (host/IP/range). Required unless --check-in is given.",
    )
    add_parser.add_argument("--profile", default=None, help="Scan profile (default: standard)")
    # Phase 162 HWLC-20: a check-in re-probes the already-known hardware fleet
    # resolved from the database, so it takes no target and no profile.
    add_parser.add_argument(
        "--check-in", action="store_true", dest="check_in",
        help="Schedule a lightweight check-in re-probe of known hardware "
             "instead of a scored profile scan (no --target needed).",
    )
    add_parser.add_argument("--config", default=None, help="Database path or :memory: (default: QUIRK_DB_PATH, else ./quirk-output/quirk.db)")

    # --- list ---
    list_parser = subparsers.add_parser("list", help="List all scheduled scans")
    list_parser.add_argument("--config", default=None, help="Database path or :memory: (default: QUIRK_DB_PATH, else ./quirk-output/quirk.db)")

    # --- enable ---
    enable_parser = subparsers.add_parser("enable", help="Enable a scheduled scan")
    enable_parser.add_argument("name", help="Schedule name")
    enable_parser.add_argument("--config", default=None, help="Database path or :memory: (default: QUIRK_DB_PATH, else ./quirk-output/quirk.db)")

    # --- disable ---
    disable_parser = subparsers.add_parser("disable", help="Disable a scheduled scan")
    disable_parser.add_argument("name", help="Schedule name")
    disable_parser.add_argument("--config", default=None, help="Database path or :memory: (default: QUIRK_DB_PATH, else ./quirk-output/quirk.db)")

    # --- remove ---
    remove_parser = subparsers.add_parser("remove", help="Remove a scheduled scan")
    remove_parser.add_argument("name", help="Schedule name")
    remove_parser.add_argument("--config", default=None, help="Database path or :memory: (default: QUIRK_DB_PATH, else ./quirk-output/quirk.db)")

    args = parser.parse_args(argv)

    if args.action == "add":
        _cmd_add(args, console)
    elif args.action == "list":
        _cmd_list(args, console)
    elif args.action == "enable":
        _cmd_enable_disable(args, console, enable=True)
    elif args.action == "disable":
        _cmd_enable_disable(args, console, enable=False)
    elif args.action == "remove":
        _cmd_remove(args, console)
