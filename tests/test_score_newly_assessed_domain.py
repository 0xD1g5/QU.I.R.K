"""SCORE-24 (Phase 257): a newly assessed domain enters the headline neutrally.

Until Phase 257 the headline was the plain mean of the assessed 0-25
subscores (Phase 188 exclude-and-rescale). A domain with no evidence was left
out; the first clean row of it then entered at 25/25 and RAISED the headline
(R2 77 -> 78, R3 44 -> 46, R4 22 -> 24 emitted). Phase 234 pinned that step as
deliberate coverage credit. The operator reversed that decision on 2026-12-06
(SCORE-24, ROADMAP Phase 257 criterion 6): knowing more about an estate must
not, on its own, make the estate look better.

The aggregation now anchors on the base. The three endpoint-derived domains
(hygiene, modern_tls, agility_signals) form the base; the anchor ``A`` is the
mean of the assessed base subscores. Each other assessed domain
(identity_trust, data_at_rest, data_in_motion) contributes only its deficit
``min(A, 25 - s_d)``, and the deficits are divided by ``domains_total * 25``:

    computed = max(0, A / 25 * 100 - sum(deficits) / (domains_total * 25) * 100)

That is CONTEXT D-31 as amended by A-01 (operator, 2026-12-08, "variant V";
257-RESEARCH.md F1 and Open Questions (RESOLVED) Q1). D-31's literal formula
divided the deficits by ``domains_assessed``, so a clean new domain diluted the
deficits already present and still raised R3/R4; A-01 divides by all six, which
makes a clean domain exactly neutral, lets a weak one lower the score by its own
deficit, and equals D-31's literal formula whenever all six domains are
assessed. With no base domain assessed the anchor is 25 and the headline is the
raw mean, exactly as before (D-32).

The four properties are pinned below. The measured scores appear in the
assertion messages only, never hard-coded.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict

import pytest

from quirk.intelligence.scoring import _MOTION_PROTOCOL_KEYS, compute_readiness_score
from tests.test_score_properties import (
    _r2_well_run_no_pqc,
    _r3_typical_enterprise,
    _r4_neglected,
)

_RUNGS = [("R2", _r2_well_run_no_pqc), ("R3", _r3_typical_enterprise), ("R4", _r4_neglected)]
_BASE = ("hygiene", "modern_tls", "agility_signals")


def _computed(result: Dict[str, Any]) -> int:
    """The pre-ceiling score: ``computed NN`` from the cap reason, else the score."""
    match = re.search(r"computed (\d+)", result.get("rating_cap_reason") or "")
    return int(match.group(1)) if match else int(result["score"])


def _without_motion(ev: Dict[str, Any]) -> Dict[str, Any]:
    base = copy.deepcopy(ev)
    for key in _MOTION_PROTOCOL_KEYS:
        if key in base["protocol_counts"]:
            base["protocol_counts"][key] = 0
    return base


def _with_clean_motion(base: Dict[str, Any]) -> Dict[str, Any]:
    """The base plus one clean SMTP-STARTTLS row (no motion weakness counter)."""
    with_motion = copy.deepcopy(base)
    with_motion["protocol_counts"]["SMTP-STARTTLS"] = 1
    with_motion["assessable_endpoint_count"] += 1
    assert not any(k.startswith("motion_") for k in with_motion)
    return with_motion


def _with_weak_motion(base: Dict[str, Any]) -> Dict[str, Any]:
    """The same first motion row, but its email TLS offers a weak cipher."""
    weak = _with_clean_motion(base)
    weak["motion_email_weak_cipher_count"] = 1
    return weak


def _assert_rollup_true(result: Dict[str, Any], label: str) -> None:
    """RESEARCH F2 / Q2: the scorer's rollup keys reproduce its own pre-cap value."""
    assert result["computed_score"] == _computed(result), (
        f"{label}: computed_score {result['computed_score']} != the cap reason's "
        f"computed value {_computed(result)}"
    )
    assert int(round(result["rollup_sum"] / result["score_divisor"])) == result["computed_score"], (
        f"{label}: rollup {result['rollup_sum']} / {result['score_divisor']} does not "
        f"round to computed_score {result['computed_score']}"
    )


@pytest.mark.parametrize("rung, builder", _RUNGS)
def test_newly_assessed_clean_domain_is_neutral(rung, builder):
    base = _without_motion(builder())
    with_motion = _with_clean_motion(base)

    before = compute_readiness_score(base)
    after = compute_readiness_score(with_motion)

    assert before["subscores"]["data_in_motion"] is None, (
        f"{rung}: the base must leave data_in_motion unassessed"
    )
    assert after["subscores"]["data_in_motion"] == 25, (
        f"{rung}: one clean SMTP-STARTTLS row scored data_in_motion "
        f"{after['subscores']['data_in_motion']}, expected 25"
    )
    assert after["domains_assessed"] == before["domains_assessed"] + 1

    assert _computed(after) == _computed(before), (
        f"{rung}: a clean newly assessed domain moved the computed score "
        f"{_computed(before)} -> {_computed(after)} (SCORE-24: it must be neutral)"
    )
    assert after["score"] == before["score"], (
        f"{rung}: a clean newly assessed domain moved the headline "
        f"{before['score']} -> {after['score']} (SCORE-24: it must be neutral)"
    )
    _assert_rollup_true(before, f"{rung} base")
    _assert_rollup_true(after, f"{rung} +clean motion")


@pytest.mark.parametrize("rung, builder", _RUNGS)
def test_newly_assessed_weak_domain_lowers(rung, builder):
    base = _without_motion(builder())
    weak = _with_weak_motion(base)

    before = compute_readiness_score(base)
    after = compute_readiness_score(weak)

    assert after["subscores"]["data_in_motion"] is not None
    assert after["subscores"]["data_in_motion"] < 25, (
        f"{rung}: the weak motion row must score below 25 to test anything"
    )
    assert _computed(after) < _computed(before), (
        f"{rung}: a weak first motion row (subscore "
        f"{after['subscores']['data_in_motion']}) did not lower the computed score "
        f"({_computed(before)} -> {_computed(after)})"
    )
    assert after["score"] <= before["score"], (
        f"{rung}: a weak first motion row raised the headline "
        f"{before['score']} -> {after['score']}"
    )
    _assert_rollup_true(after, f"{rung} +weak motion")


def test_no_base_domain_keeps_the_raw_mean():
    """D-32: with no base domain assessed there is no anchor; the raw mean stands."""
    evidence = {
        "totals": {"endpoints": 2},
        "protocol_counts": {"S3": 1, "SMTP-STARTTLS": 1},
        "assessable_endpoint_count": 0,
        "dar_storage_unencrypted_count": 1,
    }
    result = compute_readiness_score(evidence)
    subs = result["subscores"]

    assert all(subs[k] is None for k in _BASE), f"base unexpectedly assessed: {subs}"
    assessed = [v for v in subs.values() if v is not None]
    assert len(assessed) == result["domains_assessed"] == 2
    assert subs["data_at_rest"] < 25, "the fixture needs a non-base deficit"

    raw_mean = int(round(sum(assessed) / (len(assessed) * 25) * 100))
    assert result["computed_score"] == _computed(result) == raw_mean, (
        f"no-base estate: computed {result['computed_score']}, raw mean {raw_mean}"
    )
    _assert_rollup_true(result, "no-base")


def test_nothing_assessed_stays_not_assessed():
    result = compute_readiness_score({"totals": {"endpoints": 0}, "protocol_counts": {}})
    assert result["rating"] == "NOT_ASSESSED"
    assert result["score"] is None
    assert result["computed_score"] is None
    assert result["rollup_sum"] is None


def _literal_d31(subscores: Dict[str, Any]) -> float:
    """CONTEXT D-31 exactly as written: deficits divided by domains_assessed."""
    assessed = {k: v for k, v in subscores.items() if v is not None}
    base = [assessed[k] for k in _BASE if k in assessed]
    anchor = sum(base) / len(base)
    contributions = list(base) + [
        max(0.0, anchor - (25 - s)) for k, s in assessed.items() if k not in _BASE
    ]
    return sum(contributions) / (len(assessed) * 25) * 100


@pytest.mark.parametrize("rung, builder", _RUNGS)
def test_all_six_assessed_equals_literal_d31(rung, builder):
    """A-01's divisor equals D-31's whenever every domain is assessed."""
    result = compute_readiness_score(builder())
    assert result["domains_assessed"] == result["domains_total"] == 6, (
        f"{rung}: the unmodified rung must assess all six domains"
    )
    expected = int(round(_literal_d31(result["subscores"])))
    assert result["computed_score"] == expected, (
        f"{rung}: computed {result['computed_score']}, literal D-31 {expected}"
    )
    _assert_rollup_true(result, f"{rung} all six")
