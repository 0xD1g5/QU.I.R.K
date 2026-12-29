"""Phase 258 D-12 / A-01 / D-13 — an open MEDIUM finding limits the score to 95.

Ledger row ``261207-score-reaches-100-with-open-medium-and-partial-domains``:
one plain RSA-2048 leaf from an untrusted CA plus one hybrid post-quantum KEX
row scored 100 EXCELLENT with two open MEDIUM findings, on both the report and
the dashboard pipelines. The only ceiling that applied was the no-PQC-KEX one,
and the hybrid row lifted it; the consequence ceiling counts CRITICAL and HIGH
only, so a MEDIUM never capped anything.

D-12 (locked): a scan with at least one open MEDIUM finding cannot score above
95, which is still EXCELLENT. A-01 makes that a CLAMP, ``min(score, 95)``,
applied after the existing compressing ceilings and before the band is derived.
It is deliberately not a compression: compressing [0, 100] onto [0, 95] would
move every hybrid-KEX estate with a MEDIUM and drop a computed 85-89 from
EXCELLENT to GOOD, which D-12's "(still EXCELLENT)" rules out. The reason is
disclosed only when the clamp actually lowered the number.

D-13: SCORING_VERSION is 4.1 (257 SCORE-24, 257 SCORE-15 and this ceiling)
(Phase 271 D-10 moved it to 4.2, Phase 278 D-22 to 4.3; the exact value is pinned in
tests/test_scoring_version_278.py).

Mutations (recorded in 258-02-SUMMARY.md): M1 remove the clamp, M2 clamp even
when MEDIUM == 0, M3 show the reason when the clamp did not lower the score.
Each turns at least one test here red.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from quirk.intelligence.scoring import (
    SCORING_VERSION,
    SCORING_VERSION_NOTE,
    compute_readiness_score,
)
from quirk.score_strings import MEDIUM_CEILING, MEDIUM_CEILING_REASON_TEMPLATE
from quirk.severity_bands import BAND_THRESHOLDS
from tests.test_score_properties import _r1_pristine_pqc_ready

REPO_ROOT = Path(__file__).resolve().parent.parent
SCORE_STRINGS_JSON = REPO_ROOT / "src" / "dashboard" / "src" / "lib" / "score-strings.json"


def _pristine_with_medium(count: int):
    """R1 (computes 100: hybrid KEX everywhere, nothing above INFO) plus
    ``count`` open MEDIUM findings, which feed no subscore driver."""
    ev = _r1_pristine_pqc_ready()
    ev["finding_severity_counts"]["MEDIUM"] = count
    return ev


def test_medium_ceiling_constant_is_95_and_inside_excellent():
    assert MEDIUM_CEILING == 95
    assert MEDIUM_CEILING >= BAND_THRESHOLDS["EXCELLENT"]


def test_computed_100_with_two_mediums_is_clamped_to_95():
    result = compute_readiness_score(_pristine_with_medium(2))
    assert result["computed_score"] == 100
    assert result["score"] == 95
    assert result["rating"] == "EXCELLENT"
    assert result["rating_cap_reason"] == (
        "2 open MEDIUM findings — score limited to 95 (computed 100)"
    )


def test_one_medium_uses_the_singular():
    result = compute_readiness_score(_pristine_with_medium(1))
    assert result["score"] == 95
    assert result["rating_cap_reason"].startswith(
        "1 open MEDIUM finding — score limited to 95"
    )


def test_no_medium_no_clamp():
    result = compute_readiness_score(_pristine_with_medium(0))
    assert result["score"] == 100
    assert result["rating"] == "EXCELLENT"
    assert result["rating_cap_reason"] is None


def test_computed_at_or_below_95_keeps_its_number_and_no_medium_reason():
    ev = _pristine_with_medium(3)
    ev["plaintext_http_count"] = 3  # computes 93 on this estate
    result = compute_readiness_score(ev)
    assert result["computed_score"] <= MEDIUM_CEILING
    assert result["score"] == result["computed_score"]
    assert result["rating"] == "EXCELLENT"
    assert result["rating_cap_reason"] is None


def test_high_ceiling_still_binds_and_its_reason_is_unchanged():
    ev = _pristine_with_medium(3)
    ev["finding_severity_counts"]["HIGH"] = 1
    result = compute_readiness_score(ev)
    assert result["score"] == 69
    assert result["rating_cap_reason"] == (
        "1 open HIGH finding — score limited to 69 (computed 100)"
    )
    assert "MEDIUM" not in result["rating_cap_reason"]


def test_reason_is_formatted_from_the_shared_template():
    result = compute_readiness_score(_pristine_with_medium(4))
    expected = MEDIUM_CEILING_REASON_TEMPLATE.format(
        count=4, plural="s", ceiling=MEDIUM_CEILING
    )
    assert result["rating_cap_reason"] == f"{expected} (computed 100)"


def test_score_strings_json_carries_the_template():
    payload = json.loads(SCORE_STRINGS_JSON.read_text(encoding="utf-8"))
    assert payload["medium_ceiling_reason_template"] == MEDIUM_CEILING_REASON_TEMPLATE


def _o3_rows():
    from quirk.models import CryptoEndpoint

    leaf = CryptoEndpoint(
        id=39444, host="h.example", port=39444, protocol="TLS",
        tls_version="TLSv1.3", cipher_suite="TLS_AES_256_GCM_SHA384",
        tls_supported_versions="TLSv1.3", cert_pubkey_alg="RSA",
        cert_pubkey_size=2048, cert_sig_alg="sha256",
        cert_subject="CN=h.example", cert_issuer="CN=oqstest CA",
        cert_not_before=datetime(2026, 6, 1), cert_not_after=datetime(2027, 6, 1),
        chain_verified=False,
    )
    hybrid = CryptoEndpoint(
        id=39445, host="h.example", port=39444, protocol="TLS",
        cipher_suite="X25519MLKEM768",
        service_detail="pqc-hybrid-detected|group=X25519MLKEM768",
    )
    return [leaf, hybrid]


@pytest.mark.parametrize("pipeline", ["report", "dashboard"])
def test_261207_reproduction_now_scores_95(pipeline):
    from quirk.intelligence.evidence import build_evidence_summary

    if pipeline == "report":
        from quirk.engine.findings_evaluator import derive_report_findings as derive
    else:
        from quirk.dashboard.api.finding_derivation import (
            derive_dashboard_scoring_findings as derive,
        )
    rows = _o3_rows()
    evidence = build_evidence_summary(rows, derive(rows), reference_utc=datetime(2026, 12, 6))
    result = compute_readiness_score(evidence)
    assert result["computed_score"] == 100
    assert result["score"] == 95
    assert result["rating"] == "EXCELLENT"
    assert result["rating_cap_reason"].startswith("2 open MEDIUM findings — score limited to 95")


def test_scoring_version_is_4_1():
    """The Phase 258 fact: the MEDIUM ceiling shipped in 4.1, so the version
    is at least 4.1. The exact current value is pinned in
    tests/test_scoring_version_278.py (qualname kept: UAT-cited)."""
    assert tuple(int(x) for x in SCORING_VERSION.split(".")) >= (4, 1)
    assert SCORING_VERSION_NOTE.startswith(
        f"scoring v{SCORING_VERSION} — not comparable with v")
