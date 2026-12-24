"""quirk.cli.export_cmd — `quirk export` CLI entrypoint (Phase 103 SIEM-01).

Entry point for exporting scan findings to external destinations. Currently
supports:
  --siem    Push one CEF:0 syslog event per finding to the configured SIEM
            target (host/port/protocol from QUIRK_CONFIG_PATH [siem] block).

Usage:
  quirk export --siem [--input PATH] [--output-dir DIR]

Exit codes:
  0  Every finding delivered (including an empty findings list). A failure to
     write the SIEM audit log is a WARNING, not an error.
  1  Usage error — no destination flag supplied.
  2  Total failure — no findings sent (bad config, missing file, a failure
     before or during the send, or all transport errors).
  3  Partial failure — at least one finding sent, but not all (e.g. one
     transient delivery error).  Automation can distinguish 99/100 from 0/100.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from quirk.siem.config import load_siem_config
from quirk.util.safe_exc import safe_str


class _NullSession:
    """Audit session stand-in used when the SIEM audit DB is unavailable (D-14).

    ``export_findings`` only calls ``add`` and ``commit``; both are no-ops here,
    so events are sent and no audit row is written.
    """

    def add(self, _row) -> None:
        return None

    def commit(self) -> None:
        return None


# ---------------------------------------------------------------------------
# Findings file discovery
# ---------------------------------------------------------------------------


def _find_latest_findings(output_dir: str) -> str | None:
    """Return the path to the newest findings-*.json in *output_dir*, or None."""
    candidates = list(Path(output_dir).glob("findings-*.json"))
    if not candidates:
        return None
    return str(max(candidates, key=lambda p: p.stat().st_mtime))


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def run_export(argv: list[str]) -> None:
    """quirk export entry point. argv is sys.argv[2:] (after the subcommand name).

    Exit codes:
      0 — every finding delivered (none to send counts as delivered)
      1 — usage error (no destination flag)
      2 — total failure (missing file, bad config, or zero findings sent)
      3 — partial failure (some findings sent, some failed)
    """
    parser = argparse.ArgumentParser(
        prog="quirk export",
        description=(
            "Export scan findings to an external destination. "
            "Requires at least one destination flag (e.g. --siem)."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "EXAMPLES:\n"
            "  quirk export --siem\n"
            "      Push findings from the latest output/findings-*.json to the\n"
            "      SIEM target configured in QUIRK_CONFIG_PATH.\n\n"
            "  quirk export --siem --input /path/to/findings-20260524-120000.json\n"
            "      Push a specific findings file.\n\n"
            "  quirk export --siem --output-dir /data/quirk/output\n"
            "      Search for findings-*.json in a custom output directory.\n"
        ),
    )
    parser.add_argument(
        "--siem",
        action="store_true",
        help="Export findings to SIEM via syslog/CEF (requires [siem] block in QUIRK_CONFIG_PATH)",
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

    args = parser.parse_args(argv)

    # At least one destination flag must be supplied.
    if not args.siem:
        parser.print_help()
        sys.exit(1)

    # --- Resolve the findings file path ---
    if args.input:
        findings_path = args.input
    else:
        findings_path = _find_latest_findings(args.output_dir)

    if not findings_path or not Path(findings_path).exists():
        print(
            f"ERROR: no findings file found. "
            f"Run a scan first, or pass --input <path>.",
            file=sys.stderr,
        )
        sys.exit(2)

    # --- Load findings ---
    try:
        with open(findings_path, encoding="utf-8") as f:
            findings = json.load(f)
    except Exception as exc:
        print(f"ERROR: could not read findings file '{findings_path}': {safe_str(exc)}", file=sys.stderr)
        sys.exit(2)

    if not isinstance(findings, list):
        print(f"ERROR: findings file does not contain a list — got {type(findings).__name__}", file=sys.stderr)
        sys.exit(2)

    # --- SIEM export path ---
    if args.siem:
        cfg = load_siem_config()
        if cfg is None:
            print(
                "ERROR: SIEM config not found. "
                "Set QUIRK_CONFIG_PATH to a YAML file containing a [siem] block.",
                file=sys.stderr,
            )
            sys.exit(2)

        # PKG-07: resolve before the broad except so a multi-DB error exits 2
        # with the resolver's message, not "SIEM export failed".
        from quirk.cli._db_path import resolve_cli_db_path

        db_path = resolve_cli_db_path(None)

        # Acquire a DB session for audit row writes
        from quirk.db import get_session, init_db

        # D-14: the audit log is best effort. A fresh install has no tables;
        # try to create them, but never let that stop events being sent.
        audit_ok = True
        try:
            init_db(db_path)
        except Exception as exc:
            audit_ok = False
            print(
                f"WARNING: SIEM audit log unavailable ({type(exc).__name__}); "
                "events are still sent",
                file=sys.stderr,
            )

        count = None
        try:
            # Import dispatcher here (deferred — avoids circular imports)
            from quirk.siem.dispatcher import export_findings

            # Use scan_id derived from the findings filename
            import os as _os
            scan_id = _os.path.basename(findings_path)

            if audit_ok:
                with get_session(db_path) as db:
                    count = export_findings(findings, cfg, db, scan_id=scan_id)
            else:
                # CR-01 (270 review): get_session on the same unusable path
                # raises before anything is sent, so send without an audit row.
                count = export_findings(findings, cfg, _NullSession(), scan_id=scan_id)
        except SystemExit:
            raise
        except Exception as exc:
            if count is None:
                print(f"ERROR: SIEM export failed: {safe_str(exc)}", file=sys.stderr)
                sys.exit(2)
            # export_findings returned: the events were sent and only the
            # audit commit on session exit failed. Exit code stays delivery-based.
            print(
                f"WARNING: SIEM audit log could not be saved ({type(exc).__name__}); "
                f"{count} of {len(findings)} event(s) were sent",
                file=sys.stderr,
            )

        print(f"SIEM export complete: {count}/{len(findings)} findings sent.")
        if count == len(findings):
            return
        if count == 0:
            sys.exit(2)    # total failure — no findings sent
        sys.exit(3)        # partial failure — some findings not sent
