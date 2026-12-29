"""Phase 278 D-22: SCORING_VERSION is 4.3.

Phase 278 changed which stored rows reach a ceiling or a counter (OpenAPI findings, one charge per fact, identity counters
that read the finding's own predicate, weak-suite findings for broker and email rows, REST fuzz findings in the CLI
report, a mail port that limits connections is no observation). The curve, the remaining weights and the ceilings are
unchanged, so it is 4.3 and not 5.0 (265 D-18's rule: a stored row now scores differently). This file pins the exact
value, the note and the history; the older pins (tests/test_scoring_version_271.py, tests/test_medium_ceiling_258.py)
say "at least".
"""
from __future__ import annotations

import inspect
import re

import quirk.intelligence.scoring as scoring
from quirk.intelligence.scoring import SCORING_VERSION, SCORING_VERSION_NOTE, compute_readiness_score

DECISIONS_IN_HISTORY = ("D-04", "D-09", "D-10", "D-12", "D-13", "D-14", "D-15", "D-18", "D-19", "D-33", "D-35",
                        "D-40", "D-43", "D-55", "D-58", "D-61")


def test_scoring_version_is_4_3():
    assert SCORING_VERSION == "4.3"
    assert SCORING_VERSION_NOTE == "scoring v4.3 \u2014 not comparable with v4.2 or earlier scores"


def test_the_note_names_the_version_it_belongs_to():
    assert SCORING_VERSION_NOTE.startswith(f"scoring v{SCORING_VERSION} ")


def test_the_result_of_a_score_carries_the_new_version_and_note():
    out = compute_readiness_score({})
    assert out["scoring_version"] == "4.3"
    assert out["scoring_version_note"] == SCORING_VERSION_NOTE


def test_scoring_source_records_the_phase_278_bump_and_keeps_the_older_history():
    src = inspect.getsource(scoring)
    assert "Phase 278 (D-22) bumped this 4.2 -> 4.3" in src
    for older in ("Phase 271 (D-10) bumped this 4.1 -> 4.2", "Phase 258 (D-13) bumped this 4.0 -> 4.1",
                  "Phase 234 (SCORE-09) bumped this 3.0 -> 4.0"):
        assert older in src, older


def test_the_history_names_every_rule_change_that_moves_a_score():
    block = inspect.getsource(scoring).split("Phase 278 (D-22) bumped this 4.2 -> 4.3", 1)[1]
    block = block.split("SCORING_VERSION = ", 1)[0]
    for decision in DECISIONS_IN_HISTORY:
        assert re.search(rf"\b{decision}\b", block), decision
    # the two removed terms are named by their weight names, so a reader can find them in a config
    assert "agility_openapi_plaintext_ratio" in block and "agility_fuzz_crypto_posture_ratio" in block


def test_the_history_says_which_decisions_were_measured_to_move_nothing():
    block = inspect.getsource(scoring).split("Phase 278 (D-22) bumped this 4.2 -> 4.3", 1)[1]
    assert re.search(r"D-56.*D-57.*D-60.*move no score", block, re.S)
