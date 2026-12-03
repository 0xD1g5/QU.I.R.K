"""Phase 247 plan 03 (SCORE-14, D-11/D-13/D-14/D-20): config refusals are advisory-only.

Classifier-level nodes; plan 247-06 extends this file with scanner-level nodes.
Drives the real run_scan classifier with a real _PhaseRecorder.
"""
from __future__ import annotations

import run_scan
from quirk.intelligence import evidence, trends
from quirk.scanner import target_outcome as to
from quirk.scanner.target_outcome import (
    OUTCOME_ANSWERED, OUTCOME_INVALID_CONFIG, OUTCOME_UNREACHABLE,
    TargetOutcomes,
)

LABEL = "x_scanner"


def _run(outcomes, rows=None, eps=None):
    rec = run_scan._PhaseRecorder()
    eps = [] if eps is None else eps
    rows = [] if rows is None else rows
    result = run_scan._classify_connector_outcomes(LABEL, outcomes, rows, eps, rec)
    return result, rec, eps, rows


def _advisories(eps):
    return [e for e in eps if e.protocol == "ADVISORY"]


def _errors(eps):
    return [e for e in eps if e.protocol == "ERROR"]


def _probe_error(eps):
    return evidence.build_evidence_summary(eps, [])["probe_error"]["count"]


def _weight(eps):
    return sum(trends._error_weight(e) for e in eps)


def test_vocabulary_wiring():
    assert "invalid_input" in to.ADVISORY_ONLY_ERROR_CATEGORIES
    assert to.OUTCOME_TO_SKIP_REASON["invalid_config"] == "invalid-config"
    assert to.SKIP_REASON_TO_ADVISORY_CATEGORY["invalid-config"] == "invalid_input"
    from quirk.models import SCAN_PHASE_SKIP_REASONS
    assert "invalid-config" in SCAN_PHASE_SKIP_REASONS
    assert run_scan._COVERAGE_PRIORITY[-1] == OUTCOME_INVALID_CONFIG


def test_all_invalid_config_is_named_advisory_only_skip():
    o = TargetOutcomes(["bad-1", "bad-2"])
    for t in o.expected:
        o.record(t, OUTCOME_INVALID_CONFIG, "malformed entry")
    result, rec, eps, _ = _run(o)
    assert result is run_scan._PHASE_SKIPPED
    assert rec._pending_reason == "invalid-config"
    adv = _advisories(eps)
    assert len(adv) == 1
    assert adv[0].scan_error_category == "invalid_input"
    assert adv[0].scan_error.startswith(
        "2 of 2 targets were refused as invalid configuration"
    )
    assert "bad-1" in adv[0].scan_error and "bad-2" in adv[0].scan_error
    assert _probe_error(eps) == 0
    assert _weight(eps) == 0


def test_outage_plus_bad_entry_still_reads_as_outage():
    o = TargetOutcomes(["t1", "t2"])
    o.record("t1", OUTCOME_UNREACHABLE, "timeout")
    o.record("t2", OUTCOME_INVALID_CONFIG, "malformed entry")
    result, rec, eps, _ = _run(o)
    assert result is run_scan._PHASE_SKIPPED
    assert rec._pending_reason == "failed"
    adv = _advisories(eps)
    assert len(adv) == 1
    assert adv[0].scan_error_category == "targets_unreachable"
    assert adv[0].scan_error.startswith("1 of 1 targets did not answer")
    assert "refused as invalid configuration" in adv[0].scan_error
    assert "t2" in adv[0].scan_error
    rows = [e for e in _errors(eps) if e.host == "t2"]
    assert len(rows) == 1
    assert rows[0].scan_error_category == "invalid_input"
    assert "t2" in rows[0].scan_error
    assert _probe_error(eps) >= 1

    # Trends weight equals the same scan without the bad entry.
    o2 = TargetOutcomes(["t1"])
    o2.record("t1", OUTCOME_UNREACHABLE, "timeout")
    _, _, eps2, _ = _run(o2)
    assert _weight(eps) == _weight(eps2)
    assert _probe_error(eps) == _probe_error(eps2)


def test_ran_phase_config_refusal_is_invalid_input_row():
    o = TargetOutcomes(["t1", "t2"])
    o.record("t1", OUTCOME_ANSWERED)
    o.record("t2", OUTCOME_INVALID_CONFIG, "malformed entry")
    result, rec, eps, rows = _run(o, rows=["R"])
    assert result is rows
    errs = _errors(eps)
    assert len(errs) == 1 and errs[0].host == "t2"
    assert errs[0].scan_error_category == "invalid_input"
    assert _probe_error(eps) == 0
    assert _weight(eps) == 0


def test_ran_phase_unreachable_stays_target_unanswered():
    o = TargetOutcomes(["t1", "t2"])
    o.record("t1", OUTCOME_ANSWERED)
    o.record("t2", OUTCOME_UNREACHABLE, "timeout")
    _, _, eps, _ = _run(o, rows=["R"])
    errs = _errors(eps)
    assert len(errs) == 1
    assert errs[0].scan_error_category == "target_unanswered"


def test_per_target_config_fact_outranks_network_fact():
    o = TargetOutcomes(["t1"])
    o.record("t1", OUTCOME_UNREACHABLE, "timeout")
    o.record("t1", OUTCOME_INVALID_CONFIG, "malformed entry")
    (res,) = o.resolved()
    assert res.kind == OUTCOME_INVALID_CONFIG
