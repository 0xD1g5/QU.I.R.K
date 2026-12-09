"""Phase 258 CAL-05 D-10 / A-04: the one closure-refusal sentence builder.

Moved from quirk/reports/writer.py (Phase 181 SURF-01/SURF-02) so the report,
which builds the refusal from the pipeline's closure counters, and the
dashboard Roadmap, which reads the persisted ``scan_closure_state.reason_key``,
print byte-identical text. writer.py re-exports ``_SCAN_LEVEL_REFUSAL_KEYS``,
``_REFUSAL_AXIS`` and ``_closure_refusal_from_counters`` from here.

Imports only the stdlib, sqlalchemy (through quirk.models) and quirk.models:
no web framework, no dashboard or report package.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from quirk.models import ScanClosureState

# D-10: shown for a scan with fingerprints but no stored closure record.
CLOSURE_NOT_RECORDED = "Closure state was not recorded for this scan."

# Phase 181 SURF-01: these five closure_counters keys are set to 1 for the
# WHOLE scan when comparability fails (no prior scan, missing/version-gapped
# signature, missing target-set digest, or scope mismatch) — see
# quirk/intelligence/closure.py::COMPARABILITY_REASONS / compute_closure.
# `refused_probe` and `refused_absent_endpoint` are deliberately NOT included
# here: those are per-item increments that already resolve to `not_observed`
# (published as IN_TRIAGE), not scan-level refusals.
_SCAN_LEVEL_REFUSAL_KEYS: tuple = (
    "refused_no_prior",
    "refused_missing_signature",
    "refused_signature_version_gap",
    "refused_missing_target_set_digest",
    "refused_scope_mismatch",
)

# Phase 181 Plan 05 (SURF-02): one axis phrase per _SCAN_LEVEL_REFUSAL_KEYS
# entry, naming the dimension that differed. Adding a sixth scan-level
# refusal reason to quirk/intelligence/closure.py::_COUNTER_KEYS requires a
# phrase here — Plan 181-02's parametrized
# test_refusal_names_the_differing_axis will fail loudly if one is missing,
# rather than the report silently rendering an empty axis.
_REFUSAL_AXIS: Dict[str, str] = {
    "refused_no_prior": "no comparable prior scan exists",
    "refused_missing_signature": (
        "a scope signature is missing on one side of the comparison"
    ),
    "refused_signature_version_gap": (
        "the scope signature version differs between the two scans"
    ),
    "refused_missing_target_set_digest": "the target-set digest is absent",
    "refused_scope_mismatch": "scan scope differs from the prior scan",
}


def _refusal(key: str) -> dict:
    axis = _REFUSAL_AXIS[key]
    return {
        "refused": True,
        "reason_key": key,
        "axis": axis,
        "statement": f"Closure not computed: {axis}.",
    }


def closure_refusal_from_counters(closure_counters: Optional[Dict[str, Any]]) -> dict:
    """Phase 181 Plan 05 (SURF-02): build the closure-refusal disclosure from the
    pipeline's already-computed `closure_counters` — NEVER from a second
    comparability evaluation. writer.py must never call `scans_are_comparable`
    or `compute_closure`; a second derivation could diverge from the one the
    pipeline already computed, which is the defect class this milestone has
    corrected repeatedly.

    Returns `{}` when `closure_counters` is falsy, or when none of the five
    `_SCAN_LEVEL_REFUSAL_KEYS` counters are non-zero (per-item refusals such
    as `refused_probe` already resolve to `not_observed` and are not a
    scan-level refusal). Otherwise resolves the FIRST non-zero scan-level key
    in `_SCAN_LEVEL_REFUSAL_KEYS` order and returns
    `{"refused": True, "reason_key": <key>, "axis": <phrase>, "statement": <sentence>}`
    where the sentence is built here, in exactly one place, so it cannot
    drift between the three renderers that will print it verbatim (Plan
    181-06).
    """
    if not closure_counters:
        return {}

    for key in _SCAN_LEVEL_REFUSAL_KEYS:
        if closure_counters.get(key):
            return _refusal(key)

    return {}


def closure_refusal_from_reason_key(reason_key: Optional[str]) -> dict:
    """Phase 258 D-10: the same disclosure from a persisted scan-level reason key.

    ``None`` (closure ran comparably) and any key that is not a scan-level
    refusal return ``{}``; this never invents a sentence.
    """
    if not reason_key or reason_key not in _REFUSAL_AXIS:
        return {}
    return _refusal(reason_key)


def record_closure_state(session, scan_run_id: str, reason_key: Optional[str]) -> ScanClosureState:
    """Phase 258 D-10 / A-04: upsert this scan's closure outcome.

    ``reason_key`` is the scan-level refusal key, or None when closure ran
    comparably. The caller's session commits; this function never does.
    """
    row = session.get(ScanClosureState, scan_run_id)
    if row is None:
        row = ScanClosureState(scan_run_id=scan_run_id)
        session.add(row)
    row.reason_key = reason_key
    row.computed_at = datetime.now(timezone.utc)
    return row
