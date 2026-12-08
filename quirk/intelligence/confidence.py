from __future__ import annotations

import logging
from typing import Any, Dict, Mapping

CONFIDENCE_WEIGHTS: Dict[str, float] = {
    "coverage_ratio": 0.35,
    "scan_error_ratio": 0.30,
    "unknown_ratio": 0.15,
    "tls_enum_coverage_ratio": 0.20,
}

# Phase 184.1 SCORE-01: identifies which scoring formula produced a given
# compute_confidence() result. A report/API payload missing this key predates
# Phase 184.1 (the old tls_count-plus-ssh_count coverage formula). Deliberately
# separate from the three drifting intelligence_version values in config.py,
# jobs.py, and reports/writer.py — none of those answer "which formula" (D-12).
# 2.2.0 (Phase 245 SCORE-12): the high-error-rate ceiling reads
# evidence probe_error.rate (probe failures, not coverage-skip rows) and falls
# back to scan_error.rate for evidence written before schema 1.5.0.
# 2.3.0 (5.30.1): Phase 247 changed the ceiling's input for the same stored
# rows: an invalid_input config refusal no longer counts toward probe_error, and
# an all-targets broker sslyze API error counts once instead of per row plus the
# advisory. Post-247 confidences are therefore stamped 2.3.0. EVIDENCE_SCHEMA_VERSION
# stays 1.6.0 because the evidence summary keeps the same keys and shape.
# 2.4.0 (Phase 257 SCORE-15): scan_error {count, rate} excludes ADVISORY/CLOSED
# rows and divides by assessable_endpoint_count, so the 0.30 scan-error factor
# re-derives for stored scans. Phase 257 SCORE-20 (same version, no second
# bump in the phase): the PQC probe's extra TLS row leaves the
# tls_enum_coverage_ratio denominator and the coverage counters, so the 0.20
# TLS-enumeration factor and the coverage factor re-derive too.
CONFIDENCE_FORMULA_VERSION = "2.4.0"

# Phase 240 SCORE-11: CLOSED rows leave the coverage denominator, so a scan whose
# probes mostly failed (scan_error rate above 0.5) kept full coverage points and
# still read as MEDIUM/HIGH confidence. The rate definition is unchanged (D-01/D-03);
# the ceiling is additive: above the threshold the score is capped at 59.
HIGH_ERROR_RATE_THRESHOLD = 0.5
HIGH_ERROR_RATE_CEILING = 59

_LOGGER = logging.getLogger(__name__)
_KNOWN_CONFIDENCE_KEYS = frozenset(CONFIDENCE_WEIGHTS.keys())


def _as_int(v: Any) -> int:
    try:
        return int(v)
    except Exception:
        return 0


def _as_float(v: Any) -> float:
    try:
        return float(v)
    except Exception:
        return 0.0


def _clamp(v: float, lo: float, hi: float) -> float:
    return min(hi, max(lo, v))


def _rating(score: int) -> str:
    if score >= 85:
        return "HIGH"
    if score >= 65:
        return "MEDIUM"
    if score >= 40:
        return "LOW"
    return "VERY_LOW"


def _ceiling_entry(
    applied: bool, uncapped_score: int, rate: float, rate_source: str
) -> Dict[str, Any]:
    # Phase 245 SCORE-12: rate and rate_source keep a capped score explainable
    # from the report itself.
    return {
        "applied": applied,
        "threshold": HIGH_ERROR_RATE_THRESHOLD,
        "ceiling": HIGH_ERROR_RATE_CEILING,
        "uncapped_score": uncapped_score,
        "rate": round(rate, 4),
        "rate_source": rate_source,
    }


def compute_confidence(
    evidence: Mapping[str, Any],
    *,
    weights: Mapping[str, float] | None = None,
) -> Dict[str, Any]:
    w = dict(CONFIDENCE_WEIGHTS)
    if weights:
        # D-09 / WR-13 Phase 73: clamp + fail-loud on non-numeric; WARN on unknown key.
        for key, value in weights.items():
            try:
                num = float(value)
            except (TypeError, ValueError):
                raise ValueError(
                    f"Confidence override {key!r} must be numeric in [0.0, 1.0], got {value!r}"
                )
            w[key] = max(0.0, min(1.0, num))
            if key not in _KNOWN_CONFIDENCE_KEYS:
                _LOGGER.warning(
                    "Unknown confidence override key %r — forward-compat (Phase 73 / D-09)",
                    key,
                )

    totals = evidence.get("totals", {}) if isinstance(evidence.get("totals", {}), Mapping) else {}
    protocol_counts = evidence.get("protocol_counts", {}) if isinstance(evidence.get("protocol_counts", {}), Mapping) else {}
    scan_error = evidence.get("scan_error", {}) if isinstance(evidence.get("scan_error", {}), Mapping) else {}

    endpoints = max(0, _as_int(totals.get("endpoints", 0)))
    tls_count = max(0, _as_int(protocol_counts.get("TLS", 0)))
    ssh_count = max(0, _as_int(protocol_counts.get("SSH", 0)))
    unknown_count = max(0, _as_int(protocol_counts.get("UNKNOWN", 0)))
    assessed_crypto_count = max(0, _as_int(evidence.get("assessed_crypto_count", 0)))
    assessable_endpoints = max(0, _as_int(evidence.get("assessable_endpoint_count", 0)))

    scan_error_ratio = _clamp(_as_float(scan_error.get("rate", 0.0)), 0.0, 1.0)

    # Phase 245 SCORE-12 (D-05/D-07): the ceiling counts probe failures, not
    # coverage-skip rows. Evidence without probe_error (schema < 1.5.0) falls
    # back to scan_error.rate, so old scans read exactly as 2.1.0 did. The
    # scan_error_ratio factor below is unchanged.
    probe = evidence.get("probe_error")
    if isinstance(probe, Mapping) and "rate" in probe:
        ceiling_rate = _clamp(_as_float(probe.get("rate")), 0.0, 1.0)
        rate_source = "probe_error"
    else:
        ceiling_rate = scan_error_ratio
        rate_source = "scan_error"

    if endpoints == 0:
        return {
            "confidence_score": 0,
            "confidence_rating": "NO_DATA",
            "confidence_formula_version": CONFIDENCE_FORMULA_VERSION,
            "factor_breakdown": {
                "coverage_ratio": {"value": 0.0, "weight": w["coverage_ratio"], "points": 0.0},
                "scan_error_ratio": {"value": 0.0, "weight": w["scan_error_ratio"], "points": 0.0},
                "unknown_ratio": {"value": 0.0, "weight": w["unknown_ratio"], "points": 0.0},
                "tls_enum_coverage_ratio": {"value": 0.0, "weight": w["tls_enum_coverage_ratio"], "points": 0.0},
                "high_error_rate_ceiling": _ceiling_entry(False, 0, 0.0, rate_source),
            },
        }

    # D-10: a second, independent degenerate-denominator case the original
    # `endpoints == 0` short-circuit above cannot see. ADVISORY/CLOSED exclusion
    # (_NON_ASSET_PROTOCOLS, evidence.py) can drive assessable_endpoint_count to 0
    # while totals.endpoints > 0 — e.g. a port sweep that found nothing open plus
    # one advisory. Awarding up to 35 coverage points for a scan that assessed
    # nothing is the same phantom-points defect the CR-01 guard below exists to
    # prevent, so this reuses the NO_DATA shape rather than computing a partial score.
    if assessable_endpoints == 0:
        return {
            "confidence_score": 0,
            "confidence_rating": "NO_DATA",
            "confidence_formula_version": CONFIDENCE_FORMULA_VERSION,
            "factor_breakdown": {
                "coverage_ratio": {"value": 0.0, "weight": w["coverage_ratio"], "points": 0.0},
                "scan_error_ratio": {"value": 0.0, "weight": w["scan_error_ratio"], "points": 0.0},
                "unknown_ratio": {"value": 0.0, "weight": w["unknown_ratio"], "points": 0.0},
                "tls_enum_coverage_ratio": {"value": 0.0, "weight": w["tls_enum_coverage_ratio"], "points": 0.0},
                "high_error_rate_ceiling": _ceiling_entry(False, 0, 0.0, rate_source),
            },
        }

    # CR-02: coverage_ratio used to count protocol composition (tls_count plus ssh_count),
    # not assessment success, so every non-TLS/SSH crypto endpoint QUIRK successfully
    # assessed (SMTP-STARTTLS, IMAPS, POP3S, etc.) silently lowered the client's
    # confidence rating even though those endpoints were fully assessed.
    # The numerator and denominator are now emitted by build_evidence_summary, which
    # sees the raw ep.protocol string before _PROTOCOL_KEYS filtering, so the six
    # email/STARTTLS protocols protocol_counts is blind to are counted correctly here.
    # ADVISORY and CLOSED are non-assets and leave the denominator per D-06/D-07;
    # UNKNOWN and scan_error rows leave the numerator but stay in the denominator per
    # D-05/D-09, deliberately overlapping the separate unknown_ratio/scan_error_ratio
    # penalties below — one failed probe costs the score twice, by design.
    coverage_ratio = _clamp(assessed_crypto_count / assessable_endpoints, 0.0, 1.0)
    unknown_ratio = _clamp(unknown_count / endpoints, 0.0, 1.0)

    tls_enum_coverage_ratio = _as_float(evidence.get("tls_enum_coverage_ratio", -1.0))
    if tls_enum_coverage_ratio < 0.0:
        tls_enum_coverage_pct = _as_float(evidence.get("tls_enum_coverage_pct", -1.0))
        if tls_enum_coverage_pct >= 0.0:
            tls_enum_coverage_ratio = tls_enum_coverage_pct / 100.0
    if tls_enum_coverage_ratio < 0.0:
        tls_enum_coverage_ratio = 0.0  # no TLS data → no coverage bonus
    tls_enum_coverage_ratio = _clamp(tls_enum_coverage_ratio, 0.0, 1.0)

    points_coverage = 100.0 * w["coverage_ratio"] * coverage_ratio
    points_scan_error = 100.0 * w["scan_error_ratio"] * (1.0 - scan_error_ratio)
    points_unknown = 100.0 * w["unknown_ratio"] * (1.0 - unknown_ratio)
    # CR-01: guard TLS-enum bonus so zero-TLS scans don't earn phantom +20 points.
    # tls_enum_coverage_ratio defaults to 1.0 (vacuously complete) in evidence.py
    # when tls_total == 0; confine the bonus to runs with at least one real TLS endpoint.
    points_tls_enum = (
        100.0 * w["tls_enum_coverage_ratio"] * tls_enum_coverage_ratio
        if tls_count > 0
        else 0.0
    )

    raw_score = int(round(_clamp(points_coverage + points_scan_error + points_unknown + points_tls_enum, 0.0, 100.0)))
    # Phase 240 SCORE-11: strict > on both comparisons; applied means the cap lowered the score.
    ceiling_applied = ceiling_rate > HIGH_ERROR_RATE_THRESHOLD and raw_score > HIGH_ERROR_RATE_CEILING
    score = HIGH_ERROR_RATE_CEILING if ceiling_applied else raw_score
    rating = _rating(score)

    return {
        "confidence_score": score,
        "confidence_rating": rating,
        "confidence_formula_version": CONFIDENCE_FORMULA_VERSION,
        "factor_breakdown": {
            "coverage_ratio": {
                "value": round(coverage_ratio, 4),
                "weight": round(w["coverage_ratio"], 4),
                "points": round(points_coverage, 2),
            },
            "scan_error_ratio": {
                "value": round(scan_error_ratio, 4),
                "weight": round(w["scan_error_ratio"], 4),
                "points": round(points_scan_error, 2),
            },
            "unknown_ratio": {
                "value": round(unknown_ratio, 4),
                "weight": round(w["unknown_ratio"], 4),
                "points": round(points_unknown, 2),
            },
            "tls_enum_coverage_ratio": {
                "value": round(tls_enum_coverage_ratio, 4),
                "weight": round(w["tls_enum_coverage_ratio"], 4),
                "points": round(points_tls_enum, 2),
            },
            "high_error_rate_ceiling": _ceiling_entry(ceiling_applied, raw_score, ceiling_rate, rate_source),
        },
    }
