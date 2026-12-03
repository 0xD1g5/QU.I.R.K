"""Phase 247 SCORE-13: one scan failure counts once in probe_error and Trends.

Sessions are built through the REAL ``run_scan._classify_connector_outcomes`` /
``_classify_broker_outcomes``, read back through the real ``build_evidence_summary``
and the persisted Trends path. Rows use real connector shapes: broker rows carry
host "h" and port N; db rows carry host "postgresql://h:p" (D-23: label matching
is claimed for the broker only, so db keeps the documented "up to 2N").
"""
from __future__ import annotations

from datetime import datetime

import pytest
from sqlalchemy.orm import sessionmaker

import run_scan
from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings
from quirk.db import init_db
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.trends import _error_weight, compute_trend_report
from quirk.models import CryptoEndpoint
from quirk.scanner.broker_scanner import (
    _sslyze_api_error_row,
    build_unreached_target_advisories,
)
from quirk.scanner.target_outcome import (
    ADVISORY_COUNTED_BY_TARGET_ROWS,
    OUTCOME_INVALID_CONFIG,
    OUTCOME_SCANNER_ERROR,
    OUTCOME_UNREACHABLE,
    TargetOutcomes,
)

PREV_TS = datetime(2026, 1, 1, 10, 0, 0)
CUR_TS = datetime(2026, 1, 2, 10, 0, 0)


def _tls_row():
    return CryptoEndpoint(
        host="assessed.example.com", port=443, protocol="TLS",
        tls_version="TLSv1.3", tls_supported_versions="TLSv1.2,TLSv1.3",
        cert_pubkey_alg="RSA", cert_pubkey_size=2048,
    )


def _api_row(host, port):
    return _sslyze_api_error_row(host, port, "KAFKA-TLS", "TypeError", CUR_TS)


def _classify(pairs, rows, kinds, *, emitted=None):
    """Real classifier over explicit "h:p" labels; kinds[i] is the outcome kind."""
    labels = [f"{h}:{p}" for h, p in pairs]
    outcomes = TargetOutcomes(labels)
    for i, label in enumerate(labels):
        row_emitted = True if emitted is None else emitted[i]
        outcomes.record(label, kinds[i], "x", row_emitted=row_emitted)
    errs: list = []
    run_scan._classify_connector_outcomes(
        "broker_scanner", outcomes, rows, errs, run_scan._PhaseRecorder()
    )
    return errs


def _weight(errs):
    return sum(_error_weight(e) for e in errs if e.scan_error)


def _probe_error(errs):
    return build_evidence_summary([_tls_row()] + errs, [])["probe_error"]["count"]


def _advisory(errs):
    adv = [e for e in errs if e.protocol == "ADVISORY" and e.host == "broker_scanner"]
    assert len(adv) == 1
    return adv[0]


def _persisted_new_count(tmp_path, errs):
    engine = init_db(str(tmp_path / "t.db"))
    with sessionmaker(bind=engine)() as db:
        for ts, run, rows in ((PREV_TS, "run-prev", []), (CUR_TS, "run-cur", errs)):
            db.add(CryptoEndpoint(
                host="10.0.0.1", port=443, protocol="tls",
                scanned_at=ts, scan_run_id=run,
            ))
            for ep in rows:
                ep.scanned_at = ts
                ep.scan_run_id = run
                db.add(ep)
            db.commit()
        return compute_trend_report(
            CUR_TS, PREV_TS, db, findings_deriver=derive_dashboard_scoring_findings
        ).scan_errors_new_count


@pytest.mark.parametrize("n", [1, 2, 3])
def test_every_broker_target_api_error_counts_n(tmp_path, n):
    pairs = [(f"h{i}", 9093) for i in range(n)]
    rows = [_api_row(h, p) for h, p in pairs]
    errs = _classify(pairs, rows, [OUTCOME_SCANNER_ERROR] * n)
    adv = _advisory(errs)
    assert adv.service_detail == f"{ADVISORY_COUNTED_BY_TARGET_ROWS}={n}"
    assert _probe_error(errs) == n
    assert _weight(errs) == n
    assert _persisted_new_count(tmp_path, errs) == n


@pytest.mark.parametrize("n", [1, 2, 3])
def test_same_rows_without_advisory_count_n(tmp_path, n):
    errs = [_api_row(f"h{i}", 9093) for i in range(n)]
    assert _probe_error(errs) == n
    assert _weight(errs) == n
    assert _persisted_new_count(tmp_path, errs) == n


@pytest.mark.parametrize("n", [1, 2, 3])
def test_db_limitation_pinned_up_to_2n(n):
    """D-23: db labels do not match row hosts, so k == 0 and the advisory still counts."""
    pairs = [(f"h{i}", 5432) for i in range(n)]
    rows = [
        CryptoEndpoint(
            host=f"postgresql://h{i}:5432", port=5432, protocol="POSTGRESQL",
            scan_error="connection-error: refused",
        )
        for i in range(n)
    ]
    errs = _classify(pairs, rows, [OUTCOME_UNREACHABLE] * n)
    adv = _advisory(errs)
    assert adv.service_detail is None
    assert _weight(errs) == 2 * n
    assert _probe_error(errs) == n + 1


def test_unmatched_rows_guard_advisory_still_weighs_n():
    """Failures with no in-band error rows: the advisory is the only counter."""
    pairs = [("h0", 9093), ("h1", 9093)]
    rows = [CryptoEndpoint(host=h, port=p, protocol="KAFKA-TLS") for h, p in pairs]
    errs = _classify(pairs, rows, [OUTCOME_UNREACHABLE] * 2)
    assert _advisory(errs).service_detail is None
    assert _weight(errs) == 2
    assert _probe_error(errs) == 1


def _unreached(pairs, results=()):
    return build_unreached_target_advisories(list(pairs), list(results), CUR_TS)


def test_silent_pair_alone_counts_once():
    pairs = [("h", 9093)]
    unreached = _unreached(pairs)
    errs = _classify(pairs, unreached, [OUTCOME_UNREACHABLE])
    assert _advisory(errs).service_detail == f"{ADVISORY_COUNTED_BY_TARGET_ROWS}=1"
    assert _weight(errs) == 1
    assert _probe_error(errs) == 1


def test_silent_pair_plus_speculative_api_error_row_counts_two():
    pairs = [("h", 9093)]
    rows = _unreached(pairs) + [_api_row("h", 9094)]  # derived port, not expected
    errs = _classify(pairs, rows, [OUTCOME_UNREACHABLE])
    assert _advisory(errs).service_detail == f"{ADVISORY_COUNTED_BY_TARGET_ROWS}=1"
    assert _weight(errs) == 2
    assert _probe_error(errs) == 2


def test_partial_mix_counts_two_not_three():
    pairs = [("h", 9093), ("h", 5671)]
    api = _api_row("h", 9093)
    rows = [api] + _unreached([("h", 5671)])
    errs = _classify(pairs, rows, [OUTCOME_SCANNER_ERROR, OUTCOME_UNREACHABLE])
    assert _advisory(errs).service_detail == f"{ADVISORY_COUNTED_BY_TARGET_ROWS}=2"
    assert _weight(errs) == 2
    assert _probe_error(errs) == 2


def test_config_refusals_excluded_from_matching_and_denominator():
    pairs = [("b0", 9093), ("b1", 9093), ("b2", 9093)]
    rows = _unreached(pairs[:2])
    errs = _classify(
        pairs, rows,
        [OUTCOME_UNREACHABLE, OUTCOME_UNREACHABLE, OUTCOME_INVALID_CONFIG],
        emitted=[True, True, False],
    )
    assert _advisory(errs).service_detail == f"{ADVISORY_COUNTED_BY_TARGET_ROWS}=2"
    assert _weight(errs) == 2
    assert _probe_error(errs) == 2


def test_broker_helper_all_silent_forwards_unreached_once():
    pairs = [("h", 9093), ("g", 9094)]
    unreached = _unreached(pairs)
    errs: list = []
    result = run_scan._classify_broker_outcomes(
        pairs, [], [], [], unreached, errs, run_scan._PhaseRecorder()
    )
    assert result is run_scan._PHASE_SKIPPED
    for u in unreached:
        assert sum(1 for e in errs if e is u) == 1
    assert _weight(errs) == 2


def test_broker_helper_ran_path_does_not_add_unreached():
    pairs = [("h", 9093), ("g", 9094)]
    ok = CryptoEndpoint(
        host="h", port=9093, protocol="KAFKA-TLS", tls_version="TLSv1.3",
    )
    unreached = _unreached(pairs, [ok])
    errs: list = []
    result = run_scan._classify_broker_outcomes(
        pairs, [ok], [], [], unreached, errs, run_scan._PhaseRecorder()
    )
    assert result is not run_scan._PHASE_SKIPPED
    assert not any(e in unreached for e in errs)  # the phase adds them once
    import inspect
    assert inspect.getsource(run_scan).count("r = r + unreached") == 1
    assert "error_endpoints.extend(unreached)" not in inspect.getsource(run_scan)


def test_predicate_is_one_object():
    from quirk.intelligence import evidence, trends
    from quirk.scanner import target_outcome

    assert (
        evidence.is_advisory_only_error_row
        is trends.is_advisory_only_error_row
        is target_outcome.is_advisory_only_error_row
    )
