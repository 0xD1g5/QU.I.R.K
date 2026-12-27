"""267-02 D-13: a Kerberos realm-unknown row is a probed failure, not a refused config entry.

Phase 266 wrote the IP-literal realm-unknown row with ``scan_error_category``
``invalid_input`` and recorded the target as ``invalid_config``. That category
is advisory-only (every other writer is a never-probed row), so the connector
outcome path skipped the Kerberos phase as ``invalid-config`` and the findings
raised "Connector skipped — configuration entries refused", saying the target
was "never probed" and that the refusal "does not lower scan confidence". But
Kerberos and LDAP traffic WAS sent, the row lowered confidence anyway (it is
an asset row in evidence ``scan_error``), and the CHANGELOG and guides say it
"counts as a scan error".

These nodes drive the real chain (probe legs monkeypatched, as in
``test_kerberos_realm_chain_266.py``) through the real
``run_scan._classify_connector_outcomes`` and the real evidence, Trends and
findings code, so they assert the published claim end to end: one counted
scan error for one probed target, never the refused-config advisory, and the
reason text unchanged. CI-visible: no impacket import, no skip, no network.
"""
from __future__ import annotations

from types import SimpleNamespace

import run_scan
import quirk.scanner.kerberos_scanner as ks
from quirk.engine.findings_evaluator import evaluate_endpoints
from quirk.intelligence import evidence, trends
from quirk.scanner.target_outcome import (
    ADVISORY_ONLY_ERROR_CATEGORIES,
    OUTCOME_INVALID_CONFIG,
    TargetOutcomes,
    is_advisory_only_error_row,
)

TARGET = "10.0.0.1"
REASON = (
    "realm unknown: the target is an IP address, the KDC reply did not name a "
    "realm, and the directory did not expose one; use the KDC's host name. "
    "Steps tried: KDC reply (placeholder realm), LDAP rootDSE."
)
LDAP_NO_NC = {"ldap_status": "skipped", "ldap_error": "x",
              "default_naming_context": ""}


def _stub_legs(monkeypatch, placeholder=(None, None, None)):
    """No realm from either step; any further KDC leg is a test failure.

    276-04 D-14: the default is a reply WITHOUT a realm (the all-None tuple).
    It used to be ``None``, which then meant "nothing useful"; ``None`` now
    means "the KDC did not answer on TCP or UDP" and gives the no-reply row
    (``test_silent_ip_kdc_is_counted_like_an_unreachable_host_name_kdc``)."""
    def _fail(*_a, **_k):
        raise AssertionError("no KDC probe may follow a realm-unknown result")

    monkeypatch.setattr(ks, "IMPACKET_AVAILABLE", True)
    monkeypatch.setattr(ks, "_probe_kdc_placeholder",
                        lambda host, timeout, principal: placeholder)
    monkeypatch.setattr(ks, "_probe_kdc", _fail)
    monkeypatch.setattr(ks, "_probe_kdc_udp", _fail)
    monkeypatch.setattr(ks, "_probe_ldap_anon",
                        lambda host, timeout, logger=None, *, port=389: dict(LDAP_NO_NC))


def _classified(monkeypatch, placeholder=(None, None, None)):
    """Scan one IP target, then run the real connector outcome classifier."""
    _stub_legs(monkeypatch, placeholder)
    outcomes = TargetOutcomes([TARGET])
    rows = ks.scan_kerberos_targets([TARGET], timeout=1, outcomes=outcomes)
    rec = run_scan._PhaseRecorder()
    error_endpoints = []
    result = run_scan._classify_connector_outcomes(
        "kerberos_scanner", outcomes, rows, error_endpoints, rec)
    kept = [] if result is run_scan._PHASE_SKIPPED else list(result)
    return outcomes, rows, rec, result, kept + error_endpoints


def _cfg():
    return SimpleNamespace(scan=SimpleNamespace(ports_tls=[], ports_http=[]))


def test_row_is_a_counted_category_and_reason_is_unchanged(monkeypatch):
    outcomes, rows, _, _, _ = _classified(monkeypatch)
    assert len(rows) == 1
    row = rows[0]
    assert row.scan_error == REASON
    assert row.scan_error_category not in ADVISORY_ONLY_ERROR_CATEGORIES
    assert not is_advisory_only_error_row(row)
    assert outcomes.items[TARGET][0][0] != OUTCOME_INVALID_CONFIG


def test_phase_is_not_skipped_as_invalid_config(monkeypatch):
    _, _, rec, result, all_rows = _classified(monkeypatch)
    assert result is not run_scan._PHASE_SKIPPED
    assert getattr(rec, "_pending_reason", None) != "invalid-config"
    blob = " ".join(str(getattr(r, "scan_error", "") or "") for r in all_rows)
    assert "never probed" not in blob
    assert "refused as invalid configuration" not in blob


def test_counts_once_in_evidence_confidence_input_and_trends(monkeypatch):
    _, _, _, _, all_rows = _classified(monkeypatch)
    summary = evidence.build_evidence_summary(all_rows, [])
    assert summary["scan_error"]["count"] == 1
    assert summary["probe_error"]["count"] == 1
    assert sum(trends._error_weight(r) for r in all_rows) == 1


def test_no_refused_config_advisory_finding(monkeypatch):
    _, _, _, _, all_rows = _classified(monkeypatch)
    findings = evaluate_endpoints(_cfg(), all_rows)
    titles = [f["title"] for f in findings]
    assert "Connector skipped — configuration entries refused" not in titles
    text = " ".join(f"{f.get('title')} {f.get('description')}" for f in findings)
    assert "never probed" not in text
    assert "does not lower scan confidence" not in text


def test_kdc_error_reply_without_a_realm_is_the_same_counted_row(monkeypatch):
    """Step 1 answered (KRB_ERROR, no realm named) and step 2 named none."""
    placeholder = (6, ks.REALM_PROBE_PLACEHOLDER, None)
    outcomes, rows, _, result, all_rows = _classified(monkeypatch, placeholder)
    assert len(rows) == 1 and rows[0].scan_error == REASON
    assert result is not run_scan._PHASE_SKIPPED
    summary = evidence.build_evidence_summary(all_rows, [])
    assert summary["probe_error"]["count"] == 1
    assert sum(trends._error_weight(r) for r in all_rows) == 1


def test_silent_ip_kdc_is_counted_like_an_unreachable_host_name_kdc(monkeypatch):
    """276-04 D-14: an IP target whose KDC sent nothing is ONE counted scan
    error, exactly as a host-name KDC that is unreachable is counted today; the
    host-name side is computed here, not typed in."""
    def measure(target):
        outcomes = TargetOutcomes([target])
        rows = ks.scan_kerberos_targets([target], timeout=1, outcomes=outcomes)
        rec = run_scan._PhaseRecorder()
        error_endpoints = []
        result = run_scan._classify_connector_outcomes(
            "kerberos_scanner", outcomes, rows, error_endpoints, rec)
        kept = [] if result is run_scan._PHASE_SKIPPED else list(result)
        all_rows = kept + error_endpoints
        summary = evidence.build_evidence_summary(all_rows, [])
        return (
            [kind for kind, _d, _e in outcomes.items[target]],
            result is run_scan._PHASE_SKIPPED,
            getattr(rec, "_pending_reason", None),
            summary["scan_error"]["count"],
            summary["probe_error"]["count"],
            sum(trends._error_weight(r) for r in all_rows),
            [r.scan_error_category for r in all_rows],
        )

    # An unreachable host-name KDC: refused on TCP and on UDP, no directory.
    monkeypatch.setattr(ks, "IMPACKET_AVAILABLE", True)
    monkeypatch.setattr(ks, "_probe_kdc",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("refused")))
    monkeypatch.setattr(ks, "_probe_kdc_udp",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("silent")))
    monkeypatch.setattr(ks, "_probe_ldap_anon",
                        lambda host, timeout, logger=None, *, port=389: dict(LDAP_NO_NC))
    by_name = measure("dc.quirk.lab")
    assert by_name[0] == ["unreachable"]

    _stub_legs(monkeypatch, placeholder=None)  # the KDC did not answer at all
    by_ip = measure(TARGET)
    assert by_ip == by_name
    assert by_ip[4] == by_ip[5] >= 1
