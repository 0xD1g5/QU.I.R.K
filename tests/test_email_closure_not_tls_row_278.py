"""Phase 278-09b D-60: the TLS scanner's UNKNOWN / OPEN_NOT_TLS row does not block an EMAIL finding.

On a STARTTLS mail port (25, 587, 143, 110) the TLS scanner, when the operator also lists the port in
``scan.ports_tls``, answers ``UNKNOWN`` / ``OPEN_NOT_TLS``: the expected answer, the port speaks plaintext first.
Clause (c') of ``closure.py`` read it as an unclassified service beside the email row and refused, and clause (d) read
the PRIOR scan's copy as a protocol with no family. Real rows over several scans, the real evaluator, the real snapshot
writer and the real ``compute_closure``; only the network is replaced.
"""
from __future__ import annotations

import itertools
import json
import socket
import threading
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from quirk.db import get_session, init_db
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.intelligence.closure import compute_closure
from quirk.intelligence.remediation_persist import persist_remediation_snapshot
from quirk.intelligence.scope_signature import (
    SCOPE_SIGNATURE_VERSION,
    assess_probe_health,
)
from quirk.models import CryptoEndpoint, RemediationItemFingerprint, ScanScopeSignature

HOST = "mail.example.test"
HIGH = "Weak cipher suite on email TLS endpoint"
NO_STARTTLS = "Mail service does not offer STARTTLS"
HTTP_TITLE = "Plaintext HTTP service detected"
WEAK = "TLS_RSA_WITH_AES_256_CBC_SHA"
STRONG = "TLS_AES_256_GCM_SHA384"
S1, S2, S3, S4 = "scan-d60-1", "scan-d60-2", "scan-d60-3", "scan-d60-4"
_T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)
LABEL = {25: "SMTP-STARTTLS", 587: "SMTP-STARTTLS", 465: "SMTPS", 143: "IMAP-STARTTLS",
         993: "IMAPS", 110: "POP3-STARTTLS", 995: "POP3S"}
STARTTLS_PORTS = (25, 587, 143, 110)


def mail(port, *, weak=False, verdict="__auto__", version="__auto__", **kw):
    if verdict == "__auto__":
        verdict = "weak" if weak else "clean"
    if version == "__auto__":
        version = "TLSv1.2" if weak else "TLSv1.3"
    return CryptoEndpoint(
        host=HOST, port=port, protocol=LABEL[port], service_detail=f"{LABEL[port]}:{port}",
        tls_version=version, cipher_suite=WEAK if weak else STRONG,
        tls_pfs_supported=False if weak else True,
        tls_suite_check=verdict, tls_weak_suites=WEAK if verdict == "weak" else None, **kw,
    )


def not_offered(port):
    return CryptoEndpoint(host=HOST, port=port, protocol=LABEL[port], service_detail=f"{LABEL[port]}:{port}",
                          tls_blocker_reason="STARTTLS_NOT_OFFERED")


def not_tls(port, **kw):
    """What the TLS scanner stores for a plaintext-first port: fingerprint.py's UNKNOWN / OPEN_NOT_TLS."""
    fields = dict(host=HOST, port=port, protocol="UNKNOWN", service_detail="OPEN_NOT_TLS")
    fields.update(kw)
    return CryptoEndpoint(**fields)


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "q.db")
    init_db(path)
    return path


def scan(db, sid, order, rows):
    """One scan; ``email_scan_json`` sits on the first email row of the lowest port, as the scanner writes it."""
    rows = list(rows)
    email = [r for r in rows if r.protocol in LABEL.values()]
    if email:
        carrier = sorted(email, key=lambda e: e.port)[0]
        carrier.email_scan_json = json.dumps({"host": HOST, "ports": [{"port": r.port} for r in email]})
    with get_session(db) as s:
        for ep in rows:
            ep.scan_run_id = sid
            s.add(ep)
        s.commit()
        for ep in rows:
            s.refresh(ep)
        s.expunge_all()
    persist_remediation_snapshot(db, sid, rows, derive_report_findings(rows))
    cfg = SimpleNamespace(scan=SimpleNamespace(tls_enum_mode="fast"), connectors=SimpleNamespace(enable_email=True))
    health = assess_probe_health(cfg, rows, {"timings_sec": {"email_scanning": 1.0}})
    with get_session(db) as s:
        s.add(ScanScopeSignature(scan_run_id=sid, signature_version=SCOPE_SIGNATURE_VERSION, digest="same",
                                 target_set_digest="tsd", probe_health_json=json.dumps(health),
                                 created_at=_T0 + timedelta(days=order)))
        s.commit()
    return compute_closure(db, sid)


def ports(db, sid, title, state):
    with get_session(db) as s:
        return {r.port for r in s.query(RemediationItemFingerprint).filter_by(scan_run_id=sid, state=state)
                if (r.finding_title or "") == title}


def events(db):
    from quirk.models import RemediationClosureEvent
    with get_session(db) as s:
        return [(e.event_type, e.reason) for e in s.query(RemediationClosureEvent).all()]


def orderings(email_row, extra_rows):
    """The same scan with the TLS-scanner row first and last."""
    return [[*extra_rows, email_row], [email_row, *extra_rows]]


# ------------------------------------------------------------------ the TLS row in all, some or none of the scans
@pytest.mark.parametrize("port", STARTTLS_PORTS)
@pytest.mark.parametrize("tls_in", [(True, True), (True, False), (False, True), (False, False)],
                         ids=["both", "prior only", "current only", "neither"])
@pytest.mark.parametrize("unknown_first", [False, True])
def test_a_real_fix_closes_whatever_scans_list_the_port_in_the_tls_scan(db, port, tls_in, unknown_first):
    def build(email, with_tls):
        rows = [email]
        if with_tls:
            rows = [not_tls(port), email] if unknown_first else [email, not_tls(port)]
        return rows

    scan(db, S1, 0, build(mail(port, weak=True), tls_in[0]))
    assert ports(db, S1, HIGH, "open") == {port}
    scan(db, S2, 1, build(mail(port), tls_in[1]))
    assert ports(db, S2, HIGH, "closed") == {port}
    assert ("closed", "two_sided_verified") in events(db)


def test_all_seven_ports_close_in_one_scan_with_the_tls_scanner_listing_the_four_starttls_ports(db):
    all_ports = (25, 587, 143, 110, 465, 993, 995)
    scan(db, S1, 0, [mail(p, weak=True) for p in all_ports] + [not_tls(p) for p in STARTTLS_PORTS])
    assert ports(db, S1, HIGH, "open") == set(all_ports)
    scan(db, S2, 1, [mail(p) for p in all_ports] + [not_tls(p) for p in STARTTLS_PORTS])
    assert ports(db, S2, HIGH, "closed") == set(all_ports)


@pytest.mark.parametrize("second", ["null", "weak", "tls_row_only"])
def test_the_not_observed_path_closes_through_the_detection_scan(db, second):
    """S1 detects, S2 refuses (not observed), S3 is clean: the closure reads S1 for the families."""
    scan(db, S1, 0, [mail(25, weak=True), not_tls(25)])
    if second == "null":
        scan(db, S2, 1, [mail(25, verdict=None), not_tls(25)])
    elif second == "weak":
        scan(db, S2, 1, [mail(25, weak=True), not_tls(25)])
    else:
        # the email scan did not answer: only the TLS scanner's row is left at the port
        scan(db, S2, 1, [not_tls(25)])
    assert ports(db, S2, HIGH, "closed") == set()
    scan(db, S3, 2, [mail(25), not_tls(25)])
    assert ports(db, S3, HIGH, "closed") == {25}
    assert ("closed", "two_sided_verified") in events(db)


def test_the_starttls_not_offered_finding_closes_on_a_completed_handshake(db):
    scan(db, S1, 0, [mail(25), not_offered(587), not_tls(587)])
    assert ports(db, S1, NO_STARTTLS, "open") == {587}
    scan(db, S2, 1, [mail(25), mail(587), not_tls(587)])
    assert ports(db, S2, NO_STARTTLS, "closed") == {587}


# ------------------------------------------------------------------ what still refuses
def _refuses(db, first_rows, second_rows, title=HIGH, port=25):
    scan(db, S1, 0, first_rows)
    assert ports(db, S1, title, "open") == {port}, "the first scan must raise the finding"
    scan(db, S2, 1, second_rows)
    assert ports(db, S2, title, "closed") == set()
    assert ports(db, S2, title, "not_observed") == {port}


@pytest.mark.parametrize("detail", ["TIMEOUT", "REFUSED", "UNREACHABLE", None, "HTTP_PROBE_FAILED"])
def test_an_unknown_row_that_is_not_open_not_tls_still_refuses_current(db, detail):
    _refuses(db, [mail(25, weak=True)], [mail(25), not_tls(25, service_detail=detail)])


@pytest.mark.parametrize("detail", ["TIMEOUT", "REFUSED", None])
def test_an_unknown_row_that_is_not_open_not_tls_still_refuses_in_the_prior_scan(db, detail):
    _refuses(db, [mail(25, weak=True), not_tls(25, service_detail=detail)], [mail(25)])


def test_a_closed_row_beside_the_email_row_refuses(db):
    closed = CryptoEndpoint(host=HOST, port=25, protocol="CLOSED", service_detail="TIMEOUT")
    _refuses(db, [mail(25, weak=True)], [mail(25), closed])


def test_an_unknown_row_with_a_scan_error_refuses(db):
    _refuses(db, [mail(25, weak=True)], [mail(25), not_tls(25, scan_error="boom")])
    # and a blocker reason
    scan(db, S3, 2, [mail(25), not_tls(25, tls_blocker_reason="TIMEOUT")])
    assert ports(db, S3, HIGH, "closed") == set()


def test_a_null_protocol_row_refuses(db):
    _refuses(db, [mail(25, weak=True)], [mail(25), not_tls(25, protocol=None)])


def test_a_null_protocol_row_in_the_prior_scan_refuses(db):
    _refuses(db, [mail(25, weak=True), not_tls(25, protocol=None)], [mail(25)])


def test_two_unknown_rows_one_of_them_not_open_not_tls_refuse(db):
    _refuses(db, [mail(25, weak=True)],
             [mail(25), not_tls(25), not_tls(25, service_detail="TIMEOUT")])


@pytest.mark.parametrize("why", ["not_assessed", "no_version", "fallback", "scan_error"])
def test_an_email_row_that_is_not_a_conclusive_recheck_refuses(db, why):
    bad = {
        "not_assessed": mail(25, verdict=None, version=None, tls_blocker_reason="NOT_ASSESSED"),
        "no_version": mail(25, verdict=None, version=None),
        "fallback": mail(25, verdict=None, sslyze_fallback="no_connectivity"),
        "scan_error": mail(25, scan_error="x"),
    }[why]
    scan(db, S1, 0, [mail(25, weak=True), not_tls(25)])
    scan(db, S2, 1, [bad, not_tls(25)])
    assert ports(db, S2, HIGH, "closed") == set()


@pytest.mark.parametrize("verdict", [None, "weak"])
def test_the_suite_titles_still_need_the_clean_verdict(db, verdict):
    scan(db, S1, 0, [mail(25, weak=True), not_tls(25)])
    scan(db, S2, 1, [mail(25, verdict=verdict), not_tls(25)])
    assert ports(db, S2, HIGH, "closed") == set()


def test_the_not_offered_finding_needs_a_completed_handshake_not_a_carrier_row(db):
    """587 is the lowest email port here, so it carries ``email_scan_json`` (evidence by itself) without a handshake."""
    scan(db, S1, 0, [not_offered(587), not_tls(587)])
    assert ports(db, S1, NO_STARTTLS, "open") == {587}
    versionless = CryptoEndpoint(host=HOST, port=587, protocol="SMTP-STARTTLS", service_detail="SMTP-STARTTLS:587")
    scan(db, S2, 1, [versionless, not_tls(587)])
    assert ports(db, S2, NO_STARTTLS, "closed") == set()


@pytest.mark.parametrize("port", [465, 993, 995])
def test_an_implicit_tls_port_that_the_tls_scanner_calls_not_tls_refuses(db, port):
    """Only the STARTTLS labels: an implicit-TLS port that answers 'not TLS' contradicts its own email row."""
    scan(db, S1, 0, [mail(port, weak=True), not_tls(port)])
    scan(db, S2, 1, [mail(port), not_tls(port)])
    assert ports(db, S2, HIGH, "closed") == set()


def test_a_finding_of_another_family_at_the_same_port_still_refuses(db):
    http = CryptoEndpoint(host=HOST, port=80, protocol="HTTP", service_detail="HTTP/1.1 200 OK")
    scan(db, S1, 0, [http])
    assert ports(db, S1, HTTP_TITLE, "open") == {80}
    scan(db, S2, 1, [not_tls(80)])
    assert ports(db, S2, HTTP_TITLE, "closed") == set()
    # a live classified HTTP row beside the TLS scanner's UNKNOWN row is unchanged too
    scan(db, S3, 2, [CryptoEndpoint(host=HOST, port=80, protocol="HTTP", service_detail="HTTP/1.1 200 OK"),
                     not_tls(80)])
    assert ports(db, S3, HTTP_TITLE, "closed") == set()


def test_the_exemption_is_per_finding_a_http_finding_at_a_mail_port_is_not_closed_by_it(db):
    """A plaintext-HTTP finding at port 25 beside a clean email row: the UNKNOWN row still blocks it."""
    http = CryptoEndpoint(host=HOST, port=25, protocol="HTTP", service_detail="HTTP/1.1 200 OK")
    scan(db, S1, 0, [http])
    scan(db, S2, 1, [mail(25), not_tls(25)])
    assert ports(db, S2, HTTP_TITLE, "closed") == set()


# ------------------------------------------------------------------ the fingerprint premise
def _serve(handler):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(8)
    port = srv.getsockname()[1]
    stop = threading.Event()

    def loop():
        srv.settimeout(0.2)
        held = []
        while not stop.is_set():
            try:
                c, _ = srv.accept()
            except OSError:
                continue
            held.append(c)
            threading.Thread(target=handler, args=(c,), daemon=True).start()
        for c in held:
            try:
                c.close()
            except OSError:
                pass

    t = threading.Thread(target=loop, daemon=True)
    t.start()

    def close():
        stop.set()
        t.join(3)
        srv.close()

    return port, close


def test_a_silent_slow_port_is_tls_timeout_never_open_not_tls():
    """fingerprint.py: a first handshake that times out is TLS/TIMEOUT. Only a non-TLS ANSWER (or an EOF) is
    OPEN_NOT_TLS, so a port that is merely slow cannot read as the expected plaintext-first answer."""
    from quirk.scanner.fingerprint import fingerprint_service

    def silent(c):
        threading.Event().wait(4)

    port, close = _serve(silent)
    try:
        fp = fingerprint_service("127.0.0.1", port, timeout=1)
    finally:
        close()
    assert (fp.proto, fp.detail) == ("TLS", "TIMEOUT")


def test_a_plaintext_first_greeting_is_open_not_tls_even_when_the_http_probe_then_stalls():
    from quirk.scanner.fingerprint import fingerprint_service

    def greeter(c):
        try:
            c.sendall(b"220 mail.example.test ESMTP\r\n")
            threading.Event().wait(4)
        except OSError:
            pass

    port, close = _serve(greeter)
    try:
        fp = fingerprint_service("127.0.0.1", port, timeout=1)
    finally:
        close()
    assert (fp.proto, fp.detail) == ("UNKNOWN", "OPEN_NOT_TLS")


# ------------------------------------------------------------------ guards that the first tests did not reach
@pytest.mark.parametrize("extra", [{"scan_error": "boom"}, {"tls_blocker_reason": "TIMEOUT"}])
def test_a_prior_unknown_row_with_an_error_or_a_blocker_refuses(db, extra):
    _refuses(db, [mail(25, weak=True), not_tls(25, **extra)], [mail(25)])


def test_the_not_offered_finding_does_not_close_on_a_fallback_row_that_carries_the_evidence_json(db):
    """The host's lowest email port carries ``email_scan_json`` (evidence by itself); a row that came from the
    built-in fallback never enumerated the port, so beside the TLS scanner's row it proves nothing either."""
    scan(db, S1, 0, [not_offered(587), not_tls(587)])
    assert ports(db, S1, NO_STARTTLS, "open") == {587}
    fb = mail(587, verdict=None, sslyze_fallback="no_connectivity")
    scan(db, S2, 1, [fb, not_tls(587)])
    assert ports(db, S2, NO_STARTTLS, "closed") == set()


def _http_to_tls_scenario(tmp_path, *, with_not_tls):
    """closure.py's own http -> tls reclassification fixture (a prior HTTP finding, a TLS row now) at a port that
    also has a conclusive STARTTLS email row, with or without the TLS scanner's OPEN_NOT_TLS row."""
    from tests.test_closure_verification import CURRENT_SCAN_ID, HOST as H, PORT as P, _health, _scenario
    db_path = _scenario(tmp_path, prior_protocols=["HTTP"], current_rows=[("TLS", None, None)],
                        health=_health(http="healthy", tls="not_run", email="healthy"))
    with get_session(db_path) as s:
        s.add(CryptoEndpoint(host=H, port=P, protocol="SMTP-STARTTLS", scan_run_id=CURRENT_SCAN_ID,
                             tls_version="TLSv1.3", tls_suite_check="clean"))
        if with_not_tls:
            s.add(CryptoEndpoint(host=H, port=P, protocol="UNKNOWN", service_detail="OPEN_NOT_TLS",
                                 scan_run_id=CURRENT_SCAN_ID))
        s.commit()
    return db_path, CURRENT_SCAN_ID


def test_the_exemption_does_not_reach_a_finding_of_another_family(tmp_path):
    """Control: without the UNKNOWN row the HTTP finding closes (the http -> tls move). With it, it does not: the
    exemption is for email findings only, however conclusive the email row beside it is."""
    (tmp_path / "a").mkdir()
    db_path, sid = _http_to_tls_scenario(tmp_path / "a", with_not_tls=False)
    assert compute_closure(db_path, sid)["closed"] == 1
    (tmp_path / "b").mkdir()
    db_path, sid = _http_to_tls_scenario(tmp_path / "b", with_not_tls=True)
    counters = compute_closure(db_path, sid)
    assert counters["closed"] == 0 and counters["refused_probe"] >= 1
