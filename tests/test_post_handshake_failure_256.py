"""Phase 256 AGREE-05 (D-17..D-19): a TLS endpoint that fails after a completed
handshake keeps what it observed and records the error beside it.

Pins the column predicate, both surfaces (report ``derive_report_findings`` and
dashboard ``derive_dashboard_scoring_findings``), the HTTP sibling rewrite, the
scanner (``_scan_one_fallback``) and closure / evidence (D-19).
"""
from __future__ import annotations

import datetime
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from quirk.dashboard.api.routes.scan import derive_dashboard_scoring_findings
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.intelligence.evidence import build_evidence_summary
from quirk.scanner import tls_scanner
from quirk.util.tls_rows import is_post_handshake_failure
from tests.fixtures.divergence_rows import FAMILY_ROWS, _ep, _fam_host, _tls

_ENUM_TITLE = "TLS capability enumeration incomplete"
_BLOCKED = "TLS handshake blocked assessment"


def _canon(title):
    from quirk.dashboard.api.finding_title_bridge import canonical_cli_title
    return canonical_cli_title(title) or title


def _ms(findings):
    """(host, port, severity, report-canonical title); the dashboard's titles
    are mapped through the bridge so the two surfaces compare like for like."""
    return sorted(
        (f["host"], int(f.get("port") or 0), str(f["severity"]).upper(),
         _canon(f["title"]))
        for f in findings
    )


def _titles(findings):
    return [f["title"] for f in findings]


def _sev_titles(findings):
    return sorted((str(f["severity"]).upper(), f["title"]) for f in findings)


# --------------------------------------------------------------------------
# D-17 predicate
# --------------------------------------------------------------------------

def _row(**kw):
    base = dict(tls_version="TLSv1.2", scan_error="TLS_ERROR: x",
                tls_blocker_reason="TLS_ERROR")
    base.update(kw)
    return _ep("10.0.0.1", **base)


@pytest.mark.parametrize("kw,expected", [
    ({}, True),
    ({"tls_version": None}, False),
    ({"tls_version": ""}, False),
    ({"scan_error": None}, False),
    ({"scan_error": ""}, False),
    ({"scan_error": "MTLS_REQUIRED: x"}, False),
    ({"protocol": "HTTP"}, False),
    ({"scan_error": "TLS_HANDSHAKE_FAILED: late"}, True),
])
def test_is_post_handshake_failure_predicate(kw, expected):
    assert is_post_handshake_failure(_row(**kw)) is expected


# --------------------------------------------------------------------------
# D-17 both surfaces
# --------------------------------------------------------------------------

@pytest.mark.parametrize("family", ["tls_scan_error_with_fields",
                                    "tls_post_handshake_expired"])
def test_post_handshake_row_keeps_observed_findings_on_both_surfaces(family):
    rows = FAMILY_ROWS[family]()
    rep = derive_report_findings(rows)
    dash = derive_dashboard_scoring_findings(FAMILY_ROWS[family]())
    assert _ms(rep) == _ms(dash)
    for fs in (rep, dash):
        assert _BLOCKED not in _titles(fs)
        enum = [f for f in fs if f["title"] == _ENUM_TITLE]
        assert [str(f["severity"]).upper() for f in enum] == ["MEDIUM"]


def test_scan_error_with_fields_carries_legacy_and_self_signed_high():
    for fn in (derive_report_findings, derive_dashboard_scoring_findings):
        fs = fn(FAMILY_ROWS["tls_scan_error_with_fields"]())
        pairs = _sev_titles(fs)
        assert any(s == "HIGH" and "egacy TLS" in t for s, t in pairs), pairs
        assert any(s == "HIGH" and "elf-signed" in t for s, t in pairs), pairs
        assert any(s == "MEDIUM" and t.startswith("TLS certificate uses quantum-vulnerable")
                   for s, t in pairs), pairs
        assert ("MEDIUM", _ENUM_TITLE) in pairs


def test_enumeration_finding_carries_error_as_detail_on_report():
    fs = derive_report_findings(FAMILY_ROWS["tls_scan_error_with_fields"]())
    enum = [f for f in fs if f["title"] == _ENUM_TITLE]
    assert enum and enum[0]["detail"] == (
        "TLS_ERROR: certificate parse failed after handshake")


def test_expired_certificate_critical_on_both_surfaces():
    for fn in (derive_report_findings, derive_dashboard_scoring_findings):
        fs = fn(FAMILY_ROWS["tls_post_handshake_expired"]())
        assert any(str(f["severity"]).upper() == "CRITICAL"
                   and "xpired" in f["title"] for f in fs), _sev_titles(fs)


@pytest.mark.parametrize("family", ["tls_scan_error_with_fields",
                                    "tls_post_handshake_expired"])
def test_scores_equal_on_both_surfaces(family):
    from quirk.intelligence.scoring import compute_readiness_score

    def score(fn):
        rows = FAMILY_ROWS[family]()
        fs = fn(rows)
        ev = build_evidence_summary(rows, fs)
        return compute_readiness_score(ev, profile=None)["score"]

    assert score(derive_report_findings) == score(derive_dashboard_scoring_findings)


def test_handshake_failed_row_without_version_still_blocked():
    """Non-vacuity: a failed handshake (no tls_version) keeps the blocker text."""
    row = lambda: [_tls(_fam_host(120), tls_version=None,
                        tls_supported_versions=None, cert_subject=None,
                        cert_issuer=None, cert_pubkey_alg=None,
                        cert_not_after=None, cert_not_before=None,
                        chain_verified=None,
                        scan_error="TLS_HANDSHAKE_FAILED: boom",
                        tls_blocker_reason="TLS_HANDSHAKE_FAILED")]
    for fn in (derive_report_findings, derive_dashboard_scoring_findings):
        fs = fn(row())
        assert _BLOCKED in _titles(fs)
        assert _ENUM_TITLE not in _titles(fs)


def test_post_handshake_handshake_failed_category_is_enumeration_incomplete():
    """Checked BEFORE the TLS_HANDSHAKE_FAILED branch."""
    row = lambda: [_tls(_fam_host(121), tls_version="TLSv1.2",
                        scan_error="TLS_HANDSHAKE_FAILED: late",
                        tls_blocker_reason="TLS_HANDSHAKE_FAILED")]
    for fn in (derive_report_findings, derive_dashboard_scoring_findings):
        fs = fn(row())
        assert _BLOCKED not in _titles(fs)
        assert _ENUM_TITLE in _titles(fs)


# --------------------------------------------------------------------------
# A-05: HTTP sibling
# --------------------------------------------------------------------------

def test_http_beside_post_handshake_sibling_is_not_blocked():
    def rows():
        host = _fam_host(122)
        return [
            _tls(host, port=443, tls_version="TLSv1.2",
                 scan_error="TLS_HANDSHAKE_FAILED: late",
                 tls_blocker_reason="TLS_HANDSHAKE_FAILED"),
            _ep(host, port=443, protocol="HTTP"),
        ]
    # The report keeps last row per (host, port); put the TLS row last.
    def rows_tls_last():
        r = rows()
        return [r[1], r[0]]
    for fn in (derive_report_findings, derive_dashboard_scoring_findings):
        fs = fn(rows_tls_last())
        http = [f for f in fs if f["title"] in (
            "HTTP on TLS-designated port", _BLOCKED, "Plaintext HTTP service detected",
            "Unencrypted HTTP service")]
        assert _BLOCKED not in _titles(fs)
        # The shared rewrite only sees the sibling when it is the endpoint at
        # (host, port); the HTTP finding, when present, is the TLS-port one.
        for f in http:
            assert f["title"] != _BLOCKED


def test_rewrite_http_findings_treats_post_handshake_sibling_as_not_blocked():
    from quirk.engine.findings_evaluator import rewrite_http_findings
    from quirk.util.tls_rows import is_post_handshake_failure as pred

    sibling = _tls("10.9.9.9", port=443, tls_version="TLSv1.2",
                   scan_error="TLS_HANDSHAKE_FAILED: late",
                   tls_blocker_reason="TLS_HANDSHAKE_FAILED")
    assert pred(sibling)
    findings = [{"host": "10.9.9.9", "port": 443, "severity": "HIGH",
                 "title": "Plaintext HTTP service detected",
                 "recommendation": ""}]
    import inspect
    params = inspect.signature(rewrite_http_findings).parameters
    kwargs = {}
    if "tls_ports" in params:
        kwargs["tls_ports"] = {443}
    if "http_titles" in params:
        kwargs["http_titles"] = ("Plaintext HTTP service detected",
                                 "HTTP on TLS-designated port")
    out = rewrite_http_findings(findings, [sibling], **kwargs)
    assert out[0]["title"] == "HTTP on TLS-designated port"


# --------------------------------------------------------------------------
# D-18 scanner
# --------------------------------------------------------------------------

def _cert_der() -> bytes:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "fake")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name)
        .public_key(key.public_key()).serial_number(1)
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=30))
        .sign(key, hashes.SHA256())
    )
    return cert.public_bytes(serialization.Encoding.DER)


class _FakeSSock:
    def __init__(self, der):
        self._der = der

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def version(self):
        return "TLSv1.2"

    def cipher(self):
        return ("ECDHE-RSA-AES128-GCM-SHA256", "TLSv1.2", 128)

    def getpeercert(self, binary_form=False):
        return self._der


@contextmanager
def _fake_network(der):
    sock = MagicMock()
    sock.__enter__ = lambda s: s
    sock.__exit__ = lambda s, *a: False
    with patch.object(tls_scanner.socket, "create_connection", return_value=sock), \
            patch.object(tls_scanner.ssl.SSLContext, "wrap_socket",
                         lambda self, s, server_hostname=None, **k: _FakeSSock(der)):
        yield


def test_enumeration_failure_after_handshake_is_not_a_blocker():
    der = _cert_der()
    with _fake_network(der), patch.object(
        tls_scanner, "enumerate_tls_capabilities",
        side_effect=ConnectionResetError("reset by peer during enumeration"),
    ):
        ep = tls_scanner._scan_one_fallback("127.0.0.1", 443, 2, False)
    assert ep.tls_version == "TLSv1.2"
    assert ep.scan_error and ep.scan_error.startswith("RESET_BY_PEER: ")
    assert ep.tls_blocker_reason is None
    assert is_post_handshake_failure(ep) is True


def test_handshake_failure_still_sets_blocker():
    """Non-vacuity: a failure inside the handshake keeps the blocker."""
    with patch.object(tls_scanner.socket, "create_connection",
                      side_effect=ConnectionRefusedError("refused")):
        ep = tls_scanner._scan_one_fallback("127.0.0.1", 443, 2, False)
    assert ep.tls_blocker_reason == "CONNECTION_REFUSED"
    assert ep.scan_error.startswith("CONNECTION_REFUSED: ")


# --------------------------------------------------------------------------
# D-19 closure + evidence
# --------------------------------------------------------------------------

def test_scan_error_count_counts_post_handshake_row():
    rows = FAMILY_ROWS["tls_scan_error_with_fields"]()
    ev = build_evidence_summary(rows, derive_report_findings(rows))
    assert ev["scan_error"]["count"] == 1


def test_post_handshake_row_stays_in_current_failed(tmp_path):
    from quirk.db import get_session
    from quirk.intelligence.closure import compute_closure
    from tests.test_closure_verification import (
        CURRENT_SCAN_ID, HOST, PORT, _assert_not_closed, _health,
        _live_current_row, _seed_two_scans,
    )

    db_path = _seed_two_scans(
        tmp_path, include_current_endpoint=False,
        current_probe_health=_health(tls="healthy", http="healthy"),
    )
    with get_session(db_path) as session:
        session.add(_live_current_row(
            HOST, PORT, "TLS", CURRENT_SCAN_ID, tls_version="TLSv1.2",
            scan_error="TLS_ERROR: certificate parse failed after handshake",
        ))
        session.commit()
    counters = compute_closure(db_path, CURRENT_SCAN_ID)
    assert counters["refused_probe"] == 1
    _assert_not_closed(db_path, counters)
