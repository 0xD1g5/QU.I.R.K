"""Source code scanner module (SCAN-05).

Runs semgrep with QUIRK's bundled crypto ruleset (``quirk/scanner/rules/crypto``)
offline -- no registry fetch, no metrics, no version check -- to find insecure
cryptographic usage in source repositories. Returns one CryptoEndpoint per
finding, with the bundled rule id as ``cipher_suite``.

A semgrep that cannot load the ruleset (exit 7) is reported as "ruleset
unavailable" and the source domain reads Not assessed, never a clean repo. An
absent semgrep binary returns an empty list at the scanner level; the engine
gate in run_scan.py records the missing-binary skip (235.1-01). Per-target
failures are in-band SOURCE error rows (235.1-03): one failing repo never
discards the others, and ``scan_source_targets`` raises only when every target
failed.
"""
import functools
import hashlib
import importlib.resources
import json
import logging
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from typing import List, Optional

import yaml

from quirk.models import CryptoEndpoint
from quirk.util.safe_exc import safe_str
from quirk.scanner.target_outcome import redact_target
from quirk.util.subprocess_input import RC_URL_NOT_SUPPORTED, validate_repo_path

_LOG = logging.getLogger(__name__)

_MAX_DETAIL = 200

URL_NOT_SUPPORTED_DETAIL = (
    "URLs are not supported; clone the repository and list the local "
    "directory in source_targets"
)


class SourceScanError(Exception):
    """A semgrep run failed. Messages are persisted and API-served, so they
    must not contain raw semgrep stdout or the repo path."""

    category = "exception"


class SourceScanTimeout(SourceScanError):
    """A semgrep run exceeded its per-target timeout."""

    category = "timeout"


class SourceRulesetUnavailable(SourceScanError):
    """The bundled semgrep ruleset could not be loaded (invalid configuration).
    Messages are persisted and API-served: no raw stdout, no repo path."""


class SourceTargetsRefused(SourceScanError):
    """Every target was refused before semgrep ran (a URL or an invalid path).

    Phase 247 D-20 (SCORE-14): run_scan turns this into a named invalid-config
    skip, not a counted failure.  ``rows`` are the in-band refusal rows.
    """

    category = "invalid_input"

    def __init__(self, message, rows=None):
        super().__init__(message)
        self.rows = list(rows or [])


def _rules_dir() -> str:
    """Filesystem path of the packaged ruleset directory (D-03)."""
    return str(importlib.resources.files("quirk.scanner").joinpath("rules", "crypto"))


@functools.lru_cache(maxsize=1)
def _bundled_rule_ids() -> frozenset:
    ids = set()
    root = importlib.resources.files("quirk.scanner").joinpath("rules", "crypto")
    for entry in root.iterdir():
        if not entry.name.endswith(".yaml"):
            continue
        doc = yaml.safe_load(entry.read_text(encoding="utf-8")) or {}
        for rule in doc.get("rules", []):
            if isinstance(rule, dict) and rule.get("id"):
                ids.add(rule["id"])
    return frozenset(ids)


def _normalise_check_id(check_id) -> str:
    """Map semgrep's path-prefixed check_id back to the bundled rule id (D-03a)."""
    cid = check_id if isinstance(check_id, str) else ""
    matches = [
        rid for rid in _bundled_rule_ids()
        if cid == rid or cid.endswith("." + rid)
    ]
    if not matches:
        raise SourceScanError(
            "source scan failed: semgrep returned a rule id outside the bundled ruleset"
        )
    return max(matches, key=len)


# A path character, and a single space that continues a path (WR-03): the next
# word holds a separator or starts uppercase/digit ("Acme Corp/src", "John Doe\\x").
_PATH_CH = r"[^\s'\"):,;]"
_PATH_BODY = rf"(?:{_PATH_CH}|[ ](?={_PATH_CH}*[\\/]|[A-Z0-9]))*"
_POSIX_PATH = re.compile(rf"(?<![\w<>])/{_PATH_BODY}")
_WIN_PATH = re.compile(rf"(?<![A-Za-z0-9])[A-Za-z]:[\\/]{_PATH_BODY}")
_UNC_PATH = re.compile(rf"\\\\(?:{_PATH_CH}|[ ](?={_PATH_CH}*[\\/]|[A-Z0-9]))+")
_PATH_END = r"""(?=$|[/\\\s'":),;]|\.(?:\s|$))"""


def _repo_candidates(repo_path: str) -> list:
    """Spellings of the configured repo path worth replacing (WR-03/04/07)."""
    if not repo_path:  # IN-07: realpath("") is the CWD
        return []
    raw = {repo_path}
    try:
        raw.add(os.path.realpath(repo_path))
    except (OSError, ValueError):
        pass
    out = set()
    for c in raw:
        for v in (c, c.replace("\\", "/"), c.replace("/", "\\")):
            # WR-04: a bare relative token ("." / "src") is not a path to
            # replace; its realpath (absolute) spelling covers the real use.
            absolute = v.startswith(("/", "\\")) or re.match(r"[A-Za-z]:[\\/]", v)
            if len(v) < 3 or not (absolute or "/" in v or "\\" in v):
                continue
            out.add(v)
    return sorted(out, key=len, reverse=True)


def _redact(message: str, repo_path: str) -> str:
    """Strip the repo path and any absolute-path shape, then truncate (WR-02).

    The repo path is replaced only as a whole path (never inside a word), in
    its slash-normalised spellings; remaining POSIX / Windows / UNC absolute
    paths, including ones with spaces, collapse to ``<path>``.
    """
    msg = str(message)
    for cand in _repo_candidates(repo_path):
        flags = re.IGNORECASE if ("\\" in cand or re.match(r"[A-Za-z]:", cand)) else 0
        msg = re.sub(
            rf"(?<![\w.\-]){re.escape(cand)}{_PATH_END}", "<repo>", msg, flags=flags
        )
    msg = _UNC_PATH.sub("<path>", msg)
    msg = _WIN_PATH.sub("<path>", msg)
    msg = _POSIX_PATH.sub("<path>", msg)
    return msg[:_MAX_DETAIL]


def _scrub_credentials(message: str) -> str:
    """WR-05: semgrep parse errors quote offending source text. Withhold any
    message the shared credential filter (safe_str's patterns) flags."""
    if safe_str(Exception(message)) == "Exception":
        return "<message withheld: credential-shaped text>"
    return message


def source_label(repo_path) -> str:
    """Display host for a SOURCE row (D-06 + WR-01): unique per target, <= 64 chars.

    ``redact_target`` alone cuts to 64 chars and drops ``?``/``#`` tails, so two
    repos under a long common prefix collapsed to one label and the findings
    dedupe merged them. Append the redacted basename and a short digest of the
    raw value; the digest is one-way, so no raw value is exposed.
    """
    raw = str(repo_path)
    base = redact_target(os.path.basename(raw.rstrip("/\\")) or raw)[:20]
    digest = hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()[:8]
    return f"{redact_target(raw)[:34]}~{base}#{digest}"


def _minimal_result(result: dict, rule_id: str) -> dict:
    """Keep only the semgrep fields QUIRK uses (data minimisation).

    ``extra.lines``, ``extra.metavars``, ``extra.fingerprint``,
    ``extra.dataflow_trace`` and any other field that can carry matched source
    text are dropped before the row is persisted or API-served.
    """
    def _pos(value):
        if not isinstance(value, dict):
            return {}
        return {k: value[k] for k in ("line", "col") if k in value}

    extra = result.get("extra")
    extra = extra if isinstance(extra, dict) else {}
    return {
        "check_id": rule_id,
        "path": result.get("path", ""),
        "start": _pos(result.get("start")),
        "end": _pos(result.get("end")),
        "extra": {
            k: extra[k] for k in ("message", "severity", "metadata") if k in extra
        },
    }


def _error_row(repo_path: str, message: str, category: str) -> CryptoEndpoint:
    return CryptoEndpoint(
        host=source_label(repo_path),
        port=0,
        protocol="SOURCE",
        scan_error=_redact(message, repo_path),
        scan_error_category=category,
        scanned_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )


def scan_source_repo(
    repo_path: str,
    timeout: int = 300,
    logger=None,
) -> List[CryptoEndpoint]:
    """Scan a source repository with semgrep and return CryptoEndpoints for findings.

    Each finding maps to one CryptoEndpoint with:
    - protocol="SOURCE"
    - cipher_suite = bundled rule id
    - service_detail = "file:line"
    - source_scan_json = full finding JSON

    Output with error-level entries and no results is a failed target: it
    raises SourceScanError (SRCSCAN-06). Warn-level entries never fail it.

    Returns empty list if semgrep is absent (the engine records missing-binary).
    Raises SourceScanError (or SourceRulesetUnavailable) if semgrep runs but
    fails or its output is invalid. When semgrep exits 0/1 with results AND
    level:error entries, the results are kept and one SOURCE error row is added.
    Rejected inputs (argv injection, path traversal, etc.) return a single
    CryptoEndpoint with scan_error_category="invalid_input" and no subprocess call.
    """
    # Phase 57 / CR-02: reject argv-injection inputs before subprocess.run.
    _validation = validate_repo_path(repo_path)
    if not _validation.ok:
        if logger:
            logger.v(
                f"SOURCE rejected {redact_target(repo_path)}: {_validation.reason}"
            )
        return [CryptoEndpoint(
            host=source_label(repo_path),
            port=0,
            protocol="SOURCE",
            scan_error=(
                URL_NOT_SUPPORTED_DETAIL
                if _validation.reason == RC_URL_NOT_SUPPORTED
                else _validation.reason
            ),
            scan_error_category="invalid_input",
            scanned_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )]

    exe = shutil.which("semgrep")
    if not exe:
        if logger:
            logger.v(
                "semgrep is not installed — run `pip install semgrep` "
                "to enable source code scanning"
            )
        return []

    try:
        proc = subprocess.run(
            [
                exe, "--json", "--metrics=off", "--disable-version-check",
                "--config", _rules_dir(), "--", repo_path,
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        data = json.loads(proc.stdout)
    except subprocess.TimeoutExpired as e:
        _LOG.warning(
            "semgrep timed out in scan_source_repo for %s", redact_target(repo_path)
        )
        raise SourceScanTimeout(
            f"source scan failed: TimeoutExpired: timed out after {timeout} s"
        ) from e
    except (
        subprocess.CalledProcessError,
        OSError,
        json.JSONDecodeError,
    ) as e:
        _LOG.warning(
            "subprocess failed in scan_source_repo for %s: %s",
            redact_target(repo_path), e.__class__.__name__,
        )
        raise SourceScanError(
            f"source scan failed: {e.__class__.__name__}"
        ) from e

    if not isinstance(data, dict):
        raise SourceScanError("source scan failed: unexpected semgrep output")

    error_entries = [
        e for e in (data.get("errors") or [])
        if isinstance(e, dict) and e.get("level") == "error"
    ]
    first = _redact(
        _scrub_credentials(
            str(error_entries[0].get("message", "")) if error_entries else ""
        ),
        repo_path,
    )
    # IN-03: semgrep exit 7 / error code 7 = invalid or missing configuration.
    is_ruleset = proc.returncode == 7 or any(
        e.get("code") == 7 for e in error_entries
    )
    if is_ruleset:
        _LOG.warning("semgrep ruleset unavailable (exit %s)", proc.returncode)
        raise SourceRulesetUnavailable(
            "ruleset unavailable: the bundled ruleset could not be loaded by "
            f"this semgrep (exit {proc.returncode}): {first}"
        )
    if proc.returncode not in (0, 1):
        _LOG.warning("semgrep failed in scan_source_repo (exit %s)", proc.returncode)
        raise SourceScanError(
            f"source scan failed: semgrep exited {proc.returncode}: {first}"
        )

    results = data.get("results", [])
    if not isinstance(results, list):
        raise SourceScanError("source scan failed: unexpected semgrep results")
    if any(not isinstance(r, dict) for r in results):
        raise SourceScanError("source scan failed: malformed semgrep result entry")
    if error_entries and not results:
        # SRCSCAN-06 (D-09): error-only output is a failed target, not a clean one.
        _LOG.warning("semgrep reported only error entries, count %d", len(error_entries))
        raise SourceScanError(
            f"source scan failed: semgrep reported {len(error_entries)} error(s): {first}"
        )

    endpoints: List[CryptoEndpoint] = []

    for result in results:
        rule_id = _normalise_check_id(result.get("check_id", ""))
        path = result.get("path", "")
        start = result.get("start", {})
        line = start.get("line", 0) if isinstance(start, dict) else 0
        service_detail = f"{path}:{line}"

        ep = CryptoEndpoint(
            host=source_label(repo_path),
            port=0,
            protocol="SOURCE",
            cipher_suite=rule_id,
            service_detail=service_detail,
            source_scan_json=json.dumps(_minimal_result(result, rule_id)),
            scanned_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        endpoints.append(ep)

        if logger:
            logger.v(f"SOURCE {redact_target(repo_path)} {rule_id} at {service_detail}")

    if error_entries:
        # WR-01: partial results are kept; the error is one visible row.
        _LOG.warning("semgrep reported error entries alongside results, count %d", len(error_entries))
        endpoints.append(_error_row(
            repo_path,
            f"source scan incomplete: semgrep reported "
            f"{len(error_entries)} error(s): {first}",
            "exception",
        ))

    return endpoints


def scan_source_targets(
    targets: list,
    timeout: int = 300,
    logger=None,
) -> List[CryptoEndpoint]:
    """Scan repository paths; return findings plus in-band SOURCE error rows.

    A failing target becomes one error row and never discards the other
    targets' results (WR-01). Raises only when EVERY target failed:
    SourceRulesetUnavailable if all failures were ruleset-unavailable, else
    SourceScanError with a redacted summary.
    """
    results: List[CryptoEndpoint] = []
    failures: List[BaseException] = []
    for repo_path in targets:
        try:
            eps = scan_source_repo(repo_path, timeout=timeout, logger=logger)
            results.extend(eps)
            # WR-02: a rejected target (invalid_input) returns a row instead of
            # raising, but it is not evidence -- it counts as a failure so a mix
            # of rejected + ruleset-unavailable targets cannot read as ``ran``.
            if eps and all(e.scan_error_category == "invalid_input" for e in eps):
                failures.append(SourceTargetsRefused(
                    f"invalid target rejected: {eps[0].scan_error}"
                ))
        except SourceScanError as exc:
            failures.append(exc)
            results.append(_error_row(repo_path, safe_str(exc), exc.category))
        except Exception as exc:  # unexpected: surfaced as a row, never swallowed
            failures.append(exc)
            results.append(_error_row(repo_path, safe_str(exc), "exception"))
    if targets and len(failures) == len(targets):
        if all(isinstance(f, SourceRulesetUnavailable) for f in failures):
            raise failures[0]
        summary = _redact(
            "; ".join(sorted({safe_str(f) for f in failures})), ""
        )
        if all(isinstance(f, SourceTargetsRefused) for f in failures):
            raise SourceTargetsRefused(
                f"source scan failed for all targets: {summary}", rows=results
            )
        raise SourceScanError(f"source scan failed for all targets: {summary}")
    return results
