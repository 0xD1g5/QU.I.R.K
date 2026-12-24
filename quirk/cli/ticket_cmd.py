"""quirk.cli.ticket_cmd — `quirk ticket` CLI entrypoint (Phase 104 TICKET-01, 105 TICKET-02).

Entry point for creating tickets from scan findings.

Usage:
  quirk ticket create [--input PATH] [--output-dir DIR] [--backend {jira,servicenow}]

Exit codes:
  0  Every dispatch succeeded (including an empty findings list).
  2  Every dispatch failed, or an error happened before dispatch (bad config,
     missing file, missing extra, backend or audit-database init failure) or
     audit persistence failed.
  3  Partial failure — at least one dispatch succeeded and at least one failed.
     Per-finding errors are in the integration_deliveries table.
  (Exit 1 is unused.)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from quirk.ticketing.config import load_ticketing_config
from quirk.util.optional_extra import is_extra_available
from quirk.util.safe_exc import safe_str


# ---------------------------------------------------------------------------
# Findings file discovery
# ---------------------------------------------------------------------------


def _one_line(exc: BaseException) -> str:
    """Return safe_str(exc) with all whitespace collapsed to single spaces."""
    return " ".join(safe_str(exc).split())


def _find_latest_findings(output_dir: str) -> str | None:
    """Return the path to the newest findings-*.json in *output_dir*, or None."""
    candidates = list(Path(output_dir).glob("findings-*.json"))
    if not candidates:
        return None
    return str(max(candidates, key=lambda p: p.stat().st_mtime))


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def run_ticket(argv: list[str]) -> None:
    """quirk ticket entry point. argv is sys.argv[2:] (after the subcommand name).

    Exit codes:
      0 — every dispatch returned "ok" (including an empty findings list)
      2 — every dispatch failed, or an error before dispatch / audit persistence failure
      3 — partial failure (at least one ok and at least one failed)
    """
    parser = argparse.ArgumentParser(
        prog="quirk ticket",
        description=(
            "Create tickets from scan findings. "
            "Requires [tickets] extra and a [ticketing] block in QUIRK_CONFIG_PATH."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "EXAMPLES:\n"
            "  quirk ticket create\n"
            "      Create tickets from the latest output/findings-*.json.\n\n"
            "  quirk ticket create --input /path/to/findings-20260524-120000.json\n"
            "      Create tickets from a specific findings file.\n\n"
            "  quirk ticket create --output-dir /data/quirk/output\n"
            "      Search for findings-*.json in a custom output directory.\n\n"
            "  quirk ticket create --backend servicenow\n"
            "      Create tickets in ServiceNow instead of Jira.\n"
        ),
    )
    parser.add_argument(
        "action",
        choices=["create"],
        help="Action to perform (currently only 'create' is supported)",
    )
    parser.add_argument(
        "--input",
        default=None,
        metavar="PATH",
        help="Path to a specific findings-*.json file (default: latest in --output-dir)",
    )
    parser.add_argument(
        "--output-dir",
        default="output",
        metavar="DIR",
        help="Directory to search for the latest findings-*.json (default: output)",
    )
    parser.add_argument(
        "--backend",
        choices=["jira", "servicenow"],
        default="jira",
        help="Ticketing backend to use (default: jira)",
    )

    args = parser.parse_args(argv)

    # ISEC-04: advisory + graceful skip if [tickets] not installed
    if not is_extra_available("tickets"):
        print(
            "ERROR: Ticketing skipped — run `pip install 'quirk-scanner[tickets]'` to enable.",
            file=sys.stderr,
        )
        sys.exit(2)

    # --- Resolve the findings file path ---
    if args.input:
        findings_path = args.input
    else:
        findings_path = _find_latest_findings(args.output_dir)

    if not findings_path or not Path(findings_path).exists():
        print(
            "ERROR: no findings file found. Run a scan first, or pass --input <path>.",
            file=sys.stderr,
        )
        sys.exit(2)

    # --- Load findings ---
    try:
        with open(findings_path, encoding="utf-8") as f:
            findings = json.load(f)
    except Exception as exc:
        print(f"ERROR: could not read findings file: {safe_str(exc)}", file=sys.stderr)
        sys.exit(2)

    if not isinstance(findings, list):
        print(
            f"ERROR: findings file does not contain a list — got {type(findings).__name__}",
            file=sys.stderr,
        )
        sys.exit(2)

    # --- Load ticketing config ---
    cfg = load_ticketing_config()
    if cfg is None:
        print(
            "ERROR: ticketing config not found. Set QUIRK_CONFIG_PATH.",
            file=sys.stderr,
        )
        sys.exit(2)

    # --- Construct the backend channel (separate from dispatch — WR-02) ---
    # Channel construction is isolated so that ValueError (SSRF), ImportError, or other
    # init errors produce a clearly-labelled message, not "audit-row persistence failed".
    from quirk.cli._db_path import resolve_cli_db_path  # noqa: PLC0415

    db_path = resolve_cli_db_path(None)  # PKG-07
    # Imported once here so no later branch makes these names function-local.
    from quirk.db import get_session, init_db  # noqa: PLC0415

    scan_id = Path(findings_path).stem[:64]  # drop .json, cap at String(64) (WR-03)

    # 270 review IN-02: check the backend block exists before touching the DB,
    # so a run that is about to exit 2 does not create or migrate it.
    if args.backend == "servicenow" and cfg.servicenow is None:
        print(
            "ERROR: [ticketing.servicenow] block not configured. "
            "Add a servicenow sub-block to QUIRK_CONFIG_PATH.",
            file=sys.stderr,
        )
        sys.exit(2)
    if args.backend != "servicenow" and cfg.jira is None:
        print(
            "ERROR: [ticketing.jira] block not configured. "
            "Add a jira sub-block to QUIRK_CONFIG_PATH.",
            file=sys.stderr,
        )
        sys.exit(2)

    # D-13: a fresh install has no tables; create them so failed rows persist.
    # Runs before backend construction and dispatch, so no ticket is created
    # when the audit DB cannot be initialised.
    try:
        init_db(db_path)
    except Exception as exc:
        print(
            f"ERROR: ticket audit database could not be initialised: {_one_line(exc)}",
            file=sys.stderr,
        )
        sys.exit(2)

    if args.backend == "servicenow":
        try:
            from quirk.ticketing.servicenow import ServiceNowChannel  # noqa: PLC0415
            channel = ServiceNowChannel(cfg.servicenow)
        except Exception as exc:
            print(
                f"ERROR: ticketing backend init failed: {_one_line(exc)}",
                file=sys.stderr,
            )
            sys.exit(2)
    else:  # default: jira
        try:
            from quirk.ticketing.jira import JiraChannel  # noqa: PLC0415
            channel = JiraChannel(cfg.jira)
        except Exception as exc:
            print(
                f"ERROR: ticketing backend init failed: {_one_line(exc)}",
                file=sys.stderr,
            )
            sys.exit(2)

    # --- Dispatch findings through the constructed channel ---
    ok = failed = 0
    try:
        with get_session(db_path) as db:
            for finding in findings:
                status = channel.dispatch_finding(finding, db, scan_id=scan_id)
                if status == "ok":
                    ok += 1
                else:
                    failed += 1

        print(
            f"Ticket run complete: {len(findings)} finding(s): "
            f"{ok} ok, {failed} failed."
        )
    except SystemExit:
        raise
    except Exception as exc:
        # Catches DB-level failures after channel construction (opening the
        # session, or its exit commit). dispatch_finding never raises.
        err_msg = safe_str(exc)
        attempted = ok + failed
        if attempted == 0:
            # Nothing was dispatched, so no ticket and no audit row exists.
            print(
                f"ERROR: audit-row persistence failed, no audit records were saved: {err_msg}",
                file=sys.stderr,
            )
        else:
            # 270 review WR-02: each row is committed as it is written, so
            # earlier rows (and the tickets they record) may well exist.
            print(
                f"ERROR: audit-row persistence failed after {attempted} dispatch(es) "
                f"({ok} ok, {failed} failed); tickets may have been created and some "
                f"audit rows may not have been saved: {err_msg}",
                file=sys.stderr,
            )
        sys.exit(2)

    if failed:
        print(
            f"WARNING: {failed} ticket dispatch(es) failed; see the "
            f"integration_deliveries table in {db_path} for each error.",
            file=sys.stderr,
        )
        sys.exit(2 if ok == 0 else 3)
