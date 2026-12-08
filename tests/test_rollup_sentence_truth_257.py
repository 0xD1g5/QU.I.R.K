"""Phase 257 review CR-01: the HTML/PDF "How this score was computed" sentence.

Since SCORE-24 (257-11) the rollup numerator is the scorer's ``rollup_sum``, the
anchored contribution sum, not the sum of the subscores in the decomposition
table. The sentence under the rollup line used to say the subscores "are summed
and divided by" the divisor, which is false whenever a non-base domain is
assessed and the base is below 25.

The companion row from 257-SCORE-MOVEMENT (hygiene 25, modern TLS 25, agility
17, identity 25; 4 of 6 assessed) is the reproduction: the table sums to 92, the
rollup line prints ``89.3 ÷ 1 = 89``. These tests render that case and check:

* the printed equation is arithmetically true (``round(sum / divisor) == score``),
* the sentence no longer claims the subscores are summed, and it names the
  numerator it actually divides,
* the plain case (numerator == subscore sum) still prints the "summed" sentence.
"""
from __future__ import annotations

import html as html_lib
import os
import re
from types import SimpleNamespace

from quirk.intelligence.scoring import (
    SCORING_VERSION,
    _aggregate_headline,
    _rollup_sum_for,
)
from quirk.reports.content_model import build_exec_content
from quirk.reports.html_renderer import render_html_report

_EQUATION_RE = re.compile(
    r"([0-9]+(?:\.[0-9]+)?) &divide; ([0-9]+(?:\.[0-9]+)?) = <strong>([0-9]+)"
)
_FORMULA_RE = re.compile(r'<div class="rollup-formula">(.*?)</div>', re.S)


def _cfg(outdir: str):
    return SimpleNamespace(
        assessment=SimpleNamespace(
            name="257 CR-01 Test Org",
            report_owner="Tester",
            data_classification="CONFIDENTIAL",
            timezone="UTC",
            logo_path=None,
        ),
        output=SimpleNamespace(directory=outdir),
        intelligence=SimpleNamespace(profile="balanced", calibration_overrides=None),
    )


def _score_raw(assessed: dict) -> dict:
    """A score dict built with the scorer's own aggregation helpers."""
    domains_total = 6
    computed_exact, rollup_exact = _aggregate_headline(assessed, domains_total)
    computed = int(round(computed_exact))
    divisor = len(assessed) * 25 / 100
    subscores = {
        name: assessed.get(name)
        for name in (
            "hygiene", "modern_tls", "identity_trust",
            "agility_signals", "data_at_rest", "data_in_motion",
        )
    }
    return {
        "score": computed,
        "rating": "GOOD",
        "subscores": subscores,
        "drivers": [],
        "domains_assessed": len(assessed),
        "domains_total": domains_total,
        "score_divisor": divisor,
        "computed_score": computed,
        "rollup_sum": _rollup_sum_for(rollup_exact, divisor, computed),
        "coverage_disclosure": f"{len(assessed)} of {domains_total} domains assessed",
        "scoring_version": SCORING_VERSION,
    }


def _render(tmp_path, score_raw: dict, *, via_exec_content: bool) -> str:
    path = os.path.join(str(tmp_path), "report.html")
    kwargs = dict(
        path=path,
        cfg=_cfg(str(tmp_path)),
        endpoints=[],
        findings=[],
        conf={"confidence": 60, "confidence_factors": {}},
        roadmap_items=[],
    )
    if via_exec_content:
        exec_content = build_exec_content(score_raw=score_raw, findings=[], roadmap_items=[])
        render_html_report(score={"drivers": []}, exec_content=exec_content, **kwargs)
    else:
        render_html_report(score=score_raw, exec_content=None, **kwargs)
    with open(path, encoding="utf-8") as fh:
        return fh.read()


_COMPANION = {"hygiene": 25, "modern_tls": 25, "agility_signals": 17, "identity_trust": 25}
_BASE_ONLY = {"hygiene": 20, "modern_tls": 18, "agility_signals": 15}


def _check_equation_true(page: str) -> tuple:
    match = _EQUATION_RE.search(page)
    assert match, "rollup equation not found in rendered HTML"
    numerator, divisor, result = float(match[1]), float(match[2]), int(match[3])
    assert int(round(numerator / divisor)) == result, (
        f"printed rollup equation is false: {match[0]!r}"
    )
    return numerator, divisor, result


def _formula_text(page: str) -> str:
    match = _FORMULA_RE.search(page)
    assert match, "rollup-formula block not rendered"
    return " ".join(html_lib.unescape(re.sub(r"<[^>]+>", " ", match[1])).split())


def test_companion_row_sentence_does_not_claim_subscores_are_summed(tmp_path):
    for via_exec_content in (True, False):
        page = _render(tmp_path, _score_raw(_COMPANION), via_exec_content=via_exec_content)
        numerator, divisor, result = _check_equation_true(page)
        # Hand-checked: anchor (25+25+17)/3, identity shortfall 0 -> 89.33.
        assert (numerator, divisor, result) == (89.3, 1.0, 89)
        # The table's subscores sum to 92, which does not divide to 89.
        assert sum(_COMPANION.values()) == 92
        assert int(round(92 / divisor)) != result

        sentence = _formula_text(page)
        assert "are summed" not in sentence, sentence
        assert "not summed" in sentence, sentence
        assert "89.3" in sentence, sentence
        assert "4 of 6 assessed pillar subscores" in sentence, sentence


def test_base_only_sentence_still_says_summed_and_is_true(tmp_path):
    for via_exec_content in (True, False):
        page = _render(tmp_path, _score_raw(_BASE_ONLY), via_exec_content=via_exec_content)
        numerator, divisor, _ = _check_equation_true(page)
        assert numerator == sum(_BASE_ONLY.values()) == 53
        sentence = _formula_text(page)
        assert (
            "3 of 6 assessed pillar subscores (each /25) are summed and divided by 0.75"
            in sentence
        ), sentence
