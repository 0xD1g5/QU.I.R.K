"""Phase 278-04 (SPEC-04, D-08, D-26, D-27): closure and the two OPENAPI findings.

An OPENAPI row is a statement in a document, not an observation of a port. Two
things follow and both are proved here, with the real finding evaluator, the real
snapshot writer and the real ``compute_closure`` on a scratch database:

* D-26: neither OPENAPI title ever closes automatically, whatever the next scan
  holds (a clean spec, no spec, a spec that failed to load, another spec, the port
  gone, another family proving the host:port was rechecked).
* D-27: an OPENAPI row neither makes a host:port "unclassified" for closure nor
  counts as evidence there. A real finding at host:80 closes exactly as it does
  without the OPENAPI row, whichever scan holds that row; an OPENAPI row alone
  never lets a finding at its host:port close.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from quirk.db import get_session, init_db
from quirk.engine.findings_evaluator import (
    TITLE_OPENAPI_PLAINTEXT,
    TITLE_OPENAPI_UNAUTH,
    derive_report_findings,
)
from quirk.intelligence import closure
from quirk.intelligence.closure import compute_closure
from quirk.intelligence.remediation_persist import persist_remediation_snapshot
from quirk.intelligence.scope_signature import SCOPE_SIGNATURE_VERSION
from quirk.models import (
    CryptoEndpoint,
    RemediationClosureEvent,
    RemediationItemFingerprint,
    ScanScopeSignature,
)
from quirk.scanner.openapi_scanner import extract_crypto_posture

HOST = "api.example.com"
HTTP_TITLE = "Plaintext HTTP service detected"
OPENAPI_TITLES = (TITLE_OPENAPI_PLAINTEXT, TITLE_OPENAPI_UNAUTH)
S1, S2 = "scan-o278-1", "scan-o278-2"
_T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)
HEALTHY = {
    "http": {"status": "healthy", "evidence_field": "service_detail",
             "endpoints_seen": 1, "endpoints_with_evidence": 1},
    "tls": {"status": "healthy", "evidence_field": "tls_capabilities_json",
            "endpoints_seen": 1, "endpoints_with_evidence": 1},
}


# ---------------------------------------------------------------------------
# rows
# ---------------------------------------------------------------------------

def _spec(server, ops=True, secured=False):
    doc = {"openapi": "3.0.3", "info": {"title": "t", "version": "1"}, "servers": [{"url": server}],
           "paths": {"/a": {"get": {}}, "/b": {"post": {}}} if ops else {}}
    if secured:
        doc["components"] = {"securitySchemes": {"k": {"type": "apiKey", "in": "header", "name": "x"}}}
        doc["security"] = [{"k": []}]
    return doc


def openapi_rows(server=f"http://{HOST}", **kw):
    """The rows the real scanner writes for one spec (plaintext HIGH + unauthenticated MEDIUM)."""
    return extract_crypto_posture(_spec(server, **kw))


def old_openapi_rows(port_in_host=80):
    """What versions before 278 stored: ``host:port`` in the host column, port 80, one row per operation."""
    host = f"{HOST}:{port_in_host}"
    return [
        CryptoEndpoint(host=host, port=80, protocol="OPENAPI", service_detail="plaintext_server",
                       severity="HIGH"),
        CryptoEndpoint(host=host, port=443, protocol="OPENAPI",
                       service_detail="unauthenticated_endpoint:GET /a", severity="MEDIUM"),
        CryptoEndpoint(host=host, port=443, protocol="OPENAPI",
                       service_detail="unauthenticated_endpoint:POST /b", severity="MEDIUM"),
    ]


def http_row():
    return CryptoEndpoint(host=HOST, port=80, protocol="HTTP", service_detail="HTTP/1.1 200 OK",
                          severity="HIGH")


def tls_row():
    return CryptoEndpoint(host=HOST, port=80, protocol="TLS", tls_version="TLSv1.3",
                          cipher_suite="TLS_AES_256_GCM_SHA384", severity="LOW",
                          tls_capabilities_json='{"ok": true}')


def closed_row():
    return CryptoEndpoint(host=HOST, port=80, protocol="CLOSED", severity="INFO")


def failed_spec_row():
    return CryptoEndpoint(host="unknown", port=443, protocol="OPENAPI", service_detail="spec_load_failed",
                          severity="INFO", scan_error="spec could not be read",
                          scan_error_category="exception")


# ---------------------------------------------------------------------------
# scans on a scratch database, through the real writer and the real closure
# ---------------------------------------------------------------------------

@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "q.db")
    init_db(path)
    return path


def run_scan(db, sid, order, rows):
    rows = list(rows)
    for ep in rows:
        ep.scan_run_id = sid
        ep.scanned_at = datetime(2026, 12, 1 + order)
    with get_session(db) as s:
        for ep in rows:
            s.add(ep)
        s.commit()
        for ep in rows:
            s.refresh(ep)
        s.expunge_all()
    findings = derive_report_findings(rows)
    persist_remediation_snapshot(db, sid, rows, findings)
    with get_session(db) as s:
        s.add(ScanScopeSignature(
            scan_run_id=sid, signature_version=SCOPE_SIGNATURE_VERSION, digest="same",
            target_set_digest="tsd", probe_health_json=json.dumps(HEALTHY),
            created_at=_T0 + timedelta(days=order)))
        s.commit()
    return findings


def fp_states(db, sid, titles):
    with get_session(db) as s:
        return {
            (r.finding_title, r.state)
            for r in s.query(RemediationItemFingerprint).filter_by(scan_run_id=sid).all()
            if r.finding_title in titles
        }


def closed_titles(db):
    """Titles whose scan-1 row is closed after the second scan's closure ran."""
    with get_session(db) as s:
        return {r.finding_title for r in s.query(RemediationItemFingerprint)
                .filter_by(scan_run_id=S1, state="closed").all()}


def closure_events(db, titles):
    with get_session(db) as s:
        fps = {r.finding_fingerprint for r in s.query(RemediationItemFingerprint)
               .filter(RemediationItemFingerprint.finding_title.in_(list(titles))).all()}
        return [e for e in s.query(RemediationClosureEvent).all()
                if e.finding_fingerprint in fps and e.event_type in ("closed", "reclosed")]


# ---------------------------------------------------------------------------
# D-27, forward: a real finding at host:80 closes exactly as without the OPENAPI row
# ---------------------------------------------------------------------------

def _http_sequence(db, first_extra, second_extra):
    first = run_scan(db, S1, 0, [http_row(), *first_extra])
    assert HTTP_TITLE in {f["title"] for f in first}, "the real plaintext HTTP finding must exist in scan 1"
    run_scan(db, S2, 1, [tls_row(), *second_extra])
    return compute_closure(db, S2)


def control_closed(tmp_path):
    """Counters of the sequence without any OPENAPI row: what the real finding does on its own."""
    path = str(tmp_path / "control.db")
    init_db(path)
    result = _http_sequence(path, [], [])
    assert closed_titles(path) == {HTTP_TITLE}
    return result


def test_control_the_http_finding_closes_when_the_port_answers_with_tls(tmp_path):
    # the one plaintext HTTP finding sits in two roadmap slugs, hence two closed fingerprints
    result = control_closed(tmp_path)
    assert result["closed"] == 2 and result["refused_probe"] == 0, result


@pytest.mark.parametrize("where", ["first_only", "second_only", "both"])
@pytest.mark.parametrize("shape", ["new_rows", "old_rows"])
def test_real_http_finding_closes_as_without_the_openapi_row(tmp_path, where, shape):
    path = str(tmp_path / f"{where}-{shape}.db")
    init_db(path)
    make = openapi_rows if shape == "new_rows" else old_openapi_rows
    first = make() if where in ("first_only", "both") else []
    second = make() if where in ("second_only", "both") else []
    control = control_closed(tmp_path)
    result = _http_sequence(path, first, second)
    # exactly the control's outcome for the real finding: same closed count, nothing else closed
    for key in ("closed", "reclosed", "refused_absent_endpoint"):
        assert result[key] == control[key], (key, result, control)
    assert closed_titles(path) == {HTTP_TITLE}
    assert fp_states(path, S1, [HTTP_TITLE]) == {(HTTP_TITLE, "closed")}
    # the only difference is the OPENAPI HIGH of the first scan, which is refused (or, when scan 2
    # holds the same plaintext server again, unchanged), never a probe refusal of the real finding
    extra = 1 if first else 0
    assert (result["refused_probe"] + result["unchanged"]
            == control["refused_probe"] + control["unchanged"] + extra), (result, control)
    # and the document-derived findings of the first scan did not close with it
    assert not (set(OPENAPI_TITLES) & closed_titles(path))


S3 = "scan-o278-3"


@pytest.mark.parametrize("shape", ["new_rows", "old_rows"])
def test_carried_finding_closes_later_although_the_detecting_scan_held_an_openapi_row(tmp_path, shape):
    """The carried-forward path: scan 2 could not probe the port (refused, carried as not
    observed), scan 3 rechecks it. The detecting scan's protocols at host:port are read again, and
    an OPENAPI row there must not make the real finding unclosable."""
    make = openapi_rows if shape == "new_rows" else old_openapi_rows

    def sequence(path, extra):
        init_db(path)
        run_scan(path, S1, 0, [http_row(), *extra])
        run_scan(path, S2, 1, [closed_row()])
        assert compute_closure(path, S2)["closed"] == 0
        run_scan(path, S3, 2, [tls_row()])
        return compute_closure(path, S3)

    control = sequence(str(tmp_path / "control.db"), [])
    assert control["closed"] >= 1, control
    path = str(tmp_path / f"{shape}.db")
    result = sequence(path, make())
    assert result["closed"] == control["closed"], (result, control)
    with get_session(path) as s:
        closed = {r.finding_title for r in s.query(RemediationItemFingerprint).filter_by(state="closed").all()}
    assert closed == {HTTP_TITLE}, closed


def test_openapi_row_alone_at_the_host_port_does_not_let_a_finding_there_close(db):
    """D-27 other direction: an OPENAPI row is not evidence that the port was rechecked."""
    run_scan(db, S1, 0, [http_row()])
    run_scan(db, S2, 1, openapi_rows(secured=True, ops=False))
    # a spec for the same host and port, answering nothing about the port itself
    result = compute_closure(db, S2)
    assert result["closed"] == 0, result
    assert closed_titles(db) == set()


def test_openapi_row_beside_a_failed_probe_does_not_hide_the_failure(db):
    run_scan(db, S1, 0, [http_row()])
    run_scan(db, S2, 1, [closed_row(), *openapi_rows(secured=True, ops=False, server=f"http://{HOST}:80")])
    result = compute_closure(db, S2)
    assert result["closed"] == 0, result


# ---------------------------------------------------------------------------
# D-26: the OPENAPI findings never close
# ---------------------------------------------------------------------------

def _second_scans():
    """What scan 2 may hold; every one of them leaves both OPENAPI findings open."""
    clean = openapi_rows(server=f"https://{HOST}", ops=False, secured=True)
    return {
        "clean_spec": [tls_row(), *clean],
        "clean_spec_port_unchecked": clean,
        "no_spec": [tls_row()],
        "no_spec_port_closed": [closed_row()],
        "no_rows_at_all": [CryptoEndpoint(host="other.example.com", port=443, protocol="TLS",
                                          tls_version="TLSv1.3", tls_capabilities_json='{"ok": true}')],
        "spec_failed_to_load": [tls_row(), failed_spec_row()],
        "another_spec": [tls_row(), *openapi_rows(server="https://other.example.com", ops=False, secured=True)],
        "another_spec_plaintext": [tls_row(), *openapi_rows(server="http://other.example.com:8080")],
        "http_recheck": [CryptoEndpoint(host=HOST, port=80, protocol="HTTP", service_detail="HTTP/1.1 301 Moved",
                                        severity="LOW"), *openapi_rows(server=f"https://{HOST}", ops=False,
                                                                       secured=True)],
    }


@pytest.mark.parametrize("name", sorted(_second_scans()))
@pytest.mark.parametrize("shape", ["new_rows", "old_rows"])
def test_neither_openapi_title_closes_whatever_the_next_scan_holds(tmp_path, name, shape):
    path = str(tmp_path / f"{name}-{shape}.db")
    init_db(path)
    make = openapi_rows if shape == "new_rows" else old_openapi_rows
    first = run_scan(path, S1, 0, make() if shape == "new_rows" else [http_row(), *make()])
    titles = {f["title"] for f in first}
    assert set(OPENAPI_TITLES) <= titles, titles
    # Today only the HIGH reaches a roadmap slug (so only it has a fingerprint row); the MEDIUM has
    # none and cannot be closed. If a slug ever maps it, every row it gets must stay open too.
    before = fp_states(path, S1, OPENAPI_TITLES)
    assert (TITLE_OPENAPI_PLAINTEXT, "open") in before
    assert {s for _t, s in before} == {"open"}
    run_scan(path, S2, 1, _second_scans()[name])
    compute_closure(path, S2)
    assert not (set(OPENAPI_TITLES) & closed_titles(path)), closed_titles(path)
    assert closure_events(path, OPENAPI_TITLES) == []
    # a finding is never shown as closed in scan 2 either
    assert not [s for s in fp_states(path, S2, OPENAPI_TITLES) if s[1] == "closed"]


@pytest.mark.parametrize("shape", ["new_rows", "old_rows"])
def test_another_family_rechecking_the_port_does_not_close_an_openapi_finding(tmp_path, shape):
    """The case the exclusion of D-27 opens: with OPENAPI out of the sets, the TLS recheck of the
    port would satisfy every other clause, so only the explicit refusal keeps the finding open."""
    path = str(tmp_path / f"{shape}.db")
    init_db(path)
    first = [http_row(), *(openapi_rows() if shape == "new_rows" else old_openapi_rows())]
    run_scan(path, S1, 0, first)
    run_scan(path, S2, 1, [tls_row()])
    result = compute_closure(path, S2)
    assert HTTP_TITLE in closed_titles(path), result
    assert not (set(OPENAPI_TITLES) & closed_titles(path))


def test_the_refusal_names_both_titles_and_is_one_constant_each():
    # The titles closure refuses are the ones the evaluator emits (one source, not two copies).
    assert closure.OPENAPI_NEVER_CLOSES_TITLES == frozenset(OPENAPI_TITLES)


def test_a_refused_openapi_finding_is_carried_forward_and_counted_as_refused(db):
    run_scan(db, S1, 0, openapi_rows())
    run_scan(db, S2, 1, [tls_row()])
    result = compute_closure(db, S2)
    assert result["closed"] == 0 and result["reclosed"] == 0
    assert result["refused_probe"] >= 1, result
    # not observed in scan 2, shown as such, never closed
    states = fp_states(db, S2, OPENAPI_TITLES)
    assert (TITLE_OPENAPI_PLAINTEXT, "not_observed") in states
    assert {s for _t, s in states} == {"not_observed"}
