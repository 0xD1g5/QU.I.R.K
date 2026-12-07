"""Code review WR-05 (Phase 255 iteration 2): the classifier's classical SSH
KEX rows agree with ssh-audit's own algorithm database.

Every KEX name ssh-audit marks "does not provide protection against
post-quantum attacks" (``SSH2_KexDB.WARN_NOT_PQ_SAFE``) must classify at NIST
level 0, and no name ssh-audit describes as a post-quantum or hybrid key
exchange may classify at level 0. Wildcard GSS names (``gss-...-*``) are
patterns, not names, and are excluded.

ssh-audit is an external tool, not a declared QU.I.R.K. dependency, so this
check runs where it is installed (the operator's .venv) and skips elsewhere.
The always-run behavioural tests live in test_ssh_advisory_kex_gate_255.py.
"""
from __future__ import annotations

import pytest

from quirk.cbom.classifier import classify_algorithm


def _kex_db():
    kexdb = pytest.importorskip("ssh_audit.ssh2_kexdb")
    db = kexdb.SSH2_KexDB
    return db, db.get_db()["kex"]


def _notes(entry) -> list[str]:
    return [n for part in entry[1:] for n in part if n]


def _is_pq_note(note: str) -> bool:
    return "post-quantum resistant" in note or "sntrup" in note


def test_every_not_pq_safe_kex_name_classifies_level_0():
    db, kex = _kex_db()
    missing = []
    for name, entry in kex.items():
        notes = _notes(entry)
        if "*" in name or db.WARN_NOT_PQ_SAFE not in notes:
            continue
        if any(_is_pq_note(n) for n in notes):
            continue
        if classify_algorithm(name)[1] != 0:
            missing.append(name)
    assert not missing, f"classical ssh-audit KEX names without a level-0 row: {missing}"


def test_no_post_quantum_or_hybrid_kex_name_classifies_level_0():
    _db, kex = _kex_db()
    bad = [name for name, entry in kex.items()
           if any(_is_pq_note(n) for n in _notes(entry))
           and classify_algorithm(name)[1] == 0]
    assert not bad, bad
