"""Standing guard: no chaos-lab private key is tracked in git (Phase 246 SECH-06).

Phase 246 untracked every lab key and paired certificate; ``gen_lab_certs.sh``
generates them at bring-up. What this checks:

* **Scan set.** The CONTENTS of every git-TRACKED regular file under
  ``quantum-chaos-enterprise-lab/`` and ``labs/`` (``git ls-files -z``), with no
  extension filter, so a key renamed to ``.txt`` or pasted into a script is seen.
* **Flagged.** Any ``-----BEGIN ... PRIVATE KEY-----`` marker in a file that is
  not allowlisted.
* **Accepted.** Exactly the paths in ``ALLOWLIST`` (by exact path). Every PEM
  block inside an allowlisted file must FAIL ``load_pem_private_key``, so a real
  key pasted into the decoy still trips the gate.
* **Floors.** The scan must see a non-trivial number of files, the allowlisted
  file must actually have been read, and each allowlisted path must still be
  tracked (a stale allowlist fails).
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from tests.cli_helpers import run_fork_safe

REPO = Path(__file__).resolve().parent.parent
ROOTS = ("quantum-chaos-enterprise-lab", "labs")

ALLOWLIST = {
    "quantum-chaos-enterprise-lab/source/seed.sh": "truncated semgrep decoy, source-scanner target",
}

MARKER_RE = re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----")
BLOCK_RE = re.compile(
    rb"-----BEGIN ([A-Z ]*PRIVATE KEY)-----.*?(?:-----END \1-----|\Z)", re.S
)

# Measured 2026-12-02 after the untrack: see 246-05-SUMMARY.md.
FILE_FLOOR = 120


def _tracked() -> list[str]:
    git = shutil.which("git") or "/usr/bin/git"
    r = run_fork_safe([git, "-C", str(REPO), "ls-files", "-z", "--", *ROOTS], check=True)
    return [p for p in r.stdout.split("\0") if p]


def _scan() -> tuple[list[str], int, set[str]]:
    offenders: list[str] = []
    seen: set[str] = set()
    count = 0
    for rel in _tracked():
        f = REPO / rel
        if not f.is_file() or f.is_symlink():
            continue
        data = f.read_bytes()
        count += 1
        if rel in ALLOWLIST:
            seen.add(rel)
        if MARKER_RE.search(data) and rel not in ALLOWLIST:
            offenders.append(rel)
    return offenders, count, seen


def test_no_tracked_lab_private_key():
    offenders, _, _ = _scan()
    assert not offenders, (
        "Tracked lab file(s) hold a PEM private key; untrack them and let "
        f"scripts/gen_lab_certs.sh generate them: {offenders}"
    )


def test_allowlisted_blocks_do_not_parse():
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    for rel in ALLOWLIST:
        data = (REPO / rel).read_bytes()
        blocks = [m.group(0) for m in BLOCK_RE.finditer(data)]
        assert blocks, f"{rel} no longer contains a decoy block; drop it from ALLOWLIST"
        for block in blocks:
            with pytest.raises(Exception):
                load_pem_private_key(block, password=None)


def test_scan_is_not_vacuous():
    _, count, seen = _scan()
    assert count >= FILE_FLOOR, f"only {count} tracked files scanned"
    assert seen == set(ALLOWLIST), f"allowlisted path(s) not read: {set(ALLOWLIST) - seen}"


def test_allowlist_entries_exist():
    tracked = set(_tracked())
    stale = [p for p in ALLOWLIST if p not in tracked]
    assert not stale, f"allowlist entries no longer tracked: {stale}"


def test_detector_flags_private_key_marker():
    assert MARKER_RE.search(b"x\n-----BEGIN RSA PRIVATE KEY-----\n")
    assert MARKER_RE.search(b"-----BEGIN PRIVATE KEY-----")
    assert not MARKER_RE.search(b"-----BEGIN CERTIFICATE-----")
