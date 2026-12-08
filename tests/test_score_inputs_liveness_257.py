"""Phase 257 SCORE-15 (D-12..D-15): liveness, closed-port and advisory rows
are not scanned assets, so they never lower the readiness score and the
liveness pre-pass rows are never findings.

D-12: ``build_evidence_summary`` counts ``scan_error`` only for rows whose
protocol is not in ``_NON_ASSET_PROTOCOLS`` (ADVISORY, CLOSED), the same rule
the coverage counters use, and ``scan_error.rate`` divides by
``assessable_endpoint_count``. ``probe_error`` (confidence) is unchanged.
D-13: ``liveness_skip`` and ``privilege_fallback`` ADVISORY rows yield no
finding on either surface (``scan_error_findings`` is shared, Phase 256 D-15).
D-14: the old-OpenSSL PQC advisory row (protocol ADVISORY) stops costing a
scan-error penalty. Since 257-07 (SCORE-19 D-23) it no longer turns on
``pqc_hybrid_endpoint_count`` either, so its score-identity leg runs on the
plain (no-PQC) base like every other kind. One extra leg keeps all kinds on a
base with a genuine hybrid observation, so the PQC-lifted band is covered too.

Interpretation of D-15 (a): the ladder builders in
``tests/test_score_properties.py`` (R2/R3/R4) return EVIDENCE DICTS, not rows,
so the row-level identity runs on row estates (a two-row TLS estate plus three
``FAMILY_ROWS`` families) through both derivers, and the rungs are checked by
merging the evidence the added rows contribute on their own (scan_error count
0) into each rung and asserting the rung's score is unchanged.

Mutations recorded in 257-01-SUMMARY.md: M1 drop the ``_NON_ASSET_PROTOCOLS``
gate (the identity and count tests go red), M2 drop the D-13 early return (the
no_finding tests go red), M3 revert the rate denominator (the rate test goes
red).
"""
from __future__ import annotations

import pytest

from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.scoring import compute_readiness_score
from quirk.scanner.broker_scanner import build_unreached_target_advisories
from tests.fixtures.divergence_rows import FAMILY_ROWS, _ep, _fam_host, _tls
from tests.test_score_properties import (
    _r2_well_run_no_pqc,
    _r3_typical_enterprise,
    _r4_neglected,
)

DERIVERS = {
    "report": derive_report_findings,
    "dashboard": derive_dashboard_scoring_findings,
}

_BASE_FAMILIES = ("weak_cipher", "rsa_1024", "kerberos_rc4")
_LIVENESS_HOSTS = tuple("10.257.1.%d" % i for i in range(1, 11))
_PREPASS_HOST = "liveness-prepass"


# --------------------------------------------------------------------------
# Row builders (shapes copied from the writers in run_scan.py and
# broker_scanner.build_unreached_target_advisories)
# --------------------------------------------------------------------------

def _liveness_skip_rows():
    return [_ep(h, port=0, protocol="ADVISORY",
                scan_error="liveness pre-pass: no response",
                scan_error_category="liveness_skip")
            for h in _LIVENESS_HOSTS]


def _privilege_fallback_rows():
    return [_ep(_PREPASS_HOST, port=0, protocol="ADVISORY",
                scan_error=("liveness pre-pass SYN probe may have degraded to "
                            "TCP connect (no raw-socket privileges)"),
                scan_error_category="privilege_fallback")]


def _closed_rows():
    return [_ep("10.257.2.%d" % (i // 2 + 1), port=8000 + i, protocol="CLOSED",
                scan_error="TIMEOUT" if i % 2 else "REFUSED")
            for i in range(20)]


def _unreached_broker_rows():
    rows = build_unreached_target_advisories([("10.257.3.1", 9093)], [])
    assert len(rows) == 1
    return rows


def _connector_outage_rows():
    return [_ep("10.257.4.1", port=0, protocol="ADVISORY",
                scan_error="db: no target answered",
                scan_error_category="targets_unreachable")]


def _old_openssl_rows():
    return [_ep("10.257.5.1", port=443, protocol="ADVISORY",
                scan_error=("PQC-hybrid detection requires host OpenSSL >= 3.5 "
                            "/ OQS-compiled tooling"),
                scan_error_category="coverage_gap",
                service_detail="pqc-hybrid-detected|advisory=openssl-too-old")]


ADDED = {
    "liveness_skip": _liveness_skip_rows,
    "privilege_fallback": _privilege_fallback_rows,
    "closed": _closed_rows,
    "unreached_broker": _unreached_broker_rows,
    "connector_outage": _connector_outage_rows,
    "old_openssl": _old_openssl_rows,
}


def _added_rows(kinds):
    rows = []
    for k in kinds:
        rows.extend(ADDED[k]())
    return rows


def _base_rows(*, with_hybrid=False):
    rows = [_tls(_fam_host(1)), _tls(_fam_host(2))]
    for fam in _BASE_FAMILIES:
        rows.extend(FAMILY_ROWS[fam]())
    if with_hybrid:
        # A genuine hybrid observation (the PQC probe row shape run_scan.py
        # writes), so the old-OpenSSL advisory cannot flip the hybrid switch.
        rows.append(_tls(_fam_host(3), cipher_suite="X25519MLKEM768",
                         service_detail="pqc-hybrid-detected|group=X25519MLKEM768"))
    return rows


def _evaluate(rows, deriver):
    findings = deriver(rows)
    ev = build_evidence_summary(rows, findings)
    return ev, compute_readiness_score(ev, profile=None), findings


def _score_view(score):
    return (score["score"], score["rating"], score["rating_cap_reason"],
            dict(score["subscores"]))


# Every added kind on its own, plus all of them at once on both bases.
# 257-07 (D-23) removed the old-OpenSSL row's hybrid-base workaround.
_CASES = [((k,), False) for k in ADDED] + [
    (tuple(ADDED), False),
    (tuple(ADDED), True),
]


@pytest.mark.parametrize("surface", sorted(DERIVERS))
@pytest.mark.parametrize(
    "kinds,with_hybrid", _CASES,
    ids=["+".join(k) + ("@hybrid" if h else "") for k, h in _CASES])
def test_added_non_asset_rows_leave_score_and_scan_error_identical(
        surface, kinds, with_hybrid):
    deriver = DERIVERS[surface]
    base = _base_rows(with_hybrid=with_hybrid)
    ev_a, score_a, _ = _evaluate(base, deriver)
    ev_b, score_b, _ = _evaluate(
        _base_rows(with_hybrid=with_hybrid) + _added_rows(kinds), deriver)
    assert ev_b["scan_error"]["count"] == ev_a["scan_error"]["count"]
    assert ev_b["scan_error"]["rate"] == ev_a["scan_error"]["rate"]
    assert _score_view(score_b) == _score_view(score_a)


def test_hybrid_base_is_not_vacuous_for_old_openssl():
    """The hybrid base really does hold a hybrid observation, so the
    hybrid-base leg above is not vacuous. That the old-OpenSSL row cannot turn
    the hybrid switch on by itself is proved in
    tests/test_pqc_advisory_not_hybrid_257.py (257-07, D-23)."""
    ev, _, _ = _evaluate(_base_rows(with_hybrid=True), derive_report_findings)
    assert ev["pqc_hybrid_endpoint_count"] == 1


# --------------------------------------------------------------------------
# (a') ladder rungs (evidence dicts)
# --------------------------------------------------------------------------

@pytest.mark.parametrize("rung", [_r2_well_run_no_pqc, _r3_typical_enterprise,
                                  _r4_neglected])
def test_ladder_rungs_unchanged_by_non_asset_rows(rung):
    added = _added_rows(ADDED)
    ev_added = build_evidence_summary(added, [])
    assert ev_added["scan_error"] == {"count": 0, "rate": 0.0}
    base = rung()
    merged = rung()
    merged.setdefault("scan_error", {"count": 0, "rate": 0.0})
    merged["scan_error"] = {
        "count": merged["scan_error"].get("count", 0) + ev_added["scan_error"]["count"],
        "rate": merged["scan_error"].get("rate", 0.0),
    }
    assert _score_view(compute_readiness_score(merged, profile=None)) == \
        _score_view(compute_readiness_score(base, profile=None))


# --------------------------------------------------------------------------
# (b) count and rate
# --------------------------------------------------------------------------

@pytest.mark.parametrize("surface", sorted(DERIVERS))
def test_only_non_asset_error_rows_give_zero_scan_error(surface):
    rows = _added_rows(ADDED)
    ev = build_evidence_summary(rows, DERIVERS[surface](rows))
    assert ev["scan_error"] == {"count": 0, "rate": 0.0}
    assert ev["assessable_endpoint_count"] == 0


def test_probe_error_still_sees_outage_rows():
    """D-12: confidence keeps its input. The outage, unreached-broker and
    liveness_skip rows are not advisory-only, so probe_error still counts them."""
    rows = _added_rows(ADDED)
    ev = build_evidence_summary(rows, [])
    assert ev["probe_error"]["count"] > 0


def test_real_tls_error_counts_over_assessable_rows():
    rows = (_base_rows()
            + [_tls("10.257.6.1", tls_version=None, tls_supported_versions=None,
                    scan_error="TLS_HANDSHAKE_FAILED: boom",
                    tls_blocker_reason="TLS_HANDSHAKE_FAILED")]
            + _added_rows(ADDED))
    ev = build_evidence_summary(rows, [])
    assessable = ev["assessable_endpoint_count"]
    assert assessable == len(_base_rows()) + 1
    assert ev["scan_error"]["count"] == 1
    assert ev["scan_error"]["rate"] == round(1 / assessable, 4)


# --------------------------------------------------------------------------
# (c) no finding for the liveness pre-pass rows (D-13)
# --------------------------------------------------------------------------

@pytest.mark.parametrize("surface", sorted(DERIVERS))
def test_liveness_prepass_rows_no_finding_on_either_surface(surface):
    rows = _base_rows() + _liveness_skip_rows() + _privilege_fallback_rows()
    findings = DERIVERS[surface](rows)
    hosts = {f.get("host") for f in findings}
    assert _PREPASS_HOST not in hosts
    assert not hosts & set(_LIVENESS_HOSTS)


@pytest.mark.parametrize("surface", sorted(DERIVERS))
@pytest.mark.parametrize("kind", ["liveness_skip", "privilege_fallback"])
def test_liveness_prepass_row_alone_no_finding(surface, kind):
    assert DERIVERS[surface](ADDED[kind]()) == []


# Only the two liveness pre-pass categories change (D-13). These are the
# findings each other ADVISORY row produced at 30d5e9e0, checked against that
# tree in 257-01-SUMMARY.md.
_UNCHANGED_ADVISORY_FINDINGS = {
    ("old_openssl", "report"): [("INFO", "Informational protocol observation")],
    ("old_openssl", "dashboard"): [("INFO", "Informational protocol observation")],
    ("connector_outage", "report"): [("INFO", "Connector skipped — no target answered")],
    ("connector_outage", "dashboard"): [],
    ("unreached_broker", "report"): [("INFO", "Informational protocol observation")],
    ("unreached_broker", "dashboard"): [("INFO", "Informational protocol observation")],
}


@pytest.mark.parametrize("kind,surface", sorted(_UNCHANGED_ADVISORY_FINDINGS))
def test_other_advisory_rows_keep_their_findings(kind, surface):
    got = sorted((str(f["severity"]).upper(), f["title"])
                 for f in DERIVERS[surface](ADDED[kind]()))
    assert got == _UNCHANGED_ADVISORY_FINDINGS[(kind, surface)]
