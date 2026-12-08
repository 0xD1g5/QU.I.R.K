"""The rendered rollup equation must be arithmetically TRUE on every surface.

Until 2026-09-14 every report surface rendered `raw_sum ÷ divisor = <score>`
with the **capped** score on the right-hand side. On a capped estate that
sentence is false. The multihost reference estate printed:

    Rollup: 76 ÷ 1.25 = 15 / 100

76 ÷ 1.25 is 61. 15 is what the consequence ceiling compressed 61 down to. The
cap was separately disclosed in a `Cap reason:` line, so no information was
missing — but the equation itself did not compute, and a client checking a
two-digit division on the scoring page finds what looks like a arithmetic bug
in the product.

This suite pins two distinct things:

1. `rollup_computed_score()` agrees with `compute_readiness_score()`'s OWN
   pre-cap value. The renderer re-derives that number (it is not exposed as a
   structured key — it survives only inside `rating_cap_reason` prose as
   "(computed N)"), so this is the guard that keeps the re-derivation honest if
   the model's derivation ever moves. It compares against the model's prose
   rather than against a hard-coded constant, so it cannot go stale when the
   scoring model legitimately changes the number.

2. The Markdown surfaces actually render a true equation.

Deliberately NOT asserted: the exact wording of the capped sentence. The three
Markdown/DOCX/HTML surfaces have always differed in markup, and pinning prose
here would make this a change-detector rather than a correctness test.
"""
from __future__ import annotations

import re
from typing import Any, Dict

import pytest

from quirk.intelligence.scoring import compute_readiness_score
from quirk.reports.content_model import (
    computed_score_of,
    effective_score_divisor,
    rollup_computed_score,
    rollup_sum_of,
)

_COMPUTED_RE = re.compile(r"\(computed (\d+)\)")


def _capped_estate() -> Dict[str, Any]:
    """An estate with open CRITICALs, so the consequence ceiling fires.

    Shaped like the measured 31-host multihost chaos-lab estate (2026-09-14),
    which is the case that exposed the defect.
    """
    return {
        "totals": {"endpoints": 370, "findings": 400},
        "protocol_counts": {
            "TLS": 40, "HTTP": 10, "SSH": 3, "UNKNOWN": 2,
            "POSTGRESQL": 1, "S3": 1, "SAML": 1,
        },
        "assessable_endpoint_count": 38,
        "plaintext_http_count": 10,
        "http_on_tls_port_count": 0,
        "mtls_present_count": 0,
        "cert_key_type_counts": {"RSA": 18, "ECDSA": 1},
        "certificate_observations": {
            "certs_observed": 17,
            "expired_count": 5,
            "expiring_count": 1,
            "self_signed_count": 3,
        },
        "scan_error": {"count": 335, "rate": 0.9054},
        "finding_severity_counts": {
            "CRITICAL": 5, "HIGH": 14, "MEDIUM": 33, "LOW": 16, "INFO": 332,
        },
    }


def _raw_sum(result: Dict[str, Any]) -> int:
    """Sum of the ASSESSED subscores — an unassessed domain is None, not 0."""
    return sum(v for v in (result.get("subscores") or {}).values() if v is not None)


def test_helper_agrees_with_the_models_own_precap_value() -> None:
    """The re-derivation must reproduce what compute_readiness_score computed.

    This is the anti-drift guard named in `rollup_computed_score`'s docstring:
    the pre-cap value is not a structured key, so if scoring.py ever changes how
    it derives the pre-cap total, this fails instead of the product silently
    printing a wrong equation into a client report.
    """
    result = compute_readiness_score(_capped_estate())
    reason = result.get("rating_cap_reason") or ""
    match = _COMPUTED_RE.search(reason)
    assert match, (
        "This fixture is supposed to be a CAPPED estate, but rating_cap_reason "
        f"carries no '(computed N)': {reason!r}. If the scoring model changed so "
        "that 5 open CRITICALs no longer cap, re-shape the fixture to something "
        "that does cap — do NOT delete this test, and do NOT relax the model to "
        "make it pass (999.113 D5: never tune to a target)."
    )
    model_precap = int(match.group(1))

    divisor = effective_score_divisor(result["score"], result.get("score_divisor"))
    # Phase 257 SCORE-24: the aggregation is no longer the plain subscore mean,
    # so surfaces read the scorer's structured keys (rollup_sum_of /
    # computed_score_of); the subscore arithmetic is only the fallback for
    # score dicts saved before Phase 257.
    numerator = rollup_sum_of(result, _raw_sum(result))
    assert rollup_computed_score(numerator, divisor, computed_score_of(result)) == model_precap
    assert int(round(numerator / divisor)) == model_precap


def test_the_capped_case_is_actually_exercised() -> None:
    """Guard against this suite passing vacuously on an uncapped fixture.

    If the emitted score equalled the computed one, every assertion above would
    hold trivially and the regression would be undetected.
    """
    result = compute_readiness_score(_capped_estate())
    divisor = effective_score_divisor(result["score"], result.get("score_divisor"))
    computed = rollup_computed_score(
        rollup_sum_of(result, _raw_sum(result)), divisor, computed_score_of(result)
    )
    assert computed != result["score"], (
        "Fixture is no longer capped — the test would pass without proving "
        f"anything (computed {computed} == emitted {result['score']})."
    )


@pytest.mark.parametrize("raw_sum,divisor,expected", [
    (76, 1.25, 61),      # the measured multihost case: 60.8 -> 61
    (100, 1.0, 100),     # full coverage, no rescale
    (150, 1.5, 100),     # legacy six-domain divisor
    (0, 1.25, 0),        # floor
])
def test_rollup_arithmetic(raw_sum: int, divisor: float, expected: int) -> None:
    assert rollup_computed_score(raw_sum, divisor) == expected


@pytest.mark.parametrize("raw_sum,divisor", [(None, 1.25), (76, None), (76, 0)])
def test_missing_inputs_return_none(raw_sum, divisor) -> None:
    """Matches effective_score_divisor()'s contract so callers guard once."""
    assert rollup_computed_score(raw_sum, divisor) is None


class _StubAssessment:
    report_owner = "TEST OWNER"
    data_classification = "confidential"
    name = "Test Assessment"
    branding = None


class _StubCfg:
    assessment = _StubAssessment()


def test_markdown_scorecard_equation_is_true() -> None:
    """The scorecard's rendered rollup line must divide correctly.

    Parses the numbers back out of the rendered Markdown and checks the
    division, rather than asserting a fixed sentence — so a wording change does
    not fail this, but a false equation does.
    """
    from quirk.reports.writer import _scorecard_markdown  # noqa: PLC0415

    result = compute_readiness_score(_capped_estate())
    # The renderer reads `total`, the model returns `score` (writer.py:349 vs
    # scoring.py's return dict) — a translation the report pipeline performs
    # upstream. Bridge it here explicitly rather than silently, so this test
    # fails loudly if that seam moves instead of quietly rendering no rollup.
    rendered_score = {**result, "total": result["score"]}
    md = _scorecard_markdown(_StubCfg(), rendered_score, {"confidence": 64}, [], [])

    # Phase 257 SCORE-24: the numerator is the scorer's rollup_sum, which can be
    # fractional ("95.8 ÷ 1.25"), so it is parsed as a decimal.
    match = re.search(r"\*\*Rollup:\*\*\s*([\d.]+)\s*÷\s*([\d.]+)\s*=\s*\*\*(\d+)", md)
    assert match, f"No rollup line found in rendered scorecard:\n{md}"
    raw_sum, divisor, rendered = float(match.group(1)), float(match.group(2)), int(match.group(3))
    assert rendered == int(round(raw_sum / divisor)), (
        f"Rendered rollup does not compute: {raw_sum} / {divisor} = "
        f"{raw_sum / divisor:.2f}, but the report printed {rendered}.\n{md}"
    )


# ---------------------------------------------------------------------------
# Phase 257 SCORE-24 (RESEARCH F2, Open Questions (RESOLVED) Q2): the scorer
# returns its own pre-ceiling `computed_score` and the contribution sum
# `rollup_sum`. Under neutral entry the subscore sum no longer divides to the
# headline, so every surface prints `rollup_sum ÷ score_divisor = computed`.
# ---------------------------------------------------------------------------

def _ladder_cases():
    from tests.test_score_newly_assessed_domain import (  # noqa: PLC0415
        _RUNGS,
        _with_clean_motion,
        _with_weak_motion,
        _without_motion,
    )

    cases = [("capped-multihost", _capped_estate())]
    for rung, builder in _RUNGS:
        base = _without_motion(builder())
        cases += [
            (f"{rung}", builder()),
            (f"{rung}-base", base),
            (f"{rung}-clean", _with_clean_motion(base)),
            (f"{rung}-weak", _with_weak_motion(base)),
        ]
    cases.append((
        "no-base",
        {
            "totals": {"endpoints": 2},
            "protocol_counts": {"S3": 1, "SMTP-STARTTLS": 1},
            "assessable_endpoint_count": 0,
            "dar_storage_unencrypted_count": 1,
        },
    ))
    return cases


@pytest.mark.parametrize("label,evidence", _ladder_cases(), ids=[c[0] for c in _ladder_cases()])
def test_scorer_rollup_keys_make_the_equation_true(label: str, evidence: Dict[str, Any]) -> None:
    result = compute_readiness_score(evidence)
    computed = result["computed_score"]
    rollup_sum = result["rollup_sum"]
    divisor = result["score_divisor"]
    assert isinstance(computed, int), f"{label}: computed_score missing: {result}"
    assert isinstance(rollup_sum, (int, float)), f"{label}: rollup_sum missing: {result}"

    match = _COMPUTED_RE.search(result.get("rating_cap_reason") or "")
    model_precap = int(match.group(1)) if match else result["score"]
    assert computed == model_precap, (
        f"{label}: computed_score {computed} != the model's own pre-cap {model_precap}"
    )
    assert int(round(rollup_sum / divisor)) == computed, (
        f"{label}: {rollup_sum} / {divisor} = {rollup_sum / divisor:.3f} does not "
        f"round to computed_score {computed}"
    )
    # The rendered numerator is printed with one decimal; that printed value
    # must divide to the same number.
    assert round(rollup_sum, 1) == rollup_sum, f"{label}: rollup_sum {rollup_sum} not 1-dp"
    # What every surface prints: the helpers read the structured keys.
    numerator = rollup_sum_of(result, _raw_sum(result))
    assert numerator == rollup_sum
    assert rollup_computed_score(numerator, divisor, computed_score_of(result)) == computed


def test_intelligence_json_carries_the_rollup_keys(tmp_path) -> None:
    """intelligence-{stamp}.json lets a consumer check the rollup (188 WR-07).

    Under neutral entry the subscore sum ÷ score_divisor is no longer the
    headline, so without `rollup_sum` and `computed_score` a JSON consumer
    could not verify the arithmetic every other surface prints.
    """
    import glob  # noqa: PLC0415
    import json  # noqa: PLC0415

    from quirk.reports.writer import write_reports  # noqa: PLC0415
    from tests.test_confidence_formula_version_surfaces import (  # noqa: PLC0415
        _endpoints_fixture,
        _make_cfg,
    )

    write_reports(_make_cfg(str(tmp_path)), _endpoints_fixture(), [])
    intel_files = glob.glob(str(tmp_path / "intelligence-*.json"))
    assert intel_files
    with open(intel_files[0], "r", encoding="utf-8") as f:
        score = json.load(f)["score"]
    assert "computed_score" in score and "rollup_sum" in score, sorted(score)
    assert isinstance(score["computed_score"], int)
    assert int(round(score["rollup_sum"] / score["score_divisor"])) == score["computed_score"]
