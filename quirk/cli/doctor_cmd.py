"""quirk doctor — Phase 52 DOCS-05: pre-engagement health check for operators.

Exit semantics (per Phase 52 D-14, amended by Phase 235 D-24):
    Non-informational checks -> set failed=True on failure -> sys.exit(1)
    Informational checks     -> display [!] only -> never set failed
Phase 235 D-24: the optional scanner binaries (nmap, syft, semgrep) and a
not-yet-created database are informational. Exit 1 is reserved for a bad
Python, stale compliance data, a malformed config, or an unreadable database.

Phase 75 D-01..D-03 (APCL-01 / WR-01, WR-02, WR-03):
  - ``_check_dashboard`` and ``_check_network`` return a typed status dict
    ``{"ok": bool, "detail": str, "remediation": str}`` populated by real
    probes (HTTP HEAD against the dashboard, DNS lookup for network).
  - ``_check_db`` honors ``QUIRK_DB_PATH`` env var first; falls back to
    ``_default_db_path()`` only when env is unset.
  - ``_default_db_path()`` (in ``quirk/dashboard/api/deps.py``) is the
    single canonical resolver; it raises ``ValueError`` when multiple
    legacy DBs are present.

Per Phase 75 D-18, ``quirk doctor`` exit-code semantics were unchanged until
Phase 235 D-24 (see above).
"""
from __future__ import annotations

import datetime
import logging
import os
import shutil
import socket
import sqlite3
import sys
import threading
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from rich.console import Console
from rich.errors import MarkupError
from rich.markup import escape
from rich.table import Table
from rich.text import Text

from quirk.errors import format_error
from quirk.util.safe_exc import safe_str
from quirk.util.scanner_binaries import SCANNER_BINARIES

# Supported interpreter range, mirrored by pyproject ``requires-python =
# ">=3.10,<3.15"`` (parity-tested; Phase 235.1 D-01/D-03).
_PYTHON_MIN = (3, 10)
_PYTHON_MAX_EXCLUSIVE = (3, 15)

# One source for the INSTALL codes: SCANNER_BINARIES (syft/semgrep) plus nmap,
# which is not a gated scan phase and so is deliberately absent from that table.
_BINARY_TO_CODE = {
    "nmap": "INSTALL-006",
    **{name: sb.error_code for name, sb in SCANNER_BINARIES.items()},
}
_CONFIG_DEFAULT_PATH = "./config.yaml"
_DASHBOARD_PORT = 8512
_DASHBOARD_URL = f"http://127.0.0.1:{_DASHBOARD_PORT}/"
_NETWORK_PROBE_HOST = "example.com"

logger = logging.getLogger(__name__)


def _check_python_version() -> Tuple[bool, str]:
    ok = _PYTHON_MIN <= tuple(sys.version_info[:2]) < _PYTHON_MAX_EXCLUSIVE
    if ok:
        return True, f"[green][✓][/green] Python {sys.version_info.major}.{sys.version_info.minor}"
    return False, f"[red][✗] {format_error('INSTALL-005')}[/red]"


def _load_connectors(config_path: str = _CONFIG_DEFAULT_PATH) -> Dict[str, Any]:
    """Return the ``connectors`` mapping of ``config_path``, or ``{}``.

    Any missing/unreadable/malformed file yields ``{}``; ``_check_config``
    still reports parse errors on its own row.
    """
    try:
        from quirk.util.yaml_strict import safe_load_strict

        with open(config_path, "r", encoding="utf-8") as fh:
            data = safe_load_strict(fh)
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    connectors = data.get("connectors")
    return connectors if isinstance(connectors, dict) else {}


def _check_binary(name: str, connectors: Optional[Dict[str, Any]] = None) -> Tuple[bool, str]:
    path = shutil.which(name)
    if path:
        return True, f"[green][✓][/green] {escape(path)}"
    code = _BINARY_TO_CODE.get(name, "INSTALL-006")
    sb = SCANNER_BINARIES.get(name)
    if sb is not None and connectors:
        targets = connectors.get(sb.targets_attr)
        if connectors.get(sb.enable_attr) and isinstance(targets, list) and targets:
            # Phase 235.1 D-08: a configured scan WILL be skipped. Still exit 0
            # (warning level, Phase 235 D-24) but say so plainly.
            return True, (
                f"[yellow][!] {name} configured but missing — {sb.domain_label} "
                f"will read Not assessed ({format_error(code)})[/yellow]"
            )
    # Phase 235 D-24: optional scanner binaries are informational, never a failure.
    return True, f"[yellow][!] {format_error(code)} (informational)[/yellow]"


def _check_compliance_freshness() -> Tuple[bool, str]:
    try:
        from quirk.compliance import COMPLIANCE_MAP, STALENESS_THRESHOLD_DAYS
    except Exception as exc:  # pragma: no cover - import guard
        return False, f"[red][✗] cannot import quirk.compliance: {escape(str(exc))}[/red]"
    today = datetime.date.today()
    stale: list[str] = []
    for title, entries in COMPLIANCE_MAP.items():
        for entry in entries:
            try:
                lv = datetime.date.fromisoformat(entry["last_verified"])
            except (KeyError, ValueError):
                stale.append(f"{title}/{entry.get('framework', '?')}")
                continue
            if (today - lv).days > STALENESS_THRESHOLD_DAYS:
                stale.append(f"{title}/{entry.get('framework', '?')}")
    if stale:
        return False, f"[red][✗] {format_error('INSTALL-009')}[/red]"
    return True, "[green][✓][/green] all frameworks within freshness window"


def _check_qramm_present() -> Tuple[bool, str]:
    """Informational only — never sets failed (D-11)."""
    try:
        import importlib
        importlib.import_module("quirk.qramm")
        return True, "[green][✓][/green] QRAMM module available"
    except Exception:
        return True, "[yellow][!] QRAMM module not installed — reinstall quirk-scanner (QRAMM ships with it)[/yellow]"


def _no_db_yet(resolved: str) -> dict:
    return {
        "ok": True,
        "informational": True,
        "detail": f"no database yet at {resolved} — created by the first scan",
        "remediation": "",
    }


def _check_db() -> dict:
    """Phase 75 D-02 (WR-02) + Phase 235.1 D-10 — truthful, side-effect-free DB check.

    Resolves ``QUIRK_DB_PATH`` first, then ``_default_db_path()``, and applies the
    SAME rules to both (IN-02 symmetry):

    * path exists: must be a regular file (a directory FAILs), readable and
      writable (a read-only file FAILs, WR-06), then
      ``SELECT 1`` over a connection to that existing file.
    * path absent: the first existing ancestor must be a directory and writable
      (a regular file in an ancestor's place, or a read-only directory, FAILs);
      otherwise it is an informational "created by the first scan" OK.

    ``sqlite3.connect`` only ever runs on an existing regular file, so this
    function never creates or migrates a database or any directory. On Windows
    directory ``os.access(W_OK)`` is unreliable (it ignores ACLs), so only
    ``isdir`` is required there.
    """
    env_path = os.environ.get("QUIRK_DB_PATH")
    if env_path:
        resolved = env_path
        hint = "Unset QUIRK_DB_PATH or point it at a usable SQLite file path."
    else:
        # D-02 falls back to D-03 single canonical resolver.
        try:
            from quirk.dashboard.api.deps import _default_db_path
            resolved = _default_db_path()
        except ValueError as ve:
            return {
                "ok": False,
                "detail": safe_str(ve),
                "remediation": "Set QUIRK_DB_PATH to disambiguate between the legacy DB files listed above.",
            }
        hint = "Fix the permissions on the database location or set QUIRK_DB_PATH to a writable path."

    if os.path.exists(resolved):
        if not os.path.isfile(resolved):
            return {
                "ok": False,
                "detail": f"{resolved} exists but is not a file",
                "remediation": hint,
            }
        if not os.access(resolved, os.R_OK):
            return {
                "ok": False,
                "detail": f"{resolved} is not readable",
                "remediation": hint,
            }
        # WR-06: SELECT 1 succeeds on a read-only file, but every scan then
        # fails with "attempt to write a readonly database". On Windows
        # os.access(W_OK) only reflects the read-only attribute; same check.
        if not os.access(resolved, os.W_OK):
            return {
                "ok": False,
                "detail": f"{resolved} is not writable",
                "remediation": hint,
            }
        try:
            conn = sqlite3.connect(resolved, timeout=2)
            try:
                conn.execute("SELECT 1")
            finally:
                conn.close()
            return {
                "ok": True,
                "detail": f"DB at {resolved} reachable",
                "remediation": "",
            }
        except Exception as exc:
            return {
                "ok": False,
                "detail": f"DB at {resolved} not reachable: {safe_str(exc)}",
                "remediation": "Verify QUIRK_DB_PATH points at a readable QUIRK SQLite database (not a corrupt or non-database file) and that no other process holds it locked.",
            }

    # Not created yet: walk up to the first existing ancestor (read-only).
    ancestor = os.path.dirname(os.path.abspath(resolved))
    while ancestor and not os.path.exists(ancestor):
        parent = os.path.dirname(ancestor)
        if parent == ancestor:
            break
        ancestor = parent
    usable = os.path.isdir(ancestor) and (os.name == "nt" or os.access(ancestor, os.W_OK))
    if not usable:
        return {
            "ok": False,
            "detail": f"cannot create database at {resolved} ({ancestor} is not a writable directory)",
            "remediation": hint,
        }
    return _no_db_yet(resolved)


def _check_config(config_path: str = _CONFIG_DEFAULT_PATH) -> Tuple[bool, str, str]:
    """Returns (failed_flag_value, informational_or_none, status_str).

    If file absent -> informational [!]; if file present but malformed -> fail.
    """
    if not os.path.exists(config_path):
        return False, "info", f"[yellow][!] {escape(config_path)} not found (run `quirk init` to create one)[/yellow]"
    try:
        import yaml  # noqa: F401
        from quirk.util.yaml_strict import DuplicateKeyError, safe_load_strict
    except ImportError:
        return False, "info", "[yellow][!] PyYAML failed to import (a core dependency; reinstall quirk-scanner) — config validation skipped[/yellow]"
    try:
        with open(config_path, "r", encoding="utf-8") as fh:
            safe_load_strict(fh)
        return False, None, f"[green][✓][/green] {escape(config_path)} parses cleanly"
    except DuplicateKeyError as exc:
        return True, None, f"[red][✗] {format_error('CONFIG-005')} ({escape(str(exc))})[/red]"
    except Exception:
        return True, None, f"[red][✗] {format_error('INSTALL-010')}[/red]"


def _check_network() -> dict:
    """Phase 75 D-01 (WR-01) — DNS-lookup probe with typed status dict.

    Informational only — caller does NOT set failed on a False return
    (D-14 cat 7 preserved).
    """
    try:
        socket.gethostbyname(_NETWORK_PROBE_HOST)
        return {
            "ok": True,
            "detail": f"DNS lookup succeeded for {_NETWORK_PROBE_HOST}",
            "remediation": "",
        }
    except socket.gaierror as exc:
        return {
            "ok": False,
            "detail": f"DNS lookup failed for {_NETWORK_PROBE_HOST}: {safe_str(exc)}",
            "remediation": "Check this host's DNS resolver settings and network reachability.",
        }


def _check_dashboard() -> dict:
    """Phase 75 D-01 (WR-01) — HTTP HEAD probe with typed status dict.

    Informational only — caller does NOT set failed on a False return
    (D-14 cat 8 preserved).
    """
    try:
        req = Request(_DASHBOARD_URL, method="HEAD")
        resp = urlopen(req, timeout=2)
        try:
            status = getattr(resp, "status", 200)
        finally:
            try:
                resp.close()
            except Exception:
                pass
        if 200 <= int(status) < 400:
            return {
                "ok": True,
                "detail": f"Dashboard reachable at {_DASHBOARD_URL} (HTTP {status})",
                "remediation": "",
            }
        return {
            "ok": False,
            "detail": f"Dashboard returned unexpected HTTP {status}",
            "remediation": "Start the dashboard with `quirk serve` and retry.",
        }
    except (URLError, HTTPError, socket.timeout, OSError) as exc:
        return {
            "ok": False,
            "detail": f"Dashboard unreachable at {_DASHBOARD_URL}: {safe_str(exc)}",
            "remediation": "Start the dashboard with `quirk serve` and retry.",
        }


def _render_status(result: dict) -> str:
    """Render a typed status dict (D-01) into a Rich-coloured cell."""
    if result["ok"]:
        return f"[green][✓][/green] {escape(result['detail'])}"
    rem = result.get("remediation", "")
    rem_suffix = f" — {escape(rem)}" if rem else ""
    return f"[red][✗][/red] {escape(result['detail'])}{rem_suffix}"


def _render_status_informational(result: dict) -> str:
    """Same as _render_status but yellow on failure (informational checks)."""
    if result["ok"]:
        return f"[green][✓][/green] {escape(result['detail'])}"
    rem = result.get("remediation", "")
    rem_suffix = f" — {escape(rem)}" if rem else ""
    return f"[yellow][!] {escape(result['detail'])}{rem_suffix} (informational)[/yellow]"


_NETWORK_CHECK_TIMEOUT_S = 5.0
_DASHBOARD_N_A_DETAIL = "You are viewing this page, so the dashboard is running."
_GLYPH_STATUS = {"[✓]": "ok", "[!]": "warn", "[✗]": "fail"}


@dataclass(frozen=True)
class DoctorCheck:
    """One health-check row, as plain data (D-13)."""

    name: str
    status: str  # "ok" | "warn" | "fail" | "n-a"
    detail: str
    remediation: str = ""
    informational: bool = False
    counts_as_failure: bool = False
    markup: str = ""


def _plain(markup: str) -> str:
    """Plain text of a row's markup. Interpolated values are ``escape``d where
    the markup is built (251 review WR-01); a markup error still never raises."""
    try:
        return Text.from_markup(markup).plain
    except MarkupError:
        return markup


def _make_check(
    name: str,
    markup: str,
    *,
    counts_as_failure: bool,
    detail: Optional[str] = None,
    remediation: str = "",
) -> DoctorCheck:
    plain = _plain(markup)
    status = "fail"
    for glyph, st in _GLYPH_STATUS.items():
        if plain.startswith(glyph):
            status = st
            plain = plain[len(glyph):].lstrip()
            break
    if detail is None:
        detail = plain
        suffix = " (informational)"
        if detail.endswith(suffix):
            detail = detail[: -len(suffix)]
    return DoctorCheck(
        name=name,
        status=status,
        detail=detail,
        remediation=remediation,
        informational=status == "warn",
        counts_as_failure=counts_as_failure,
        markup=markup,
    )


# WR-03: gethostbyname has no timeout, so a timed-out probe thread can stay
# blocked for 30 s or more. At most one probe runs per process: while an
# earlier one is still alive, a new run reports a timeout without starting
# another thread, so repeated runs during a DNS outage never pile threads up.
_network_probe_lock = threading.Lock()
_network_probe_thread: Optional[threading.Thread] = None
_NETWORK_PENDING_DETAIL = "DNS lookup timed out (an earlier lookup is still pending)"


def _run_network_check() -> dict:
    """Run _check_network in a daemon thread joined with a bound (A-01)."""
    global _network_probe_thread
    box: Dict[str, Any] = {}

    def _worker() -> None:
        try:
            box["result"] = _check_network()
        except Exception:
            # WR-02: no exception text in the row; the traceback goes to the log.
            logger.warning("doctor network check raised", exc_info=True)
            box["result"] = {
                "ok": False,
                "detail": "network check failed",
                "remediation": "Check this host's network reachability.",
            }

    with _network_probe_lock:
        previous = _network_probe_thread
        if previous is not None and previous.is_alive():
            return {
                "ok": False,
                "detail": _NETWORK_PENDING_DETAIL,
                "remediation": "Check this host's DNS resolver settings and network reachability.",
            }
        thread = threading.Thread(target=_worker, name="doctor-network", daemon=True)
        _network_probe_thread = thread
        thread.start()
    thread.join(_NETWORK_CHECK_TIMEOUT_S)
    if thread.is_alive() or "result" not in box:
        return {
            "ok": False,
            "detail": "DNS lookup timed out",
            "remediation": "Check this host's DNS resolver settings and network reachability.",
        }
    return box["result"]


_CHECK_RAISED_DETAIL = "This check could not be completed because of an internal error."
_CHECK_RAISED_REMEDIATION = "Run the health check again. If it keeps failing, check the QUIRK log."


def _raised_check(name: str) -> DoctorCheck:
    """WR-02: the row for a check that raised. No exception text (it can carry
    internals); the traceback goes to the log only."""
    logger.warning("doctor check %r raised", name, exc_info=True)
    return DoctorCheck(
        name=name,
        status="fail",
        detail=_CHECK_RAISED_DETAIL,
        remediation=_CHECK_RAISED_REMEDIATION,
        counts_as_failure=True,
        markup=f"[red][✗] {_CHECK_RAISED_DETAIL}[/red]",
    )


def _python_row() -> DoctorCheck:
    ok, markup = _check_python_version()
    return _make_check("Python environment", markup, counts_as_failure=not ok)


def _binary_row(binary: str, connectors: Dict[str, Any]) -> DoctorCheck:
    _ok, markup = _check_binary(binary, connectors)
    return _make_check(f"Binary: {binary}", markup, counts_as_failure=False)


def _compliance_row() -> DoctorCheck:
    ok, markup = _check_compliance_freshness()
    return _make_check("Compliance freshness", markup, counts_as_failure=not ok)


def _qramm_row() -> DoctorCheck:
    _ok, markup = _check_qramm_present()
    return _make_check("QRAMM module", markup, counts_as_failure=False)


def _db_row() -> DoctorCheck:
    db_result = _check_db()
    if db_result.get("informational"):
        db_markup = f"[yellow][!] {escape(db_result['detail'])} (informational)[/yellow]"
    else:
        db_markup = _render_status(db_result)
    return _make_check(
        "Database (quirk.db)",
        db_markup,
        counts_as_failure=not db_result["ok"],
        detail=db_result["detail"],
        remediation=db_result.get("remediation", ""),
    )


def _config_row(config_path: str) -> DoctorCheck:
    cfg_failed, _info, markup = _check_config(config_path)
    return _make_check("Configuration", markup, counts_as_failure=cfg_failed)


def _network_row() -> DoctorCheck:
    net_result = _run_network_check()
    return _make_check(
        "Network connectivity",
        _render_status_informational(net_result),
        counts_as_failure=False,
        detail=net_result["detail"],
        remediation=net_result.get("remediation", ""),
    )


def _dashboard_row() -> DoctorCheck:
    dash_result = _check_dashboard()
    return _make_check(
        "Dashboard process",
        _render_status_informational(dash_result),
        counts_as_failure=False,
        detail=dash_result["detail"],
        remediation=dash_result.get("remediation", ""),
    )


def collect_checks(config_path: str = _CONFIG_DEFAULT_PATH, *, in_server: bool = False) -> list:
    """Run every doctor check and return them as ``DoctorCheck`` rows (D-13).

    Shared by ``run_doctor`` and ``GET /api/doctor``. With ``in_server=True`` the
    dashboard self-probe is skipped and an ``n-a`` row is emitted instead.
    A check that raises becomes one ``fail`` row and the others still run
    (251 review WR-02), so neither caller loses the whole report.
    """
    rows: list = []

    def _add(name: str, build) -> None:
        try:
            rows.append(build())
        except Exception:
            rows.append(_raised_check(name))

    _add("Python environment", _python_row)

    try:
        connectors = _load_connectors(config_path)
    except Exception:
        logger.warning("doctor connector load raised", exc_info=True)
        connectors = {}
    for binary in ("nmap", "syft", "semgrep"):
        _add(f"Binary: {binary}", lambda b=binary: _binary_row(b, connectors))

    _add("Compliance freshness", _compliance_row)
    _add("QRAMM module", _qramm_row)
    _add("Database (quirk.db)", _db_row)
    _add("Configuration", lambda: _config_row(config_path))
    _add("Network connectivity", _network_row)

    if in_server:
        rows.append(
            DoctorCheck(
                name="Dashboard process",
                status="n-a",
                detail=_DASHBOARD_N_A_DETAIL,
                markup=_DASHBOARD_N_A_DETAIL,
            )
        )
    else:
        _add("Dashboard process", _dashboard_row)
    return rows


def run_doctor() -> None:
    """Phase 52 DOCS-05 entrypoint. Prints a Rich health table and exits 0 or 1.

    Phase 235 D-24: optional scanner binaries and a not-yet-created database are
    informational; exit 1 is reserved for a bad Python, stale compliance data, a
    malformed config, or an unreadable database.
    """
    console = Console()
    table = Table(title="QU.I.R.K. Health Check", show_header=True, header_style="bold")
    table.add_column("Check", style="bold")
    table.add_column("Status")

    checks = collect_checks()
    for c in checks:
        table.add_row(c.name, c.markup)

    console.print(table)
    sys.exit(1 if any(c.counts_as_failure for c in checks) else 0)
