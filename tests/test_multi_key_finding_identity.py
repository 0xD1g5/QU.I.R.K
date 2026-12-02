"""COUNT-08 (Phase 245, D-01..D-04): several weak keys on one JWKS URL, and weak SAML
certificates with distinct serials on one endpoint, each count as their own finding on
every delta surface.

WHAT THIS PINS. Trends (`GET /api/trends`), Compare (`GET /api/compare`) and notify
(`dispatch_notifications` -> `compute_trend_report`) all key findings through the ONE
shared `trends.finding_key` / `index_findings` (237 D-03). Before COUNT-08 that key was
(host, port, canonical title). Every weak key on one JWKS URL shares host, port and
title ("JWKS key uses undersized RSA key"), so three weak keys collapsed to one finding
on those three surfaces while History (`GET /api/scans` finding_counts) and the report
(`derive_report_findings`) counted three. The v5.29 divergence fixture had one key per
host, which is why it never saw this (audit W1).

THE FIX UNDER TEST. The JWKS evaluator and the SAML weak-certificate branch set an
optional `instance` discriminator (a truncated sha256 of the key identity tuple; the
certificate serial). It survives both Pydantic adapters, and `finding_key` becomes
(host, port, canonical title, instance or ""). A finding without an instance keys
exactly as before (D-02), and findings are re-derived from stored endpoints on every
read, so a scan stored before this change causes no churn (D-03).

Every count is asserted as a number on all five surfaces, never as presence.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings
from quirk.engine.findings_evaluator import derive_report_findings, evaluate_identity_endpoints
from quirk.intelligence.trends import finding_key
from quirk.models import CryptoEndpoint
from quirk.notify import dispatcher
from quirk.notify.config import NotifyCfg
from tests.test_dashboard_scan_history import _make_client_and_session, _seed_session

JWKS_HOST = "idp.example"
JWKS_URL = "https://idp.example/.well-known/jwks.json"
SAML_HOST = "sso.example"
SAML_PORT = 8443
BASELINE_HOST = "baseline.example"

_PREV_TS = datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc)
_CUR_TS = _PREV_TS + timedelta(minutes=5)


# ---------------------------------------------------------------------------
# Row builders (CryptoEndpoint kwargs; `scanned_at` is added by _seed_session)
# ---------------------------------------------------------------------------

def _jwt(n: str, *, kid: str | None = None, size: int = 1024, alg: str = "RS256",
         kty: str = "RSA", url: str = JWKS_URL) -> dict:
    jwk = {"kty": kty, "alg": alg, "e": "AQAB", "n": n}
    if kid:
        jwk["kid"] = kid
    return dict(
        host=JWKS_HOST, port=443, protocol="JWT",
        cert_pubkey_alg=alg, cert_pubkey_size=size,
        jwt_scan_json=json.dumps(jwk), service_detail=url,
    )


def _hmac_key() -> dict:
    jwk = {"kty": "oct", "alg": "HS256", "kid": "hmac-1"}
    return dict(
        host=JWKS_HOST, port=443, protocol="JWT",
        cert_pubkey_alg="HS256", cert_pubkey_size=None,
        jwt_scan_json=json.dumps(jwk), service_detail=JWKS_URL,
    )


def _saml(serial: str | None, use: str = "signing") -> dict:
    sd = f"urn:sso|use={use}" + (f"|serial={serial}" if serial else "")
    return dict(
        host=SAML_HOST, port=SAML_PORT, protocol="SAML",
        cert_pubkey_alg="RSA", cert_pubkey_size=1024, service_detail=sd,
    )


def _baseline() -> dict:
    """A healthy JWKS key on another host: keeps the previous session non-empty and
    yields no finding of its own, so History counts only the rows under test."""
    jwk = {"kty": "EC", "alg": "ES256", "crv": "P-256", "x": "eA", "y": "eQ", "kid": "ok"}
    return dict(
        host=BASELINE_HOST, port=443, protocol="JWT",
        cert_pubkey_alg="ES256", cert_pubkey_size=256,
        jwt_scan_json=json.dumps(jwk), service_detail="https://baseline.example/jwks",
    )


# Three distinct 1024-bit RSA moduli (opaque strings: the evaluator never parses `n`,
# it reads size from cert_pubkey_size and uses `n` only as part of the key identity).
K1, K2, K3, K4 = (_jwt(f"modulus-{i}-AQAB", kid=f"k{i}") for i in range(1, 5))


def _surfaces(monkeypatch, prev_rows: list[dict], cur_rows: list[dict]) -> dict:
    """Every delta surface plus History and the report for one (previous, current) pair."""
    client, Session = _make_client_and_session()
    _seed_session(Session, _PREV_TS, [_baseline()] + prev_rows)
    _seed_session(Session, _CUR_TS, [_baseline()] + cur_rows)

    trends = client.get("/api/trends")
    assert trends.status_code == 200, trends.text
    t = trends.json()

    scans = client.get("/api/scans")
    assert scans.status_code == 200, scans.text
    sessions = sorted(scans.json(), key=lambda s: s["scanned_at"])
    assert len(sessions) == 2, f"expected two sessions, got {sessions}"
    prev_id, cur_id = sessions[0]["scan_id"], sessions[1]["scan_id"]
    counts = sessions[1]["finding_counts"]
    history_cur = counts["high"] + counts["medium"] + counts["low"]

    compare = client.get("/api/compare", params={"a": cur_id, "b": prev_id})
    assert compare.status_code == 200, compare.text
    c = compare.json()

    captured: list = []

    def _capture(report, threshold=5):
        captured.append(report)
        return False

    monkeypatch.setattr(dispatcher, "load_notifications_config", lambda: NotifyCfg())
    monkeypatch.setattr(dispatcher, "should_notify", _capture)
    db = Session()
    try:
        dispatcher.dispatch_notifications(
            run=SimpleNamespace(status="completed", scan_id=None),
            schedule=SimpleNamespace(id=1, name="count-08"),
            db=db,
        )
    finally:
        db.close()
    assert len(captured) == 1, "dispatch_notifications never reached should_notify"
    n = captured[0]

    report_cur = derive_report_findings(
        [CryptoEndpoint(scanned_at=_CUR_TS, **ep) for ep in [_baseline()] + cur_rows]
    )
    return {
        "trends_new": t["new_total"],
        "trends_resolved": t["resolved_total"],
        "compare_added": len(c["added_findings"]),
        "compare_removed": len(c["removed_findings"]),
        "notify_new": n.new_total,
        "notify_resolved": n.resolved_total,
        "history_cur": history_cur,
        "report_cur": len(report_cur),
    }


def _assert_counts(got: dict, *, new: int, resolved: int, current: int) -> None:
    want = {
        "trends_new": new, "compare_added": new, "notify_new": new,
        "trends_resolved": resolved, "compare_removed": resolved, "notify_resolved": resolved,
        "history_cur": current, "report_cur": current,
    }
    assert got == want, f"surface counts diverge:\n  got  {got}\n  want {want}"


# ---------------------------------------------------------------------------
# JWKS
# ---------------------------------------------------------------------------

def test_jwks_three_weak_keys_count_three_everywhere(monkeypatch):
    """3 weak keys (one shared title) on one JWKS URL, plus a duplicate of the first:
    3 new on Trends, Compare and notify, equal to History and the report."""
    got = _surfaces(monkeypatch, [], [K1, K2, K3, dict(K1)])
    _assert_counts(got, new=3, resolved=0, current=3)


def test_jwks_fourth_key_is_exactly_one_new(monkeypatch):
    """Adding a fourth weak key to a URL that already had three is exactly one new
    finding, and nothing resolves."""
    got = _surfaces(monkeypatch, [K1, K2, K3], [K1, K2, K3, K4])
    _assert_counts(got, new=1, resolved=0, current=4)


def test_jwks_hmac_key_alongside_rsa(monkeypatch):
    """An HMAC key has its own title; next to three RSA-1024 keys it makes four."""
    got = _surfaces(monkeypatch, [], [K1, K2, K3, _hmac_key()])
    _assert_counts(got, new=4, resolved=0, current=4)


def test_jwks_same_key_twice_is_one(monkeypatch):
    """The same key reached twice in one scan stays one finding everywhere."""
    got = _surfaces(monkeypatch, [], [K1, dict(K1)])
    _assert_counts(got, new=1, resolved=0, current=1)


def test_jwks_same_keys_via_other_discovery_route_no_churn(monkeypatch):
    """Code review WR-02: the same weak keys reached on scan 1 through the base JWKS
    path and on scan 2 through OIDC discovery (an absolute jwks_uri, so a different
    service_detail) are the same findings: 0 new and 0 resolved everywhere."""
    discovered = "https://idp.example/oauth2/v1/keys"
    via_discovery = [dict(k, service_detail=discovered) for k in (K1, K2, K3)]
    got = _surfaces(monkeypatch, [K1, K2, K3], via_discovery)
    _assert_counts(got, new=0, resolved=0, current=3)


# ---------------------------------------------------------------------------
# SAML weak certificates
# ---------------------------------------------------------------------------

S1, S2, S3, S4 = (_saml(s) for s in ("0a01", "0a02", "0a03", "0a04"))


def test_saml_distinct_serials_count_three(monkeypatch):
    """Three weak SAML signing certs with distinct serials on one host:port count 3."""
    got = _surfaces(monkeypatch, [], [S1, S2, S3])
    _assert_counts(got, new=3, resolved=0, current=3)


def test_saml_fourth_serial_is_one_new(monkeypatch):
    got = _surfaces(monkeypatch, [S1, S2, S3], [S1, S2, S3, S4])
    _assert_counts(got, new=1, resolved=0, current=4)


def test_saml_shared_serial_signing_and_encryption_is_one(monkeypatch):
    """One certificate published for signing and encryption (same serial) is one
    finding on every surface (XSURF-01 dedupe unchanged)."""
    got = _surfaces(monkeypatch, [], [_saml("0b01", "signing"), _saml("0b01", "encryption")])
    _assert_counts(got, new=1, resolved=0, current=1)


# ---------------------------------------------------------------------------
# The field itself, and the key
# ---------------------------------------------------------------------------

def _tls_with_finding() -> dict:
    return dict(
        host="tls.example", port=443, protocol="TLS",
        cert_subject="CN=tls.example", cert_issuer="CN=ca",
        cert_pubkey_alg="RSA", cert_pubkey_size=1024,
        cert_not_before=datetime(2020, 1, 1), cert_not_after=datetime(2035, 1, 1),
        tls_version="TLSv1.0", tls_supported_versions="TLSv1.0",
        chain_verified=True, cert_sig_alg="sha1",
    )


def test_instance_survives_pydantic_adapters():
    """`instance` reaches the dict every delta surface keys on: set (non-empty str) for a
    JWKS key and a SAML weak cert with a serial; None for a TLS finding and for a
    serial-less SAML weak cert (which keys exactly as before)."""
    rows = [CryptoEndpoint(scanned_at=_CUR_TS, **ep)
            for ep in (K1, S1, _tls_with_finding(), _saml(None))]
    findings = derive_dashboard_scoring_findings(rows)

    jwks = [f for f in findings if f["host"] == JWKS_HOST]
    saml = [f for f in findings if f["host"] == SAML_HOST]
    tls = [f for f in findings if f["host"] == "tls.example"]
    assert len(jwks) == 1 and len(saml) == 2 and tls, findings

    assert isinstance(jwks[0].get("instance"), str) and jwks[0]["instance"], jwks[0]
    saml_instances = sorted((f.get("instance") or "") for f in saml)
    assert saml_instances == ["", "0a01"], saml
    assert all(f.get("instance") is None for f in tls), tls


def test_jwks_instance_is_stable_across_calls():
    """Two separate evaluator calls on equal rows give the same instance, and it is the
    sha256 of the key-material tuple (never the process-salted built-in hash()).
    Code review WR-02: host and the JWKS location (service_detail) are not hashed."""
    a = evaluate_identity_endpoints([CryptoEndpoint(scanned_at=_CUR_TS, **K1)])
    b = evaluate_identity_endpoints([CryptoEndpoint(scanned_at=_CUR_TS, **dict(K1))])
    assert len(a) == 1 and len(b) == 1
    assert a[0].get("instance") and a[0].get("instance") == b[0].get("instance")

    jwk = json.loads(K1["jwt_scan_json"])
    identity = (
        jwk["kid"], jwk["kty"], K1["cert_pubkey_alg"], jwk["n"],
        str(K1["cert_pubkey_size"]),
    )
    want = hashlib.sha256("\x1f".join(identity).encode("utf-8")).hexdigest()[:16]
    assert a[0]["instance"] == want


def test_finding_key_without_instance_is_unchanged():
    """A finding with no instance keys as (host, port, canonical title, "")."""
    f = {"host": "10.0.0.1", "port": 443, "title": "Some finding title", "severity": "HIGH"}
    assert finding_key(f) == ("10.0.0.1", 443, "Some finding title", "")
    assert finding_key(dict(f, instance=None)) == finding_key(f)
    assert finding_key(dict(f, instance="abc")) == ("10.0.0.1", 443, "Some finding title", "abc")


def test_old_stored_rows_no_churn(monkeypatch):
    """D-03: identical JWT rows stored the old way (no new column) on both sides of a
    delta give zero new and zero resolved, because findings are re-derived per read."""
    got = _surfaces(monkeypatch, [K1, K2, K3], [K1, K2, K3])
    _assert_counts(got, new=0, resolved=0, current=3)
