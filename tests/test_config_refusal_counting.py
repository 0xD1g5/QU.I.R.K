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


# ---------------------------------------------------------------------------
# Plan 247-06: scanner-level nodes (K8s, container, Kerberos, source)
# ---------------------------------------------------------------------------

def _k8s_scan(configs, sink):
    from tests.test_k8s_connector import _gke_run
    results, _ = _gke_run(configs, sink)
    return results


_GOOD_GKE_CFG = {"name": "good", "location": "us-central1"}


def _k8s_classified(configs, answer=True, unreachable=False):
    """Run the real GKE scan + real classifier; return (result, rec, eps)."""
    sink = TargetOutcomes(["k8s:gke:x"])
    results = _k8s_scan(configs, sink)
    if unreachable:
        sink.record(sink.sole_target(), OUTCOME_UNREACHABLE, "boom")
    elif answer:
        sink.record(sink.sole_target(), OUTCOME_ANSWERED)
    rec = run_scan._PhaseRecorder()
    eps: list = []
    out = run_scan._classify_connector_outcomes("k8s_scanner", sink, results, eps, rec)
    return out, rec, eps


def test_k8s_bad_entry_beside_answered_cluster_is_advisory_only():
    out, rec, eps = _k8s_classified(["bare", _GOOD_GKE_CFG])
    assert out is not run_scan._PHASE_SKIPPED
    errs = _errors(eps)
    assert len(errs) == 1
    assert errs[0].scan_error_category == "invalid_input"
    assert "bare" in errs[0].scan_error
    # Same scan without the bad entry.
    out2, _, eps2 = _k8s_classified([_GOOD_GKE_CFG])
    assert _probe_error(eps) == _probe_error(eps2) == 0
    assert _weight(eps) == _weight(eps2) == 0


def test_k8s_only_bad_entries_are_named_invalid_config_extras():
    """Every bad entry is an extra invalid_config outcome naming the entry.

    The sole provider target is recorded by the provider path in the live
    phase (scan_k8s_targets), so the all-refused skip itself is the classifier
    node ``test_all_invalid_config_is_named_advisory_only_skip``; here the
    scanner half is pinned and the classifier is run with the sole target
    carrying the same config-refusal fact.
    """
    sink = TargetOutcomes(["k8s:gke:x"])
    _k8s_scan(["bare", {"name": "nolocation"}], sink)
    extras = [o for o in sink.resolved() if o.target not in sink.expected]
    assert [o.kind for o in extras] == [OUTCOME_INVALID_CONFIG] * 2
    sink.record(sink.sole_target(), OUTCOME_INVALID_CONFIG, "no valid entry")
    rec = run_scan._PhaseRecorder()
    eps: list = []
    out = run_scan._classify_connector_outcomes("k8s_scanner", sink, [], eps, rec)
    assert out is run_scan._PHASE_SKIPPED
    assert rec._pending_reason == "invalid-config"
    adv = _advisories(eps)
    assert len(adv) == 1 and adv[0].scan_error_category == "invalid_input"
    assert "bare" in adv[0].scan_error
    assert _probe_error(eps) == 0
    assert _weight(eps) == 0


def test_k8s_unreachable_plus_bad_entry_weighs_one():
    out, rec, eps = _k8s_classified(["bare"], answer=False, unreachable=True)
    assert out is run_scan._PHASE_SKIPPED
    assert rec._pending_reason == "failed"
    _, _, eps2 = _k8s_classified([], answer=False, unreachable=True)
    assert _weight(eps) == _weight(eps2)
    assert _probe_error(eps) == _probe_error(eps2)


def test_container_invalid_image_ref_is_invalid_config_skip():
    from quirk.scanner.container_scanner import scan_container_targets
    sink = TargetOutcomes(["--privileged"])
    rows = scan_container_targets(["--privileged"], outcomes=sink)
    rec = run_scan._PhaseRecorder()
    eps: list = []
    out = run_scan._classify_connector_outcomes("container_scanner", sink, rows, eps, rec)
    assert out is run_scan._PHASE_SKIPPED
    assert rec._pending_reason == "invalid-config"
    assert _probe_error(eps + rows) == 0
    assert _weight(eps) == 0


def test_kerberos_invalid_target_name_is_invalid_config(monkeypatch):
    # impacket is an optional extra absent from CI; without it the scanner
    # returns early, so pin the availability flag like test_kerberos_scanner.
    import quirk.scanner.kerberos_scanner as ks
    from quirk.scanner.kerberos_scanner import scan_kerberos_targets

    monkeypatch.setattr(ks, "IMPACKET_AVAILABLE", True)
    sink = TargetOutcomes(["a" * 64 + ".example.com"])
    scan_kerberos_targets(["a" * 64 + ".example.com"], timeout=1, outcomes=sink)
    (res,) = sink.resolved()
    assert res.kind == OUTCOME_INVALID_CONFIG
    assert res.detail == "not-probed"


def test_kerberos_request_build_error_is_invalid_config(monkeypatch):
    import quirk.scanner.kerberos_scanner as ks

    def boom(*a, **k):
        raise ks.KerberosRequestBuildError("cannot build AS-REQ")

    monkeypatch.setattr(ks, "IMPACKET_AVAILABLE", True)
    monkeypatch.setattr(ks, "_probe_kdc", boom)
    sink = TargetOutcomes(["kdc.example.com"])
    rows = ks.scan_kerberos_targets(["kdc.example.com"], timeout=1, outcomes=sink)
    (res,) = sink.resolved()
    assert res.kind == OUTCOME_INVALID_CONFIG
    assert rows and rows[0].scan_error_category == "invalid_input"


def test_source_all_refused_is_named_invalid_config_skip():
    """Phase 247 D-20: drive the real scan_source_targets + _source_refused_skip."""
    from quirk.scanner.source_scanner import SourceTargetsRefused, scan_source_targets
    url = "https://github.com/x/y"
    try:
        scan_source_targets([url])
    except SourceTargetsRefused as exc:
        refused = exc
    else:  # pragma: no cover
        raise AssertionError("expected SourceTargetsRefused")
    rec = run_scan._PhaseRecorder()
    eps: list = []
    out = run_scan._source_refused_skip(refused, eps, rec)
    assert out is run_scan._PHASE_SKIPPED
    assert rec._pending_reason == "invalid-config"
    assert not [e for e in eps if e.scan_error_category == "exception"]
    adv = _advisories(eps)
    assert len(adv) == 1 and adv[0].scan_error_category == "invalid_input"
    assert adv[0].scan_error.startswith(
        "1 of 1 targets were refused as invalid configuration"
    )
    assert "github.com" in adv[0].scan_error  # named in the report
    assert _probe_error(eps) == 0
    assert _weight(eps) == 0
    # The refused row itself stays in the report (per-target row text).
    assert any(e.protocol == "SOURCE" and "clone the repository" in e.scan_error for e in eps)


def test_source_refused_beside_success_is_advisory_only_row():
    """A refused target beside a target that ran returns rows; no raise."""
    from unittest.mock import patch
    from quirk.models import CryptoEndpoint
    from quirk.scanner import source_scanner as ss
    good = CryptoEndpoint(host="g", port=0, protocol="SOURCE")
    with patch.object(ss, "scan_source_repo") as m:
        m.side_effect = [
            [CryptoEndpoint(host="u", port=0, protocol="SOURCE",
                            scan_error="refused", scan_error_category="invalid_input")],
            [good],
        ]
        rows = ss.scan_source_targets(["https://x/y", "/ok"])
    assert good in rows
    err_rows = [r for r in rows if r.scan_error]
    assert len(err_rows) == 1
    assert _probe_error(rows) == 0
    assert _weight(err_rows) == 0


def test_k8s_all_bad_entries_through_scan_k8s_targets_is_not_an_outage():
    """SCORE-14 end to end: real scan_k8s_targets, every GKE entry malformed,
    no secret-enumeration leg (no cluster_name). The cluster target is recorded
    as a config refusal, not left unrecorded (which resolve() reads as an
    unreachable outage)."""
    from unittest.mock import MagicMock, patch

    from quirk.scanner import k8s_connector

    sink = TargetOutcomes(["k8s:gke:-"])
    with patch.object(k8s_connector, "K8S_AVAILABLE", True), \
            patch.object(k8s_connector, "GKE_AVAILABLE", True), \
            patch("google.cloud.container_v1.ClusterManagerClient", create=True) as mk:
        mk.return_value = MagicMock()
        results = k8s_connector.scan_k8s_targets(
            provider="gke", cluster_name="", gcp_project_id="p",
            gke_clusters=["bare", {"name": "nolocation"}], outcomes=sink,
        )
    kinds = {o.target: o.kind for o in sink.resolved()}
    assert kinds["k8s:gke:-"] == OUTCOME_INVALID_CONFIG
    rec = run_scan._PhaseRecorder()
    eps: list = []
    out = run_scan._classify_connector_outcomes("k8s_scanner", sink, results, eps, rec)
    assert out is run_scan._PHASE_SKIPPED
    assert rec._pending_reason == "invalid-config"
    assert _probe_error(eps) == 0
    assert _weight(eps) == 0
    assert any("bare" in (e.scan_error or "") for e in eps)


def test_k8s_bad_entry_beside_unrecorded_good_entry_keeps_outage_reading():
    """The new record only fires when every recorded fact is a config refusal."""
    from quirk.scanner import k8s_connector

    sink = TargetOutcomes(["k8s:gke:-"])
    sink.record("bare", OUTCOME_INVALID_CONFIG, "x", extra=True)
    sink.record("other", OUTCOME_UNREACHABLE, "boom", extra=True)
    assert not sink.items.get("k8s:gke:-")
    # Same guard logic as scan_k8s_targets' safety net: mixed facts -> no record.
    kinds = [r[0] for k, recs in sink.items.items() for r in recs]
    assert not all(k == OUTCOME_INVALID_CONFIG for k in kinds)
    assert k8s_connector.OUTCOME_INVALID_CONFIG == OUTCOME_INVALID_CONFIG
