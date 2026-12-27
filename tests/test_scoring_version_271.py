"""Phase 271 D-10: SCORING_VERSION is 4.2.

REST fuzz rows now raise findings, so a stored scan with such rows rescores
through the existing ceilings. The curve, weights and ceilings are unchanged,
so it is 4.2 and not 5.0. The Phase 258 pin
(tests/test_medium_ceiling_258.py::test_scoring_version_is_4_1) is re-scoped to
"at least 4.1"; the exact value lives here.
"""
from __future__ import annotations

import inspect

import quirk.intelligence.scoring as scoring
from quirk.intelligence.scoring import SCORING_VERSION, SCORING_VERSION_NOTE


def test_scoring_version_is_4_2():
    assert SCORING_VERSION == "4.2"
    assert SCORING_VERSION_NOTE == "scoring v4.2 — not comparable with v4.1 or earlier scores"


def test_scoring_source_records_the_phase_271_bump():
    src = inspect.getsource(scoring)
    assert "Phase 271 (D-10)" in src
    assert "Phase 258 (D-13) bumped this 4.0 -> 4.1" in src
