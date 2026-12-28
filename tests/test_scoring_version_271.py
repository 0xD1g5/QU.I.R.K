"""Phase 271 D-10: SCORING_VERSION reached 4.2.

REST fuzz rows now raise findings, so a stored scan with such rows rescores
through the existing ceilings. The curve, weights and ceilings are unchanged,
so it is 4.2 and not 5.0. The Phase 258 pin
(tests/test_medium_ceiling_258.py::test_scoring_version_is_4_1) is re-scoped to
"at least 4.1"; the Phase 278 bump to 4.3 re-scopes this one to "at least 4.2"
(qualname kept: UAT-271-03 and docs/uat-disposition-ledger.jsonl cite it). The
exact current value is pinned in tests/test_scoring_version_278.py.
"""
from __future__ import annotations

import inspect

import quirk.intelligence.scoring as scoring
from quirk.intelligence.scoring import SCORING_VERSION, SCORING_VERSION_NOTE


def test_scoring_version_is_4_2():
    """The Phase 271 fact: the REST fuzz findings shipped in 4.2, so the version is at least 4.2.
    The exact current value is pinned in tests/test_scoring_version_278.py (qualname kept: UAT-cited)."""
    assert tuple(int(x) for x in SCORING_VERSION.split(".")) >= (4, 2)
    assert SCORING_VERSION_NOTE.startswith(
        f"scoring v{SCORING_VERSION} — not comparable with v")


def test_scoring_source_records_the_phase_271_bump():
    src = inspect.getsource(scoring)
    assert "Phase 271 (D-10)" in src
    assert "Phase 258 (D-13) bumped this 4.0 -> 4.1" in src
